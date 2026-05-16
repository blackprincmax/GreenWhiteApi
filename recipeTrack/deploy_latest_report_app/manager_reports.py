from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from io import BytesIO
import re
import sqlite3

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from reports import connect, date_bounds, ratio
from settings_store import load_report_rows


@dataclass(frozen=True)
class ManagerSummaryRow:
    number: int
    manager_id: int | None
    manager: str
    plan: int | None
    doctors_over_10: int
    prescribing_doctors_period: int
    recipes_period: int
    reliability: float


@dataclass(frozen=True)
class DoctorDetailRow:
    number: int
    doctor: str
    workplace: str
    cycle: int | None
    total_recipes: int
    cycle_recipes: int
    recipes_period: int


@dataclass(frozen=True)
class RegionBlock:
    region_id: int
    title: str
    rows: list[ManagerSummaryRow]
    totals: dict[str, float]


@dataclass(frozen=True)
class DoctorBlock:
    title: str
    rows: list[DoctorDetailRow]
    totals: dict[str, float]


def period_bounds(start_date: date | None = None, end_date: date | None = None) -> tuple[str | None, str | None]:
    if start_date is None or end_date is None:
        return None, None
    if end_date < start_date:
        start_date, end_date = end_date, start_date
    start, _ = date_bounds(start_date)
    _, end = date_bounds(end_date)
    return start, end


def period_label(start_date: date | None = None, end_date: date | None = None) -> str:
    if start_date is None or end_date is None:
        return "\u0437\u0430 \u0432\u0441\u0435 \u0432\u0440\u0435\u043c\u044f"
    if end_date < start_date:
        start_date, end_date = end_date, start_date
    if start_date == end_date:
        return start_date.strftime("%d.%m.%Y")
    return f"{start_date.strftime('%d.%m.%Y')} - {end_date.strftime('%d.%m.%Y')}"


def scalar(con: sqlite3.Connection, query: str, params: tuple = ()) -> int:
    row = con.execute(query, params).fetchone()
    return int(row[0] or 0)


def _date_filter(alias: str, start: str | None, end: str | None) -> tuple[str, tuple]:
    if start is None or end is None:
        return "", ()
    return f" and {alias}.created_at >= ? and {alias}.created_at < ?", (start, end)


def _until_filter(alias: str, end: str | None) -> tuple[str, tuple]:
    if end is None:
        return "", ()
    return f" and {alias}.created_at < ?", (end,)


def _manager_clause(manager_id: int | None) -> str:
    if manager_id is None:
        return "o.manager_id is null"
    return "o.manager_id = ?"


def _manager_params(manager_id: int | None) -> tuple:
    return () if manager_id is None else (manager_id,)


def _region_display_map(con: sqlite3.Connection) -> dict[int, str]:
    rows = con.execute("select id, name_ru, name_uz from app_region order by id").fetchall()
    display_by_region = {row["id"]: (row["name_ru"] or row["name_uz"] or "\u0420\u0435\u0433\u0438\u043e\u043d") for row in rows}

    alias_to_display: dict[str, str] = {}
    for config in load_report_rows():
        display = str(config.get("display") or "").strip()
        for alias in config.get("aliases", []):
            if alias and display:
                alias_to_display[str(alias).casefold()] = display

    for row in rows:
        for name in (row["name_ru"], row["name_uz"]):
            if name and name.casefold() in alias_to_display:
                display_by_region[row["id"]] = alias_to_display[name.casefold()]
                break
    return display_by_region


def _regions(con: sqlite3.Connection) -> list[dict]:
    display_map = _region_display_map(con)
    rows = con.execute("select id, name_ru, name_uz from app_region order by id").fetchall()
    return [{"id": row["id"], "title": display_map[row["id"]]} for row in rows]


def _manager_options(con: sqlite3.Connection, region_id: int) -> list[dict]:
    rows = con.execute(
        """
        select m.id, coalesce(m.name, '\u0411\u0435\u0437 \u043c\u0435\u043d\u0435\u0434\u0436\u0435\u0440\u0430') as name, count(distinct u.id) as doctor_count
        from app_organization o
        left join app_manager m on m.id = o.manager_id
        left join app_user u
          on u.organization_id = o.id
         and u.user_type = 'doctor'
         and coalesce(u.is_active, 1) = 1
        where o.region_id = ?
        group by m.id, m.name
        having doctor_count > 0
        order by case when m.id is null then 1 else 0 end, m.name
        """,
        (region_id,),
    ).fetchall()
    return [{"id": row["id"], "name": row["name"], "doctor_count": row["doctor_count"]} for row in rows]


