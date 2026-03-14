{{ config(materialized='view') }}

select
  *,
  current_timestamp() as transformed_at
from {{ ref('stg_orders') }}
