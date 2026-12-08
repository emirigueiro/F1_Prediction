# F1 Prediction

Pipeline de datos y modelo base para predecir el ganador de una carrera de Fórmula 1.

Es un **proyecto de aprendizaje con foco en dbt**: la ingesta, la transformación y el control de calidad de los datos pesan más que el modelo, que es deliberadamente simple. La idea es construir una base sólida (datos limpios, features sin fuga de información, tests) sobre la que después se pueda iterar en el modelado.

> Proyecto educativo. No está afiliado a Formula 1 y sus predicciones no son asesoramiento para apuestas.

## Qué hace

1. **Ingesta** (Python): descarga calendario, resultados, clasificación y pilotos desde la API de Jolpica-F1 y los guarda crudos en DuckDB.
2. **Transformación** (dbt): limpia los datos, arma dimensiones y hechos, y calcula features que usan solo información previa a cada carrera.
3. **Exportación**: deja dos archivos parquet, uno con el histórico para entrenar y otro con la próxima carrera.
4. **Modelado** (notebook): compara modelos contra reglas simples, evalúa por carrera y predice quién gana, con tablas y gráficos.

## Arquitectura

```mermaid
flowchart LR
    A["Jolpica-F1 API"] -->|"ingest/ingest_f1.py"| B[("DuckDB<br/>schema raw")]
    B --> C["staging<br/>stg_*"]
    C --> D["intermediate<br/>int_upcoming_entries"]
    C --> E["marts<br/>dim_* · fct_*"]
    D --> E
    E --> F["export<br/>archivos parquet"]
    F --> G["Notebook<br/>modelo y predicción"]
```

Todo vive en un único archivo DuckDB (`data/f1.duckdb`) con dos esquemas:

- `raw`: tablas cargadas por el script de Python.
- `main`: vistas y tablas creadas por dbt.

dbt solo hace la **T** de ELT: la extracción y la carga las hace el script de ingesta, por eso el esquema `raw` tiene que existir antes de correr dbt.

## Stack

