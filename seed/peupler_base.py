"""Peuple la base (SQLite locale ou Supabase) avec les données FICTIVES de démonstration.

Chaque demande passe par scoring.service.evaluer_demande : le client, la demande,
l'évaluation (score, classe, facteurs) et la ligne de journal sont produits par le
vrai parcours de l'application. Une partie des évaluations reçoit ensuite une décision
du comité via scoring.service.enregistrer_decision.

Usage, depuis la racine du dépôt :
    python seed/generer_donnees_demo.py          # (re)crée seed/donnees_demo.json
    python seed/peupler_base.py                  # SQLite : data/local.db
    python seed/peupler_base.py --sqlite autre.db
    python seed/peupler_base.py --supabase       # lit SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY,
                                                 # sinon .streamlit/secrets.toml [supabase]

Le script refuse de s'exécuter si des clients DEMO- existent déjà (sauf --forcer),
pour ne pas dupliquer les demandes. Pour repartir de zéro, voir seed/README.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from scoring.auth import Utilisateur  # noqa: E402
from scoring.features import DonneesBrutes  # noqa: E402
from scoring.modele import CHEMIN_MODELE_NOUVEAU_CLIENT, ModeleLogistique  # noqa: E402
from scoring.service import enregistrer_decision, evaluer_demande  # noqa: E402
from scoring.stockage import Depot, DepotSQLite, DepotSupabase  # noqa: E402

DONNEES_PAR_DEFAUT = Path(__file__).with_name("donnees_demo.json")

# Motifs de décision rédigés par le comité fictif, selon la classe de risque.
MOTIFS = {
    "accorde": [
        "Flux réguliers et épargne constante, capacité de remboursement suffisante.",
        "Bon historique de remboursement, charge de dette maîtrisée.",
        "Activité stable, avis favorable de l'agent confirmé par le score.",
    ],
    "refuse": [
        "Charge de dette trop élevée au regard des revenus déclarés.",
        "Retards de paiement fréquents sur les prêts précédents.",
        "Flux irréguliers et absence d'épargne, risque jugé trop élevé.",
    ],
    "complement": [
        "Fournir les relevés Mobile Money des six derniers mois.",
        "Justificatif de revenu à compléter avant nouvel examen.",
        "Visite de l'activité à programmer par l'agent avant décision.",
    ],
}

# Répartition des décisions par classe : (accorde, refuse, complement)
POLITIQUE = {
    "A": (0.95, 0.00, 0.05),
    "B": (0.85, 0.05, 0.10),
    "C": (0.45, 0.25, 0.30),
    "D": (0.10, 0.70, 0.20),
    "E": (0.02, 0.90, 0.08),
    None: (0.15, 0.15, 0.70),  # examen manuel
}


class DepotDate:
    """Enveloppe un dépôt pour dater les lignes créées à la date simulée.

    Sans elle, toutes les lignes seraient datées du jour du chargement et le tableau
    de bord n'aurait qu'un seul point.
    """

    def __init__(self, depot: Depot):
        self.depot = depot
        self.nom = depot.nom
        self.date = datetime.now(timezone.utc)

    def ajouter(self, table: str, ligne: dict[str, Any]) -> dict[str, Any]:
        ligne = dict(ligne)
        ligne.setdefault("horodatage" if table == "journal" else "cree_le",
                         self.date.isoformat(timespec="seconds"))
        return self.depot.ajouter(table, ligne)

    def lister(self, table: str, **filtres: Any) -> list[dict[str, Any]]:
        return self.depot.lister(table, **filtres)


def ouvrir_depot(args: argparse.Namespace) -> Depot:
    if not args.supabase:
        return DepotSQLite(args.sqlite)
    url = os.environ.get("SUPABASE_URL")
    cle = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    secrets = RACINE / ".streamlit" / "secrets.toml"
    if not (url and cle) and secrets.exists():
        conf = tomllib.loads(secrets.read_text(encoding="utf-8")).get("supabase", {})
        url, cle = url or conf.get("url"), cle or conf.get("service_role_key")
    if not (url and cle):
        sys.exit("Supabase : définir SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY, "
                 "ou remplir [supabase] dans .streamlit/secrets.toml.")
    return DepotSupabase(url, cle)


def peupler(depot: Depot, donnees: dict, graine: int = 2026,
            avec_decisions: bool = True, maintenant: datetime | None = None) -> dict[str, Any]:
    maintenant = maintenant or datetime.now(timezone.utc)
    rng = np.random.default_rng(graine)
    modele = ModeleLogistique.charger()
    modele_nc = ModeleLogistique.charger(CHEMIN_MODELE_NOUVEAU_CLIENT)
    d = DepotDate(depot)
    comite = [Utilisateur(c, "comite") for c in donnees["meta"]["comite"]]

    bilan: dict[str, Any] = {"demandes": 0, "statuts": Counter(), "classes": Counter(),
                             "decisions": Counter(), "ecarts": []}
    for dem in donnees["demandes"]:
        date_dem = maintenant - timedelta(days=dem["jours_avant"])
        d.date = date_dem
        ev = evaluer_demande(
            d, modele, Utilisateur(dem["agent"], "agent"),
            dem["id_client"], dem["zone"], dem["montant"], dem["duree_mois"], dem["objet"],
            DonneesBrutes(**dem["donnees_brutes"]), ville=dem.get("ville"),
            modele_nouveau_client=modele_nc,
        )
        bilan["demandes"] += 1
        bilan["statuts"][ev["statut"]] += 1
        if ev.get("classe"):
            bilan["classes"][ev["classe"]] += 1
        attendu = "examen_manuel" if dem["examen_manuel_attendu"] else "score"
        if ev["statut"] != attendu:
            bilan["ecarts"].append((dem["id_client"], attendu, ev["statut"]))

        # Les dossiers des 5 derniers jours restent en attente, comme dans la réalité.
        if not avec_decisions or dem["jours_avant"] < 5 or rng.random() > 0.85:
            continue
        decision = str(rng.choice(list(MOTIFS), p=POLITIQUE[ev.get("classe")]))
        d.date = min(date_dem + timedelta(days=float(rng.uniform(1, 5))), maintenant)
        enregistrer_decision(d, comite[int(rng.integers(len(comite)))], ev["id_evaluation"],
                             decision, str(rng.choice(MOTIFS[decision])))
        bilan["decisions"][decision] += 1
    return bilan


def charger_si_vide(depot: Depot, chemin: Path = DONNEES_PAR_DEFAUT) -> int:
    """Charge les données de démo dans une base SQLite encore vide.

    Appelée au démarrage de l'app : sans elle, la base locale (et celle de Streamlit
    Cloud, effacée à chaque redémarrage) serait vide. Ne touche jamais à Supabase ni à
    une base qui contient déjà des évaluations. Renvoie le nombre de demandes chargées.
    """
    if not isinstance(depot, DepotSQLite) or not chemin.exists():
        return 0
    if depot.lister("evaluations") or depot.lister("clients"):
        return 0
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    return peupler(depot, donnees, donnees["meta"]["graine"])["demandes"]


def main() -> None:
    p = argparse.ArgumentParser(description="Peuple la base avec les données de démo.")
    p.add_argument("--donnees", type=Path, default=DONNEES_PAR_DEFAUT)
    p.add_argument("--sqlite", type=Path, default=RACINE / "data" / "local.db")
    p.add_argument("--supabase", action="store_true", help="écrire dans Supabase")
    p.add_argument("--sans-decisions", action="store_true")
    p.add_argument("--forcer", action="store_true",
                   help="charger même si des clients DEMO- existent déjà")
    args = p.parse_args()

    if not args.donnees.exists():
        sys.exit(f"{args.donnees} introuvable : lancer d'abord seed/generer_donnees_demo.py")
    donnees = json.loads(args.donnees.read_text(encoding="utf-8"))
    depot = ouvrir_depot(args)

    premier = donnees["clients"][0]["id_client"]
    if depot.lister("clients", id_client=premier) and not args.forcer:
        sys.exit(f"La base {depot.nom} contient déjà les clients de démo ({premier}...). "
                 "Utiliser --forcer pour ajouter quand même, ou vider la base (seed/README.md).")

    bilan = peupler(depot, donnees, donnees["meta"]["graine"], not args.sans_decisions)
    print(f"Base : {depot.nom}")
    print(f"{bilan['demandes']} demandes évaluées : {dict(bilan['statuts'])}")
    print(f"Classes : {dict(sorted(bilan['classes'].items()))}")
    print(f"Décisions : {dict(bilan['decisions'])}")
    if bilan["ecarts"]:
        print(f"ATTENTION, {len(bilan['ecarts'])} statut(s) inattendu(s) : {bilan['ecarts'][:5]}")


if __name__ == "__main__":
    main()