def _count_manager_doctors_over_receipts(
    con: sqlite3.Connection,
    region_id: int,
    manager_id: int | None,
    start: str | None,
    end: str | None,
    threshold: int,
) -> int:
    clause = _manager_clause(manager_id)
    params = _manager_params(manager_id)
    date_sql, date_params = _date_filter("r", start, end)
    return scalar(
        con,
        f"""
        select count(*) from (
            select u.id, count(r.id) as approved_count
            from app_user u
            join app_organization o on o.id = u.organization_id
            join app_receipt r
              on r.user_id = u.id
             and r.status = 'approved'
             {date_sql}
            where o.region_id = ?
              and {clause}
            group by u.id
            having approved_count >= ?
        ) t
        """,
        (*date_params, region_id, *params, threshold),
    )


def _count_manager_prescribing(
    con: sqlite3.Connection,
    region_id: int,
    manager_id: int | None,
    start: str | None,
    end: str | None,
) -> int:
    clause = _manager_clause(manager_id)
    params = _manager_params(manager_id)
    date_sql, date_params = _date_filter("r", start, end)
    return scalar(
        con,
        f"""
        select count(distinct r.user_id)
        from app_receipt r
        join app_organization o on o.id = r.organization_id
        where o.region_id = ?
          and {clause}
          and r.status = 'approved'
          {date_sql}
          and r.user_id is not null
        """,
        (region_id, *params, *date_params),
    )


def _count_manager_recipes(
    con: sqlite3.Connection,
    region_id: int,
    manager_id: int | None,
    start: str | None,
    end: str | None,
) -> int:
    clause = _manager_clause(manager_id)
    params = _manager_params(manager_id)
    date_sql, date_params = _date_filter("r", start, end)
    return scalar(
        con,
        f"""
        select count(r.id)
        from app_receipt r
        join app_organization o on o.id = r.organization_id
        where o.region_id = ?
          and {clause}
          and r.status = 'approved'
          {date_sql}
        """,
        (region_id, *params, *date_params),
    )


def build_manager_summary_blocks(start_date: date | None = None, end_date: date | None = None) -> list[RegionBlock]:
    start, end = period_bounds(start_date, end_date)
    blocks: list[RegionBlock] = []
    with connect() as con:
        for region in _regions(con):
            rows: list[ManagerSummaryRow] = []
            for number, manager in enumerate(_manager_options(con, region["id"]), start=1):
                manager_id = manager["id"]
                doctors_over_10 = _count_manager_doctors_over_receipts(con, region["id"], manager_id, start, end, 10)
                prescribing = _count_manager_prescribing(con, region["id"], manager_id, start, end)
                recipes = _count_manager_recipes(con, region["id"], manager_id, start, end)
                rows.append(
                    ManagerSummaryRow(
                        number=number,
                        manager_id=manager_id,
                        manager=manager["name"],
                        plan=None,
                        doctors_over_10=doctors_over_10,
                        prescribing_doctors_period=prescribing,
                        recipes_period=recipes,
                        reliability=ratio(recipes, prescribing),
                    )
                )
            totals = {
                "doctors_over_10": sum(row.doctors_over_10 for row in rows),
                "prescribing_doctors_period": sum(row.prescribing_doctors_period for row in rows),
                "recipes_period": sum(row.recipes_period for row in rows),
            }
            totals["reliability"] = ratio(totals["recipes_period"], totals["prescribing_doctors_period"])
            blocks.append(RegionBlock(region_id=region["id"], title=region["title"], rows=rows, totals=totals))
    return blocks


