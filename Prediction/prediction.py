# %% [markdown]
# # Paso 1 – Modelo base: ¿quién gana la próxima carrera?
#
# Lee los parquet que genera `dbt build`:
# - `data/training_features.parquet`: histórico con features y targets
# - `data/upcoming_features.parquet`: la próxima carrera (sin targets)
#
# Orden de las celdas: cargar → separar por temporada → evaluar baselines y modelos
# → predecir la próxima carrera. Se puede correr en VS Code (celdas `# %%`) o con
# `py ml/01_baseline.py`.

# %%
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def find_data_dir() -> Path:
    """Busca la carpeta data/ subiendo desde el directorio actual (sirve desde ml/ o desde la raíz)."""
    for base in [Path.cwd(), *Path.cwd().parents]:
        if (base / "data" / "training_features.parquet").exists():
            return base / "data"
    raise FileNotFoundError("No encuentro data")


def read_parquet(path: Path) -> pd.DataFrame:
    return duckdb.sql(f"select * from read_parquet('{path.as_posix()}')").df()


DATA = find_data_dir()
history = (
    read_parquet(DATA / "training_features.parquet")
    .sort_values(["season", "race_round", "driver_id"])
    .reset_index(drop=True)
)
upcoming = read_parquet(DATA / "upcoming_features.parquet")

history["is_winner"] = history["is_winner"].astype(bool)

print(
    f"Histórico: {len(history):,} filas, {history['race_id'].nunique()} carreras, "
    f"temporadas {history['season'].min()}-{history['season'].max()}"
)
print(f"Próxima carrera: {upcoming['race_id'].unique().tolist()} con {len(upcoming)} pilotos")
print("Ganadores por carrera (debe ser 1):", history.groupby("race_id")["is_winner"].sum().value_counts().to_dict())

# %% [markdown]
# ## Features, target y separación temporal
#
# Nunca se mezclan temporadas al azar: el modelo entrena con el pasado y se evalúa
# en una temporada posterior, como pasará en la vida real.

# %%
FORM = [
    "driver_prior_races",
    "avg_finish_last5",
    "avg_points_last5",
    "podium_rate_last5",
    "dnf_rate_last5",
    "avg_finish_at_circuit",
    "team_avg_points_last5",
    "team_avg_finish_last5",
]
QUALI = ["grid_position", "qualifying_position", "gap_to_pole_seconds"]
TARGET = "is_winner"

FEATURE_SETS = {"pre-quali": FORM, "post-quali": FORM + QUALI}

VALID_SEASON = 2025   # se entrena con temporadas anteriores y se valida acá
TEST_SEASON = 2026    # hold-out: temporada en curso (se entrena con todo lo anterior)


def make_models() -> dict:
    return {
        "Regresión logística": make_pipeline(
            SimpleImputer(strategy="median"),
            StandardScaler(),
            LogisticRegression(C=0.3, max_iter=1000),
        ),
        # HistGradientBoosting maneja valores nulos de forma nativa
        "Gradient boosting": HistGradientBoostingClassifier(
            max_depth=3, learning_rate=0.05, max_iter=150, l2_regularization=1.0, random_state=0
        ),
    }


# %% [markdown]
# ## Evaluación por carrera
#
# El problema real es "¿quién gana esta carrera?", así que se mide por carrera, no por fila:
# - `acierta_ganador`: el piloto con mayor puntaje es el ganador.
# - `ganador_en_top3`: el ganador está entre los 3 con mayor puntaje.
# - `logloss_por_carrera`: -log(probabilidad que el modelo le dio al ganador, normalizada a 100%
#   dentro de la carrera). Menor es mejor. Repartir al azar entre ~20 pilotos da ≈ 3.0.

