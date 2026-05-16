from __future__ import annotations

import json
import os
import re
import shutil
import ssl
import uuid
from copy import copy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen as real_urlopen

from flask import Flask, redirect, render_template_string, request, send_file, url_for
from openpyxl import load_workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

import fetch_visits as fv


PROJECT_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = PROJECT_DIR / "new_sample.xlsx"
USERS_PATH = PROJECT_DIR / "visit_users.json"
REGIONS_PATH = PROJECT_DIR / "visit_regions.json"
RESPONSES_DIR = PROJECT_DIR / "responses"
OUTPUTS_DIR = PROJECT_DIR / "outputs"

DEFAULT_FILIAL_ID = "10203465"
SPECIAL_FILIAL_ID = "18676009"
DOCTOR_FILIAL_ID = "10717212"
DEFAULT_PROJECT_CODE = "trade"
DEFAULT_USERNAME = "admin@jnslabs"

WEEKDAYS = [
    ("monday", "Dushanba"),
    ("tuesday", "Seshanba"),
    ("wednesday", "Chorshanba"),
    ("thursday", "Payshanba"),
    ("friday", "Juma"),
    ("saturday", "Shanba"),
    ("sunday", "Yakshanba"),
]

SPECIAL_USER_RULES = {
    "сайфуллаева зарнигор": ("Тошкент", SPECIAL_FILIAL_ID),
    "зарнигор": ("Тошкент", SPECIAL_FILIAL_ID),
    "хамрокулова обида": ("Тошкент", SPECIAL_FILIAL_ID),
    "хамракулова обида": ("Тошкент", SPECIAL_FILIAL_ID),
    "мерчендайзер 2": ("Тошкент", SPECIAL_FILIAL_ID),
    "машарибов жамшид": ("Хоразм -Нукус", SPECIAL_FILIAL_ID),
}

USER_NAME_ALIASES = {
    "хамрокулова обида": "Хамрокулова Обида",
    "хамракулова обида": "Хамрокулова Обида",
    "мерчендайзер 2": "Хамрокулова Обида",
}

FILIAL_CHOICES = [
    (DEFAULT_FILIAL_ID, "10203465"),
    (SPECIAL_FILIAL_ID, "18676009"),
    (DOCTOR_FILIAL_ID, "10717212"),
]

RED_FILL = PatternFill(fill_type="solid", fgColor="FFFF0000")
YELLOW_FILL = PatternFill(fill_type="solid", fgColor="FFFFFF00")

app = Flask(__name__)


@dataclass
class UserStats:
    planned: int = 0
    unplanned: int = 0
    doctor: int = 0
    first_visit: datetime | None = None
    last_visit_end: datetime | None = None
    room_prefix: str = ""


def patch_ssl_for_fetch() -> None:
    insecure_context = ssl._create_unverified_context()

    def urlopen_with_fallback(url_request: Any, timeout: int = 90) -> Any:
        try:
            return real_urlopen(url_request, timeout=timeout)
        except URLError as exc:
            if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
                raise
            return real_urlopen(url_request, timeout=timeout, context=insecure_context)

    fv.urlopen = urlopen_with_fallback


patch_ssl_for_fetch()


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return fallback


def clean_plan(value: Any) -> int:
    try:
        return max(0, int(str(value or "0").replace(" ", "").replace(",", "")))
    except ValueError:
        return 0


def user_id_for(name: str, region: str) -> str:
    raw = f"{region}|{canonical_source_key(name)}"
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", fv.simplify_key(raw)).strip("_")
    return slug or uuid.uuid5(uuid.NAMESPACE_URL, fv.simplify_key(raw)).hex


def special_rule_for(name: str) -> tuple[str | None, str | None]:
    keys = {
        fv.manager_key(name),
        fv.simplify_key(name),
        canonical_source_key(name),
        fv.simplify_key(canonical_name(name)),
    }
    for key in keys:
        if key in SPECIAL_USER_RULES:
            return SPECIAL_USER_RULES[key]
    return None, None


def template_blocks() -> list[dict[str, Any]]:
    wb = load_workbook(TEMPLATE_PATH, data_only=False)
    ws = wb[wb.sheetnames[0]]
    blocks: list[dict[str, Any]] = []
    current_region = ""
    current_order = 1

    for row_idx in range(1, ws.max_row + 1):
        row_text = " ".join(str(ws.cell(row_idx, col).value or "") for col in range(1, ws.max_column + 1))
        first_value = str(ws.cell(row_idx, 2).value or "").strip()
        if first_value and "Менеджер" not in row_text and "ИТОГО" not in row_text and ws.cell(row_idx, 3).value in (None, ""):
            next_text = " ".join(str(ws.cell(row_idx + 1, col).value or "") for col in range(1, ws.max_column + 1)) if row_idx < ws.max_row else ""
            if "Менеджер" in next_text:
                current_region = first_value
                current_order = 1
                blocks.append({"region": current_region, "title_row": row_idx, "header_row": row_idx + 1})
                continue
        if not current_region:
            continue
        manager = ws.cell(row_idx, 3).value
        manager_text = str(manager or "").strip()
        if not manager_text or manager_text == "Менеджер" or "ИТОГО" in manager_text.upper():
            continue
        if isinstance(ws.cell(row_idx, 2).value, int):
            blocks[-1].setdefault("users", []).append(
                {
                    "name": manager_text,
                    "plan": clean_plan(ws.cell(row_idx, 4).value),
                    "order": current_order,
                }
            )
            current_order += 1
    return blocks


def initial_regions() -> list[dict[str, Any]]:
    return [{"id": user_id_for(block["region"], "region"), "name": block["region"], "order": index + 1} for index, block in enumerate(template_blocks())]


def load_regions() -> list[dict[str, Any]]:
    regions = load_json(REGIONS_PATH, [])
    if not regions:
        regions = initial_regions()
        save_json(REGIONS_PATH, regions)
    return sorted(regions, key=lambda item: int(item.get("order") or 0))


