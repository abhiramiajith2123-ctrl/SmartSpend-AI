"""Shared financial formatting, profile, budget, and goal calculation helpers."""

import calendar
from datetime import date, datetime

CATEGORIES = [
    "Food & Dining",
    "Transportation",
    "Housing & Rent",
    "Bills & Utilities",
    "Shopping",
    "Entertainment",
    "Education",
    "Health",
    "EMI & Loans",
    "Salary / Freelance",
    "Other",
]

BUDGET_CATEGORIES = [cat for cat in CATEGORIES if cat != "Salary / Freelance"]

ESSENTIAL_CATEGORIES = {
    "Food & Dining",
    "Transportation",
    "Housing & Rent",
    "Bills & Utilities",
    "Health",
    "Education",
    "EMI & Loans",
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


def compute_financial_health_score(
    total_income,
    total_expense,
    profile,
    emergency_target,
    budgets,
    risk_label,
):
    """Compute transparent 0-100 Financial Health Score across 5 weighted dimensions."""
    income = float(total_income or 0.0)
    expense = float(total_expense or 0.0)
    net = income - expense

    # 1. Savings Rate (25 pts): full marks at >= 30% savings rate
    savings_rate = (net / income) if income > 0 else 0.0
    savings_pts = round(min(25.0, max(0.0, (savings_rate / 0.30) * 25.0)), 1)

    # 2. Debt / EMI & Fixed Commitment Ratio (20 pts): full marks at <= 35% of income
    fixed_commitments = (
        float(profile.get("rent", 0.0))
        + float(profile.get("emis", 0.0))
        + float(profile.get("fixed_bills", 0.0))
    )
    commit_ratio = (fixed_commitments / income) if income > 0 else 1.0
    if commit_ratio <= 0.35:
        debt_pts = 20.0
    elif commit_ratio >= 0.75:
        debt_pts = 0.0
    else:
        debt_pts = round(((0.75 - commit_ratio) / 0.40) * 20.0, 1)

    # 3. Emergency Fund Coverage (20 pts)
    current_savings = float(profile.get("current_savings", 0.0))
    coverage = (current_savings / emergency_target) if emergency_target > 0 else 0.0
    emergency_pts = round(min(1.0, max(0.0, coverage)) * 20.0, 1)

    # 4. Monthly Budget Adherence (15 pts)
    if budgets:
        overspent_penalties = []
        for b in budgets:
            pct = float(b.get("pct", 0.0))
            if pct <= 100.0:
                overspent_penalties.append(1.0)
            else:
                over_ratio = min(1.0, (pct - 100.0) / 100.0)
                overspent_penalties.append(max(0.0, 1.0 - over_ratio))
        adherence_ratio = sum(overspent_penalties) / len(overspent_penalties)
        budget_pts = round(adherence_ratio * 15.0, 1)
        budget_note = f"{len([b for b in budgets if b.get('pct', 0) <= 100])}/{len(budgets)} within limit"
    else:
        budget_pts = 9.0
        budget_note = "Neutral baseline (set budgets to track)"

    # 5. AI Shortfall Risk Level (20 pts)
    risk_map = {"Low": 20.0, "Medium": 11.0, "High": 3.0}
    risk_pts = risk_map.get(risk_label, 11.0)

    total_score = int(round(min(100.0, max(0.0, savings_pts + debt_pts + emergency_pts + budget_pts + risk_pts))))

    if total_score >= 80:
        grade = "Excellent"
        tone = "emerald"
    elif total_score >= 65:
        grade = "Good"
        tone = "sky"
    elif total_score >= 45:
        grade = "Fair"
        tone = "amber"
    else:
        grade = "Needs Attention"
        tone = "rose"

    return {
        "score": total_score,
        "grade": grade,
        "tone": tone,
        "components": [
            {"label": "Savings Rate", "points": savings_pts, "max": 25, "detail": f"{round(savings_rate * 100, 1)}% saved"},
            {"label": "Fixed & EMI Ratio", "points": debt_pts, "max": 20, "detail": f"{round(commit_ratio * 100, 1)}% of income"},
            {"label": "Emergency Runway", "points": emergency_pts, "max": 20, "detail": f"{round(min(100.0, coverage * 100), 1)}% funded"},
            {"label": "Budget Adherence", "points": budget_pts, "max": 15, "detail": budget_note},
            {"label": "AI Shortfall Risk", "points": risk_pts, "max": 20, "detail": f"{risk_label} risk"},
        ],
    }


def generate_recommendations(
    profile,
    total_income,
    total_expense,
    category_totals,
    budgets,
    allocation,
    forecast_result,
):
    """Generate concrete rupee-grounded recommendations protecting essentials & emergency fund first."""
    recs = []
    fixed_commitments = (
        float(profile.get("rent", 0.0))
        + float(profile.get("emis", 0.0))
        + float(profile.get("fixed_bills", 0.0))
    )

    if total_income > 0 and fixed_commitments > total_income * 0.55:
        recs.append(
            {
                "priority": "High",
                "tone": "rose",
                "icon": "bi-shield-exclamation",
                "title": "High Fixed Commitment Load",
                "detail": (
                    f"Your rent, EMIs, and fixed bills ({format_inr(fixed_commitments)}) consume "
                    f"{round((fixed_commitments / total_income) * 100, 1)}% of your monthly income. "
                    "Protect essential bills first and pause taking on any new EMIs."
                ),
            }
        )

    if forecast_result.get("projected_net", 0.0) < 0:
        deficit = abs(forecast_result["projected_net"])
        weekly_cut = deficit / 4.0
        recs.append(
            {
                "priority": "High",
                "tone": "rose",
                "icon": "bi-graph-down-arrow",
                "title": "Close Projected Next-Month Deficit",
                "detail": (
                    f"AI predicts a shortfall of {format_inr(deficit)} next month. "
                    f"Reducing discretionary spending by {format_inr(weekly_cut)} per week restores cashflow balance."
                ),
            }
        )

    for b in budgets:
        if b["pct"] >= 100:
            over = b["spent"] - b["limit"]
            recs.append(
                {
                    "priority": "High",
                    "tone": "rose",
                    "icon": "bi-exclamation-triangle",
                    "title": f"{b['category']} Budget Exceeded",
                    "detail": (
                        f"You are {format_inr(over)} over your {format_inr(b['limit'])} limit. "
                        f"Freeze non-essential {b['category']} spend for the rest of the month."
                    ),
                }
            )
        elif b["pct"] >= 80:
            rem = max(0.0, b["limit"] - b["spent"])
            recs.append(
                {
                    "priority": "Medium",
                    "tone": "amber",
                    "icon": "bi-speedometer2",
                    "title": f"{b['category']} Approaching Limit ({b['pct']}%)",
                    "detail": f"Only {format_inr(rem)} remains in this month's budget. Pace remaining expenses carefully.",
                }
            )

    if allocation.get("emergency_gap", 0.0) > 0:
        monthly_ef = allocation.get("recommended_emergency", 0.0)
        if monthly_ef > 0:
            recs.append(
                {
                    "priority": "Medium",
                    "tone": "sky",
                    "icon": "bi-shield-check",
                    "title": "Strengthen Emergency Cushion",
                    "detail": (
                        f"Automate {format_inr(monthly_ef)}/month toward your {format_inr(allocation['emergency_gap'])} "
                        "emergency gap before increasing lifestyle spending."
                    ),
                }
            )
        else:
            recs.append(
                {
                    "priority": "Medium",
                    "tone": "amber",
                    "icon": "bi-shield-plus",
                    "title": "Build Emergency Buffer",
                    "detail": (
                        f"Your emergency fund is {format_inr(allocation['emergency_gap'])} below target. "
                        "Direct any freelance or bonus income here first."
                    ),
                }
            )

    wants_items = [(cat, amt) for cat, amt in category_totals.items() if cat in WANTS_CATEGORIES and amt > 0]
    if wants_items:
        top_want_cat, top_want_amt = max(wants_items, key=lambda x: x[1])
        suggested_trim = round(top_want_amt * 0.20, 2)
        recs.append(
            {
                "priority": "Tip",
                "tone": "indigo",
                "icon": "bi-scissors",
                "title": f"Optimize {top_want_cat} Spend",
                "detail": (
                    f"Trimming 20% from {top_want_cat} ({format_inr(top_want_amt)}) frees up "
                    f"{format_inr(suggested_trim)}/month for savings goals without cutting essentials."
                ),
            }
        )

    if total_income > 0 and (total_income - total_expense) >= total_income * 0.25:
        surplus = total_income - total_expense
        recs.append(
            {
                "priority": "Positive",
                "tone": "emerald",
                "icon": "bi-award",
                "title": "Strong Monthly Surplus",
                "detail": (
                    f"You are retaining {format_inr(surplus)} this month. "
                    "Allocate a portion directly toward your highest-priority savings goal."
                ),
            }
        )

    if not recs:
        recs.append(
            {
                "priority": "Tip",
                "tone": "sky",
                "icon": "bi-lightbulb",
                "title": "Complete Profile & Budgets",
                "detail": "Add your fixed commitments in Financial Profile and log monthly expenses for sharper AI advice.",
            }
        )

    return recs[:5]
