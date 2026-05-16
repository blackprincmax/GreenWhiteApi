# RecipeTrack Daily Report

Standalone Flask report page for RecipeTrack statistics.

## What it does

- Reads the RecipeTrack SQLite database directly.
- Lets you select a report date in the browser.
- Shows a daily regional report webpage based on the old statistics filters.
- Downloads the same report as an `.xlsx` file.

## Report logic

- `Добавлено в бот`: doctors counted by the old statistics filter: at least one approved receipt up to the selected day.
- `Актив қўшилди`: doctors whose first approved receipt is on the selected day.
- `10 талик актив шифокор`: doctors with at least 10 approved receipts up to the selected day.
- `Рецепт ёзган шифокорлар`: doctors with approved receipts on the selected day.
- `Рецепт сони`: approved receipts on the selected day.
- `Степень достоверности`: `Рецепт сони / Рецепт ёзган шифокорлар`.

The day boundary uses `Asia/Tashkent`, matching the RecipeTrack Django settings.

## Editable names and plans

Open `/settings` from the report page to edit:

- region display name
- medical representative name
- plan

After confirmation, the app saves those values in:

```text
report_settings.json
```

They stay there until you edit and save again. The database matching aliases are not edited from the page, so display-name changes do not break report generation.

## Setup

```powershell
cd C:\Users\Jasurbek\Desktop\recipeTrackDailyReport
C:\Python313\python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` if your database is not here:

```text
RECIPE_TRACK_DB_PATH=C:\Users\Jasurbek\Desktop\recipeTrack\db.sqlite3
```

## Run

```powershell
.\.venv\Scripts\python.exe app.py
```

Open:

```text
http://127.0.0.1:5050/
```

## VM notes

On the new VM, set `RECIPE_TRACK_DB_PATH` to the real RecipeTrack database file path. The app currently expects the same SQLite schema as this project copy.

## Live server database

RecipeTrack currently uses SQLite:

```text
/home/tgbot/recipeTrack/db.sqlite3
```

SQLite is a file, not a network database, so a normal database port tunnel will not work. To get live data from the company server, enable SSH/SCP sync. First confirm this works from the machine running Flask:

```powershell
scp tgbot@192.168.150.7:/home/tgbot/recipeTrack/db.sqlite3 C:\Users\Jasurbek\Desktop\recipeTrackDailyReport\data\remote_db.sqlite3
```

For the web app, use SSH key login so the browser request does not wait for a password prompt. Then set this in `.env`:

```text
REMOTE_DB_SYNC=1
REMOTE_DB_SOURCE=tgbot@192.168.150.7:/home/tgbot/recipeTrack/db.sqlite3
REMOTE_DB_LOCAL_PATH=C:\Users\Jasurbek\Desktop\recipeTrackDailyReport\data\remote_db.sqlite3
```

When enabled, every report/download copies the latest server database first, then generates the report from the copied file.
