"""
Construit un cache SQLite agrégé à partir du gros FD_MOBPRO_2019.csv.

Avantage : une seule lecture complète du CSV de 788 Mo, puis les requêtes par
commune deviennent quasi instantanées avec query_cache_mobpro.py.

Commande :
    python build_cache_mobpro.py
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

from mobpro_common import (
    CAR_TRANS_CODE,
    DEFAULT_CACHE_PATH,
    DEFAULT_DATA_PATH,
    ensure_required_columns,
    parse_ipondi,
)


def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS flux (
            commune_residence TEXT NOT NULL,
            commune_travail TEXT NOT NULL,
            flux_pondere REAL NOT NULL DEFAULT 0,
            flux_voiture REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (commune_residence, commune_travail)
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_flux_residence ON flux(commune_residence);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_flux_travail ON flux(commune_travail);")
    return conn


def upsert_aggregates(conn: sqlite3.Connection, grouped: pd.DataFrame) -> None:
    rows = list(grouped.itertuples(index=False, name=None))
    conn.executemany(
        """
        INSERT INTO flux (commune_residence, commune_travail, flux_pondere, flux_voiture)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(commune_residence, commune_travail) DO UPDATE SET
            flux_pondere = flux_pondere + excluded.flux_pondere,
            flux_voiture = flux_voiture + excluded.flux_voiture;
        """,
        rows,
    )


def build_cache(
    data_path: Path,
    db_path: Path,
    chunksize: int = 400_000,
    sep: str = ";",
    reset: bool = False,
) -> None:
    required = {"COMMUNE", "DCLT", "TRANS", "IPONDI"}
    ensure_required_columns(data_path, required, sep=sep)

    if reset and db_path.exists():
        db_path.unlink()

    conn = init_db(db_path)

    reader = pd.read_csv(
        data_path,
        sep=sep,
        encoding="utf-8-sig",
        dtype=str,
        usecols=list(required),
        chunksize=chunksize,
        low_memory=False,
    )

    total_rows = 0
    for i, chunk in enumerate(reader, start=1):
        total_rows += len(chunk)
        chunk = chunk.dropna(subset=["COMMUNE", "DCLT"]).copy()
        chunk["COMMUNE"] = chunk["COMMUNE"].astype(str).str.strip()
        chunk["DCLT"] = chunk["DCLT"].astype(str).str.strip()
        chunk["_poids"] = parse_ipondi(chunk["IPONDI"])
        chunk["_voiture"] = chunk["_poids"].where(
            chunk["TRANS"].astype(str).str.strip() == CAR_TRANS_CODE,
            0.0,
        )

        grouped = (
            chunk.groupby(["COMMUNE", "DCLT"], as_index=False)
            .agg(flux_pondere=("_poids", "sum"), flux_voiture=("_voiture", "sum"))
        )

        upsert_aggregates(conn, grouped)
        conn.commit()
        print(
            f"Chunk {i} traité | lignes cumulées : {total_rows:,} | OD agrégés chunk : {len(grouped):,}".replace(",", " ")
        )

    conn.execute("VACUUM;")
    conn.close()
    print(f"\nCache créé : {db_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Construit le cache SQLite MOBPRO 2019.")
    parser.add_argument("--data", default=str(DEFAULT_DATA_PATH), help="Chemin vers FD_MOBPRO_2019.csv.")
    parser.add_argument("--db", default=str(DEFAULT_CACHE_PATH), help="Chemin du cache SQLite à créer.")
    parser.add_argument("--chunksize", type=int, default=400_000, help="Taille des chunks pandas.")
    parser.add_argument("--sep", default=";", help="Séparateur du CSV Insee.")
    parser.add_argument("--reset", action="store_true", help="Supprime l'ancien cache avant de reconstruire.")
    args = parser.parse_args()

    build_cache(
        data_path=Path(args.data),
        db_path=Path(args.db),
        chunksize=args.chunksize,
        sep=args.sep,
        reset=args.reset,
    )


if __name__ == "__main__":
    main()
