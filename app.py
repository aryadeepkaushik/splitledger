import csv
import io
import json
import os
import secrets
import sqlite3
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from flask import Flask, Response, jsonify, render_template, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from db import BASE_DIR, get_db, init_db


def _load_dotenv():
    env_path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
ALLOWED_RECEIPT_EXT = {"png", "jpg", "jpeg", "webp", "pdf"}
VALID_CATEGORIES = {"Food", "Transport", "Hostel/Rent", "Utilities", "Shopping", "Entertainment", "Study", "Other"}
DEFAULT_FX_TO_INR = {"INR": 1.0, "USD": 84.0, "EUR": 91.0, "GBP": 106.0}


# ---------------- Helpers ----------------

def parse_positive_int(val):
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    s = str(val).strip()
    return int(s) if s.isdigit() and int(s) > 0 else None


def parse_iso_date(val):
    if not val:
        return date.today().isoformat()
    try:
        return datetime.strptime(str(val).strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def parse_iso_month(val):
    if not val:
        return date.today().strftime("%Y-%m")
    try:
        return datetime.strptime(str(val).strip(), "%Y-%m").strftime("%Y-%m")
    except ValueError:
        return None


def to_paise(val):
    if val is None or isinstance(val, bool):
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        dec = Decimal(s)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_decimal(val):
    if val is None or isinstance(val, bool):
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        dec = Decimal(s)
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def get_json_object():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def ensure_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(24)
    return session["csrf_token"]


@app.before_request
def check_csrf():
    if request.method in ("POST", "PUT", "DELETE") and request.path.startswith("/api/"):
        if app.config.get("WTF_CSRF_ENABLED", True) is False:
            return None
        token = request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(token, expected):
            return jsonify({"error": "Invalid CSRF token. Refresh the page and retry."}), 403
    return None


def log_audit(conn, group_id, user_id, action, details):
    conn.execute(
        "INSERT INTO audit_log (group_id, user_id, action, details) VALUES (?, ?, ?, ?)",
        (group_id, user_id, action, details),
    )


def last_n_months(anchor_month, n=6):
    y, m = int(anchor_month[:4]), int(anchor_month[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    out.reverse()
    return out


def compute_splits(total_paise, split_type, participants, items=None):
    """
    Returns (splits, err) where splits is list of
    (user_id, owed_paise, percentage, shares, adjustment_paise).
    """
    if split_type == "itemized":
        if not isinstance(items, list) or not items:
            return None, "Add at least one line item for an itemized bill."
        owed = {}
        item_sum = 0
        for it in items:
            amt = to_paise(it.get("amount", 0))
            assigned = [parse_positive_int(x) for x in (it.get("assigned_user_ids") or []) if parse_positive_int(x)]
            if amt is None or amt < 0 or not assigned:
                return None, "Each item needs a valid amount and at least one assigned member."
            item_sum += amt
            base, rem = amt // len(assigned), amt % len(assigned)
            for idx, uid in enumerate(assigned):
                owed[uid] = owed.get(uid, 0) + base + (1 if idx < rem else 0)
        if not owed:
            return None, "Assign at least one member."
        # Proportionally distribute any difference (tax/tip/discount) across participants
        diff = total_paise - item_sum
        if diff != 0 and item_sum > 0:
            uids = sorted(owed.keys())
            added = 0
            for uid in uids:
                share = int((Decimal(diff) * Decimal(owed[uid]) / Decimal(item_sum)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                owed[uid] = max(0, owed[uid] + share)
                added += share
            leftover = total_paise - sum(owed.values())
            owed[uids[0]] = max(0, owed[uids[0]] + leftover)
        return [(uid, amt, None, None, None) for uid, amt in owed.items()], None

    if not isinstance(participants, list) or not participants:
        return None, "Pick at least one person to split with."

    seen = set()
    norm = []
    for p in participants:
        uid = parse_positive_int(p.get("user_id"))
        if uid is None or uid in seen:
            return None, "Invalid or duplicate participant."
        seen.add(uid)
        norm.append((uid, p.get("value", 0)))

    if split_type == "equal":
        n = len(norm)
        base, rem = total_paise // n, total_paise % n
        return [(uid, base + (1 if i < rem else 0), None, None, None) for i, (uid, _) in enumerate(norm)], None

    if split_type == "exact":
        res, s = [], 0
        for uid, val in norm:
            p = to_paise(val)
            if p is None or p < 0:
                return None, "Exact amounts must be ₹0 or greater."
            s += p
            res.append((uid, p, None, None, None))
        if s != total_paise:
            return None, f"Exact splits sum to ₹{s/100:.2f}, off from ₹{total_paise/100:.2f}."
        return res, None

    if split_type == "percentage":
        parsed, psum = [], Decimal("0")
        for uid, val in norm:
            pct = to_decimal(val)
            if pct is None or pct < 0 or pct > 100:
                return None, "Percentages must be valid numbers between 0 and 100."
            psum += pct
            parsed.append((uid, pct))
        if abs(psum - Decimal("100")) > Decimal("0.01"):
            return None, f"Percentages sum to {psum:.2f}%, must equal 100%."
        raw, fsum = [], 0
        for uid, pct in parsed:
            ex = Decimal(total_paise) * (pct / Decimal("100"))
            fl = int(ex)
            fsum += fl
            raw.append([uid, fl, ex - fl, pct])
        rem = total_paise - fsum
        if rem > 0:
            order = sorted(range(len(raw)), key=lambda i: raw[i][2], reverse=True)
            for i in range(rem):
                raw[order[i % len(order)]][1] += 1
        elif rem < 0:
            order = sorted(range(len(raw)), key=lambda i: raw[i][2])
            for i in range(-rem):
                if raw[order[i % len(order)]][1] > 0:
                    raw[order[i % len(order)]][1] -= 1
        return [(u, sh, float(pc.quantize(Decimal("0.01"))), None, None) for u, sh, _, pc in raw], None

    if split_type == "shares":
        parsed, tsh = [], Decimal("0")
        for uid, val in norm:
            sh = to_decimal(val)
            if sh is None or sh < 0:
                return None, "Shares must be 0 or greater."
            tsh += sh
            parsed.append((uid, sh))
        if tsh <= 0:
            return None, "Total shares must be greater than 0."
        raw, fsum = [], 0
        for uid, sh in parsed:
            ex = Decimal(total_paise) * (sh / tsh)
            fl = int(ex)
            fsum += fl
            raw.append([uid, fl, ex - fl, sh])
        rem = total_paise - fsum
        if rem > 0:
            order = sorted(range(len(raw)), key=lambda i: raw[i][2], reverse=True)
            for i in range(rem):
                raw[order[i % len(order)]][1] += 1
        return [(u, ow, None, float(sh.quantize(Decimal("0.01"))), None) for u, ow, _, sh in raw], None

    if split_type == "adjustment":
        adjs, adj_sum = [], 0
        for uid, val in norm:
            adj = to_paise(val)
            if adj is None:
                return None, "Adjustments must be valid rupee numbers (can be negative)."
            adjs.append((uid, adj))
            adj_sum += adj
        base_pool = total_paise - adj_sum
        if base_pool < 0:
            return None, "Adjustments exceed total bill amount."
        n = len(adjs)
        base, rem = base_pool // n, base_pool % n
        res = []
        for i, (uid, adj) in enumerate(adjs):
            share = base + (1 if i < rem else 0) + adj
            if share < 0:
                return None, "Negative adjustment makes a member's share below ₹0."
            res.append((uid, share, None, None, adj))
        return res, None

    return None, "Invalid split type."


def calculate_group_balances(conn, group_id, simplify=True):
    members = conn.execute(
        """
        SELECT u.id, u.name, u.upi_id
        FROM group_members gm JOIN users u ON u.id = gm.user_id
        WHERE gm.group_id = ? ORDER BY u.name
        """,
        (group_id,),
    ).fetchall()

    net = {m["id"]: 0 for m in members}
    paid_map = {m["id"]: 0 for m in members}
    share_map = {m["id"]: 0 for m in members}
    names = {m["id"]: m["name"] for m in members}
    upis = {m["id"]: m["upi_id"] for m in members}
    # pairwise[(a, b)] = net amount a owes b (positive)
    pairwise = {}

    def add_debt(debtor, creditor, amt):
        if debtor == creditor or amt <= 0:
            return
        if debtor < creditor:
            key = (debtor, creditor)
            pairwise[key] = pairwise.get(key, 0) + amt
        else:
            key = (creditor, debtor)
            pairwise[key] = pairwise.get(key, 0) - amt

    expenses = conn.execute("SELECT id, paid_by, amount_paise FROM expenses WHERE group_id = ?", (group_id,)).fetchall()
    for e in expenses:
        payers = conn.execute("SELECT user_id, paid_paise FROM expense_payers WHERE expense_id = ?", (e["id"],)).fetchall()
        if not payers:
            payers = [{"user_id": e["paid_by"], "paid_paise": e["amount_paise"]}]
        for p in payers:
            if p["user_id"] in net:
                net[p["user_id"]] += p["paid_paise"]
                paid_map[p["user_id"]] += p["paid_paise"]

        splits = conn.execute("SELECT user_id, owed_paise FROM expense_splits WHERE expense_id = ?", (e["id"],)).fetchall()
        for s in splits:
            if s["user_id"] in net:
                net[s["user_id"]] -= s["owed_paise"]
                share_map[s["user_id"]] += s["owed_paise"]
            # Attribute pairwise debt proportionally to payers
            total_paid = sum(p["paid_paise"] for p in payers) or 1
            for p in payers:
                if s["user_id"] != p["user_id"]:
                    amt = int(round(s["owed_paise"] * (p["paid_paise"] / total_paid)))
                    add_debt(s["user_id"], p["user_id"], amt)

    for st in conn.execute("SELECT from_user_id, to_user_id, amount_paise FROM settlements WHERE group_id = ?", (group_id,)).fetchall():
        if st["from_user_id"] in net:
            net[st["from_user_id"]] += st["amount_paise"]
        if st["to_user_id"] in net:
            net[st["to_user_id"]] -= st["amount_paise"]
        add_debt(st["to_user_id"], st["from_user_id"], st["amount_paise"])

    member_balances = [
        {"user_id": uid, "name": names[uid], "upi_id": upis[uid], "paid_paise": paid_map[uid], "share_paise": share_map[uid], "net_paise": bal}
        for uid, bal in net.items()
    ]

    transfers = []
    if simplify:
        debtors = sorted([[u, -b] for u, b in net.items() if b < 0], key=lambda x: x[1], reverse=True)
        creditors = sorted([[u, b] for u, b in net.items() if b > 0], key=lambda x: x[1], reverse=True)
        i = j = 0
        while i < len(debtors) and j < len(creditors):
            du, da = debtors[i]
            cu, ca = creditors[j]
            amt = min(da, ca)
            if amt > 0:
                transfers.append({"from_user_id": du, "from_name": names[du], "to_user_id": cu, "to_name": names[cu], "to_upi_id": upis[cu], "amount_paise": amt})
            debtors[i][1] -= amt
            creditors[j][1] -= amt
            if debtors[i][1] == 0: i += 1
            if creditors[j][1] == 0: j += 1
    else:
        for (a, b), val in sorted(pairwise.items()):
            if val > 0 and a in names and b in names:
                transfers.append({"from_user_id": a, "from_name": names[a], "to_user_id": b, "to_name": names[b], "to_upi_id": upis[b], "amount_paise": val})
            elif val < 0 and a in names and b in names:
                transfers.append({"from_user_id": b, "from_name": names[b], "to_user_id": a, "to_name": names[a], "to_upi_id": upis[a], "amount_paise": -val})

    return member_balances, transfers


def verify_receipt_magic(file_stream, ext):
    head = file_stream.read(16)
    file_stream.seek(0)
    if ext == "pdf":
        return head.startswith(b"%PDF")
    if ext == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False


# ---------------- Views & Auth ----------------

@app.route("/")
def index():
    return render_template("index.html", csrf_token=ensure_csrf_token())


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    uid = session.get("auth_user_id")
    if not uid:
        return jsonify({"authenticated": False, "user": None})
    conn = get_db()
    try:
        u = conn.execute("SELECT id, name, email, upi_id, monthly_budget_paise FROM users WHERE id = ?", (uid,)).fetchone()
        return jsonify({"authenticated": bool(u), "user": dict(u) if u else None})
    finally:
        conn.close()


@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    d = get_json_object()
    name, email, pw = str(d.get("name") or "").strip(), str(d.get("email") or "").strip().lower(), str(d.get("password") or "")
    if not name or not email or len(pw) < 4:
        return jsonify({"error": "Name, email, and password (min 4 chars) required."}), 400
    conn = get_db()
    try:
        cur = conn.execute("INSERT INTO users (name, email, password_hash, upi_id) VALUES (?, ?, ?, ?)", (name, email, generate_password_hash(pw), str(d.get("upi_id") or "").strip()))
        conn.commit()
        session["auth_user_id"] = cur.lastrowid
        return jsonify({"id": cur.lastrowid, "name": name, "email": email}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "Email already exists."}), 409
    finally:
        conn.close()


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    d = get_json_object()
    email, pw = str(d.get("email") or "").strip().lower(), str(d.get("password") or "")
    conn = get_db()
    try:
        u = conn.execute("SELECT id, name, email, password_hash FROM users WHERE lower(email) = ?", (email,)).fetchone()
        if not u or not u["password_hash"] or not check_password_hash(u["password_hash"], pw):
            return jsonify({"error": "Invalid email or password."}), 401
        session["auth_user_id"] = u["id"]
        return jsonify({"id": u["id"], "name": u["name"], "email": u["email"]})
    finally:
        conn.close()


@app.route("/api/auth/password", methods=["PUT"])
def change_password():
    uid = session.get("auth_user_id")
    if not uid:
        return jsonify({"error": "Sign in first to change password."}), 401
    new_pw = str(get_json_object().get("new_password") or "")
    if len(new_pw) < 4:
        return jsonify({"error": "Password must be at least 4 characters."}), 400
    conn = get_db()
    try:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new_pw), uid))
        conn.commit()
        return jsonify({"message": "Password updated."})
    finally:
        conn.close()


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.pop("auth_user_id", None)
    return jsonify({"message": "Signed out."})


# ---------------- Users & Overview ----------------

@app.route("/api/users", methods=["GET"])
def list_users():
    conn = get_db()
    try:
        return jsonify([dict(r) for r in conn.execute("SELECT id, name, email, upi_id, monthly_budget_paise, budget_rollover FROM users ORDER BY id").fetchall()])
    finally:
        conn.close()


@app.route("/api/users", methods=["POST"])
def create_user():
    d = get_json_object()
    name, email, upi = str(d.get("name") or "").strip(), str(d.get("email") or "").strip().lower(), str(d.get("upi_id") or "").strip()
    if not name or not email:
        return jsonify({"error": "Name and email required."}), 400
    conn = get_db()
    try:
        cur = conn.execute("INSERT INTO users (name, email, upi_id) VALUES (?, ?, ?)", (name, email, upi))
        conn.commit()
        return jsonify({"id": cur.lastrowid, "name": name, "email": email, "upi_id": upi}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "Email already exists."}), 409
    finally:
        conn.close()


