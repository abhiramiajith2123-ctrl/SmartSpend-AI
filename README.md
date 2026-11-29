# SmartSpend AI – Intelligent Personal Finance & Expense Tracking System

SmartSpend AI is a full-stack personal finance web application built with **Python (Flask)**, **MySQL**, and **Machine Learning (scikit-learn)**. It helps users track daily income and expenses, manage category-wise monthly budgets, monitor savings goals, automatically categorize transactions using NLP, and forecast future spending trends.

---

## Key Features

- **Secure User Authentication:** User registration and login with hashed passwords (`werkzeug.security`) and session management.
- **Income & Expense Tracking:** Add, view, and manage daily financial transactions with date and category filtering.
- **Interactive Analytics Dashboard:** Visual breakdown of spending habits and monthly trends powered by **Chart.js**.
- **Monthly Budget Management:** Set category-wise spending limits with real-time progress tracking and overspending alerts.
- **Savings Goal Tracker:** Define financial targets with deadlines and track progress toward each goal.
- **AI Auto-Categorization (NLP):** Automatically predicts the expense category from transaction descriptions.
- **Expense Forecasting (ML):** Predicts upcoming monthly expenses based on historical transaction patterns.

---

## Tech Stack

- **Frontend:** HTML5, CSS3, Bootstrap 5, JavaScript, Chart.js
- **Backend:** Python 3, Flask
- **Database:** MySQL 8.0 (`mysql-connector-python`)
- **Machine Learning:** scikit-learn, Pandas, NumPy

---

## Database Schema (`smartspend_db`)

The relational database is normalized into four core tables:
1. **`users`** – Stores user profile credentials and base monthly income.
2. **`transactions`** – Logs all income and expense records linked to each user.
3. **`budgets`** – Stores monthly category-wise budget limits.
4. **`goals`** – Tracks user savings targets, saved amounts, and deadlines.

---

## Local Setup & Installation

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/abhiramiajith2123-ctrl/SmartSpend-AI.git](https://github.com/abhiramiajith2123-ctrl/SmartSpend-AI.git)
   cd SmartSpend-AI