# %%
def evaluate(frame: pd.DataFrame, scores, name: str, probabilistic: bool = True) -> dict:
    f = frame.assign(score=np.asarray(scores, dtype=float))
    rows = []
    for _, g in f.groupby("race_id"):
        if g[TARGET].sum() != 1:          # solo carreras con un único ganador
            continue
        g = g.sort_values("score", ascending=False, kind="mergesort")
        win = g[TARGET].to_numpy()
        p_win = np.nan
        if probabilistic:
            p_win = g.loc[g[TARGET], "score"].iloc[0] / g["score"].sum()
        rows.append((win[0], win[:3].any(), p_win))
    r = pd.DataFrame(rows, columns=["top1", "top3", "p_win"])
    return {
        "modelo": name,
        "carreras": len(r),
        "acierta_ganador": r["top1"].mean(),
        "ganador_en_top3": r["top3"].mean(),
        "logloss_por_carrera": (
            -np.log(r["p_win"].clip(lower=1e-6)).mean() if probabilistic else np.nan
        ),
    }


# Reglas simples contra las que el modelo tiene que competir
BASELINES = {
    "Gana el que sale en la pole": lambda d: -d["qualifying_position"].fillna(99),
    "Gana el de mejor forma reciente": lambda d: -d["avg_finish_last5"].fillna(99),
    "Gana el del equipo en mejor forma": lambda d: -d["team_avg_finish_last5"].fillna(99),
}


def compare(train: pd.DataFrame, evaluation: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, rule in BASELINES.items():
        rows.append(evaluate(evaluation, rule(evaluation), f"[regla] {name}", probabilistic=False))
    for set_name, feats in FEATURE_SETS.items():
        for model_name, model in make_models().items():
            model.fit(train[feats], train[TARGET].astype(int))
            proba = model.predict_proba(evaluation[feats])[:, 1]
            rows.append(evaluate(evaluation, proba, f"{model_name} ({set_name})"))
    return pd.DataFrame(rows)


# %%
train = history[history["season"] < VALID_SEASON]
valid = history[history["season"] == VALID_SEASON]
print(f"=== Validación: entrena con < {VALID_SEASON}, evalúa en {VALID_SEASON} ===")
print(compare(train, valid).round(3).to_string(index=False))

# %%
train = history[history["season"] < TEST_SEASON]
test = history[history["season"] == TEST_SEASON]
if test.empty:
    print(f"Todavía no hay carreras de {TEST_SEASON} en el histórico.")
else:
    print(f"=== Hold-out: entrena con < {TEST_SEASON}, evalúa en {TEST_SEASON} ===")
    print(compare(train, test).round(3).to_string(index=False))

# %% [markdown]
# ## Predicción de la próxima carrera
#
# Se reentrena con todo el histórico. Si la clasificación ya está cargada se usa el
# modelo post-quali; si no, el pre-quali. Las probabilidades se normalizan para que
# sumen 100% entre los pilotos de la carrera.

# %%
FINAL_MODEL = "Gradient boosting"   # elegí según los resultados de arriba

if upcoming.empty:
    print("No hay una próxima carrera en los datos (¿terminó la temporada?).")
else:
    has_quali = upcoming["qualifying_position"].notna().all()
    mode = "post-clasificación" if has_quali else "pre-clasificación"
    feats = FEATURE_SETS["post-quali" if has_quali else "pre-quali"]

    model = make_models()[FINAL_MODEL]
    model.fit(history[feats], history[TARGET].astype(int))
    raw = model.predict_proba(upcoming[feats])[:, 1]

    prediction = (
        upcoming[["driver_id", "constructor_id"]]
        .assign(prob_ganar=raw / raw.sum())
        .sort_values("prob_ganar", ascending=False)
        .reset_index(drop=True)
    )
    prediction["prob_ganar"] = (prediction["prob_ganar"] * 100).round(1)

    print(f"Carrera: {upcoming['race_id'].iloc[0]}  |  modo: {mode}  |  modelo: {FINAL_MODEL}")
    print(prediction.head(10).to_string(index=False))