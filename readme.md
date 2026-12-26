SplitLedger v3

A local-first personal finance tracker and Splitwise-style group bill splitter built with Flask, SQLite, and vanilla HTML/CSS/JS—no heavy frontend build step required.

Features

Personal Finance & Dashboard

Income & Net Savings: Track monthly income alongside expenses with live Net Savings (Income − Expenses).

Budgets & Rollover: Monthly budget cap with optional unused-budget rollover from the previous month, plus per-category budget caps.

Analytics & Insights: 6-month spending trend line chart, category donut chart (Chart.js), and automatic spending insight callouts.

Recurring Bills: Monthly recurring expenses with one-click logging and automatic due-date logging on startup.

Multi-Currency Entry: Log expenses in INR, USD, EUR, or GBP with automatic INR conversion.

Search, Filter & Export: Search, sort, category filter, personal CSV export, and print-friendly report styling (window.print()).

Group Bill Splitting (Splitwise Parity)

Overall Net Balance Banner: Live cross-group + 1-on-1 friend summary showing what you owe and what you are owed.

6 Split Methods:

Equal

Exact rupee amounts

Percentage (%)

Shares

Adjustment (±₹ offsets on top of an equal split)

Itemized line items with proportional tax/tip distribution

Multi-Payer Bills: Split who paid across multiple members on a single bill.

Simplify Debts Toggle: Switch between minimum-transfer simplified debts and direct pairwise debts per group.

1-on-1 Friend Splits: Quick 50/50 IOUs outside of any group, rolled into your overall net balance.

Settlements & UPI: Record and undo settlements, with built-in UPI deep-link and payment modal.

Collaboration & History: Bill comments, receipt uploads (PNG, JPG, WEBP, PDF with header validation), group archive/unarchive, group CSV export, and an activity/audit log.

UX, Motion & Security

Motion Stack: Smooth scrolling (Lenis), staggered entrance animations (GSAP), interactive Vanta.NET background, and cursor spotlight hover glow—enabled by default with an auto-FPS guard, tab-visibility pause, manual toggle, and prefers-reduced-motion support.

Dark & Light Themes: Persistent Obsidian dark default with instant light-mode toggle.

PWA Support: Clean geometric vector SVG logo, web manifest, and offline-capable Service Worker.

Security: Salted password hashing (Werkzeug), X-CSRF-Token validation on mutating API routes, and .env-based secret configuration.

Backup & Restore: One-click full JSON database export and restore directly from Settings.

Tech Stack

Backend: Python 3.12, Flask 3, Gunicorn, SQLite (WAL mode)

Frontend: Vanilla HTML5, CSS3, JavaScript (ES2022)

Libraries (CDN): Chart.js 4, Lenis, GSAP 3, Three.js, Vanta.NET

Container & CI: Dockerfile, Docker Compose, GitHub Actions (py_compile + unittest)

Quick Start (Local)

Windows (PowerShell)

git clone https://github.com/aryadeepkaushik/splitledger.git
cd splitledger

python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py


macOS / Linux

git clone https://github.com/aryadeepkaushik/splitledger.git
cd splitledger

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py


Open http://127.0.0.1:5000 in your browser. The SQLite database initializes automatically with sample seed data on first launch.

Environment Variables

Copy .env.example to .env (never commit .env to Git):

Variable

Default

Description

SECRET_KEY

Random on boot

Static secret used to sign Flask sessions and CSRF tokens. Generate with python -c "import secrets; print(secrets.token_hex(32))".

SPLITLEDGER_DB

./expense_splitter.db

Path to the SQLite database file.

HOST

127.0.0.1

Bind address (0.0.0.0 in Docker/cloud).

PORT

5000

Server port.

FLASK_DEBUG

0

Set to 1 only for local development.

Deployment

Render (Recommended Cloud Deploy)

Push this repository to GitHub (ensure .env, .venv/, *.db, and uploads/ are ignored via .gitignore).

In Render Dashboard → New → Web Service, connect your repo and select Python 3.

Set:

Build Command: pip install -r requirements.txt

Start Command: gunicorn -w 1 --threads 4 -b 0.0.0.0:$PORT app:app

Add environment variables:

SECRET_KEY = your generated 64-char hex string

FLASK_DEBUG = 0

(Optional, with a Paid Persistent Disk mounted at /data): SPLITLEDGER_DB=/data/expense_splitter.db

Click Deploy Web Service.

Free-tier persistence note: Render's free tier uses ephemeral storage that resets on redeploy. Use Settings → Download JSON Backup regularly to back up your data, or attach a Persistent Disk mounted at /data.

Docker Compose

python3 -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32))" > .env
docker compose up -d --build


Database and receipt uploads persist in ./data and ./uploads.

Keyboard Shortcuts

Key

Action

D

Dashboard view

G

Groups view

F

Friends (1-on-1) view

S

Settings & Backup view

N

Jump to new personal expense

/

Focus personal ledger search

C

Open quick split calculator

Esc

Close active modal

Project Structure

splitledger/
├── app.py                 # Flask routes, split engine, balance simplification, auth & CSRF
├── db.py                  # SQLite WAL setup, schema migration helper, recurring auto-logger & seed data
├── schema.sql             # 13-table database schema and indexes
├── templates/
│   └── index.html         # Single-page UI with modals and CDN motion stack
├── static/
│   ├── app.js             # Frontend state, API wiring, charts, FPS-guarded motion & shortcuts
│   ├── style.css          # Dark/light theme, responsive grid & print report CSS
│   ├── logo.svg           # Clean vector brand logo
│   ├── manifest.json      # PWA manifest
│   └── sw.js              # Offline Service Worker
├── tests/
│   └── test_app.py        # Unit tests for splits and balance calculation
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example


Running Tests

python -m py_compile app.py db.py tests/test_app.py
python -m unittest discover -s tests


Contributing & License

Pull requests and issues are welcome. Add your preferred license (e.g., MIT) before distributing publicly.