def _doctor_rows_for_manager(
    con: sqlite3.Connection,
    region_id: int,
    manager_id: int | None,
    start: str | None,
    end: str | None,
) -> list[DoctorDetailRow]:
    clause = _manager_clause(manager_id)
    params = _manager_params(manager_id)
    period_sql, period_params = _date_filter("period_receipt", start, end)
    total_sql, total_params = _until_filter("total_receipt", end)
    rows = con.execute(
        f"""
        select
            u.full_name,
            o.name as workplace,
            count(distinct total_receipt.id) as total_recipes,
            count(distinct period_receipt.id) as recipes_period
        from app_user u
        join app_organization o on o.id = u.organization_id
        left join app_receipt total_receipt
          on total_receipt.user_id = u.id
         and total_receipt.status = 'approved'
         {total_sql}
        left join app_receipt period_receipt
          on period_receipt.user_id = u.id
         and period_receipt.status = 'approved'
         {period_sql}
        where o.region_id = ?
          and {clause}
          and u.user_type = 'doctor'
          and coalesce(u.is_active, 1) = 1
        group by u.id, u.full_name, o.name
        order by recipes_period desc, total_recipes desc, u.full_name
        """,
        (*total_params, *period_params, region_id, *params),
    ).fetchall()

    detail_rows: list[DoctorDetailRow] = []
    for number, row in enumerate(rows, start=1):
        total_recipes = int(row["total_recipes"] or 0)
        cycle = total_recipes // 100
        detail_rows.append(
            DoctorDetailRow(
                number=number,
                doctor=row["full_name"] or "",
                workplace=row["workplace"] or "",
                cycle=cycle if cycle > 0 else None,
                total_recipes=total_recipes,
                cycle_recipes=total_recipes % 100,
                recipes_period=int(row["recipes_period"] or 0),
            )
        )
    return detail_rows


def build_doctor_blocks(start_date: date | None = None, end_date: date | None = None) -> list[DoctorBlock]:
    start, end = period_bounds(start_date, end_date)
    blocks: list[DoctorBlock] = []
    with connect() as con:
        for region in _regions(con):
            for manager in _manager_options(con, region["id"]):
                rows = _doctor_rows_for_manager(con, region["id"], manager["id"], start, end)
                if not rows:
                    continue
                totals = {
                    "cycle": sum(row.cycle or 0 for row in rows),
                    "cycle_recipes": sum(row.cycle_recipes for row in rows),
                    "recipes_period": sum(row.recipes_period for row in rows),
                }
                blocks.append(DoctorBlock(title=f"{manager['name']} - {region['title']}", rows=rows, totals=totals))
    return blocks