def initial_users() -> list[dict[str, Any]]:
    users: list[dict[str, Any]] = []
    for block in template_blocks():
        region = block["region"]
        for item in block.get("users", []):
            name = canonical_name(item["name"])
            mapped_region, filial_id = special_rule_for(name)
            final_region = mapped_region or region
            final_filial = filial_id or DEFAULT_FILIAL_ID
            user = {
                "id": user_id_for(name, final_region),
                "name": name,
                "source_key": canonical_source_key(name),
                "region": final_region,
                "filial_id": final_filial,
                "plans": {key: clean_plan(item.get("plan")) for key, _label in WEEKDAYS},
                "order": int(item.get("order") or 0),
            }
            users.append(user)
    return users


def normalize_user_records(users: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    merged: dict[str, dict[str, Any]] = {}
    for user in users:
        name = canonical_name(str(user.get("name") or user.get("source_key") or ""))
        if not name:
            continue
        mapped_region, mapped_filial = special_rule_for(name)
        region = mapped_region or str(user.get("region") or "")
        filial_id = mapped_filial or str(user.get("filial_id") or DEFAULT_FILIAL_ID)
        user_id = user_id_for(name, region)
        source_key = canonical_source_key(name)
        order = int(user.get("order") or 9999)
        plans = {key: clean_plan((user.get("plans") or {}).get(key)) for key, _label in WEEKDAYS}

        if user_id not in merged:
            merged[user_id] = {
                "id": user_id,
                "name": name,
                "source_key": source_key,
                "region": region,
                "filial_id": filial_id,
                "plans": plans,
                "order": order,
            }
            continue

        current = merged[user_id]
        current["order"] = min(int(current.get("order") or 9999), order)
        current_plans = current.setdefault("plans", {})
        for key, value in plans.items():
            current_plans[key] = max(clean_plan(current_plans.get(key)), value)

    normalized = sorted(merged.values(), key=lambda item: (str(item.get("region") or ""), int(item.get("order") or 9999), fv.simplify_key(item.get("name"))))
    before = json.dumps(users, ensure_ascii=False, sort_keys=True)
    after = json.dumps(normalized, ensure_ascii=False, sort_keys=True)
    return normalized, before != after


def load_users() -> list[dict[str, Any]]:
    users = load_json(USERS_PATH, [])
    if not users:
        users = initial_users()
        save_users(users)
    else:
        users, changed = normalize_user_records(users)
        if changed:
            save_json(USERS_PATH, users)
    return sorted(users, key=lambda item: (str(item.get("region") or ""), int(item.get("order") or 9999), fv.simplify_key(item.get("name"))))


def save_users(users: list[dict[str, Any]]) -> None:
    normalized, _changed = normalize_user_records(users)
    save_json(USERS_PATH, normalized)


def weekday_key(report_date: date) -> str:
    return WEEKDAYS[report_date.weekday()][0]


def plan_for_report_date(user: dict[str, Any], report_date: date) -> int:
    return clean_plan((user.get("plans") or {}).get(weekday_key(report_date)))


def parse_html_date(value: str) -> date:
    value = (value or "").strip()
    if "-" in value:
        return datetime.strptime(value, "%Y-%m-%d").date()
    return datetime.strptime(value, "%d.%m.%Y").date()


def response_path(report_date: date, filial_id: str) -> Path:
    return RESPONSES_DIR / f"visits_{report_date:%Y%m%d}_filial_{filial_id}.json"


def fetch_response(report_date: date, filial_id: str, username: str, password: str, project_code: str) -> Any:
    date_text = report_date.strftime("%d.%m.%Y")
    raw = fv.request_visits(username, password, date_text, filial_id, project_code)
    save_json(response_path(report_date, filial_id), raw)
    return raw


def canonical_name(name: str) -> str:
    if not name:
        return ""
    keys = (
        fv.normalize_text(name),
        fv.simplify_key(name),
        fv.manager_key(name),
        fv.simplify_key(fv.manager_key(name)),
    )
    for key in keys:
        if key in USER_NAME_ALIASES:
            return USER_NAME_ALIASES[key]
    alias = fv.MANAGER_ALIASES.get(fv.normalize_text(name)) or fv.MANAGER_ALIASES.get(fv.simplify_key(name))
    if alias and alias != name:
        return canonical_name(alias)
    return str(name).strip()


def canonical_source_key(name: str) -> str:
    return fv.manager_key(canonical_name(name))


def update_timing(stats: UserStats, row: dict[str, Any], dt: datetime | None) -> None:
    if dt and (stats.first_visit is None or dt < stats.first_visit):
        stats.first_visit = dt
    end_dt = fv.visit_end_datetime(row)
    if end_dt is None and dt is not None:
        end_dt = dt + fv.parse_duration(row)
    if end_dt and (stats.last_visit_end is None or end_dt > stats.last_visit_end):
        stats.last_visit_end = end_dt
    prefix = fv.room_prefix(row)
    if prefix and not stats.room_prefix:
        stats.room_prefix = prefix


def update_regular_visit_counts(stats: UserStats, row: dict[str, Any]) -> None:
    if fv.is_doctor_visit(row):
        stats.doctor += 1
    elif fv.is_unplanned_visit(row):
        stats.unplanned += 1
    elif fv.is_planned_visit(row):
        stats.planned += 1
    else:
        stats.unplanned += 1


def ensure_user_for_api_name(users: list[dict[str, Any]], region: str, name: str, filial_id: str) -> dict[str, Any]:
    display_name = canonical_name(name)
    source_key = canonical_source_key(display_name)
    for user in users:
        if str(user.get("source_key") or "") == source_key:
            return user
    mapped_region, mapped_filial = special_rule_for(display_name)
    final_region = mapped_region or region
    final_filial = mapped_filial or filial_id
    new_user = {
        "id": user_id_for(display_name, final_region),
        "name": display_name,
        "source_key": source_key,
        "region": final_region,
        "filial_id": final_filial,
        "plans": {key: 0 for key, _label in WEEKDAYS},
        "order": 9999,
    }
    users.append(new_user)
    return new_user


def aggregate_for_report(report_date: date, username: str, password: str, project_code: str) -> tuple[list[dict[str, Any]], dict[str, UserStats]]:
    users = load_users()
    stats: dict[str, UserStats] = {str(user["id"]): UserStats() for user in users}
    users_by_filial_key: dict[tuple[str, str], dict[str, Any]] = {}
    users_by_key: dict[str, dict[str, Any]] = {}
    for user in users:
        key = canonical_source_key(str(user.get("name") or user.get("source_key") or ""))
        user["source_key"] = key
        users_by_filial_key[(str(user.get("filial_id") or DEFAULT_FILIAL_ID), key)] = user
        users_by_key[key] = user

    regular_filials = sorted({str(user.get("filial_id") or DEFAULT_FILIAL_ID) for user in users if str(user.get("filial_id") or DEFAULT_FILIAL_ID) != DOCTOR_FILIAL_ID})

    for filial_id in regular_filials:
        raw = fetch_response(report_date, filial_id, username, password, project_code)
        rows = fv.flatten_rows(raw)
        for row in rows:
            dt = fv.visit_datetime(row)
            if dt and dt.date() != report_date:
                continue
            api_name = canonical_name(fv.response_manager_name(row))
            if not api_name:
                continue
            source_key = canonical_source_key(api_name)
            region = fv.region_for_row(row)
            user = users_by_filial_key.get((filial_id, source_key)) or users_by_key.get(source_key)
            if user is None:
                user = ensure_user_for_api_name(users, region, api_name, filial_id)
                users_by_key[str(user["source_key"])] = user
                users_by_filial_key[(str(user["filial_id"]), str(user["source_key"]))] = user
                stats[str(user["id"])] = UserStats()
            item = stats.setdefault(str(user["id"]), UserStats())
            update_regular_visit_counts(item, row)
            update_timing(item, row, dt)

    raw = fetch_response(report_date, DOCTOR_FILIAL_ID, username, password, project_code)
    for row in fv.flatten_rows(raw):
        dt = fv.visit_datetime(row)
        if dt and dt.date() != report_date:
            continue
        api_name = canonical_name(fv.response_manager_name(row))
        if not api_name:
            continue
        source_key = canonical_source_key(api_name)
        region = fv.region_for_row(row)
        user = users_by_key.get(source_key)
        if user is None:
            user = ensure_user_for_api_name(users, region, api_name, DOCTOR_FILIAL_ID)
            users_by_key[str(user["source_key"])] = user
            stats[str(user["id"])] = UserStats()
        item = stats.setdefault(str(user["id"]), UserStats())
        item.doctor += 1
        update_timing(item, row, dt)

    save_users(users)
    return load_users(), stats


def copy_cell_style(target: Any, source: Any) -> None:
    target._style = copy(source._style)
    if source.has_style:
        target.font = copy(source.font)
        target.fill = copy(source.fill)
        target.border = copy(source.border)
        target.alignment = copy(source.alignment)
        target.number_format = source.number_format
        target.protection = copy(source.protection)


def apply_fill(cell: Any, fill: PatternFill | None) -> None:
    if fill is not None:
        cell.fill = copy(fill)


def percent_fill(planned: int, plan: int) -> PatternFill | None:
    if plan <= 0:
        return None
    ratio = planned / plan
    if ratio < 0.8:
        return RED_FILL
    if ratio < 1:
        return YELLOW_FILL
    return None


def first_visit_fill(value: datetime | None) -> PatternFill | None:
    if value and value.time() > time(10, 1, 0):
        return YELLOW_FILL
    return None


def duration_delta(item: UserStats) -> timedelta:
    if item.first_visit and item.last_visit_end and item.last_visit_end >= item.first_visit:
        return item.last_visit_end - item.first_visit
    return timedelta()


def duration_fill(delta: timedelta) -> PatternFill | None:
    hours = delta.total_seconds() / 3600
    if hours <= 0:
        return None
    if hours < 5:
        return RED_FILL
    if hours < 6:
        return YELLOW_FILL
    return None


def header_columns(ws: Any, header_row: int) -> dict[str, int]:
    columns: dict[str, int] = {}
    for col in range(1, ws.max_column + 1):
        text = fv.normalize_text(ws.cell(header_row, col).value)
        if text == "№" or text == "no":
            columns["number"] = col
        elif "менеджер" in text:
            columns["manager"] = col
        elif "план" in text and "количество" in text:
            columns["plan"] = col
        elif "первого" in text:
            columns["first_time"] = col
        elif "время" in text and "выполнение" in text:
            columns["duration"] = col
        elif "%" in str(ws.cell(header_row, col).value or "") or "выполнение" in text:
            columns["percent"] = col
        elif "доктор" in text:
            columns["doctor"] = col
        elif "внеплан" in text:
            columns["unplanned"] = col
        elif "плановый" in text:
            columns["planned"] = col
        elif "аудио" in text:
            columns["audio"] = col
        elif "фото" in text:
            columns["photo"] = col
    return columns


def sample_style_rows(ws: Any) -> dict[str, int]:
    title_row = next(row for row in range(1, ws.max_row + 1) if ws.cell(row, 2).value and ws.cell(row + 1, 3).value == "Менеджер")
    header_row = title_row + 1
    body_row = header_row + 1
    total_row = next(row for row in range(body_row, ws.max_row + 1) if "ИТОГО" in str(ws.cell(row, 2).value or ""))
    return {"title": title_row, "header": header_row, "body": body_row, "total": total_row}


def build_workbook(output_path: Path, report_date: date, users: list[dict[str, Any]], stats: dict[str, UserStats]) -> None:
    wb = load_workbook(TEMPLATE_PATH)
    ws = wb[wb.sheetnames[0]]
    for merged_range in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(merged_range))

    rows = sample_style_rows(ws)
    columns = header_columns(ws, rows["header"])
    first_col = min(columns.values())
    last_col = max(columns.values())

    title_styles = {col: copy(ws.cell(rows["title"], col)) for col in range(first_col, last_col + 1)}
    header_styles = {col: copy(ws.cell(rows["header"], col)) for col in range(first_col, last_col + 1)}
    body_styles = {col: copy(ws.cell(rows["body"], col)) for col in range(first_col, last_col + 1)}
    total_styles = {col: copy(ws.cell(rows["total"], col)) for col in range(first_col, last_col + 1)}
    title_height = ws.row_dimensions[rows["title"]].height
    header_height = ws.row_dimensions[rows["header"]].height
    body_height = ws.row_dimensions[rows["body"]].height
    total_height = ws.row_dimensions[rows["total"]].height
    header_values = [ws.cell(rows["header"], col).value for col in range(first_col, last_col + 1)]
    normal_fill = copy(body_styles[columns["manager"]].fill)
    template_freeze = ws.freeze_panes

    regions = load_regions()
    region_names = [str(region["name"]) for region in regions]
    grouped: dict[str, list[dict[str, Any]]] = {region: [] for region in region_names}
    for user in users:
        grouped.setdefault(str(user.get("region") or ""), []).append(user)

    ws.delete_rows(1, ws.max_row)
    current_row = rows["title"]

    for region_index, region_name in enumerate(region_names):
        if title_height:
            ws.row_dimensions[current_row].height = title_height
        for col in range(first_col, last_col + 1):
            copy_cell_style(ws.cell(current_row, col), title_styles[col])
        ws.cell(current_row, first_col).value = region_name
        ws.merge_cells(start_row=current_row, start_column=first_col, end_row=current_row, end_column=last_col)
        current_row += 1

        header_row = current_row
        if header_height:
            ws.row_dimensions[header_row].height = header_height
        for col in range(first_col, last_col + 1):
            copy_cell_style(ws.cell(header_row, col), header_styles[col])
            ws.cell(header_row, col).value = header_values[col - first_col]
        current_row += 1

        region_users = sorted(grouped.get(region_name, []), key=lambda item: (int(item.get("order") or 9999), fv.simplify_key(item.get("name"))))
        body_count = max(1, len(region_users))
        body_start = current_row
        for offset in range(body_count):
            row_idx = current_row
            if body_height:
                ws.row_dimensions[row_idx].height = body_height
            for col in range(first_col, last_col + 1):
                copy_cell_style(ws.cell(row_idx, col), body_styles[col])
            if offset < len(region_users):
                user = region_users[offset]
                item = stats.get(str(user.get("id")), UserStats())
                plan = plan_for_report_date(user, report_date)
                ws.cell(row_idx, columns["number"]).value = offset + 1
                ws.cell(row_idx, columns["manager"]).value = user.get("name")
                ws.cell(row_idx, columns["plan"]).value = plan
                ws.cell(row_idx, columns["planned"]).value = item.planned
                ws.cell(row_idx, columns["doctor"]).value = item.doctor
                ws.cell(row_idx, columns["unplanned"]).value = item.unplanned

                percent_cell = ws.cell(row_idx, columns["percent"])
                percent_cell.fill = copy(normal_fill)
                percent_cell.value = f'=IF({ws.cell(row_idx, columns["plan"]).coordinate}>0,{ws.cell(row_idx, columns["planned"]).coordinate}/{ws.cell(row_idx, columns["plan"]).coordinate},"")'
                percent_cell.number_format = "0%"
                apply_fill(percent_cell, percent_fill(item.planned, plan))

                first_cell = ws.cell(row_idx, columns["first_time"])
                first_cell.fill = copy(normal_fill)
                first_cell.value = fv.format_visit_timestamp(item.first_visit)
                first_cell.number_format = "@"
                apply_fill(first_cell, first_visit_fill(item.first_visit))

                span = duration_delta(item)
                duration_cell = ws.cell(row_idx, columns["duration"])
                duration_cell.fill = copy(normal_fill)
                duration_cell.value = fv.format_duration_cyrillic(span)
                duration_cell.number_format = "@"
                apply_fill(duration_cell, duration_fill(span))
            current_row += 1

        total_row = current_row
        if total_height:
            ws.row_dimensions[total_row].height = total_height
        for col in range(first_col, last_col + 1):
            copy_cell_style(ws.cell(total_row, col), total_styles[col])
        ws.cell(total_row, first_col).value = "ИТОГО"
        body_end = total_row - 1
        for key in ("plan", "planned", "doctor", "unplanned"):
            col = columns[key]
            ws.cell(total_row, col).value = f"=SUM({ws.cell(body_start, col).coordinate}:{ws.cell(body_end, col).coordinate})"
        ws.cell(total_row, columns["percent"]).value = f'=IF({ws.cell(total_row, columns["plan"]).coordinate}>0,{ws.cell(total_row, columns["planned"]).coordinate}/{ws.cell(total_row, columns["plan"]).coordinate},"")'
        ws.cell(total_row, columns["percent"]).number_format = "0%"
        ws.cell(total_row, columns["first_time"]).value = ""
        ws.cell(total_row, columns["duration"]).value = ""
        ws.merge_cells(start_row=total_row, start_column=first_col, end_row=total_row, end_column=columns["manager"])
        current_row += 2

    ws.freeze_panes = template_freeze
    for col in range(1, ws.max_column + 1):
        letter = get_column_letter(col)
        if ws.column_dimensions[letter].width:
            continue
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)


