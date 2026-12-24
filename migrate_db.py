"""Idempotent database migration script for SmartSpend AI."""

import mysql.connector

from db import get_db_connection

USER_PROFILE_COLUMNS = [
    ("other_income", "DECIMAL(10,2) DEFAULT 0.00"),
    ("rent", "DECIMAL(10,2) DEFAULT 0.00"),
    ("emis", "DECIMAL(10,2) DEFAULT 0.00"),
    ("fixed_bills", "DECIMAL(10,2) DEFAULT 0.00"),
    ("dependants", "INT DEFAULT 0"),
    ("current_savings", "DECIMAL(10,2) DEFAULT 0.00"),
    ("emergency_months", "INT DEFAULT 6"),
]

GOAL_EXTRA_COLUMNS = [
    ("is_emergency", "BOOLEAN DEFAULT FALSE"),
]


def get_existing_columns(cursor, table_name):
    """Return a set of column names currently present on the given table."""
    cursor.execute(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
        """,
        (table_name,),
    )
    return {row["COLUMN_NAME"] for row in cursor.fetchall()}


def add_missing_columns(cursor, table_name, column_specs):
    """Add columns from column_specs to table_name if they do not exist."""
    existing = get_existing_columns(cursor, table_name)
    added = []
    for col_name, col_def in column_specs:
        if col_name not in existing:
            cursor.execute(f"ALTER TABLE `{table_name}` ADD COLUMN `{col_name}` {col_def}")
            added.append(col_name)
    return added


def run_migrations():
    """Apply safe, idempotent schema upgrades without modifying existing data."""
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INT NOT NULL AUTO_INCREMENT,
                full_name VARCHAR(100) NOT NULL,
                email VARCHAR(120) NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                monthly_income DECIMAL(10,2) DEFAULT 0.00,
                other_income DECIMAL(10,2) DEFAULT 0.00,
                rent DECIMAL(10,2) DEFAULT 0.00,
                emis DECIMAL(10,2) DEFAULT 0.00,
                fixed_bills DECIMAL(10,2) DEFAULT 0.00,
                dependants INT DEFAULT 0,
                current_savings DECIMAL(10,2) DEFAULT 0.00,
                emergency_months INT DEFAULT 6,
                created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id),
                UNIQUE KEY email (email)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id INT NOT NULL AUTO_INCREMENT,
                user_id INT NOT NULL,
                type ENUM('Income','Expense') NOT NULL,
                category VARCHAR(50) NOT NULL,
                description VARCHAR(255) NOT NULL,
                amount DECIMAL(10,2) NOT NULL,
                transaction_date DATE NOT NULL,
                created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (transaction_id),
                KEY user_id (user_id),
                CONSTRAINT transactions_ibfk_1 FOREIGN KEY (user_id)
                    REFERENCES users (user_id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS budgets (
                budget_id INT NOT NULL AUTO_INCREMENT,
                user_id INT NOT NULL,
                category VARCHAR(50) NOT NULL,
                monthly_limit DECIMAL(10,2) NOT NULL,
                month_year VARCHAR(7) NOT NULL,
                created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (budget_id),
                UNIQUE KEY unique_user_budget (user_id, category, month_year),
                CONSTRAINT budgets_ibfk_1 FOREIGN KEY (user_id)
                    REFERENCES users (user_id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS goals (
                goal_id INT NOT NULL AUTO_INCREMENT,
                user_id INT NOT NULL,
                goal_name VARCHAR(100) NOT NULL,
                target_amount DECIMAL(10,2) NOT NULL,
                saved_amount DECIMAL(10,2) DEFAULT 0.00,
                deadline DATE NOT NULL,
                status ENUM('In Progress','Completed') DEFAULT 'In Progress',
                is_emergency BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (goal_id),
                KEY user_id (user_id),
                CONSTRAINT goals_ibfk_1 FOREIGN KEY (user_id)
                    REFERENCES users (user_id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
            """
        )

        added_user_cols = add_missing_columns(cursor, "users", USER_PROFILE_COLUMNS)
        added_goal_cols = add_missing_columns(cursor, "goals", GOAL_EXTRA_COLUMNS)

        conn.commit()
        print("Migration completed successfully.")
        print("Added columns to users:", added_user_cols or "none (already up to date)")
        print("Added columns to goals:", added_goal_cols or "none (already up to date)")
    except mysql.connector.Error as err:
        if conn is not None and conn.is_connected():
            conn.rollback()
        raise RuntimeError(f"Migration failed: {err}") from err
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()


if __name__ == "__main__":
    run_migrations()
