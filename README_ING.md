# F1 Prediction

Data pipeline and baseline model for predicting the winner of a Formula 1 race.

This is a **learning project focused on dbt**: data ingestion, transformation, and quality control matter more than the model, which is deliberately simple. The goal is to build a solid foundation (clean data, leakage-free features, tests) that can later support further modeling iterations.

> Educational project. It is not affiliated with Formula 1, and its predictions do not constitute betting advice.

## What it does

1. **Ingestion** (Python): downloads the calendar, results, qualifying sessions, and drivers from the Jolpica-F1 API and stores the raw data in DuckDB.
2. **Transformation** (dbt): cleans the data, creates dimensions and facts, and calculates features that use only information available before each race.
3. **Export**: produces two Parquet files: one with the training history and one with the upcoming race.
4. **Modeling** (notebook): compares models against simple rules, evaluates results by race, and predicts the winner using tables and charts.

## Architecture

```mermaid
flowchart LR
    A["Jolpica-F1 API"] -->|"ingest/ingest_f1.py"| B[("DuckDB<br/>schema raw")]
    B --> C["staging<br/>stg_*"]
    C --> D["intermediate<br/>int_upcoming_entries"]
    C --> E["marts<br/>dim_* · fct_*"]
    D --> E
    E --> F["export<br/>Parquet files"]
    F --> G["Notebook<br/>model and prediction"]
```

Everything is stored in a single DuckDB file (`data/f1.duckdb`) with two schemas:

- `raw`: tables loaded by the Python script.
- `main`: views and tables created by dbt.

dbt performs only the **T** in ELT: extraction and loading are handled by the ingestion script, so the `raw` schema must exist before dbt is run.

## Stack

