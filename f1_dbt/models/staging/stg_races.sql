with source as (

    select * from {{ source('f1_raw', 'races') }}

),

renamed as (

    select
        concat_ws('-', season, round)                    as race_id,

        cast(season as integer)                          as season,
        cast(round as integer)                           as race_round,
        race_name,

        circuit_circuit_id                               as circuit_id,
        circuit_circuit_name                             as circuit_name,
        circuit_location_locality                        as circuit_locality,
        circuit_location_country                         as circuit_country,
        try_cast(circuit_location_lat as double)         as circuit_lat,
        try_cast(circuit_location_long as double)        as circuit_long,

        cast(date as date)                               as race_date,
        -- la API entrega la hora como "15:00:00Z" (UTC)
        try_cast(date || ' ' || replace("time", 'Z', '') as timestamp) as race_start_utc

    from source

)

select * from renamed