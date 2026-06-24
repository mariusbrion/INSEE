"""
Fonctions communes pour exploiter FD_MOBPRO_2019.csv de l'Insee par chunks.

Variables principales MOBPRO 2019 :
- COMMUNE : commune du lieu de résidence
- DCLT    : commune / arrondissement municipal du lieu de travail en France
- TRANS   : mode de transport principal pour aller travailler
- IPONDI  : poids de l'individu

Le code TRANS=5 correspond à : Voiture, camion, fourgonnette.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Iterable

import pandas as pd

CAR_TRANS_CODE = "5"
DEFAULT_DATA_PATH = Path("data/FD_MOBPRO_2019.csv")
DEFAULT_VARMOD_PATH = Path("data/Varmod_MOBPRO_2019.csv")
DEFAULT_CACHE_PATH = Path("outputs/mobpro_flux_2019.sqlite")


def normalize_text(value: object) -> str:
    """Normalise une chaîne pour faire des recherches tolérantes aux accents/casse."""
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("’", "'")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_name_from_lib_mod(lib_mod: object) -> str:
    """Transforme 'Châtellerault (86066)' en 'Châtellerault'."""
    if pd.isna(lib_mod):
        return ""
    return re.sub(r"\s*\([^()]*\)\s*$", "", str(lib_mod)).strip()


def read_varmod(varmod_path: Path | str = DEFAULT_VARMOD_PATH) -> pd.DataFrame:
    path = Path(varmod_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Fichier de documentation introuvable : {path}. "
            "Place Varmod_MOBPRO_2019.csv dans le dossier data/."
        )
    return pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str)


def load_modalities(
    varmod_path: Path | str = DEFAULT_VARMOD_PATH,
    variables: Iterable[str] = ("COMMUNE", "DCLT", "DCFLT"),
) -> pd.DataFrame:
    """Charge les modalités des variables de lieux avec nom propre et nom normalisé."""
    varmod = read_varmod(varmod_path)
    locs = varmod[varmod["COD_VAR"].isin(list(variables))].copy()
    locs = locs[["COD_VAR", "COD_MOD", "LIB_MOD"]].dropna(subset=["COD_MOD"])
    locs["NOM"] = locs["LIB_MOD"].map(extract_name_from_lib_mod)
    locs["NOM_NORM"] = locs["NOM"].map(normalize_text)
    locs["COD_MOD"] = locs["COD_MOD"].astype(str).str.strip()
    return locs.drop_duplicates(["COD_VAR", "COD_MOD"])


def build_label_map(varmod_path: Path | str = DEFAULT_VARMOD_PATH) -> dict[str, str]:
    """
    Dictionnaire code -> libellé.

    On privilégie DCLT pour les lieux de travail, puis COMMUNE, puis DCFLT.
    """
    locs = load_modalities(varmod_path, variables=("COMMUNE", "DCLT", "DCFLT"))
    labels: dict[str, str] = {}
    for var in ("COMMUNE", "DCLT", "DCFLT"):
        subset = locs[locs["COD_VAR"] == var]
        for code, label in zip(subset["COD_MOD"], subset["LIB_MOD"]):
            labels.setdefault(str(code), str(label))
    return labels


def find_commune_candidates(
    query: str,
    varmod_path: Path | str = DEFAULT_VARMOD_PATH,
    variable: str = "COMMUNE",
    limit: int = 15,
) -> pd.DataFrame:
    """
    Recherche une commune dans Varmod.

    `variable` peut être COMMUNE ou DCLT selon le contexte, mais COMMUNE est le
    plus pratique pour retrouver un code à partir du nom.
    """
    locs = load_modalities(varmod_path, variables=(variable,))
    locs = locs[locs["COD_VAR"] == variable].copy()

    q_raw = str(query).strip()
    q_norm = normalize_text(q_raw)

    if re.fullmatch(r"\d{5}", q_raw):
        exact_code = locs[locs["COD_MOD"] == q_raw]
        if not exact_code.empty:
            return exact_code.head(limit).reset_index(drop=True)

    # Ordre de pertinence simple : exact > commence par > contient.
    # Si une correspondance exacte existe, on évite de renvoyer les communes
    # qui contiennent simplement le même mot, ex. "Availles-en-Châtellerault".
    exact = locs[locs["NOM_NORM"] == q_norm]
    if not exact.empty:
        return exact.drop_duplicates("COD_MOD").head(limit).reset_index(drop=True)

    starts = locs[locs["NOM_NORM"].str.startswith(q_norm, na=False)]
    if not starts.empty:
        return starts.drop_duplicates("COD_MOD").head(limit).reset_index(drop=True)

    contains = locs[locs["NOM_NORM"].str.contains(re.escape(q_norm), na=False)]
    return contains.drop_duplicates("COD_MOD").head(limit).reset_index(drop=True)


def resolve_commune_code(
    query: str,
    varmod_path: Path | str = DEFAULT_VARMOD_PATH,
    variable: str = "COMMUNE",
) -> tuple[str, str, pd.DataFrame]:
    """
    Retourne (code, libellé, candidats).

    Si plusieurs communes correspondent exactement au même nom, on prend la
    première mais on renvoie aussi les candidats pour affichage.
    """
    candidates = find_commune_candidates(query, varmod_path=varmod_path, variable=variable)
    if candidates.empty:
        raise ValueError(f"Aucune commune trouvée pour : {query!r}")

    first = candidates.iloc[0]
    return str(first["COD_MOD"]), str(first["LIB_MOD"]), candidates


def parse_ipondi(series: pd.Series) -> pd.Series:
    """Convertit IPONDI en numérique, en tolérant virgule ou point décimal."""
    return pd.to_numeric(
        series.astype(str).str.replace(",", ".", regex=False),
        errors="coerce",
    ).fillna(0.0)


def ensure_required_columns(csv_path: Path | str, required: set[str], sep: str = ";") -> list[str]:
    """Vérifie rapidement les colonnes du gros CSV sans le charger."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Fichier MOBPRO introuvable : {path}. "
            "Place FD_MOBPRO_2019.csv dans le dossier data/."
        )
    header = pd.read_csv(path, sep=sep, encoding="utf-8-sig", nrows=0).columns.tolist()
    missing = required.difference(header)
    if missing:
        raise ValueError(
            "Colonnes manquantes dans le CSV : " + ", ".join(sorted(missing))
            + f"\nColonnes trouvées : {header}"
        )
    return header
