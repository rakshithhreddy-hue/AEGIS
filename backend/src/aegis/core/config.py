"""Application configuration scoped to the AEGIS root."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from aegis.core.paths import ensure_dir, ensure_within_root, get_aegis_root


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AEGIS_",
        env_file=".env",
        extra="ignore",
    )

    root: Path = get_aegis_root()
    device: str = "auto"  # auto | cpu | cuda
    max_upload_mb: int = 25
    max_image_pixels: int = 40_000_000
    min_image_dim: int = 32
    max_image_dim: int = 10_000
    max_concurrency: int = 1
    default_inspect_size: int = 256
    supervised_model_version: str = "v6"  # v6 | v5 | v4 | v3 | v2 | v1 | auto
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://frontend-iota-five-80.vercel.app",
    ]

    @property
    def data_dir(self) -> Path:
        return ensure_dir(self.root / "data", root=self.root)

    @property
    def uploads_dir(self) -> Path:
        return ensure_dir(self.data_dir / "uploads", root=self.root)

    @property
    def derived_dir(self) -> Path:
        return ensure_dir(self.data_dir / "derived", root=self.root)

    @property
    def models_dir(self) -> Path:
        return ensure_dir(self.data_dir / "models", root=self.root)

    @property
    def features_dir(self) -> Path:
        return ensure_dir(self.data_dir / "features", root=self.root)

    @property
    def reports_dir(self) -> Path:
        return ensure_dir(self.data_dir / "reports", root=self.root)

    @property
    def db_dir(self) -> Path:
        return ensure_dir(self.data_dir / "db", root=self.root)

    @property
    def logs_dir(self) -> Path:
        return ensure_dir(self.root / "logs", root=self.root)

    @property
    def db_path(self) -> Path:
        return ensure_within_root(self.db_dir / "aegis.db", root=self.root)

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
