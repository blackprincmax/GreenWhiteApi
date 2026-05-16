# SmartUP Visits Export

This project fetches SmartUp visits and fills a styled Excel report.

Default target date: `27.04.2026`
Default endpoint: `https://smartup.online/b/trade/txs/tvt/visit$export`

The workbook `визит таблица.xlsx` is used as a design template only. Manager rows are generated directly from the API response. If a manager name comes from the API in Latin letters, the script writes it in Cyrillic in the output workbook.

The output keeps the same regional block layout as the template. Managers are placed by the `room_name` prefix from SmartUp, for example `TOSH*` goes to Toshkent, `SAM*`/`JIZ`/Urgut goes to Samarkand-Jizzakh, and `FARG*`/`AND*` goes to Vodiy.

## Run

```powershell
cd "C:\Users\Jasurbek\Desktop\SmartUP_visits"
& "C:\Users\Jasurbek\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" fetch_visits.py --date 27.04.2026
```

Run several daily reports:

```powershell
cd "C:\Users\Jasurbek\Desktop\SmartUP_visits"
& "C:\Users\Jasurbek\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" fetch_visits.py --start-date 20.04.2026 --end-date 24.04.2026
```

The script asks for the SmartUp password if `SMARTUP_PASSWORD` is not set.

## Web server

```powershell
cd "C:\Users\Jasurbek\Desktop\SmartUP_visits"
start_server.bat
```

Open: `http://127.0.0.1:5055/`

The browser form can generate a report from a saved JSON response or call SmartUp with the entered username/password.

## Optional environment variables

```powershell
$env:SMARTUP_USERNAME="admin@jnslabs"
$env:SMARTUP_PASSWORD="your_password"
$env:SMARTUP_FILIAL_ID="10203465"
$env:SMARTUP_PROJECT_CODE="trade"
```

## Outputs

- Raw JSON: `responses/visits_YYYYMMDD.json`
- Filled Excel: `outputs/visits_YYYYMMDD_filled.xlsx`

The original workbook is preserved.
