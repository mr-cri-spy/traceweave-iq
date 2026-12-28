"""Host-controlled recovery for idempotent operations on active tasks."""

from collections.abc import Callable
from time import sleep
from typing import TypeVar
from uuid import uuid4

from .client import AgenTrellisClient

T = TypeVar("T")


class TransientFailure(Exception):
    """The host has classified this operation failure as retryable."""


def run_with_recovery(
    client: AgenTrellisClient,
    task_id: str,
    topic: str,
    operation: Callable[[str], T],
    *,
    operation_id: str,
    idempotent: bool = False,
    max_attempts: int = 3,
) -> T:
    """Pass a stable deduplication key to the host. Never execute text supplied by agents."""
    if not 1 <= len(operation_id) <= 100 or not 1 <= max_attempts <= 5:
        raise ValueError("Provide an operation ID (1–100 characters) and 1–5 attempts")
    invocation = uuid4().hex
    attempts = max_attempts if idempotent else 1
    for n in range(1, attempts + 1):

        def log(event, **details):
            return client.append_event(
                task_id,
                event,
                "tool",
                "iq-recovery",
                payload={
                    "topic": topic,
                    "attempt": n,
                    "operation_id": operation_id,
                    "invocation_id": invocation,
                    **details,
                },
                idempotency_key=f"retry:{invocation}:{n}:{event}",
            )

        if client.get_task(task_id)["status"] not in {"pending", "running"}:
            raise RuntimeError("Task is not available for recovery")
        log("tool.started")
        try:
            result = operation(operation_id)
        except Exception as exc:
            retry = isinstance(exc, TransientFailure) and n < attempts
            log("tool.failed", retry_scheduled=retry)
            if not retry:
                raise
            sleep(0.25 * 2 ** (n - 1))
        else:
            log("tool.succeeded")
            return result
    raise RuntimeError("Unexpected recovery state")
