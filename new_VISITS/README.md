# New Visits

Run locally:

```powershell
cd "$env:USERPROFILE\Desktop\new_VISITS"
$env:NEW_VISITS_PORT="5065"
& "$env:USERPROFILE\Desktop\SmartUP_visits\.venv\Scripts\python.exe" .\web_app.py
```

Open:

```text
http://127.0.0.1:5065/
```

Pages:

- `/` builds the Excel report.
- `/users` manages users, regions, filial ids, and weekday plans.
- `/regions` manages report regions copied from `new_sample.xlsx`.

