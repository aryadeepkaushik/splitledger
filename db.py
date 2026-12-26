import os
import sqlite3
from datetime import date, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("SPLITLEDGER_DB", os.path.join(BASE_DIR, "expense_splitter.db"))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db():
    first_run = not os.path.exists(DB_PATH)
    conn = get_db()
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())

        _ensure_columns(conn)
        if first_run or conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            _seed_data(conn)
        _auto_log_due_recurring(conn)
        conn.commit()
    finally:
        conn.close()


def _ensure_columns(conn):
    def cols(table):
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}

    u = cols("users")
    if "upi_id" not in u: conn.execute("ALTER TABLE users ADD COLUMN upi_id TEXT NOT NULL DEFAULT ''")
    if "password_hash" not in u: conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT NOT NULL DEFAULT ''")
    if "budget_rollover" not in u: conn.execute("ALTER TABLE users ADD COLUMN budget_rollover INTEGER NOT NULL DEFAULT 0")

    g = cols("groups")
    if "icon" not in g: conn.execute("ALTER TABLE groups ADD COLUMN icon TEXT NOT NULL DEFAULT '👥'")
    if "simplify_debts" not in g: conn.execute("ALTER TABLE groups ADD COLUMN simplify_debts INTEGER NOT NULL DEFAULT 1")
    if "archived" not in g: conn.execute("ALTER TABLE groups ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")

    e = cols("expenses")
    if "friend_id" not in e: conn.execute("ALTER TABLE expenses ADD COLUMN friend_id INTEGER NULL")
    if "currency" not in e: conn.execute("ALTER TABLE expenses ADD COLUMN currency TEXT NOT NULL DEFAULT 'INR'")
    if "fx_rate" not in e: conn.execute("ALTER TABLE expenses ADD COLUMN fx_rate REAL NOT NULL DEFAULT 1.0")
    if "receipt_filename" not in e: conn.execute("ALTER TABLE expenses ADD COLUMN receipt_filename TEXT NOT NULL DEFAULT ''")

    es = cols("expense_splits")
    if "shares" not in es: conn.execute("ALTER TABLE expense_splits ADD COLUMN shares REAL NULL")
    if "adjustment_paise" not in es: conn.execute("ALTER TABLE expense_splits ADD COLUMN adjustment_paise INTEGER NULL")

    s = cols("settlements")
    if "note" not in s: conn.execute("ALTER TABLE settlements ADD COLUMN note TEXT NOT NULL DEFAULT ''")


def _auto_log_due_recurring(conn):
    """Automatically log monthly recurring bills when today >= day_of_month and not yet logged this month."""
    today = date.today()
    ym = today.strftime("%Y-%m")
    today_iso = today.isoformat()
    rows = conn.execute(
        "SELECT * FROM recurring_expenses WHERE frequency = 'monthly' AND day_of_month <= ?",
        (today.day,),
    ).fetchall()
    for r in rows:
        last = r["last_logged_date"] or ""
        if last.startswith(ym):
            continue
        conn.execute(
            """
            INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes)
            VALUES (NULL, ?, ?, ?, ?, 'personal', ?, ?)
            """,
            (r["user_id"], r["title"], r["category"], r["amount_paise"], today_iso, r["notes"] or "Auto-logged recurring"),
        )
        conn.execute("UPDATE recurring_expenses SET last_logged_date = ? WHERE id = ?", (today_iso, r["id"]))


