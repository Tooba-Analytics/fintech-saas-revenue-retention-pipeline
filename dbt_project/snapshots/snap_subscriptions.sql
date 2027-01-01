{% snapshot snap_subscriptions %}

{{
    config(
      target_schema='snapshots',
      unique_key='user_id',
      strategy='check',
      check_cols=['plan_id', 'subscription_status'],
    )
}}

WITH latest_status AS (
    SELECT
        user_id,
        plan_id,
        subscription_status,
        billing_month,
        ROW_NUMBER() OVER (
            PARTITION BY user_id
            ORDER BY billing_month DESC, transaction_id DESC
        ) AS rn
    FROM {{ source('silver', 'subscriptions_payments') }}
)

SELECT
    user_id,
    plan_id,
    subscription_status,
    billing_month AS last_updated_month
FROM latest_status
WHERE rn = 1

{% endsnapshot %}