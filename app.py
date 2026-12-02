import os
from datetime import date, datetime
from functools import wraps

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db_connection

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "").strip() or "smartspend_secret_2026"
app.config["SESSION_COOKIE_SECURE"] = False


def login_required(view_func):
    """Redirect unauthenticated requests to the login page."""

    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access your dashboard.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped_view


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
            monthly_income = float(monthly_income_raw)
            if monthly_income < 0:
                raise ValueError("Monthly income cannot be negative.")
        except ValueError:
            flash("Please enter a valid non-negative monthly income.", "warning")
            return redirect(url_for("register"))

        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute("SELECT user_id FROM users WHERE email = %s", (email,))
            existing_user = cursor.fetchone()
            if existing_user:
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
            if cursor is not None:
                cursor.close()
            if conn is not None and conn.is_connected():
                conn.close()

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
            if cursor is not None:
                cursor.close()
            if conn is not None and conn.is_connected():
                conn.close()

    return render_template("login.html")


@app.route("/dashboard")
@login_required
def dashboard():
    """Render the protected user dashboard with summary metrics and transactions."""
    user_id = session["user_id"]
    base_income = float(session.get("monthly_income", 0.0))
    tx_type_filter = request.args.get("type", "").strip()
    if tx_type_filter not in ("Income", "Expense"):
        tx_type_filter = ""

    all_transactions = []
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT transaction_id, user_id, type, category, description, amount, transaction_date
            FROM transactions
            WHERE user_id = %s
            ORDER BY transaction_date DESC, transaction_id DESC
            """,
            (user_id,),
        )
        all_transactions = cursor.fetchall()
    except mysql.connector.Error as err:
        app.logger.error("Database error loading dashboard: %s", err)
        flash(f"Database error loading transactions: {err.msg}", "danger")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()

    additional_income = sum(
        float(tx["amount"]) for tx in all_transactions if tx["type"] == "Income"
    )
    total_expense = sum(
        float(tx["amount"]) for tx in all_transactions if tx["type"] == "Expense"
    )
    total_income = base_income + additional_income
    net_balance = total_income - total_expense

    filtered_transactions = (
        [tx for tx in all_transactions if tx["type"] == tx_type_filter]
        if tx_type_filter
        else all_transactions
    )

    return render_template(
        "dashboard.html",
        full_name=session.get("full_name", ""),
        monthly_income=base_income,
        additional_income=additional_income,
        total_income=total_income,
        total_expense=total_expense,
        net_balance=net_balance,
        transactions=filtered_transactions,
        today=date.today().isoformat(),
        active_filter=tx_type_filter,
    )


@app.route("/add_transaction", methods=["POST"])
@login_required
def add_transaction():
    """Validate and insert a new income or expense transaction for the logged-in user."""
    tx_type = request.form.get("type", "").strip()
    category = request.form.get("category", "").strip()
    amount_raw = request.form.get("amount", "").strip()
    description = request.form.get("description", "").strip()
    transaction_date_raw = request.form.get("transaction_date", "").strip()

    if tx_type not in ("Income", "Expense"):
        flash("Please select a valid transaction type (Income or Expense).", "warning")
        return redirect(url_for("dashboard"))

    if not category or len(category) > 50:
        flash("Please select a valid category.", "warning")
        return redirect(url_for("dashboard"))

    if not description or len(description) > 255:
        flash("Please enter a description (max 255 characters).", "warning")
        return redirect(url_for("dashboard"))

    try:
        amount = float(amount_raw)
        if amount <= 0:
            raise ValueError("Amount must be positive.")
    except ValueError:
        flash("Please enter a valid amount greater than zero.", "warning")
        return redirect(url_for("dashboard"))

    try:
        transaction_date = datetime.strptime(transaction_date_raw, "%Y-%m-%d").date()
    except ValueError:
        flash("Please enter a valid transaction date.", "warning")
        return redirect(url_for("dashboard"))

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
            (session["user_id"], tx_type, category, description, amount, transaction_date),
        )
        conn.commit()
        flash("Transaction added successfully!", "success")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        app.logger.error("Database error adding transaction: %s", err)
        flash(f"Database error adding transaction: {err.msg}", "danger")
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()

    return redirect(url_for("dashboard"))


@app.route("/delete_transaction/<int:tx_id>", methods=["POST"])
@login_required
def delete_transaction(tx_id):
    """Delete a transaction only if it belongs to the currently logged-in user."""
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
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()

    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    """Clear the active session and redirect to the login page."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
