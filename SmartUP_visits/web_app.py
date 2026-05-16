from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Flask, redirect, render_template_string, request, send_file, url_for

from fetch_visits import (
    DEFAULT_FILIAL_ID,
    DEFAULT_PROJECT_CODE,
    MANAGER_ALIASES,
    REGION_BLOCKS,
    aggregate_visits_by_region,
    clean_plan_value,
    defaults_from_template,
    fill_workbook,
    find_template_workbook,
    flatten_rows,
    manager_key,
    parse_ddmmyyyy,
    request_visits,
    response_manager_name,
    save_json,
)


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULTS_PATH = PROJECT_DIR / "visit_defaults.json"
PROFILES_PATH = PROJECT_DIR / "visit_default_profiles.json"
EXTRA_FILIAL_IDS = ("18676009",)
EXTRA_MANAGER_KEYS = {
    "сайфуллаева зарнигор",
    "хамракулова обида",
    "мерчендайзер 2",
}
app = Flask(__name__)


BASE_CSS = """
:root {
  color-scheme: light;
  --green: #06a84f;
  --green-dark: #058342;
  --ink: #16201a;
  --muted: #607066;
  --line: #d8e1dc;
  --bg: #f5f8f6;
  --panel: #ffffff;
  --error: #a42323;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Segoe UI", Arial, sans-serif;
  color: var(--ink);
  background: var(--bg);
}
main {
  width: min(1120px, calc(100vw - 32px));
  margin: 32px auto;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 8px;
  box-shadow: 0 10px 34px rgba(12, 38, 22, 0.08);
  overflow: hidden;
}
header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  padding: 20px 24px;
  border-bottom: 1px solid var(--line);
  background: #fbfdfc;
}
h1 {
  margin: 0;
  font-size: 22px;
  line-height: 1.2;
  font-weight: 700;
}
a {
  color: var(--green-dark);
  font-weight: 700;
  text-decoration: none;
}
nav {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}
.page-section {
  border-top: 1px solid var(--line);
}
.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 20px 24px 0;
}
.section-heading h2 {
  margin: 0;
  font-size: 20px;
}
.date-chip, .status-chip {
  padding: 8px 10px;
  border-radius: 6px;
  border: 1px solid var(--line);
  color: var(--muted);
  font-size: 13px;
  white-space: nowrap;
}
form.report {
  padding: 24px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px 20px;
}
label {
  display: grid;
  gap: 7px;
  font-size: 13px;
  color: var(--muted);
  font-weight: 600;
}
input, select {
  width: 100%;
  height: 40px;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 8px 10px;
  font: inherit;
  color: var(--ink);
  background: #fff;
}
input:focus, select:focus {
  outline: 2px solid rgba(6, 168, 79, 0.2);
  border-color: var(--green);
}
.wide { grid-column: 1 / -1; }
.inline {
  display: flex;
  align-items: center;
  gap: 9px;
  color: var(--ink);
  font-weight: 500;
}
.inline input {
  width: 18px;
  height: 18px;
}
.actions {
  grid-column: 1 / -1;
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 12px;
  border-top: 1px solid var(--line);
  padding-top: 18px;
}
button {
  height: 42px;
  border: 0;
  border-radius: 6px;
  padding: 0 18px;
  background: var(--green);
  color: white;
  font: inherit;
  font-weight: 700;
  cursor: pointer;
}
button:hover { background: var(--green-dark); }
button.secondary {
  background: #edf5f0;
  color: var(--green-dark);
  border: 1px solid var(--line);
}
.error, .success {
  grid-column: 1 / -1;
  padding: 11px 12px;
  border-radius: 6px;
  font-size: 14px;
}
.error {
  background: #fff0f0;
  color: var(--error);
  border: 1px solid #f1caca;
}
.success {
  background: #edf9f1;
  color: var(--green-dark);
  border: 1px solid #cae9d2;
}
.defaults {
  padding: 20px 24px 24px;
}
.region {
  margin: 0 0 22px;
}
.region h2 {
  margin: 0;
  padding: 11px 12px;
  background: #ffff00;
  border: 1px solid #111;
  border-bottom: 0;
  text-align: center;
  font-size: 22px;
}
table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
}
th, td {
  border: 1px solid #111;
  padding: 4px;
  background: #d6dce4;
}
th {
  background: #00b050;
  text-align: center;
  font-size: 14px;
}
td.number {
  width: 48px;
  text-align: center;
}
td.plan {
  width: 160px;
}
td input {
  height: 34px;
  border-radius: 0;
  border-color: #9aa7b6;
  background: #fff;
}
.defaults-actions {
  position: sticky;
  bottom: 0;
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  align-items: end;
  padding-top: 14px;
  background: linear-gradient(rgba(255,255,255,0), var(--panel) 35%);
}
.defaults-actions label {
  min-width: 260px;
  text-align: left;
}
.profile-panel {
  border-top: 1px solid var(--line);
  padding-top: 14px;
}
.profile-panel p {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 14px;
}
@media (max-width: 720px) {
  main { margin: 16px auto; width: min(100vw - 20px, 1120px); }
  header, form.report, .defaults, .section-heading { padding-left: 18px; padding-right: 18px; }
  form.report { grid-template-columns: 1fr; }
  header { align-items: flex-start; flex-direction: column; }
  .section-heading { align-items: flex-start; flex-direction: column; }
  table { table-layout: auto; }
  .defaults-actions { align-items: stretch; flex-direction: column; }
}
"""


PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SmartUp Visits</title>
  <style>{{ css }}</style>
</head>
<body>
  <main>
    <header>
      <h1>SmartUp Visits Report</h1>
      <nav>
        <a href="#defaults">Edit defaults</a>
        <a href="{{ url_for('defaults_page') }}">Defaults only</a>
        <div class="date-chip">Template: {{ template_name }}</div>
      </nav>
    </header>
    <form class="report" method="post" action="/report" enctype="multipart/form-data">
      {% if error %}<div class="error">{{ error }}</div>{% endif %}
      <label>
        Report date
        <input type="date" name="report_date" value="{{ default_date }}" required>
      </label>
      <label>
        Username
        <input type="text" name="username" value="{{ username }}" autocomplete="username">
      </label>
      <label>
        Password
        <input type="password" name="password" autocomplete="current-password">
      </label>
      <label>
        Filial ID
        <input type="text" name="filial_id" value="{{ filial_id }}">
      </label>
      <label>
        Project code
        <input type="text" name="project_code" value="{{ project_code }}">
      </label>
      <label>
        Saved JSON response
        <input type="file" name="response_json" accept=".json,application/json">
      </label>
      <label class="inline wide">
        <input type="checkbox" name="use_cache" value="1" checked>
        Use saved response for this date when available
      </label>
      <div class="actions">
        <button type="submit">Build and download report</button>
      </div>
    </form>
    <section class="page-section" id="defaults">
      <div class="section-heading">
        <h2>Visit Defaults</h2>
        <span class="status-chip">{{ defaults_path }}</span>
      </div>
      <form class="defaults" method="post" action="{{ url_for('save_defaults_page') }}">
        <input type="hidden" name="return_to" value="index">
        {% if saved %}<div class="success">{{ saved }}</div>{% endif %}
        {% for region, title in regions %}
        <section class="region">
          <h2>{{ title or region }}</h2>
          <table>
            <thead>
              <tr>
                <th style="width: 56px;">№</th>
                <th>Менеджер</th>
                <th style="width: 170px;">План Количество визита</th>
              </tr>
            </thead>
            <tbody>
              {% for row in rows_by_region.get(region, []) %}
              <tr>
                <td class="number">{{ loop.index }}</td>
                <td>
                  <input type="hidden" name="region" value="{{ region }}">
                  <input type="hidden" name="source_key" value="{{ row.source_key }}">
                  <input type="text" name="manager" value="{{ row.manager }}">
                </td>
                <td class="plan">
                  <input type="number" name="plan" min="0" step="1" value="{{ row.plan if row.plan is not none else '' }}">
                </td>
              </tr>
              {% endfor %}
              <tr>
                <td class="number">+</td>
                <td>
                  <input type="hidden" name="region" value="{{ region }}">
                  <input type="hidden" name="source_key" value="">
                  <input type="text" name="manager" value="" placeholder="New manager">
                </td>
                <td class="plan">
                  <input type="number" name="plan" min="0" step="1" value="">
                </td>
              </tr>
            </tbody>
          </table>
        </section>
        {% endfor %}
        <div class="defaults-actions">
          <label>
            Sample name
            <input type="text" name="profile_name" placeholder="Tuesday">
          </label>
          <button type="submit">Save defaults</button>
          <button class="secondary" type="submit" name="save_as_profile" value="1">Save as sample</button>
        </div>
      </form>
      <form class="defaults" method="post" action="{{ url_for('reset_defaults_page') }}">
        <input type="hidden" name="return_to" value="index">
        <div class="defaults-actions">
          <button class="secondary" type="submit">Reset from Excel template</button>
        </div>
      </form>
      <form class="defaults profile-panel" method="post" action="{{ url_for('apply_profile_page') }}">
        <input type="hidden" name="return_to" value="index">
        <p>Saved samples stay on this computer and can be applied later without changing the Excel template.</p>
        <div class="defaults-actions">
          <label>
            Saved samples
            <select name="profile_name" {% if not profiles %}disabled{% endif %}>
              {% if profiles %}
                {% for profile in profiles %}
                <option value="{{ profile.name }}">{{ profile.name }}</option>
                {% endfor %}
              {% else %}
                <option>No saved samples yet</option>
              {% endif %}
            </select>
          </label>
          <button class="secondary" type="submit" {% if not profiles %}disabled{% endif %}>Apply sample</button>
        </div>
      </form>
    </section>
  </main>