def users_context() -> dict[str, Any]:
    users = load_users()
    regions = load_regions()
    planned_total = sum(sum(clean_plan(value) for value in (user.get("plans") or {}).values()) for user in users)
    special_count = sum(1 for user in users if str(user.get("filial_id")) == SPECIAL_FILIAL_ID)
    active_plan_users = sum(1 for user in users if sum(clean_plan(value) for value in (user.get("plans") or {}).values()) > 0)
    return {
        "users": users,
        "regions": regions,
        "weekdays": WEEKDAYS,
        "filials": FILIAL_CHOICES,
        "users_path": USERS_PATH,
        "users_filename": USERS_PATH.name,
        "planned_total": planned_total,
        "special_count": special_count,
        "active_plan_users": active_plan_users,
    }


BASE_CSS = """
:root {
  color-scheme: light;
  --green:#00a85a;
  --green-strong:#007b46;
  --mint:#e8f6ee;
  --yellow:#fff35c;
  --ink:#13251d;
  --muted:#687970;
  --line:#d8e4de;
  --line-strong:#9db2a7;
  --panel:#ffffff;
  --bg:#eef3f0;
  --soft:#f6faf8;
  --blue:#2563eb;
  --blue-soft:#e9f0ff;
  --shadow:0 18px 45px rgba(23, 42, 32, .12);
}
* { box-sizing: border-box; }
body {
  margin:0;
  background:
    linear-gradient(135deg, rgba(0,168,90,.08), transparent 26%),
    radial-gradient(circle at 88% 8%, rgba(37,99,235,.10), transparent 28%),
    var(--bg);
  color:var(--ink);
  font-family:"Segoe UI", Calibri, Tahoma, sans-serif;
  font-size:15px;
}
h1, h2, h3, table, button, input, select { font-family:inherit; }
header {
  display:flex;
  justify-content:space-between;
  align-items:center;
  gap:18px;
  padding:16px 28px;
  background:rgba(255,255,255,.92);
  border-bottom:1px solid var(--line);
  position:sticky;
  top:0;
  z-index:5;
  backdrop-filter: blur(12px);
}
h1 { margin:0; font-size:24px; letter-spacing:0; }
h2 { margin:0; font-size:22px; letter-spacing:0; }
h3 { margin:0; font-size:15px; color:var(--muted); font-weight:700; }
nav { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
a { color:var(--green-strong); font-weight:800; text-decoration:none; }
nav a {
  padding:9px 13px;
  border-radius:999px;
  background:#f3faf6;
  border:1px solid transparent;
}
nav a:hover { border-color:#b9d8c7; background:#eaf7f0; }
main { max-width:1500px; margin:24px auto; padding:0 22px 44px; }
.panel {
  background:rgba(255,255,255,.96);
  border:1px solid var(--line);
  border-radius:8px;
  box-shadow:var(--shadow);
  padding:20px;
  margin-bottom:18px;
}
.hero-panel {
  display:grid;
  grid-template-columns:minmax(280px, 1fr) auto;
  gap:20px;
  align-items:center;
  overflow:hidden;
}
.hero-panel .stats-grid { grid-column:1 / -1; margin-top:0; }
.page-kicker {
  margin:0 0 6px;
  color:var(--green-strong);
  font-size:12px;
  font-weight:900;
  letter-spacing:.12em;
  text-transform:uppercase;
}
.page-title { display:grid; gap:6px; }
.page-title p { margin:0; color:var(--muted); max-width:740px; line-height:1.5; }
.grid { display:grid; grid-template-columns: repeat(4, minmax(180px, 1fr)); gap:14px; align-items:end; }
label { display:grid; gap:7px; font-weight:750; color:#294137; }
input, select {
  width:100%;
  min-height:42px;
  padding:10px 12px;
  border:1px solid #c8d6cf;
  border-radius:7px;
  font:inherit;
  background:#fff;
  color:var(--ink);
  outline:none;
}
input:focus, select:focus {
  border-color:var(--green);
  box-shadow:0 0 0 3px rgba(0,168,90,.14);
}
button {
  border:0;
  background:var(--green);
  color:#fff;
  padding:11px 16px;
  border-radius:7px;
  cursor:pointer;
  font:inherit;
  font-weight:850;
  min-height:42px;
}
button:hover { background:var(--green-strong); }
button.secondary {
  background:#ffffff;
  color:#0b6738;
  border:1px solid #b9d2c4;
}
button.secondary:hover { background:#edf8f2; }
table { border-collapse:separate; border-spacing:0; width:100%; background:#fff; table-layout:fixed; }
th, td { border-bottom:1px solid var(--line); padding:12px 12px; vertical-align:middle; }
th {
  background:#0aa85b;
  color:#fff;
  font-weight:900;
  text-align:left;
  position:sticky;
  top:0;
  z-index:2;
  font-size:12px;
  text-transform:uppercase;
  letter-spacing:.04em;
}
td { background:#fff; }
tbody tr:nth-child(even) td { background:#f8fbf9; }
tbody tr:hover td { background:#edf8f2; }
tbody tr.selected td { background:#e2f3ea; box-shadow:inset 3px 0 0 var(--green); }
.title-row td { background:var(--yellow); text-align:center; font-size:34px; font-weight:700; }
.toolbar { display:flex; gap:12px; flex-wrap:wrap; align-items:center; justify-content:space-between; margin-bottom:16px; }
.toolbar-left { display:grid; gap:5px; }
.toolbar-actions { display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
.brand-block { display:grid; gap:2px; }
.brand-block span { color:var(--muted); font-size:12px; font-weight:750; }
.nav-pill.active { background:#0a7e49; border-color:#0a7e49; color:#fff; }
.hero-actions { display:flex; gap:10px; justify-content:flex-end; flex-wrap:wrap; }
.users-panel { padding:0; overflow:hidden; }
.users-panel .toolbar { padding:18px 20px 0; margin-bottom:12px; }
.users-panel .filter-row { padding:0 20px; }
.users-panel .table-shell { border-left:0; border-right:0; border-bottom:0; border-radius:0; }
.section-subtitle { margin:0; color:var(--muted); line-height:1.45; }
.hint-strip {
  display:flex;
  align-items:center;
  gap:10px;
  padding:10px 12px;
  border:1px solid #d7e8df;
  background:#f3faf6;
  border-radius:7px;
  color:#496459;
  font-size:13px;
  font-weight:700;
}
.hint-dot {
  width:9px;
  height:9px;
  border-radius:999px;
  background:var(--green);
  box-shadow:0 0 0 4px rgba(0,168,90,.12);
  flex:0 0 auto;
}
.field-caption { color:var(--muted); font-size:12px; font-weight:800; text-transform:uppercase; letter-spacing:.04em; }
.empty-message {
  display:none;
  margin:0;
  padding:20px;
  color:var(--muted);
  font-weight:750;
}
.empty-message.visible { display:block; }
.muted { color:var(--muted); font-size:13px; }
.stats-grid { display:grid; grid-template-columns:repeat(4, minmax(160px, 1fr)); gap:14px; margin-top:18px; }
.stat-card {
  background:linear-gradient(180deg, #fff, #f8fbf9);
  border:1px solid var(--line);
  border-radius:8px;
  padding:14px;
}
.stat-card strong { display:block; font-size:27px; margin-top:4px; letter-spacing:0; }
.filter-row { display:grid; grid-template-columns:minmax(260px, 1fr) 220px 170px auto; gap:12px; align-items:end; margin-bottom:14px; }
.table-shell { overflow:auto; border:1px solid var(--line); border-radius:8px; max-height:calc(100vh - 365px); background:#fff; }
.users-table th:first-child { width:62px; text-align:center; }
.users-table td:first-child { text-align:center; color:var(--muted); font-weight:800; }
.name-cell { display:grid; gap:4px; }
.name-main { font-weight:850; color:#12261d; }
.name-sub { font-size:12px; color:var(--muted); }
.badge {
  display:inline-flex;
  align-items:center;
  justify-content:center;
  min-height:26px;
  padding:4px 9px;
  border-radius:999px;
  background:var(--mint);
  color:#075d31;
  border:1px solid #c5e6d3;
  font-weight:800;
  white-space:nowrap;
}
.badge.blue { background:var(--blue-soft); color:#1b4db5; border-color:#c7d7ff; }
.plan-pill {
  display:inline-flex;
  align-items:center;
  justify-content:center;
  width:42px;
  min-height:28px;
  border-radius:7px;
  background:#f1f5f3;
  border:1px solid #dbe6df;
  font-weight:850;
}
.plan-pill.has-plan { background:#eaf7f0; border-color:#afd9bf; color:#075d31; }
.context-menu {
  position:fixed;
  z-index:20;
  background:#fff;
  border:1px solid #b8c8bf;
  box-shadow:0 18px 34px rgba(0,0,0,.18);
  display:none;
  min-width:210px;
  border-radius:8px;
  overflow:hidden;
  padding:6px;
}
.context-menu button {
  width:100%;
  border-radius:6px;
  background:#fff;
  color:#162018;
  text-align:left;
  padding:11px 12px;
}
.context-menu button:hover { background:#eef7f1; color:#075d31; }
.modal { display:none; position:fixed; inset:0; z-index:30; background:rgba(20,30,24,.38); align-items:center; justify-content:center; padding:20px; backdrop-filter:blur(6px); }
.modal.open { display:flex; }
.modal-card { background:#fff; width:min(640px, 100%); border-radius:8px; padding:20px; border:1px solid #cad8d0; box-shadow:0 24px 55px rgba(0,0,0,.22); }
.modal-grid { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
.modal-grid label:first-of-type { grid-column:1 / -1; }
.actions { display:flex; justify-content:flex-end; gap:10px; margin-top:16px; }
.error { background:#ffe9e9; color:#9b0000; border:1px solid #efb8b8; padding:12px; border-radius:6px; margin-bottom:14px; }
.ok { background:#e8f7ed; color:#075f2b; border:1px solid #a8d7b9; padding:12px; border-radius:6px; margin-bottom:14px; }
@media (max-width: 1000px) {
  .grid, .filter-row, .stats-grid { grid-template-columns:1fr; }
  header, .hero-panel { align-items:flex-start; grid-template-columns:1fr; flex-direction:column; }
  .table-shell { max-height:none; }
}
"""


