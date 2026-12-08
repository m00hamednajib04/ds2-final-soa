"""Run / resume graph threads with a PostgreSQL checkpointer, streaming node updates."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command

from agent.graph import build_graph
from agent.state import AgentContext


@contextmanager
def postgres_checkpointer(database_url: str) -> Iterator[PostgresSaver]:
    with PostgresSaver.from_conn_string(database_url) as saver:
        saver.setup()  # idempotent: creates/migrates checkpoint tables
        yield saver


def _drive(graph, payload, config, context, on_update) -> dict:
    for chunk in graph.stream(
        payload, config, context=context, stream_mode="updates", durability="sync"
    ):
        for node, update in chunk.items():
            if on_update:
                on_update(node, update)
    snapshot = graph.get_state(config)
    interrupts = [i.value for i in snapshot.interrupts] if snapshot.interrupts else []
    return {"values": snapshot.values, "next": list(snapshot.next), "interrupts": interrupts}


def start_thread(
    database_url: str,
    thread_id: str,
    inputs: dict,
    context: AgentContext,
    on_update: Callable[[str, dict], None] | None = None,
) -> dict:
    with postgres_checkpointer(database_url) as saver:
        graph = build_graph(saver)
        config = {"configurable": {"thread_id": thread_id}}
        return _drive(graph, inputs, config, context, on_update)


def resume_thread(
    database_url: str,
    thread_id: str,
    decision: dict,
    context: AgentContext,
    on_update: Callable[[str, dict], None] | None = None,
) -> dict:
    with postgres_checkpointer(database_url) as saver:
        graph = build_graph(saver)
        config = {"configurable": {"thread_id": thread_id}}
        if not graph.get_state(config).next:
            raise RuntimeError(f"thread {thread_id} has nothing to resume")
        return _drive(graph, Command(resume=decision), config, context, on_update)