| Componente | Uso |
|---|---|
| Python | Ingesta y modelado |
| [DuckDB](https://duckdb.org/) | Base de datos analítica embebida (un archivo, sin servidor) |
| [dbt-core](https://docs.getdbt.com/) + `dbt-duckdb` | Transformaciones, tests y documentación |
| scikit-learn | Regresión logística y gradient boosting |
| matplotlib | Gráficos del notebook |
| [Jolpica-F1](https://github.com/jolpica/jolpica-f1) | Fuente de datos (sucesora de la API Ergast, ya discontinuada) |

## Estructura del repositorio

```
F1_Prediction/
├── data/                    # f1.duckdb y parquet exportados (no se versionan)
├── ingest/
│   └── ingest_f1.py         # Jolpica API → DuckDB (esquema raw)
├── f1_dbt/                  # proyecto dbt (se ejecuta siempre desde acá)
│   ├── dbt_project.yml
│   ├── profiles.yml         # apunta a ../data/f1.duckdb
│   ├── macros/              # lap_time_to_seconds, rolling_avg
│   ├── models/
│   │   ├── staging/         # un modelo por tabla raw (vistas)
│   │   ├── intermediate/    # lógica de la próxima carrera (vista)
│   │   ├── marts/           # dimensiones, hechos y features (tablas)
│   │   └── export/          # salida a parquet
│   └── tests/               # tests singulares
├── ml/
│   └── 01_baseline.ipynb    # evaluación, gráficos y predicción
├── requirements.txt
└── README.md
```

## Puesta en marcha

### Requisitos

- Python 3.10 o superior
- dbt 1.10 o superior (los unit tests requieren 1.8+ y la sintaxis `arguments:` de los tests, 1.10+). Probado con dbt-core 1.12 y dbt-duckdb 1.11.

### Instalación

```bash
git clone https://github.com/<tu-usuario>/F1_Prediction.git
cd F1_Prediction

python -m venv .venv
source .venv/bin/activate          # Windows (PowerShell): .venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

En Windows, si `python` no se reconoce, usa `py` en su lugar.

### 1. Ingesta

Desde la raíz del repo:

```bash
python ingest/ingest_f1.py
```

Por defecto carga desde 2018 hasta el año actual. Opciones:

| Opción | Descripción |
|---|---|
| `--start-season` / `--end-season` | Rango de temporadas |
| `--endpoints races results qualifying drivers` | Qué tablas cargar |
| `--force` | Recargar también las temporadas ya cargadas |
| `--db` | Ruta del archivo DuckDB (por defecto `data/f1.duckdb`) |

La carga es **idempotente**: las temporadas ya cargadas se omiten y solo se vuelve a descargar la última, de modo que se puede repetir después de cada fin de semana de carrera. El script respeta los límites de la API con pausas entre requests y reintentos ante errores 429/5xx.

Los datos llegan **crudos**: todas las columnas como `VARCHAR`, nombres en `snake_case` y una columna `_ingested_at`. Los tipos y renombres se resuelven en dbt.

### 2. Transformación con dbt

```bash
cd f1_dbt
dbt build
```

`dbt build` ejecuta modelos, tests y unit tests en orden de dependencias. Siempre se corre desde `f1_dbt/`: el `profiles.yml` incluido usa la ruta relativa `../data/f1.duckdb` y, como DuckDB local no usa credenciales, es seguro versionarlo.

Al terminar quedan dos archivos en `data/`:

- `training_features.parquet`: histórico con features y targets.
- `upcoming_features.parquet`: la próxima carrera, sin targets (vacío si no hay una próxima carrera en los datos).

### 3. Notebook

Abre `ml/01_baseline.ipynb` (VS Code o Jupyter) y ejecuta todas las celdas.

> DuckDB admite un solo proceso escritor. Cierra cualquier conexión abierta a `f1.duckdb` (notebooks, DBeaver, etc.) antes de correr la ingesta o dbt.

## Rutina después de cada carrera

```bash
python ingest/ingest_f1.py
cd f1_dbt && dbt build
```

y volver a ejecutar el notebook. El modelo `int_upcoming_entries` depende de la fecha en que se ejecuta (`current_date`), así que conviene refrescar antes de predecir.

## El proyecto dbt

Al momento de escribir este README: 11 modelos, 40 tests de datos y 1 unit test.

| Capa | Modelo | Materialización | Descripción |
|---|---|---|---|
| staging | `stg_races` | vista | Calendario, incluyendo carreras futuras de la temporada en curso |
| staging | `stg_results` | vista | Una fila por piloto y carrera: parrilla, posición, puntos, estado |
| staging | `stg_qualifying` | vista | Clasificación con tiempos de Q1, Q2 y Q3 en segundos |
| staging | `stg_drivers` | vista | Pilotos |
| intermediate | `int_upcoming_entries` | vista | Pilotos de la próxima carrera (ver más abajo) |
| marts | `dim_drivers`, `dim_circuits` | tabla | Dimensiones |
| marts | `fct_race_results` | tabla | Hecho con *contract* de tipos y banderas de negocio (ganador, podio, abandono) |
| marts | `fct_driver_race_features` | tabla | Features y targets, una fila por piloto y carrera |
| export | `export_training_features`, `export_upcoming_features` | external (parquet) | Salida hacia el modelado |

### Macros

- `lap_time_to_seconds(columna)`: convierte tiempos `1:26.572` a segundos.
- `rolling_avg(expresión, partición, orden, n)`: promedio móvil de las **N filas anteriores**, excluyendo siempre la fila actual.

### Tests

| Tipo | Qué verifica |
|---|---|
| Genéricos (`unique`, `not_null`, `relationships`) | Claves únicas y que resultados y clasificaciones apunten a carreras y pilotos existentes |
| `assert_points_non_negative` | Los puntos nunca son negativos |
| `assert_one_winner_per_race` | Cada carrera tiene exactamente un ganador |
| `assert_no_history_leakage` | En la primera carrera de un piloto las features móviles son `NULL` (no hay pasado) |
| `assert_single_upcoming_race` | Hay como máximo una próxima carrera |
| Unit test `test_rolling_features_exclude_current_race` | Con filas inventadas, la media móvil usa solo carreras anteriores, también en la fila de la próxima carrera |

### Conceptos de dbt que se practican

`source()` y `ref()` · capas staging / intermediate / marts · materializaciones (vista, tabla, `external`) · tests genéricos y singulares · tests con `where` · unit tests · model contracts · macros con Jinja · configuración por carpeta en `dbt_project.yml` · documentación con `dbt docs`.

## Features y prevención de fuga de información

El mayor riesgo de un modelo así es que una feature de una carrera use datos de esa misma carrera. Se previene en cuatro puntos:

1. **Ventanas que excluyen la fila actual.** La macro `rolling_avg` usa `rows between N preceding and 1 preceding`, una regla escrita una sola vez.
2. **Forma del equipo en dos pasos.** Cada carrera tiene dos filas por equipo. Si la ventana se aplicara directamente, el compañero de equipo de *la misma carrera* entraría en el promedio. Por eso primero se agrega a una fila por equipo y carrera, y recién después se aplica la ventana.
3. **Mismas ventanas para el histórico y la próxima carrera.** La próxima carrera entra al modelo de features como una fila más, sin resultados. Así el entrenamiento y la predicción usan exactamente la misma lógica.
4. **Tests.** Un test singular y un unit test comprueban que las features móviles solo ven el pasado.

| Feature | Disponible | Descripción |
|---|---|---|
| `driver_prior_races` | pre-quali | Carreras previas del piloto en los datos |
| `avg_finish_last5`, `avg_points_last5` | pre-quali | Forma del piloto en sus últimas 5 carreras |
| `podium_rate_last5`, `dnf_rate_last5` | pre-quali | Tasa de podios y de abandonos en las últimas 5 |
| `avg_finish_at_circuit` | pre-quali | Promedio histórico del piloto en ese circuito |
| `team_avg_points_last5`, `team_avg_finish_last5` | pre-quali | Forma del equipo |
| `grid_position`, `qualifying_position`, `gap_to_pole_seconds` | post-quali | Parrilla, posición y distancia a la pole |

**Targets:** `is_winner` (el principal), `is_podium` y `finish_position`.

### La próxima carrera

`int_upcoming_entries` elige como próxima carrera la primera del calendario con fecha igual o posterior a hoy y sin resultados (el filtro de fecha descarta carreras canceladas que sigan en el calendario). Según lo que haya disponible:

- **Antes de la clasificación:** se asume la alineación de la última carrera corrida y las features de clasificación quedan vacías.
- **Después de la clasificación:** los pilotos que clasificaron son la lista real de participantes.

## Modelado y evaluación

El notebook `ml/01_baseline.ipynb` compara:

- **Reglas simples:** gana el que sale en la pole, el de mejor forma reciente o el del equipo en mejor forma.
- **Modelos:** regresión logística y gradient boosting (`HistGradientBoostingClassifier`), cada uno con dos conjuntos de features: *pre-quali* y *post-quali*.

**Separación temporal.** Nunca se mezclan temporadas al azar: se entrena con el pasado, se valida en la penúltima temporada y se hace un hold-out en la más reciente.

**Métricas por carrera**, porque la pregunta real es "¿quién gana *esta* carrera?":

- Acierta al ganador.
- Ganador en el top 3.
- Log-loss por carrera, calculado con la probabilidad asignada al ganador real, normalizada para que sume 100% entre los pilotos de la carrera. Repartir al azar entre ~20 pilotos da ≈ 3.0; menor es mejor.

El notebook incluye tablas comparativas, gráficos de barras, un gráfico carrera por carrera, importancia de variables, un backtest de la última carrera y la predicción de la próxima.

## Resultados

<!-- Completar después de ejecutar el notebook con los datos reales: agregar capturas de los gráficos
     (comparación de modelos, carrera por carrera) y una conclusión breve. -->

Los resultados se ven al ejecutar el notebook. Para que GitHub los muestre sin necesidad de correrlo, se puede versionar el notebook con sus salidas.

## Limitaciones conocidas

- **Pocos datos:** unas 20 a 24 carreras por temporada. Con tan pocas carreras, las diferencias entre modelos son ruidosas.
- **Cambio de reglamento en 2026:** el historial previo es menos representativo de la jerarquía actual de equipos. El hold-out de la última temporada mide justamente esto.
- **Parrilla aproximada:** se usa la posición de clasificación como parrilla; las sanciones pueden cambiarla.
- **Pilotos sustitutos:** antes de la clasificación solo se conoce la alineación de la carrera anterior.
- **Las ventanas cruzan temporadas:** la forma no se reinicia al comenzar el año.
- **Probabilidades sin calibrar:** con pocos datos suelen salir demasiado extremas.
- **Dependencia de la API:** los resultados pueden tardar en publicarse tras una carrera y la API tiene límites de uso.

## Roadmap

- [ ] Calibración de probabilidades
- [ ] Validación walk-forward carrera por carrera
- [ ] Features de forma dentro de la temporada en curso
- [ ] `source freshness` en dbt usando `_ingested_at`
- [ ] Publicar la documentación de dbt (`dbt docs`)
- [ ] Automatizar el flujo completo (script o GitHub Actions)
- [ ] Probar un modelo de ranking en lugar de clasificación binaria

## Fuente de datos

Datos de [Jolpica-F1](https://github.com/jolpica/jolpica-f1), la API que continúa el trabajo de Ergast. Consulta sus condiciones de uso y sus límites antes de ejecutar cargas grandes. Este proyecto no redistribuye los datos: cada persona los descarga con el script de ingesta.

## Licencia

Pendiente de definir.
