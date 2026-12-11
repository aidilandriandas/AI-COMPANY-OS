"""Konfigurasi aplikasi dari environment / file .env.

Semua nilai dibaca di backend saja. Rahasia (API key, JWT secret, encryption key)
tidak pernah dikirim ke frontend dan tidak boleh muncul di log.
"""

from __future__ import annotations

import json
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

APP_VERSION = "1.0.0"
CURRENT_PHASE = 10

INSECURE_SECRET_VALUES = {"", "change-me", "changeme", "secret", "dev-secret"}


class UnsafeConfigurationError(RuntimeError):
    """Dilempar saat konfigurasi melanggar aturan keamanan yang terkunci."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Aplikasi ---
    app_name: str = "AI_COMPANY_OS"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_debug: bool = True
    app_timezone: str = "Asia/Makassar"
    app_language: str = "id"
    api_host: str = "127.0.0.1"
    #: Dibaca skrip start-frontend (Vite), bukan oleh backend
    web_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,tauri://localhost,http://tauri.localhost"

    # --- Infrastruktur ---
    database_url: str = "postgresql+psycopg://aicos:aicos_dev_password@127.0.0.1:5432/ai_company_os"
    redis_url: str = "redis://127.0.0.1:6379/0"
    health_check_timeout_seconds: float = 3.0

    # --- Rahasia (tidak pernah dikirim ke frontend / log) ---
    jwt_secret: SecretStr = SecretStr("")
    encryption_key: SecretStr = SecretStr("")

    # --- Autentikasi (Phase 2) ---
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "ai-company-os"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    login_max_failed_attempts: int = Field(default=5, ge=3, le=20)
    login_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    auth_cookie_secure: bool = False
    password_min_length: int = Field(default=12, ge=8, le=128)

    # --- Provider (mock = tanpa biaya) ---
    ai_provider: str = "mock"
    ai_model: str = ""
    ai_api_key: SecretStr = SecretStr("")
    #: Provider AI nyata (Phase 10). Key hanya di .env backend — tidak pernah ke frontend/VITE_.
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_base_url: str = ""
    anthropic_effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "medium"
    ollama_base_url: str = "http://127.0.0.1:11434"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_base_url: str = ""
    #: JSON {"<model>": [input, output]} — USD per 1 juta token, dari halaman harga resmi Google
    gemini_prices: Annotated[dict[str, tuple[float, float]], NoDecode] = Field(default_factory=dict)
    llm_timeout_seconds: float = Field(default=120.0, ge=5, le=900)
    llm_max_output_tokens: int = Field(default=16000, ge=256, le=64000)
    embedding_provider: str = "mock"
    embedding_model: str = ""
    search_provider: str = "mock"
    #: auto = Piper (bila TTS_PIPER_MODEL diisi) → eSpeak NG (bila terpasang) → MOCK; semuanya lokal & gratis
    tts_provider: Literal["auto", "piper", "espeak", "mock"] = "auto"
    tts_voice: str = "id"
    tts_words_per_minute: int = Field(default=150, ge=80, le=260)
    tts_piper_model: str = ""
    tts_piper_path: str = ""
    image_provider: str = "mock"
    video_provider: str = "mock"

    # --- Brain ---
    brain_vault_path: str = "./brain"
    brain_git_versioning: bool = True
    brain_sync_watcher: bool = True
    brain_context_max_tokens: int = 8000
    brain_require_review_for_policy_notes: bool = True
    brain_sync_interval_seconds: int = Field(default=30, ge=5, le=3600)
    brain_max_note_kb: int = Field(default=1024, ge=16, le=10240)
    brain_obsidian_vault_name: str = ""

    # --- Media & storage ---
    ffmpeg_path: str = ""
    storage_provider: str = "local"
    storage_path: str = "./storage"
    storage_max_gb: float | None = None
    storage_warning_free_gb: float = 20.0
    #: kuota folder temp & per misi (GB); kosong = tanpa batas
    storage_max_temp_gb: float | None = None
    storage_max_mission_gb: float | None = None
    #: file di storage/temp lebih tua dari ini dihapus otomatis
    storage_temp_retention_hours: int = Field(default=24, ge=1, le=24 * 30)
    #: versi non-final (ditolak/gagal/dibatalkan/digantikan) lebih tua dari ini menjadi KANDIDAT retensi.
    #: Kandidat tidak pernah dihapus otomatis: Manager meninjau dan mengonfirmasi. Kosong = nonaktif.
    storage_retention_days: int | None = Field(default=30, ge=1, le=3650)
    #: preset x264 render final (ultrafast…slow): lebih lambat = file lebih kecil, kualitas sama
    render_preset: Literal["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"] = (
        "veryfast"
    )
    #: masa berlaku URL media bertanda tangan untuk pemutar video (detik)
    media_url_ttl_seconds: int = Field(default=900, ge=60, le=86400)

    # --- Desktop / satu port (Phase 10) ---
    #: sajikan build frontend (apps/web/dist) dari backend → satu origin untuk aplikasi desktop Tauri
    serve_frontend: bool = True
    frontend_dist_path: str = "apps/web/dist"

    # --- Backup & housekeeping (Phase 10) ---
    backup_path: str = "./backups"
    #: backup terjadwal (database + vault Brain) setiap N jam; 0 = hanya manual
    backup_interval_hours: int = Field(default=24, ge=0, le=24 * 30)
    #: jumlah arsip backup yang disimpan (yang lebih lama dirotasi)
    backup_keep: int = Field(default=7, ge=1, le=365)
    #: kontainer Docker PostgreSQL untuk pg_dump bila pg_dump tidak terpasang di host
    backup_pg_docker_container: str = "aicos-postgres"
    housekeeping_interval_seconds: int = Field(default=300, ge=30, le=86400)

    # --- Policy & safety ---
    autonomy_default_mode: Literal["supervised"] = "supervised"
    require_manager_review_before_upload: bool = True
    allow_unapproved_publish: bool = False
    auto_upload_after_approval: bool = True
    approval_expiry_days: int = Field(default=7, ge=1, le=30)
    publishing_enabled: bool = False
    kill_switch: bool = False

    # --- Publishing (Phase 8) ---
    #: interval penjadwal upload (cek jadwal jatuh tempo, approval kedaluwarsa, upload macet)
    publish_tick_seconds: int = Field(default=15, ge=5, le=600)
    publish_max_attempts: int = Field(default=3, ge=1, le=10)
    publish_retry_backoff_seconds: int = Field(default=60, ge=0, le=3600)
    #: OAuth YouTube (Google Cloud Console → OAuth client "Web application"); rahasia hanya di backend
    youtube_client_id: str = ""
    youtube_client_secret: SecretStr = SecretStr("")
    #: alamat backend untuk redirect OAuth (<OAUTH_REDIRECT_BASE_URL>/api/v1/publishing/oauth/...)
    oauth_redirect_base_url: str = "http://127.0.0.1:8000"
    #: alamat dashboard untuk kembali setelah OAuth selesai
    frontend_base_url: str = "http://127.0.0.1:5173"

    # --- Website + Growth & Startup Builder (Phase 9) ---
    #: Personal Access Token Netlify (app.netlify.com → User settings → Applications). Hanya di backend.
    netlify_auth_token: SecretStr = SecretStr("")
    netlify_api_base: str = "https://api.netlify.com/api/v1"
    #: batas waktu menunggu deploy Netlify siap (detik)
    netlify_deploy_timeout_seconds: int = Field(default=180, ge=10, le=1800)

    # --- AI Office ---
    office_enabled: bool = True
    office_realtime_transport: Literal["websocket", "sse"] = "websocket"
    office_max_fps: int = Field(default=30, ge=5, le=60)
    office_low_power_mode: bool = False
    office_daily_standup: bool = False
    office_meeting_max_rounds: int = Field(default=6, ge=1, le=20)

    # --- Workers & target ---
    max_concurrent_workers: int = Field(default=2, ge=1, le=8)
    max_concurrent_render_jobs: int = Field(default=1, ge=1, le=4)
    daily_video_target: int = Field(default=5, ge=0)

    # --- Orkestrasi (Phase 6) ---
    #: celery = worker terpisah (`celery -A workers.celery_app worker`); thread = di dalam proses API
    orchestrator_queue: Literal["celery", "thread"] = "celery"
    orchestrator_retry_backoff_seconds: float = Field(default=5.0, ge=0, le=600)
    orchestrator_stale_run_seconds: int = Field(default=180, ge=30, le=86400)

    # --- Budget ---
    daily_budget_limit: float | None = None
    monthly_budget_limit: float | None = None
    #: batas biaya per output (satu versi artefak), USD; kosong = tanpa batas
    output_budget_limit: float | None = None

    # --- Logging ---
    log_level: str = "INFO"
    log_dir: str = "./logs"

    @field_validator(
        "storage_max_gb",
        "storage_max_temp_gb",
        "storage_max_mission_gb",
        "storage_retention_days",
        "daily_budget_limit",
        "monthly_budget_limit",
        "output_budget_limit",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("gemini_prices", mode="before")
    @classmethod
    def _parse_gemini_prices(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return {}
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    'GEMINI_PRICES harus JSON, contoh: {"nama-model": [0.5, 2.0]}'
                ) from exc
        return value

    @field_validator("gemini_prices")
    @classmethod
    def _check_gemini_prices(cls, value: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
        for model, (price_in, price_out) in value.items():
            if not model.strip() or price_in < 0 or price_out < 0:
                raise ValueError("GEMINI_PRICES: nama model wajib diisi dan harga tidak boleh negatif")
        return value

    @model_validator(mode="after")
    def _enforce_locked_safety_rules(self) -> Settings:
        # Aturan terkunci: review Manager wajib sebelum upload, tidak bisa dimatikan.
        if not self.require_manager_review_before_upload:
            raise UnsafeConfigurationError(
                "REQUIRE_MANAGER_REVIEW_BEFORE_UPLOAD terkunci dan harus bernilai true. "
                "Setiap upload wajib direview dan di-approve Manager."
            )
        if self.allow_unapproved_publish:
            raise UnsafeConfigurationError(
                "ALLOW_UNAPPROVED_PUBLISH terkunci dan harus bernilai false. "
                "Publikasi tanpa approval Manager tidak diizinkan."
            )
        if not self.brain_require_review_for_policy_notes:
            raise UnsafeConfigurationError(
                "BRAIN_REQUIRE_REVIEW_FOR_POLICY_NOTES terkunci dan harus bernilai true. "
                "Aturan perusahaan, policy, dan playbook di Brain hanya boleh diubah Manager."
            )
        if self.app_env in {"development", "test"} and not self.jwt_secret.get_secret_value():
            # Development tanpa JWT_SECRET: pakai rahasia acak sementara (sesi hilang saat restart).
            self.jwt_secret = SecretStr(secrets.token_urlsafe(48))
            self.jwt_secret_is_ephemeral = True
        if self.app_env in {"staging", "production"}:
            for name in ("jwt_secret", "encryption_key"):
                value = getattr(self, name).get_secret_value()
                if value.strip().lower() in INSECURE_SECRET_VALUES or len(value) < 32:
                    raise UnsafeConfigurationError(
                        f"{name.upper()} wajib diisi (minimal 32 karakter acak) pada APP_ENV={self.app_env}."
                    )
            if not self.auth_cookie_secure:
                raise UnsafeConfigurationError(
                    f"AUTH_COOKIE_SECURE wajib true pada APP_ENV={self.app_env} (HTTPS)."
                )
        return self

    jwt_secret_is_ephemeral: bool = False

    # --- Helper ---
    def resolve_path(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    @property
    def brain_path(self) -> Path:
        return self.resolve_path(self.brain_vault_path)

    @property
    def storage_root(self) -> Path:
        return self.resolve_path(self.storage_path)

    @property
    def backup_root(self) -> Path:
        return self.resolve_path(self.backup_path)

    @property
    def effective_anthropic_key(self) -> str:
        """ANTHROPIC_API_KEY; AI_API_KEY dipakai bila AI_PROVIDER=anthropic dan key khusus kosong."""
        key = self.anthropic_api_key.get_secret_value()
        if not key and self.ai_provider.strip().lower() == "anthropic":
            key = self.ai_api_key.get_secret_value()
        return key

    @property
    def effective_gemini_key(self) -> str:
        """GEMINI_API_KEY; AI_API_KEY dipakai bila AI_PROVIDER=gemini dan key khusus kosong."""
        key = self.gemini_api_key.get_secret_value()
        if not key and self.ai_provider.strip().lower() == "gemini":
            key = self.ai_api_key.get_secret_value()
        return key

    @property
    def log_path(self) -> Path:
        return self.resolve_path(self.log_dir)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def secret_values(self) -> list[str]:
        """Nilai rahasia yang harus disensor dari log."""
        values = [
            self.jwt_secret.get_secret_value(),
            self.encryption_key.get_secret_value(),
            self.ai_api_key.get_secret_value(),
            self.anthropic_api_key.get_secret_value(),
            self.gemini_api_key.get_secret_value(),
            self.youtube_client_secret.get_secret_value(),
            self.netlify_auth_token.get_secret_value(),
        ]
        return [v for v in values if len(v) >= 6]


@lru_cache
def get_settings() -> Settings:
    return Settings()
