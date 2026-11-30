{{ config(
    materialized='external',
    location='../data/training_features.parquet',
    format='parquet'
) }}

select * exclude (is_upcoming)
from {{ ref('fct_driver_race_features') }}
where not is_upcoming