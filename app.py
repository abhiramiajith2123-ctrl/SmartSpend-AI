"""SmartSpend AI Flask application."""

import csv
import io
import os
from datetime import date, datetime
from functools import wraps

import mysql.connector
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db_connection
from utils.finance import (
    BUDGET_CATEGORIES,
    CATEGORIES,
    ESSENTIAL_CATEGORIES,
    WANTS_CATEGORIES,
    compute_financial_health_score,
    compute_salary_allocation,
    enrich_goal,
    format_inr,
    generate_recommendations,
    get_month_context,
    normalize_user_profile,
)
from utils.ml_engine import (
    get_model_metrics,
    predict_category,
    predict_expense_and_risk,
)
from utils.pdf_report import build_financial_summary_pdf

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "").strip() or "smartspend_secret_2026"
app.config["SESSION_COOKIE_SECURE"] = False

app.jinja_env.filters["inr"] = format_inr


def login_required(view_func):
    """Redirect unauthenticated requests to the login page."""

    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped_view


def safe_next_url(default_endpoint="dashboard"):
    """Return a safe local redirect path from form/query 'next', or fallback URL."""
    target = (request.form.get("next") or request.args.get("next") or "").strip()
    if target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(default_endpoint)


def get_user_profile(cursor, user_id):
    """Fetch and normalize the logged-in user's financial profile."""
    cursor.execute(
        """
        SELECT user_id, full_name, email, monthly_income, other_income,
               rent, emis, fixed_bills, dependants, current_savings, emergency_months
        FROM users
        WHERE user_id = %s
        """,
        (user_id,),
    )
    return normalize_user_profile(cursor.fetchone())


def parse_positive_float(raw_value):
    """Parse a strictly positive float or raise ValueError."""
    value = float(str(raw_value).strip())
    if value <= 0:
        raise ValueError("Value must be greater than zero.")
    return round(value, 2)


def parse_non_negative_float(raw_value, default=0.0):
    """Parse a non-negative float or raise ValueError."""
    text = str(raw_value or "").strip()
    if not text:
        return default
    value = float(text)
    if value < 0:
        raise ValueError("Value cannot be negative.")
    return round(value, 2)


