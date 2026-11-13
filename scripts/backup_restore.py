"""Database and persistent storage backup and restore utility.

Supports local operational maintenance, crash recovery, and disaster recovery.
"""
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path


def backup_system(backup_dir: Path = Path("backups")) -> Path:
    """Create a compressed archive containing app.db and data/storage/."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive_path = backup_dir / f"backup_{timestamp}.tar.gz"

    with tarfile.open(archive_path, "w:gz") as tar:
        db_path = Path("data/app.db")
        if db_path.exists():
            tar.add(db_path, arcname="app.db")

        storage_dir = Path("data/storage")
        if storage_dir.exists():
            tar.add(storage_dir, arcname="storage")

    print(f"System backup created successfully: {archive_path}")
    return archive_path


def restore_system(archive_path: Path) -> None:
    """Restore database and storage from a backup archive."""
    if not archive_path.exists():
        raise FileNotFoundError(f"Backup archive not found: {archive_path}")

    with tarfile.open(archive_path, "r:gz") as tar:
        # Extract safely
        for member in tar.getmembers():
            if member.name.startswith("/") or ".." in member.name:
                raise ValueError(f"Malicious archive path: {member.name}")

            if member.name == "app.db":
                Path("data").mkdir(parents=True, exist_ok=True)
                tar.extract(member, path="data")
            elif member.name.startswith("storage"):
                tar.extract(member, path="data")

    print(f"System restored successfully from {archive_path}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "restore" and len(sys.argv) > 2:
        restore_system(Path(sys.argv[2]))
    else:
        backup_system()

