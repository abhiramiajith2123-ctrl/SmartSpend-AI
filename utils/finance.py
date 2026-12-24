"""Shared financial formatting, profile, budget, and goal calculation helpers."""

import calendar
from datetime import date, datetime

CATEGORIES = [
    "Food & Dining",
    "Transportation",
    "Shopping",
    "Bills & Utilities",
    "Entertainment",
    "Education",
    "Health",
    "Salary / Freelance",
    "Other",
]

BUDGET_CATEGORIES = [cat for cat in CATEGORIES if cat != "Salary / Freelance"]

ESSENTIAL_CATEGORIES = {
    "Food & Dining",
    "Transportation",
    "Bills & Utilities",
    "Health",
    "Education",
}

WANTS_CATEGORIES = {
    "Shopping",
    "Entertainment",
    "Other",
}


def format_inr(value):
    """Format a numeric value in Indian Rupee notation with Indian comma grouping."""
    try:
        num = float(value or 0.0)
    except (TypeError, ValueError):
        num = 0.0

    sign = "-" if num < 0 else ""
    num = abs(num)
    integer_part, decimal_part = f"{num:.2f}".split(".")

    if len(integer_part) > 3:
        last_three = integer_part[-3:]
        rest = integer_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = ",".join(groups) + "," + last_three
    else:
        formatted_int = integer_part

    return f"{sign}₹{formatted_int}.{decimal_part}"


def get_month_context(month_year=None):
    """Return (YYYY-MM, first_day, last_day, days_in_month, days_remaining, label)."""
    today = date.today()
    if month_year:
        try:
            parsed = datetime.strptime(month_year, "%Y-%m").date()
            year, month = parsed.year, parsed.month
        except ValueError:
            year, month = today.year, today.month
    else:
        year, month = today.year, today.month

    days_in_month = calendar.monthrange(year, month)[1]
    first_day = date(year, month, 1)
    last_day = date(year, month, days_in_month)

    if year == today.year and month == today.month:
        days_remaining = max(1, (last_day - today).days + 1)
    elif first_day > today:
        days_remaining = days_in_month
    else:
        days_remaining = 1

    return (
        f"{year:04d}-{month:02d}",
        first_day,
        last_day,
        days_in_month,
        days_remaining,
        first_day.strftime("%b %Y"),
    )


def normalize_user_profile(row):
    """Convert raw user DB row into clean typed financial profile dict."""
    row = row or {}
    return {
        "user_id": row.get("user_id"),
        "full_name": row.get("full_name", ""),
        "email": row.get("email", ""),
        "monthly_income": float(row.get("monthly_income") or 0.0),
        "other_income": float(row.get("other_income") or 0.0),
        "rent": float(row.get("rent") or 0.0),
        "emis": float(row.get("emis") or 0.0),
        "fixed_bills": float(row.get("fixed_bills") or 0.0),
        "dependants": int(row.get("dependants") or 0),
        "current_savings": float(row.get("current_savings") or 0.0),
        "emergency_months": int(row.get("emergency_months") or 6),
    }


def compute_salary_allocation(profile, active_goals=None):
    """Compute a personalized monthly allocation plan from the user's financial profile."""
    profile_income = profile["monthly_income"] + profile["other_income"]
    fixed_essentials = profile["rent"] + profile["emis"] + profile["fixed_bills"]
    dependants = max(0, profile["dependants"])
    emergency_months = max(1, profile["emergency_months"])

    post_fixed = max(0.0, profile_income - fixed_essentials)
    dependant_rate = 0.14 + 0.05 * min(dependants, 5)
    living_allowance = round(min(post_fixed * 0.55, profile_income * dependant_rate), 2)
    recommended_essentials = round(fixed_essentials + living_allowance, 2)

    surplus = max(0.0, profile_income - recommended_essentials)

    essential_baseline = recommended_essentials if recommended_essentials > 0 else 15000.0
    emergency_target = essential_baseline * emergency_months
    emergency_gap = max(0.0, emergency_target - profile["current_savings"])

    if emergency_gap > 0 and surplus > 0:
        recommended_emergency = round(min(emergency_gap / 6.0, surplus * 0.40), 2)
    else:
        recommended_emergency = 0.0

    remaining_surplus = max(0.0, surplus - recommended_emergency)

    goals_monthly_needed = 0.0
    if active_goals:
        for goal in active_goals:
            if goal.get("status") != "Completed":
                goals_monthly_needed += float(goal.get("monthly_needed") or 0.0)

    if remaining_surplus > 0:
        if goals_monthly_needed > 0:
            recommended_goals = round(
                min(remaining_surplus * 0.70, max(goals_monthly_needed, remaining_surplus * 0.45)),
                2,
            )
        else:
            recommended_goals = round(remaining_surplus * 0.50, 2)
    else:
        recommended_goals = 0.0

    recommended_wants = round(max(0.0, surplus - recommended_emergency - recommended_goals), 2)

    return {
        "profile_income": round(profile_income, 2),
        "fixed_essentials": round(fixed_essentials, 2),
        "living_allowance": living_allowance,
        "recommended_essentials": recommended_essentials,
        "recommended_emergency": recommended_emergency,
        "recommended_goals": recommended_goals,
        "recommended_wants": recommended_wants,
        "emergency_target": round(emergency_target, 2),
        "emergency_gap": round(emergency_gap, 2),
        "uses_fallback_baseline": recommended_essentials <= 0,
    }


def enrich_goal(goal_row, today=None):
    """Add progress percentage, remaining gap, and required monthly savings to a goal row."""
    today = today or date.today()
    target = float(goal_row.get("target_amount") or 0.0)
    saved = float(goal_row.get("saved_amount") or 0.0)
    remaining = max(0.0, target - saved)
    progress_pct = min(100.0, round((saved / target) * 100.0, 1)) if target > 0 else 0.0

    deadline = goal_row.get("deadline")
    if isinstance(deadline, str):
        try:
            deadline = datetime.strptime(deadline, "%Y-%m-%d").date()
        except ValueError:
            deadline = today

    if deadline:
        months_left = (deadline.year - today.year) * 12 + (deadline.month - today.month)
        if deadline.day > today.day:
            months_left += 1
        months_remaining = max(1, months_left)
        days_left = (deadline - today).days
    else:
        months_remaining = 1
        days_left = 0

    monthly_needed = round(remaining / months_remaining, 2) if remaining > 0 else 0.0

    enriched = dict(goal_row)
    enriched["target_amount"] = target
    enriched["saved_amount"] = saved
    enriched["remaining_amount"] = round(remaining, 2)
    enriched["progress_pct"] = progress_pct
    enriched["months_remaining"] = months_remaining
    enriched["monthly_needed"] = monthly_needed
    enriched["is_overdue"] = bool(days_left < 0 and remaining > 0)
    return enriched