@app.route("/api/users/<int:user_id>", methods=["PUT"])
def update_user(user_id):
    d = get_json_object()
    name, email, upi = str(d.get("name") or "").strip(), str(d.get("email") or "").strip().lower(), str(d.get("upi_id") or "").strip()
    if not name or not email:
        return jsonify({"error": "Name and email required."}), 400
    conn = get_db()
    try:
        cur = conn.execute("UPDATE users SET name = ?, email = ?, upi_id = ? WHERE id = ?", (name, email, upi, user_id))
        if cur.rowcount == 0: return jsonify({"error": "User not found."}), 404
        conn.commit()
        return jsonify({"id": user_id})
    except sqlite3.IntegrityError:
        return jsonify({"error": "Email in use."}), 409
    finally:
        conn.close()


@app.route("/api/users/<int:user_id>", methods=["DELETE"])
def delete_user(user_id):
    conn = get_db()
    try:
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] <= 1:
            return jsonify({"error": "Cannot delete the last user."}), 400
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return jsonify({"message": "User deleted."})
    finally:
        conn.close()


@app.route("/api/users/<int:user_id>/budget", methods=["PUT"])
def update_budget(user_id):
    d = get_json_object()
    bp = to_paise(d.get("monthly_budget"))
    rollover = 1 if d.get("budget_rollover") else 0
    if bp is None or bp < 0:
        return jsonify({"error": "Invalid budget."}), 400
    conn = get_db()
    try:
        conn.execute("UPDATE users SET monthly_budget_paise = ?, budget_rollover = ? WHERE id = ?", (bp, rollover, user_id))
        conn.commit()
        return jsonify({"monthly_budget_paise": bp, "budget_rollover": rollover})
    finally:
        conn.close()


