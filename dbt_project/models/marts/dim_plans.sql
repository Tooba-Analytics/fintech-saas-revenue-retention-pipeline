SELECT
    plan_id,
    plan_name,
    CAST(monthly_price_inr AS DOUBLE) AS monthly_price_inr,
    CAST(tier_level AS INTEGER) AS tier_level
FROM {{ source('silver', 'dim_plans_raw') }}
