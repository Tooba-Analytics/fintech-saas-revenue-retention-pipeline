import duckdb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

DB_PATH = "data/fintech_dw.duckdb"


def build_churn_risk_model():
    print("1. Connecting to DuckDB Gold Star Schema...")
    con = duckdb.connect(DB_PATH)

    # Gold tables se har user ke liye behavioral features aur churn label nikalna
    query = """
    WITH user_metrics AS (
        SELECT
            f.user_id,
            u.region,
            u.acquisition_channel,
            COUNT(DISTINCT f.billing_month) AS tenure_months,
            AVG(f.login_count_30d) AS avg_monthly_logins,
            LAST(f.login_count_30d ORDER BY f.billing_month) AS latest_month_logins,
            SUM(CASE WHEN f.payment_status = 'failed' THEN 1 ELSE 0 END) AS failed_payment_count,
            LAST(f.net_mrr ORDER BY f.billing_month) AS current_mrr,
            MAX(CASE WHEN f.subscription_status = 'churned' THEN 1 ELSE 0 END) AS is_churned
        FROM gold.fact_mrr_monthly f
        JOIN gold.dim_users u ON f.user_id = u.user_id
        GROUP BY f.user_id, u.region, u.acquisition_channel
    )
    SELECT
        *,
        CASE
            WHEN avg_monthly_logins > 0
            THEN (avg_monthly_logins - latest_month_logins) / avg_monthly_logins
            ELSE 0.0
        END AS login_drop_ratio
    FROM user_metrics;
    """
    df = con.execute(query).df()

    print(f"2. Training Logistic Regression Churn Model on {len(df)} users...")
    features = ["tenure_months", "latest_month_logins", "login_drop_ratio", "failed_payment_count"]
    X = df[features].fillna(0)
    y = df["is_churned"]

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    model = LogisticRegression(random_state=42)
    model.fit(X_scaled, y)

    # Har user ke liye 0 se 100 tak Churn Risk Score calculate karein
    churn_probs = model.predict_proba(X_scaled)[:, 1]
    df["churn_risk_score"] = np.round(churn_probs * 100, 2)

    def assign_tier(score):
        if score >= 70:
            return "High Risk"
        elif score >= 35:
            return "Medium Risk"
        return "Low Risk"

    df["risk_tier"] = df["churn_risk_score"].apply(assign_tier)
    df["at_risk_mrr_inr"] = np.where(df["risk_tier"] == "High Risk", df["current_mrr"], 0.0)

    print("3. Saving predictions to DuckDB table gold.fact_customer_risk...")
    con.execute("CREATE SCHEMA IF NOT EXISTS gold;")
    con.execute("CREATE OR REPLACE TABLE gold.fact_customer_risk AS SELECT * FROM df;")

    # Summary print karein
    summary = con.execute("""
        SELECT
            risk_tier,
            COUNT(*) AS user_count,
            ROUND(SUM(at_risk_mrr_inr), 2) AS total_at_risk_mrr
        FROM gold.fact_customer_risk
        GROUP BY risk_tier
        ORDER BY user_count DESC;
    """).df()
    con.close()

    print("\n--- Phase 4 Complete: Churn Risk Summary ---")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    build_churn_risk_model()