</body>
</html>
"""


DEFAULTS_PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SmartUp Visit Defaults</title>
  <style>{{ css }}</style>
</head>
<body>
  <main>
    <header>
      <h1>Visit Defaults</h1>
      <nav>
        <a href="{{ url_for('index') }}">Build report</a>
        <span class="status-chip">Template: {{ template_name }}</span>
        <span class="status-chip">{{ defaults_path }}</span>
      </nav>
    </header>
    <form class="defaults" method="post" action="{{ url_for('save_defaults_page') }}">
      <input type="hidden" name="return_to" value="defaults">
      {% if saved %}<div class="success">{{ saved }}</div>{% endif %}
      {% for region, title in regions %}
      <section class="region">
        <h2>{{ title or region }}</h2>
        <table>
          <thead>
            <tr>
              <th style="width: 56px;">№</th>
              <th>Менеджер</th>
              <th style="width: 170px;">План Количество визита</th>
            </tr>
          </thead>
          <tbody>
            {% for row in rows_by_region.get(region, []) %}
            <tr>
              <td class="number">{{ loop.index }}</td>
              <td>
                <input type="hidden" name="region" value="{{ region }}">
                <input type="hidden" name="source_key" value="{{ row.source_key }}">
                <input type="text" name="manager" value="{{ row.manager }}">
              </td>
              <td class="plan">
                <input type="number" name="plan" min="0" step="1" value="{{ row.plan if row.plan is not none else '' }}">
              </td>
            </tr>
            {% endfor %}
            <tr>
              <td class="number">+</td>
              <td>
                <input type="hidden" name="region" value="{{ region }}">
                <input type="hidden" name="source_key" value="">
                <input type="text" name="manager" value="" placeholder="New manager">
              </td>
              <td class="plan">
                <input type="number" name="plan" min="0" step="1" value="">
              </td>
            </tr>
          </tbody>
        </table>
      </section>
      {% endfor %}
      <div class="defaults-actions">
        <label>
          Sample name
          <input type="text" name="profile_name" placeholder="Tuesday">
        </label>
        <button type="submit">Save defaults</button>
        <button class="secondary" type="submit" name="save_as_profile" value="1">Save as sample</button>
      </div>
    </form>
    <form class="defaults" method="post" action="{{ url_for('reset_defaults_page') }}">
      <input type="hidden" name="return_to" value="defaults">
      <div class="defaults-actions">
        <button class="secondary" type="submit">Reset from Excel template</button>
      </div>
    </form>
    <form class="defaults profile-panel" method="post" action="{{ url_for('apply_profile_page') }}">
      <input type="hidden" name="return_to" value="defaults">
      <p>Saved samples stay on this computer and can be applied later without changing the Excel template.</p>
      <div class="defaults-actions">
        <label>
          Saved samples
          <select name="profile_name" {% if not profiles %}disabled{% endif %}>
            {% if profiles %}
              {% for profile in profiles %}
              <option value="{{ profile.name }}">{{ profile.name }}</option>
              {% endfor %}
            {% else %}
              <option>No saved samples yet</option>
            {% endif %}
          </select>
        </label>
        <button class="secondary" type="submit" {% if not profiles %}disabled{% endif %}>Apply sample</button>
      </div>
    </form>
  </main>
</body>
</html>
"""


def html_date_to_report_date(value: str) -> tuple[str, datetime.date]:
    value = (value or "").strip()
    if "-" in value:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    else:
        parsed = parse_ddmmyyyy(value)
    return parsed.strftime("%d.%m.%Y"), parsed