def parse_iso_date(raw_date):
    """Parse YYYY-MM-DD (or DD/MM/YYYY / DD-MM-YYYY for CSV flexibility)."""
    text = str(raw_date or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("Invalid date format.")


def shift_month(year, month, delta):
    """Shift (year, month) by delta months."""
    total = year * 12 + (month - 1) + delta
    new_year, new_month_zero = divmod(total, 12)
    return new_year, new_month_zero + 1


def close_db(cursor, conn):
    """Safely close MySQL cursor and connection."""
    if cursor is not None:
        cursor.close()
    if conn is not None and conn.is_connected():
        conn.close()


@app.context_processor
def inject_global_template_vars():
    """Provide shared navigation and modal variables to all templates."""
    today = date.today()
    full_name = session.get("full_name", "")
    parts = [p for p in full_name.split() if p]
    initials = "".join(p[0].upper() for p in parts[:2]) if parts else "SS"
    return {
        "current_month_label": today.strftime("%b %Y"),
        "current_month_year": today.strftime("%Y-%m"),
        "today_iso": today.isoformat(),
        "nav_categories": CATEGORIES,
        "budget_categories": BUDGET_CATEGORIES,
        "user_initials": initials,
        "session_full_name": full_name,
    }


# ---------------------------------------------------------------------------
# Authentication Routes
# ---------------------------------------------------------------------------


@app.route("/")
def index():
    """Route root requests to the dashboard or login page based on session."""
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    """Handle new user registration with duplicate-email check and password hashing."""
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        monthly_income_raw = request.form.get("monthly_income", "").strip()
        password = request.form.get("password", "")

        if not full_name or not email or not monthly_income_raw or not password:
            flash("All fields are required.", "warning")
            return redirect(url_for("register"))

        try:
            monthly_income = parse_non_negative_float(monthly_income_raw)
        except ValueError:
            flash("Please enter a valid non-negative monthly income.", "warning")
            return redirect(url_for("register"))

        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute("SELECT user_id FROM users WHERE email = %s", (email,))
            if cursor.fetchone():
                flash("An account with this email already exists. Please log in.", "warning")
                return redirect(url_for("register"))

            password_hash = generate_password_hash(password)
            cursor.execute(
                """
                INSERT INTO users (full_name, email, password_hash, monthly_income)
                VALUES (%s, %s, %s, %s)
                """,
                (full_name, email, password_hash, monthly_income),
            )
            conn.commit()
            flash("Registration successful! Please log in with your credentials.", "success")
            return redirect(url_for("login"))
        except mysql.connector.Error as err:
            if conn is not None and conn.is_connected():
                conn.rollback()
            app.logger.error("Database error during registration: %s", err)
            flash(f"Database error during registration: {err.msg}", "danger")
            return redirect(url_for("register"))
        finally:
            close_db(cursor, conn)

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate a user and initialize their session."""
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both your email and password.", "danger")
            return redirect(url_for("login"))

        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute(
                """
                SELECT user_id, full_name, password_hash, monthly_income
                FROM users
                WHERE email = %s
                """,
                (email,),
            )
            user = cursor.fetchone()

            if user and user.get("password_hash") and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["user_id"]
                session["full_name"] = user["full_name"]
                session["monthly_income"] = float(user["monthly_income"] or 0.0)
                return redirect(url_for("dashboard"))

            flash("Invalid email or password. Please try again.", "danger")
            return redirect(url_for("login"))
        except mysql.connector.Error as err:
            app.logger.error("Database error during login: %s", err)
            flash(f"Database error during login: {err.msg}", "danger")
            return redirect(url_for("login"))
        finally:
            close_db(cursor, conn)

    return render_template("login.html")


@app.route("/logout")
def logout():
    """Clear the active session and redirect to the login page."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Overview Dashboard
# ---------------------------------------------------------------------------


def build_transaction_filter_sql(user_id, args, warn_invalid=True):
    """Build parameterized WHERE clause and normalized filter values for transactions."""
    q = args.get("q", "").strip()
    category_filter = args.get("category", "").strip()
    type_filter = args.get("type", "").strip()
    start_date_raw = args.get("start_date", "").strip()
    end_date_raw = args.get("end_date", "").strip()

    if type_filter not in ("Income", "Expense"):
        type_filter = ""

    clauses = ["user_id = %s"]
    params = [user_id]

    if q:
        clauses.append("(description LIKE %s OR category LIKE %s)")
        like_q = f"%{q}%"
        params.extend([like_q, like_q])

    if category_filter:
        clauses.append("category = %s")
        params.append(category_filter)

    if type_filter:
        clauses.append("type = %s")
        params.append(type_filter)

    if start_date_raw:
        try:
            start_dt = parse_iso_date(start_date_raw)
            clauses.append("transaction_date >= %s")
            params.append(start_dt)
        except ValueError:
            start_date_raw = ""
            if warn_invalid:
                flash("Ignored invalid start date filter.", "warning")

    if end_date_raw:
        try:
            end_dt = parse_iso_date(end_date_raw)
            clauses.append("transaction_date <= %s")
            params.append(end_dt)
        except ValueError:
            end_date_raw = ""
            if warn_invalid:
                flash("Ignored invalid end date filter.", "warning")

    return " AND ".join(clauses), tuple(params), {
        "q": q,
        "category_filter": category_filter,
        "type_filter": type_filter,
        "start_date": start_date_raw,
        "end_date": end_date_raw,
    }


def build_user_ai_snapshot(cursor, user_id):
    """Compute unified financial summary, ML forecast, risk, health score, and recommendations."""
    month_year, month_start, month_end, _, days_remaining, month_label = get_month_context()

    today = date.today()
    six_months = [shift_month(today.year, today.month, offset) for offset in range(-5, 1)]
    trend_start = date(six_months[0][0], six_months[0][1], 1)

    profile = get_user_profile(cursor, user_id)

    cursor.execute(
        """
        SELECT transaction_id, type, category, description, amount, transaction_date
        FROM transactions
        WHERE user_id = %s AND transaction_date BETWEEN %s AND %s
        ORDER BY transaction_date DESC, transaction_id DESC
        """,
        (user_id, month_start, month_end),
    )
    month_transactions = cursor.fetchall()

    cursor.execute(
        """
        SELECT transaction_id, type, category, description, amount, transaction_date
        FROM transactions
        WHERE user_id = %s
        ORDER BY transaction_date DESC, transaction_id DESC
        LIMIT 5
        """,
        (user_id,),
    )
    recent_transactions = cursor.fetchall()

    cursor.execute(
        """
        SELECT DATE_FORMAT(transaction_date, '%Y-%m') AS ym,
               SUM(CASE WHEN type = 'Income' THEN amount ELSE 0 END) AS tx_income,
               SUM(CASE WHEN type = 'Expense' THEN amount ELSE 0 END) AS tx_expense
        FROM transactions
        WHERE user_id = %s AND transaction_date >= %s
        GROUP BY ym
        """,
        (user_id, trend_start),
    )
    trend_rows = cursor.fetchall()

    cursor.execute(
        """
        SELECT budget_id, category, monthly_limit
        FROM budgets
        WHERE user_id = %s AND month_year = %s
        ORDER BY monthly_limit DESC
        """,
        (user_id, month_year),
    )
    budget_rows = cursor.fetchall()

    base_profile_income = profile["monthly_income"] + profile["other_income"]
    month_extra_income = sum(
        float(tx["amount"]) for tx in month_transactions if tx["type"] == "Income"
    )
    total_monthly_income = base_profile_income + month_extra_income
    total_monthly_expense = sum(
        float(tx["amount"]) for tx in month_transactions if tx["type"] == "Expense"
    )
    remaining_balance = total_monthly_income - total_monthly_expense
    savings_rate = (
        round((remaining_balance / total_monthly_income) * 100.0, 1)
        if total_monthly_income > 0
        else 0.0
    )

    fixed_commitments = profile["rent"] + profile["emis"] + profile["fixed_bills"]
    paid_bills = sum(
        float(tx["amount"])
        for tx in month_transactions
        if tx["type"] == "Expense"
        and tx["category"] in ("Bills & Utilities", "Housing & Rent", "EMI & Loans")
    )
    active_unpaid_commitments = max(0.0, fixed_commitments - paid_bills)
    safe_to_spend_daily = max(
        0.0, (remaining_balance - active_unpaid_commitments) / days_remaining
    )

    category_totals = {}
    essential_spend = 0.0
    discretionary_spend = 0.0
    for tx in month_transactions:
        if tx["type"] == "Expense":
            cat = tx["category"]
            amt = float(tx["amount"])
            category_totals[cat] = category_totals.get(cat, 0.0) + amt
            if cat in ESSENTIAL_CATEGORIES:
                essential_spend += amt
            else:
                discretionary_spend += amt

    sorted_categories = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
    doughnut_labels = [item[0] for item in sorted_categories]
    doughnut_values = [round(item[1], 2) for item in sorted_categories]
    doughnut_breakdown = [
        {
            "category": cat,
            "amount": round(amt, 2),
            "pct": round((amt / total_monthly_expense) * 100.0, 1)
            if total_monthly_expense > 0
            else 0.0,
        }
        for cat, amt in sorted_categories
    ]

    trend_map = {row["ym"]: row for row in trend_rows}
    trend_labels = []
    trend_income = []
    trend_expense = []
    for y, m in six_months:
        ym = f"{y:04d}-{m:02d}"
        trend_labels.append(date(y, m, 1).strftime("%b %Y"))
        row = trend_map.get(ym, {})
        tx_inc = float(row.get("tx_income") or 0.0)
        tx_exp = float(row.get("tx_expense") or 0.0)
        trend_income.append(round(base_profile_income + tx_inc, 2))
        trend_expense.append(round(tx_exp, 2))

    # Trailing 3 months & previous month expenses for ML regressor/classifier
    prev_3_yms = [f"{y:04d}-{m:02d}" for y, m in six_months[-4:-1]]
    prev_3_vals = [float((trend_map.get(ym) or {}).get("tx_expense") or 0.0) for ym in prev_3_yms]
    prev_month_expense = prev_3_vals[-1] if prev_3_vals else 0.0
    non_zero_prev = [v for v in prev_3_vals if v > 0]
    rolling_3m_avg_expense = (
        round(sum(non_zero_prev) / len(non_zero_prev), 2)
        if non_zero_prev
        else round(total_monthly_expense, 2)
    )

    budget_snapshots = []
    for b in budget_rows:
        limit_amt = float(b["monthly_limit"] or 0.0)
        spent_amt = round(category_totals.get(b["category"], 0.0), 2)
        pct = round((spent_amt / limit_amt) * 100.0, 1) if limit_amt > 0 else 0.0
        if pct >= 100:
            status_class = "danger"
            status_label = "Overspent"
        elif pct >= 80:
            status_class = "warning"
            status_label = "Near Limit"
        else:
            status_class = "success"
            status_label = "On Track"
        budget_snapshots.append(
            {
                "category": b["category"],
                "spent": spent_amt,
                "limit": limit_amt,
                "pct": pct,
                "bar_pct": min(100.0, pct),
                "status_class": status_class,
                "status_label": status_label,
            }
        )
    budget_snapshots.sort(key=lambda item: item["pct"], reverse=True)

    allocation = compute_salary_allocation(profile)
    emergency_target = allocation["emergency_target"]
    emergency_saved = profile["current_savings"]
    emergency_pct = (
        min(100.0, round((emergency_saved / emergency_target) * 100.0, 1))
        if emergency_target > 0
        else 0.0
    )

    forecast_profile = dict(profile)
    forecast_profile["monthly_income"] = profile["monthly_income"] + month_extra_income
    forecast = predict_expense_and_risk(
        forecast_profile,
        prev_month_expense=prev_month_expense if prev_month_expense > 0 else total_monthly_expense,
        rolling_3m_avg_expense=rolling_3m_avg_expense,
        discretionary_spend=discretionary_spend,
        essential_spend=essential_spend,
    )

    health_score = compute_financial_health_score(
        total_monthly_income,
        total_monthly_expense,
        profile,
        emergency_target,
        budget_snapshots,
        forecast["risk_label"],
    )

    recommendations = generate_recommendations(
        profile,
        total_monthly_income,
        total_monthly_expense,
        category_totals,
        budget_snapshots,
        allocation,
        forecast,
    )

    next_y, next_m = shift_month(today.year, today.month, 1)
    predicted_next_label = date(next_y, next_m, 1).strftime("%b %Y")

    return {
        "profile": profile,
        "month_year": month_year,
        "month_label": month_label,
        "days_remaining": days_remaining,
        "total_monthly_income": round(total_monthly_income, 2),
        "total_monthly_expense": round(total_monthly_expense, 2),
        "remaining_balance": round(remaining_balance, 2),
        "savings_rate": savings_rate,
        "fixed_commitments": round(fixed_commitments, 2),
        "active_unpaid_commitments": round(active_unpaid_commitments, 2),
        "safe_to_spend_daily": round(safe_to_spend_daily, 2),
        "doughnut_labels": doughnut_labels,
        "doughnut_values": doughnut_values,
        "doughnut_breakdown": doughnut_breakdown,
        "trend_labels": trend_labels,
        "trend_income": trend_income,
        "trend_expense": trend_expense,
        "last_3_months_labels": trend_labels[-4:-1],
        "last_3_months_expenses": trend_expense[-4:-1],
        "predicted_next_label": predicted_next_label,
        "budgets": budget_snapshots,
        "top_budgets": budget_snapshots[:3],
        "allocation": allocation,
        "emergency_target": emergency_target,
        "emergency_saved": emergency_saved,
        "emergency_pct": emergency_pct,
        "emergency_gap": allocation["emergency_gap"],
        "emergency_months": profile["emergency_months"],
        "uses_fallback_baseline": allocation["uses_fallback_baseline"],
        "recent_transactions": recent_transactions,
        "prev_month_expense": round(prev_month_expense, 2),
        "rolling_3m_avg_expense": round(rolling_3m_avg_expense, 2),
        "essential_spend": round(essential_spend, 2),
        "discretionary_spend": round(discretionary_spend, 2),
        "forecast": forecast,
        "health_score": health_score,
        "recommendations": recommendations,
    }


@app.route("/dashboard")
@login_required
def dashboard():
    """Render the executive financial overview dashboard with Chart.js, Health Score, and AI snapshot."""
    user_id = session["user_id"]
    snapshot = None

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        snapshot = build_user_ai_snapshot(cursor, user_id)
    except mysql.connector.Error as err:
        app.logger.error("Database error loading dashboard: %s", err)
        flash(f"Database error loading dashboard: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    if snapshot is None:
        return redirect(url_for("profile"))

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        page_title="Financial Overview",
        full_name=snapshot["profile"]["full_name"] or session.get("full_name", ""),
        **snapshot,
    )


# ---------------------------------------------------------------------------
# Transactions Module (CRUD + Filters + CSV Bulk Import)
# ---------------------------------------------------------------------------


@app.route("/transactions")
@login_required
def transactions():
    """Display searchable, filterable transactions list with edit/delete/CSV tools."""
    user_id = session["user_id"]
    where_sql, params, filters = build_transaction_filter_sql(user_id, request.args, warn_invalid=True)
    tx_rows = []

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            f"""
            SELECT transaction_id, type, category, description, amount, transaction_date
            FROM transactions
            WHERE {where_sql}
            ORDER BY transaction_date DESC, transaction_id DESC
            """,
            params,
        )
        tx_rows = cursor.fetchall()
    except mysql.connector.Error as err:
        app.logger.error("Database error loading transactions: %s", err)
        flash(f"Database error loading transactions: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    filtered_income = sum(float(tx["amount"]) for tx in tx_rows if tx["type"] == "Income")
    filtered_expense = sum(float(tx["amount"]) for tx in tx_rows if tx["type"] == "Expense")

    return render_template(
        "transactions.html",
        active_page="transactions",
        page_title="Transactions",
        transactions=tx_rows,
        filtered_income=filtered_income,
        filtered_expense=filtered_expense,
        q=filters["q"],
        category_filter=filters["category_filter"],
        type_filter=filters["type_filter"],
        start_date=filters["start_date"],
        end_date=filters["end_date"],
    )


@app.route("/add_transaction", methods=["POST"])
@login_required
def add_transaction():
    """Validate and insert a new income or expense transaction for the logged-in user."""
    redirect_to = safe_next_url("dashboard")
    tx_type = request.form.get("type", "").strip()
    category = request.form.get("category", "").strip()
    amount_raw = request.form.get("amount", "").strip()
    description = request.form.get("description", "").strip()
    transaction_date_raw = request.form.get("transaction_date", "").strip()

    if tx_type not in ("Income", "Expense"):
        flash("Please select a valid transaction type (Income or Expense).", "warning")
        return redirect(redirect_to)

    if not category or len(category) > 50:
        flash("Please select a valid category.", "warning")
        return redirect(redirect_to)

    if not description or len(description) > 255:
        flash("Please enter a description (max 255 characters).", "warning")
        return redirect(redirect_to)

    try:
        amount = parse_positive_float(amount_raw)
    except ValueError:
        flash("Please enter a valid amount greater than zero.", "warning")
        return redirect(redirect_to)

    try:
        tx_date = parse_iso_date(transaction_date_raw)
    except ValueError:
        flash("Please enter a valid transaction date.", "warning")
        return redirect(redirect_to)

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            INSERT INTO transactions (user_id, type, category, description, amount, transaction_date)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (session["user_id"], tx_type, category, description, amount, tx_date),
        )
        conn.commit()
        flash("Transaction added successfully!", "success")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error adding transaction: %s", err)
        flash(f"Database error adding transaction: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(redirect_to)


@app.route("/edit_transaction/<int:tx_id>", methods=["POST"])
@login_required
def edit_transaction(tx_id):
    """Update an existing transaction owned by the logged-in user."""
    tx_type = request.form.get("type", "").strip()
    category = request.form.get("category", "").strip()
    amount_raw = request.form.get("amount", "").strip()
    description = request.form.get("description", "").strip()
    transaction_date_raw = request.form.get("transaction_date", "").strip()

    if tx_type not in ("Income", "Expense"):
        flash("Please select a valid transaction type.", "warning")
        return redirect(url_for("transactions"))

    if not category or len(category) > 50 or not description or len(description) > 255:
        flash("Please provide a valid category and description.", "warning")
        return redirect(url_for("transactions"))

    try:
        amount = parse_positive_float(amount_raw)
        tx_date = parse_iso_date(transaction_date_raw)
    except ValueError:
        flash("Please enter a valid positive amount and date.", "warning")
        return redirect(url_for("transactions"))

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            UPDATE transactions
            SET type = %s, category = %s, description = %s, amount = %s, transaction_date = %s
            WHERE transaction_id = %s AND user_id = %s
            """,
            (tx_type, category, description, amount, tx_date, tx_id, session["user_id"]),
        )
        if cursor.rowcount > 0:
            conn.commit()
            flash("Transaction updated.", "success")
        else:
            flash("Transaction not found or unauthorized.", "warning")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error updating transaction: %s", err)
        flash(f"Database error updating transaction: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("transactions"))


@app.route("/delete_transaction/<int:tx_id>", methods=["POST"])
@login_required
def delete_transaction(tx_id):
    """Delete a transaction only if it belongs to the currently logged-in user."""
    redirect_to = safe_next_url("transactions")
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "DELETE FROM transactions WHERE transaction_id = %s AND user_id = %s",
            (tx_id, session["user_id"]),
        )
        if cursor.rowcount > 0:
            conn.commit()
            flash("Transaction deleted.", "info")
        else:
            flash("Transaction not found or you do not have permission to delete it.", "warning")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error deleting transaction: %s", err)
        flash(f"Database error deleting transaction: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(redirect_to)


@app.route("/upload_csv", methods=["POST"])
@login_required
def upload_csv():
    """Bulk-import validated transactions from an uploaded CSV file."""
    uploaded = request.files.get("csv_file")
    if not uploaded or not uploaded.filename:
        flash("Please choose a CSV file to upload.", "warning")
        return redirect(url_for("transactions"))

    if not uploaded.filename.lower().endswith(".csv"):
        flash("Only .csv files are supported.", "warning")
        return redirect(url_for("transactions"))

    try:
        content = uploaded.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        flash("Could not decode CSV file. Please save it as UTF-8.", "danger")
        return redirect(url_for("transactions"))

    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        flash("The uploaded CSV file is empty or missing headers.", "warning")
        return redirect(url_for("transactions"))

    normalized_fields = {name.strip().lower() for name in reader.fieldnames if name}
    required_cols = {"date", "type", "category", "description", "amount"}
    if not required_cols.issubset(normalized_fields):
        flash(
            "CSV must include columns: date, type, category, description, amount.",
            "danger",
        )
        return redirect(url_for("transactions"))

    category_lookup = {c.lower(): c for c in CATEGORIES}
    valid_rows = []
    skipped_count = 0
    auto_categorized_count = 0

    for raw_row in reader:
        row = {
            (k.strip().lower() if k else ""): (v.strip() if v else "")
            for k, v in raw_row.items()
        }
        tx_type_raw = row.get("type", "").lower()
        if tx_type_raw == "income":
            tx_type = "Income"
        elif tx_type_raw == "expense":
            tx_type = "Expense"
        else:
            skipped_count += 1
            continue

        description = row.get("description", "")
        if not description or len(description) > 255:
            skipped_count += 1
            continue

        cat_raw = row.get("category", "")
        if not cat_raw:
            category = predict_category(description)["category"]
            auto_categorized_count += 1
        else:
            category = category_lookup.get(cat_raw.lower(), cat_raw)

        if not category or len(category) > 50:
            skipped_count += 1
            continue

        try:
            tx_date = parse_iso_date(row.get("date", ""))
            amount = parse_positive_float(row.get("amount", ""))
        except ValueError:
            skipped_count += 1
            continue

        valid_rows.append(
            (session["user_id"], tx_type, category, description, amount, tx_date)
        )

    if not valid_rows:
        flash(
            f"No valid rows found to import ({skipped_count} row(s) skipped).",
            "warning",
        )
        return redirect(url_for("transactions"))

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.executemany(
            """
            INSERT INTO transactions (user_id, type, category, description, amount, transaction_date)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            valid_rows,
        )
        conn.commit()
        flash(
            f"CSV import complete: {len(valid_rows)} imported "
            f"({auto_categorized_count} auto-categorized by AI), {skipped_count} skipped.",
            "success" if skipped_count == 0 else "info",
        )
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error during CSV import: %s", err)
        flash(f"Database error importing CSV: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("transactions"))


@app.route("/download_sample_csv")
@login_required
def download_sample_csv():
    """Download a formatted sample CSV template for bulk transaction uploads."""
    today = date.today().isoformat()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["date", "type", "category", "description", "amount"])
    writer.writerow([today, "Expense", "Food & Dining", "Weekly Supermarket Run", "2450.00"])
    writer.writerow([today, "Expense", "Transportation", "Metro & Fuel Top-up", "1200.00"])
    writer.writerow([today, "Income", "Salary / Freelance", "UI Design Consulting", "15000.00"])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=smartspend_sample_transactions.csv"
        },
    )


