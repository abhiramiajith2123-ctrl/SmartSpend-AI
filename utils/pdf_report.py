"""ReportLab PDF generator for SmartSpend AI monthly financial reports."""

import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def format_rs(value):
    """Format currency cleanly with Indian commas using ASCII 'Rs.' for Helvetica safety."""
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

    return f"{sign}Rs. {formatted_int}.{decimal_part}"


def _styled_table(data, col_widths, header_bg=colors.HexColor("#1E293B")):
    """Create a cleanly styled ReportLab table with alternating subtle rows."""
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
                ("TOPPADDING", (0, 0), (-1, 0), 7),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8.5),
                ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#0F172A")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 1), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
            ]
        )
    )
    return table


def build_financial_summary_pdf(report_data):
    """Build and return PDF bytes for a user's monthly SmartSpend AI summary report."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="SmartSpend AI Financial Summary",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=17,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "SectionTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        textColor=colors.HexColor("#312E81"),
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodyText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
    )

    story = []
    story.append(Paragraph("SmartSpend AI - Monthly Financial Summary Report", title_style))
    story.append(
        Paragraph(
            f"Prepared for: <b>{report_data['full_name']}</b> ({report_data['email']}) &nbsp;|&nbsp; "
            f"Period: <b>{report_data['month_label']}</b> &nbsp;|&nbsp; Generated: {date.today().isoformat()}",
            subtitle_style,
        )
    )

    # 1. Executive Summary & Health Score
    story.append(Paragraph("1. Executive Financial Summary &amp; Health Score", section_style))
    health = report_data["health_score"]
    forecast = report_data["forecast"]
    summary_rows = [
        ["Metric", "Value", "Metric", "Value"],
        [
            "Total Monthly Income",
            format_rs(report_data["total_income"]),
            "Financial Health Score",
            f"{health['score']} / 100 ({health['grade']})",
        ],
        [
            "Total Monthly Expenses",
            format_rs(report_data["total_expense"]),
            "AI Next-Month Expense",
            format_rs(forecast["predicted_expense"]),
        ],
        [
            "Net Balance / Savings",
            format_rs(report_data["net_balance"]),
            "AI Shortfall Risk",
            f"{forecast['risk_label']} (H: {forecast['risk_probs'].get('High', 0)}%)",
        ],
        [
            "Emergency Fund Saved",
            f"{format_rs(report_data['emergency_saved'])} / {format_rs(report_data['emergency_target'])}",
            "Savings Rate",
            f"{report_data['savings_rate']}%",
        ],
    ]
    story.append(_styled_table(summary_rows, [43 * mm, 46 * mm, 43 * mm, 46 * mm], colors.HexColor("#312E81")))
    story.append(Spacer(1, 8))

    # 2. Category Breakdown
    story.append(Paragraph("2. Category Expense Breakdown (This Month)", section_style))
    cat_rows = [["Category", "Spent Amount", "Share of Total Expenses"]]
    if report_data["category_breakdown"]:
        for item in report_data["category_breakdown"]:
            cat_rows.append([item["category"], format_rs(item["amount"]), f"{item['pct']}%"])
    else:
        cat_rows.append(["No expenses recorded this month", format_rs(0), "0.0%"])
    story.append(_styled_table(cat_rows, [76 * mm, 52 * mm, 50 * mm]))
    story.append(Spacer(1, 8))

    # 3. Budget Adherence
    story.append(Paragraph("3. Monthly Budget Adherence", section_style))
    budget_rows = [["Category", "Spent", "Monthly Limit", "Utilization", "Status"]]
    if report_data["budgets"]:
        for b in report_data["budgets"]:
            budget_rows.append(
                [
                    b["category"],
                    format_rs(b["spent"]),
                    format_rs(b["limit"]),
                    f"{b['pct']}%",
                    b["status_label"],
                ]
            )
    else:
        budget_rows.append(["No budgets configured for this month", "-", "-", "-", "-"])
    story.append(_styled_table(budget_rows, [50 * mm, 36 * mm, 36 * mm, 26 * mm, 30 * mm]))
    story.append(Spacer(1, 8))

    # 4. Top Personalized Recommendations
    story.append(Paragraph("4. AI &amp; Rule-Based Recommendations", section_style))
    for idx, rec in enumerate(report_data["recommendations"][:5], start=1):
        safe_title = rec["title"].replace("₹", "Rs. ")
        safe_detail = rec["detail"].replace("₹", "Rs. ")
        story.append(Paragraph(f"<b>{idx}. {safe_title}:</b> {safe_detail}", body_style))
        story.append(Spacer(1, 4))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
