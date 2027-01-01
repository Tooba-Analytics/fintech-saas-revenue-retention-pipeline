import hashlib
import os
import random
from datetime import datetime, timedelta
import duckdb
from faker import Faker
import numpy as np
import pandas as pd

# Reproducibility ke liye seed set karein
fake = Faker("en_IN")
Faker.seed(42)
np.random.seed(42)
random.seed(42)

# Folders ensure karein
os.makedirs("data", exist_ok=True)
DB_PATH = "data/fintech_dw.duckdb"
QUARANTINE_PATH = "data/quarantine_failed_records.csv"


def hash_pii(value: str) -> str:
    """Email ko SHA-256 me hash karta hai."""
    if pd.isna(value) or value == "":
        return None
    return hashlib.sha256(str(value).strip().lower().encode("utf-8")).hexdigest()


def mask_phone(phone: str) -> str:
    """Phone number ko XXXXXX1234 format me mask karta hai."""
    if pd.isna(phone) or len(str(phone)) < 4:
        return "XXXXXXXXXX"
    digits = "".join(filter(str.isdigit, str(phone)))
    if len(digits) < 4:
        return "XXXXXXXXXX"
    return "XXXXXX" + digits[-4:]


def generate_plans() -> pd.DataFrame:
    return pd.DataFrame([
        {
            "plan_id": "PLN_FREE",
            "plan_name": "Free",
            "monthly_price_inr": 0.0,
            "tier_level": 1,
        },
        {
            "plan_id": "PLN_PRO",
            "plan_name": "Pro",
            "monthly_price_inr": 2000.0,
            "tier_level": 2,
        },
        {
            "plan_id": "PLN_ENT",
            "plan_name": "Enterprise",
            "monthly_price_inr": 8000.0,
            "tier_level": 3,
        },
    ])


def generate_users(n_users: int = 5000) -> pd.DataFrame:
    regions = ["North", "South", "West", "East"]
    channels = ["Organic Search", "LinkedIn Ads", "Referral", "Direct", "Partner"]
    start_date = datetime(2025, 1, 1)

    users = []
    for i in range(1, n_users + 1):
        signup_offset = random.randint(0, 650)
        users.append({
            "user_id": f"USR_{i:05d}",
            "full_name": fake.name(),
            "email": fake.unique.email(),
            "phone": fake.phone_number(),
            "region": random.choices(regions, weights=[0.35, 0.30, 0.25, 0.10])[0],
            "acquisition_channel": random.choice(channels),
            "signup_date": (start_date + timedelta(days=signup_offset)).strftime("%Y-%m-%d"),
        })
    return pd.DataFrame(users)


def generate_subscriptions_and_payments(users_df: pd.DataFrame, plans_df: pd.DataFrame) -> pd.DataFrame:
    plan_prices = dict(zip(plans_df["plan_id"], plans_df["monthly_price_inr"]))
    plan_ids = ["PLN_FREE", "PLN_PRO", "PLN_ENT"]
    records = []
    txn_counter = 100000

    for _, user in users_df.iterrows():
        signup_dt = datetime.strptime(user["signup_date"], "%Y-%m-%d")
        current_plan = random.choices(plan_ids, weights=[0.45, 0.40, 0.15])[0]
        active = True

        # Har user ke liye signup se lekar 24 mahine (Dec 2026) tak monthly billing
        current_dt = signup_dt.replace(day=1)
        end_dt = datetime(2026, 12, 1)

        while current_dt <= end_dt and active:
            txn_counter += 1
            # Plan upgrade / downgrade / churn simulation
            roll = random.random()
            status = "active"

            if current_dt > signup_dt.replace(day=1):
                if roll < 0.05:  # 5% monthly churn
                    status = "churned"
                    active = False
                elif roll < 0.12 and current_plan == "PLN_FREE":
                    current_plan = "PLN_PRO"
                    status = "upgraded"
                elif roll < 0.16 and current_plan == "PLN_PRO":
                    current_plan = "PLN_ENT"
                    status = "upgraded"
                elif roll < 0.18 and current_plan == "PLN_ENT":
                    current_plan = "PLN_PRO"
                    status = "downgraded"

            amount = plan_prices[current_plan] if status != "churned" else 0.0
            payment_status = "success"
            if amount > 0 and random.random() < 0.07:
                payment_status = "failed"

            records.append({
                "transaction_id": f"TXN_{txn_counter}",
                "user_id": user["user_id"],
                "plan_id": current_plan,
                "billing_month": current_dt.strftime("%Y-%m-%d"),
                "amount_inr": amount,
                "subscription_status": status,
                "payment_status": payment_status,
                "login_count_30d": random.randint(0, 3) if status == "churned" else random.randint(2, 45),
            })

            # Next month
            if current_dt.month == 12:
                current_dt = current_dt.replace(year=current_dt.year + 1, month=1)
            else:
                current_dt = current_dt.replace(month=current_dt.month + 1)

    return pd.DataFrame(records)


