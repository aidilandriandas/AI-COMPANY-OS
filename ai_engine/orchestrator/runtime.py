"""LangGraph runtime: graph tugas dibangun dari definisi langkah (data) + checkpointer PostgreSQL.

* thread_id checkpoint = id `task_runs`. Setiap node yang selesai disimpan sebagai checkpoint, sehingga
  bila worker crash, provider diganti, atau tugas dijeda, eksekusi dilanjutkan dari langkah terakhir
  yang berhasil — langkah yang sudah selesai TIDAK diulang.
* Node tidak tahu soal database; pekerjaannya dilakukan `StepExecutor` yang disuntikkan backend.
"""

from __future__ import annotations

import operator
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Protocol, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from ai_engine.orchestrator.steps import StepDef


class RunState(TypedDict, total=False):
    run_id: str
    #: keluaran tiap langkah (ditambahkan, tidak ditimpa) — ikut tersimpan di checkpoint
    outputs: Annotated[list[dict[str, Any]], operator.add]


class StepExecutor(Protocol):
    def __call__(self, state: RunState, step: StepDef) -> dict[str, Any]: ...


class PauseRequested(Exception):  # noqa: N818 — sinyal kontrol, bukan error
    """Manager meminta jeda: hentikan sebelum langkah berikutnya (checkpoint tetap utuh)."""


class StopRequested(Exception):  # noqa: N818
    """Policy Engine menghentikan eksekusi (Kill Switch / misi tidak aktif)."""


def checkpoint_url(database_url: str) -> str:
    """psycopg memakai URL libpq biasa, tanpa awalan dialek SQLAlchemy."""
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@contextmanager
def open_checkpointer(database_url: str) -> Iterator[PostgresSaver]:
    with PostgresSaver.from_conn_string(checkpoint_url(database_url)) as saver:
        yield saver


def setup_checkpointer(database_url: str, attempts: int = 3) -> None:
    """Membuat/memigrasi tabel checkpoint LangGraph (idempoten).

    API dan worker memanggil ini bersamaan saat start pertama; yang kalah balapan mendapat
    UniqueViolation di ``checkpoint_migrations``. Coba lagi: migrasi yang sudah dicatat proses lain dilewati.
    """
    from psycopg import errors as pg_errors

    for attempt in range(1, attempts + 1):
        try:
            with open_checkpointer(database_url) as saver:
                saver.setup()
            return
        except (pg_errors.UniqueViolation, pg_errors.DuplicateTable, pg_errors.DuplicateObject):
            if attempt == attempts:
                raise
            time.sleep(0.5 * attempt)


def build_task_graph(steps: list[StepDef], execute: StepExecutor) -> StateGraph:
    if not steps:
        raise ValueError("Graph tugas butuh minimal satu langkah.")
    graph = StateGraph(RunState)
    previous: str = START
    for step in steps:
        graph.add_node(step["key"], _node(step, execute))
        graph.add_edge(previous, step["key"])
        previous = step["key"]
    graph.add_edge(previous, END)
    return graph


def _node(step: StepDef, execute: StepExecutor) -> Callable[[RunState], dict[str, Any]]:
    def run(state: RunState) -> dict[str, Any]:
        return {"outputs": [execute(state, step)]}

    run.__name__ = f"step_{step['key']}"
    return run


def run_graph(saver: PostgresSaver, run_id: str, steps: list[StepDef], execute: StepExecutor) -> RunState:
    """Jalankan dari awal atau lanjutkan dari checkpoint terakhir thread ini."""
    app = build_task_graph(steps, execute).compile(checkpointer=saver)
    config = {"configurable": {"thread_id": run_id}}
    fresh = saver.get_tuple(config) is None  # type: ignore[arg-type]
    result = app.invoke({"run_id": run_id, "outputs": []} if fresh else None, config)  # type: ignore[arg-type]
    return result  # type: ignore[return-value]


def checkpoint_outputs(saver: PostgresSaver, run_id: str) -> list[dict[str, Any]]:
    snapshot = saver.get_tuple({"configurable": {"thread_id": run_id}})
    if snapshot is None:
        return []
    values = snapshot.checkpoint.get("channel_values", {})
    return list(values.get("outputs", []))
