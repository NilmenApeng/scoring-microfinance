"""Calcul des quatre indicateurs à partir des informations brutes d'un dossier.

Les règles de calcul ci-dessous sont des propositions : elles devront être validées avec
l'institution (période d'observation, sources Mobile Money, définition d'un retard).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import VARIABLES


@dataclass
class DonneesBrutes:
    mois_observes: int | None = 12          # période d'observation, en mois
    mois_avec_entrees: int | None = None    # mois avec au moins une entrée d'argent
    mois_avec_epargne: int | None = None    # mois avec au moins un dépôt d'épargne
    echeances_total: int | None = None      # échéances passées (tous prêts)
    echeances_en_retard: int | None = None  # dont échéances payées en retard
    revenu_mensuel: float | None = None     # FCFA
    charges_mensuelles: float | None = None  # remboursements mensuels de dettes, FCFA


@dataclass
class ResultatCalcul:
    indicateurs: dict[str, float] = field(default_factory=dict)
    manquants: list[str] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)

    @property
    def complet(self) -> bool:
        return not self.manquants and not self.erreurs


def calculer_indicateurs(d: DonneesBrutes) -> ResultatCalcul:
    """Convertit les données brutes en indicateurs normalisés.

    Un dossier incomplet ou incohérent n'est pas scoré : il part en examen manuel.
    Une information manquante ne doit jamais être interprétée comme un risque.
    """
    r = ResultatCalcul()

    def present(nom: str, valeur) -> bool:
        if valeur is None:
            r.manquants.append(nom)
            return False
        return True

    # Régularité des flux et de l'épargne
    if present("mois_observes", d.mois_observes) and d.mois_observes <= 0:
        r.erreurs.append("La période d'observation doit être d'au moins un mois.")
    for nom, valeur, cible in (
        ("mois_avec_entrees", d.mois_avec_entrees, "regularite_flux"),
        ("mois_avec_epargne", d.mois_avec_epargne, "epargne"),
    ):
        if present(nom, valeur) and d.mois_observes:
            if not 0 <= valeur <= d.mois_observes:
                r.erreurs.append(f"« {nom} » doit être compris entre 0 et la période observée.")
            else:
                r.indicateurs[cible] = round(valeur / d.mois_observes, 4)

    # Retards : un client sans historique n'a pas de proportion de retards calculable.
    if present("echeances_total", d.echeances_total) & present(
        "echeances_en_retard", d.echeances_en_retard
    ):
        if d.echeances_total == 0:
            r.manquants.append("historique_de_remboursement")
        elif not 0 <= d.echeances_en_retard <= d.echeances_total:
            r.erreurs.append("Les échéances en retard dépassent le nombre total d'échéances.")
        else:
            r.indicateurs["retards"] = round(d.echeances_en_retard / d.echeances_total, 4)

    # Charge de dette
    if present("revenu_mensuel", d.revenu_mensuel) & present(
        "charges_mensuelles", d.charges_mensuelles
    ):
        if d.revenu_mensuel <= 0:
            r.erreurs.append("Le revenu mensuel doit être strictement positif.")
        elif d.charges_mensuelles < 0:
            r.erreurs.append("Les charges mensuelles ne peuvent pas être négatives.")
        else:
            ratio = d.charges_mensuelles / d.revenu_mensuel
            # Le modèle a été entraîné sur 0,1 à 1,2 : on borne et on le signale.
            borne = min(max(ratio, 0.1), 1.2)
            if borne != ratio:
                r.avertissements.append(
                    f"Charge de dette réelle : {ratio:.2f}, ramenée à {borne:.2f} "
                    "(plage du modèle : 0,10 à 1,20)."
                )
            r.indicateurs["charge_dette"] = round(borne, 4)

    assert set(r.indicateurs) <= set(VARIABLES)
    return r
