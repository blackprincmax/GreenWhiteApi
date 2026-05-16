from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from io import BytesIO
from pathlib import Path
import os
import sqlite3
from typing import Iterable
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from report_config import DEFAULT_DB_PATH
from settings_store import load_report_rows


DATE_FMT = "%Y-%m-%d"
try:
    REPORT_TIME_ZONE = ZoneInfo("Asia/Tashkent")
except Exception:
    REPORT_TIME_ZONE = timezone(timedelta(hours=5), "Asia/Tashkent")


@dataclass(frozen=True)
class RegionReportRow:
    number: int
    region: str
    representative: str
    plan: int
    active_doctors: int
    active_added: int
    ten_active_doctors: int
    prescribing_doctors_day: int
    recipes_day: int
    reliability: float
    added_to_bot: int
    percent_of_plan: float
    doctors_over_5: int
    doctors_over_5_percent: float
    doctors_over_10: int
    doctors_over_10_percent: float
    active_day: int
    active_day_percent: float
    inactive_day: int
    matched_region_names: list[str]


@dataclass(frozen=True)
class DailyReport:
    selected_date: date
    rows: list[RegionReportRow]
    totals: dict[str, float]
    db_path: str


def parse_report_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, DATE_FMT).date()
    except ValueError:
        return None


def current_report_date() -> date:
    return datetime.now(REPORT_TIME_ZONE).date()


def pct(value: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round((value / total) * 100, 1)


def ratio(value: int | float, total: int | float) -> float:
    if not total:
        return 0.0
    return round(value / total, 3)


def db_path() -> str:
    return os.getenv("RECIPE_TRACK_DB_PATH", DEFAULT_DB_PATH)


def connect() -> sqlite3.Connection:
    path = db_path()
    if not Path(path).exists():
        raise FileNotFoundError(
            f"RecipeTrack database was not found: {path}. "
            "Set RECIPE_TRACK_DB_PATH in .env."
        )
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


def date_bounds(selected_date: date) -> tuple[str, str]:
    start_local = datetime.combine(selected_date, time.min, tzinfo=REPORT_TIME_ZONE)
    end_local = start_local + timedelta(days=1)
    start = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")


def region_id_map(con: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    rows = con.execute("select id, name_ru, name_uz from app_region").fetchall()
    mapping: dict[str, tuple[int, str]] = {}
    for row in rows:
        for name in (row["name_ru"], row["name_uz"]):
            if name:
                mapping[name.casefold()] = (row["id"], row["name_ru"])
    return mapping


def match_region_ids(mapping: dict[str, tuple[int, str]], aliases: Iterable[str]) -> tuple[list[int], list[str]]:
    ids: list[int] = []
    names: list[str] = []
    for alias in aliases:
        matched = mapping.get(alias.casefold())
        if not matched:
            continue
        region_id, region_name = matched
        if region_id not in ids:
            ids.append(region_id)
            names.append(region_name)
    return ids, names


def placeholders(values: list[int]) -> str:
    return ",".join("?" for _ in values)


def scalar(con: sqlite3.Connection, query: str, params: tuple = ()) -> int:
    row = con.execute(query, params).fetchone()
    return int(row[0] or 0)


def count_added_to_bot(con: sqlite3.Connection, region_ids: list[int], end: str) -> int:
    if not region_ids:
        return 0
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(*) from (
            select u.id, count(r.id) as approved_count
            from app_user u
            join app_organization o on o.id = u.organization_id
            left join app_receipt r
              on r.user_id = u.id
             and r.status = 'approved'
             and r.created_at < ?
            where o.region_id in ({marks})
            group by u.id
            having approved_count > 0
        ) t
        """,
        (end, *region_ids),
    )


def count_active_doctors(con: sqlite3.Connection, region_ids: list[int], end: str) -> int:
    if not region_ids:
        return 0
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(*) from (
            select u.id, count(r.id) as approved_count
            from app_user u
            join app_organization o on o.id = u.organization_id
            left join app_receipt r
              on r.user_id = u.id
             and r.status = 'approved'
             and r.created_at < ?
            where o.region_id in ({marks})
            group by u.id
            having approved_count > 0
        ) t
        """,
        (end, *region_ids),
    )


def count_active_added(con: sqlite3.Connection, region_ids: list[int], start: str, end: str) -> int:
    if not region_ids:
        return 0
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(*) from (
            select u.id, min(r.created_at) as first_approved_at
            from app_user u
            join app_organization o on o.id = u.organization_id
            join app_receipt r
              on r.user_id = u.id
             and r.status = 'approved'
            where o.region_id in ({marks})
            group by u.id
            having first_approved_at >= ? and first_approved_at < ?
        ) t
        """,
        (*region_ids, start, end),
    )


def count_users_by_cumulative_receipts(
    con: sqlite3.Connection,
    region_ids: list[int],
    end: str,
    operator: str,
    threshold: int,
) -> int:
    if not region_ids:
        return 0
    if operator not in (">", ">="):
        raise ValueError("Unsupported operator")
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(*) from (
            select u.id, count(r.id) as approved_count
            from app_user u
            join app_organization o on o.id = u.organization_id
            left join app_receipt r
              on r.user_id = u.id
             and r.status = 'approved'
             and r.created_at < ?
            where o.region_id in ({marks})
              and u.created_at < ?
            group by u.id
            having approved_count {operator} ?
        ) t
        """,
        (end, *region_ids, end, threshold),
    )


