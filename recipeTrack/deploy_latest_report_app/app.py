from __future__ import annotations

from io import BytesIO
import os

from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, send_file, url_for

load_dotenv()

from remote_db import sync_remote_db_if_enabled
from reports import build_report, current_report_date, export_report_xlsx, parse_report_date
from manager_reports import export_manager_reports_xlsx
from settings_store import load_report_rows, save_report_rows, settings_path


app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")


@app.route("/")
def index():
    return redirect(url_for("report", date=current_report_date().isoformat()))


@app.route("/today")
def today_report():
    return redirect(url_for("report", date=current_report_date().isoformat()))


@app.route("/report")
def report():
    selected_date = parse_report_date(request.args.get("date")) or current_report_date()
    try:
        remote_status = sync_remote_db_if_enabled()
        report_data = build_report(selected_date)
    except Exception as exc:
        return render_template("error.html", error=str(exc)), 500
    return render_template(
        "report.html",
        report=report_data,
        saved=request.args.get("saved"),
        remote_status=remote_status,
    )


@app.route("/settings", methods=["GET", "POST"])
def edit_settings():
    selected_date = parse_report_date(request.values.get("date")) or current_report_date()
    error = None

    if request.method == "POST":
        try:
            save_report_rows(request.form)
        except ValueError as exc:
            error = str(exc)
        else:
            return redirect(url_for("report", date=selected_date.isoformat(), saved="settings"))

    return render_template(
        "settings.html",
        rows=load_report_rows(),
        selected_date=selected_date,
        settings_path=settings_path(),
        error=error,
    )


@app.route("/download")
def download():
    selected_date = parse_report_date(request.args.get("date")) or current_report_date()
    sync_remote_db_if_enabled()
    report_data = build_report(selected_date)
    content = export_report_xlsx(report_data)
    filename = f"recipetrack_daily_report_{selected_date.isoformat()}.xlsx"
    return send_file(
        BytesIO(content),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/download/manager-reports")
def download_manager_reports():
    mode = (request.args.get("mode") or "date").strip().lower()
    sync_remote_db_if_enabled()

    if mode == "all":
        content = export_manager_reports_xlsx()
        filename = "recipetrack_manager_reports_all_time.xlsx"
    elif mode == "period":
        start_date = parse_report_date(request.args.get("start_date")) or current_report_date()
        end_date = parse_report_date(request.args.get("end_date")) or start_date
        if end_date < start_date:
            start_date, end_date = end_date, start_date
        content = export_manager_reports_xlsx(start_date, end_date)
        filename = f"recipetrack_manager_reports_{start_date.isoformat()}_{end_date.isoformat()}.xlsx"
    else:
        selected_date = parse_report_date(request.args.get("date")) or current_report_date()
        content = export_manager_reports_xlsx(selected_date, selected_date)
        filename = f"recipetrack_manager_reports_{selected_date.isoformat()}.xlsx"

    return send_file(
        BytesIO(content),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5050")), debug=True)
