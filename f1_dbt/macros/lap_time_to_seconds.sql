{% macro lap_time_to_seconds(column_name) %}
    {#- Convierte tiempos "1:26.572" (m:ss.mmm) a segundos. Vacío o nulo -> NULL. -#}
    case
        when {{ column_name }} is null or {{ column_name }} = '' then null
        when {{ column_name }} like '%:%' then
            try_cast(split_part({{ column_name }}, ':', 1) as integer) * 60
            + try_cast(split_part({{ column_name }}, ':', 2) as double)
        else try_cast({{ column_name }} as double)
    end
{% endmacro %}