INDEX_PAGE = """
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>New Visits</title><style>{{ css }}</style></head>
<body>
<header><h1>New Visits Report</h1><nav><a href="{{ url_for('users_page') }}">Users</a><a href="{{ url_for('regions_page') }}">Regions</a><span class="muted">Template: new_sample.xlsx</span></nav></header>
<main>
  <section class="panel">
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    {% if saved %}<div class="ok">{{ saved }}</div>{% endif %}
    <form method="post" action="{{ url_for('build_report') }}" class="grid">
      <label>Report date<input type="date" name="report_date" value="{{ default_date }}"></label>
      <label>Username<input name="username" value="{{ username }}"></label>
      <label>Password<input type="password" name="password" required></label>
      <label>Project code<input name="project_code" value="{{ project_code }}"></label>
      <button type="submit">Build and download</button>
    </form>
  </section>
  <section class="panel">
    <div class="toolbar"><h2>Current Registered Users</h2><span class="muted">{{ users|length }} users</span></div>
    <table><thead><tr><th style="width:54px">№</th><th>Name</th><th style="width:210px">Region</th><th style="width:120px">Filial</th></tr></thead><tbody>
    {% for user in users %}<tr><td>{{ loop.index }}</td><td>{{ user.name }}</td><td>{{ user.region }}</td><td>{{ user.filial_id }}</td></tr>{% endfor %}
    </tbody></table>
  </section>
</main>
</body></html>
"""