def count_active_day(con: sqlite3.Connection, region_ids: list[int], start: str, end: str) -> int:
    if not region_ids:
        return 0
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(distinct r.user_id)
        from app_receipt r
        join app_organization o on o.id = r.organization_id
        where o.region_id in ({marks})
          and r.status = 'approved'
          and r.created_at >= ?
          and r.created_at < ?
          and r.user_id is not null
        """,
        (*region_ids, start, end),
    )


def count_prescribing_day(con: sqlite3.Connection, region_ids: list[int], start: str, end: str) -> int:
    if not region_ids:
        return 0
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(distinct r.user_id)
        from app_receipt r
        join app_organization o on o.id = r.organization_id
        where o.region_id in ({marks})
          and r.status = 'approved'
          and r.created_at >= ?
          and r.created_at < ?
          and r.user_id is not null
        """,
        (*region_ids, start, end),
    )


def count_recipes_day(con: sqlite3.Connection, region_ids: list[int], start: str, end: str) -> int:
    if not region_ids:
        return 0
    marks = placeholders(region_ids)
    return scalar(
        con,
        f"""
        select count(r.id)
        from app_receipt r
        join app_organization o on o.id = r.organization_id
        where o.region_id in ({marks})
          and r.status = 'approved'
          and r.created_at >= ?
          and r.created_at < ?
        """,
        (*region_ids, start, end),
    )


def build_report(selected_date: date) -> DailyReport:
    start, end = date_bounds(selected_date)
    with connect() as con:
        mapping = region_id_map(con)
        rows: list[RegionReportRow] = []
        for config in load_report_rows():
            region_ids, region_names = match_region_ids(mapping, config["aliases"])
            active_doctors = count_active_doctors(con, region_ids, end)
            active_added = count_active_added(con, region_ids, start, end)
            ten_active_doctors = count_users_by_cumulative_receipts(con, region_ids, end, ">=", 10)
            added = count_added_to_bot(con, region_ids, end)
            over_5 = count_users_by_cumulative_receipts(con, region_ids, end, ">", 5)
            over_10 = ten_active_doctors
            active = count_active_day(con, region_ids, start, end)
            prescribing = count_prescribing_day(con, region_ids, start, end)
            recipes = count_recipes_day(con, region_ids, start, end)

            rows.append(
                RegionReportRow(
                    number=config["number"],
                    region=config["display"],
                    representative=config["representative"],
                    plan=config["plan"],
                    active_doctors=active_doctors,
                    active_added=active_added,
                    ten_active_doctors=ten_active_doctors,
                    prescribing_doctors_day=prescribing,
                    recipes_day=recipes,
                    reliability=ratio(recipes, prescribing),
                    added_to_bot=added,
                    percent_of_plan=pct(added, config["plan"]),
                    doctors_over_5=over_5,
                    doctors_over_5_percent=pct(over_5, added),
                    doctors_over_10=over_10,
                    doctors_over_10_percent=pct(over_10, added),
                    active_day=active,
                    active_day_percent=pct(active, added),
                    inactive_day=max(added - active, 0),
                    matched_region_names=region_names,
                )
            )

    totals = {
        "plan": sum(row.plan for row in rows),
        "active_doctors": sum(row.active_doctors for row in rows),
        "active_added": sum(row.active_added for row in rows),
        "ten_active_doctors": sum(row.ten_active_doctors for row in rows),
        "added_to_bot": sum(row.added_to_bot for row in rows),
        "doctors_over_5": sum(row.doctors_over_5 for row in rows),
        "doctors_over_10": sum(row.doctors_over_10 for row in rows),
        "active_day": sum(row.active_day for row in rows),
        "inactive_day": sum(row.inactive_day for row in rows),
        "prescribing_doctors_day": sum(row.prescribing_doctors_day for row in rows),
        "recipes_day": sum(row.recipes_day for row in rows),
    }
    totals["percent_of_plan"] = pct(totals["added_to_bot"], totals["plan"])
    totals["doctors_over_5_percent"] = pct(totals["doctors_over_5"], totals["added_to_bot"])
    totals["doctors_over_10_percent"] = pct(totals["doctors_over_10"], totals["added_to_bot"])
    totals["active_day_percent"] = pct(totals["active_day"], totals["added_to_bot"])
    totals["reliability"] = ratio(totals["recipes_day"], totals["prescribing_doctors_day"])

    return DailyReport(
        selected_date=selected_date,
        rows=rows,
        totals=totals,
        db_path=db_path(),
    )


