"""gRPC client used by PythonASTArchitectureAuditorSkill."""

from __future__ import annotations

import hashlib
import json
import time

import grpc

from evaluator.generated import evaluation_pb2 as pb
from evaluator.generated import evaluation_pb2_grpc as pb_grpc

MAX_MESSAGE = 16 * 1024 * 1024


class EvaluatorError(RuntimeError):
    pass


class EvaluatorClient:
    def __init__(self, target: str, timeout_seconds: float = 180, poll_interval: float = 0.25):
        self.target = target
        self.timeout = timeout_seconds
        self.poll = poll_interval

    def _channel(self) -> grpc.Channel:
        return grpc.insecure_channel(
            self.target,
            options=[
                ("grpc.max_receive_message_length", MAX_MESSAGE),
                ("grpc.max_send_message_length", MAX_MESSAGE),
            ],
        )

    def evaluate(self, archive: bytes, submission_ref: str, run_tests: bool = True) -> dict:
        """Submit, poll until finished, and return the parsed report plus RPC trace."""
        trace: list[dict] = []
        sha = hashlib.sha256(archive).hexdigest()
        with self._channel() as channel:
            stub = pb_grpc.EvaluationServiceStub(channel)
            try:
                grpc.channel_ready_future(channel).result(timeout=10)
                submitted = stub.SubmitEvaluation(
                    pb.SubmitEvaluationRequest(
                        submission_ref=submission_ref,
                        archive=archive,
                        archive_sha256=sha,
                        run_tests=run_tests,
                    ),
                    timeout=30,
                )
                trace.append({"rpc": "SubmitEvaluation", "job_id": submitted.job_id})
                deadline = time.monotonic() + self.timeout
                polls = 0
                while True:
                    status = stub.GetEvaluationStatus(
                        pb.GetEvaluationStatusRequest(job_id=submitted.job_id), timeout=10
                    )
                    polls += 1
                    if status.state in (pb.JOB_STATE_COMPLETED, pb.JOB_STATE_FAILED):
                        break
                    if time.monotonic() > deadline:
                        raise EvaluatorError(f"evaluation timed out at stage {status.stage}")
                    time.sleep(self.poll)
                trace.append(
                    {
                        "rpc": "GetEvaluationStatus",
                        "polls": polls,
                        "state": pb.JobState.Name(status.state),
                    }
                )
                result = stub.GetEvaluationResult(
                    pb.GetEvaluationResultRequest(job_id=submitted.job_id), timeout=30
                )
                trace.append(
                    {
                        "rpc": "GetEvaluationResult",
                        "state": pb.JobState.Name(result.state),
                        "findings": len(result.findings),
                    }
                )
            except grpc.RpcError as exc:
                raise EvaluatorError(f"gRPC error {exc.code().name}: {exc.details()}") from exc
            except grpc.FutureTimeoutError as exc:
                raise EvaluatorError(f"evaluator unreachable at {self.target}") from exc
        if result.state != pb.JOB_STATE_COMPLETED:
            raise EvaluatorError(result.error or "evaluation failed")
        report = json.loads(result.report_json)
        if report["report_digest"] != result.report_digest:
            raise EvaluatorError("report digest mismatch")
        return {"job_id": submitted.job_id, "report": report, "grpc_trace": trace}