| Component | Usage |
|---|---|
| Python | Ingestion and modeling |
| [DuckDB](https://duckdb.org/) | Embedded analytical database (one file, no server) |
| [dbt-core](https://docs.getdbt.com/) + `dbt-duckdb` | Transformations, tests, and documentation |
| scikit-learn | Logistic regression and gradient boosting |
| matplotlib | Notebook charts |
| [Jolpica-F1](https://github.com/jolpica/jolpica-f1) | Data source (successor to the discontinued Ergast API) |

## Repository structure

```
F1_Prediction/
├── data/                    # f1.duckdb and exported Parquet files (not versioned)
├── ingest/
│   └── ingest_f1.py         # Jolpica API → DuckDB (raw schema)
├── f1_dbt/                  # dbt project (always run from here)
│   ├── dbt_project.yml
│   ├── profiles.yml         # points to ../data/f1.duckdb
│   ├── macros/              # lap_time_to_seconds, rolling_avg
│   ├── models/
│   │   ├── staging/         # one model per raw table (views)
│   │   ├── intermediate/    # upcoming-race logic (view)
│   │   ├── marts/           # dimensions, facts, and features (tables)
│   │   └── export/          # Parquet output
│   └── tests/               # singular tests
├── ml/
│   └── 01_baseline.ipynb    # evaluation, charts, and prediction
├── requirements.txt
└── README.md
```

## Getting started

### Requirements

- Python 3.10 or later
- dbt 1.10 or later (unit tests require 1.8+, and test syntax using `arguments:` requires 1.10+). Tested with dbt-core 1.12 and dbt-duckdb 1.11.

### Installation

```bash
git clone https://github.com/<your-user>/F1_Prediction.git
cd F1_Prediction

python -m venv .venv
source .venv/bin/activate          # Windows (PowerShell): .venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

On Windows, if `python` is not recognized, use `py` instead.

### 1. Ingestion

Run this from the repository root:

```bash
python ingest/ingest_f1.py
```

By default, it loads data from 2018 through the current year. Options:

| Option | Description |
|---|---|
| `--start-season` / `--end-season` | Season range |
| `--endpoints races results qualifying drivers` | Tables to load |
| `--force` | Reload seasons that are already loaded |
| `--db` | DuckDB file path (default: `data/f1.duckdb`) |

Loading is **idempotent**: already-loaded seasons are skipped, and only the latest season is downloaded again, allowing the script to be repeated after each race weekend. It respects API limits with pauses between requests and retries for 429/5xx errors.

The data is loaded **raw**: every column remains a `VARCHAR`, names use `snake_case`, and an `_ingested_at` column is added. Data types and renaming are handled in dbt.

### 2. Transformation with dbt

```bash
cd f1_dbt
dbt build
```

`dbt build` executes models, tests, and unit tests in dependency order. It must always be run from `f1_dbt/`: the included `profiles.yml` uses the relative path `../data/f1.duckdb` and is safe to version because local DuckDB does not require credentials.

At completion, two files are created in `data/`:

- `training_features.parquet`: historical rows with features and targets.
- `upcoming_features.parquet`: the upcoming race, without targets (empty if no future race is available in the data).

### 3. Notebook

Open `ml/01_baseline.ipynb` in VS Code or Jupyter and run all cells.

> DuckDB supports only one writer process. Close every open connection to `f1.duckdb` (notebooks, DBeaver, and others) before running ingestion or dbt.

## Routine after each race

```bash
python ingest/ingest_f1.py
cd f1_dbt && dbt build
```

Then rerun the notebook. The `int_upcoming_entries` model depends on the execution date (`current_date`), so it should be refreshed before making a prediction.

## The dbt project

As documented in this README: 11 models, 40 data tests, and 1 unit test.

| Layer | Model | Materialization | Description |
|---|---|---|---|
| staging | `stg_races` | view | Calendar, including future races in the current season |
| staging | `stg_results` | view | One row per driver and race: grid, position, points, status |
| staging | `stg_qualifying` | view | Qualifying times for Q1, Q2, and Q3 in seconds |
| staging | `stg_drivers` | view | Drivers |
| intermediate | `int_upcoming_entries` | view | Drivers for the upcoming race (see below) |
| marts | `dim_drivers`, `dim_circuits` | table | Dimensions |
| marts | `fct_race_results` | table | Fact table with a type contract and business flags (winner, podium, retirement) |
| marts | `fct_driver_race_features` | table | Features and targets, one row per driver and race |
| export | `export_training_features`, `export_upcoming_features` | external (Parquet) | Output for modeling |

### Macros

- `lap_time_to_seconds(column)`: converts times such as `1:26.572` to seconds.
- `rolling_avg(expression, partition, order, n)`: rolling average of the **N previous rows**, always excluding the current row.

### Tests

| Type | What it verifies |
|---|---|
| Generic (`unique`, `not_null`, `relationships`) | Unique keys and that results and qualifying records point to existing races and drivers |
| `assert_points_non_negative` | Points are never negative |
| `assert_one_winner_per_race` | Every race has exactly one winner |
| `assert_no_history_leakage` | On a driver's first race, rolling features are `NULL` (no historical data exists) |
| `assert_single_upcoming_race` | There is at most one upcoming race |
| Unit test `test_rolling_features_exclude_current_race` | With synthetic rows, the rolling average uses only previous races, including the upcoming-race row |

### dbt concepts practiced

`source()` and `ref()` · staging / intermediate / marts layers · materializations (view, table, `external`) · generic and singular tests · tests with `where` · unit tests · model contracts · Jinja macros · folder configuration in `dbt_project.yml` · documentation with `dbt docs`

## Features and leakage prevention

The main risk in a model like this is using feature data from the race itself. It is prevented at four points:

1. **Windows exclude the current row.** The `rolling_avg` macro uses `rows between N preceding and 1 preceding`, defined once and reused consistently.
2. **Team form uses a two-step calculation.** Each race has two rows per team. Applying the window directly would include a teammate from the same race. Instead, the data is aggregated to one row per team and race before applying the window.
3. **The same windows are used for history and the upcoming race.** The upcoming race is included in the feature model as an additional row without results. Training and prediction therefore use the exact same logic.
4. **Tests.** A singular test and a unit test verify that rolling features only see the past.

| Feature | Available | Description |
|---|---|---|
| `driver_prior_races` | pre-qualifying | Driver's previous races present in the dataset |
| `avg_finish_last5`, `avg_points_last5` | pre-qualifying | Driver form over the last 5 races |
| `podium_rate_last5`, `dnf_rate_last5` | pre-qualifying | Podium and retirement rates over the last 5 races |
| `avg_finish_at_circuit` | pre-qualifying | Driver's historical average at the circuit |
| `team_avg_points_last5`, `team_avg_finish_last5` | pre-qualifying | Team form |
| `grid_position`, `qualifying_position`, `gap_to_pole_seconds` | post-qualifying | Grid, qualifying position, and gap to pole |

**Targets:** `is_winner` (primary), `is_podium`, and `finish_position`.

### The upcoming race

`int_upcoming_entries` selects the first race in the calendar with a date on or after today and no results (the date filter excludes cancelled races that remain in the calendar). Depending on availability:

- **Before qualifying:** it assumes the lineup from the last completed race and leaves qualifying features empty.
- **After qualifying:** it uses the drivers who qualified as the actual entry list.

## Modeling and evaluation

The `ml/01_baseline.ipynb` notebook compares:

- **Simple rules:** starting from pole, strongest recent form, or strongest recent team form.
- **Models:** logistic regression and gradient boosting (`HistGradientBoostingClassifier`), each with two feature sets: *pre-qualifying* and *post-qualifying*.

**Temporal split.** Seasons are never shuffled randomly: the model trains on the past, validates on the penultimate season, and performs a holdout on the most recent season.

**Race-level metrics**, because the real question is "who wins *this* race?":

- Correct winner.
- Winner in the top 3.
- Race-level log-loss, calculated from the probability assigned to the actual winner and normalized to sum to 100% across the race's drivers. Random allocation across approximately 20 drivers gives roughly 3.0; lower is better.

The notebook includes comparative tables, bar charts, a race-by-race chart, feature importance, a backtest of the latest race, and a prediction for the upcoming race.

## Results

<!-- Complete this section after running the notebook with the real data: add screenshots of the charts
     (model comparison, race-by-race results) and a short conclusion. -->

Results are displayed by running the notebook. To show them on GitHub without rerunning it, the notebook can be versioned with its outputs.

## Known limitations

- **Limited data:** approximately 20 to 24 races per season. With so few races, differences between models are noisy.
- **2026 regulation changes:** historical data is less representative of the current team hierarchy. The latest-season holdout measures this effect.
- **Approximate grid:** qualifying position is used as the grid position, although penalties may change it.
- **Replacement drivers:** before qualifying, only the lineup from the previous race is known.
- **Windows cross seasons:** recent form is not reset at the beginning of a year.
- **Uncalibrated probabilities:** with limited data, probabilities may become excessively extreme.
- **API dependency:** results may be published late after a race, and the API has usage limits.

## Roadmap

- [ ] Probability calibration
- [ ] Race-by-race walk-forward validation
- [ ] In-season form features
- [ ] dbt source freshness using `_ingested_at`
- [ ] Publish dbt documentation (`dbt docs`)
- [ ] Automate the complete workflow (script or GitHub Actions)
- [ ] Test a ranking model instead of binary classification

## Data source

Data from [Jolpica-F1](https://github.com/jolpica/jolpica-f1), the API that continues the Ergast project. Review its terms of use and limits before running large loads. This project does not redistribute the data: each user downloads it using the ingestion script.

## License

Pending definition.
