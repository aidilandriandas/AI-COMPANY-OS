from __future__ import annotations

from integrations.llm.registry import provider_status


def test_mock_provider_is_labelled_mock() -> None:
    status = provider_status("ai", "mock")
    assert status.state == "MOCK"
    assert "tidak terhubung" in status.detail


def test_unknown_provider_is_not_reported_as_connected() -> None:
    status = provider_status("ai", "some-real-vendor", has_api_key=True)
    assert status.state == "NOT_IMPLEMENTED"
    assert "Tidak ada panggilan API" in status.detail


def test_empty_provider_is_not_configured() -> None:
    assert provider_status("tts", "").state == "NOT_CONFIGURED"
