"""Optional offline OIDC access-token validation with operator-pinned RSA key.

This maps explicit subject identifiers to read-only workspaces. There is no
implicit enrollment, discovery, user-supplied key URL or privilege claim.
"""

import json
import os
from pathlib import Path

import jwt
from fastapi import HTTPException


def viewer_workspace(token: str) -> str | None:
    issuer = os.getenv("AGENTRELLIS_OIDC_ISSUER")
    audience = os.getenv("AGENTRELLIS_OIDC_AUDIENCE")
    path = os.getenv("AGENTRELLIS_OIDC_KEY_FILE")
    raw = os.getenv("AGENTRELLIS_OIDC_VIEWERS")
    if not any((issuer, audience, path, raw)):
        return None
    if not all((issuer, audience, path, raw)):
        raise HTTPException(503, "OIDC viewer authentication is misconfigured")
    if len(token) > 16384 or token.count(".") != 2:
        return None
    try:
        mappings = json.loads(raw)
        if not isinstance(mappings, dict) or not all(
            isinstance(k, str) and k and isinstance(v, str) and 0 < len(v) <= 36
            for k, v in mappings.items()
        ):
            raise ValueError("Invalid viewer mapping")
        pem = Path(path).read_bytes()
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

        key = load_pem_public_key(pem)
        if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
            raise ValueError("Expected RSA public key of at least 2048 bits")
    except (OSError, ValueError, TypeError) as exc:
        raise HTTPException(503, "OIDC viewer authentication is misconfigured") from exc
    try:
        header = jwt.get_unverified_header(token)
        if header.get("typ") not in {"at+jwt", "application/at+jwt"}:
            return None
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["iss", "sub", "aud", "exp", "iat"]},
        )
        return mappings.get(claims["sub"])
    except (jwt.InvalidTokenError, TypeError):
        return None
