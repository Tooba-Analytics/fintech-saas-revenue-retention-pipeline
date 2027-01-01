{{
    config(
        materialized='incremental',
        unique_key='mrr_record_id'
    )
}}

WITH monthly_clean AS (
    SELECT
        transaction_id,
        user_id,
        plan_id,
        CAST(billing_month AS DATE) AS billing_month,
        CASE
            WHEN payment_status = 'success' AND subscription_status != 'churned'
            THEN CAST(amount_inr AS DOUBLE)
            ELSE 0.0
        END AS recognized_mrr,
        subscription_status,
        payment_status,
        login_count_30d
    FROM {{ source('silver', 'subscriptions_payments') }}
    {% if is_incremental() %}
      WHERE CAST(billing_month AS DATE) >= (SELECT MAX(billing_month) FROM {{ this }})
    {% endif %}
),

with_prev_mrr AS (
    SELECT
        *,
        LAG(recognized_mrr, 1, 0.0) OVER (
            PARTITION BY user_id
            ORDER BY billing_month
        ) AS prev_month_mrr
    FROM monthly_clean
)

SELECT
    user_id || '_' || CAST(billing_month AS VARCHAR) AS mrr_record_id,
    transaction_id,
    user_id,
    plan_id,
    billing_month,
    subscription_status,
    payment_status,
    login_count_30d,
    recognized_mrr AS net_mrr,
    prev_month_mrr,
    CASE WHEN prev_month_mrr = 0 AND recognized_mrr > 0 THEN recognized_mrr ELSE 0.0 END AS new_mrr,
    CASE WHEN prev_month_mrr > 0 AND recognized_mrr > prev_month_mrr THEN (recognized_mrr - prev_month_mrr) ELSE 0.0 END AS expansion_mrr,
    CASE WHEN prev_month_mrr > 0 AND recognized_mrr > 0 AND recognized_mrr < prev_month_mrr THEN (prev_month_mrr - recognized_mrr) ELSE 0.0 END AS contraction_mrr,
    CASE WHEN prev_month_mrr > 0 AND recognized_mrr = 0 THEN prev_month_mrr ELSE 0.0 END AS churned_mrr
FROM with_prev_mrr
