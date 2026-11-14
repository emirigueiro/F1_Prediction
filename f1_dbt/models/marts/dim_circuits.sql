-- Un circuito puede cambiar de nombre con los años: nos quedamos con el más reciente.
select
    circuit_id,
    arg_max(circuit_name, race_date)       as circuit_name,
    arg_max(circuit_locality, race_date)   as circuit_locality,
    arg_max(circuit_country, race_date)    as circuit_country,
    arg_max(circuit_lat, race_date)        as circuit_lat,
    arg_max(circuit_long, race_date)       as circuit_long,
    min(season)                            as first_season,
    max(season)                            as last_season

from {{ ref('stg_races') }}
group by circuit_id