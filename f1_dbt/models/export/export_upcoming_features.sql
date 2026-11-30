{{ config(
    materialized='external',
    location='../data/upcoming_features.parquet',
    format='parquet'
) }}

-- Entrada del modelo para la próxima carrera: sin las columnas target.
select * exclude (is_upcoming, is_winner, is_podium, finish_position)
from {{ ref('fct_driver_race_features') }}
where is_upcoming