"""Le jeu de démo passe par le vrai parcours et produit les statuts attendus."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "seed"))

from generer_donnees_demo import generer  # noqa: E402
from peupler_base import peupler  # noqa: E402

from scoring import VILLES  # noqa: E402
from scoring.service import vue_dossiers  # noqa: E402
from scoring.stockage import DepotSQLite  # noqa: E402


def test_generation_reproductible_et_sans_donnee_personnelle():
    a, b = generer(graine=3, n_clients=30, n_demandes=50), generer(3, 30, 50)
    assert a == b
    assert len(a["demandes"]) == 50
    assert all(c["id_client"].startswith("DEMO-") for c in a["clients"])
    assert set(a["clients"][0]) == {"id_client", "ville", "zone", "profil"}
    assert all(VILLES[c["ville"]] == c["zone"] for c in a["clients"])


def test_peuplement_sqlite():
    donnees = generer(graine=3, n_clients=40, n_demandes=60)
    depot = DepotSQLite(":memory:")
    bilan = peupler(depot, donnees, graine=3)
    assert bilan["ecarts"] == []
    assert bilan["demandes"] == len(donnees["demandes"])
    assert len(depot.lister("clients")) == 40
    vue = vue_dossiers(depot)
    assert len(vue) == bilan["demandes"]
    assert vue["cree_le"].nunique() > 1  # dates étalées, pas toutes « maintenant »
    assert vue["decision"].notna().any()
    assert vue["ville"].notna().all()


def test_chargement_auto_uniquement_si_base_vide():
    from peupler_base import charger_si_vide

    depot = DepotSQLite(":memory:")
    assert charger_si_vide(depot) == 208
    assert charger_si_vide(depot) == 0  # déjà remplie : rien n'est ajouté
    assert len(depot.lister("demandes")) == 208
