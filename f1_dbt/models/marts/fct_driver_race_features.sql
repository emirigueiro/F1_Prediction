with results as (

    select * from {{ ref('fct_race_results') }}

),

qualifying as (

    select
        race_id,
        driver_id,
        qualifying_position,
        best_qualifying_seconds,
        best_qualifying_seconds
            - min(best_qualifying_seconds) over (partition by race_id) as gap_to_pole_seconds
    from {{ ref('stg_qualifying') }}

),

base as (

    select
        r.result_id,
        r.race_id,
        r.season,
        r.race_round,
        r.race_date,
        r.driver_id,
        r.constructor_id,
        r.circuit_id,

        r.grid_position,
        q.qualifying_position,
        q.gap_to_pole_seconds,

        r.finish_position,
        r.points,
        r.is_dnf,
        r.is_podium,
        r.is_winner,
        false as is_upcoming

    from results as r
    left join qualifying as q
        on r.race_id = q.race_id
        and r.driver_id = q.driver_id

    union all

    -- La próxima carrera pasa por EXACTAMENTE las mismas ventanas que el histórico
    select
        result_id,
        race_id,
        season,
        race_round,
        race_date,
        driver_id,
        constructor_id,
        circuit_id,
        grid_position,
        qualifying_position,
        gap_to_pole_seconds,
        finish_position,
        points,
        is_dnf,
        is_podium,
        is_winner,
        true as is_upcoming
    from {{ ref('int_upcoming_entries') }}

),

-- Forma del piloto: solo carreras ANTERIORES (la macro excluye la fila actual)
driver_form as (

    select
        result_id,
        count(*) over (
            partition by driver_id
            order by season, race_round
            rows between unbounded preceding and 1 preceding
        )                                                                                   as driver_prior_races,
        {{ rolling_avg('finish_position', 'driver_id', 'season, race_round', 5) }}          as avg_finish_last5,
        {{ rolling_avg('points', 'driver_id', 'season, race_round', 5) }}                   as avg_points_last5,
        {{ rolling_avg('cast(is_podium as integer)', 'driver_id', 'season, race_round', 5) }} as podium_rate_last5,
        {{ rolling_avg('cast(is_dnf as integer)', 'driver_id', 'season, race_round', 5) }}  as dnf_rate_last5,
        {{ rolling_avg('finish_position', 'driver_id, circuit_id', 'season, race_round', 'unbounded') }}
                                                                                            as avg_finish_at_circuit
    from base

),

-- Forma del equipo: primero se agrega a UNA fila por equipo y carrera.
-- Si se aplicara la ventana directo sobre filas de piloto, el compañero de equipo
-- de la MISMA carrera entraría en la ventana (fuga de información).
constructor_races as (

    select
        constructor_id,
        race_id,
        season,
        race_round,
        avg(points)           as team_avg_points,
        avg(finish_position)  as team_avg_finish
    from base
    group by all

),

constructor_form as (

    select
        constructor_id,
        race_id,
        {{ rolling_avg('team_avg_points', 'constructor_id', 'season, race_round', 5) }} as team_avg_points_last5,
        {{ rolling_avg('team_avg_finish', 'constructor_id', 'season, race_round', 5) }} as team_avg_finish_last5
    from constructor_races

)

select
    b.result_id,
    b.race_id,
    b.season,
    b.race_round,
    b.race_date,
    b.driver_id,
    b.constructor_id,
    b.circuit_id,

    -- features: información disponible ANTES de la carrera
    b.grid_position,
    b.qualifying_position,
    b.gap_to_pole_seconds,
    d.driver_prior_races,
    d.avg_finish_last5,
    d.avg_points_last5,
    d.podium_rate_last5,
    d.dnf_rate_last5,
    d.avg_finish_at_circuit,
    c.team_avg_points_last5,
    c.team_avg_finish_last5,

    -- targets: lo que queremos predecir (NO usar como features)
    b.is_winner,
    b.is_podium,
    b.finish_position,

    b.is_upcoming

from base as b
inner join driver_form as d
    on b.result_id = d.result_id
left join constructor_form as c
    on b.constructor_id = c.constructor_id
    and b.race_id = c.race_id