@app.route("/api/users/<int:user_id>/category-budgets", methods=["PUT"])
def update_category_budgets(user_id):
    budgets = get_json_object().get("budgets")
    if not isinstance(budgets, dict):
        return jsonify({"error": "Invalid payload."}), 400
    conn = get_db()
    try:
        for cat, amt in budgets.items():
            if cat not in VALID_CATEGORIES: continue
            if amt is None or str(amt).strip() == "":
                conn.execute("DELETE FROM category_budgets WHERE user_id = ? AND category = ?", (user_id, cat))
                continue
            p = to_paise(amt)
            if p is None or p < 0: return jsonify({"error": f"Invalid limit for {cat}."}), 400
            conn.execute(
                "INSERT INTO category_budgets (user_id, category, limit_paise) VALUES (?, ?, ?) ON CONFLICT(user_id, category) DO UPDATE SET limit_paise = excluded.limit_paise",
                (user_id, cat, p),
            )
        conn.commit()
        return jsonify({"message": "Saved."})
    finally:
        conn.close()


@app.route("/api/overview/balances", methods=["GET"])
def overall_balances():
    uid = parse_positive_int(request.args.get("user_id", "1")) or 1
    conn = get_db()
    try:
        you_are_owed = 0
        you_owe = 0
        groups = conn.execute(
            "SELECT g.id FROM groups g JOIN group_members gm ON gm.group_id = g.id WHERE gm.user_id = ? AND g.archived = 0",
            (uid,),
        ).fetchall()
        for g in groups:
            bals, _ = calculate_group_balances(conn, g["id"], simplify=True)
            for b in bals:
                if b["user_id"] == uid:
                    if b["net_paise"] > 0: you_are_owed += b["net_paise"]
                    elif b["net_paise"] < 0: you_owe += -b["net_paise"]

        # Include 1-on-1 friend splits
        f_rows = conn.execute(
            "SELECT id, paid_by, amount_paise FROM expenses WHERE group_id IS NULL AND friend_id IS NOT NULL AND (paid_by = ? OR friend_id = ?)",
            (uid, uid),
        ).fetchall()
        for r in f_rows:
            my_share = conn.execute("SELECT owed_paise FROM expense_splits WHERE expense_id = ? AND user_id = ?", (r["id"], uid)).fetchone()
            owed_val = my_share["owed_paise"] if my_share else 0
            net_val = (r["amount_paise"] if r["paid_by"] == uid else 0) - owed_val
            if net_val > 0: you_are_owed += net_val
            elif net_val < 0: you_owe += -net_val

        return jsonify({"you_are_owed_paise": you_are_owed, "you_owe_paise": you_owe, "net_paise": you_are_owed - you_owe})
    finally:
        conn.close()


