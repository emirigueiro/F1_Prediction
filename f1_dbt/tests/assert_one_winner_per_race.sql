-- Falla si alguna carrera tiene un número de ganadores distinto de 1.
select
    race_id,
    sum(case when is_winner then 1 else 0 end) as winners
from {{ ref('fct_race_results') }}
group by race_id
having sum(case when is_winner then 1 else 0 end) <> 1