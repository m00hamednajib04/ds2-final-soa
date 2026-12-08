"""gRPC EvaluationService server. Runs in the isolated evaluator container."""

from __future__ import annotations

import argparse
import json
import logging
import os
import threading
import time
import uuid
from concurrent import futures
from dataclasses import dataclass, field

import grpc

from evaluator import ANALYZER_VERSION
from evaluator.generated import evaluation_pb2 as pb
from evaluator.generated import evaluation_pb2_grpc as pb_grpc
from evaluator.pipeline import evaluate_archive
from evaluator.repository_loader import MAX_ARCHIVE_BYTES, ArchiveError

log = logging.getLogger("tuniskill.evaluator")
MAX_MESSAGE = 16 * 1024 * 1024
SEVERITY = {
    "INFO": pb.SEVERITY_INFO,
    "LOW": pb.SEVERITY_LOW,
    "MEDIUM": pb.SEVERITY_MEDIUM,
    "HIGH": pb.SEVERITY_HIGH,
}


@dataclass
class Job:
    job_id: str
    state: int = pb.JOB_STATE_QUEUED
    stage: str = "queued"
    error: str = ""
    report: dict = field(default_factory=dict)
    finished_at: float | None = None


class EvaluationService(pb_grpc.EvaluationServiceServicer):
    def __init__(self, max_workers: int = 2, max_pending: int = 20, default_timeout: int = 60):
        self.pool = futures.ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="eval")
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.max_pending = max_pending
        self.default_timeout = default_timeout

    # -- helpers
    def _pending(self) -> int:
        return sum(
            j.state in (pb.JOB_STATE_QUEUED, pb.JOB_STATE_RUNNING) for j in self.jobs.values()
        )

    def _get(self, job_id: str, context) -> Job:
        job = self.jobs.get(job_id)
        if job is None:
            context.abort(grpc.StatusCode.NOT_FOUND, f"unknown job {job_id}")
        return job

    def _evict_expired_jobs(self, ttl_seconds: float = 3600.0, max_jobs: int = 200) -> None:
        """Evict finished jobs past TTL or exceeding max_jobs so memory stays bounded."""
        now = time.monotonic()
        done_states = (pb.JOB_STATE_COMPLETED, pb.JOB_STATE_FAILED)
        expired = [
            jid
            for jid, j in self.jobs.items()
            if j.state in done_states and j.finished_at is not None and (now - j.finished_at) > ttl_seconds
        ]
        for jid in expired:
            self.jobs.pop(jid, None)
        if len(self.jobs) > max_jobs:
            removable = [
                jid for jid, j in self.jobs.items() if j.state in done_states
            ]
            for jid in removable[: len(self.jobs) - max_jobs]:
                self.jobs.pop(jid, None)

    def _run(self, job: Job, request) -> None:
        job.state = pb.JOB_STATE_RUNNING

        def stage(name: str) -> None:
            job.stage = name

        try:
            timeout = min(request.test_timeout_seconds or self.default_timeout, 300)
            job.report = evaluate_archive(
                request.archive,
                expected_sha256=request.archive_sha256,
                run_test_suite=request.run_tests,
                test_timeout=timeout,
                on_stage=stage,
            )
            job.state = pb.JOB_STATE_COMPLETED
        except ArchiveError as exc:
            job.error, job.state = f"invalid archive: {exc}", pb.JOB_STATE_FAILED
        except Exception as exc:  # noqa: BLE001 - reported to the caller, logged here
            log.exception("evaluation %s failed", job.job_id)
            job.error, job.state = f"evaluation error: {type(exc).__name__}", pb.JOB_STATE_FAILED
        finally:
            job.finished_at = time.monotonic()
        log.info("job %s finished state=%s", job.job_id, pb.JobState.Name(job.state))

    # -- RPCs
    def SubmitEvaluation(self, request, context):  # noqa: N802 - gRPC naming
        if not request.archive:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "archive is required")
        if len(request.archive) > MAX_ARCHIVE_BYTES:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "archive exceeds 10 MiB")
        with self.lock:
            self._evict_expired_jobs()
            if self._pending() >= self.max_pending:
                context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "evaluation queue is full")
            job = Job(job_id=uuid.uuid4().hex)
            self.jobs[job.job_id] = job
        response = pb.SubmitEvaluationResponse(job_id=job.job_id, state=pb.JOB_STATE_QUEUED)
        self.pool.submit(self._run, job, request)
        log.info(
            "job %s queued ref=%s bytes=%d",
            job.job_id,
            request.submission_ref,
            len(request.archive),
        )
        return response

    def GetEvaluationStatus(self, request, context):  # noqa: N802
        job = self._get(request.job_id, context)
        return pb.EvaluationStatus(
            job_id=job.job_id, state=job.state, stage=job.stage, error=job.error
        )

    def GetEvaluationResult(self, request, context):  # noqa: N802
        job = self._get(request.job_id, context)
        if job.state in (pb.JOB_STATE_QUEUED, pb.JOB_STATE_RUNNING):
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, "job not finished")
        result = pb.EvaluationResult(
            job_id=job.job_id, state=job.state, analyzer_version=ANALYZER_VERSION, error=job.error
        )
        if job.state == pb.JOB_STATE_COMPLETED:
            r = job.report
            result.archive_sha256 = r["archive_sha256"]
            result.report_digest = r["report_digest"]
            for key, value in r["metrics"].items():
                result.metrics[key] = float(value)
            for f in r["findings"]:
                result.findings.append(
                    pb.Finding(
                        rule_id=f["rule_id"],
                        category=f["category"],
                        severity=SEVERITY[f["severity"]],
                        file_path=f["file_path"],
                        line=int(f["line"]),
                        description=f["description"],
                        evidence=f["evidence"],
                        remediation=f["remediation"],
                    )
                )
            t = r["tests"]
            result.tests.CopyFrom(
                pb.TestSummary(
                    status=t["status"],
                    collected=t["collected"],
                    passed=t["passed"],
                    failed=t["failed"],
                    errors=t["errors"],
                    skipped=t["skipped"],
                    duration_seconds=t["duration_seconds"],
                    output_tail=t["output_tail"],
                )
            )
            result.report_json = json.dumps(r, sort_keys=True)
        return result


def build_server(address: str, max_workers: int = 2) -> tuple[grpc.Server, int]:
    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=8),
        options=[
            ("grpc.max_receive_message_length", MAX_MESSAGE),
            ("grpc.max_send_message_length", MAX_MESSAGE),
        ],
    )
    pb_grpc.add_EvaluationServiceServicer_to_server(
        EvaluationService(max_workers=max_workers), server
    )
    port = server.add_insecure_port(address)
    return server, port


def main() -> None:
    parser = argparse.ArgumentParser(description="TuniSkill evaluation gRPC server")
    parser.add_argument("--address", default=os.environ.get("EVALUATOR_ADDRESS", "0.0.0.0:50051"))
    parser.add_argument(
        "--workers", type=int, default=int(os.environ.get("EVALUATOR_WORKERS", "2"))
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    server, port = build_server(args.address, args.workers)
    server.start()
    log.info("evaluator listening on port %s (uid=%s)", port, getattr(os, "geteuid", lambda: -1)())
    server.wait_for_termination()


if __name__ == "__main__":
    main()