def _seed_data(conn):
    today = date.today()
    d = lambda days_ago: (today - timedelta(days=days_ago)).isoformat()

    conn.executemany(
        "INSERT INTO users (name, email, upi_id, password_hash, monthly_budget_paise) VALUES (?, ?, ?, ?, ?)",
        [
            ("Aarav Sharma", "aarav.sharma@miet.ac.in", "aarav@okicici", "", 1200000),
            ("Riya Verma", "riya.verma@miet.ac.in", "riya@okaxis", "", 1000000),
            ("Kabir Mehta", "kabir.mehta@miet.ac.in", "kabir@ybl", "", 1400000),
            ("Sneha Patel", "sneha.patel@miet.ac.in", "sneha@paytm", "", 1100000),
        ],
    )

    conn.executemany(
        "INSERT INTO incomes (user_id, title, source, amount_paise, income_date, notes) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, "Monthly Allowance", "Family", 1500000, d(2), "Dec allowance"),
            (1, "Freelance UI Fix", "Freelance", 400000, d(8), "Weekend gig"),
        ],
    )

    conn.executemany(
        "INSERT INTO category_budgets (user_id, category, limit_paise) VALUES (?, ?, ?)",
        [(1, "Food", 350000), (1, "Transport", 150000), (1, "Utilities", 100000), (1, "Shopping", 200000)],
    )

    conn.executemany(
        "INSERT INTO recurring_expenses (user_id, title, category, amount_paise, frequency, day_of_month, notes, last_logged_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "Jio Fiber Wi-Fi", "Utilities", 59900, "monthly", 5, "Home broadband", d(5)),
            (1, "Mobile Recharge (28 days)", "Utilities", 29900, "monthly", 1, "Unlimited 5G", d(1)),
        ],
    )

    conn.executemany(
        "INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (NULL, ?, ?, ?, ?, 'personal', ?, ?)",
        [
            (1, "Canteen Masala Dosa & Chai", "Food", 14000, d(0), "After DS lab"),
            (1, "Auto to Partapur Metro", "Transport", 6000, d(1), ""),
            (1, "AKTU Quantum Series Books", "Study", 48000, d(3), "3rd sem notes"),
            (1, "Domino's Pizza Night", "Food", 54900, d(6), "Weekend treat"),
            (1, "PVR Movie Ticket", "Entertainment", 32000, d(9), ""),
            (1, "USB-C Cable & Mousepad", "Shopping", 65000, d(11), "Amazon order"),
            (1, "Hostel Laundry & Ironing", "Hostel/Rent", 22000, d(13), ""),
            (1, "Last Month Mess Bill", "Food", 280000, d(35), "Monthly mess"),
            (1, "Last Month Books", "Study", 62000, d(40), "Lab manuals"),
            (1, "2 Months Ago Hostel Rent", "Hostel/Rent", 450000, d(68), "Monthly room"),
        ],
    )

    # One sample 1-on-1 friend split (Aarav paid ₹500 for lunch with Sneha)
    cur = conn.execute(
        "INSERT INTO expenses (group_id, friend_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (NULL, 4, 1, 'Cafe Coffee Day', 'Food', 50000, 'equal', ?, '1-on-1 split')",
        (d(2),),
    )
    f_exp = cur.lastrowid
    conn.executemany(
        "INSERT INTO expense_splits (expense_id, user_id, owed_paise) VALUES (?, ?, ?)",
        [(f_exp, 1, 25000), (f_exp, 4, 25000)],
    )

    # Groups
    conn.execute("INSERT INTO groups (name, description, icon, simplify_debts, created_by) VALUES (?, ?, ?, 1, ?)", ("Hostel Room 204", "Shared mess, Wi-Fi, and late-night snacks", "🏠", 1))
    conn.execute("INSERT INTO groups (name, description, icon, simplify_debts, created_by) VALUES (?, ?, ?, 1, ?)", ("Rishikesh Weekend Trip", "Post-sessional trip with the gang", "🏔️", 2))

    conn.executemany("INSERT INTO group_members (group_id, user_id) VALUES (?, ?)", [(1, 1), (1, 2), (1, 3), (2, 1), (2, 2), (2, 3), (2, 4)])

    cur = conn.execute("INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (1, 1, 'Airtel Fiber Wi-Fi Bill', 'Utilities', 120000, 'equal', ?, 'Monthly 100Mbps plan')", (d(7),))
    exp_a = cur.lastrowid
    conn.execute("INSERT INTO expense_payers (expense_id, user_id, paid_paise) VALUES (?, 1, 120000)", (exp_a,))
    conn.executemany("INSERT INTO expense_splits (expense_id, user_id, owed_paise) VALUES (?, ?, ?)", [(exp_a, 1, 40000), (exp_a, 2, 40000), (exp_a, 3, 40000)])
    conn.execute("INSERT INTO expense_comments (expense_id, user_id, body) VALUES (?, 2, 'Thanks for paying on time!')", (exp_a,))

    cur = conn.execute("INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (1, 3, 'Maggi, Milk & Coffee', 'Food', 95000, 'exact', ?, 'BigBasket order')", (d(4),))
    exp_b = cur.lastrowid
    conn.executemany("INSERT INTO expense_payers (expense_id, user_id, paid_paise) VALUES (?, ?, ?)", [(exp_b, 3, 60000), (exp_b, 2, 35000)])
    conn.executemany("INSERT INTO expense_splits (expense_id, user_id, owed_paise) VALUES (?, ?, ?)", [(exp_b, 1, 35000), (exp_b, 2, 25000), (exp_b, 3, 35000)])

    cur = conn.execute("INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (2, 2, 'Innova Cab Meerut -> Rishikesh', 'Transport', 480000, 'equal', ?, 'Round trip + toll')", (d(12),))
    exp_c = cur.lastrowid
    conn.execute("INSERT INTO expense_payers (expense_id, user_id, paid_paise) VALUES (?, 2, 480000)", (exp_c,))
    conn.executemany("INSERT INTO expense_splits (expense_id, user_id, owed_paise) VALUES (?, ?, ?)", [(exp_c, 1, 120000), (exp_c, 2, 120000), (exp_c, 3, 120000), (exp_c, 4, 120000)])

    cur = conn.execute("INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (2, 1, 'Shivpuri Rafting & Camp', 'Entertainment', 600000, 'percentage', ?, '16km rafting + dinner')", (d(11),))
    exp_d = cur.lastrowid
    conn.execute("INSERT INTO expense_payers (expense_id, user_id, paid_paise) VALUES (?, 1, 600000)", (exp_d,))
    conn.executemany("INSERT INTO expense_splits (expense_id, user_id, owed_paise, percentage) VALUES (?, ?, ?, ?)", [(exp_d, 1, 150000, 25.0), (exp_d, 2, 150000, 25.0), (exp_d, 3, 150000, 25.0), (exp_d, 4, 150000, 25.0)])

    conn.execute("INSERT INTO settlements (group_id, from_user_id, to_user_id, amount_paise, note) VALUES (1, 2, 1, 20000, 'Partial UPI payment')")
    conn.execute("INSERT INTO audit_log (group_id, user_id, action, details) VALUES (1, 1, 'seed', 'Initialized Hostel Room 204 ledger')")
