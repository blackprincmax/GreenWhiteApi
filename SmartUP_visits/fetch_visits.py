from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
from collections import defaultdict
from copy import copy
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from difflib import SequenceMatcher
from getpass import getpass
from pathlib import Path
from typing import Any

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from openpyxl import load_workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ENDPOINT = "https://smartup.online/b/trade/txs/tvt/visit$export"
DEFAULT_DATE = "27.04.2026"
DEFAULT_FILIAL_ID = "10203465"
DEFAULT_PROJECT_CODE = "trade"

RED_FILL = PatternFill(fill_type="solid", fgColor="FFFF0000")
YELLOW_FILL = PatternFill(fill_type="solid", fgColor="FFFFFF00")
MANAGER_ALIASES = {
    "\u043c\u0435\u0440\u0447\u0435\u043d\u0434\u0430\u0439\u0437\u0435\u0440 2": "\u0425\u0430\u043c\u0440\u0430\u043a\u0443\u043b\u043e\u0432\u0430 \u041e\u0431\u0438\u0434\u0430",
}

REGION_BLOCKS: list[tuple[str, str | None]] = [
    ("\u0422\u043e\u0448\u043a\u0435\u043d\u0442", None),
    ("\u0422\u043e\u0448\u043a\u0435\u043d\u0442- \u0421\u0438\u0440\u0434\u0430\u0440\u044c\u0451", "\u0422\u043e\u0448\u043a\u0435\u043d\u0442- \u0421\u0438\u0440\u0434\u0430\u0440\u044c\u0451"),
    ("\u0425\u043e\u0440\u0430\u0437\u043c -\u041d\u0443\u043a\u0443\u0441", "\u0425\u043e\u0440\u0430\u0437\u043c -\u041d\u0443\u043a\u0443\u0441"),
    ("\u0421\u0430\u043c\u0430\u0440\u043a\u0430\u043d\u0434-\u0416\u0438\u0437\u0437\u0430\u0445", "\u0421\u0430\u043c\u0430\u0440\u043a\u0430\u043d\u0434-\u0416\u0438\u0437\u0437\u0430\u0445"),
    ("\u0411\u0443\u0445\u043e\u0440\u043e-\u041d\u0430\u0432\u043e\u0438", "\u0411\u0443\u0445\u043e\u0440\u043e-\u041d\u0430\u0432\u043e\u0438"),
    ("\u0412\u043e\u0445\u0430", "\u0412\u043e\u0445\u0430"),
    ("\u0412\u043e\u0434\u0438\u0439", "\u0412\u043e\u0434\u0438\u0439"),
]

REGION_PREFIX_ORDER: dict[str, list[str]] = {
    "\u0422\u043e\u0448\u043a\u0435\u043d\u0442": ["TOSH1", "TOSH2", "TOSH3", "TOSH4", "TOSH5", "TOSH6", "TOSH7", "TOSH"],
    "\u0422\u043e\u0448\u043a\u0435\u043d\u0442- \u0421\u0438\u0440\u0434\u0430\u0440\u044c\u0451": ["TASH.OBL1", "TASH.OBL2", "TASH.OBL3", "TASH.OBL4", "SIRD"],
    "\u0425\u043e\u0440\u0430\u0437\u043c -\u041d\u0443\u043a\u0443\u0441": ["XOR1", "XOR2", "XOR3", "XOR4", "XOR", "NUKUS1", "NUKUS2", "NUKUS"],
    "\u0421\u0430\u043c\u0430\u0440\u043a\u0430\u043d\u0434-\u0416\u0438\u0437\u0437\u0430\u0445": ["SAM1", "SAM2", "SAM3", "SAM4", "SAM", "JIZ", "URGUT", "\u0423\u0420\u0413\u0423\u0422"],
    "\u0411\u0443\u0445\u043e\u0440\u043e-\u041d\u0430\u0432\u043e\u0438": ["BUX1", "BUX2", "BUX3", "BUX", "NAVOI"],
    "\u0412\u043e\u0445\u0430": ["QASH1", "QASH2", "QASH3", "QASH4", "QASH5", "QASH", "SURX1", "SURX2", "SURX3", "SURX", "\u0422\u0415\u0420\u041c\u0418\u0417"],
    "\u0412\u043e\u0434\u0438\u0439": ["FARG1", "FARG2", "FARG3", "FARG", "AND1", "AND2", "AND3", "AND", "NAM"],
}


@dataclass
class VisitStats:
    total: int = 0
    planned: int = 0
    doctor: int = 0
    unplanned: int = 0
    first_visit: datetime | None = None
    last_visit_end: datetime | None = None
    room_prefix: str = ""


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("\u00a0", " ").strip().lower())


def simplify_key(value: Any) -> str:
    text = normalize_text(value)
    replacements = {
        "ё": "е",
        "ў": "у",
        "қ": "к",
        "ғ": "г",
        "ҳ": "х",
        "ӣ": "и",
        "й": "и",
        "ъ": "",
        "ь": "",
        "'": "",
        "`": "",
        "’": "",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"[^a-zа-я0-9]+", " ", text)
    return normalize_text(text)


