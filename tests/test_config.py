import pytest

from agentrellis.config import Settings


def test_api_and_verifier_credentials_must_not_overlap(monkeypatch):
    monkeypatch.setenv("AGENTRELLIS_API_KEYS", '{"shared-token":"tenant-a"}')
    monkeypatch.setenv("AGENTRELLIS_VERIFIER_KEYS", '{"shared-token":"tenant-a"}')

    with pytest.raises(RuntimeError, match="must be distinct"):
        Settings.from_env()


def test_api_and_verifier_credentials_can_target_same_tenant_when_distinct(monkeypatch):
    monkeypatch.setenv("AGENTRELLIS_API_KEYS", '{"api-token":"tenant-a"}')
    monkeypatch.setenv("AGENTRELLIS_VERIFIER_KEYS", '{"verifier-token":"tenant-a"}')

    settings = Settings.from_env()

    assert settings.api_keys == {"api-token": "tenant-a"}
    assert settings.verifier_keys == {"verifier-token": "tenant-a"}



def test_admin_credentials_must_not_overlap_api_or_verifier(monkeypatch):
    monkeypatch.setenv("AGENTRELLIS_API_KEYS", '{"api-token":"tenant-a"}')
    monkeypatch.setenv("AGENTRELLIS_VERIFIER_KEYS", '{"verify-token":"tenant-a"}')
    monkeypatch.setenv("AGENTRELLIS_ADMIN_KEYS", '{"api-token":"tenant-a"}')

    with pytest.raises(RuntimeError, match="must all be distinct"):
        Settings.from_env()


def test_admin_credentials_are_loaded(monkeypatch):
    monkeypatch.setenv("AGENTRELLIS_API_KEYS", '{"api-token":"tenant-a"}')
    monkeypatch.setenv("AGENTRELLIS_VERIFIER_KEYS", '{}')
    monkeypatch.setenv("AGENTRELLIS_ADMIN_KEYS", '{"admin-token":"tenant-a"}')

    assert Settings.from_env().admin_keys == {"admin-token": "tenant-a"}
