# Clear Horizons Early College High School: Planner & Time Boxer

A weekly assignment planner with crunch-week alerts, plus a daily time boxer with a focus timer.
Built with Flask + SQLite. School colors: blue, grey and white.

## Features
- Sign up / log in (passwords hashed; each student only sees their own data)
- Weekly calendar with Done / Edit / Delete on every assignment
- Crunch-week alert when more than 1 item is due in a week (red banner), normal-week banner otherwise
- 8-week look-ahead so you can see crunch weeks coming
- Time boxer: daily 6 AM to midnight grid, no overlapping blocks, "Focus" button starts a timer
- Focus timer with 15 / 25 / 50 min presets and a custom length

## Run it on your computer
```bash
pip install -r requirements.txt
python app.py        # then open http://127.0.0.1:5000
```
Your data is saved in `instance/planner.db`. Delete that file to start fresh.

## Show it online (optional, free)
1. Push this folder to a GitHub repo.
2. On render.com: New > Blueprint > pick the repo > deploy.
You get a public link. On the free plan, data resets when the app restarts and the first
page load after idle can take about a minute. That's fine for a demo.

## Settings (environment variables, all optional locally)
| Name | Purpose | Default |
|------|---------|---------|
| `SECRET_KEY` | Signs login cookies (Render generates one) | dev key |
| `DB_PATH` | Where the SQLite file lives | `instance/planner.db` |
| `APP_TZ` | Timezone for "today" | `America/Chicago` |