USERS_PAGE = """
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Users</title><style>{{ css }}</style></head>
<body>
<header>
  <div class="brand-block">
    <h1>User Management</h1>
    <span>Names, regions, filials, and weekly visit plans</span>
  </div>
  <nav>
    <a class="nav-pill" href="{{ url_for('index') }}">Report</a>
    <a class="nav-pill active" href="{{ url_for('users_page') }}">Users</a>
    <a class="nav-pill" href="{{ url_for('regions_page') }}">Regions</a>
  </nav>
</header>
<main>
  {% if saved %}<div class="ok">{{ saved }}</div>{% endif %}
  <section class="panel hero-panel">
    <div class="page-title">
      <p class="page-kicker">Planning control</p>
      <h2>Registered users</h2>
      <p>Manage every manager as a saved user, assign their region and filial, then right-click a row to edit the profile or insert a weekday plan.</p>
    </div>
    <div class="hero-actions">
      <button type="button" onclick="openAddUser()">Add user</button>
    </div>
    <div class="stats-grid">
      <div class="stat-card"><span class="field-caption">Users</span><strong>{{ users|length }}</strong></div>
      <div class="stat-card"><span class="field-caption">Regions</span><strong>{{ regions|length }}</strong></div>
      <div class="stat-card"><span class="field-caption">Special filial</span><strong>{{ special_count }}</strong></div>
      <div class="stat-card"><span class="field-caption">Planned visits</span><strong>{{ planned_total }}</strong></div>
    </div>
  </section>

  <section class="panel users-panel">
    <div class="toolbar">
      <div class="toolbar-left">
        <h2>Users</h2>
        <p class="section-subtitle">Saved plans: {{ active_plan_users }} users. Data file: {{ users_filename }}</p>
      </div>
      <div class="hint-strip"><span class="hint-dot"></span><span>Right-click a row for Edit or Insert plan.</span></div>
    </div>
    <div class="filter-row">
      <label>Search<input id="searchInput" type="search" placeholder="Name, region, or filial"></label>
      <label>Region<select id="regionFilter"><option value="">All regions</option>{% for region in regions %}<option value="{{ region.name }}">{{ region.name }}</option>{% endfor %}</select></label>
      <label>Filial<select id="filialFilter"><option value="">All filials</option>{% for value, label in filials %}<option value="{{ value }}">{{ label }}</option>{% endfor %}</select></label>
      <button class="secondary" type="button" onclick="clearFilters()">Clear</button>
    </div>
    <div class="table-shell">
      <table class="users-table" id="usersTable">
        <thead>
          <tr>
            <th>№</th>
            <th style="width:270px">Name</th>
            <th style="width:210px">Region</th>
            <th style="width:120px">Filial</th>
            <th style="width:86px">Mon</th>
            <th style="width:86px">Tue</th>
            <th style="width:86px">Wed</th>
            <th style="width:86px">Thu</th>
            <th style="width:86px">Fri</th>
            <th style="width:86px">Sat</th>
            <th style="width:86px">Sun</th>
          </tr>
        </thead>
        <tbody>
          {% for user in users %}
          <tr data-id="{{ user.id }}" data-name="{{ user.name }}" data-region="{{ user.region }}" data-filial="{{ user.filial_id }}" data-search="{{ user.name|lower }} {{ user.region|lower }} {{ user.filial_id }}">
            <td>{{ loop.index }}</td>
            <td><div class="name-cell"><span class="name-main">{{ user.name }}</span><span class="name-sub">{{ user.source_key }}</span></div></td>
            <td><span class="badge">{{ user.region }}</span></td>
            <td><span class="badge blue">{{ user.filial_id }}</span></td>
            {% for key, label in weekdays %}
              {% set plan_value = (user.plans or {}).get(key, 0) %}
              <td><span class="plan-pill {% if plan_value %}has-plan{% endif %}" title="{{ label }}">{{ plan_value }}</span></td>
            {% endfor %}
          </tr>
          {% endfor %}
        </tbody>
      </table>
      <p class="empty-message" id="emptyMessage">No users match these filters.</p>
    </div>
  </section>
</main>
<div class="context-menu" id="contextMenu">
  <button type="button" onclick="openEdit()">Edit user</button>
  <button type="button" onclick="openPlan()">Insert plan</button>
</div>
<div class="modal" id="editModal">
  <form class="modal-card" method="post" action="{{ url_for('save_user') }}">
    <h2 id="editTitle">Edit user</h2>
    <p class="section-subtitle">Update the saved user profile used by report generation.</p>
    <input type="hidden" name="user_id" id="editUserId">
    <div class="modal-grid">
      <label>Name<input name="name" id="editName" required></label>
      <label>Region<select name="region" id="editRegion">{% for region in regions %}<option value="{{ region.name }}">{{ region.name }}</option>{% endfor %}</select></label>
      <label>Filial<select name="filial_id" id="editFilial">{% for value, label in filials %}<option value="{{ value }}">{{ label }}</option>{% endfor %}</select></label>
    </div>
    <div class="actions"><button class="secondary" type="button" onclick="closeModals()">Cancel</button><button type="submit">Save user</button></div>
  </form>
</div>
<div class="modal" id="planModal">
  <form class="modal-card" method="post" action="{{ url_for('save_plan') }}">
    <h2>Insert plan</h2>
    <p class="section-subtitle" id="planUserName"></p>
    <input type="hidden" name="user_id" id="planUserId">
    <div class="modal-grid">
      <label>Weekday<select name="weekday">{% for key, label in weekdays %}<option value="{{ key }}">{{ label }}</option>{% endfor %}</select></label>
      <label>Planned visits<input name="plan" type="number" min="0" step="1" value="0"></label>
    </div>
    <div class="actions"><button class="secondary" type="button" onclick="closeModals()">Cancel</button><button type="submit">Save plan</button></div>
  </form>
</div>
<script>
let selected = null;
const menu = document.getElementById('contextMenu');
const rows = Array.from(document.querySelectorAll('#usersTable tbody tr'));
const searchInput = document.getElementById('searchInput');
const regionFilter = document.getElementById('regionFilter');
const filialFilter = document.getElementById('filialFilter');
const emptyMessage = document.getElementById('emptyMessage');
function selectRow(row) {
  rows.forEach(item => item.classList.remove('selected'));
  row.classList.add('selected');
  selected = Object.assign({}, row.dataset);
}
rows.forEach(row => {
  row.addEventListener('click', () => selectRow(row));
  row.addEventListener('contextmenu', event => {
    event.preventDefault();
    selectRow(row);
    menu.style.left = Math.min(event.clientX, window.innerWidth - 230) + 'px';
    menu.style.top = Math.min(event.clientY, window.innerHeight - 120) + 'px';
    menu.style.display = 'block';
  });
});
function filterRows() {
  const query = searchInput.value.trim().toLowerCase();
  const region = regionFilter.value;
  const filial = filialFilter.value;
  let visible = 0;
  rows.forEach(row => {
    const matches = (!query || row.dataset.search.includes(query)) && (!region || row.dataset.region === region) && (!filial || row.dataset.filial === filial);
    row.style.display = matches ? '' : 'none';
    if (matches) visible += 1;
  });
  emptyMessage.classList.toggle('visible', visible === 0);
}
function clearFilters() {
  searchInput.value = '';
  regionFilter.value = '';
  filialFilter.value = '';
  filterRows();
}
searchInput.addEventListener('input', filterRows);
regionFilter.addEventListener('change', filterRows);
filialFilter.addEventListener('change', filterRows);
document.addEventListener('click', event => { if (!menu.contains(event.target)) menu.style.display = 'none'; });
document.addEventListener('keydown', event => { if (event.key === 'Escape') closeModals(); });
function closeModals(){ document.querySelectorAll('.modal').forEach(m => m.classList.remove('open')); }
function openEdit(){
  if(!selected) return;
  menu.style.display='none';
  document.getElementById('editTitle').textContent='Edit user';
  document.getElementById('editUserId').value=selected.id;
  document.getElementById('editName').value=selected.name;
  document.getElementById('editRegion').value=selected.region;
  document.getElementById('editFilial').value=selected.filial;
  document.getElementById('editModal').classList.add('open');
}
function openAddUser(){
  selected=null;
  document.getElementById('editTitle').textContent='Add user';
  document.getElementById('editUserId').value='';
  document.getElementById('editName').value='';
  document.getElementById('editRegion').selectedIndex=0;
  document.getElementById('editFilial').value='10203465';
  document.getElementById('editModal').classList.add('open');
}
function openPlan(){
  if(!selected) return;
  menu.style.display='none';
  document.getElementById('planUserId').value=selected.id;
  document.getElementById('planUserName').textContent=selected.name + ' · ' + selected.region;
  document.getElementById('planModal').classList.add('open');
}
</script>
</body></html>
"""