def safe_sheet_name(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[\\/*?:\[\]]", "_", value or fallback).strip() or fallback
    return cleaned[:31]


def export_manager_reports_xlsx(start_date: date | None = None, end_date: date | None = None) -> bytes:
    summary_blocks = build_manager_summary_blocks(start_date, end_date)
    doctor_blocks = build_doctor_blocks(start_date, end_date)
    label = period_label(start_date, end_date)

    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "\u041c\u0435\u043d\u0435\u0434\u0436\u0435\u0440\u044b"
    detail_ws = wb.create_sheet("\u0412\u0440\u0430\u0447\u0438")

    _write_summary_sheet(summary_ws, summary_blocks, label)
    _write_detail_sheet(detail_ws, doctor_blocks, label)

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def _style_range(ws, min_row: int, max_row: int, min_col: int, max_col: int) -> None:
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row in ws.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _wrapped_line_count(value: object, chars_per_line: int) -> int:
    text = str(value or "").strip()
    if not text:
        return 1
    lines = 0
    for part in re.split(r"\r?\n", text):
        lines += max(1, (len(part) + chars_per_line - 1) // chars_per_line)
    return lines


def _detail_row_height(row: DoctorDetailRow) -> int:
    lines = max(
        _wrapped_line_count(row.doctor, 34),
        _wrapped_line_count(row.workplace, 30),
    )
    return max(26, min(92, 18 * lines + 8))


def _set_summary_widths(ws) -> None:
    widths = {"B": 6, "C": 38, "D": 14, "E": 18, "F": 28, "G": 18, "H": 28}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width


def _set_detail_widths(ws) -> None:
    widths = {"B": 8, "C": 48, "D": 42, "E": 10, "F": 24, "G": 20}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width


def _write_summary_sheet(ws, blocks: list[RegionBlock], label: str) -> None:
    _set_summary_widths(ws)
    row = 3
    for block in blocks:
        title = f"{block.title} ({label})"
        row = _write_manager_summary_block(ws, row, title, block.rows, block.totals) + 2


def _write_detail_sheet(ws, blocks: list[DoctorBlock], label: str) -> None:
    _set_detail_widths(ws)
    row = 2
    if not blocks:
        row = _write_manager_detail_block(
            ws,
            row,
            f"\u0412\u0441\u0435 \u0432\u0440\u0430\u0447\u0438 ({label})",
            [],
            {"cycle": 0, "cycle_recipes": 0, "recipes_period": 0},
        )
        return
    for block in blocks:
        title = f"{block.title} ({label})"
        row = _write_manager_detail_block(ws, row, title, block.rows, block.totals) + 2


def _write_manager_summary_block(ws, title_row: int, title: str, rows: list[ManagerSummaryRow], totals: dict) -> int:
    header_fill = PatternFill("solid", fgColor="00B050")
    title_fill = PatternFill("solid", fgColor="FFFF00")
    left_fill = PatternFill("solid", fgColor="D6DCE4")
    data_fill = PatternFill("solid", fgColor="ACB9CA")

    ws.merge_cells(start_row=title_row, start_column=2, end_row=title_row, end_column=8)
    ws.cell(row=title_row, column=2, value=title)
    ws.cell(row=title_row, column=2).font = Font(bold=True, size=28)
    ws.cell(row=title_row, column=2).fill = title_fill
    ws.cell(row=title_row, column=2).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[title_row].height = 52

    header_row = title_row + 1
    headers = [
        "\u2116",
        "\u041c\u0435\u043d\u0435\u0434\u0436\u0435\u0440",
        "\u041f\u043b\u0430\u043d",
        "\u0412\u0440\u0430\u0447\u0435\u0439 \u2265 10 \u0440\u0435\u0446\u0435\u043f\u0442\u043e\u0432",
        "\u041a\u043e\u043b\u0438\u0447\u0435\u0441\u0442\u0432\u043e \u0432\u0440\u0430\u0447\u0435\u0439, \u0432\u044b\u043f\u0438\u0441\u044b\u0432\u0430\u044e\u0449\u0438\u0445 \u0440\u0435\u0446\u0435\u043f\u0442\u044b \u0432 \u043f\u0435\u0440\u0438\u043e\u0434",
        "\u0420\u0435\u0446\u0435\u043f\u0442\u043e\u0432 \u0437\u0430 \u043f\u0435\u0440\u0438\u043e\u0434",
        "\u0421\u0442\u0435\u043f\u0435\u043d\u044c \u0434\u043e\u0441\u0442\u043e\u0432\u0435\u0440\u043d\u043e\u0441\u0442\u0438\n(\u0440\u0435\u0446\u0435\u043f\u0442\u043e\u0432 / \u0432\u0440\u0430\u0447\u0435\u0439)",
    ]
    for col, header in enumerate(headers, start=2):
        cell = ws.cell(row=header_row, column=col, value=header)
        cell.font = Font(bold=True, size=14)
        cell.fill = header_fill
    ws.row_dimensions[header_row].height = 88

    data_start = header_row + 1
    for row_index, row in enumerate(rows, start=data_start):
        values = [
            row.number,
            row.manager,
            "" if row.plan is None else row.plan,
            row.doctors_over_10,
            row.prescribing_doctors_period,
            row.recipes_period,
            row.reliability,
        ]
        for col, value in enumerate(values, start=2):
            ws.cell(row=row_index, column=col, value=value)
        ws.row_dimensions[row_index].height = 27

    total_row = data_start + len(rows)
    ws.merge_cells(start_row=total_row, start_column=2, end_row=total_row, end_column=3)
    ws.cell(row=total_row, column=2, value="\u0418\u0422\u041e\u0413\u041e")
    ws.cell(row=total_row, column=5, value=totals["doctors_over_10"])
    ws.cell(row=total_row, column=6, value=totals["prescribing_doctors_period"])
    ws.cell(row=total_row, column=7, value=totals["recipes_period"])
    ws.cell(row=total_row, column=8, value=totals["reliability"])
    ws.row_dimensions[total_row].height = 27

    _style_range(ws, title_row, total_row, 2, 8)
    for row_index in range(data_start, total_row):
        ws.cell(row=row_index, column=2).fill = left_fill
        ws.cell(row=row_index, column=3).fill = left_fill
        for col in range(4, 9):
            ws.cell(row=row_index, column=col).fill = data_fill
    for col in range(2, 9):
        cell = ws.cell(row=total_row, column=col)
        cell.fill = header_fill
        cell.font = Font(bold=True, size=16)
    for row_index in range(data_start, total_row + 1):
        ws.cell(row=row_index, column=8).number_format = "0.00"
    return total_row


def _write_manager_detail_block(ws, title_row: int, title: str, rows: list[DoctorDetailRow], totals: dict) -> int:
    header_fill = PatternFill("solid", fgColor="00B050")
    title_fill = PatternFill("solid", fgColor="FFFF00")
    left_fill = PatternFill("solid", fgColor="D6DCE4")
    data_fill = PatternFill("solid", fgColor="ACB9CA")
    total_highlight_fill = PatternFill("solid", fgColor="ED7D31")

    ws.merge_cells(start_row=title_row, start_column=2, end_row=title_row, end_column=7)
    ws.cell(row=title_row, column=2, value=title)
    ws.cell(row=title_row, column=2).font = Font(bold=True, size=22)
    ws.cell(row=title_row, column=2).fill = title_fill
    ws.cell(row=title_row, column=2).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[title_row].height = 36

    header_row = title_row + 1
    headers = [
        "\u2116",
        "\u0424\u0418\u0428 \u0414\u041e\u041a\u0422\u041e\u0420",
        "\u041c\u0435\u0441\u0442\u043e \u0440\u0430\u0431\u043e\u0442\u044b",
        "\u0446\u0438\u043a\u043b",
        "\u043e\u0431\u0449\u0435\u0435 \u043a\u043e\u043b\u0438\u0447\u0435\u0441\u0442\u0432\u043e\n\u0440\u0435\u0446\u0435\u043f\u0442\u043e\u0432",
        "\u0420\u0435\u0446\u0435\u043f\u0442\u043e\u0432 \u0437\u0430 \u043f\u0435\u0440\u0438\u043e\u0434",
    ]
    for col, header in enumerate(headers, start=2):
        cell = ws.cell(row=header_row, column=col, value=header)
        cell.font = Font(bold=True, size=14)
        cell.fill = header_fill
    ws.row_dimensions[header_row].height = 52

    data_start = header_row + 1
    for row_index, row in enumerate(rows, start=data_start):
        values = [row.number, row.doctor, row.workplace, "" if row.cycle is None else row.cycle, row.cycle_recipes, row.recipes_period]
        for col, value in enumerate(values, start=2):
            ws.cell(row=row_index, column=col, value=value)
        ws.row_dimensions[row_index].height = _detail_row_height(row)

    total_row = data_start + len(rows)
    ws.merge_cells(start_row=total_row, start_column=2, end_row=total_row, end_column=3)
    ws.cell(row=total_row, column=2, value="\u0418\u0422\u041e\u0413\u041e")
    ws.cell(row=total_row, column=5, value=totals["cycle"])
    ws.cell(row=total_row, column=6, value=totals["cycle_recipes"])
    ws.cell(row=total_row, column=7, value=totals["recipes_period"])
    ws.row_dimensions[total_row].height = 26

    _style_range(ws, title_row, total_row, 2, 7)
    for row_index in range(data_start, total_row):
        ws.cell(row=row_index, column=2).fill = left_fill
        ws.cell(row=row_index, column=3).fill = left_fill
        for col in range(4, 8):
            ws.cell(row=row_index, column=col).fill = data_fill
    for row_index, detail_row in enumerate(rows, start=data_start):
        if detail_row.cycle_recipes >= 90:
            ws.cell(row=row_index, column=6).fill = total_highlight_fill
    for col in range(2, 8):
        cell = ws.cell(row=total_row, column=col)
        cell.fill = header_fill
        cell.font = Font(bold=True, size=16)
    return total_row
