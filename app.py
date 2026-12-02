import os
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
    """Render the protected user dashboard."""
    return render_template(
        "dashboard.html",
        full_name=session.get("full_name", ""),
        monthly_income=session.get("monthly_income", 0.0),
    )


@app.route("/logout")
def logout():
    """Clear the active session and redirect to the login page."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
