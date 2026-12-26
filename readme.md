 <p align="center">
  <img src="static/logo.svg" alt="SplitLedger Logo" width="130">
</p>

<h1 align="center">SplitLedger v3</h1>

<p align="center">
  <strong>Track Smarter. Split Fairly. Stay Financially Organized.</strong>
</p>

<p align="center">
  A modern, local-first personal finance manager and group expense-splitting application.
</p>

<p align="center">
  Built with Python, Flask, SQLite and Vanilla JavaScript.
</p>

---

## 📌 Overview

**SplitLedger v3** is a comprehensive personal finance management and expense-sharing application that combines individual expense tracking, intelligent budgeting, financial analytics, and Splitwise-style group bill splitting into one unified platform.

Designed with a local-first approach, SplitLedger delivers a feature-rich financial management experience without requiring a heavyweight frontend framework or build pipeline.

## ✨ Features

### 1. Personal Finance Management

- **Income & Net Savings:** Track monthly income, expenses, and real-time net savings (`Income − Expenses`).
- **Smart Budgeting:** Set monthly spending limits with optional unused-budget rollover from previous months.
- **Category Budgets:** Configure individual spending limits for different expense categories.
- **Financial Analytics:** Visualize six-month spending trends and category-wise expenditure through interactive Chart.js charts.
- **Spending Insights:** Automatically generated insights to identify spending patterns.
- **Recurring Expenses:** Manage monthly recurring bills with one-click logging and automatic due-date processing on startup.
- **Multi-Currency Support:** Record transactions in INR, USD, EUR, and GBP with automatic INR conversion.
- **Transaction Management:** Search, sort, filter, and export personal financial records.
- **Financial Reports:** Generate clean, print-friendly expense reports.

### 2. Group Expense Splitting

A comprehensive Splitwise-inspired expense-sharing system.

**Overall Balance Management**
- Real-time net balance across all groups and individual friends.
- Consolidated overview of amounts owed and amounts receivable.
- Unified financial summaries across shared expenses.

**Six Flexible Split Methods**

| Method | Description |
|---|---|
| Equal | Divides expenses equally among participants. |
| Exact | Assigns specific amounts to individual members. |
| Percentage | Splits expenses using custom percentages. |
| Shares | Distributes expenses according to predefined shares. |
| Adjustment | Applies positive or negative adjustments to an equal split. |
| Itemized | Splits individual line items with proportional tax and tip distribution. |

**Advanced Group Features**

- **Multi-Payer Support:** Allow multiple members to contribute towards a single bill.
- **Debt Simplification:** Switch between minimum-transfer simplified settlements and direct pairwise balances.
- **Friend-to-Friend Splits:** Track individual 1-on-1 expenses without creating a group.
- **Settlements:** Record, track, and undo payments.
- **UPI Integration:** Generate UPI payment deep links with an integrated payment modal.
- **Bill Comments:** Collaborate through comments on shared expenses.
- **Receipt Attachments:** Upload PNG, JPG, WEBP, and PDF receipts with file-header validation.
- **Group Management:** Archive and restore groups.
- **CSV Export:** Export group expense records.
- **Activity Log:** Maintain an audit trail of important financial activities.

### 3. Modern UI & Experience

- **Dark & Light Themes:** Persistent Obsidian-inspired dark theme with instant light-mode switching.
- **Smooth Scrolling:** Lenis-powered scrolling experience.
- **Motion & Animations:** GSAP-powered staggered entrance animations.
- **Interactive Background:** Vanta.NET animated background effects.
- **Cursor Spotlight:** Subtle interactive hover illumination.
- **Performance Optimization:** Automatic FPS monitoring, background-tab pausing, manual animation controls, and reduced-motion accessibility support.
- **Responsive Interface:** Designed for a consistent experience across different screen sizes.

### 4. Progressive Web App (PWA)

- Installable Progressive Web App.
- Custom geometric SVG application logo.
- Web App Manifest configuration.
- Service Worker for offline-capable functionality.

### 5. Security & Data Management

- **Password Security:** Salted password hashing using Werkzeug.
- **CSRF Protection:** `X-CSRF-Token` validation on mutating API endpoints.
- **Environment Configuration:** Sensitive configuration managed through `.env` variables.
- **Database Reliability:** SQLite with Write-Ahead Logging (WAL) mode.
- **Backup & Restore:** Full JSON database export and restoration through application settings.

---

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Backend | Python 3.12, Flask 3 |
| Database | SQLite (WAL Mode) |
| Frontend | HTML5, CSS3, Vanilla JavaScript (ES2022) |
| Charts | Chart.js 4 |
| Animations | GSAP 3 |
| Smooth Scrolling | Lenis |
| Background Effects | Three.js, Vanta.NET |
| Production Server | Gunicorn |
| Containerization | Docker, Docker Compose |
| CI | GitHub Actions |
| Testing | Python `unittest` |