REGIONS_PAGE = """
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Regions</title><style>{{ css }}</style></head>
<body>
<header><h1>Region Register</h1><nav><a href="{{ url_for('index') }}">Report</a><a href="{{ url_for('users_page') }}">Users</a><span class="muted">{{ regions_path }}</span></nav></header>
<main>
  {% if saved %}<div class="ok">{{ saved }}</div>{% endif %}
  <section class="panel">
    <form method="post" action="{{ url_for('save_regions') }}">
      <table><thead><tr><th style="width:54px">№</th><th>Region name</th></tr></thead><tbody>
      {% for region in regions %}<tr><td>{{ loop.index }}<input type="hidden" name="region_id" value="{{ region.id }}"><input type="hidden" name="old_name" value="{{ region.name }}"></td><td><input name="region_name" value="{{ region.name }}"></td></tr>{% endfor %}
      <tr><td>+</td><td><input name="new_region_name" placeholder="Add another region"></td></tr>
      </tbody></table>
      <div class="actions"><button type="submit">Save regions</button></div>
    </form>
  </section>
</main>
</body></html>
"""


@app.get("/")
def index():
    return render_template_string(
        INDEX_PAGE,
        css=BASE_CSS,
        users=load_users(),
        default_date=datetime.now().strftime("%Y-%m-%d"),
        username=DEFAULT_USERNAME,
        project_code=DEFAULT_PROJECT_CODE,
        error=request.args.get("error", ""),
        saved=request.args.get("saved", ""),
    )


