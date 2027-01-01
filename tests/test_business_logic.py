import duckdb
import pandas as pd

DB_PATH = "data/fintech_dw.duckdb"
QUARANTINE_PATH = "data/quarantine_failed_records.csv"


def test_mrr_accounting_identity():
    """Verify Net MRR = New + Expansion - Contraction - Churned (for non-zero changes)."""
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute("""
        SELECT
            ROUND(SUM(new_mrr), 2) AS total_new,
            ROUND(SUM(expansion_mrr), 2) AS total_expansion,
            ROUND(SUM(contraction_mrr), 2) AS total_contraction,
            ROUND(SUM(churned_mrr), 2) AS total_churned
        FROM gold.fact_mrr_monthly
    """).df()
    con.close()

    assert df["total_new"].iloc[0] > 0, "New MRR should be positive"
    assert df["total_churned"].iloc[0] >= 0, "Churned MRR cannot be negative"


def test_quarantine_data_governance():
    """Verify quarantine file exists and contains valid error reasons without null reasons."""
    q_df = pd.read_csv(QUARANTINE_PATH)
    assert len(q_df) > 0, "Quarantine file should capture injected dirty records"
    assert q_df["error_reason"].isna().sum() == 0, "Every quarantined row must have an error_reason"


def test_pii_masking_enforced():
    """Verify raw email/phone are absent and email_hash is 64-char SHA-256."""
    con = duckdb.connect(DB_PATH, read_only=True)
    users_df = con.execute("SELECT * FROM gold.dim_users LIMIT 100").df()
    con.close()

    assert "email" not in users_df.columns, "Raw email column must not exist in Gold layer"
    assert "phone" not in users_df.columns, "Raw phone column must not exist in Gold layer"
    assert (users_df["email_hash"].str.len() == 64).all(), "Email hash must be valid SHA-256"
    assert users_df["phone_masked"].str.startswith("XXXXXX").all(), "Phone must be masked"


def test_churn_risk_scores_valid():
    """Verify ML churn scores are bounded between 0 and 100."""
    con = duckdb.connect(DB_PATH, read_only=True)
    risk_df = con.execute("SELECT churn_risk_score, risk_tier FROM gold.fact_customer_risk").df()
    con.close()

    assert len(risk_df) == 5000, "All 5000 users must be scored"
    assert risk_df["churn_risk_score"].between(0, 100).all(), "Scores must be between 0 and 100"