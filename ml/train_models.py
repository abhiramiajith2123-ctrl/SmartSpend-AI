"""Train and evaluate SmartSpend AI's NLP, Regression, and Classification models."""

import json
import os
import sys

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from utils.ml_engine import (
    CLASSIFIER_MODEL_PATH,
    FORECAST_FEATURE_COLUMNS,
    METRICS_PATH,
    NLP_MODEL_PATH,
    REGRESSOR_MODEL_PATH,
    clean_transaction_text,
)

DATA_DIR = os.path.join(BASE_DIR, "data")


def train_nlp_categorizer():
    """Compare Logistic Regression vs Multinomial NB and save the winning pipeline."""
    df = pd.read_csv(os.path.join(DATA_DIR, "nlp_transactions.csv"))
    df["cleaned"] = df["description"].astype(str).apply(clean_transaction_text)

    X_train, X_test, y_train, y_test = train_test_split(
        df["cleaned"], df["category"], test_size=0.20, random_state=42, stratify=df["category"]
    )

    candidates = {
        "LogisticRegression": Pipeline(
            [
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
                ("clf", LogisticRegression(max_iter=1000, C=3.0, random_state=42)),
            ]
        ),
        "MultinomialNB": Pipeline(
            [
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
                ("clf", MultinomialNB(alpha=0.5)),
            ]
        ),
    }

    results = {}
    best_name = None
    best_model = None
    best_f1 = -1.0

    for name, pipeline in candidates.items():
        pipeline.fit(X_train, y_train)
        preds = pipeline.predict(X_test)
        metrics = {
            "accuracy": round(float(accuracy_score(y_test, preds)), 4),
            "precision": round(float(precision_score(y_test, preds, average="weighted", zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, preds, average="weighted", zero_division=0)), 4),
            "f1_score": round(float(f1_score(y_test, preds, average="weighted", zero_division=0)), 4),
        }
        results[name] = metrics
        if metrics["f1_score"] > best_f1:
            best_f1 = metrics["f1_score"]
            best_name = name
            best_model = pipeline

    joblib.dump(best_model, NLP_MODEL_PATH)
    return {
        "selected_model": best_name,
        "train_size": int(len(X_train)),
        "test_size": int(len(X_test)),
        "num_categories": int(df["category"].nunique()),
        "candidates": results,
        "accuracy": results[best_name]["accuracy"],
        "precision": results[best_name]["precision"],
        "recall": results[best_name]["recall"],
        "f1_score": results[best_name]["f1_score"],
    }


def train_forecast_and_risk_models():
    """Train RandomForestRegressor and RandomForestClassifier and return metrics."""
    df = pd.read_csv(os.path.join(DATA_DIR, "financial_forecast_risk.csv"))
    X = df[FORECAST_FEATURE_COLUMNS]
    y_reg = df["next_month_expense"]
    y_clf = df["shortfall_risk"]

    X_train_r, X_test_r, y_train_r, y_test_r = train_test_split(
        X, y_reg, test_size=0.20, random_state=42
    )
    reg = RandomForestRegressor(n_estimators=160, max_depth=14, random_state=42, n_jobs=-1)
    reg.fit(X_train_r, y_train_r)
    reg_preds = reg.predict(X_test_r)
    joblib.dump(reg, REGRESSOR_MODEL_PATH)

    reg_metrics = {
        "model": "RandomForestRegressor",
        "train_size": int(len(X_train_r)),
        "test_size": int(len(X_test_r)),
        "mae": round(float(mean_absolute_error(y_test_r, reg_preds)), 2),
        "r2": round(float(r2_score(y_test_r, reg_preds)), 4),
    }

    X_train_c, X_test_c, y_train_c, y_test_c = train_test_split(
        X, y_clf, test_size=0.20, random_state=42, stratify=y_clf
    )
    clf = RandomForestClassifier(
        n_estimators=160, max_depth=12, class_weight="balanced", random_state=42, n_jobs=-1
    )
    clf.fit(X_train_c, y_train_c)
    clf_preds = clf.predict(X_test_c)
    joblib.dump(clf, CLASSIFIER_MODEL_PATH)

    clf_metrics = {
        "model": "RandomForestClassifier",
        "train_size": int(len(X_train_c)),
        "test_size": int(len(X_test_c)),
        "classes": [str(c) for c in clf.classes_],
        "accuracy": round(float(accuracy_score(y_test_c, clf_preds)), 4),
        "precision": round(float(precision_score(y_test_c, clf_preds, average="weighted", zero_division=0)), 4),
        "recall": round(float(recall_score(y_test_c, clf_preds, average="weighted", zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_test_c, clf_preds, average="weighted", zero_division=0)), 4),
    }

    return reg_metrics, clf_metrics


def main():
    nlp_metrics = train_nlp_categorizer()
    reg_metrics, clf_metrics = train_forecast_and_risk_models()

    summary = {
        "nlp_categorizer": nlp_metrics,
        "expense_regressor": reg_metrics,
        "shortfall_classifier": clf_metrics,
    }
    with open(METRICS_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("Models trained and saved successfully:")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
