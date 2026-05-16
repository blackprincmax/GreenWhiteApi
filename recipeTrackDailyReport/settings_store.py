from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path

from report_config import PROJECT_DIR, REGION_REPORT_ROWS


EDITABLE_FIELDS = ("display", "representative", "plan")


def settings_path() -> Path:
    return Path(os.getenv("REPORT_SETTINGS_PATH", PROJECT_DIR / "report_settings.json"))


def default_rows() -> list[dict]:
    return deepcopy(REGION_REPORT_ROWS)


def load_overrides() -> dict[str, dict]:
    path = settings_path()
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        return {}
    rows = data.get("rows", {})
    return rows if isinstance(rows, dict) else {}


def load_report_rows() -> list[dict]:
    rows = default_rows()
    overrides = load_overrides()
    for row in rows:
        saved = overrides.get(str(row["number"]), {})
        if not isinstance(saved, dict):
            continue
        for field in EDITABLE_FIELDS:
            if field in saved:
                row[field] = saved[field]
    return rows


def save_report_rows(form_data) -> None:
    rows = default_rows()
    saved_rows: dict[str, dict] = {}
    for row in rows:
        number = row["number"]
        display = (form_data.get(f"display_{number}") or "").strip()
        representative = (form_data.get(f"representative_{number}") or "").strip()
        plan_raw = (form_data.get(f"plan_{number}") or "0").strip()

        try:
            plan = int(plan_raw)
        except ValueError as exc:
            raise ValueError(f"Plan for row {number} must be a whole number.") from exc
        if plan < 0:
            raise ValueError(f"Plan for row {number} cannot be negative.")
        if not display:
            raise ValueError(f"Region name for row {number} cannot be empty.")

        saved_rows[str(number)] = {
            "display": display,
            "representative": representative,
            "plan": plan,
        }

    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump({"rows": saved_rows}, file, ensure_ascii=False, indent=2)
        file.write("\n")
    temp_path.replace(path)
