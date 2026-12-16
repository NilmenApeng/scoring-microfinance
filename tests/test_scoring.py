import pandas as pd
import pytest

from scoring import VARIABLES
from scoring.auth import comptes, hacher, verifier
from scoring.features import DonneesBrutes, calculer_indicateurs
from scoring.modele import CHEMIN_MODELE_NOUVEAU_CLIENT, ModeleLogistique
from scoring.service import AccesRefuse, enregistrer_decision, evaluer_demande, vue_dossiers
from scoring.simulation import SCENARIOS, generer
from scoring.stockage import DepotSQLite
from scoring.auth import Utilisateur

AGENT, COMITE = Utilisateur("a1", "agent"), Utilisateur("c1", "comite")


@pytest.fixture
def modele():
    return ModeleLogistique.charger()


@pytest.fixture
def depot():
    return DepotSQLite(":memory:")


def bon_dossier(**surcharges):
    base = dict(mois_observes=12, mois_avec_entrees=11, mois_avec_epargne=9,
                echeances_total=24, echeances_en_retard=1,
                revenu_mensuel=300_000, charges_mensuelles=60_000)
    return DonneesBrutes(**(base | surcharges))


# --- Simulation -----------------------------------------------------------------------

@pytest.mark.parametrize("scenario", SCENARIOS)
def test_simulation_reproductible(scenario):
    a, b = generer(500, scenario, 42), generer(500, scenario, 42)
    assert a.equals(b)
    assert not a.equals(generer(500, scenario, 7))


def test_simulation_bornes():
    df = generer(2000, "mixte", 42)
    for v in ("regularite_flux", "epargne", "retards"):
        assert df[v].between(0, 1).all()
    assert df["charge_dette"].between(0.1, 1.2).all()
    assert 0.15 < df["defaut"].mean() < 0.40


# --- Indicateurs ----------------------------------------------------------------------

def test_indicateurs_calcules():
    r = calculer_indicateurs(bon_dossier())
    assert r.complet
    assert r.indicateurs == {"regularite_flux": 0.9167, "epargne": 0.75,
                             "retards": 0.0417, "charge_dette": 0.2}


def test_donnee_manquante_part_en_examen_manuel():
    r = calculer_indicateurs(bon_dossier(revenu_mensuel=None))
    assert not r.complet and "revenu_mensuel" in r.manquants


def test_premier_credit_sans_historique_nest_pas_penalise():
    r = calculer_indicateurs(bon_dossier(echeances_total=0, echeances_en_retard=0))
    assert not r.complet and "historique_de_remboursement" in r.manquants
    assert "retards" not in r.indicateurs


def test_incoherence_detectee():
    r = calculer_indicateurs(bon_dossier(echeances_en_retard=30))
    assert r.erreurs


def test_charge_de_dette_bornee_et_signalee():
    r = calculer_indicateurs(bon_dossier(charges_mensuelles=600_000))
    assert r.indicateurs["charge_dette"] == 1.2 and r.avertissements


# --- Modèle ---------------------------------------------------------------------------

def test_score_et_explication(modele):
    s = modele.scorer({"regularite_flux": 0.3, "epargne": 0.2, "retards": 0.6, "charge_dette": 0.9})
    assert 0 < s.probabilite < 1 and s.classe in "ABCDE" and s.version_modele == modele.version
    assert {f.variable for f in s.facteurs} == set(VARIABLES)
    # Les contributions sont triées par importance et cohérentes avec la probabilité.
    assert abs(s.facteurs[0].contribution) >= abs(s.facteurs[-1].contribution)


def test_sens_des_effets(modele):
    bon = {"regularite_flux": 0.9, "epargne": 0.8, "retards": 0.05, "charge_dette": 0.2}
    mauvais = {"regularite_flux": 0.2, "epargne": 0.1, "retards": 0.7, "charge_dette": 1.1}
    assert modele.probabilite(bon) < modele.probabilite(mauvais)
    for v in VARIABLES:  # monotonie variable par variable
        pire = dict(bon, **{v: mauvais[v]})
        assert modele.probabilite(pire) > modele.probabilite(bon)


def test_somme_des_contributions_egale_le_logit(modele):
    import math
    x = {"regularite_flux": 0.4, "epargne": 0.3, "retards": 0.3, "charge_dette": 0.7}
    s = modele.scorer(x)
    logit = modele.constante + sum(f.contribution for f in s.facteurs)
    assert math.isclose(1 / (1 + math.exp(-logit)), s.probabilite, abs_tol=1e-3)


# --- Parcours métier ------------------------------------------------------------------

def test_parcours_complet(depot, modele):
    ev = evaluer_demande(depot, modele, AGENT, "CLI-001", "rurale", 200_000, 12, "Stock", bon_dossier())
    assert ev["statut"] == "score" and ev["probabilite"] is not None
    enregistrer_decision(depot, COMITE, ev["id_evaluation"], "accorde", "Bon historique, montant adapté.")
    df = vue_dossiers(depot)
    assert len(df) == 1 and df.loc[0, "decision"] == "accorde"
    actions = [j["action"] for j in depot.lister("journal")]
    assert actions == ["evaluation", "decision"]


def test_examen_manuel_enregistre(depot, modele):
    ev = evaluer_demande(depot, modele, AGENT, "CLI-002", "urbaine", 100_000, 6, "",
                         bon_dossier(mois_avec_epargne=None))
    assert ev["statut"] == "examen_manuel" and ev["probabilite"] is None
    assert "mois_avec_epargne" in ev["motif_examen"]


def test_meme_client_plusieurs_demandes(depot, modele):
    for _ in range(2):
        evaluer_demande(depot, modele, AGENT, "CLI-003", "urbaine", 50_000, 3, "", bon_dossier())
    assert len(depot.lister("clients")) == 1 and len(depot.lister("demandes")) == 2


