with source as (

    select * from {{ source('f1_raw', 'drivers') }}

),

renamed as (

    select
        driver_id,
        try_cast(permanent_number as integer)            as permanent_number,
        code                                             as driver_code,
        given_name,
        family_name,
        given_name || ' ' || family_name                 as full_name,
        try_cast(date_of_birth as date)                  as date_of_birth,
        nationality

    from source

)

select * from renamed