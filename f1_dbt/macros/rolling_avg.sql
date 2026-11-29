{% macro rolling_avg(expression, partition_by, order_by, n_rows) %}
    {#- Promedio móvil de las N filas ANTERIORES (excluye siempre la fila actual).
        Con n_rows = 'unbounded' promedia todo el historial previo. -#}
    avg({{ expression }}) over (
        partition by {{ partition_by }}
        order by {{ order_by }}
        rows between {{ n_rows }} preceding and 1 preceding
    )
{% endmacro %}