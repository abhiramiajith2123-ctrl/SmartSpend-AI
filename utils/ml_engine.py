"""ML & NLP model loader, text cleaner, and prediction helpers for SmartSpend AI."""

import json
import os
import re

import joblib
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ML_DIR = os.path.join(BASE_DIR, "ml")

NLP_MODEL_PATH = os.path.join(ML_DIR, "nlp_categorizer.joblib")
REGRESSOR_MODEL_PATH = os.path.join(ML_DIR, "expense_regressor.joblib")
CLASSIFIER_MODEL_PATH = os.path.join(ML_DIR, "shortfall_classifier.joblib")
METRICS_PATH = os.path.join(ML_DIR, "model_metrics.json")

FALLBACK_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "he",
    "in", "is", "it", "its", "of", "on", "or", "that", "the", "to", "was", "were",
    "will", "with", "this", "your", "my", "our", "via", "into", "per",
}

FORECAST_FEATURE_COLUMNS = [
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
]

_MODEL_CACHE = {}


def get_stopwords():
    """Return English stopwords from NLTK if available locally, else built-in fallback."""
    try:
        from nltk.corpus import stopwords

        return set(stopwords.words("english"))
    except (LookupError, ImportError, OSError):
        return FALLBACK_STOPWORDS


def clean_transaction_text(text):
    """Tokenize and remove stopwords cleanly without requiring online NLTK downloads."""
    raw = str(text or "").lower().strip()
    if not raw:
        return ""

    try:
        from nltk.tokenize import word_tokenize

        tokens = word_tokenize(raw)
    except (LookupError, ImportError, OSError):
        tokens = re.findall(r"[a-zA-Z0-9]+", raw)

    stops = get_stopwords()
    cleaned = [
        re.sub(r"[^a-z0-9]", "", tok)
        for tok in tokens
        if tok and tok not in stops
    ]
    cleaned = [tok for tok in cleaned if len(tok) >= 2]
    return " ".join(cleaned) if cleaned else raw


def _load_joblib(path, cache_key):
    """Load and cache a joblib artifact if it exists."""
    if cache_key not in _MODEL_CACHE and os.path.exists(path):
        _MODEL_CACHE[cache_key] = joblib.load(path)
    return _MODEL_CACHE.get(cache_key)


def get_model_metrics():
    """Load saved training evaluation metrics from ml/model_metrics.json."""
    if not os.path.exists(METRICS_PATH):
        return {}
    with open(METRICS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def predict_category(description):
    """Predict transaction category and confidence score for a description string."""
    cleaned = clean_transaction_text(description)
    if not cleaned:
        return {"category": "Other", "confidence": 0.0}

    model = _load_joblib(NLP_MODEL_PATH, "nlp")
    if model is None:
        return {"category": "Other", "confidence": 0.0}

    pred_cat = str(model.predict([cleaned])[0])
    confidence = 0.0
    if hasattr(model, "predict_proba"):
        probs = model.predict_proba([cleaned])[0]
        confidence = round(float(max(probs)), 4)

    return {"category": pred_cat, "confidence": confidence}


def build_feature_row(
    profile,
    prev_month_expense=0.0,
    rolling_3m_avg_expense=0.0,
    discretionary_spend=0.0,
    essential_spend=0.0,
):
    """Construct a typed single-row DataFrame matching training feature columns."""
    fixed_commitments = float(profile.get("rent", 0.0)) + float(profile.get("emis", 0.0)) + float(profile.get("fixed_bills", 0.0))

    # Cold-start safe defaults when a user has sparse history
    effective_essential = float(essential_spend or 0.0)
    if effective_essential <= 0 and fixed_commitments > 0:
        effective_essential = fixed_commitments

    effective_prev = float(prev_month_expense or 0.0)
    effective_rolling = float(rolling_3m_avg_expense or 0.0)
    if effective_rolling <= 0:
        effective_rolling = effective_prev if effective_prev > 0 else (effective_essential + float(discretionary_spend or 0.0))
    if effective_prev <= 0:
        effective_prev = effective_rolling

    data = {
        "monthly_income": float(profile.get("monthly_income", 0.0)),
        "other_income": float(profile.get("other_income", 0.0)),
        "rent": float(profile.get("rent", 0.0)),
        "emis": float(profile.get("emis", 0.0)),
        "fixed_bills": float(profile.get("fixed_bills", 0.0)),
        "dependants": int(profile.get("dependants", 0)),
        "current_savings": float(profile.get("current_savings", 0.0)),
        "prev_month_expense": effective_prev,
        "rolling_3m_avg_expense": effective_rolling,
        "discretionary_spend": float(discretionary_spend or 0.0),
        "essential_spend": effective_essential,
    }
    return pd.DataFrame([data], columns=FORECAST_FEATURE_COLUMNS)


def predict_expense_and_risk(
    profile,
    prev_month_expense=0.0,
    rolling_3m_avg_expense=0.0,
    discretionary_spend=0.0,
    essential_spend=0.0,
):
    """Predict next month's expense and shortfall risk probabilities."""
    features_df = build_feature_row(
        profile,
        prev_month_expense=prev_month_expense,
        rolling_3m_avg_expense=rolling_3m_avg_expense,
        discretionary_spend=discretionary_spend,
        essential_spend=essential_spend,
    )

    regressor = _load_joblib(REGRESSOR_MODEL_PATH, "regressor")
    classifier = _load_joblib(CLASSIFIER_MODEL_PATH, "classifier")

    total_income = float(profile.get("monthly_income", 0.0)) + float(profile.get("other_income", 0.0))

    if regressor is not None:
        predicted_expense = round(max(0.0, float(regressor.predict(features_df)[0])), 2)
    else:
        predicted_expense = round(float(features_df["rolling_3m_avg_expense"].iloc[0]), 2)

    risk_probs = {"Low": 0.0, "Medium": 0.0, "High": 0.0}
    if classifier is not None:
        risk_label = str(classifier.predict(features_df)[0])
        if hasattr(classifier, "predict_proba"):
            raw_probs = classifier.predict_proba(features_df)[0]
            for cls_name, prob in zip(classifier.classes_, raw_probs):
                risk_probs[str(cls_name)] = round(float(prob) * 100.0, 1)
    else:
        surplus = total_income - predicted_expense
        if surplus < 0:
            risk_label = "High"
            risk_probs = {"Low": 10.0, "Medium": 25.0, "High": 65.0}
        elif surplus < total_income * 0.15:
            risk_label = "Medium"
            risk_probs = {"Low": 20.0, "Medium": 60.0, "High": 20.0}
        else:
            risk_label = "Low"
            risk_probs = {"Low": 75.0, "Medium": 20.0, "High": 5.0}

    return {
        "predicted_expense": predicted_expense,
        "projected_net": round(total_income - predicted_expense, 2),
        "risk_label": risk_label,
        "risk_probs": risk_probs,
        "cold_start": float(rolling_3m_avg_expense or 0.0) <= 0 and float(prev_month_expense or 0.0) <= 0,
    }
