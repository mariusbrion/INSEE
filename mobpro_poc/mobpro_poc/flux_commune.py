"""
POC direct : lit FD_MOBPRO_2019.csv par chunks et sort les principaux flux
pour une commune donnée.

Exemples :
    python flux_commune.py "Châtellerault"
    python flux_commune.py "86066" --top 15
    python flux_commune.py "Bordeaux" --direction entrants
    python flux_commune.py "Châtellerault" --export outputs/chatellerault_flux.csv
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

import pandas as pd

from mobpro_common import (
    CAR_TRANS_CODE,
    DEFAULT_DATA_PATH,
    DEFAULT_VARMOD_PATH,
    build_label_map,
    ensure_required_columns,
    parse_ipondi,
    resolve_commune_code,
)


def compute_flux_for_commune(
    commune_query: str,
    data_path: Path,
    varmod_path: Path,
    direction: str = "sortants",
    chunksize: int = 400_000,
    sep: str = ";",
    top: int = 10,
    quiet: bool = False,
) -> tuple[pd.DataFrame, str, str]:
    """
    Calcule les flux domicile-travail principaux pour une commune.

    direction="sortants" : résidents de la commune -> communes de travail.
    direction="entrants" : actifs travaillant dans la commune <- communes de résidence.
    """
    if direction not in {"sortants", "entrants"}:
        raise ValueError("direction doit valoir 'sortants' ou 'entrants'")

    if direction == "sortants":
        filter_col = "COMMUNE"
        group_col = "DCLT"
        filter_label = "commune de résidence"
    else:
        filter_col = "DCLT"
        group_col = "COMMUNE"
        filter_label = "commune de travail"

    required = {"COMMUNE", "DCLT", "TRANS", "IPONDI"}
    ensure_required_columns(data_path, required, sep=sep)

    commune_code, commune_label, candidates = resolve_commune_code(
        commune_query,
        varmod_path=varmod_path,
        variable="COMMUNE",
    )

    if len(candidates) > 1 and not quiet:
        print("Plusieurs correspondances possibles, la première est utilisée :")
        for _, row in candidates.head(5).iterrows():
            print(f"  - {row['LIB_MOD']} [{row['COD_MOD']}]")
        print()

    if not quiet:
        print(f"Commune retenue ({filter_label}) : {commune_label} [{commune_code}]")
        print(f"Lecture par chunks de {chunksize:,} lignes...\n".replace(",", " "))

    total_by_dest: defaultdict[str, float] = defaultdict(float)
    car_by_dest: defaultdict[str, float] = defaultdict(float)
    rows_kept = 0
    chunks_read = 0

    reader = pd.read_csv(
        data_path,
        sep=sep,
        encoding="utf-8-sig",
        dtype=str,
        usecols=list(required),
        chunksize=chunksize,
        low_memory=False,
    )

    for chunk in reader:
        chunks_read += 1
        filtered = chunk[chunk[filter_col].astype(str).str.strip() == commune_code].copy()
        if filtered.empty:
            continue

        rows_kept += len(filtered)
        filtered["_poids"] = parse_ipondi(filtered["IPONDI"])
        filtered[group_col] = filtered[group_col].astype(str).str.strip()

        total = filtered.groupby(group_col, dropna=False)["_poids"].sum()
        car = filtered[filtered["TRANS"].astype(str).str.strip() == CAR_TRANS_CODE].groupby(group_col)["_poids"].sum()

        for dest, value in total.items():
            if dest and dest != "nan":
                total_by_dest[str(dest)] += float(value)
        for dest, value in car.items():
            if dest and dest != "nan":
                car_by_dest[str(dest)] += float(value)

        if not quiet and chunks_read % 10 == 0:
            print(f"  chunks lus : {chunks_read} | lignes retenues : {rows_kept}")

    labels = build_label_map(varmod_path)
    rows = []
    for dest, total in total_by_dest.items():
        car = car_by_dest.get(dest, 0.0)
        rows.append(
            {
                "code_destination" if direction == "sortants" else "code_origine": dest,
                "destination" if direction == "sortants" else "origine": labels.get(dest, dest),
                "flux_pondere": total,
                "flux_voiture": car,
                "part_voiture_pct": (car / total * 100.0) if total else 0.0,
            }
        )

    result = pd.DataFrame(rows)
    if result.empty:
        return result, commune_code, commune_label

    result = result.sort_values("flux_pondere", ascending=False).head(top).reset_index(drop=True)
    result.insert(0, "rang", range(1, len(result) + 1))
    return result, commune_code, commune_label


def main() -> None:
    parser = argparse.ArgumentParser(description="Top flux MOBPRO 2019 pour une commune.")
    parser.add_argument("commune", help="Nom ou code Insee de la commune, ex. 'Châtellerault' ou '86066'.")
    parser.add_argument("--data", default=str(DEFAULT_DATA_PATH), help="Chemin vers FD_MOBPRO_2019.csv.")
    parser.add_argument("--varmod", default=str(DEFAULT_VARMOD_PATH), help="Chemin vers Varmod_MOBPRO_2019.csv.")
    parser.add_argument("--direction", choices=["sortants", "entrants"], default="sortants", help="sortants = domicile -> travail ; entrants = résidence -> commune de travail ciblée.")
    parser.add_argument("--top", type=int, default=10, help="Nombre de flux à afficher.")
    parser.add_argument("--chunksize", type=int, default=400_000, help="Taille des chunks pandas.")
    parser.add_argument("--sep", default=";", help="Séparateur du CSV Insee.")
    parser.add_argument("--export", default=None, help="Chemin CSV de sortie optionnel.")
    args = parser.parse_args()

    result, code, label = compute_flux_for_commune(
        commune_query=args.commune,
        data_path=Path(args.data),
        varmod_path=Path(args.varmod),
        direction=args.direction,
        chunksize=args.chunksize,
        sep=args.sep,
        top=args.top,
    )

    if result.empty:
        print("Aucun flux trouvé pour cette commune avec ces paramètres.")
        return

    # Arrondis pour affichage plus lisible.
    display = result.copy()
    display["flux_pondere"] = display["flux_pondere"].round(1)
    display["flux_voiture"] = display["flux_voiture"].round(1)
    display["part_voiture_pct"] = display["part_voiture_pct"].round(1)

    print("\nRésultat :")
    print(display.to_string(index=False))

    if args.export:
        export_path = Path(args.export)
        export_path.parent.mkdir(parents=True, exist_ok=True)
        result.to_csv(export_path, index=False, encoding="utf-8-sig")
        print(f"\nExport CSV : {export_path}")


if __name__ == "__main__":
    main()
