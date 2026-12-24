"""Generate synthetic Indian personal-finance NLP and forecasting/risk datasets."""

import csv
import os
import random

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")


def generate_nlp_dataset(output_path, seed=42):
    """Generate ~990 labeled Indian personal-finance transaction descriptions."""
    rng = random.Random(seed)

    templates = {
        "Food & Dining": [
            "Swiggy dinner order", "Zomato lunch delivery", "Swiggy Instamart groceries",
            "Zomato biryani order", "Dominos pizza night", "McDonalds burger meal",
            "Saravana Bhavan breakfast", "Udupi hotel masala dosa", "Chai Point tea and snacks",
            "Third Wave Coffee latte", "Starbucks coffee", "Blinkit fresh vegetables",
            "Zepto milk and bread", "BigBasket monthly groceries", "DMart supermarket bill",
            "Reliance Fresh fruits", "Haldirams sweets and snacks", "Local bakery cake",
            "Office canteen lunch", "Tea stall evening snacks", "KFC chicken bucket",
            "Barbeque Nation buffet dinner", "Biryani Blues order", "Subway sandwich combo",
            "Ice cream parlour Naturals", "Fish market seafood purchase", "Organic store pulses",
            "Mess monthly tiffin bill", "South Indian thali meal", "Panipuri street food",
        ],
        "Transportation": [
            "KSRTC bus ticket", "Kochi Metro smart card recharge", "Bengaluru Namma Metro",
            "Delhi Metro ride", "Uber cab to office", "Ola auto ride", "Rapido bike taxi",
            "BMTC daily bus pass", "IndianOil petrol refill", "HPCL fuel pump petrol",
            "Bharat Petroleum diesel", "Shell petrol station", "IRCTC train ticket booking",
            "IndiGo flight ticket", "RedBus sleeper coach", "FASTag toll recharge",
            "Two wheeler service and oil", "Car parking mall fee", "Airport cab drop",
            "Auto rickshaw fare", "Suburban railway season pass", "Scooter tyre puncture",
            "Car wash and detailing", "Bike fuel top up", "City bus ticket",
            "Vande Bharat express ticket", "Metro feeder shuttle", "Cab ride railway station",
            "Bike insurance renewal", "EV charging station",
        ],
        "Housing & Rent": [
            "Monthly house rent transfer", "Apartment flat rent", "PG hostel monthly rent",
            "Society maintenance charges", "Flat security deposit", "Brokerage housing fee",
            "Room rent UPI transfer", "2BHK flat monthly lease", "Hostel accommodation fee",
            "Home repair plumber work", "Electrician house wiring", "Carpentry door repair",
            "House painting advance", "Water tank cleaning service", "Home deep cleaning UrbanCompany",
            "Pest control apartment", "AC servicing home split", "RO water purifier filter",
            "Furnished studio rent", "Shared flat rent split", "Gated community maintenance",
            "Housekeeping maid salary", "Security guard society fee", "Balcony pigeon net",
            "Curtain rod installation", "Apartment gas pipeline deposit", "Home shifting packers",
            "Mattress and bed frame", "Kitchen chimney servicing", "Window grill repair",
        ],
        "Bills & Utilities": [
            "KSEB electricity bill", "BESCOM power bill payment", "TATA Power electricity bill",
            "MSEDCL monthly electricity", "Jio prepaid mobile recharge", "Airtel postpaid bill",
            "Vi mobile data pack", "BSNL fiber broadband", "ACT Fibernet monthly plan",
            "Airtel Xstream Fiber bill", "JioFiber internet recharge", "Indane LPG gas cylinder",
            "HP Gas refill booking", "Bharat Gas cylinder payment", "Municipal water tax bill",
            "BWSSB water utility bill", "Tata Play DTH recharge", "Airtel Digital TV pack",
            "Piped PNG gas bill", "Adani Electricity online pay", "Google One cloud storage",
            "Apple iCloud subscription", "Mobile recharge family pack", "Postpaid family plan",
            "Inverter battery water refill", "Landline telephone bill", "Solar net meter fee",
            "Property municipal utility", "Gas stove pipe replacement", "Electricity late fee pay",
        ],
        "Shopping": [
            "Amazon online shopping", "Flipkart Big Billion order", "Myntra fashion apparel",
            "Ajio casual wear", "Zudio clothing haul", "Decathlon sports shoes",
            "Reliance Digital electronics", "Croma headphones purchase", "Nykaa skincare order",
            "Meesho home organizer", "IKEA storage boxes", "Nike running sneakers",
            "Bata formal shoes", "Titan wristwatch purchase", "Lenskart eyeglasses frame",
            "Pepperfry study table", "Westside shirt purchase", "Pantaloons ethnic wear",
            "Apple Store USB cable", "Boat earbuds Amazon", "Mobile back cover and glass",
            "Luggage trolley bag VIP", "Kitchenware pressure cooker", "Bedsheet cotton set",
            "Stationery notebook haul", "Perfume gift pack", "Sunglasses purchase",
            "Leather wallet gift", "Backpack laptop bag", "Home decor lamp",
        ],
        "Entertainment": [
            "PVR Cinemas movie tickets", "BookMyShow IMAX ticket", "INOX multiplex popcorn",
            "Netflix monthly subscription", "Amazon Prime Video renewal", "Disney Plus Hotstar",
            "Spotify Premium family", "YouTube Premium plan", "SonyLIV annual pack",
            "Bowling alley weekend game", "Wonderla amusement park", "Concert live show ticket",
            "Gaming console PlayStation store", "Steam PC game purchase", "Escape room outing",
            "Standup comedy show pass", "Museum entry ticket", "Cricket stadium match pass",
            "Weekend resort day pass", "Board game cafe entry", "IMAX 3D movie night",
            "JioCinema premium plan", "Audible audiobook credit", "Kindle ebook purchase",
            "Arcades video game tokens", "Water park tickets", "Zoo safari ticket",
            "Live music gig entry", "Snooker club hourly fee", "Karaoke night with friends",
        ],
        "Education": [
            "College semester fee", "University tuition fee", "Coaching class monthly fee",
            "Udemy Python ML course", "Coursera specialization fee", "NPTEL exam registration",
            "GATE exam application fee", "CAT mock test series", "NCERT reference textbooks",
            "Engineering lab manual", "Library membership renewal", "School tuition term fee",
            "Coding bootcamp installment", "Certification exam voucher", "Workshop registration fee",
            "Academic journal print", "Scientific calculator Casio", "Laptop stand for study",
            "Online math tutor fee", "IELTS test booking", "GRE preparation book",
            "Project binding and print", "Thesis printing charges", "College fest workshop",
            "Data science textbook", "Skillshare annual plan", "EdX verified certificate",
            "Guitar music class fee", "Spoken language course", "Stationery exam kit",
        ],
        "Health": [
            "Apollo Pharmacy medicines", "MedPlus chemist bill", "1mg online medicine order",
            "Pharmeasy health order", "Doctor clinic consultation", "Thyrocare blood test",
            "Dr Lal PathLabs checkup", "Dental scaling and checkup", "Eye checkup ophthalmology",
            "Hospital outpatient bill", "Physiotherapy session fee", "Cult.fit gym membership",
            "Local fitness gym monthly", "Health insurance premium", "Vitamin supplements order",
            "First aid medical kit", "X-ray diagnostic center", "MRI scan clinic fee",
            "Dermatologist consultation", "Pediatrician clinic visit", "Vaccination clinic shot",
            "Protein whey supplement", "Yoga class monthly fee", "Ayurveda clinic medicines",
            "Blood sugar monitor strips", "Orthopedic knee brace", "ENT specialist visit",
            "Homeopathy pharmacy bill", "Annual full body checkup", "Ambulance emergency charge",
        ],
        "EMI & Loans": [
            "HDFC home loan EMI", "ICICI car loan EMI", "SBI education loan EMI",
            "Bajaj Finserv consumer EMI", "Axis Bank personal loan EMI", "Kotak bike loan installment",
            "Credit card EMI conversion", "Two wheeler loan EMI", "Laptop no cost EMI",
            "Gold loan interest payment", "Housing finance monthly EMI", "Auto loan debit ECS",
            "Student loan monthly EMI", "Personal credit line EMI", "Phone EMI installment",
            "Appliance EMI auto debit", "NBFC loan repayment", "Car finance monthly debit",
            "Home improvement loan EMI", "Loan principal prepayment", "Tractor or vehicle EMI",
            "Bank loan ECS mandate", "EMI bounce penalty clear", "Mortgage monthly installment",
            "Education loan interest pay", "Overdraft loan repayment", "Consumer durable EMI",
            "Furniture EMI installment", "Credit card minimum due EMI", "Co-operative bank loan EMI",
        ],
        "Salary / Freelance": [
            "Monthly salary credit", "Tech company payroll deposit", "Freelance web dev payout",
            "UI UX consulting invoice", "Client project milestone pay", "Internship monthly stipend",
            "Annual performance bonus", "Quarterly variable pay", "Upwork freelance withdrawal",
            "Fiverr client payout", "Python automation freelance", "Teaching assistant stipend",
            "Data analytics consulting", "Dividend credit bank", "FD maturity interest credit",
            "Tax refund IT department", "Reimbursement travel claim", "Part time tutoring income",
            "Content writing invoice", "Graphic design gig payout", "Salary arrears credited",
            "App development contract", "Mentorship session payout", "Overtime shift allowance",
            "Referral hiring bonus", "Royalty ebook payout", "Workshop speaker honorarium",
            "Software maintenance retainer", "Mobile app client payment", "Payroll NEFT salary",
        ],
        "Other": [
            "ATM cash withdrawal", "Temple charity donation", "Friend birthday gift",
            "Wedding envelope gift", "Courier speed post parcel", "Passport renewal fee",
            "Notary stamp paper work", "Aadhaar PVC card fee", "PAN card reprint charge",
            "Bank locker annual fee", "Lost key duplicate maker", "Tailor blouse alteration",
            "Dry cleaning suit laundry", "Cobbler shoe polish repair", "Pet dog food Pedigree",
            "Veterinary pet checkup", "Indoor plant pot nursery", "Caricature gift portrait",
            "Emergency cash hand loan", "Miscellaneous petty cash", "Society festival fund",
            "NGO charity contribution", "Photo studio passport pics", "Xerox and lamination",
            "Keychain and umbrella", "Watch battery replacement", "Luggage lock purchase",
            "Postal parcel charges", "Bank cheque book fee", "General miscellaneous spend",
        ],
    }

    prefixes = ["", "UPI ", "GPay ", "PhonePe ", "Paytm ", "Card ", "Online ", "AutoPay "]
    suffixes = ["", " payment", " bill", " Jan", " Feb", " Mar", " receipt", " tx", " online"]

    rows = []
    for category, phrases in templates.items():
        for phrase in phrases:
            # Generate 3 distinct realistic variations per phrase => 30 * 3 * 11 = 990 rows
            for idx in range(3):
                if idx == 0:
                    desc = phrase
                elif idx == 1:
                    desc = f"{rng.choice(prefixes)}{phrase}".strip()
                else:
                    desc = f"{phrase}{rng.choice(suffixes)}".strip()
                rows.append((desc, category))

    rng.shuffle(rows)
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["description", "category"])
        writer.writerows(rows)

    return len(rows)


