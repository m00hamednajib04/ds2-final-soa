"""Real gRPC round-trips against an in-process EvaluationService on localhost."""

import grpc
import pytest

from evaluator.client import EvaluatorClient, EvaluatorError
from evaluator.generated import evaluation_pb2 as pb
from evaluator.generated import evaluation_pb2_grpc as pb_grpc
from evaluator.grpc_server import build_server
from tests.fixtures import zip_repository


@pytest.fixture(scope="module")
def server_target():
    server, port = build_server("127.0.0.1:0")
    server.start()
    yield f"127.0.0.1:{port}"
    server.stop(grace=None)


def test_full_rpc_cycle_returns_structured_result(server_target):
    out = EvaluatorClient(server_target).evaluate(
        zip_repository("vulnerable_app"), submission_ref="test-1", run_tests=False
    )
    rpcs = [t["rpc"] for t in out["grpc_trace"]]
    assert rpcs == ["SubmitEvaluation", "GetEvaluationStatus", "GetEvaluationResult"]
    report = out["report"]
    assert any(f["rule_id"] == "TSK-S101" for f in report["findings"])
    assert len(report["report_digest"]) == 64


def test_typed_fields_match_report(server_target):
    with grpc.insecure_channel(server_target) as channel:
        stub = pb_grpc.EvaluationServiceStub(channel)
        data = zip_repository("good_library")
        job = stub.SubmitEvaluation(pb.SubmitEvaluationRequest(archive=data, run_tests=False))
        assert job.state == pb.JOB_STATE_QUEUED
        import time

        for _ in range(200):
            status = stub.GetEvaluationStatus(pb.GetEvaluationStatusRequest(job_id=job.job_id))
            if status.state == pb.JOB_STATE_COMPLETED:
                break
            time.sleep(0.05)
        result = stub.GetEvaluationResult(pb.GetEvaluationResultRequest(job_id=job.job_id))
    assert result.state == pb.JOB_STATE_COMPLETED
    assert result.metrics["classes"] == 7.0
    assert result.tests.status == "SKIPPED"
    assert result.analyzer_version == "1.0.0"


def test_rpc_errors(server_target):
    with grpc.insecure_channel(server_target) as channel:
        stub = pb_grpc.EvaluationServiceStub(channel)
        with pytest.raises(grpc.RpcError) as missing:
            stub.GetEvaluationStatus(pb.GetEvaluationStatusRequest(job_id="nope"))
        assert missing.value.code() == grpc.StatusCode.NOT_FOUND
        with pytest.raises(grpc.RpcError) as empty:
            stub.SubmitEvaluation(pb.SubmitEvaluationRequest())
        assert empty.value.code() == grpc.StatusCode.INVALID_ARGUMENT


def test_invalid_archive_reported_as_failed_job(server_target):
    with pytest.raises(EvaluatorError, match="invalid archive"):
        EvaluatorClient(server_target).evaluate(b"PK\x03\x04garbage", "bad", run_tests=False)


def test_unreachable_evaluator():
    with pytest.raises(EvaluatorError, match="unreachable"):
        EvaluatorClient("127.0.0.1:1", timeout_seconds=1).evaluate(b"PK", "x")
