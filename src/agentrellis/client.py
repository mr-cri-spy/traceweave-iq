"""Small standard-library client for AgenTrellis IQ."""
from __future__ import annotations

import json
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class AgenTrellisError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(f"AgenTrellis API returned {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


class AgenTrellisClient:
    """Minimal API client. Keep verifier credentials separate from agent credentials."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None) -> dict | list:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise AgenTrellisError(exc.code, detail) from exc
        except URLError as exc:
            raise AgenTrellisError(503, str(exc.reason)) from exc

    def create_task(self, title: str, description: str | None = None) -> dict:
        return self._request("POST", "/v1/tasks", {"title": title, "description": description})

    def append_event(
        self,
        task_id: str,
        event_type: str,
        actor_type: str,
        actor_id: str,
        payload: dict | None = None,
        evidence: list[dict] | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        body = {
            "event_type": event_type,
            "actor_type": actor_type,
            "actor_id": actor_id,
            "payload": payload or {},
            "evidence": evidence or [],
            "idempotency_key": idempotency_key or str(uuid.uuid4()),
        }
        return self._request("POST", f"/v1/tasks/{task_id}/events", body)

    def get_task(self, task_id: str) -> dict:
        return self._request("GET", f"/v1/tasks/{task_id}")

    def get_events(self, task_id: str) -> list:
        events = []
        while True:
            after = events[-1]["sequence"] if events else 0
            page = self._request("GET", f"/v1/tasks/{task_id}/events?limit=1000&after={after}")
            events.extend(page)
            if len(events) > 5000:
                raise AgenTrellisError(422, "Task history exceeds the 5000-event capsule limit")
            if len(page) < 1000:
                return events

    def verify_integrity(self, task_id: str) -> dict:
        return self._request("GET", f"/v1/tasks/{task_id}/integrity")

    def room(self) -> dict:
        return self._request("GET", "/v1/room")

    def recall(self, topic: str | None = None, offset: int = 0) -> dict:
        from urllib.parse import urlencode
        params = {"offset": offset}
        if topic is not None:
            params["topic"] = topic
        return self._request("GET", "/v1/room/memory?" + urlencode(params))

    def room_check(self, check: str, topic: str) -> dict:
        from urllib.parse import urlencode

        if check not in {"warnings", "conflicts", "route"}:
            raise ValueError("Unknown room check")
        query = urlencode({"skill" if check == "route" else "topic": topic})
        return self._request("GET", f"/v1/room/{check}?{query}")

    def replay(self, task_id: str, through: int | None = None) -> dict:
        path = f"/v1/room/replay/{uuid.UUID(task_id)}"
        return self._request("GET", path if through is None else f"{path}?through={int(through)}")

    def propose_plan(self, task_id: str, plan: dict) -> dict:
        return self._request("POST", f"/v1/room/plans/{uuid.UUID(task_id)}", plan)

    def get_plan(self, task_id: str) -> dict:
        return self._request("GET", f"/v1/room/plans/{uuid.UUID(task_id)}")

    def submit_integrity_job(self, task_id: str, request_id: str) -> dict:
        return self._request("POST", "/v1/room/jobs", {"task_id": str(uuid.UUID(task_id)),
                                                        "request_id": request_id})

    def get_job(self, job_id: str) -> dict:
        return self._request("GET", f"/v1/room/jobs/{uuid.UUID(job_id)}")