def test_droits_par_role(depot, modele):
    with pytest.raises(AccesRefuse):
        evaluer_demande(depot, modele, COMITE, "CLI-004", "urbaine", 1, 1, "", bon_dossier())
    ev = evaluer_demande(depot, modele, AGENT, "CLI-004", "urbaine", 1000, 1, "", bon_dossier())
    with pytest.raises(AccesRefuse):
        enregistrer_decision(depot, AGENT, ev["id_evaluation"], "accorde", "Je m'auto-valide.")


def test_motif_obligatoire(depot, modele):
    ev = evaluer_demande(depot, modele, AGENT, "CLI-005", "urbaine", 1000, 1, "", bon_dossier())
    with pytest.raises(ValueError):
        enregistrer_decision(depot, COMITE, ev["id_evaluation"], "refuse", "non")


def test_premier_credit_score_par_le_modele_nouveau_client(depot, modele):
    nc = ModeleLogistique.charger(CHEMIN_MODELE_NOUVEAU_CLIENT)
    assert "retards" not in nc.variables
    brutes = bon_dossier(echeances_total=0, echeances_en_retard=0)
    ev = evaluer_demande(depot, modele, AGENT, "CLI-008", "rurale", 100_000, 6, "", brutes,
                         modele_nouveau_client=nc)
    assert ev["statut"] == "score" and ev["version_modele"] == nc.version
    assert {f["variable"] for f in ev["facteurs"]} == set(nc.variables)
    assert ev["avertissements"][0].startswith("Premier crédit")
    # Sans modèle « nouveau client », le comportement prudent reste l'examen manuel.
    ev2 = evaluer_demande(depot, modele, AGENT, "CLI-009", "rurale", 100_000, 6, "", brutes)
    assert ev2["statut"] == "examen_manuel"


def test_autre_manque_reste_en_examen_manuel_meme_avec_modele_nouveau_client(depot, modele):
    nc = ModeleLogistique.charger(CHEMIN_MODELE_NOUVEAU_CLIENT)
    brutes = bon_dossier(echeances_total=0, echeances_en_retard=0, revenu_mensuel=None)
    ev = evaluer_demande(depot, modele, AGENT, "CLI-010", "rurale", 100_000, 6, "", brutes,
                         modele_nouveau_client=nc)
    assert ev["statut"] == "examen_manuel"


# --- Authentification -----------------------------------------------------------------

def test_authentification():
    sel, emp = hacher("un-mot-de-passe-long")
    liste = {"awa": {"role": "agent", "sel": sel, "empreinte": emp}}
    assert verifier("awa", "un-mot-de-passe-long", liste).role == "agent"
    assert verifier("awa", "mauvais", liste) is None
    assert verifier("inconnu", "x", liste) is None


def test_mode_demo_seulement_sans_comptes():
    _, demo = comptes({})
    assert demo
    _, demo = comptes({"utilisateurs": {"awa": {"role": "agent", "sel": "00", "empreinte": "x"}}})
    assert not demo


# --- Reproductibilité ----------------------------------------------------------------------

def test_modele_versionne_reproductible(modele):
    """Relancer l'entraînement redonne les coefficients du modèle versionné dans Git."""
    import json
    from train import ajuster_production
    from scoring.modele import CHEMIN_MODELE

    ref = json.loads(CHEMIN_MODELE.read_text(encoding="utf-8"))
    nouveau = ajuster_production(ref["scenario_simulation"], ref["graine"])
    for v in VARIABLES:
        assert nouveau["coefficients"][v] == pytest.approx(ref["coefficients"][v], abs=1e-3)
    assert nouveau["constante"] == pytest.approx(ref["constante"], abs=1e-3)


def test_modele_nouveau_client_reproductible():
    import json
    from train import VARIABLES_NOUVEAU_CLIENT, ajuster_production

    ref = json.loads(CHEMIN_MODELE_NOUVEAU_CLIENT.read_text(encoding="utf-8"))
    assert ref["variables"] == VARIABLES_NOUVEAU_CLIENT
    nouveau = ajuster_production(ref["scenario_simulation"], ref["graine"], VARIABLES_NOUVEAU_CLIENT)
    for v in VARIABLES_NOUVEAU_CLIENT:
        assert nouveau["coefficients"][v] == pytest.approx(ref["coefficients"][v], abs=1e-3)


def test_ville_enregistree_et_visible(depot, modele):
    evaluer_demande(depot, modele, AGENT, "CLI-006", "rurale", 1000, 1, "", bon_dossier(), ville="Soubré")
    evaluer_demande(depot, modele, AGENT, "CLI-007", "urbaine", 1000, 1, "", bon_dossier())
    df = vue_dossiers(depot).set_index("id_client")
    assert df.loc["CLI-006", "ville"] == "Soubré" and df.loc["CLI-006", "zone"] == "rurale"
    assert pd.isna(df.loc["CLI-007", "ville"])


def test_villes_ont_une_zone_valide():
    from scoring import VILLES
    assert VILLES and set(VILLES.values()) <= {"urbaine", "rurale"}


def test_migration_base_locale_sans_ville(tmp_path):
    import sqlite3
    chemin = tmp_path / "ancienne.db"
    cx = sqlite3.connect(chemin)
    cx.execute("create table clients (id_client text primary key, zone text, cree_le text not null)")
    cx.commit(); cx.close()
    d = DepotSQLite(chemin)
    d.ajouter("clients", {"id_client": "X", "zone": "rurale", "ville": "Divo"})
    assert d.lister("clients")[0]["ville"] == "Divo"
