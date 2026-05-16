from __future__ import annotations

import os
from pathlib import Path
import subprocess
from datetime import datetime

from report_config import PROJECT_DIR


TRUE_VALUES = {"1", "true", "yes", "on"}


def sync_remote_db_if_enabled() -> str | None:
    enabled = os.getenv("REMOTE_DB_SYNC", "").strip().lower() in TRUE_VALUES
    if not enabled:
        return None

    source = os.getenv("REMOTE_DB_SOURCE", "").strip()
    if not source:
        raise RuntimeError("REMOTE_DB_SYNC is enabled, but REMOTE_DB_SOURCE is empty.")

    local_path = Path(
        os.getenv("REMOTE_DB_LOCAL_PATH", str(PROJECT_DIR / "data" / "remote_db.sqlite3"))
    )
    timeout = int(os.getenv("REMOTE_DB_SYNC_TIMEOUT", "120"))
    local_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    request_path = local_path.with_name(f"{local_path.stem}_{stamp}{local_path.suffix}")

    result = subprocess.run(
        ["scp", "-q", source, str(request_path)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "unknown scp error"
        raise RuntimeError(f"Could not sync remote database: {message}")

    os.environ["RECIPE_TRACK_DB_PATH"] = str(request_path)
    cleanup_old_remote_copies(local_path, keep=request_path)
    return f"База обновлена с сервера: {source}"


def cleanup_old_remote_copies(base_path: Path, keep: Path) -> None:
    pattern = f"{base_path.stem}_*{base_path.suffix}"
    copies = sorted(base_path.parent.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    for old_path in copies[5:]:
        if old_path == keep:
            continue
        try:
            old_path.unlink()
        except OSError:
            pass
