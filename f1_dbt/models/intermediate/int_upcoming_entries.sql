-- Entradas de la PRÓXIMA carrera: una fila por piloto, con las mismas columnas que
-- usa fct_driver_race_features para las carreras ya corridas (resultados en NULL).

with races as (

    select * from {{ ref('stg_races') }}

),

results as (

    select * from {{ ref('stg_results') }}

),

-- Próxima carrera: la primera del calendario que aún no tiene resultados.
-- El filtro de fecha descarta carreras canceladas que quedaron en el calendario.
next_race as (

    select race_id, season, race_round, race_date, circuit_id
    from races
    where race_date >= current_date
      and not exists (select 1 from results where results.race_id = races.race_id)
    order by season, race_round
    limit 1

),

-- Caso 1 (post-clasificación): quienes clasificaron son la lista real de participantes.
qualified as (

    select
        q.driver_id,
        q.constructor_id,
        q.qualifying_position,
        q.best_qualifying_seconds
            - min(q.best_qualifying_seconds) over (partition by q.race_id) as gap_to_pole_seconds
    from {{ ref('stg_qualifying') }} as q
    inner join next_race as n
        on q.race_id = n.race_id

),

-- Caso 2 (pre-clasificación): se asume la misma alineación de la última carrera corrida.
last_lineup as (

    select driver_id, constructor_id
    from results
    where race_id = (
        select race_id
        from results
        where race_date < (select race_date from next_race)
        order by season desc, race_round desc
        limit 1
    )

),

entries as (

    select driver_id, constructor_id, qualifying_position, gap_to_pole_seconds
    from qualified

    union all

    select
        driver_id,
        constructor_id,
        cast(null as integer),
        cast(null as double)
    from last_lineup
    where not exists (select 1 from qualified)

)

select
    concat_ws('-', n.race_id, e.driver_id)  as result_id,
    n.race_id,
    n.season,
    n.race_round,
    n.race_date,
    e.driver_id,
    e.constructor_id,
    n.circuit_id,

    e.qualifying_position                   as grid_position,   -- aproximación: las sanciones pueden cambiar la parrilla
    e.qualifying_position,
    e.gap_to_pole_seconds,

    cast(null as integer)                   as finish_position,
    cast(null as double)                    as points,
    cast(null as boolean)                   as is_dnf,
    cast(null as boolean)                   as is_podium,
    cast(null as boolean)                   as is_winner

from next_race as n
cross join entries as e