def export_report_xlsx(report: DailyReport) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "kunlik"
    ws.merge_cells("C2:O2")
    ws["C2"] = f"Ежедневный отчет за {report.selected_date.strftime('%d.%m.%Y')}"
    ws["C2"].font = Font(bold=True, size=13)
    ws["C2"].alignment = Alignment(horizontal="center", vertical="center")

    headers = [
        "№",
        "Регион",
        "Представитель",
        "Добавлено в бот",
        "План",
        "Добавлено активных",
        "Врачей > 5 рецептов",
        "Врачей ≥ 10 рецептов",
        "Неактивных за день",
        "Количество врачей, выписывающих рецепты в день",
        "Рецептов за день",
        "Степень достоверности\n(рецептов за день / врачей)",
    ]
    for column_offset, header in enumerate(headers, start=3):
        ws.cell(row=4, column=column_offset, value=header)

    for row_index, row in enumerate(report.rows, start=5):
        ws.cell(row=row_index, column=3, value=row.number)
        ws.cell(row=row_index, column=4, value=row.region)
        ws.cell(row=row_index, column=5, value=row.representative)
        ws.cell(row=row_index, column=6, value=row.added_to_bot)
        ws.cell(row=row_index, column=7, value=row.plan)
        ws.cell(row=row_index, column=8, value=row.active_added or "")
        ws.cell(row=row_index, column=9, value=row.doctors_over_5)
        ws.cell(row=row_index, column=10, value=row.doctors_over_10)
        ws.cell(row=row_index, column=11, value=row.inactive_day)
        ws.cell(row=row_index, column=12, value=row.prescribing_doctors_day)
        ws.cell(row=row_index, column=13, value=row.recipes_day)
        ws.cell(row=row_index, column=14, value=row.reliability)

    total_row = 18
    ws.cell(row=total_row, column=4, value="ИТОГО")
    ws.cell(row=total_row, column=6, value=report.totals["added_to_bot"])
    ws.cell(row=total_row, column=7, value=report.totals["plan"])
    ws.cell(row=total_row, column=8, value=report.totals["active_added"])
    ws.cell(row=total_row, column=9, value=report.totals["doctors_over_5"])
    ws.cell(row=total_row, column=10, value=report.totals["doctors_over_10"])
    ws.cell(row=total_row, column=11, value=report.totals["inactive_day"])
    ws.cell(row=total_row, column=12, value=report.totals["prescribing_doctors_day"])
    ws.cell(row=total_row, column=13, value=report.totals["recipes_day"])
    ws.cell(row=total_row, column=14, value=report.totals["reliability"])

    style_daily_sheet(ws, total_row)

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def style_daily_sheet(ws, total_row: int) -> None:
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="F3F4F6")
    widths = {
        "C": 5,
        "D": 24,
        "E": 28,
        "F": 18,
        "G": 14,
        "H": 18,
        "I": 18,
        "J": 18,
        "K": 20,
        "L": 24,
        "M": 17,
        "N": 17,
        "O": 4,
    }
    for col, width in widths.items():
        ws.column_dimensions[col].width = width

    for row in ws.iter_rows(min_row=4, max_row=total_row, min_col=3, max_col=14):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for cell in ws[4]:
        if cell.value:
            cell.font = Font(bold=True)
            cell.fill = header_fill

    for cell in ws[total_row]:
        if cell.value is not None:
            cell.font = Font(bold=True)

    for row_index in range(5, total_row + 1):
        ws[f"N{row_index}"].number_format = "0.00"

    ws.row_dimensions[2].height = 24
    ws.row_dimensions[4].height = 60
    ws.freeze_panes = "C5"