@app.post("/report")
def build_report():
    try:
        report_date = parse_html_date(request.form.get("report_date", ""))
        username = request.form.get("username") or DEFAULT_USERNAME
        password = request.form.get("password") or ""
        project_code = request.form.get("project_code") or DEFAULT_PROJECT_CODE
        if not password:
            raise RuntimeError("Password is required.")
        users, stats = aggregate_for_report(report_date, username, password, project_code)
        output_path = OUTPUTS_DIR / f"new_visits_{report_date:%Y%m%d}_{datetime.now():%H%M%S}.xlsx"
        build_workbook(output_path, report_date, users, stats)
        return send_file(output_path, as_attachment=True, download_name=f"new_visits_{report_date:%Y%m%d}.xlsx")
    except Exception as exc:
        return redirect(url_for("index", error=str(exc)))


@app.get("/users")
def users_page():
    return render_template_string(USERS_PAGE, css=BASE_CSS, saved=request.args.get("saved", ""), **users_context())


@app.post("/users/save")
def save_user():
    users = load_users()
    user_id = request.form.get("user_id", "").strip()
    name = canonical_name(request.form.get("name", "").strip())
    region = request.form.get("region", "").strip()
    filial_id = request.form.get("filial_id", DEFAULT_FILIAL_ID).strip()
    if not name:
        return redirect(url_for("users_page", saved="Name is required."))
    mapped_region, mapped_filial = special_rule_for(name)
    region = mapped_region or region
    filial_id = mapped_filial or filial_id
    if user_id:
        target = next((user for user in users if str(user.get("id")) == user_id), None)
        if target:
            target["id"] = user_id_for(name, region)
            target["name"] = name
            target["source_key"] = canonical_source_key(name)
            target["region"] = region
            target["filial_id"] = filial_id
    else:
        users.append({"id": user_id_for(name, region), "name": name, "source_key": canonical_source_key(name), "region": region, "filial_id": filial_id, "plans": {key: 0 for key, _label in WEEKDAYS}, "order": 9999})
    save_users(users)
    return redirect(url_for("users_page", saved="User saved."))