# ---------------- Personal Expenses & Income ----------------

@app.route("/api/personal/expenses", methods=["GET"])
def get_personal_expenses():
    uid = parse_positive_int(request.args.get("user_id", "1")) or 1
    cat = request.args.get("category", "").strip()
    raw_month = request.args.get("month", "").strip()
    target_month = parse_iso_month(raw_month) or date.today().strftime("%Y-%m")
    search = request.args.get("search", "").strip()
    sort_by = request.args.get("sort", "date_desc").strip()
    order_sql = {"date_desc": "expense_date DESC, id DESC", "date_asc": "expense_date ASC, id ASC", "amount_desc": "amount_paise DESC", "amount_asc": "amount_paise ASC"}.get(sort_by, "expense_date DESC, id DESC")
    start_d, end_d = request.args.get("start_date", "").strip(), request.args.get("end_date", "").strip()

    conn = get_db()
    try:
        user = conn.execute("SELECT id, name, email, upi_id, monthly_budget_paise, budget_rollover FROM users WHERE id = ?", (uid,)).fetchone()
        if not user: return jsonify({"error": "User not found."}), 404

        q = "SELECT id, title, category, amount_paise, currency, fx_rate, expense_date, notes, receipt_filename FROM expenses WHERE group_id IS NULL AND friend_id IS NULL AND paid_by = ?"
        params = [uid]
        if cat and cat != "All": q += " AND category = ?"; params.append(cat)
        if start_d or end_d:
            if start_d: q += " AND expense_date >= ?"; params.append(start_d)
            if end_d: q += " AND expense_date <= ?"; params.append(end_d)
        elif raw_month:
            q += " AND strftime('%Y-%m', expense_date) = ?"; params.append(target_month)
        if search:
            lk = f"%{search}%"
            q += " AND (title LIKE ? OR notes LIKE ? OR category LIKE ?)"; params.extend([lk, lk, lk])
        expenses = [dict(r) for r in conn.execute(f"{q} ORDER BY {order_sql}", params).fetchall()]

        cat_rows = [dict(r) for r in conn.execute(
            "SELECT category, SUM(amount_paise) AS total_paise FROM expenses WHERE group_id IS NULL AND friend_id IS NULL AND paid_by = ? AND strftime('%Y-%m', expense_date) = ? GROUP BY category ORDER BY total_paise DESC",
            (uid, target_month),
        ).fetchall()]
        spent_map = {r["category"]: r["total_paise"] for r in cat_rows}
        month_spent = sum(spent_map.values())

        daily_rows = [dict(r) for r in conn.execute(
            "SELECT expense_date, SUM(amount_paise) AS total_paise FROM expenses WHERE group_id IS NULL AND friend_id IS NULL AND paid_by = ? AND strftime('%Y-%m', expense_date) = ? GROUP BY expense_date ORDER BY expense_date ASC",
            (uid, target_month),
        ).fetchall()]

        cat_budgets = [
            {"category": r["category"], "limit_paise": r["limit_paise"], "spent_paise": spent_map.get(r["category"], 0)}
            for r in conn.execute("SELECT category, limit_paise FROM category_budgets WHERE user_id = ?", (uid,)).fetchall()
        ]

        months = last_n_months(target_month, 6)
        ph = ",".join("?" for _ in months)
        t_rows = {r["ym"]: r["tot"] for r in conn.execute(
            f"SELECT strftime('%Y-%m', expense_date) AS ym, SUM(amount_paise) AS tot FROM expenses WHERE group_id IS NULL AND friend_id IS NULL AND paid_by = ? AND strftime('%Y-%m', expense_date) IN ({ph}) GROUP BY ym",
            [uid, *months],
        ).fetchall()}
        trend = [{"month": m, "total_paise": t_rows.get(m, 0)} for m in months]

        prev_month = months[-2]
        prev_spent = t_rows.get(prev_month, 0)
        rollover_paise = max(0, user["monthly_budget_paise"] - prev_spent) if user["budget_rollover"] else 0

        income_paise = conn.execute(
            "SELECT COALESCE(SUM(amount_paise), 0) FROM incomes WHERE user_id = ? AND strftime('%Y-%m', income_date) = ?",
            (uid, target_month),
        ).fetchone()[0]

        # Spending insight
        insights = []
        if prev_spent > 0 and month_spent > 0:
            diff_pct = round(((month_spent - prev_spent) / prev_spent) * 100)
            if diff_pct >= 15:
                insights.append(f"Spending is up {diff_pct}% vs {prev_month}.")
            elif diff_pct <= -15:
                insights.append(f"Spending is down {abs(diff_pct)}% vs {prev_month}!")
        if cat_rows and month_spent > 0:
            top = cat_rows[0]
            share = round((top["total_paise"] / month_spent) * 100)
            if share >= 40:
                insights.append(f"{top['category']} accounts for {share}% of this month's spend.")

        return jsonify({
            "user": dict(user),
            "month": target_month,
            "month_spent_paise": month_spent,
            "month_income_paise": income_paise,
            "net_savings_paise": income_paise - month_spent,
            "rollover_paise": rollover_paise,
            "effective_budget_paise": user["monthly_budget_paise"] + rollover_paise,
            "category_totals": cat_rows,
            "category_budgets": cat_budgets,
            "daily_totals": daily_rows,
            "monthly_trend": trend,
            "insights": insights,
            "expenses": expenses,
        })
    finally:
        conn.close()


@app.route("/api/personal/expenses", methods=["POST"])
def add_personal_expense():
    d = get_json_object()
    uid = parse_positive_int(d.get("user_id", 1)) or 1
    title, cat = str(d.get("title") or "").strip(), str(d.get("category") or "").strip()
    currency = str(d.get("currency") or "INR").upper()
    fx = float(d.get("fx_rate") or DEFAULT_FX_TO_INR.get(currency, 1.0))
    raw_amt = to_paise(d.get("amount"))
    exp_date = parse_iso_date(d.get("expense_date"))
    notes = str(d.get("notes") or "").strip()
    if not title or cat not in VALID_CATEGORIES or not raw_amt or raw_amt <= 0 or not exp_date:
        return jsonify({"error": "Provide valid title, category, amount, and date."}), 400
    inr_paise = int(round(raw_amt * fx))
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (group_id, friend_id, paid_by, title, category, amount_paise, currency, fx_rate, split_type, expense_date, notes) VALUES (NULL, NULL, ?, ?, ?, ?, ?, ?, 'personal', ?, ?)",
            (uid, title, cat, inr_paise, currency, fx, exp_date, notes),
        )
        conn.commit()
        return jsonify({"id": cur.lastrowid}), 201
    finally:
        conn.close()


