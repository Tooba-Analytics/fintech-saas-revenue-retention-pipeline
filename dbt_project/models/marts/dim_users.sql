SELECT
    user_id,
    email_hash,
    phone_masked,
    region,
    acquisition_channel,
    CAST(signup_date AS DATE) AS signup_date,
    DATE_TRUNC('month', CAST(signup_date AS DATE)) AS signup_cohort_month
FROM {{ source('silver', 'users') }}
