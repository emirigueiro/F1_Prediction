"""
Ingesta de datos de F1 (Jolpica-F1, sucesor de Ergast) hacia DuckDB.

Aterriza datos "raw": una fila por registro, todas las columnas como VARCHAR
y nombres en snake_case. Los tipos y renombres se hacen después en dbt
(capa staging).

Uso (desde la raíz del proyecto, la misma carpeta donde vivirá dbt_project.yml):
    python ingest/ingest_f1.py                         # 2018 -> año actual
    python ingest/ingest_f1.py --start-season 2025 --end-season 2025
    python ingest/ingest_f1.py --endpoints results --force
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone

import duckdb
import requests

BASE_URL = "https://api.jolpi.ca/ergast/f1/"
PAGE_SIZE = 100        # máximo que permite la API por request
PAUSE_SECONDS = 0.5    # pausa entre requests para respetar los rate limits
MAX_RETRIES = 5
RAW_SCHEMA = "raw"


@dataclass(frozen=True)
class Endpoint:
    table: str                       # nombre de la tabla en el esquema raw
    path: str                        # ruta relativa; {season} se reemplaza si per_season
    table_key: str                   # clave dentro de MRData (p. ej. "RaceTable")
    list_key: str                    # lista de registros dentro de table_key
    child_key: str | None = None     # lista anidada que se "explota" en filas
    per_season: bool = True


ENDPOINTS = {
    e.table: e
    for e in [
        Endpoint("races", "{season}/races/", "RaceTable", "Races"),
        Endpoint("results", "{season}/results/", "RaceTable", "Races", child_key="Results"),
        Endpoint("qualifying", "{season}/qualifying/", "RaceTable", "Races", child_key="QualifyingResults"),
        Endpoint("drivers", "drivers/", "DriverTable", "Drivers", per_season=False),
    ]
}

session = requests.Session()
session.headers["User-Agent"] = "f1-prediction-learning-project"


# --------------------------------------------------------------------------- #
# Extracción
# --------------------------------------------------------------------------- #
def _retry_wait(resp: requests.Response | None, attempt: int) -> float:
    if resp is not None:
        try:
            return float(resp.headers["Retry-After"])
        except (KeyError, ValueError):
            pass
    return float(2 ** attempt)


def fetch_page(path: str, offset: int) -> dict:
    """Pide una página a la API y devuelve el objeto MRData. Reintenta ante 429/5xx."""
    url = f"{BASE_URL}{path}"
    params = {"limit": PAGE_SIZE, "offset": offset}
    for attempt in range(1, MAX_RETRIES + 1):
        resp = None
        try:
            resp = session.get(url, params=params, timeout=30)
            if resp.status_code == 200:
                return resp.json()["MRData"]
            if resp.status_code != 429 and resp.status_code < 500:
                resp.raise_for_status()
            reason = str(resp.status_code)
        except (requests.ConnectionError, requests.Timeout) as exc:
            reason = type(exc).__name__
        wait = _retry_wait(resp, attempt)
        print(f"    {reason} en {path}; reintento {attempt}/{MAX_RETRIES} en {wait:.0f}s")
        time.sleep(wait)
    raise RuntimeError(f"No se pudo obtener {url} tras {MAX_RETRIES} intentos")


def fetch_all(path: str, ep: Endpoint) -> list[dict]:
    """Recorre todas las páginas de un endpoint y devuelve la lista de registros."""
    items: list[dict] = []
    offset = 0
    while True:
        mr = fetch_page(path, offset)
        items.extend(mr[ep.table_key][ep.list_key])
        offset += int(mr.get("limit", PAGE_SIZE))
        if offset >= int(mr["total"]):
            return items
        time.sleep(PAUSE_SECONDS)


# --------------------------------------------------------------------------- #
# Transformación mínima: JSON anidado -> filas planas
# --------------------------------------------------------------------------- #
def snake(key: str) -> str:
    return re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", key).lower()


def flatten(obj: dict, prefix: str = "") -> dict:
    """Aplana dicts anidados (Driver.givenName -> driver_given_name). Todo a str."""
    out: dict = {}
    for key, value in obj.items():
        name = f"{prefix}{snake(key)}"
        if isinstance(value, dict):
            out.update(flatten(value, prefix=f"{name}_"))
        elif isinstance(value, list):
            out[name] = json.dumps(value)
        elif value is None:
            continue  # ausente == NULL al cargar; evita columnas fantasma
        else:
            out[name] = str(value)
    return out


def to_rows(items: list[dict], ep: Endpoint) -> list[dict]:
    rows: list[dict] = []
    for item in items:
        if ep.child_key is None:
            rows.append(flatten(item))
            continue
        # Carrera con lista anidada (Results): una fila por resultado,
        # repitiendo los campos de la carrera.
        parent = flatten({k: v for k, v in item.items() if k != ep.child_key})
        for child in item.get(ep.child_key, []):
            flat_child = flatten(child)
            clash = parent.keys() & flat_child.keys()
            if clash:
                raise ValueError(f"Columnas repetidas entre carrera y resultado: {clash}")
            rows.append({**parent, **flat_child})
    return rows


# --------------------------------------------------------------------------- #
# Carga en DuckDB
# --------------------------------------------------------------------------- #
def q(name: str) -> str:
    """Entrecomilla un identificador SQL."""
    return '"' + name.replace('"', '""') + '"'


def table_exists(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    return con.execute(
        "select count(*) from information_schema.tables where table_schema = ? and table_name = ?",
        [RAW_SCHEMA, table],
    ).fetchone()[0] > 0


def ensure_columns(con: duckdb.DuckDBPyConnection, table: str, columns: list[str]) -> None:
    """Crea la tabla si no existe; si aparecen columnas nuevas en la API, las agrega."""
    if not table_exists(con, table):
        cols = ", ".join(f"{q(c)} VARCHAR" for c in columns)
        con.execute(f"create table {RAW_SCHEMA}.{table} ({cols}, _ingested_at TIMESTAMP)")
        return
    existing = {
        r[0]
        for r in con.execute(
            "select column_name from information_schema.columns "
            "where table_schema = ? and table_name = ?",
            [RAW_SCHEMA, table],
        ).fetchall()
    }
    for c in columns:
        if c not in existing:
            con.execute(f"alter table {RAW_SCHEMA}.{table} add column {q(c)} VARCHAR")


def load_rows(
    con: duckdb.DuckDBPyConnection, table: str, rows: list[dict], season: int | None = None
) -> None:
    """Reemplaza los datos de la temporada (o toda la tabla si season es None)."""
    if not rows:
        print("    sin filas; no se carga nada")
        return
    columns = list(dict.fromkeys(k for r in rows for k in r))
    ensure_columns(con, table, columns)

    ingested_at = datetime.now(timezone.utc).replace(tzinfo=None)
    data = [[r.get(c) for c in columns] + [ingested_at] for r in rows]
    col_list = ", ".join(q(c) for c in columns + ["_ingested_at"])
    placeholders = ", ".join("?" for _ in range(len(columns) + 1))

    con.execute("begin")
    try:
        if season is None:
            con.execute(f"delete from {RAW_SCHEMA}.{table}")
        else:
            con.execute(f"delete from {RAW_SCHEMA}.{table} where season = ?", [str(season)])
        con.executemany(
            f"insert into {RAW_SCHEMA}.{table} ({col_list}) values ({placeholders})", data
        )
        con.execute("commit")
    except Exception:
        con.execute("rollback")
        raise
    print(f"    {len(rows)} filas cargadas en {RAW_SCHEMA}.{table}")


def season_loaded(con: duckdb.DuckDBPyConnection, table: str, season: int) -> bool:
    if not table_exists(con, table):
        return False
    return con.execute(
        f"select count(*) from {RAW_SCHEMA}.{table} where season = ?", [str(season)]
    ).fetchone()[0] > 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Ingesta de F1 (Jolpica) a DuckDB")
    p.add_argument("--db", default="data/f1.duckdb", help="ruta del archivo DuckDB")
    p.add_argument("--start-season", type=int, default=2018)
    p.add_argument("--end-season", type=int, default=date.today().year)
    p.add_argument(
        "--endpoints", nargs="+", choices=list(ENDPOINTS), default=list(ENDPOINTS),
        help="qué tablas cargar (por defecto, todas)",
    )
    p.add_argument(
        "--force", action="store_true",
        help="recargar también las temporadas ya cargadas (por defecto solo se recarga la última)",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    os.makedirs(os.path.dirname(args.db) or ".", exist_ok=True)
    con = duckdb.connect(args.db)
    con.execute(f"create schema if not exists {RAW_SCHEMA}")

    for name in args.endpoints:
        ep = ENDPOINTS[name]
        print(f"== {name}")

        if not ep.per_season:
            print("  carga completa")
            load_rows(con, ep.table, to_rows(fetch_all(ep.path, ep), ep))
            continue

        for season in range(args.start_season, args.end_season + 1):
            if not args.force and season < args.end_season and season_loaded(con, ep.table, season):
                print(f"  {season}: ya cargada, se omite")
                continue
            print(f"  {season}")
            rows = to_rows(fetch_all(ep.path.format(season=season), ep), ep)
            load_rows(con, ep.table, rows, season=season)
            time.sleep(PAUSE_SECONDS)

    con.close()
    print("Listo.")


if __name__ == "__main__":
    main()