@app.route("/api/incomes", methods=["GET"])
def list_incomes():
    uid = parse_positive_int(request.args.get("user_id", "1")) or 1
    month = request.args.get("month", "").strip()
    conn = get_db()
    try:
        q = "SELECT * FROM incomes WHERE user_id = ?"
        params = [uid]
        if month and parse_iso_month(month):
            q += " AND strftime('%Y-%m', income_date) = ?"
            params.append(month)
        return jsonify([dict(r) for r in conn.execute(f"{q} ORDER BY income_date DESC, id DESC", params).fetchall()])
    finally:
        conn.close()


@app.route("/api/incomes", methods=["POST"])
def add_income():
    d = get_json_object()
    uid = parse_positive_int(d.get("user_id", 1)) or 1
    title, source = str(d.get("title") or "").strip(), str(d.get("source") or "Allowance").strip()
    amt = to_paise(d.get("amount"))
    inc_date = parse_iso_date(d.get("income_date"))
    if not title or not amt or amt <= 0 or not inc_date:
        return jsonify({"error": "Provide valid income title, amount, and date."}), 400
    conn = get_db()
    try:
        cur = conn.execute("INSERT INTO incomes (user_id, title, source, amount_paise, income_date, notes) VALUES (?, ?, ?, ?, ?, ?)", (uid, title, source, amt, inc_date, str(d.get("notes") or "").strip()))
        conn.commit()
        return jsonify({"id": cur.lastrowid}), 201
    finally:
        conn.close()


@app.route("/api/incomes/<int:inc_id>", methods=["DELETE"])
def delete_income(inc_id):
    conn = get_db()
    try:
        conn.execute("DELETE FROM incomes WHERE id = ?", (inc_id,))
        conn.commit()
        return jsonify({"message": "Deleted."})
    finally:
        conn.close()


# ---------------- Friend-to-Friend 1-on-1 Splits ----------------

