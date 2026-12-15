"""Chargement du modèle de production et calcul du score expliqué.

Le modèle de production est une régression logistique sur variables standardisées. Il est
stocké en JSON (moyennes, écarts-types, coefficients) : le fichier est lisible, versionné
dans Git, et n'impose pas de format binaire lié à une version de scikit-learn.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from . import LIBELLES, VARIABLES

CHEMIN_MODELE = Path(__file__).resolve().parent.parent / "models" / "modele_production.json"
# Modèle sans historique de remboursement, pour les premiers crédits (« nouveau client »).
CHEMIN_MODELE_NOUVEAU_CLIENT = CHEMIN_MODELE.with_name("modele_nouveau_client.json")

# Classes de risque sur la probabilité de défaut estimée.
# Seuils PROVISOIRES : à calibrer avec l'institution sur des données réelles.
CLASSES = [
    (0.10, "A", "Risque faible", "Avis favorable"),
    (0.20, "B", "Risque modéré", "Avis favorable"),
    (0.35, "C", "Risque intermédiaire", "Examen approfondi"),
    (0.50, "D", "Risque élevé", "Avis défavorable"),
    (1.01, "E", "Risque très élevé", "Avis défavorable"),
]


@dataclass
class Facteur:
    variable: str
    libelle: str
    valeur: float
    contribution: float  # en log-odds, par rapport à un dossier moyen

    @property
    def sens(self) -> str:
        return "augmente le risque" if self.contribution > 0 else "réduit le risque"


@dataclass
class Score:
    probabilite: float
    classe: str
    libelle_classe: str
    recommandation: str
    facteurs: list[Facteur]
    version_modele: str
    avertissements: list[str]


@dataclass
class ModeleLogistique:
    version: str
    moyennes: dict[str, float]
    ecarts_types: dict[str, float]
    coefficients: dict[str, float]
    constante: float
    bornes: dict[str, tuple[float, float]]
    variables: list[str] = field(default_factory=lambda: list(VARIABLES))

    @classmethod
    def charger(cls, chemin: Path = CHEMIN_MODELE) -> "ModeleLogistique":
        d = json.loads(Path(chemin).read_text(encoding="utf-8"))
        return cls(
            version=d["version"],
            moyennes=d["standardisation"]["moyennes"],
            ecarts_types=d["standardisation"]["ecarts_types"],
            coefficients=d["coefficients"],
            constante=d["constante"],
            bornes={k: tuple(v) for k, v in d["bornes_entrainement"].items()},
            variables=list(d.get("variables", VARIABLES)),
        )

    def _z(self, v: str, x: float) -> float:
        return (x - self.moyennes[v]) / self.ecarts_types[v]

    def probabilite(self, indicateurs: dict[str, float]) -> float:
        logit = self.constante + sum(
            self.coefficients[v] * self._z(v, indicateurs[v]) for v in self.variables
        )
        return 1 / (1 + math.exp(-logit))

    def scorer(self, indicateurs: dict[str, float]) -> Score:
        manquants = [v for v in self.variables if v not in indicateurs]
        if manquants:
            raise ValueError(f"Indicateurs manquants : {manquants}")

        p = self.probabilite(indicateurs)
        _, classe, libelle, reco = next(c for c in CLASSES if p < c[0])

        # Contribution de chaque variable par rapport au dossier moyen de l'échantillon
        # d'entraînement (z = 0). La somme des contributions + la constante = le logit.
        facteurs = sorted(
            (
                Facteur(v, LIBELLES[v], indicateurs[v],
                        round(self.coefficients[v] * self._z(v, indicateurs[v]), 4))
                for v in self.variables
            ),
            key=lambda f: abs(f.contribution),
            reverse=True,
        )

        avertissements = []
        for v in self.variables:
            lo, hi = self.bornes[v]
            if not lo <= indicateurs[v] <= hi:
                avertissements.append(
                    f"{LIBELLES[v]} ({indicateurs[v]:.2f}) est hors de la plage observée à "
                    f"l'entraînement ({lo:.2f}–{hi:.2f}) : le score est moins fiable."
                )
        avertissements.append(
            "Modèle entraîné sur données simulées : le score illustre la méthode et ne mesure "
            "pas un risque réel. La décision revient à l'instance habilitée."
        )
        return Score(round(p, 4), classe, libelle, reco, facteurs, self.version, avertissements)
