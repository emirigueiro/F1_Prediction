with source as (

    select * from {{ source('f1_raw', 'qualifying') }}

),

renamed as (

    select
        concat_ws('-', season, round, driver_driver_id)  as qualifying_id,
        concat_ws('-', season, round)                    as race_id,

        cast(season as integer)                          as season,
        cast(round as integer)                           as race_round,

        driver_driver_id                                 as driver_id,
        constructor_constructor_id                       as constructor_id,

        try_cast(position as integer)                    as qualifying_position,
        {{ lap_time_to_seconds('q1') }}                  as q1_seconds,
        {{ lap_time_to_seconds('q2') }}                  as q2_seconds,
        {{ lap_time_to_seconds('q3') }}                  as q3_seconds

    from source

),

with_best as (

    select
        *,
        -- el mejor tiempo de la sesión (least ignora los nulos)
        least(q1_seconds, q2_seconds, q3_seconds)        as best_qualifying_seconds
    from renamed

)

select * from with_best