"""Génère les données FICTIVES de démonstration de l'app de scoring.

Aucune donnée réelle : les clients sont identifiés par un code pseudonymisé
(DEMO-0001...), sans nom, téléphone ni adresse. Les montants sont en FCFA et
suivent des ordres de grandeur plausibles pour la microfinance ivoirienne.

Usage :
    python seed/generer_donnees_demo.py                # écrit seed/donnees_demo.json
    python seed/generer_donnees_demo.py --graine 7 --clients 150 --demandes 260

Le fichier produit sert d'entrée à seed/peupler_base.py, qui crée les
évaluations via scoring.service : le score n'est jamais écrit à la main.
Les dates sont exprimées en jours avant le chargement, pour que le tableau
de bord (filtré sur les N derniers jours) reste alimenté quel que soit le
jour où la base est peuplée.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scoring import VILLES  # noqa: E402

SORTIE_PAR_DEFAUT = Path(__file__).with_name("donnees_demo.json")
PREFIXE_CLIENT = "DEMO-"

# Comptes fictifs utilisés comme auteurs des demandes et des décisions.
# Ils n'ont pas besoin d'exister dans les secrets : ce ne sont que des libellés.
AGENTS = ["agent-koffi", "agent-aya", "agent-moussa"]
COMITE = ["comite-1"]

# Objets de crédit fréquents en microfinance : (poids en zone urbaine, poids en zone rurale)
OBJETS = {
    "Commerce de détail (boutique, marché)": (0.34, 0.12),
    "Restauration / maquis": (0.14, 0.04),
    "Couture / coiffure": (0.12, 0.04),
    "Transport (moto-taxi, wôrô-wôrô)": (0.12, 0.06),
    "Agriculture vivrière": (0.03, 0.30),
    "Campagne cacao / anacarde": (0.01, 0.26),
    "Élevage (volaille, porcs)": (0.04, 0.12),
    "Transformation (attiéké, savon)": (0.08, 0.06),
    "Artisanat / menuiserie": (0.12, 0.00),
}

# Profils de comportement : part de l'échantillon, puis plages tirées uniformément pour
# la part de mois avec entrées, la part de mois avec épargne, le taux de retards et le
# ratio charges / revenu.
PROFILS = {
    "bon":      (0.38, (0.75, 1.00), (0.55, 0.90), (0.00, 0.12), (0.15, 0.50)),
    "moyen":    (0.38, (0.45, 0.80), (0.25, 0.60), (0.10, 0.35), (0.45, 0.85)),
    "risque":   (0.17, (0.25, 0.65), (0.05, 0.40), (0.25, 0.55), (0.70, 1.20)),
    # Dossiers incomplets ou incohérents : doivent partir en examen manuel.
    "atypique": (0.07, None, None, None, None),
}

# Poids relatifs des localités (liste fermée scoring.VILLES) ; Abidjan concentre la clientèle
# urbaine, la boucle du cacao (Soubré, Méagui, Divo...) une bonne part de la clientèle rurale.
POIDS_VILLES = {
    "Abidjan": 45, "Bouaké": 12, "Daloa": 9, "San-Pédro": 9, "Yamoussoukro": 8,
    "Korhogo": 7, "Man": 5, "Gagnoa": 5,
    "Soubré": 16, "Méagui": 12, "Divo": 14, "Duékoué": 10, "Issia": 9, "Bouaflé": 9,
    "Ferkessédougou": 10, "Boundiali": 10, "Katiola": 10,
}
assert set(POIDS_VILLES) == set(VILLES)

FENETRE_JOURS = 180  # période couverte par les demandes de démo


def _arrondi(x: float, pas: int = 5000) -> int:
    return int(max(pas, round(x / pas) * pas))


def _tirer_ville(rng: np.random.Generator) -> tuple[str, str]:
    noms = list(POIDS_VILLES)
    # 62 % de clients urbains, puis une localité selon les poids de sa zone
    zone = "urbaine" if rng.random() < 0.62 else "rurale"
    candidats = [v for v in noms if VILLES[v] == zone]
    poids = np.array([POIDS_VILLES[v] for v in candidats], dtype=float)
    return str(rng.choice(candidats, p=poids / poids.sum())), zone


def _tirer_objet(rng: np.random.Generator, zone: str) -> str:
    noms = list(OBJETS)
    idx = 0 if zone == "urbaine" else 1
    poids = np.array([OBJETS[n][idx] for n in noms])
    return str(rng.choice(noms, p=poids / poids.sum()))


def _donnees_normales(rng: np.random.Generator, profil: str, zone: str) -> dict:
    _, p_ent, p_epa, t_ret, r_ch = PROFILS[profil]
    mois = int(rng.choice([6, 9, 12, 12, 12, 18, 24]))
    mediane = 180_000 if zone == "urbaine" else 95_000  # revenu mensuel médian, FCFA
    revenu = _arrondi(rng.lognormal(np.log(mediane), 0.45))
    echeances = int(rng.integers(3, 37))  # échéances passées, tous prêts confondus
    return {
        "mois_observes": mois,
        "mois_avec_entrees": int(round(mois * rng.uniform(*p_ent))),
        "mois_avec_epargne": int(round(mois * rng.uniform(*p_epa))),
        "echeances_total": echeances,
        "echeances_en_retard": int(round(echeances * rng.uniform(*t_ret))),
        "revenu_mensuel": revenu,
        "charges_mensuelles": _arrondi(revenu * rng.uniform(*r_ch), 1000),
    }


def _donnees_atypiques(rng: np.random.Generator, k: int) -> tuple[dict, str]:
    """Cas particuliers : premier crédit (scoré par le modèle « nouveau client ») et dossiers
    incomplets ou incohérents, qui partent en examen manuel (règles de scoring/features.py)."""
    mois = int(rng.choice([6, 12]))
    base = {
        "mois_observes": mois,
        "mois_avec_entrees": mois - 1,
        "mois_avec_epargne": mois // 3,
        "echeances_total": 12,
        "echeances_en_retard": 1,
        "revenu_mensuel": _arrondi(rng.lognormal(np.log(130_000), 0.4)),
        "charges_mensuelles": 30_000,
    }
    cas = k % 3
    if cas == 0:
        base.update(echeances_total=0, echeances_en_retard=0)
        return base, None  # premier crédit : scoré sans historique, pas d'examen manuel
    if cas == 1:
        base.update(echeances_total=6, echeances_en_retard=8)
        return base, "incohérence : retards supérieurs aux échéances"
    base.update(revenu_mensuel=None)
    return base, "revenu mensuel non renseigné"


def _montant(rng: np.random.Generator, revenu: int | None, zone: str) -> tuple[int, int]:
    base = revenu or 120_000
    plafond = 3_000_000 if zone == "urbaine" else 1_500_000
    montant = int(np.clip(_arrondi(base * rng.uniform(1.5, 6.0), 25_000), 50_000, plafond))
    duree = int(rng.choice([3, 6, 6, 9, 12, 12, 12, 18, 24]))
    return montant, duree


def generer(graine: int = 2026, n_clients: int = 120, n_demandes: int = 208) -> dict:
    if not n_clients <= n_demandes <= 3 * n_clients:
        raise ValueError("Il faut entre 1 et 3 demandes par client.")
    rng = np.random.default_rng(graine)
    # Chaque client a au moins une demande ; les demandes en plus (2e, 3e) sont réparties
    # au hasard, ce qui donne exactement n_demandes.
    places = rng.choice(np.repeat(np.arange(n_clients), 2), n_demandes - n_clients, replace=False)
    nb_par_client = 1 + np.bincount(places, minlength=n_clients)
    noms_profils = list(PROFILS)
    parts = np.array([PROFILS[p][0] for p in noms_profils])

    clients, demandes = [], []
    n_atypiques = 0
    for i in range(1, n_clients + 1):
        ville, zone = _tirer_ville(rng)
        id_client = f"{PREFIXE_CLIENT}{i:04d}"
        profil = str(rng.choice(noms_profils, p=parts))
        nb = int(nb_par_client[i - 1])
        # Les demandes d'un même client sont espacées d'environ deux mois.
        premier = float(rng.uniform(60 * (nb - 1), FENETRE_JOURS))
        clients.append({"id_client": id_client, "ville": ville, "zone": zone,
                        "profil": profil})
        for j in range(nb):
            if profil == "atypique":
                brutes, attendu = _donnees_atypiques(rng, n_atypiques)
                n_atypiques += 1
            else:
                brutes, attendu = _donnees_normales(rng, profil, zone), None
            montant, duree = _montant(rng, brutes["revenu_mensuel"], zone)
            demandes.append({
                "id_client": id_client,
                "ville": ville,
                "zone": zone,
                "montant": montant,
                "duree_mois": duree,
                "objet": _tirer_objet(rng, zone),
                "agent": str(rng.choice(AGENTS)),
                "jours_avant": round(max(premier - 60 * j - float(rng.uniform(0, 15)), 0.05), 3),
                "donnees_brutes": brutes,
                # Informations de contrôle, non insérées en base :
                "profil": profil,
                "examen_manuel_attendu": attendu,
            })

    demandes.sort(key=lambda d: -d["jours_avant"])
    return {
        "meta": {
            "graine": graine,
            "avertissement": "Données entièrement fictives, générées aléatoirement.",
            "agents": AGENTS,
            "comite": COMITE,
        },
        "clients": clients,
        "demandes": demandes,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Génère les données fictives de démonstration.")
    p.add_argument("--graine", type=int, default=2026)
    p.add_argument("--clients", type=int, default=120)
    p.add_argument("--demandes", type=int, default=208)
    p.add_argument("--sortie", type=Path, default=SORTIE_PAR_DEFAUT)
    a = p.parse_args()
    data = generer(a.graine, a.clients, a.demandes)
    a.sortie.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(data['clients'])} clients, {len(data['demandes'])} demandes -> {a.sortie}")


if __name__ == "__main__":
    main()
