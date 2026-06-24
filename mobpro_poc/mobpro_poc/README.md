# POC MOBPRO 2019 — Flux domicile-travail par commune

Ce mini-projet sert à exploiter le fichier détail **FD_MOBPRO_2019.csv** de l'Insee sans le charger entièrement en mémoire.

Objectif du POC : saisir le nom d'une commune et obtenir les **10 principaux flux domicile-travail** ainsi que la **part de voiture** pour chaque flux.

## Variables utilisées

D'après `Varmod_MOBPRO_2019.csv` :

| Variable | Rôle dans le script |
|---|---|
| `COMMUNE` | Commune du lieu de résidence |
| `DCLT` | Commune / arrondissement municipal du lieu de travail |
| `TRANS` | Mode principal de transport pour aller travailler |
| `IPONDI` | Poids de l'individu |

Le code `TRANS=5` correspond à **Voiture, camion, fourgonnette**.

La part de voiture est calculée comme :

```text
somme(IPONDI où TRANS = 5) / somme(IPONDI) * 100
```

## Arborescence attendue

```text
mobpro_poc/
├── data/
│   ├── FD_MOBPRO_2019.csv          # à ajouter toi-même, fichier de 788 Mo
│   └── Varmod_MOBPRO_2019.csv      # inclus ici
├── outputs/
├── mobpro_common.py
├── flux_commune.py
├── build_cache_mobpro.py
└── query_cache_mobpro.py
```

## Installation

Il faut seulement `pandas` :

```bash
pip install pandas
```

## Option 1 — Requête directe sans cache

Cette méthode relit le CSV de 788 Mo à chaque demande, mais elle est simple pour tester.

```bash
python flux_commune.py "Châtellerault"
```

Autres exemples :

```bash
python flux_commune.py "86066" --top 15
python flux_commune.py "Bordeaux" --direction sortants
python flux_commune.py "Bordeaux" --direction entrants
python flux_commune.py "Châtellerault" --export outputs/chatellerault_flux.csv
```

- `sortants` = personnes qui résident dans la commune et travaillent ailleurs / dans la même commune.
- `entrants` = personnes qui travaillent dans la commune, avec leurs communes de résidence.

## Option 2 — Construire un cache SQLite

Cette méthode lit une fois le gros CSV, agrège les couples résidence-travail, puis permet des requêtes rapides.

```bash
python build_cache_mobpro.py --reset
```

Puis :

```bash
python query_cache_mobpro.py "Châtellerault"
python query_cache_mobpro.py "Bordeaux" --direction entrants --top 20
```

Le cache est créé ici :

```text
outputs/mobpro_flux_2019.sqlite
```

## Interprétation du résultat

Les colonnes principales sont :

| Colonne | Signification |
|---|---|
| `flux_pondere` | Nombre estimé d'actifs concernés, pondéré par `IPONDI` |
| `flux_voiture` | Nombre estimé d'actifs utilisant la voiture, pondéré par `IPONDI` |
| `part_voiture_pct` | Part de voiture dans le flux |

Attention : ce sont des résultats issus du fichier détail pondéré, donc il faut raisonner en **estimations statistiques**, pas en comptage brut de lignes.

## Notes et limites du POC

- Le script exploite seulement les flux dont le lieu de travail est codé dans `DCLT`.
- Les actifs frontaliers peuvent nécessiter un traitement complémentaire avec `DCFLT` selon l'analyse souhaitée.
- Pour Paris, Lyon, Marseille, `DCLT` peut renvoyer des arrondissements municipaux selon la structure du fichier.
- Le nom de commune est résolu via la documentation `Varmod_MOBPRO_2019.csv`, avec une recherche tolérante aux accents.