def generate_forecast_risk_dataset(output_path, num_rows=1350, seed=42):
    """Generate realistic multi-profile monthly financial forecast & shortfall risk rows."""
    rng = random.Random(seed)
    rows = []

    for _ in range(num_rows):
        tier = rng.choices(["entry", "mid", "senior", "freelance"], weights=[0.28, 0.40, 0.20, 0.12])[0]
        if tier == "entry":
            monthly_income = round(rng.uniform(20000, 45000), 2)
            other_income = round(rng.choice([0, 0, rng.uniform(1000, 6000)]), 2)
            dependants = rng.choices([0, 1, 2], weights=[0.6, 0.25, 0.15])[0]
        elif tier == "mid":
            monthly_income = round(rng.uniform(48000, 115000), 2)
            other_income = round(rng.choice([0, rng.uniform(2000, 15000)]), 2)
            dependants = rng.choices([0, 1, 2, 3], weights=[0.3, 0.3, 0.28, 0.12])[0]
        elif tier == "senior":
            monthly_income = round(rng.uniform(120000, 260000), 2)
            other_income = round(rng.uniform(5000, 35000), 2)
            dependants = rng.choices([1, 2, 3, 4], weights=[0.25, 0.38, 0.25, 0.12])[0]
        else:
            monthly_income = round(rng.uniform(35000, 95000), 2)
            other_income = round(rng.uniform(8000, 30000), 2)
            dependants = rng.choices([0, 1, 2], weights=[0.5, 0.3, 0.2])[0]

        total_income = monthly_income + other_income

        # Realistic stress scenarios (~30% tight/stressed profiles, ~70% balanced/healthy)
        stress_factor = rng.choices(["healthy", "tight", "stressed"], weights=[0.50, 0.28, 0.22])[0]
        if stress_factor == "healthy":
            rent = round(total_income * rng.uniform(0.12, 0.25), 2)
            emis = round(total_income * rng.choice([0.0, 0.05, 0.12]), 2)
            fixed_bills = round(total_income * rng.uniform(0.04, 0.09), 2)
            disc_ratio = rng.uniform(0.08, 0.20)
            savings_months = rng.uniform(3.5, 10.0)
        elif stress_factor == "tight":
            rent = round(total_income * rng.uniform(0.22, 0.34), 2)
            emis = round(total_income * rng.uniform(0.10, 0.22), 2)
            fixed_bills = round(total_income * rng.uniform(0.06, 0.11), 2)
            disc_ratio = rng.uniform(0.16, 0.28)
            savings_months = rng.uniform(1.2, 3.2)
        else:
            rent = round(total_income * rng.uniform(0.26, 0.40), 2)
            emis = round(total_income * rng.uniform(0.18, 0.32), 2)
            fixed_bills = round(total_income * rng.uniform(0.08, 0.13), 2)
            disc_ratio = rng.uniform(0.20, 0.36)
            savings_months = rng.uniform(0.1, 1.5)

        living_essentials = round(total_income * (0.10 + 0.035 * dependants) + rng.uniform(-800, 1800), 2)
        living_essentials = max(2500.0, living_essentials)
        essential_spend = round(rent + emis + fixed_bills + living_essentials, 2)
        discretionary_spend = round(max(1000.0, total_income * disc_ratio + rng.uniform(-1000, 2000)), 2)

        current_month_total = essential_spend + discretionary_spend
        prev_month_expense = round(max(3000.0, current_month_total * rng.uniform(0.90, 1.12)), 2)
        rolling_3m_avg_expense = round(
            max(3000.0, (current_month_total * 0.45 + prev_month_expense * 0.55) * rng.uniform(0.94, 1.06)),
            2,
        )
        current_savings = round(max(0.0, essential_spend * savings_months), 2)

        # Target 1: Next month's expense
        trend_momentum = 0.25 * (prev_month_expense - rolling_3m_avg_expense)
        next_month_expense = round(
            max(
                essential_spend * 0.92,
                0.55 * rolling_3m_avg_expense
                + 0.45 * (essential_spend + discretionary_spend)
                + trend_momentum
                + rng.gauss(0, total_income * 0.025),
            ),
            2,
        )

        # Target 2: Shortfall Risk classification
        monthly_surplus = total_income - next_month_expense
        commitment_ratio = (rent + emis + fixed_bills) / max(total_income, 1.0)
        buffer_months = current_savings / max(essential_spend, 5000.0)

        if (
            monthly_surplus < 0
            or commitment_ratio > 0.65
            or (monthly_surplus < total_income * 0.04 and buffer_months < 1.5)
        ):
            shortfall_risk = "High"
        elif (
            monthly_surplus < total_income * 0.14
            or commitment_ratio > 0.48
            or buffer_months < 3.0
        ):
            shortfall_risk = "Medium"
        else:
            shortfall_risk = "Low"

        rows.append(
            [
                monthly_income,
                other_income,
                rent,
                emis,
                fixed_bills,
                dependants,
                current_savings,
                prev_month_expense,
                rolling_3m_avg_expense,
                discretionary_spend,
                essential_spend,
                next_month_expense,
                shortfall_risk,
            ]
        )

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "monthly_income",
                "other_income",
                "rent",
                "emis",
                "fixed_bills",
                "dependants",
                "current_savings",
                "prev_month_expense",
                "rolling_3m_avg_expense",
                "discretionary_spend",
                "essential_spend",
                "next_month_expense",
                "shortfall_risk",
            ]
        )
        writer.writerows(rows)

    return len(rows)


def main():
    nlp_path = os.path.join(DATA_DIR, "nlp_transactions.csv")
    fin_path = os.path.join(DATA_DIR, "financial_forecast_risk.csv")
    nlp_count = generate_nlp_dataset(nlp_path)
    fin_count = generate_forecast_risk_dataset(fin_path)
    print(f"Generated {nlp_count} NLP rows -> {nlp_path}")
    print(f"Generated {fin_count} Forecast/Risk rows -> {fin_path}")


if __name__ == "__main__":
    main()