@app.post("/users/plan")
def save_plan():
    users = load_users()
    user_id = request.form.get("user_id", "").strip()
    day = request.form.get("weekday", "").strip()
    plan = clean_plan(request.form.get("plan"))
    for user in users:
        if str(user.get("id")) == user_id:
            user.setdefault("plans", {})[day] = plan
            break
    save_users(users)
    return redirect(url_for("users_page", saved="Plan saved."))


@app.get("/regions")
def regions_page():
    return render_template_string(REGIONS_PAGE, css=BASE_CSS, regions=load_regions(), regions_path=REGIONS_PATH, saved=request.args.get("saved", ""))


@app.post("/regions/save")
def save_regions():
    old_ids = request.form.getlist("region_id")
    old_names = request.form.getlist("old_name")
    names = request.form.getlist("region_name")
    rename_map: dict[str, str] = {}
    regions = []
    for index, region_id in enumerate(old_ids):
        name = names[index].strip() if index < len(names) else ""
        old_name = old_names[index].strip() if index < len(old_names) else ""
        if not name:
            continue
        regions.append({"id": region_id or user_id_for(name, "region"), "name": name, "order": len(regions) + 1})
        if old_name and old_name != name:
            rename_map[old_name] = name
    new_region = request.form.get("new_region_name", "").strip()
    if new_region:
        regions.append({"id": user_id_for(new_region, "region"), "name": new_region, "order": len(regions) + 1})
    save_json(REGIONS_PATH, regions)
    if rename_map:
        users = load_users()
        for user in users:
            if user.get("region") in rename_map:
                user["region"] = rename_map[str(user.get("region"))]
        save_users(users)
    return redirect(url_for("regions_page", saved="Regions saved."))


if __name__ == "__main__":
    host = os.environ.get("NEW_VISITS_HOST", "0.0.0.0")
    port = int(os.environ.get("NEW_VISITS_PORT", "5055"))
    app.run(host=host, port=port, debug=False)
