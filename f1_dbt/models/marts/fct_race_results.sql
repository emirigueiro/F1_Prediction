with results as (

    select * from {{ ref('stg_results') }}

),

races as (

    select * from {{ ref('stg_races') }}

),

joined as (

    select
        res.result_id,
        res.race_id,
        res.driver_id,
        res.constructor_id,
        rac.circuit_id,

        res.season,
        res.race_round,
        res.race_date,
        rac.race_start_utc,

        res.grid_position,
        res.finish_position,
        res.finish_position_text,
        res.points,
        res.laps_completed,
        res.status,
        res.race_time_ms,
        res.fastest_lap_rank

    from results as res
    inner join races as rac
        on res.race_id = rac.race_id

)

select
    *,

    -- targets y banderas de negocio
    coalesce(finish_position = 1, false)                  as is_winner,
    coalesce(finish_position <= 3, false)                 as is_podium,
    coalesce(grid_position = 0, false)                    as started_from_pit_lane,
    not (
        status = 'Finished'
        or status like '+% Lap%'
        or status = 'Lapped'
    )                                                     as is_dnf

from joined