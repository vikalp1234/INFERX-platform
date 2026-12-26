"""The worker process's side of the pipe.

``serve`` runs in the child: it starts heartbeats first (so a slow model load is not mistaken
for a hang), receives the task, builds the measurer, runs it and sends back the record or an
error code. If the pipe closes (the API died) the child exits at once.
"""

import contextlib
import os
import threading
from collections.abc import Callable
from multiprocessing.connection import Connection

from app.application.dto.benchmark_task import BenchmarkTask
from app.application.ports.outbound.benchmark_worker import BenchmarkWorkerPort
from app.domain.exceptions import ModelLoadError, ModelNotLoadedError


def error_code(exc: BaseException) -> str:
    if isinstance(exc, ModelLoadError):
        return "model_load_failed"
    if isinstance(exc, ModelNotLoadedError):
        return "model_not_loaded"
    return str(getattr(exc, "code", "internal_error"))


def serve(
    conn: Connection, factory: Callable[[BenchmarkTask], BenchmarkWorkerPort], heartbeat_s: float
) -> None:
    send_lock = threading.Lock()

    def send(message: tuple[object, ...]) -> None:
        with send_lock:
            conn.send(message)

    cancel = threading.Event()
    task_ready = threading.Event()
    holder: list[BenchmarkTask] = []

    def beat() -> None:
        while True:
            threading.Event().wait(heartbeat_s)
            try:
                send(("heartbeat",))
            except Exception:
                os._exit(1)

    def listen() -> None:
        while True:
            try:
                message = conn.recv()
            except Exception:
                os._exit(0)  # the API end is gone: leave no orphan holding model memory
            if message[0] == "task":
                holder.append(message[1])
                task_ready.set()
            elif message[0] == "cancel":
                cancel.set()

    threading.Thread(target=beat, daemon=True).start()
    threading.Thread(target=listen, daemon=True).start()
    task_ready.wait()
    try:
        measurer = factory(holder[0])
        record = measurer.run(
            holder[0],
            cancel,
            lambda done, total: send(("progress", done, total)),
            None,
            lambda ids, same: send(("output", ids, same)),
        )
        try:
            send(("result", record))
        except Exception:
            send(("error", "internal_error"))  # the record could not cross the pipe
    except BaseException as exc:
        with contextlib.suppress(Exception):
            send(("error", error_code(exc)))
    finally:
        conn.close()