def extract_manager_name(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\u00a0", " ").strip()
    if not text:
        return ""
    simple = simplify_key(text)
    if simple in {"vakant", "вакант"} or simple.startswith("вакант"):
        return text

    text = re.sub(r"\bсклад\b\.?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bwarehouse\b\.?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" .,-")

    if ":" in text:
        text = text.split(":")[-1].strip()

    if "," in text:
        parts = [part.strip() for part in text.split(",") if part.strip()]
        if len(parts) > 1:
            tail_tokens = re.findall(r"[A-Za-z\u0400-\u04FF\u0500-\u052F\u2019'\-]+", parts[-1])
            if len(tail_tokens) >= 2:
                text = parts[-1]

    if re.search(r"\s+[-–—]\s*|\s*[-–—]\s+", text):
        parts = [part.strip() for part in re.split(r"\s+[-–—]\s*|\s*[-–—]\s+", text) if part.strip()]
        if len(parts) > 1:
            text = parts[-1]

    text = re.sub(r"\bроп\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bсеть\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:сет[ьъ]?|сеть)\s*[-:]\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" .,-")
    return text


def manager_key(value: Any) -> str:
    name = extract_manager_name(value)
    if not name:
        return ""
    tokens = re.findall(r"[A-Za-z\u0400-\u04FF\u0500-\u052F\u2019'\-]+", name)
    if not tokens:
        return normalize_text(name)
    return normalize_text(" ".join(tokens[:2]))


class ManagerResolver:
    def __init__(self, manager_names: list[str]) -> None:
        self.template_keys: list[str] = []
        self.template_key_set: set[str] = set()
        self.simple_to_key: dict[str, str] = {}
        for name in manager_names:
            key = manager_key(name)
            if not key or key in self.template_key_set:
                continue
            self.template_keys.append(key)
            self.template_key_set.add(key)
            self.simple_to_key[simplify_key(key)] = key

    def resolve(self, value: Any) -> str:
        key = manager_key(value)
        if not key:
            return ""
        if key in self.template_key_set:
            return key
        simple = simplify_key(key)
        if simple in self.simple_to_key:
            return self.simple_to_key[simple]

        tokens = simple.split()
        one_token_matches = [
            candidate
            for candidate in self.template_keys
            if len(simplify_key(candidate).split()) == 1 and simplify_key(candidate) in tokens
        ]
        if len(one_token_matches) == 1:
            return one_token_matches[0]

        best_key = ""
        best_score = 0.0
        for candidate in self.template_keys:
            score = SequenceMatcher(None, simple, simplify_key(candidate)).ratio()
            if score > best_score:
                best_key = candidate
                best_score = score
        return best_key if best_score >= 0.82 else ""


def parse_ddmmyyyy(value: str) -> date:
    return datetime.strptime(value, "%d.%m.%Y").date()


def parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    text = str(value).strip()
    for fmt in (
        "%d.%m.%Y %H:%M:%S",
        "%d.%m.%Y %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%d.%m.%Y",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(text[:26], fmt)
        except ValueError:
            pass
    return None


def pick_value(row: dict[str, Any], candidates: list[str]) -> Any:
    normalized = [(normalize_text(k), simplify_key(k), v) for k, v in row.items()]
    for candidate in candidates:
        cn = normalize_text(candidate)
        cs = simplify_key(candidate)
        for key_norm, key_simple, value in normalized:
            if (cn and cn in key_norm) or (cs and cs in key_simple):
                return value
    return None


def flatten_rows(obj: Any) -> list[dict[str, Any]]:
    if isinstance(obj, dict) and isinstance(obj.get("visit_headers"), list):
        return [row for row in obj["visit_headers"] if isinstance(row, dict)]
    if isinstance(obj, list):
        rows: list[dict[str, Any]] = []
        for item in obj:
            rows.extend(flatten_rows(item))
        return rows
    if isinstance(obj, dict):
        best: list[dict[str, Any]] = []
        for value in obj.values():
            rows = flatten_rows(value)
            if len(rows) > len(best):
                best = rows
        return best
    return []


def auth_headers(username: str, password: str, filial_id: str, project_code: str) -> dict[str, str]:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {token}",
        "Content-Type": "application/json",
        "filial_id": filial_id,
        "project_code": project_code,
    }


def request_visits(username: str, password: str, report_date: str, filial_id: str, project_code: str) -> Any:
    headers = auth_headers(username, password, filial_id, project_code)
    payloads = [
        {"visit": {"date": report_date}},
        {"visit": {"visit_date": report_date}},
        {"begin_visit_date": report_date, "end_visit_date": report_date},
        {"begin_date": report_date, "end_date": report_date},
    ]
    last_error = None
    for payload in payloads:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(ENDPOINT, data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=90) as response:
                raw = response.read().decode("utf-8-sig", errors="replace")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:800]
            last_error = f"HTTP {exc.code}: {detail}"
            continue
        except URLError as exc:
            last_error = f"Network error: {exc}"
            continue
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise RuntimeError(f"visit$export returned non-JSON response: {raw[:800]}") from exc
    raise RuntimeError(last_error or "visit$export did not return a successful response")


def is_true_like(value: Any) -> bool:
    text = simplify_key(value)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return text in {"1", "true", "yes", "y", "да", "ха", "planned", "plan", "план", "плановый"}


def is_unplanned_visit(row: dict[str, Any]) -> bool:
    value = pick_value(row, ["внеплан", "unplanned", "outside plan"])
    if value not in (None, ""):
        return is_true_like(value) or "внеплан" in simplify_key(value) or "unplanned" in simplify_key(value)
    joined = " ".join(simplify_key(v) for v in row.values() if isinstance(v, str))
    return "внеплан" in joined or "unplanned" in joined


def is_planned_visit(row: dict[str, Any]) -> bool:
    if is_unplanned_visit(row):
        return False
    value = pick_value(row, ["плановый", "planned", "is_plan", "plan", "тип визита", "visit type"])
    if value not in (None, ""):
        text = simplify_key(value)
        return is_true_like(value) or ("план" in text and "вне" not in text)
    return False


def is_doctor_visit(row: dict[str, Any]) -> bool:
    direct = pick_value(row, ["doctor", "доктор", "врач"])
    if direct not in (None, ""):
        if isinstance(direct, str):
            return True if direct.strip() else False
        return True
    joined = " ".join(simplify_key(v) for v in row.values() if isinstance(v, str))
    return "доктор" in joined or "doctor" in joined or "врач" in joined


def visit_manager_value(row: dict[str, Any]) -> Any:
    return pick_value(
        row,
        [
            "sales_manager_name",
            "manager_name",
            "staff_name",
            "employee_name",
            "agent_name",
            "representative_name",
            "room_name",
            "рабочие зоны",
            "рабочая зона",
            "менеджер",
            "сотрудник",
            "агент",
        ],
    )


def visit_datetime(row: dict[str, Any]) -> datetime | None:
    value = pick_value(
        row,
        [
            "begin_time",
            "started_on",
            "start_time",
            "visit_time",
            "visit_date",
            "date",
            "created_on",
            "начало",
            "время визита",
            "дата",
        ],
    )
    return parse_datetime(value)


def visit_end_datetime(row: dict[str, Any]) -> datetime | None:
    value = pick_value(row, ["end_time", "finished_on", "finish_time", "completed_on", "конец", "окончание"])
    return parse_datetime(value)


def parse_duration(row: dict[str, Any]) -> timedelta:
    start = visit_datetime(row)
    end = visit_end_datetime(row)
    if start and end and end >= start:
        return end - start
    value = pick_value(row, ["duration", "длительность", "время выполнение", "spent_time"])
    if value in (None, ""):
        return timedelta()
    if isinstance(value, (int, float)):
        # SmartUp durations are often minutes when numeric.
        return timedelta(minutes=float(value))
    text = str(value).strip()
    match = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", text)
    if match:
        hours = int(match.group(1))
        minutes = int(match.group(2))
        seconds = int(match.group(3) or 0)
        return timedelta(hours=hours, minutes=minutes, seconds=seconds)
    minutes = re.search(r"(\d+(?:\.\d+)?)", text)
    if minutes:
        return timedelta(minutes=float(minutes.group(1)))
    return timedelta()


def aggregate_visits(rows: list[dict[str, Any]], report_date: date, resolver: ManagerResolver) -> tuple[dict[str, VisitStats], list[dict[str, Any]]]:
    stats: dict[str, VisitStats] = defaultdict(VisitStats)
    unmatched: list[dict[str, Any]] = []
    for row in rows:
        dt = visit_datetime(row)
        if dt and dt.date() != report_date:
            continue
        manager_value = visit_manager_value(row)
        manager = resolver.resolve(manager_value)
        if not manager:
            unmatched.append(row)
            continue
        item = stats[manager]
        update_visit_stats(item, row, dt)
    return dict(stats), unmatched


def find_template_workbook(project_dir: Path) -> Path:
    for preferred_name in ("newVisits_Sample.xlsx", "визит таблица.xlsx"):
        preferred = project_dir / preferred_name
        if preferred.exists():
            return preferred
    candidates = [p for p in project_dir.iterdir() if p.suffix.lower() in {".xlsx", ".xlsm"} and not p.name.startswith("~$")]
    if not candidates:
        raise FileNotFoundError(f"No .xlsx workbook found in {project_dir}")
    return sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def manager_rows(ws: Any) -> dict[str, int]:
    result: dict[str, int] = {}
    for row_idx in range(1, ws.max_row + 1):
        number = normalize_text(ws.cell(row_idx, 3).value)
        manager = ws.cell(row_idx, 4).value
        manager_norm = normalize_text(manager)
        if not manager_norm or manager_norm == "менеджер" or "итого" in manager_norm:
            continue
        if not number or number == "№" or "итого" in number:
            continue
        key = manager_key(manager)
        if key:
            result[key] = row_idx
    return result


def header_rows(ws: Any) -> list[int]:
    rows: list[int] = []
    for row_idx in range(1, ws.max_row + 1):
        if normalize_text(ws.cell(row_idx, 4).value) == "менеджер":
            rows.append(row_idx)
    return rows


def total_rows(ws: Any) -> list[int]:
    rows: list[int] = []
    for row_idx in range(1, ws.max_row + 1):
        if "итого" in normalize_text(ws.cell(row_idx, 3).value) or "итого" in normalize_text(ws.cell(row_idx, 4).value):
            rows.append(row_idx)
    return rows


def format_duration(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds <= 0:
        return ""
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    return f"{hours:02d}:{minutes:02d}"


def russian_plural(number: int, one: str, few: str, many: str) -> str:
    n = abs(number)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def format_duration_cyrillic(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    if seconds <= 0:
        return ""
    minutes_total = seconds // 60
    hours, minutes = divmod(minutes_total, 60)
    parts: list[str] = []
    if hours:
        hour_word = russian_plural(hours, "\u0447\u0430\u0441", "\u0447\u0430\u0441\u0430", "\u0447\u0430\u0441\u043e\u0432")
        parts.append(f"{hours} {hour_word}")
    if minutes or not parts:
        minute_word = russian_plural(minutes, "\u043c\u0438\u043d\u0443\u0442\u0430", "\u043c\u0438\u043d\u0443\u0442\u044b", "\u043c\u0438\u043d\u0443\u0442")
        parts.append(f"{minutes} {minute_word}")
    return " ".join(parts)


def format_visit_timestamp(value: datetime | None) -> str:
    return value.strftime("%H:%M:%S") if value else ""


def numeric_value(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if value in (None, ""):
        return None
    text = str(value).replace("\u00a0", " ").replace(",", "").strip()
    text = re.sub(r"[^\d.\-]", "", text)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def fill_for_percent(planned: int, plan_value: Any) -> PatternFill | None:
    plan = numeric_value(plan_value)
    if not plan or plan <= 0:
        return None
    ratio = planned / plan
    if ratio < 0.8:
        return RED_FILL
    if ratio < 1:
        return YELLOW_FILL
    return None


def fill_for_first_visit(value: datetime | None) -> PatternFill | None:
    if value and value.time() > time(10, 1, 0):
        return YELLOW_FILL
    return None


def fill_for_visit_span(delta: timedelta) -> PatternFill | None:
    hours = delta.total_seconds() / 3600
    if hours <= 0:
        return None
    if hours < 5:
        return RED_FILL
    if hours < 6:
        return YELLOW_FILL
    return None


def apply_fill(cell: Any, fill: PatternFill | None) -> None:
    if fill is not None:
        cell.fill = copy(fill)


def reset_fill(cell: Any, fill: Any) -> None:
    cell.fill = copy(fill)


def visit_span(item: VisitStats) -> timedelta:
    if item.first_visit and item.last_visit_end and item.last_visit_end >= item.first_visit:
        return item.last_visit_end - item.first_visit
    return timedelta()


def has_cyrillic(value: Any) -> bool:
    return bool(re.search(r"[\u0400-\u04FF\u0500-\u052F]", str(value or "")))


def has_latin(value: Any) -> bool:
    return bool(re.search(r"[A-Za-z]", str(value or "")))


def latin_word_to_cyrillic(word: str) -> str:
    original = word
    text = word.lower()
    replacements = [
        ("o'", "\u045e"), ("g'", "\u0493"), ("yo", "\u0451"), ("yu", "\u044e"), ("ya", "\u044f"),
        ("ye", "\u0435"), ("sh", "\u0448"), ("ch", "\u0447"), ("ng", "\u043d\u0433"), ("kh", "\u0445"),
    ]
    for src, dst in replacements:
        text = text.replace(src, dst)
    table = str.maketrans({
        "a": "\u0430", "b": "\u0431", "c": "\u043a", "d": "\u0434", "e": "\u0435", "f": "\u0444", "g": "\u0433",
        "h": "\u04b3", "i": "\u0438", "j": "\u0436", "k": "\u043a", "l": "\u043b", "m": "\u043c", "n": "\u043d",
        "o": "\u043e", "p": "\u043f", "q": "\u049b", "r": "\u0440", "s": "\u0441", "t": "\u0442", "u": "\u0443",
        "v": "\u0432", "w": "\u0432", "x": "\u043a\u0441", "y": "\u0439", "z": "\u0437",
    })
    text = text.translate(table)
    if original[:1].isupper():
        text = text[:1].upper() + text[1:]
    return text


def latin_to_cyrillic_text(value: Any) -> str:
    text = str(value or "").strip()
    parts = re.split(r"([A-Za-z][A-Za-z'`-]*)", text)
    converted = []
    for part in parts:
        if re.fullmatch(r"[A-Za-z][A-Za-z'`-]*", part):
            converted.append(latin_word_to_cyrillic(part))
        else:
            converted.append(part)
    return re.sub(r"\s+", " ", "".join(converted)).strip()


def response_manager_name(row: dict[str, Any]) -> str:
    raw = pick_value(
        row,
        [
            "sales_manager_name", "manager_name", "staff_name", "employee_name",
            "agent_name", "representative_name", "room_name",
        ],
    )
    name = extract_manager_name(raw)
    if not name:
        return ""
    alias = MANAGER_ALIASES.get(normalize_text(name)) or MANAGER_ALIASES.get(simplify_key(name))
    if alias:
        return alias
    name = re.sub(r"\bqizi\b", "\u049b\u0438\u0437\u0438", name, flags=re.IGNORECASE)
    name = re.sub(r"\bo['`]?g['`]?li\b", "\u045e\u0493\u043b\u0438", name, flags=re.IGNORECASE)
    if has_latin(name):
        name = latin_to_cyrillic_text(name)
    return re.sub(r"\s+", " ", name).strip()


def aggregate_visits_direct(rows: list[dict[str, Any]], report_date: date) -> tuple[dict[str, VisitStats], int]:
    stats: dict[str, VisitStats] = defaultdict(VisitStats)
    skipped = 0
    for row in rows:
        dt = visit_datetime(row)
        if dt and dt.date() != report_date:
            continue
        manager = response_manager_name(row)
        if not manager:
            skipped += 1
            continue
        item = stats[manager]
        update_visit_stats(item, row, dt)
    return dict(stats), skipped


def room_prefix(row: dict[str, Any]) -> str:
    room = str(row.get("room_name") or "").strip()
    if not room:
        return ""
    return room.split(":", 1)[0].strip().upper()


def region_for_row(row: dict[str, Any]) -> str:
    prefix = room_prefix(row)
    if prefix.startswith("TOSH"):
        return "\u0422\u043e\u0448\u043a\u0435\u043d\u0442"
    if prefix.startswith("TASH.OBL") or prefix.startswith("SIRD"):
        return "\u0422\u043e\u0448\u043a\u0435\u043d\u0442- \u0421\u0438\u0440\u0434\u0430\u0440\u044c\u0451"
    if prefix.startswith("XOR") or prefix.startswith("NUKUS"):
        return "\u0425\u043e\u0440\u0430\u0437\u043c -\u041d\u0443\u043a\u0443\u0441"
    if prefix.startswith("SAM") or prefix.startswith("JIZ") or "URGUT" in prefix or "\u0423\u0420\u0413\u0423\u0422" in prefix:
        return "\u0421\u0430\u043c\u0430\u0440\u043a\u0430\u043d\u0434-\u0416\u0438\u0437\u0437\u0430\u0445"
    if prefix.startswith("BUX") or prefix.startswith("NAVOI"):
        return "\u0411\u0443\u0445\u043e\u0440\u043e-\u041d\u0430\u0432\u043e\u0438"
    if prefix.startswith("QASH") or prefix.startswith("SURX") or "\u0422\u0415\u0420\u041c\u0418\u0417" in prefix:
        return "\u0412\u043e\u0445\u0430"
    if prefix.startswith("FARG") or prefix.startswith("AND") or prefix.startswith("NAM"):
        return "\u0412\u043e\u0434\u0438\u0439"
    return "\u0422\u043e\u0448\u043a\u0435\u043d\u0442"


def prefix_sort_index(region: str, prefix: str) -> int:
    order = REGION_PREFIX_ORDER.get(region, [])
    for idx, candidate in enumerate(order):
        if prefix.startswith(candidate) or candidate in prefix:
            return idx
    return len(order) + 1


def update_visit_stats(item: VisitStats, row: dict[str, Any], dt: datetime | None) -> None:
    item.total += 1
    if is_doctor_visit(row):
        item.doctor += 1
    elif is_unplanned_visit(row):
        item.unplanned += 1
    elif is_planned_visit(row):
        item.planned += 1
    else:
        item.unplanned += 1
    if dt and (item.first_visit is None or dt < item.first_visit):
        item.first_visit = dt
    end_dt = visit_end_datetime(row)
    if end_dt is None and dt:
        duration = parse_duration(row)
        if duration.total_seconds() > 0:
            end_dt = dt + duration
    if end_dt and (item.last_visit_end is None or end_dt > item.last_visit_end):
        item.last_visit_end = end_dt


def aggregate_visits_by_region(rows: list[dict[str, Any]], report_date: date) -> tuple[dict[str, dict[str, VisitStats]], int]:
    stats: dict[str, dict[str, VisitStats]] = {
        region: defaultdict(VisitStats) for region, _title in REGION_BLOCKS
    }
    skipped = 0
    for row in rows:
        dt = visit_datetime(row)
        if dt and dt.date() != report_date:
            continue
        manager = response_manager_name(row)
        if not manager:
            skipped += 1
            continue
        region = region_for_row(row)
        item = stats.setdefault(region, defaultdict(VisitStats))[manager]
        prefix = room_prefix(row)
        if prefix and not item.room_prefix:
            item.room_prefix = prefix
        update_visit_stats(item, row, dt)
    return {region: dict(values) for region, values in stats.items()}, skipped


def merge_region_stats(region_stats: dict[str, dict[str, VisitStats]]) -> dict[str, VisitStats]:
    merged: dict[str, VisitStats] = defaultdict(VisitStats)
    for manager_stats in region_stats.values():
        for manager, item in manager_stats.items():
            target = merged[manager]
            target.total += item.total
            target.planned += item.planned
            target.doctor += item.doctor
            target.unplanned += item.unplanned
            if item.first_visit and (target.first_visit is None or item.first_visit < target.first_visit):
                target.first_visit = item.first_visit
            if item.last_visit_end and (target.last_visit_end is None or item.last_visit_end > target.last_visit_end):
                target.last_visit_end = item.last_visit_end
            if item.room_prefix and not target.room_prefix:
                target.room_prefix = item.room_prefix
    return dict(merged)


def copy_cell_style(target: Any, source: Any) -> None:
    target._style = copy(source._style)
    if source.has_style:
        target.font = copy(source.font)
        target.fill = copy(source.fill)
        target.border = copy(source.border)
        target.alignment = copy(source.alignment)
        target.number_format = source.number_format
        target.protection = copy(source.protection)


def template_plan_values(ws: Any, columns: dict[str, int]) -> dict[str, Any]:
    if "manager" not in columns or "plan" not in columns:
        return {}
    plans: dict[str, Any] = {}
    manager_col = columns["manager"]
    plan_col = columns["plan"]
    for row_idx in range(1, ws.max_row + 1):
        manager = ws.cell(row_idx, manager_col).value
        key = manager_key(manager)
        if not key:
            continue
        manager_text = normalize_text(manager)
        if manager_text == "\u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440" or "\u0438\u0442\u043e\u0433\u043e" in manager_text:
            continue
        plan_value = ws.cell(row_idx, plan_col).value
        if plan_value not in (None, ""):
            plans[key] = plan_value
    return plans


def clean_plan_value(value: Any) -> int | float | str | None:
    number = numeric_value(value)
    if number is None:
        return None if value in (None, "") else str(value).strip()
    if number.is_integer():
        return int(number)
    return number


def default_rows_from_sheet(ws: Any, columns: dict[str, int], first_col: int) -> list[dict[str, Any]]:
    if "manager" not in columns:
        return []
    manager_col = columns["manager"]
    plan_col = columns.get("plan")
    title_to_region = {
        normalize_text(title or region): region
        for region, title in REGION_BLOCKS
    }
    rows: list[dict[str, Any]] = []
    current_region = ""
    current_order = 1
    for row_idx in range(1, ws.max_row + 1):
        first_text = normalize_text(ws.cell(row_idx, first_col).value)
        if first_text in title_to_region:
            current_region = title_to_region[first_text]
            current_order = 1
            continue
        if not current_region:
            continue

        manager = ws.cell(row_idx, manager_col).value
        manager_text = normalize_text(manager)
        if not manager_text or manager_text == "\u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440":
            continue
        if "\u0438\u0442\u043e\u0433\u043e" in first_text or "\u0438\u0442\u043e\u0433\u043e" in manager_text:
            continue

        source_key = manager_key(manager)
        if not source_key:
            continue
        plan = clean_plan_value(ws.cell(row_idx, plan_col).value if plan_col else None)
        rows.append({
            "region": current_region,
            "source_key": source_key,
            "manager": str(manager).strip(),
            "plan": plan,
            "order": current_order,
        })
        current_order += 1
    return rows


def default_rows_by_region(defaults: list[dict[str, Any]] | None) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {region: [] for region, _title in REGION_BLOCKS}
    if not defaults:
        return grouped
    known_regions = set(grouped)
    for index, row in enumerate(defaults):
        region = str(row.get("region") or "").strip()
        if region not in known_regions:
            continue
        manager = str(row.get("manager") or "").strip()
        if not manager:
            continue
        source_key = str(row.get("source_key") or "").strip() or manager_key(manager)
        grouped[region].append({
            "region": region,
            "source_key": source_key,
            "manager": manager,
            "plan": clean_plan_value(row.get("plan")),
            "order": clean_plan_value(row.get("order")) or index + 1,
        })
    for rows in grouped.values():
        rows.sort(key=lambda item: (numeric_value(item.get("order")) or 0, simplify_key(item.get("manager"))))
    return grouped


def defaults_from_template(template_path: Path) -> list[dict[str, Any]]:
    wb = load_workbook(template_path, data_only=False)
    ws = wb[wb.sheetnames[0]]
    header_source_row = None
    for row in range(1, ws.max_row + 1):
        row_text = " ".join(normalize_text(ws.cell(row, col).value) for col in range(1, ws.max_column + 1))
        if "\u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440" in row_text and "\u043f\u043b\u0430\u043d\u043e\u0432" in row_text and "\u0432\u043d\u0435\u043f\u043b\u0430\u043d" in row_text:
            header_source_row = row
            break
    if header_source_row is None:
        return []
    header_cols = [col for col in range(1, ws.max_column + 1) if ws.cell(header_source_row, col).value not in (None, "")]
    first_col = min(header_cols)
    last_col = max(header_cols)
    columns: dict[str, int] = {}
    for col in range(first_col, last_col + 1):
        text = normalize_text(ws.cell(header_source_row, col).value)
        if "\u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440" in text:
            columns["manager"] = col
        elif "\u043f\u043b\u0430\u043d" in text and "\u0432\u0438\u0437\u0438\u0442" in text and "\u043f\u043b\u0430\u043d\u043e\u0432" not in text and "\u0432\u043d\u0435\u043f\u043b\u0430\u043d" not in text:
            columns["plan"] = col
    return default_rows_from_sheet(ws, columns, first_col)


def fill_workbook(template_path: Path, output_path: Path, region_stats: dict[str, dict[str, VisitStats]], report_date: date, defaults: list[dict[str, Any]] | None = None) -> None:
    wb = load_workbook(template_path)
    ws = wb[wb.sheetnames[0]]
    for merged_range in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(merged_range))

    header_source_row = None
    for row in range(1, ws.max_row + 1):
        row_text = " ".join(normalize_text(ws.cell(row, col).value) for col in range(1, ws.max_column + 1))
        if "\u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440" in row_text and "\u043f\u043b\u0430\u043d\u043e\u0432" in row_text and "\u0432\u043d\u0435\u043f\u043b\u0430\u043d" in row_text:
            header_source_row = row
            break
    if header_source_row is None:
        raise RuntimeError("Visit template must include a header row with Менеджер, Плановый визит, and Внеплановый визит.")

    header_cols = [col for col in range(1, ws.max_column + 1) if ws.cell(header_source_row, col).value not in (None, "")]
    first_col = min(header_cols)
    last_col = max(header_cols)
    header_values = [ws.cell(header_source_row, col).value for col in range(first_col, last_col + 1)]
    header_styles = {col: copy(ws.cell(header_source_row, col)) for col in range(first_col, last_col + 1)}
    manager_styles = {col: copy(ws.cell(header_source_row + 1, col)) for col in range(first_col, last_col + 1)}
    total_source_row = next(
        (row for row in range(header_source_row + 1, ws.max_row + 1) if "\u0438\u0442\u043e\u0433\u043e" in normalize_text(ws.cell(row, first_col).value)),
        header_source_row + 2,
    )
    total_styles = {col: copy(ws.cell(total_source_row, col)) for col in range(first_col, last_col + 1)}
    title_source_row = next(
        (
            row
            for row in range(header_source_row - 1, 0, -1)
            if any(ws.cell(row, col).value not in (None, "") for col in range(first_col, last_col + 1))
        ),
        max(1, header_source_row - 1),
    )
    title_styles = {col: copy(ws.cell(title_source_row, col)) for col in range(first_col, last_col + 1)}
    header_height = ws.row_dimensions[header_source_row].height
    manager_height = ws.row_dimensions[header_source_row + 1].height
    total_height = ws.row_dimensions[total_source_row].height
    title_height = ws.row_dimensions[title_source_row].height
    template_freeze = ws.freeze_panes

    columns: dict[str, int] = {}
    for col in range(first_col, last_col + 1):
        text = normalize_text(ws.cell(header_source_row, col).value)
        if text == "\u2116" or text == "no":
            columns["number"] = col
        elif "\u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440" in text:
            columns["manager"] = col
        elif "\u043f\u043b\u0430\u043d" in text and "\u0432\u0438\u0437\u0438\u0442" in text and "\u043f\u043b\u0430\u043d\u043e\u0432" not in text and "\u0432\u043d\u0435\u043f\u043b\u0430\u043d" not in text:
            columns["plan"] = col
        elif "\u0434\u043e\u043a\u0442\u043e\u0440" in text or "doctor" in text:
            columns["doctor"] = col
        elif "\u0432\u043d\u0435\u043f\u043b\u0430\u043d" in text:
            columns["unplanned"] = col
        elif "\u043f\u043b\u0430\u043d\u043e\u0432" in text:
            columns["planned"] = col
        elif "\u043f\u0435\u0440\u0432" in text:
            columns["first_time"] = col
        elif "\u0432\u0440\u0435\u043c\u044f" in text and "\u0432\u0438\u0437\u0438\u0442" in text:
            columns["duration"] = col
        elif "%" in str(ws.cell(header_source_row, col).value or "") or "\u0432\u044b\u043f\u043e\u043b\u043d" in text:
            columns["percent"] = col

    template_defaults = default_rows_from_sheet(ws, columns, first_col)
    default_rows = default_rows_by_region(defaults if defaults is not None else template_defaults)
    plan_values = template_plan_values(ws, columns)
    body_fill_source_col = columns.get("manager", first_col)
    normal_body_fill = copy(manager_styles[body_fill_source_col].fill)

    for key, width in (("first_time", 14), ("duration", 22)):
        if key in columns:
            letter = get_column_letter(columns[key])
            existing_width = ws.column_dimensions[letter].width or 0
            ws.column_dimensions[letter].width = max(existing_width, width)

    ws.delete_rows(1, ws.max_row)
    current_row = title_source_row

    for block_idx, (region, title) in enumerate(REGION_BLOCKS):
        if title_height:
            ws.row_dimensions[current_row].height = title_height
        for col in range(first_col, last_col + 1):
            copy_cell_style(ws.cell(current_row, col), title_styles[col])
        ws.cell(current_row, first_col).value = title or region
        ws.merge_cells(start_row=current_row, start_column=first_col, end_row=current_row, end_column=last_col)
        current_row += 1

        header_row = current_row
        if header_height:
            ws.row_dimensions[header_row].height = header_height
        for col in range(first_col, last_col + 1):
            copy_cell_style(ws.cell(header_row, col), header_styles[col])
            ws.cell(header_row, col).value = header_values[col - first_col]

        region_items = region_stats.get(region, {})
        stats_by_key: dict[str, tuple[str, VisitStats]] = {}
        for api_manager, item in region_items.items():
            key = manager_key(api_manager)
            if key and key not in stats_by_key:
                stats_by_key[key] = (api_manager, item)

        used_keys: set[str] = set()
        ordered: list[tuple[str, VisitStats, Any]] = []
        for row_default in default_rows.get(region, []):
            source_key = str(row_default.get("source_key") or "").strip() or manager_key(row_default.get("manager"))
            manager = str(row_default.get("manager") or "").strip()
            plan_value = row_default.get("plan")
            item = VisitStats()
            if source_key and source_key in stats_by_key:
                _api_manager, item = stats_by_key[source_key]
                used_keys.add(source_key)
            if manager:
                ordered.append((manager, item, plan_value))

        remaining = [
            (api_manager, item)
            for api_manager, item in region_items.items()
            if manager_key(api_manager) not in used_keys
        ]
        for api_manager, item in sorted(
            remaining,
            key=lambda item: (prefix_sort_index(region, item[1].room_prefix), item[1].room_prefix, simplify_key(item[0])),
        ):
            ordered.append((api_manager, item, plan_values.get(manager_key(api_manager))))

        body_rows = max(1, len(ordered))
        for offset in range(body_rows):
            row_idx = header_row + 1 + offset
            if manager_height:
                ws.row_dimensions[row_idx].height = manager_height
            for col in range(first_col, last_col + 1):
                copy_cell_style(ws.cell(row_idx, col), manager_styles[col])
            if offset < len(ordered):
                manager, item, plan_value = ordered[offset]
                if "number" in columns:
                    ws.cell(row_idx, columns["number"]).value = offset + 1
                if "manager" in columns:
                    ws.cell(row_idx, columns["manager"]).value = manager
                if "plan" in columns:
                    ws.cell(row_idx, columns["plan"]).value = plan_value
                if "planned" in columns:
                    ws.cell(row_idx, columns["planned"]).value = item.planned
                if "doctor" in columns:
                    ws.cell(row_idx, columns["doctor"]).value = item.doctor
                if "unplanned" in columns:
                    ws.cell(row_idx, columns["unplanned"]).value = item.unplanned
                if {"plan", "planned", "percent"}.issubset(columns):
                    plan_cell = ws.cell(row_idx, columns["plan"]).coordinate
                    planned_cell = ws.cell(row_idx, columns["planned"]).coordinate
                    percent_cell = ws.cell(row_idx, columns["percent"])
                    reset_fill(percent_cell, normal_body_fill)
                    percent_cell.value = f'=IF({plan_cell}>0,{planned_cell}/{plan_cell},"")'
                    percent_cell.number_format = "0%"
                    apply_fill(percent_cell, fill_for_percent(item.planned, plan_value))
                if "first_time" in columns:
                    cell = ws.cell(row_idx, columns["first_time"])
                    reset_fill(cell, normal_body_fill)
                    cell.value = format_visit_timestamp(item.first_visit)
                    cell.number_format = "@"
                    apply_fill(cell, fill_for_first_visit(item.first_visit))
                if "duration" in columns:
                    cell = ws.cell(row_idx, columns["duration"])
                    reset_fill(cell, normal_body_fill)
                    span = visit_span(item)
                    cell.value = format_duration_cyrillic(span)
                    cell.number_format = "@"
                    apply_fill(cell, fill_for_visit_span(span))

        total_row = header_row + body_rows + 1
        if total_height:
            ws.row_dimensions[total_row].height = total_height
        for col in range(first_col, last_col + 1):
            copy_cell_style(ws.cell(total_row, col), total_styles[col])
        ws.cell(total_row, first_col).value = "\u0418\u0422\u041e\u0413\u041e"
        body_start = header_row + 1
        body_end = header_row + body_rows
        for key in ("plan", "planned", "doctor", "unplanned"):
            if key in columns:
                col = columns[key]
                ws.cell(total_row, col).value = f"=SUM({ws.cell(body_start, col).coordinate}:{ws.cell(body_end, col).coordinate})"
        if {"plan", "planned", "percent"}.issubset(columns):
            plan_cell = ws.cell(total_row, columns["plan"]).coordinate
            planned_cell = ws.cell(total_row, columns["planned"]).coordinate
            ws.cell(total_row, columns["percent"]).value = f'=IF({plan_cell}>0,{planned_cell}/{plan_cell},"")'
            ws.cell(total_row, columns["percent"]).number_format = "0%"
        if "first_time" in columns:
            ws.cell(total_row, columns["first_time"]).value = ""
        if "duration" in columns:
            ws.cell(total_row, columns["duration"]).value = ""

        manager_col = columns.get("manager", first_col + 1)
        ws.merge_cells(start_row=total_row, start_column=first_col, end_row=total_row, end_column=manager_col)
        current_row = total_row + 4

    ws.freeze_panes = template_freeze

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)

def save_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def visit_dates(args: argparse.Namespace) -> list[date]:
    if args.start_date or args.end_date:
        if not args.start_date or not args.end_date:
            raise ValueError("--start-date and --end-date must be used together")
        start = parse_ddmmyyyy(args.start_date)
        end = parse_ddmmyyyy(args.end_date)
        if end < start:
            raise ValueError("--end-date must not be earlier than --start-date")
        days = (end - start).days
        return [start + timedelta(days=offset) for offset in range(days + 1)]
    return [parse_ddmmyyyy(args.date)]


def run_report_for_date(args: argparse.Namespace, project_dir: Path, template_path: Path, report_date: date, password: str | None) -> dict[str, Any]:
    date_text = report_date.strftime("%d.%m.%Y")
    output_path = Path(args.output) if args.output and len(args.report_dates) == 1 else project_dir / "outputs" / f"visits_{report_date:%Y%m%d}_filled.xlsx"
    raw_path = project_dir / "responses" / f"visits_{report_date:%Y%m%d}.json"

    if args.input_json:
        raw = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        raw_source = str(args.input_json)
    else:
        if not password:
            raise ValueError("SmartUp password is required")
        raw = request_visits(args.username, password, date_text, args.filial_id, args.project_code)
        save_json(raw_path, raw)
        raw_source = str(raw_path)

    rows = flatten_rows(raw)
    region_stats, skipped_rows = aggregate_visits_by_region(rows, report_date)
    fill_workbook(template_path, output_path, region_stats, report_date)
    stats = merge_region_stats(region_stats)

    return {
        "date": date_text,
        "endpoint": ENDPOINT,
        "template": str(template_path),
        "output": str(output_path),
        "raw_json": raw_source,
        "api_rows": len(rows),
        "managers_from_response": len(stats),
        "filled_visits": sum(item.total for item in stats.values()),
        "skipped_rows_without_manager": skipped_rows,
        "top_managers": sorted(((k, v.total) for k, v in stats.items()), key=lambda x: x[1], reverse=True)[:20],
    }


def main() -> int:
    project_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Fetch SmartUp visits and fill the visit Excel template.")
    parser.add_argument("--date", default=DEFAULT_DATE, help="Visit date in DD.MM.YYYY format")
    parser.add_argument("--start-date", default=None, help="First visit date in DD.MM.YYYY format")
    parser.add_argument("--end-date", default=None, help="Last visit date in DD.MM.YYYY format")
    parser.add_argument("--username", default=os.getenv("SMARTUP_USERNAME", "admin@jnslabs"))
    parser.add_argument("--password", default=os.getenv("SMARTUP_PASSWORD"))
    parser.add_argument("--filial-id", default=os.getenv("SMARTUP_FILIAL_ID", DEFAULT_FILIAL_ID))
    parser.add_argument("--project-code", default=os.getenv("SMARTUP_PROJECT_CODE", DEFAULT_PROJECT_CODE))
    parser.add_argument("--template", default=None, help="Path to the target Excel workbook/template")
    parser.add_argument("--output", default=None, help="Output workbook path")
    parser.add_argument("--input-json", default=None, help="Use a saved JSON response instead of calling the API")
    args = parser.parse_args()

    args.report_dates = visit_dates(args)
    if args.output and len(args.report_dates) > 1:
        raise ValueError("--output can only be used with a single report date")
    template_path = Path(args.template) if args.template else find_template_workbook(project_dir)
    password = None if args.input_json else (args.password or getpass("SmartUp password: "))

    summary = {
        "reports": [run_report_for_date(args, project_dir, template_path, report_date, password) for report_date in args.report_dates]
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())