def inject_dirty_data(df: pd.DataFrame, dirty_ratio: float = 0.05) -> pd.DataFrame:
    """5% kharab records inject karta hai testing aur governance ke liye."""
    df = df.copy()
    n_dirty = int(len(df) * dirty_ratio)
    dirty_indices = np.random.choice(df.index, size=n_dirty, replace=False)

    quarter = n_dirty // 4
    # 1. Negative payment amounts
    df.loc[dirty_indices[:quarter], "amount_inr"] = -999.0
    # 2. Missing user_id
    df.loc[dirty_indices[quarter : 2 * quarter], "user_id"] = None
    # 3. Invalid subscription status
    df.loc[dirty_indices[2 * quarter : 3 * quarter], "subscription_status"] = "unknown_err"
    # 4. Duplicate transaction_ids
    dup_rows = df.loc[dirty_indices[3 * quarter :]].copy()
    df = pd.concat([df, dup_rows], ignore_index=True)

    return df.sample(frac=1, random_state=42).reset_index(drop=True)


def run_governance_and_load():
    print("1. Generating realistic Fintech SaaS data...")
    plans_df = generate_plans()
    raw_users_df = generate_users(n_users=5000)
    raw_txns_df = generate_subscriptions_and_payments(raw_users_df, plans_df)

    print("2. Injecting 5% dirty data into Bronze transactions...")
    bronze_txns_df = inject_dirty_data(raw_txns_df, dirty_ratio=0.05)

    print("3. Applying PII Masking (SHA-256 Email + Masked Phone)...")
    silver_users_df = raw_users_df.copy()
    silver_users_df["email_hash"] = silver_users_df["email"].apply(hash_pii)
    silver_users_df["phone_masked"] = silver_users_df["phone"].apply(mask_phone)
    # Raw PII columns drop kar rahe hain Silver layer me
    silver_users_df = silver_users_df.drop(columns=["full_name", "email", "phone"])

    print("4. Splitting Clean vs. Quarantine records...")
    valid_statuses = {"active", "upgraded", "downgraded", "churned"}
    reasons = []

    is_dup = bronze_txns_df.duplicated(subset=["transaction_id"], keep="first")
    for idx, row in bronze_txns_df.iterrows():
        row_reasons = []
        if is_dup.loc[idx]:
            row_reasons.append("DUPLICATE_TRANSACTION_ID")
        if pd.isna(row["user_id"]) or str(row["user_id"]).strip() == "":
            row_reasons.append("MISSING_USER_ID")
        if pd.isna(row["amount_inr"]) or row["amount_inr"] < 0:
            row_reasons.append("NEGATIVE_AMOUNT")
        if row["subscription_status"] not in valid_statuses:
            row_reasons.append("INVALID_STATUS")
        reasons.append(";".join(row_reasons) if row_reasons else "")

    bronze_txns_df["error_reason"] = reasons

    quarantine_df = bronze_txns_df[bronze_txns_df["error_reason"] != ""].copy()
    silver_txns_df = bronze_txns_df[bronze_txns_df["error_reason"] == ""].drop(columns=["error_reason"]).copy()

    # Quarantine CSV save karein
    quarantine_df.to_csv(QUARANTINE_PATH, index=False)

    print("5. Loading clean Silver tables into DuckDB...")
    con = duckdb.connect(DB_PATH)
    con.execute("CREATE SCHEMA IF NOT EXISTS silver;")
    con.execute("CREATE OR REPLACE TABLE silver.dim_plans_raw AS SELECT * FROM plans_df;")
    con.execute("CREATE OR REPLACE TABLE silver.users AS SELECT * FROM silver_users_df;")
    con.execute("CREATE OR REPLACE TABLE silver.subscriptions_payments AS SELECT * FROM silver_txns_df;")
    con.close()

    print("\n--- Phase 2 Complete ---")
    print(f"Total Bronze Transactions : {len(bronze_txns_df)}")
    print(f"Clean Silver Transactions : {len(silver_txns_df)}")
    print(f"Quarantined Records       : {len(quarantine_df)} -> Saved to {QUARANTINE_PATH}")
    print(f"DuckDB Warehouse Ready    : {DB_PATH}")


if __name__ == "__main__":
    run_governance_and_load()