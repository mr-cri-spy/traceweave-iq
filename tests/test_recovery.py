from unittest.mock import Mock

import pytest

from agentrellis.recovery import run_with_recovery, TransientFailure


def test_transient(monkeypatch):
    monkeypatch.setattr("agentrellis.recovery.sleep", lambda _: None)
    client = Mock()
    client.get_task.return_value = {"status": "running"}
    op = Mock(side_effect=[TransientFailure("secret"), 42])
    assert run_with_recovery(client, "task", "db", op, operation_id="key", idempotent=True) == 42
    assert [c.args for c in op.call_args_list] == [("key",), ("key",)]
    assert [c.args[1] for c in client.append_event.call_args_list] == [
        "tool.started",
        "tool.failed",
        "tool.started",
        "tool.succeeded",
    ]
    assert "secret" not in str(client.append_event.call_args_list)


@pytest.mark.parametrize(
    "safe,error,count",
    [(False, TransientFailure, 1), (True, ValueError, 1), (True, TransientFailure, 3)],
)
def test_limits(monkeypatch, safe, error, count):
    monkeypatch.setattr("agentrellis.recovery.sleep", lambda _: None)
    client = Mock()
    client.get_task.return_value = {"status": "running"}
    op = Mock(side_effect=error)
    with pytest.raises(error):
        run_with_recovery(client, "task", "db", op, operation_id="key", idempotent=safe)
    assert op.call_count == count


def test_stop_on_approval(monkeypatch):
    monkeypatch.setattr("agentrellis.recovery.sleep", lambda _: None)
    client = Mock()
    client.get_task.side_effect = [{"status": "running"}, {"status": "waiting_approval"}]
    op = Mock(side_effect=TransientFailure)
    with pytest.raises(RuntimeError):
        run_with_recovery(client, "task", "db", op, operation_id="key", idempotent=True)
    assert op.call_count == 1


def test_new_invocation_uses_distinct_ledger_keys(monkeypatch):
    monkeypatch.setattr("agentrellis.recovery.sleep", lambda _: None)
    client = Mock()
    client.get_task.return_value = {"status": "running"}
    op = Mock(side_effect=[TransientFailure, TransientFailure, "ok"])
    with pytest.raises(TransientFailure):
        run_with_recovery(
            client, "task", "db", op, operation_id="stable", idempotent=True, max_attempts=1
        )
    assert (
        run_with_recovery(client, "task", "db", op, operation_id="stable", idempotent=True) == "ok"
    )
    keys = [c.kwargs["idempotency_key"] for c in client.append_event.call_args_list]
    assert len(set(keys)) == len(keys)
    assert all(c.args == ("stable",) for c in op.call_args_list)
