-- En la primera carrera de un piloto no hay historial previo:
-- sus features móviles deben ser NULL. Si no lo son, hay fuga de información.
select result_id
from {{ ref('fct_driver_race_features') }}
where driver_prior_races = 0
  and (
      avg_finish_last5 is not null
      or avg_points_last5 is not null
      or dnf_rate_last5 is not null
      or avg_finish_at_circuit is not null
  )