---

## 🚀 Getting Started

### Prerequisites

- Python 3.12 or compatible version.
- Git.
- A modern web browser.

### Installation

**Windows (PowerShell)**

```powershell
git clone https://github.com/aryadeepkaushik/splitledger.git

cd splitledger

python -m venv .venv

.venv\Scripts\python.exe -m pip install -r requirements.txt

.venv\Scripts\python.exe app.py
```

**macOS / Linux**

```bash
git clone https://github.com/aryadeepkaushik/splitledger.git

cd splitledger

python3 -m venv .venv

source .venv/bin/activate

pip install -r requirements.txt

python app.py
```

### Access the Application

Once the server starts, open:

**http://127.0.0.1:5000**

The SQLite database initializes automatically on the first launch, including sample seed data.

---

## ⚙️ Environment Configuration

Create a `.env` file in the project root using `.env.example` as a template.

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | Random on boot | Secret key used for Flask sessions and CSRF tokens. |
| `SPLITLEDGER_DB` | `./expense_splitter.db` | SQLite database file location. |
| `HOST` | `127.0.0.1` | Server bind address. |
| `PORT` | `5000` | Application server port. |
| `FLASK_DEBUG` | `0` | Enables or disables Flask debug mode. |

Generate a secure secret key:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

**Important:** Use a persistent `SECRET_KEY` in production and never commit your `.env` file to version control.

---

## ☁️ Deployment

### Deploying on Render

1. Push your project to GitHub.
2. Open the [Render Dashboard](https://render.com/).
3. Select **New → Web Service**.
4. Connect your GitHub repository.
5. Select the Python runtime.

Configure the following:

**Build Command**

```bash
pip install -r requirements.txt
```

**Start Command**

```bash
gunicorn -w 1 --threads 4 -b 0.0.0.0:$PORT app:app
```

**Environment Variables**

```env
SECRET_KEY=your_generated_secret_key
FLASK_DEBUG=0
```

Optional database configuration when using a persistent disk mounted at `/data`:

```env
SPLITLEDGER_DB=/data/expense_splitter.db
```

**Storage Considerations**

Render's free-tier filesystem is ephemeral. Local SQLite data and uploaded receipts may be lost during redeployments or instance replacement.

For persistent storage, configure a suitable persistent disk. Alternatively, regularly export your database using SplitLedger's built-in JSON backup functionality.

### Deploying with Docker Compose

Generate your environment secret:

```bash
python3 -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32))" > .env
```

Build and start the application:

```bash
docker compose up -d --build
```

Database files and receipt uploads persist in the configured `./data` and `./uploads` directories.

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `D` | Open Dashboard |
| `G` | Open Groups |
| `F` | Open Friends (1-on-1) |
| `S` | Open Settings & Backup |
| `N` | Create a Personal Expense |
| `/` | Focus Ledger Search |
| `C` | Open Quick Split Calculator |
| `Esc` | Close Active Modal |

---

## 📁 Project Structure

```text
splitledger/
│
├── app.py                  # Flask routes, authentication,
│                           # split engine and balance calculations
│
├── db.py                   # SQLite configuration, migrations,
│                           # recurring bills and seed data
│
├── schema.sql              # Database schema and indexes
│
├── templates/
│   └── index.html          # Main application interface
│
├── static/
│   ├── app.js              # Frontend logic, API integration,
│   │                       # charts, animations and shortcuts
│   │
│   ├── style.css           # Themes, responsive styling
│   │                       # and print layouts
│   │
│   ├── logo.svg            # Application logo
│   ├── manifest.json       # PWA configuration
│   └── sw.js               # Service Worker
│
├── tests/
│   └── test_app.py         # Unit tests
│
├── Dockerfile              # Docker image configuration
├── docker-compose.yml      # Docker Compose configuration
├── requirements.txt        # Python dependencies
├── .env.example            # Environment variable template
└── .gitignore              # Git ignore rules
```

---

## 🧪 Running Tests

Run Python compilation checks:

```bash
python -m py_compile app.py db.py tests/test_app.py
```

Execute the unit test suite:

```bash
python -m unittest discover -s tests
```

---

## 🤝 Contributing

Contributions, bug reports, feature requests, and suggestions are welcome.

To contribute:

1. Fork the repository.
2. Create a feature branch.
3. Implement and test your changes.
4. Submit a pull request.

Please ensure that existing functionality and automated tests remain intact.

---

## 📄 License

A license has not yet been specified.

Add an appropriate open-source license (such as MIT) before distributing the project publicly.

---

<p align="center">
  <img src="static/logo.svg" alt="SplitLedger Logo" width="48">
</p>

<h3 align="center">SplitLedger v3</h3>

<p align="center">
  <strong>Track Smarter. Split Fairly. Stay Financially Organized.</strong>
  <br>
  Built with ❤️ using Flask, SQLite and Vanilla JavaScript.
</p>