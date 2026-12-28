from __future__ import annotations

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    api_keys: dict[str, str]
    verifier_keys: dict[str, str]
    admin_keys: dict[str, str]
    demo_mode: bool = False
    requests_per_minute: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        raw_keys = os.getenv("AGENTRELLIS_API_KEYS", "{}")
        try:
            parsed = json.loads(raw_keys)
        except json.JSONDecodeError as exc:
            raise RuntimeError("AGENTRELLIS_API_KEYS must be a JSON object") from exc
        if not isinstance(parsed, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and k and v
            for k, v in parsed.items()
        ):
            raise RuntimeError("AGENTRELLIS_API_KEYS must map non-empty tokens to tenant IDs")
        raw_verifier_keys = os.getenv("AGENTRELLIS_VERIFIER_KEYS", "{}")
        try:
            verifier_keys = json.loads(raw_verifier_keys)
        except json.JSONDecodeError as exc:
            raise RuntimeError("AGENTRELLIS_VERIFIER_KEYS must be a JSON object") from exc
        if not isinstance(verifier_keys, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and k and v
            for k, v in verifier_keys.items()
        ):
            raise RuntimeError("AGENTRELLIS_VERIFIER_KEYS must map non-empty tokens to tenant IDs")
        if set(parsed).intersection(verifier_keys):
            raise RuntimeError(
                "AGENTRELLIS_API_KEYS and AGENTRELLIS_VERIFIER_KEYS must be distinct; "
                "a credential cannot have both API and verifier privileges"
            )
        raw_admin_keys = os.getenv("AGENTRELLIS_ADMIN_KEYS", "{}")
        try:
            admin_keys = json.loads(raw_admin_keys)
        except json.JSONDecodeError as exc:
            raise RuntimeError("AGENTRELLIS_ADMIN_KEYS must be a JSON object") from exc
        if not isinstance(admin_keys, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and k and v
            for k, v in admin_keys.items()
        ):
            raise RuntimeError("AGENTRELLIS_ADMIN_KEYS must map non-empty tokens to tenant IDs")
        all_tokens = set(parsed) | set(verifier_keys) | set(admin_keys)
        if len(all_tokens) != len(parsed) + len(verifier_keys) + len(admin_keys):
            raise RuntimeError("API, verifier, and admin credentials must all be distinct")
        budget = int(os.getenv("AGENTRELLIS_REQUESTS_PER_MINUTE", "0"))
        if not 0 <= budget <= 100000:
            raise RuntimeError("AGENTRELLIS_REQUESTS_PER_MINUTE must be between 0 and 100000")
        return cls(
            database_url=os.getenv("DATABASE_URL", "sqlite:///./agentrellis.db"),
            api_keys=parsed,
            verifier_keys=verifier_keys,
            admin_keys=admin_keys,
            requests_per_minute=budget,
            demo_mode=os.getenv("AGENTRELLIS_DEMO_MODE", "false").lower() == "true",
        )