@app.route("/api/friends/expenses", methods=["GET"])
def list_friend_expenses():
    uid = parse_positive_int(request.args.get("user_id", "1")) or 1
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT e.id, e.title, e.category, e.amount_paise, e.expense_date, e.notes, e.paid_by, e.friend_id,
                   up.name AS paid_by_name, uf.name AS friend_name
            FROM expenses e
            JOIN users up ON up.id = e.paid_by
            JOIN users uf ON uf.id = e.friend_id
            WHERE e.group_id IS NULL AND e.friend_id IS NOT NULL AND (e.paid_by = ? OR e.friend_id = ?)
            ORDER BY e.expense_date DESC, e.id DESC
            """,
            (uid, uid),
        ).fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route("/api/friends/expenses", methods=["POST"])
def add_friend_expense():
    d = get_json_object()
    paid_by = parse_positive_int(d.get("paid_by"))
    friend_id = parse_positive_int(d.get("friend_id"))
    title = str(d.get("title") or "").strip()
    cat = str(d.get("category") or "Food").strip()
    amt = to_paise(d.get("amount"))
    exp_date = parse_iso_date(d.get("expense_date"))
    if not paid_by or not friend_id or paid_by == friend_id or not title or not amt or amt <= 0:
        return jsonify({"error": "Select a different friend, title, and valid amount."}), 400
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (group_id, friend_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (NULL, ?, ?, ?, ?, ?, 'equal', ?, ?)",
            (friend_id, paid_by, title, cat if cat in VALID_CATEGORIES else "Other", amt, exp_date, str(d.get("notes") or "").strip()),
        )
        eid = cur.lastrowid
        half = amt // 2
        conn.executemany("INSERT INTO expense_splits (expense_id, user_id, owed_paise) VALUES (?, ?, ?)", [(eid, paid_by, amt - half), (eid, friend_id, half)])
        conn.commit()
        return jsonify({"id": eid}), 201
    finally:
        conn.close()


# ---------------- Expense Edit / Delete / Receipts / Comments ----------------

@app.route("/api/expenses/<int:expense_id>", methods=["PUT"])
def update_expense(expense_id):
    d = get_json_object()
    title, cat = str(d.get("title") or "").strip(), str(d.get("category") or "").strip()
    amt, exp_date = to_paise(d.get("amount")), parse_iso_date(d.get("expense_date"))
    notes = str(d.get("notes") or "").strip()
    if not title or cat not in VALID_CATEGORIES or not amt or amt <= 0 or not exp_date:
        return jsonify({"error": "Provide valid title, category, amount, and date."}), 400
    conn = get_db()
    try:
        ex = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if not ex: return jsonify({"error": "Expense not found."}), 404
        conn.execute("UPDATE expenses SET title = ?, category = ?, amount_paise = ?, expense_date = ?, notes = ? WHERE id = ?", (title, cat, amt, exp_date, notes, expense_id))
        if ex["group_id"] is not None:
            paid_by = parse_positive_int(d.get("paid_by")) or ex["paid_by"]
            split_type = str(d.get("split_type") or ex["split_type"]).strip()
            participants = d.get("participants")
            if participants is None:
                old = conn.execute("SELECT user_id, owed_paise, percentage, shares, adjustment_paise FROM expense_splits WHERE expense_id = ?", (expense_id,)).fetchall()
                if split_type == "equal":
                    participants = [{"user_id": r["user_id"]} for r in old]
                elif split_type == "percentage":
                    participants = [{"user_id": r["user_id"], "value": r["percentage"] or 0} for r in old]
                elif split_type == "shares":
                    participants = [{"user_id": r["user_id"], "value": r["shares"] or 1} for r in old]
                elif split_type == "adjustment":
                    participants = [{"user_id": r["user_id"], "value": (r["adjustment_paise"] or 0) / 100} for r in old]
                else:
                    participants = [{"user_id": r["user_id"], "value": r["owed_paise"] / 100} for r in old]
            splits, err = compute_splits(amt, split_type, participants, d.get("items"))
            if err: return jsonify({"error": err}), 400
            conn.execute("UPDATE expenses SET paid_by = ?, split_type = ? WHERE id = ?", (paid_by, split_type, expense_id))
            conn.execute("DELETE FROM expense_splits WHERE expense_id = ?", (expense_id,))
            conn.executemany(
                "INSERT INTO expense_splits (expense_id, user_id, owed_paise, percentage, shares, adjustment_paise) VALUES (?, ?, ?, ?, ?, ?)",
                [(expense_id, u, ow, pc, sh, ad) for u, ow, pc, sh, ad in splits],
            )
            log_audit(conn, ex["group_id"], paid_by, "edit_bill", f"Edited '{title}' (₹{amt/100:.2f})")
        conn.commit()
        return jsonify({"message": "Updated."})
    finally:
        conn.close()


@app.route("/api/expenses/<int:expense_id>", methods=["DELETE"])
def delete_expense(expense_id):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if not row: return jsonify({"error": "Not found."}), 404
        splits = [dict(s) for s in conn.execute("SELECT user_id, owed_paise, percentage, shares, adjustment_paise FROM expense_splits WHERE expense_id = ?", (expense_id,)).fetchall()]
        if row["group_id"]:
            log_audit(conn, row["group_id"], row["paid_by"], "delete_bill", f"Deleted '{row['title']}'")
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        conn.commit()
        return jsonify({"deleted": dict(row), "splits": splits})
    finally:
        conn.close()


@app.route("/api/expenses/<int:expense_id>/comments", methods=["GET", "POST"])
def expense_comments(expense_id):
    conn = get_db()
    try:
        if request.method == "GET":
            rows = conn.execute(
                "SELECT c.id, c.body, c.created_at, u.name FROM expense_comments c JOIN users u ON u.id = c.user_id WHERE c.expense_id = ? ORDER BY c.id ASC",
                (expense_id,),
            ).fetchall()
            return jsonify([dict(r) for r in rows])
        d = get_json_object()
        uid = parse_positive_int(d.get("user_id", 1)) or 1
        body = str(d.get("body") or "").strip()
        if not body: return jsonify({"error": "Comment cannot be empty."}), 400
        conn.execute("INSERT INTO expense_comments (expense_id, user_id, body) VALUES (?, ?, ?)", (expense_id, uid, body))
        conn.commit()
        return jsonify({"message": "Added."}), 201
    finally:
        conn.close()


@app.route("/api/expenses/<int:expense_id>/receipt", methods=["POST", "DELETE"])
def expense_receipt(expense_id):
    conn = get_db()
    try:
        row = conn.execute("SELECT receipt_filename FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        if not row: return jsonify({"error": "Expense not found."}), 404
        if request.method == "DELETE":
            if row["receipt_filename"]:
                p = os.path.join(UPLOAD_DIR, secure_filename(row["receipt_filename"]))
                if os.path.exists(p): os.remove(p)
            conn.execute("UPDATE expenses SET receipt_filename = '' WHERE id = ?", (expense_id,))
            conn.commit()
            return jsonify({"message": "Receipt removed."})
        f = request.files.get("file")
        if not f or not f.filename: return jsonify({"error": "No file selected."}), 400
        ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
        if ext not in ALLOWED_RECEIPT_EXT or not verify_receipt_magic(f.stream, ext):
            return jsonify({"error": "Invalid receipt file (PNG/JPG/WEBP/PDF only)."}), 400
        fname = f"{uuid.uuid4().hex}_{secure_filename(f.filename)}"
        f.save(os.path.join(UPLOAD_DIR, fname))
        conn.execute("UPDATE expenses SET receipt_filename = ? WHERE id = ?", (fname, expense_id))
        conn.commit()
        return jsonify({"filename": fname, "url": f"/api/receipts/{fname}"}), 201
    finally:
        conn.close()


@app.route("/api/receipts/<path:filename>", methods=["GET"])
def serve_receipt(filename):
    return send_from_directory(UPLOAD_DIR, secure_filename(filename))


# ---------------- Exports ----------------

@app.route("/api/personal/export.csv", methods=["GET"])
def export_personal_csv():
    uid = parse_positive_int(request.args.get("user_id", "1")) or 1
    month = request.args.get("month", "").strip()
    conn = get_db()
    try:
        q = "SELECT expense_date, title, category, amount_paise, notes FROM expenses WHERE group_id IS NULL AND friend_id IS NULL AND paid_by = ?"
        params = [uid]
        if month and parse_iso_month(month): q += " AND strftime('%Y-%m', expense_date) = ?"; params.append(month)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Date", "Title", "Category", "Amount (INR)", "Notes"])
        for r in conn.execute(f"{q} ORDER BY expense_date DESC", params).fetchall():
            w.writerow([r["expense_date"], r["title"], r["category"], f"{r['amount_paise']/100:.2f}", r["notes"]])
        return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=splitledger_{month or 'all'}.csv"})
    finally:
        conn.close()


@app.route("/api/groups/<int:group_id>/export.csv", methods=["GET"])
def export_group_csv(group_id):
    conn = get_db()
    try:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Date", "Title", "Category", "Split Type", "Paid By", "Amount (INR)", "Notes"])
        rows = conn.execute(
            "SELECT e.expense_date, e.title, e.category, e.split_type, u.name, e.amount_paise, e.notes FROM expenses e JOIN users u ON u.id = e.paid_by WHERE e.group_id = ? ORDER BY e.expense_date DESC",
            (group_id,),
        ).fetchall()
        for r in rows:
            w.writerow([r["expense_date"], r["title"], r["category"], r["split_type"], r["name"], f"{r['amount_paise']/100:.2f}", r["notes"]])
        return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=group_{group_id}_ledger.csv"})
    finally:
        conn.close()


# ---------------- Recurring ----------------

@app.route("/api/recurring", methods=["GET", "POST"])
def recurring():
    conn = get_db()
    try:
        if request.method == "GET":
            uid = parse_positive_int(request.args.get("user_id", "1")) or 1
            return jsonify([dict(r) for r in conn.execute("SELECT * FROM recurring_expenses WHERE user_id = ? ORDER BY day_of_month", (uid,)).fetchall()])
        d = get_json_object()
        uid, title, amt = parse_positive_int(d.get("user_id", 1)) or 1, str(d.get("title") or "").strip(), to_paise(d.get("amount"))
        if not title or not amt or amt <= 0: return jsonify({"error": "Invalid recurring bill."}), 400
        cur = conn.execute(
            "INSERT INTO recurring_expenses (user_id, title, category, amount_paise, frequency, day_of_month) VALUES (?, ?, ?, ?, ?, ?)",
            (uid, title, str(d.get("category") or "Other"), amt, str(d.get("frequency") or "monthly"), max(1, min(31, int(d.get("day_of_month") or 1)))),
        )
        conn.commit()
        return jsonify({"id": cur.lastrowid}), 201
    finally:
        conn.close()


@app.route("/api/recurring/<int:rec_id>/log", methods=["POST"])
def log_recurring(rec_id):
    today_iso = date.today().isoformat()
    conn = get_db()
    try:
        r = conn.execute("SELECT * FROM recurring_expenses WHERE id = ?", (rec_id,)).fetchone()
        if not r: return jsonify({"error": "Not found."}), 404
        conn.execute("INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, split_type, expense_date, notes) VALUES (NULL, ?, ?, ?, ?, 'personal', ?, ?)", (r["user_id"], r["title"], r["category"], r["amount_paise"], today_iso, r["notes"]))
        conn.execute("UPDATE recurring_expenses SET last_logged_date = ? WHERE id = ?", (today_iso, rec_id))
        conn.commit()
        return jsonify({"message": f"Logged '{r['title']}'."}), 201
    finally:
        conn.close()


@app.route("/api/recurring/<int:rec_id>", methods=["DELETE"])
def delete_recurring(rec_id):
    conn = get_db()
    try:
        conn.execute("DELETE FROM recurring_expenses WHERE id = ?", (rec_id,))
        conn.commit()
        return jsonify({"message": "Deleted."})
    finally:
        conn.close()


# ---------------- Groups ----------------

@app.route("/api/groups", methods=["GET", "POST"])
def groups_collection():
    conn = get_db()
    try:
        if request.method == "GET":
            show_archived = request.args.get("archived", "0") == "1"
            q = "SELECT g.*, COUNT(gm.user_id) AS member_count FROM groups g LEFT JOIN group_members gm ON gm.group_id = g.id WHERE g.archived = ? GROUP BY g.id ORDER BY g.id ASC"
            return jsonify([dict(r) for r in conn.execute(q, (1 if show_archived else 0,)).fetchall()])
        d = get_json_object()
        name = str(d.get("name") or "").strip()
        cb = parse_positive_int(d.get("created_by", 1)) or 1
        ids = sorted({cb, *[parse_positive_int(x) for x in (d.get("member_ids") or []) if parse_positive_int(x)]})
        if not name or len(ids) < 2: return jsonify({"error": "Enter name and at least 2 members."}), 400
        cur = conn.execute("INSERT INTO groups (name, description, icon, simplify_debts, created_by) VALUES (?, ?, ?, ?, ?)", (name, str(d.get("description") or "").strip(), str(d.get("icon") or "👥").strip() or "👥", 1 if d.get("simplify_debts", True) else 0, cb))
        gid = cur.lastrowid
        conn.executemany("INSERT INTO group_members (group_id, user_id) VALUES (?, ?)", [(gid, u) for u in ids])
        log_audit(conn, gid, cb, "create_group", f"Created '{name}'")
        conn.commit()
        return jsonify({"id": gid, "name": name}), 201
    finally:
        conn.close()


@app.route("/api/groups/<int:group_id>", methods=["GET", "PUT", "DELETE"])
def group_item(group_id):
    conn = get_db()
    try:
        if request.method == "DELETE":
            conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
            conn.commit()
            return jsonify({"message": "Group deleted."})
        if request.method == "PUT":
            d = get_json_object()
            g = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
            if not g: return jsonify({"error": "Group not found."}), 404
            name = str(d.get("name") if d.get("name") is not None else g["name"]).strip()
            desc = str(d.get("description") if d.get("description") is not None else g["description"]).strip()
            icon = str(d.get("icon") if d.get("icon") is not None else g["icon"]).strip() or "👥"
            simp = int(bool(d["simplify_debts"])) if "simplify_debts" in d else g["simplify_debts"]
            arch = int(bool(d["archived"])) if "archived" in d else g["archived"]
            conn.execute("UPDATE groups SET name=?, description=?, icon=?, simplify_debts=?, archived=? WHERE id=?", (name, desc, icon, simp, arch, group_id))
            if isinstance(d.get("member_ids"), list):
                mids = sorted({parse_positive_int(x) for x in d["member_ids"] if parse_positive_int(x)})
                if len(mids) >= 2:
                    conn.execute("DELETE FROM group_members WHERE group_id = ?", (group_id,))
                    conn.executemany("INSERT INTO group_members (group_id, user_id) VALUES (?, ?)", [(group_id, u) for u in mids])
            conn.commit()
            return jsonify({"message": "Group updated."})

        g = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
        if not g: return jsonify({"error": "Group not found."}), 404
        members = [dict(r) for r in conn.execute("SELECT u.id, u.name, u.email, u.upi_id FROM group_members gm JOIN users u ON u.id = gm.user_id WHERE gm.group_id = ? ORDER BY u.name", (group_id,)).fetchall()]
        exp_rows = conn.execute("SELECT e.*, u.name AS paid_by_name FROM expenses e JOIN users u ON u.id = e.paid_by WHERE e.group_id = ? ORDER BY e.expense_date DESC, e.id DESC", (group_id,)).fetchall()
        expenses, total = [], 0
        for er in exp_rows:
            ed = dict(er)
            total += ed["amount_paise"]
            ed["splits"] = [dict(s) for s in conn.execute("SELECT es.*, u.name FROM expense_splits es JOIN users u ON u.id = es.user_id WHERE es.expense_id = ? ORDER BY u.name", (ed["id"],)).fetchall()]
            ed["payers"] = [dict(p) for p in conn.execute("SELECT ep.*, u.name FROM expense_payers ep JOIN users u ON u.id = ep.user_id WHERE ep.expense_id = ?", (ed["id"],)).fetchall()]
            ed["comment_count"] = conn.execute("SELECT COUNT(*) FROM expense_comments WHERE expense_id = ?", (ed["id"],)).fetchone()[0]
            expenses.append(ed)
        settlements = [dict(s) for s in conn.execute("SELECT s.*, uf.name AS from_name, ut.name AS to_name FROM settlements s JOIN users uf ON uf.id = s.from_user_id JOIN users ut ON ut.id = s.to_user_id WHERE s.group_id = ? ORDER BY s.settled_at DESC, s.id DESC", (group_id,)).fetchall()]
        audit = [dict(a) for a in conn.execute("SELECT a.*, COALESCE(u.name, 'System') AS user_name FROM audit_log a LEFT JOIN users u ON u.id = a.user_id WHERE a.group_id = ? ORDER BY a.id DESC LIMIT 25", (group_id,)).fetchall()]
        bals, transfers = calculate_group_balances(conn, group_id, simplify=bool(g["simplify_debts"]))
        return jsonify({"group": dict(g), "members": members, "total_spend_paise": total, "expenses": expenses, "member_balances": bals, "transfers": transfers, "settlements": settlements, "audit": audit})
    finally:
        conn.close()


@app.route("/api/groups/<int:group_id>/expenses", methods=["POST"])
def add_group_expense(group_id):
    d = get_json_object()
    title = str(d.get("title") or "").strip()
    cat = str(d.get("category") or "Other").strip()
    amt = to_paise(d.get("amount"))
    currency = str(d.get("currency") or "INR").upper()
    fx = float(d.get("fx_rate") or DEFAULT_FX_TO_INR.get(currency, 1.0))
    split_type = str(d.get("split_type") or "equal").strip()
    exp_date = parse_iso_date(d.get("expense_date"))
    notes = str(d.get("notes") or "").strip()
    if not title or cat not in VALID_CATEGORIES or not amt or amt <= 0 or not exp_date:
        return jsonify({"error": "Invalid bill fields."}), 400
    inr_paise = int(round(amt * fx))

    # Multi-payer support
    raw_payers = d.get("payers")
    payers = []
    if isinstance(raw_payers, list) and raw_payers:
        psum = 0
        for p in raw_payers:
            u, pv = parse_positive_int(p.get("user_id")), to_paise(p.get("amount"))
            if u and pv is not None and pv > 0:
                pv_inr = int(round(pv * fx))
                payers.append((u, pv_inr))
                psum += pv_inr
        if abs(psum - inr_paise) > 1:
            return jsonify({"error": f"Payer amounts (₹{psum/100:.2f}) must match total (₹{inr_paise/100:.2f})."}), 400
        primary_payer = payers[0][0]
    else:
        primary_payer = parse_positive_int(d.get("paid_by"))
        if not primary_payer: return jsonify({"error": "Select who paid."}), 400
        payers = [(primary_payer, inr_paise)]

    splits, err = compute_splits(inr_paise, split_type, d.get("participants"), d.get("items"))
    if err: return jsonify({"error": err}), 400

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (group_id, paid_by, title, category, amount_paise, currency, fx_rate, split_type, expense_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (group_id, primary_payer, title, cat, inr_paise, currency, fx, split_type, exp_date, notes),
        )
        eid = cur.lastrowid
        conn.executemany("INSERT INTO expense_payers (expense_id, user_id, paid_paise) VALUES (?, ?, ?)", [(eid, u, p) for u, p in payers])
        conn.executemany(
            "INSERT INTO expense_splits (expense_id, user_id, owed_paise, percentage, shares, adjustment_paise) VALUES (?, ?, ?, ?, ?, ?)",
            [(eid, u, ow, pc, sh, ad) for u, ow, pc, sh, ad in splits],
        )
        if split_type == "itemized" and isinstance(d.get("items"), list):
            for it in d["items"]:
                ia = int(round((to_paise(it.get("amount", 0)) or 0) * fx))
                conn.execute("INSERT INTO expense_items (expense_id, name, amount_paise, assigned_user_ids) VALUES (?, ?, ?, ?)", (eid, str(it.get("name") or "Item"), ia, ",".join(str(x) for x in (it.get("assigned_user_ids") or []))))
        log_audit(conn, group_id, primary_payer, "add_bill", f"Added '{title}' (₹{inr_paise/100:.2f}, {split_type})")
        conn.commit()
        return jsonify({"id": eid}), 201
    finally:
        conn.close()


@app.route("/api/groups/<int:group_id>/settle", methods=["POST"])
def record_settlement(group_id):
    d = get_json_object()
    fu, tu, amt = parse_positive_int(d.get("from_user_id")), parse_positive_int(d.get("to_user_id")), to_paise(d.get("amount"))
    if not fu or not tu or fu == tu or not amt or amt <= 0:
        return jsonify({"error": "Invalid settlement."}), 400
    conn = get_db()
    try:
        cur = conn.execute("INSERT INTO settlements (group_id, from_user_id, to_user_id, amount_paise, note) VALUES (?, ?, ?, ?, ?)", (group_id, fu, tu, amt, str(d.get("note") or "").strip()))
        log_audit(conn, group_id, fu, "settle", f"Settled ₹{amt/100:.2f}")
        conn.commit()
        return jsonify({"id": cur.lastrowid}), 201
    finally:
        conn.close()


@app.route("/api/settlements/<int:sid>", methods=["DELETE"])
def delete_settlement(sid):
    conn = get_db()
    try:
        r = conn.execute("SELECT * FROM settlements WHERE id = ?", (sid,)).fetchone()
        if not r: return jsonify({"error": "Not found."}), 404
        conn.execute("DELETE FROM settlements WHERE id = ?", (sid,))
        conn.commit()
        return jsonify({"deleted": dict(r)})
    finally:
        conn.close()


# ---------------- Backup & Restore ----------------

BACKUP_TABLES = ["users", "incomes", "category_budgets", "recurring_expenses", "groups", "group_members", "expenses", "expense_payers", "expense_splits", "expense_items", "expense_comments", "settlements", "audit_log"]


@app.route("/api/backup", methods=["GET"])
def export_backup():
    conn = get_db()
    try:
        payload = {"exported_at": datetime.now().isoformat(), "tables": {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}").fetchall()] for t in BACKUP_TABLES}}
        return Response(json.dumps(payload, indent=2), mimetype="application/json", headers={"Content-Disposition": "attachment; filename=splitledger_v3_backup.json"})
    finally:
        conn.close()


@app.route("/api/restore", methods=["POST"])
def restore_backup():
    tables_data = get_json_object().get("tables")
    if not isinstance(tables_data, dict): return jsonify({"error": "Invalid backup JSON."}), 400
    conn = get_db()
    try:
        conn.execute("PRAGMA foreign_keys = OFF;")
        for t in reversed(BACKUP_TABLES):
            conn.execute(f"DELETE FROM {t}")
        for t in BACKUP_TABLES:
            rows = tables_data.get(t) or []
            if not rows: continue
            cols = list(rows[0].keys())
            conn.executemany(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", [[r.get(c) for c in cols] for r in rows])
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.commit()
        return jsonify({"message": "Restored."})
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        conn.close()


init_db()

if __name__ == "__main__":
    app.run(
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
    )