def response_path(report_date: datetime.date, filial_id: str, primary_filial_id: str) -> Path:
    if filial_id == primary_filial_id:
        return PROJECT_DIR / "responses" / f"visits_{report_date:%Y%m%d}.json"
    return PROJECT_DIR / "responses" / f"visits_{report_date:%Y%m%d}_filial_{filial_id}.json"


def load_response_for_filial(
    report_date_text: str,
    report_date: datetime.date,
    username: str,
    password: str,
    filial_id: str,
    project_code: str,
    primary_filial_id: str,
    require_password: bool,
) -> Any | None:
    raw_path = response_path(report_date, filial_id, primary_filial_id)
    if request.form.get("use_cache") and raw_path.exists():
        return json.loads(raw_path.read_text(encoding="utf-8-sig"))
    if not password:
        if require_password:
            raise RuntimeError("Password is required when no saved JSON response is available.")
        return None
    raw = request_visits(username, password, report_date_text, filial_id, project_code)
    save_json(raw_path, raw)
    return raw


def load_raw_response(report_date_text: str, report_date: datetime.date, username: str, password: str, filial_id: str, project_code: str) -> Any:
    uploaded = request.files.get("response_json")
    if uploaded and uploaded.filename:
        return json.loads(uploaded.read().decode("utf-8-sig"))
    return load_response_for_filial(report_date_text, report_date, username, password, filial_id, project_code, filial_id, True)


def load_report_rows(report_date_text: str, report_date: datetime.date, username: str, password: str, filial_id: str, project_code: str) -> list[dict[str, Any]]:
    raw = load_raw_response(report_date_text, report_date, username, password, filial_id, project_code)
    rows = flatten_rows(raw)

    for extra_filial_id in EXTRA_FILIAL_IDS:
        if extra_filial_id == filial_id:
            continue
        extra_raw = load_response_for_filial(report_date_text, report_date, username, password, extra_filial_id, project_code, filial_id, False)
        if extra_raw is None:
            continue
        for row in flatten_rows(extra_raw):
            key = manager_key(response_manager_name(row))
            raw_manager_key = manager_key(row.get("sales_manager_name") or row.get("manager_name") or "")
            if key in EXTRA_MANAGER_KEYS or raw_manager_key in EXTRA_MANAGER_KEYS:
                rows.append(row)
    return rows


def save_defaults(rows: list[dict[str, Any]]) -> None:
    save_json(DEFAULTS_PATH, rows)


def load_defaults() -> list[dict[str, Any]]:
    if DEFAULTS_PATH.exists():
        return json.loads(DEFAULTS_PATH.read_text(encoding="utf-8-sig"))
    rows = defaults_from_template(find_template_workbook(PROJECT_DIR))
    save_defaults(rows)
    return rows


def clean_profile_name(value: str) -> str:
    name = " ".join((value or "").strip().split())
    if not name:
        raise RuntimeError("Sample name is required.")
    if len(name) > 80:
        raise RuntimeError("Sample name is too long.")
    return name


