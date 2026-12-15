"""Génération de données synthétiques.

Critique du premier protocole : le défaut était tiré d'une loi de Bernoulli dont la
probabilité était une fonction logistique *linéaire* des variables. Ce choix avantage
mécaniquement la régression logistique, qui a exactement cette forme.

Ici, trois scénarios de génération sont proposés et documentés :

- ``lineaire``     : log-odds linéaires (reproduit l'hypothèse du premier protocole) ;
- ``non_lineaire`` : effets de seuil, saturation et interaction, que les arbres captent mieux ;
- ``mixte``        : moyenne des deux (scénario par défaut).

Comparer les modèles sur les trois scénarios montre dans quelle mesure le classement dépend
de la manière dont les données ont été simulées, au lieu de le cacher.

Une variable ``zone`` (urbaine / rurale) est aussi simulée. Elle n'entre PAS dans le modèle :
elle sert uniquement à l'audit d'équité (écarts de taux entre groupes).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SCENARIOS = ("lineaire", "non_lineaire", "mixte")

# Constante choisie pour obtenir un taux de défaut d'environ 25 à 30 %.
INTERCEPT = -1.1


def _variables(rng: np.random.Generator, n: int) -> pd.DataFrame:
    zone = rng.choice(["urbaine", "rurale"], size=n, p=[0.6, 0.4])
    rural = zone == "rurale"

    # Les flux sont un peu moins réguliers en zone rurale (activités saisonnières).
    flux = rng.beta(4, 3, size=n) - 0.08 * rural
    flux = np.clip(flux, 0, 1)

    # L'épargne est corrélée aux flux.
    epargne = np.clip(0.6 * flux + rng.normal(0.15, 0.18, size=n), 0, 1)

    # Les retards sont plus fréquents quand les flux sont irréguliers.
    retards = np.clip(rng.beta(1.5, 5, size=n) + 0.25 * (0.6 - flux), 0, 1)

    charge_dette = np.clip(rng.uniform(0.1, 1.2, size=n), 0.1, 1.2)

    return pd.DataFrame(
        {
            "regularite_flux": flux.round(4),
            "epargne": epargne.round(4),
            "retards": retards.round(4),
            "charge_dette": charge_dette.round(4),
            "zone": zone,
        }
    )


def log_odds_lineaire(df: pd.DataFrame) -> np.ndarray:
    return (
        2.5 * (0.55 - df["regularite_flux"])
        + 1.5 * (0.45 - df["epargne"])
        + 3.0 * (df["retards"] - 0.2)
        + 2.0 * (df["charge_dette"] - 0.65)
    ).to_numpy()


def log_odds_non_lineaire(df: pd.DataFrame) -> np.ndarray:
    flux, ep = df["regularite_flux"], df["epargne"]
    ret, dette = df["retards"], df["charge_dette"]
    return (
        # Saturation : au-delà d'une régularité correcte, le gain diminue.
        -2.2 * (np.sqrt(flux) - 0.72)
        # Effet de seuil : un historique de retards marqué fait basculer le risque.
        + 1.8 * (ret > 0.35) - 0.35
        # La dette n'inquiète qu'au-delà de 80 % des revenus.
        + 4.0 * np.maximum(0, dette - 0.8) - 0.4
        # Interaction : forte dette ET faible épargne.
        + 1.6 * ((dette > 0.7) & (ep < 0.35)) - 0.25
    ).to_numpy()


def generer(n: int = 2000, scenario: str = "mixte", graine: int = 42) -> pd.DataFrame:
    """Retourne ``n`` dossiers synthétiques avec la cible ``defaut`` (0/1)."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Scénario inconnu : {scenario!r} (attendu : {SCENARIOS})")
    rng = np.random.default_rng(graine)
    df = _variables(rng, n)

    lin, nonlin = log_odds_lineaire(df), log_odds_non_lineaire(df)
    z = {"lineaire": lin, "non_lineaire": nonlin, "mixte": 0.5 * lin + 0.5 * nonlin}[scenario]
    proba = 1 / (1 + np.exp(-(INTERCEPT + z)))
    df["defaut"] = rng.binomial(1, proba)
    df.insert(0, "id", [f"SIM{i:05d}" for i in range(1, n + 1)])
    return df
