from __future__ import annotations

import pytest

from backend.app.core.config import Settings, UnsafeConfigurationError


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def test_default_configuration_is_safe() -> None:
    s = _settings()
    assert s.require_manager_review_before_upload is True
    assert s.allow_unapproved_publish is False
    assert s.publishing_enabled is False
    assert s.kill_switch is False
    assert s.ai_provider == "mock"
    assert s.autonomy_default_mode == "supervised"


def test_refuses_to_disable_manager_review() -> None:
    with pytest.raises(UnsafeConfigurationError, match="REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD"):
        _settings(require_manager_review_before_upload=False)


def test_refuses_unapproved_publish() -> None:
    with pytest.raises(UnsafeConfigurationError, match="ALLOW_UNAPPROVED_PUBLISH"):
        _settings(allow_unapproved_publish=True)


def test_refuses_unsafe_values_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_UNAPPROVED_PUBLISH", "true")
    with pytest.raises(UnsafeConfigurationError):
        _settings()


@pytest.mark.parametrize("env", ["staging", "production"])
def test_production_requires_strong_secrets(env: str) -> None:
    with pytest.raises(UnsafeConfigurationError, match="JWT_SECRET"):
        _settings(app_env=env)
    with pytest.raises(UnsafeConfigurationError, match="AUTH_COOKIE_SECURE"):
        _settings(app_env=env, jwt_secret="x" * 40, encryption_key="y" * 40)
    ok = _settings(app_env=env, jwt_secret="x" * 40, encryption_key="y" * 40, auth_cookie_secure=True)
    assert ok.app_env == env


def test_empty_budget_values_become_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAILY_BUDGET_LIMIT", "")
    monkeypatch.setenv("STORAGE_MAX_GB", "")
    s = _settings()
    assert s.daily_budget_limit is None
    assert s.storage_max_gb is None


def test_secrets_are_not_exposed_in_repr() -> None:
    s = _settings(ai_api_key="sk-test-super-secret-value-123456")
    assert "sk-test-super-secret-value-123456" not in repr(s)
    assert "sk-test-super-secret-value-123456" not in s.model_dump_json()


def test_development_without_jwt_secret_uses_ephemeral_secret() -> None:
    a = _settings(app_env="development")
    b = _settings(app_env="development")
    assert a.jwt_secret_is_ephemeral and b.jwt_secret_is_ephemeral
    assert len(a.jwt_secret.get_secret_value()) >= 32
    assert a.jwt_secret.get_secret_value() != b.jwt_secret.get_secret_value()
