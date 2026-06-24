"""
Interroge le cache SQLite créé par build_cache_mobpro.py.

Exemples :
    python query_cache_mobpro.py "Châtellerault"
    python query_cache_mobpro.py "86066" --direction entrants --top 20
    python query_cache_mobpro.py "Bordeaux" --export outputs/bordeaux_flux.csv
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

from mobpro_common import (
    DEFAULT_CACHE_PATH,
    DEFAULT_VARMOD_PATH,
    build_label_map,
    resolve_commune_code,
)


def query_cache(
    commune_query: str,
    db_path: Path,
    varmod_path: Path,
    direction: str = "sortants",
    top: int = 10,
) -> tuple[pd.DataFrame, str, str]:
    if not db_path.exists():
        raise FileNotFoundError(
            f"Cache introuvable : {db_path}. Lance d'abord : python build_cache_mobpro.py"
        )

    commune_code, commune_label, candidates = resolve_commune_code(
        commune_query,
        varmod_path=varmod_path,
        variable="COMMUNE",
    )

    labels = build_label_map(varmod_path)
    conn = sqlite3.connect(db_path)

    if direction == "sortants":
        sql = """
            SELECT commune_travail AS code_destination,
                   flux_pondere,
                   flux_voiture,
                   CASE WHEN flux_pondere > 0 THEN flux_voiture * 100.0 / flux_pondere ELSE 0 END AS part_voiture_pct
            FROM flux
            WHERE commune_residence = ?
            ORDER BY flux_pondere DESC
            LIMIT ?;
        """
        df = pd.read_sql_query(sql, conn, params=(commune_code, top))
        if not df.empty:
            df["destination"] = df["code_destination"].map(labels).fillna(df["code_destination"])
            df = df[["code_destination", "destination", "flux_pondere", "flux_voiture", "part_voiture_pct"]]
    elif direction == "entrants":
        sql = """
            SELECT commune_residence AS code_origine,
                   flux_pondere,
                   flux_voiture,
                   CASE WHEN flux_pondere > 0 THEN flux_voiture * 100.0 / flux_pondere ELSE 0 END AS part_voiture_pct
            FROM flux
            WHERE commune_travail = ?
            ORDER BY flux_pondere DESC
            LIMIT ?;
        """
        df = pd.read_sql_query(sql, conn, params=(commune_code, top))
        if not df.empty:
            df["origine"] = df["code_origine"].map(labels).fillna(df["code_origine"])
            df = df[["code_origine", "origine", "flux_pondere", "flux_voiture", "part_voiture_pct"]]
    else:
        raise ValueError("direction doit valoir 'sortants' ou 'entrants'")

    conn.close()

    if not df.empty:
        df.insert(0, "rang", range(1, len(df) + 1))

    return df, commune_code, commune_label


def main() -> None:
    parser = argparse.ArgumentParser(description="Top flux MOBPRO depuis cache SQLite.")
    parser.add_argument("commune", help="Nom ou code Insee de la commune.")
    parser.add_argument("--db", default=str(DEFAULT_CACHE_PATH), help="Chemin du cache SQLite.")
    parser.add_argument("--varmod", default=str(DEFAULT_VARMOD_PATH), help="Chemin vers Varmod_MOBPRO_2019.csv.")
    parser.add_argument("--direction", choices=["sortants", "entrants"], default="sortants")
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--export", default=None)
    args = parser.parse_args()

    df, code, label = query_cache(
        commune_query=args.commune,
        db_path=Path(args.db),
        varmod_path=Path(args.varmod),
        direction=args.direction,
        top=args.top,
    )

    print(f"Commune retenue : {label} [{code}]\n")
    if df.empty:
        print("Aucun flux trouvé dans le cache.")
        return

    display = df.copy()
    display["flux_pondere"] = display["flux_pondere"].round(1)
    display["flux_voiture"] = display["flux_voiture"].round(1)
    display["part_voiture_pct"] = display["part_voiture_pct"].round(1)
    print(display.to_string(index=False))

    if args.export:
        export_path = Path(args.export)
        export_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(export_path, index=False, encoding="utf-8-sig")
        print(f"\nExport CSV : {export_path}")


if __name__ == "__main__":
    main()
