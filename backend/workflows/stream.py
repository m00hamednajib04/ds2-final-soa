"""Server-Sent Events stream of an execution's trace (live dashboard updates).

Plain Django async view: no Channels/Redis needed. Authenticates with the JWT in the
``Authorization`` header or a ``?token=`` query parameter (EventSource cannot set headers),
supports ``Last-Event-ID`` resumption and closes once the execution is terminal or paused.
"""

from __future__ import annotations

import asyncio
import json

from asgiref.sync import sync_to_async
from django.http import HttpResponse, StreamingHttpResponse
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from workflows.models import AgentExecution, AgentTraceEvent, ExecutionStatus
from workflows.views import executions_visible_to

STOP = {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.AWAITING_APPROVAL}
POLL_SECONDS = 1.0
MAX_SECONDS = 900


def _authenticate(request):
    raw = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    raw = raw or request.GET.get("token", "")
    if not raw:
        return None
    auth = JWTAuthentication()
    try:
        return auth.get_user(auth.get_validated_token(raw))
    except (InvalidToken, TokenError):
        return None


def _visible_execution(user, pk):
    return executions_visible_to(user).filter(pk=pk).first()


def _events_after(execution_id, seq):
    return list(
        AgentTraceEvent.objects.filter(execution_id=execution_id, seq__gt=seq)
        .order_by("seq")
        .values("seq", "node", "event_type", "payload", "created_at")[:200]
    )


def _status(execution_id):
    return AgentExecution.objects.values_list("status", "current_node").get(pk=execution_id)


def _frame(event: str, data: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def execution_events(request, pk: int):
    user = await sync_to_async(_authenticate)(request)
    if user is None:
        return HttpResponse(status=401)
    execution = await sync_to_async(_visible_execution)(user, pk)
    if execution is None:
        return HttpResponse(status=404)
    try:
        last = int(request.headers.get("Last-Event-ID") or request.GET.get("last", 0))
    except ValueError:
        last = 0

    async def stream():
        nonlocal last
        loop = asyncio.get_running_loop()
        deadline = loop.time() + MAX_SECONDS
        while True:
            for ev in await sync_to_async(_events_after)(pk, last):
                last = ev["seq"]
                yield _frame("trace", ev, ev["seq"])
            status, node = await sync_to_async(_status)(pk)
            yield _frame("status", {"status": status, "current_node": node})
            if status in STOP or loop.time() > deadline:
                # drain anything written between the last read and the status check
                for ev in await sync_to_async(_events_after)(pk, last):
                    last = ev["seq"]
                    yield _frame("trace", ev, ev["seq"])
                yield _frame("end", {"status": status})
                return
            await asyncio.sleep(POLL_SECONDS)

    response = StreamingHttpResponse(stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response