# ---------------------------------------------------------------------------
# Financial Profile
# ---------------------------------------------------------------------------


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """View and update the user's financial profile and fixed commitments."""
    user_id = session["user_id"]

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        if not full_name or len(full_name) > 100:
            flash("Please provide a valid full name (max 100 characters).", "warning")
            return redirect(url_for("profile"))

        try:
            monthly_income = parse_non_negative_float(request.form.get("monthly_income"))
            other_income = parse_non_negative_float(request.form.get("other_income"))
            rent = parse_non_negative_float(request.form.get("rent"))
            emis = parse_non_negative_float(request.form.get("emis"))
            fixed_bills = parse_non_negative_float(request.form.get("fixed_bills"))
            current_savings = parse_non_negative_float(request.form.get("current_savings"))
            dependants = int(request.form.get("dependants", "0") or 0)
            emergency_months = int(request.form.get("emergency_months", "6") or 6)
            if dependants < 0 or emergency_months not in (3, 6, 9, 12):
                raise ValueError("Invalid dependants or emergency months.")
        except ValueError:
            flash("Please enter valid non-negative numbers for all financial fields.", "warning")
            return redirect(url_for("profile"))

        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                UPDATE users
                SET full_name = %s,
                    monthly_income = %s,
                    other_income = %s,
                    rent = %s,
                    emis = %s,
                    fixed_bills = %s,
                    dependants = %s,
                    current_savings = %s,
                    emergency_months = %s
                WHERE user_id = %s
                """,
                (
                    full_name,
                    monthly_income,
                    other_income,
                    rent,
                    emis,
                    fixed_bills,
                    dependants,
                    current_savings,
                    emergency_months,
                    user_id,
                ),
            )
            conn.commit()
            session["full_name"] = full_name
            session["monthly_income"] = monthly_income
            flash("Financial profile updated successfully!", "success")
        except mysql.connector.Error as err:
            if conn is not None and conn.is_connected():
                conn.rollback()
            app.logger.error("Database error updating profile: %s", err)
            flash(f"Database error updating profile: {err.msg}", "danger")
        finally:
            close_db(cursor, conn)

        return redirect(url_for("profile"))

    conn = None
    cursor = None
    user_profile = normalize_user_profile({})
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        user_profile = get_user_profile(cursor, user_id)
    except mysql.connector.Error as err:
        app.logger.error("Database error loading profile: %s", err)
        flash(f"Database error loading profile: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    total_income = user_profile["monthly_income"] + user_profile["other_income"]
    fixed_commitments = user_profile["rent"] + user_profile["emis"] + user_profile["fixed_bills"]
    disposable_income = total_income - fixed_commitments
    allocation = compute_salary_allocation(user_profile)

    return render_template(
        "profile.html",
        active_page="profile",
        page_title="Financial Profile",
        profile=user_profile,
        total_income=total_income,
        fixed_commitments=fixed_commitments,
        disposable_income=disposable_income,
        allocation=allocation,
    )


# ---------------------------------------------------------------------------
# Salary Allocation Planner & Category Budgets
# ---------------------------------------------------------------------------


@app.route("/planner")
@login_required
def planner():
    """Render the personalized salary allocation planner and monthly budgets."""
    user_id = session["user_id"]
    selected_month = request.args.get("month", "").strip()
    month_year, month_start, month_end, _, _, month_label = get_month_context(selected_month)

    user_profile = normalize_user_profile({})
    month_transactions = []
    budget_rows = []
    goal_rows = []

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        user_profile = get_user_profile(cursor, user_id)

        cursor.execute(
            """
            SELECT type, category, amount
            FROM transactions
            WHERE user_id = %s AND transaction_date BETWEEN %s AND %s
            """,
            (user_id, month_start, month_end),
        )
        month_transactions = cursor.fetchall()

        cursor.execute(
            """
            SELECT budget_id, category, monthly_limit, month_year
            FROM budgets
            WHERE user_id = %s AND month_year = %s
            ORDER BY category ASC
            """,
            (user_id, month_year),
        )
        budget_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT goal_id, goal_name, target_amount, saved_amount, deadline, status
            FROM goals
            WHERE user_id = %s
            """,
            (user_id,),
        )
        goal_rows = cursor.fetchall()
    except mysql.connector.Error as err:
        app.logger.error("Database error loading planner: %s", err)
        flash(f"Database error loading planner: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    enriched_goals = [enrich_goal(g) for g in goal_rows]
    allocation = compute_salary_allocation(user_profile, enriched_goals)

    spent_by_category = {}
    actual_extra_income = 0.0
    actual_essentials = 0.0
    actual_wants = 0.0
    actual_total_expense = 0.0

    for tx in month_transactions:
        amt = float(tx["amount"])
        if tx["type"] == "Income":
            actual_extra_income += amt
        else:
            actual_total_expense += amt
            cat = tx["category"]
            spent_by_category[cat] = spent_by_category.get(cat, 0.0) + amt
            if cat in ESSENTIAL_CATEGORIES:
                actual_essentials += amt
            elif cat in WANTS_CATEGORIES:
                actual_wants += amt
            else:
                actual_wants += amt

    actual_total_income = allocation["profile_income"] + actual_extra_income
    actual_surplus = max(0.0, actual_total_income - actual_total_expense)
    if allocation["recommended_emergency"] + allocation["recommended_goals"] > 0:
        emerg_share = allocation["recommended_emergency"] / (
            allocation["recommended_emergency"] + allocation["recommended_goals"]
        )
    else:
        emerg_share = 0.4 if allocation["emergency_gap"] > 0 else 0.0

    actual_emergency_capacity = round(actual_surplus * emerg_share, 2)
    actual_goals_capacity = round(actual_surplus - actual_emergency_capacity, 2)

    recommended_series = [
        allocation["recommended_essentials"],
        allocation["recommended_emergency"],
        allocation["recommended_goals"],
        allocation["recommended_wants"],
    ]
    actual_series = [
        round(actual_essentials, 2),
        actual_emergency_capacity,
        actual_goals_capacity,
        round(actual_wants, 2),
    ]

    budgets = []
    total_budgeted = 0.0
    total_budget_spent = 0.0
    for row in budget_rows:
        limit_amt = float(row["monthly_limit"] or 0.0)
        spent_amt = round(spent_by_category.get(row["category"], 0.0), 2)
        total_budgeted += limit_amt
        total_budget_spent += spent_amt
        pct = round((spent_amt / limit_amt) * 100.0, 1) if limit_amt > 0 else 0.0
        if pct >= 100:
            status_class = "danger"
            status_label = "Overspent"
        elif pct >= 80:
            status_class = "warning"
            status_label = "Warning"
        else:
            status_class = "success"
            status_label = "Healthy"

        budgets.append(
            {
                "budget_id": row["budget_id"],
                "category": row["category"],
                "monthly_limit": limit_amt,
                "spent": spent_amt,
                "remaining": round(limit_amt - spent_amt, 2),
                "pct": pct,
                "bar_pct": min(100.0, pct),
                "status_class": status_class,
                "status_label": status_label,
            }
        )

    return render_template(
        "planner.html",
        active_page="planner",
        page_title="Planner & Budgets",
        profile=user_profile,
        allocation=allocation,
        selected_month=month_year,
        month_label=month_label,
        recommended_series=recommended_series,
        actual_series=actual_series,
        actual_essentials=actual_essentials,
        actual_wants=actual_wants,
        actual_surplus=actual_surplus,
        budgets=budgets,
        total_budgeted=total_budgeted,
        total_budget_spent=total_budget_spent,
    )


@app.route("/budgets/save", methods=["POST"])
@login_required
def save_budget():
    """Create or update a category monthly budget limit for a selected YYYY-MM."""
    category = request.form.get("category", "").strip()
    month_year_raw = request.form.get("month_year", "").strip()
    limit_raw = request.form.get("monthly_limit", "").strip()

    month_year, _, _, _, _, _ = get_month_context(month_year_raw)

    if not category or len(category) > 50:
        flash("Please select a valid category.", "warning")
        return redirect(url_for("planner", month=month_year))

    try:
        monthly_limit = parse_positive_float(limit_raw)
    except ValueError:
        flash("Monthly budget limit must be greater than zero.", "warning")
        return redirect(url_for("planner", month=month_year))

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            INSERT INTO budgets (user_id, category, monthly_limit, month_year)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE monthly_limit = VALUES(monthly_limit)
            """,
            (session["user_id"], category, monthly_limit, month_year),
        )
        conn.commit()
        flash(f"Budget saved for {category} ({month_year}).", "success")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error saving budget: %s", err)
        flash(f"Database error saving budget: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("planner", month=month_year))


@app.route("/budgets/delete/<int:budget_id>", methods=["POST"])
@login_required
def delete_budget(budget_id):
    """Delete a category budget owned by the logged-in user."""
    month_year = request.form.get("month_year", "").strip()
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "DELETE FROM budgets WHERE budget_id = %s AND user_id = %s",
            (budget_id, session["user_id"]),
        )
        if cursor.rowcount > 0:
            conn.commit()
            flash("Budget removed.", "info")
        else:
            flash("Budget not found or unauthorized.", "warning")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error deleting budget: %s", err)
        flash(f"Database error deleting budget: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("planner", month=month_year) if month_year else url_for("planner"))


# ---------------------------------------------------------------------------
# Goals & Emergency Fund
# ---------------------------------------------------------------------------


@app.route("/goals")
@login_required
def goals():
    """Render the Emergency Fund tracker and Savings Goals CRUD page."""
    user_id = session["user_id"]
    user_profile = normalize_user_profile({})
    goal_rows = []

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        user_profile = get_user_profile(cursor, user_id)
        cursor.execute(
            """
            SELECT goal_id, goal_name, target_amount, saved_amount, deadline, status, is_emergency
            FROM goals
            WHERE user_id = %s
            ORDER BY status ASC, deadline ASC, goal_id DESC
            """,
            (user_id,),
        )
        goal_rows = cursor.fetchall()
    except mysql.connector.Error as err:
        app.logger.error("Database error loading goals: %s", err)
        flash(f"Database error loading goals: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    enriched_goals = [enrich_goal(g) for g in goal_rows if not g.get("is_emergency")]
    allocation = compute_salary_allocation(user_profile, enriched_goals)
    emergency_target = allocation["emergency_target"]
    emergency_saved = user_profile["current_savings"]
    emergency_pct = (
        min(100.0, round((emergency_saved / emergency_target) * 100.0, 1))
        if emergency_target > 0
        else 0.0
    )

    return render_template(
        "goals.html",
        active_page="goals",
        page_title="Goals & Emergency Fund",
        profile=user_profile,
        allocation=allocation,
        emergency_target=emergency_target,
        emergency_saved=emergency_saved,
        emergency_pct=emergency_pct,
        emergency_gap=allocation["emergency_gap"],
        goals=enriched_goals,
    )


@app.route("/emergency_fund/update", methods=["POST"])
@login_required
def update_emergency_fund():
    """Add a quick contribution or set the user's current emergency savings balance."""
    action = request.form.get("action", "add").strip()
    amount_raw = request.form.get("amount", "").strip()

    try:
        if action == "set":
            amount = parse_non_negative_float(amount_raw)
        else:
            amount = parse_positive_float(amount_raw)
    except ValueError:
        flash("Please enter a valid emergency fund amount.", "warning")
        return redirect(url_for("goals"))

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        if action == "set":
            cursor.execute(
                "UPDATE users SET current_savings = %s WHERE user_id = %s",
                (amount, session["user_id"]),
            )
            flash("Emergency fund balance updated.", "success")
        else:
            cursor.execute(
                "UPDATE users SET current_savings = COALESCE(current_savings, 0) + %s WHERE user_id = %s",
                (amount, session["user_id"]),
            )
            flash(f"Added {format_inr(amount)} to your Emergency Fund!", "success")
        conn.commit()
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error updating emergency fund: %s", err)
        flash(f"Database error updating emergency fund: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("goals"))


@app.route("/goals/add", methods=["POST"])
@login_required
def add_goal():
    """Create a new savings goal."""
    goal_name = request.form.get("goal_name", "").strip()
    target_raw = request.form.get("target_amount", "").strip()
    saved_raw = request.form.get("saved_amount", "0").strip()
    deadline_raw = request.form.get("deadline", "").strip()

    if not goal_name or len(goal_name) > 100:
        flash("Please enter a valid goal name (max 100 characters).", "warning")
        return redirect(url_for("goals"))

    try:
        target_amount = parse_positive_float(target_raw)
        saved_amount = parse_non_negative_float(saved_raw, 0.0)
        deadline = parse_iso_date(deadline_raw)
    except ValueError:
        flash("Please enter valid target/saved amounts and a valid deadline date.", "warning")
        return redirect(url_for("goals"))

    status = "Completed" if saved_amount >= target_amount else "In Progress"

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            INSERT INTO goals (user_id, goal_name, target_amount, saved_amount, deadline, status, is_emergency)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (session["user_id"], goal_name, target_amount, saved_amount, deadline, status, False),
        )
        conn.commit()
        flash("Savings goal created!", "success")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error adding goal: %s", err)
        flash(f"Database error adding goal: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("goals"))


@app.route("/contribute_goal/<int:goal_id>", methods=["POST"])
@login_required
def contribute_goal(goal_id):
    """Add an incremental contribution to a savings goal and auto-update status."""
    amount_raw = request.form.get("contribution_amount", "").strip()
    try:
        contribution = parse_positive_float(amount_raw)
    except ValueError:
        flash("Contribution amount must be greater than zero.", "warning")
        return redirect(url_for("goals"))

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT goal_name, target_amount, saved_amount FROM goals WHERE goal_id = %s AND user_id = %s",
            (goal_id, session["user_id"]),
        )
        goal = cursor.fetchone()
        if not goal:
            flash("Goal not found or unauthorized.", "warning")
            return redirect(url_for("goals"))

        new_saved = round(float(goal["saved_amount"] or 0.0) + contribution, 2)
        target = float(goal["target_amount"] or 0.0)
        new_status = "Completed" if new_saved >= target else "In Progress"

        cursor.execute(
            "UPDATE goals SET saved_amount = %s, status = %s WHERE goal_id = %s AND user_id = %s",
            (new_saved, new_status, goal_id, session["user_id"]),
        )
        conn.commit()
        if new_status == "Completed":
            flash(f"Congratulations! '{goal['goal_name']}' is now Completed!", "success")
        else:
            flash(f"Added {format_inr(contribution)} to '{goal['goal_name']}'.", "success")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error contributing to goal: %s", err)
        flash(f"Database error updating goal: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("goals"))


@app.route("/goals/edit/<int:goal_id>", methods=["POST"])
@login_required
def edit_goal(goal_id):
    """Edit an existing savings goal owned by the logged-in user."""
    goal_name = request.form.get("goal_name", "").strip()
    target_raw = request.form.get("target_amount", "").strip()
    saved_raw = request.form.get("saved_amount", "0").strip()
    deadline_raw = request.form.get("deadline", "").strip()

    if not goal_name or len(goal_name) > 100:
        flash("Please provide a valid goal name.", "warning")
        return redirect(url_for("goals"))

    try:
        target_amount = parse_positive_float(target_raw)
        saved_amount = parse_non_negative_float(saved_raw, 0.0)
        deadline = parse_iso_date(deadline_raw)
    except ValueError:
        flash("Please enter valid goal amounts and deadline date.", "warning")
        return redirect(url_for("goals"))

    status = "Completed" if saved_amount >= target_amount else "In Progress"

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            UPDATE goals
            SET goal_name = %s, target_amount = %s, saved_amount = %s, deadline = %s, status = %s
            WHERE goal_id = %s AND user_id = %s
            """,
            (goal_name, target_amount, saved_amount, deadline, status, goal_id, session["user_id"]),
        )
        if cursor.rowcount > 0:
            conn.commit()
            flash("Savings goal updated.", "success")
        else:
            flash("Goal not found or unauthorized.", "warning")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error editing goal: %s", err)
        flash(f"Database error editing goal: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("goals"))


@app.route("/goals/delete/<int:goal_id>", methods=["POST"])
@login_required
def delete_goal(goal_id):
    """Delete a savings goal owned by the logged-in user."""
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "DELETE FROM goals WHERE goal_id = %s AND user_id = %s",
            (goal_id, session["user_id"]),
        )
        if cursor.rowcount > 0:
            conn.commit()
            flash("Goal deleted.", "info")
        else:
            flash("Goal not found or unauthorized.", "warning")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error deleting goal: %s", err)
        flash(f"Database error deleting goal: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    return redirect(url_for("goals"))


# ---------------------------------------------------------------------------
# AI/ML Forecast, Simulator, NLP API & Report Exports
# ---------------------------------------------------------------------------


@app.route("/api/predict_category", methods=["POST"])
@login_required
def api_predict_category():
    """Predict transaction category from description text using the trained NLP pipeline."""
    payload = request.get_json(silent=True) or {}
    description = str(payload.get("description", "")).strip()
    if len(description) < 2:
        return jsonify({"category": "Other", "confidence": 0.0})
    return jsonify(predict_category(description))


@app.route("/api/simulate_risk", methods=["POST"])
@login_required
def api_simulate_risk():
    """Evaluate simulated shortfall risk using the trained Random Forest classifier."""
    payload = request.get_json(silent=True) or {}
    try:
        discretionary_delta = float(payload.get("discretionary_delta", 0.0))
        income_delta = float(payload.get("income_delta", 0.0))
        one_time_purchase = max(0.0, float(payload.get("one_time_purchase", 0.0)))
        new_emi = max(0.0, float(payload.get("new_emi", 0.0)))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid simulation parameters."}), 400

    conn = None
    cursor = None
    snapshot = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        snapshot = build_user_ai_snapshot(cursor, session["user_id"])
    except mysql.connector.Error as err:
        app.logger.error("Database error in simulate_risk: %s", err)
        return jsonify({"error": err.msg}), 500
    finally:
        close_db(cursor, conn)

    sim_profile = dict(snapshot["profile"])
    sim_profile["monthly_income"] = max(
        0.0,
        snapshot["total_monthly_income"] - sim_profile["other_income"] + income_delta,
    )
    sim_profile["emis"] = max(0.0, sim_profile["emis"] + new_emi)
    sim_profile["current_savings"] = max(0.0, sim_profile["current_savings"] - one_time_purchase)

    sim_discretionary = max(0.0, snapshot["discretionary_spend"] + discretionary_delta)
    sim_essential = max(0.0, snapshot["essential_spend"] + new_emi)
    base_prev = snapshot["prev_month_expense"] or snapshot["total_monthly_expense"]
    base_roll = snapshot["rolling_3m_avg_expense"] or snapshot["total_monthly_expense"]

    result = predict_expense_and_risk(
        sim_profile,
        prev_month_expense=max(0.0, base_prev + discretionary_delta + new_emi),
        rolling_3m_avg_expense=max(0.0, base_roll + discretionary_delta + new_emi),
        discretionary_spend=sim_discretionary,
        essential_spend=sim_essential,
    )
    return jsonify(result)


@app.route("/forecast")
@login_required
def forecast():
    """Render AI Expense Forecast, Shortfall Risk, Recommendations, and Model Metrics."""
    user_id = session["user_id"]
    snapshot = None

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        snapshot = build_user_ai_snapshot(cursor, user_id)
    except mysql.connector.Error as err:
        app.logger.error("Database error loading forecast: %s", err)
        flash(f"Database error loading AI forecast: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    if snapshot is None:
        return redirect(url_for("dashboard"))

    profile = snapshot["profile"]
    total_income = snapshot["total_monthly_income"]
    fixed_commitments = snapshot["fixed_commitments"]
    commit_pct = round((fixed_commitments / total_income) * 100.0, 1) if total_income > 0 else 0.0
    runway_months = (
        round(profile["current_savings"] / max(snapshot["essential_spend"], fixed_commitments, 5000.0), 1)
    )

    chart_labels = (
        snapshot["last_3_months_labels"]
        + [snapshot["month_label"], snapshot["predicted_next_label"] + " (AI)"]
    )
    chart_actuals = snapshot["last_3_months_expenses"] + [snapshot["total_monthly_expense"], None]
    chart_predicted = [None] * len(snapshot["last_3_months_labels"]) + [
        snapshot["total_monthly_expense"],
        snapshot["forecast"]["predicted_expense"],
    ]

    return render_template(
        "forecast.html",
        active_page="forecast",
        page_title="AI Expense Forecast & Risk",
        commit_pct=commit_pct,
        runway_months=runway_months,
        chart_labels=chart_labels,
        chart_actuals=chart_actuals,
        chart_predicted=chart_predicted,
        model_metrics=get_model_metrics(),
        **snapshot,
    )


@app.route("/simulator")
@login_required
def simulator():
    """Render the real-time interactive What-If Financial Simulator."""
    user_id = session["user_id"]
    snapshot = None
    active_goals = []

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        snapshot = build_user_ai_snapshot(cursor, user_id)
        cursor.execute(
            """
            SELECT goal_id, goal_name, target_amount, saved_amount, deadline, status
            FROM goals
            WHERE user_id = %s AND status = 'In Progress' AND COALESCE(is_emergency, 0) = 0
            ORDER BY deadline ASC
            """,
            (user_id,),
        )
        active_goals = [enrich_goal(g) for g in cursor.fetchall()]
    except mysql.connector.Error as err:
        app.logger.error("Database error loading simulator: %s", err)
        flash(f"Database error loading simulator: {err.msg}", "danger")
    finally:
        close_db(cursor, conn)

    if snapshot is None:
        return redirect(url_for("dashboard"))

    return render_template(
        "simulator.html",
        active_page="simulator",
        page_title="What-If Simulator",
        active_goals=active_goals,
        **snapshot,
    )


@app.route("/export/csv")
@login_required
def export_csv():
    """Export filtered user transactions as a CSV file."""
    where_sql, params, _ = build_transaction_filter_sql(session["user_id"], request.args, warn_invalid=False)
    rows = []

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            f"""
            SELECT transaction_date, type, category, description, amount
            FROM transactions
            WHERE {where_sql}
            ORDER BY transaction_date DESC, transaction_id DESC
            """,
            params,
        )
        rows = cursor.fetchall()
    except mysql.connector.Error as err:
        app.logger.error("Database error exporting CSV: %s", err)
        flash(f"Database error exporting CSV: {err.msg}", "danger")
        return redirect(url_for("transactions"))
    finally:
        close_db(cursor, conn)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Type", "Category", "Description", "Amount"])
    for r in rows:
        writer.writerow(
            [
                str(r["transaction_date"]),
                r["type"],
                r["category"],
                r["description"],
                f"{float(r['amount']):.2f}",
            ]
        )

    filename = f"smartspend_transactions_{date.today().strftime('%Y%m%d')}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/export/pdf")
@login_required
def export_pdf():
    """Generate and download a monthly Financial Summary PDF report."""
    conn = None
    cursor = None
    snapshot = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        snapshot = build_user_ai_snapshot(cursor, session["user_id"])
    except mysql.connector.Error as err:
        app.logger.error("Database error generating PDF: %s", err)
        flash(f"Database error generating PDF report: {err.msg}", "danger")
        return redirect(url_for("dashboard"))
    finally:
        close_db(cursor, conn)

    report_payload = {
        "full_name": snapshot["profile"]["full_name"] or session.get("full_name", "User"),
        "email": snapshot["profile"]["email"],
        "month_label": snapshot["month_label"],
        "total_income": snapshot["total_monthly_income"],
        "total_expense": snapshot["total_monthly_expense"],
        "net_balance": snapshot["remaining_balance"],
        "savings_rate": snapshot["savings_rate"],
        "emergency_saved": snapshot["emergency_saved"],
        "emergency_target": snapshot["emergency_target"],
        "category_breakdown": snapshot["doughnut_breakdown"],
        "budgets": snapshot["budgets"],
        "health_score": snapshot["health_score"],
        "forecast": snapshot["forecast"],
        "recommendations": snapshot["recommendations"],
    }
    pdf_bytes = build_financial_summary_pdf(report_payload)
    filename = f"SmartSpend_Report_{snapshot['month_year']}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


if __name__ == "__main__":
    app.run(debug=True)