def load_profiles() -> dict[str, dict[str, Any]]:
    if not PROFILES_PATH.exists():
        return {}
    data = json.loads(PROFILES_PATH.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        return {}
    profiles: dict[str, dict[str, Any]] = {}
    for key, value in data.items():
        if not isinstance(value, dict):
            continue
        name = str(value.get("name") or key).strip()
        rows = value.get("rows")
        if name and isinstance(rows, list):
            profiles[name] = {
                "name": name,
                "updated_at": str(value.get("updated_at") or ""),
                "rows": rows,
            }
    return profiles


def save_profiles(profiles: dict[str, dict[str, Any]]) -> None:
    save_json(PROFILES_PATH, profiles)


def save_profile(name: str, rows: list[dict[str, Any]]) -> str:
    clean_name = clean_profile_name(name)
    profiles = load_profiles()
    profiles[clean_name] = {
        "name": clean_name,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rows": rows,
    }
    save_profiles(profiles)
    return clean_name


def apply_profile(name: str) -> str:
    clean_name = clean_profile_name(name)
    profiles = load_profiles()
    profile = profiles.get(clean_name)
    if not profile:
        raise RuntimeError(f"Saved sample not found: {clean_name}")
    rows = profile.get("rows")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError(f"Saved sample is empty: {clean_name}")
    save_defaults(rows)
    return clean_name


def profile_choices() -> list[dict[str, Any]]:
    return sorted(load_profiles().values(), key=lambda item: str(item.get("name", "")).lower())


def rows_by_region(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped = {region: [] for region, _title in REGION_BLOCKS}
    for row in rows:
        region = str(row.get("region") or "")
        if region in grouped:
            grouped[region].append(row)
    for values in grouped.values():
        values.sort(key=lambda item: int(item.get("order") or 0))
    return grouped


def form_defaults() -> list[dict[str, Any]]:
    regions = request.form.getlist("region")
    source_keys = request.form.getlist("source_key")
    managers = request.form.getlist("manager")
    plans = request.form.getlist("plan")
    counters = {region: 1 for region, _title in REGION_BLOCKS}
    rows: list[dict[str, Any]] = []
    for region, source_key, manager, plan in zip(regions, source_keys, managers, plans):
        manager = manager.strip()
        if not manager:
            continue
        source_key = source_key.strip() or manager_key(manager)
        order = counters.get(region, 1)
        counters[region] = order + 1
        rows.append({
            "region": region,
            "source_key": source_key,
            "manager": manager,
            "plan": clean_plan_value(plan),
            "order": order,
        })
    return rows


def defaults_context() -> dict[str, Any]:
    template_path = find_template_workbook(PROJECT_DIR)
    return {
        "regions": REGION_BLOCKS,
        "rows_by_region": rows_by_region(load_defaults()),
        "defaults_path": str(DEFAULTS_PATH),
        "profiles_path": str(PROFILES_PATH),
        "profiles": profile_choices(),
        "template_name": template_path.name,
    }


def redirect_after_defaults(message: str) -> Any:
    if request.form.get("return_to") == "index":
        return redirect(url_for("index", saved=message) + "#defaults")
    return redirect(url_for("defaults_page", saved=message))


@app.get("/")
def index():
    return render_template_string(
        PAGE,
        css=BASE_CSS,
        error="",
        saved=request.args.get("saved", ""),
        default_date=datetime.now().strftime("%Y-%m-%d"),
        username="admin@jnslabs",
        filial_id=DEFAULT_FILIAL_ID,
        project_code=DEFAULT_PROJECT_CODE,
        **defaults_context(),
    )


@app.get("/defaults")
def defaults_page():
    message = request.args.get("saved", "")
    return render_template_string(
        DEFAULTS_PAGE,
        css=BASE_CSS,
        saved=message,
        **defaults_context(),
    )


@app.post("/defaults")
def save_defaults_page():
    rows = form_defaults()
    save_defaults(rows)
    if request.form.get("save_as_profile"):
        profile_name = save_profile(request.form.get("profile_name", ""), rows)
        return redirect_after_defaults(f"Defaults saved and sample '{profile_name}' saved forever.")
    return redirect_after_defaults("Defaults saved. Future reports will use these manager names and plans.")


@app.post("/defaults/reset")
def reset_defaults_page():
    template_path = find_template_workbook(PROJECT_DIR)
    rows = defaults_from_template(template_path)
    save_defaults(rows)
    return redirect_after_defaults(f"Defaults reset from the Excel template: {template_path.name}.")


@app.post("/defaults/profile/apply")
def apply_profile_page():
    profile_name = apply_profile(request.form.get("profile_name", ""))
    return redirect_after_defaults(f"Applied saved sample '{profile_name}'.")


@app.post("/report")
def report():
    username = request.form.get("username", "admin@jnslabs").strip() or "admin@jnslabs"
    filial_id = request.form.get("filial_id", DEFAULT_FILIAL_ID).strip() or DEFAULT_FILIAL_ID
    project_code = request.form.get("project_code", DEFAULT_PROJECT_CODE).strip() or DEFAULT_PROJECT_CODE
    password = request.form.get("password", "")
    default_date = request.form.get("report_date") or datetime.now().strftime("%Y-%m-%d")

    try:
        report_date_text, report_date = html_date_to_report_date(default_date)
        rows = load_report_rows(report_date_text, report_date, username, password, filial_id, project_code)
        region_stats, _skipped = aggregate_visits_by_region(rows, report_date)

        template_path = find_template_workbook(PROJECT_DIR)
        output_path = PROJECT_DIR / "outputs" / f"visits_{report_date:%Y%m%d}_{datetime.now():%H%M%S}.xlsx"
        fill_workbook(template_path, output_path, region_stats, report_date, defaults=load_defaults())
        return send_file(output_path, as_attachment=True, download_name=f"visits_{report_date:%Y%m%d}.xlsx")
    except Exception as exc:
        return render_template_string(
            PAGE,
            css=BASE_CSS,
            error=str(exc),
            saved="",
            default_date=default_date,
            username=username,
            filial_id=filial_id,
            project_code=project_code,
            **defaults_context(),
        ), 400


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("SMARTUP_VISITS_PORT", "5055")), debug=False)
