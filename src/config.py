"""Configuration loader for MyWhoosh2Garmin service."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


@dataclass
class Config:
    """Application configuration."""

    # MyWhoosh credentials
    mywhoosh_email: str
    mywhoosh_password: str

    # Garmin Connect credentials & tokens
    garmin_username: Optional[str] = None
    garmin_password: Optional[str] = None
    garmin_token_dir: Optional[Path] = None

    # Service sync parameters
    data_dir: Optional[Path] = None
    mywhoosh_token_dir: Optional[Path] = None
    mywhoosh_device_id: Optional[str] = None

    # Service sync parameters
    sync_interval_minutes: int = 60
    sync_batch_size: int = 10
    check_duplicates: bool = True
    duplicate_threshold_hours: int = 2

    # FIT enhancement settings
    spoof_garmin_device: bool = True
    device_product_id: int = 3927  # Garmin Edge 1040
    device_software_version: float = 27.10
    athlete_ftp: float = 0.0

    # Operational settings
    log_level: str = "INFO"

    # Webhook server for Home Assistant and external on-demand triggers
    webhook_enabled: bool = True
    webhook_host: str = "0.0.0.0"
    webhook_port: int = 8080
    webhook_token: str = ""

    def __post_init__(self) -> None:
        if self.data_dir is None:
            self.data_dir = Path("data")
        if self.garmin_token_dir is None:
            self.garmin_token_dir = self.data_dir / "garmin_tokens"
        if self.mywhoosh_token_dir is None:
            self.mywhoosh_token_dir = self.data_dir / "mywhoosh_tokens"

    @classmethod
    def from_env(cls) -> "Config":
        """Load configuration from environment variables."""
        mywhoosh_email = os.getenv("MYWHOOSH_EMAIL", "").strip()
        mywhoosh_password = os.getenv("MYWHOOSH_PASSWORD", "").strip()

        if not mywhoosh_email or not mywhoosh_password:
            raise ValueError(
                "MYWHOOSH_EMAIL and MYWHOOSH_PASSWORD environment variables are required."
            )

        garmin_username = os.getenv("GARMIN_USERNAME", "").strip() or None
        garmin_password = os.getenv("GARMIN_PASSWORD", "").strip() or None

        # Resolve Data directory first
        data_dir_env = os.getenv("DATA_DIR", "").strip()
        if data_dir_env:
            data_dir = Path(os.path.expanduser(data_dir_env))
        elif Path("/data").exists() and os.access("/data", os.W_OK):
            data_dir = Path("/data")
        else:
            data_dir = Path("./data")

        try:
            data_dir.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            data_dir = Path("./data")
            data_dir.mkdir(parents=True, exist_ok=True)

        # Resolve Garmin token directory (defaults to inside data_dir)
        token_dir_env = os.getenv("GARMIN_TOKEN_DIR", "").strip()
        if token_dir_env:
            garmin_token_dir = Path(os.path.expanduser(token_dir_env))
        else:
            garmin_token_dir = data_dir / "garmin_tokens"

        try:
            garmin_token_dir.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            garmin_token_dir = data_dir / "garmin_tokens"
            garmin_token_dir.mkdir(parents=True, exist_ok=True)

        # Resolve MyWhoosh token directory (defaults to inside data_dir)
        mywhoosh_token_dir_env = os.getenv("MYWHOOSH_TOKEN_DIR", "").strip()
        if mywhoosh_token_dir_env:
            mywhoosh_token_dir = Path(os.path.expanduser(mywhoosh_token_dir_env))
        else:
            mywhoosh_token_dir = data_dir / "mywhoosh_tokens"

        try:
            mywhoosh_token_dir.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            mywhoosh_token_dir = data_dir / "mywhoosh_tokens"
            mywhoosh_token_dir.mkdir(parents=True, exist_ok=True)

        mywhoosh_device_id = os.getenv("MYWHOOSH_DEVICE_ID", "").strip() or None

        # Automatically copy existing host tokens from ~/.garminconnect if token dir is empty
        try:
            user_tokens_dir = Path(os.path.expanduser("~/.garminconnect"))
            if user_tokens_dir.exists() and not any(garmin_token_dir.iterdir()):
                import shutil
                for item in user_tokens_dir.iterdir():
                    if item.is_file():
                        shutil.copy2(item, garmin_token_dir / item.name)
        except Exception:
            pass

        sync_interval = int(os.getenv("SYNC_INTERVAL_MINUTES", "60"))
        sync_batch = int(os.getenv("SYNC_BATCH_SIZE", "10"))
        check_dups = os.getenv("CHECK_DUPLICATES", "true").lower() in ("true", "1", "yes")
        dup_threshold = int(os.getenv("DUPLICATE_THRESHOLD_HOURS", "2"))

        spoof_device = os.getenv("SPOOF_GARMIN_DEVICE", "true").lower() in ("true", "1", "yes")
        device_product = int(os.getenv("DEVICE_PRODUCT_ID", "3927"))
        device_sw = float(os.getenv("DEVICE_SOFTWARE_VERSION", "27.10"))
        ftp = float(os.getenv("ATHLETE_FTP", "0.0"))

        log_level = os.getenv("LOG_LEVEL", "INFO").upper()

        webhook_enabled = os.getenv("WEBHOOK_ENABLED", "true").lower() in ("true", "1", "yes")
        webhook_host = os.getenv("WEBHOOK_HOST", "0.0.0.0").strip() or "0.0.0.0"
        webhook_port = int(os.getenv("WEBHOOK_PORT", "8080"))
        webhook_token = os.getenv("WEBHOOK_TOKEN", os.getenv("SYNC_WEBHOOK_TOKEN", "")).strip()

        return cls(
            mywhoosh_email=mywhoosh_email,
            mywhoosh_password=mywhoosh_password,
            mywhoosh_token_dir=mywhoosh_token_dir,
            mywhoosh_device_id=mywhoosh_device_id,
            garmin_username=garmin_username,
            garmin_password=garmin_password,
            garmin_token_dir=garmin_token_dir,
            data_dir=data_dir,
            sync_interval_minutes=sync_interval,
            sync_batch_size=sync_batch,
            check_duplicates=check_dups,
            duplicate_threshold_hours=dup_threshold,
            spoof_garmin_device=spoof_device,
            device_product_id=device_product,
            device_software_version=device_sw,
            athlete_ftp=ftp,
            log_level=log_level,
            webhook_enabled=webhook_enabled,
            webhook_host=webhook_host,
            webhook_port=webhook_port,
            webhook_token=webhook_token,
        )
