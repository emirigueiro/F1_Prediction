with source as (

    select * from {{ source('f1_raw', 'results') }}

),

renamed as (

    select
        concat_ws('-', season, round, driver_driver_id)  as result_id,
        concat_ws('-', season, round)                    as race_id,

        cast(season as integer)                          as season,
        cast(round as integer)                           as race_round,
        race_name,
        cast(date as date)                               as race_date,

        driver_driver_id                                 as driver_id,
        constructor_constructor_id                       as constructor_id,

        try_cast(grid as integer)                        as grid_position,   -- 0 = salida desde pits
        try_cast(position as integer)                    as finish_position,
        position_text                                    as finish_position_text,  -- R, D, W, etc.
        try_cast(points as double)                       as points,
        try_cast(laps as integer)                        as laps_completed,
        status,
        try_cast(time_millis as bigint)                  as race_time_ms,
        try_cast(fastest_lap_rank as integer)            as fastest_lap_rank

    from source

)

select * from renamed