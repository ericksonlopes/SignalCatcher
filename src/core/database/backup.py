import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from requests import RequestException

from src.core.config.settings import settings
from src.core.logger.logger import logger
from src.modules.youtube.infrastructure.services.drive_storage import DriveStorage
from src.modules.youtube.infrastructure.services.storage_files import StorageFiles


def _archive_name(now: datetime) -> str:
    local = now.astimezone(ZoneInfo("America/Sao_Paulo")) - timedelta(hours=3)
    sunday = local.date() - timedelta(days=(local.weekday() + 1) % 7)
    return f"postgres-week-{sunday.isoformat()}.dump"


def _run_postgres_client(
    command: list[str], timeout: int, env: dict[str, str] | None = None
) -> None:
    result = subprocess.run(
        command,
        env=env,
        timeout=timeout,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed: {result.stderr.strip()[:1500]}")


def _dump_database(path: Path) -> None:
    env = {
        **os.environ,
        "PGHOST": settings.POSTGRES_HOST,
        "PGPORT": str(settings.POSTGRES_PORT),
        "PGUSER": settings.POSTGRES_USER,
        "PGPASSWORD": settings.POSTGRES_PASSWORD,
        "PGDATABASE": settings.POSTGRES_DATABASE,
        "PGCONNECT_TIMEOUT": "10",
    }
    _run_postgres_client(
        [
            "pg_dump",
            "--no-password",
            "--format=custom",
            "--lock-wait-timeout=30s",
            "--file",
            str(path),
        ],
        timeout=3600,
        env=env,
    )
    _run_postgres_client(["pg_restore", "--list", str(path)], timeout=60)


def backup_postgres_to_drive() -> None:
    name = _archive_name(datetime.now(timezone.utc))
    drive = DriveStorage(
        settings.GOOGLE_DRIVE_CREDENTIALS_PATH, settings.POSTGRES_BACKUP_DRIVE_FOLDER_ID
    )
    try:
        drive.inspect()
        existing = drive.find_archive(name)
        if existing:
            checksum = existing.get("appProperties", {}).get("archive_md5")
            if checksum and existing.get("md5Checksum") == checksum:
                logger.info(f"PostgreSQL backup already verified: {name}")
                return
            raise RuntimeError(f"Drive archive {name} failed checksum verification.")

        with TemporaryDirectory(prefix="signalcatcher-postgres-") as directory:
            path = Path(directory) / name
            _dump_database(path)
            checksum = StorageFiles.checksum(path)
            uploaded = drive.upload_archive(path, checksum)
            if uploaded.get("md5Checksum") != checksum or int(uploaded.get("size", -1)) != (
                path.stat().st_size
            ):
                raise RuntimeError(f"Drive upload of {name} failed size/checksum verification.")
        logger.info(f"PostgreSQL backup uploaded and verified: {name}")
    except RequestException:
        raise RuntimeError("Google Drive connection failed while backing up PostgreSQL.") from None
    finally:
        drive.session.close()
