"""Analyses complémentaires pour le mémoire (chapitre 4).

Usage, depuis la racine du dépôt :
    pip install -r requirements-dev.txt matplotlib
    python analyses/analyse_complementaire.py

Le script reprend EXACTEMENT les données et la séparation de ``train.py`` (scénario « mixte »,
graine 42, 1 600 / 400 stratifié) et ajoute ce que le rapport d'entraînement ne contient pas :

1. score de Brier de référence (prédiction constante du taux de défaut) ;
2. courbe de calibration du modèle de production ;
3. effectif et taux de défaut observé par classe de risque (A à E) ;
4. courbe de stratégie : taux d'acceptation vs taux de défaut parmi les dossiers acceptés ;
5. ablation : apport de chaque famille de données (déclaratif, historique, Mobile Money, épargne) ;
6. écarts d'AUC appariés entre les trois algorithmes (bootstrap) ;
7. coefficients avec intervalles bootstrap et rapports de cotes ;
8. explication détaillée de deux dossiers types ;
9. temps de calcul du score et d'une évaluation complète (dimensionnement).

Sorties : ``analyses/sorties/resultats_complementaires.json`` et des figures PNG.
Tout est déterministe (graine 42). Les résultats portent sur des DONNÉES SIMULÉES.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.calibration import calibration_curve  # noqa: E402
from sklearn.metrics import brier_score_loss, roc_auc_score, roc_curve  # noqa: E402
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from scoring import LIBELLES, VARIABLES  # noqa: E402
from scoring.auth import Utilisateur  # noqa: E402
from scoring.features import DonneesBrutes  # noqa: E402
from scoring.modele import CHEMIN_MODELE_NOUVEAU_CLIENT, CLASSES, ModeleLogistique  # noqa: E402
from scoring.service import evaluer_demande  # noqa: E402
from scoring.simulation import SCENARIOS, generer  # noqa: E402
from scoring.stockage import DepotSQLite  # noqa: E402
from train import N, N_TEST, modeles  # noqa: E402

GRAINE = 42
N_BOOT = 1000
SORTIES = Path(__file__).resolve().parent / "sorties"

# Familles de données comparées dans l'ablation.
ENSEMBLES = {
    "Déclaratif seul (charge de dette)": ["charge_dette"],
    "Déclaratif + historique de remboursement": ["charge_dette", "retards"],
    "Déclaratif + Mobile Money + épargne (nouveau client)": [
        "charge_dette", "regularite_flux", "epargne"],
    "Complet (4 indicateurs)": VARIABLES,
}

def virgule(ax) -> None:
    """Séparateur décimal français sur les graduations."""
    fmt = matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:g}".replace(".", ","))
    for axe in (ax.xaxis, ax.yaxis):
        if isinstance(axe.get_major_formatter(), matplotlib.ticker.ScalarFormatter):
            axe.set_major_formatter(fmt)


STYLE = {"Régression logistique": ("-", "o"), "Forêt aléatoire": ("--", "s"),
         "Gradient boosting": (":", "^")}


def separer(df: pd.DataFrame):
    X, y = df[VARIABLES], df["defaut"].to_numpy()
    return train_test_split(X, y, df["zone"], test_size=N_TEST, stratify=y, random_state=GRAINE)


def indices_bootstrap(n: int, y: np.ndarray) -> list[np.ndarray]:
    rng = np.random.default_rng(GRAINE)
    out = []
    while len(out) < N_BOOT:
        idx = rng.integers(0, n, n)
        if y[idx].min() != y[idx].max():
            out.append(idx)
    return out


def ic(valeurs) -> list[float]:
    return [round(float(np.percentile(valeurs, 2.5)), 3), round(float(np.percentile(valeurs, 97.5)), 3)]


def r3(x) -> float:
    return round(float(x), 3)


def figure_roc(y_te, probas: dict, chemin: Path) -> None:
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    for nom, p in probas.items():
        fpr, tpr, _ = roc_curve(y_te, p)
        ls, _ = STYLE[nom]
        ax.plot(fpr, tpr, ls, color="black", lw=1.4,
                label=f"{nom} (AUC = {roc_auc_score(y_te, p):.3f})".replace(".", ","))
    ax.plot([0, 1], [0, 1], color="grey", lw=0.8, label="Hasard (AUC = 0,5)")
    ax.set_xlabel("Taux de faux positifs (bons payeurs signalés)")
    ax.set_ylabel("Taux de vrais positifs (défauts détectés)")
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    ax.set_xlim(0, 1), ax.set_ylim(0, 1.01)
    virgule(ax)
    fig.tight_layout(), fig.savefig(chemin, dpi=200), plt.close(fig)


def figure_scenarios(resultats: dict, chemin: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    noms = list(STYLE)
    for j, s in enumerate(SCENARIOS):
        for i, nom in enumerate(noms):
            r = resultats["scenarios"][s]["modeles"][nom]
            x = j + (i - 1) * 0.22
            lo, hi = r["auc_test_ic95"]
            ax.errorbar(x, r["auc_test"], yerr=[[r["auc_test"] - lo], [hi - r["auc_test"]]],
                        fmt=STYLE[nom][1], color="black", mfc="white" if i else "black",
                        capsize=3, lw=1, label=nom if j == 0 else None)
    ax.set_xticks(range(3), ["Linéaire", "Non linéaire", "Mixte (production)"])
    ax.set_ylabel("AUC sur le jeu de test (IC 95 %)")
    ax.set_ylim(0.6, 0.85)
    ax.grid(axis="y", color="0.9")
    ax.legend(fontsize=8, frameon=False, loc="upper left", ncol=3)
    virgule(ax)
    fig.tight_layout(), fig.savefig(chemin, dpi=200), plt.close(fig)


def figure_calibration(y_te, p, chemin: Path) -> list[dict]:
    frac, moy = calibration_curve(y_te, p, n_bins=8, strategy="quantile")
    fig, ax = plt.subplots(figsize=(4.8, 4.4))
    ax.plot([0, 1], [0, 1], color="grey", lw=0.8, label="Calibration parfaite")
    ax.plot(moy, frac, "-o", color="black", lw=1.4, label="Régression logistique (8 classes)")
    ax.set_xlabel("Probabilité de défaut estimée (moyenne par classe)")
    ax.set_ylabel("Taux de défaut observé")
    ax.set_xlim(0, 0.85), ax.set_ylim(0, 0.85)
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    virgule(ax)
    fig.tight_layout(), fig.savefig(chemin, dpi=200), plt.close(fig)
    return [{"predit": r3(a), "observe": r3(b)} for a, b in zip(moy, frac)]


def figure_strategie(y_te, p, chemin: Path) -> list[dict]:
    ordre = np.argsort(p)
    ys = y_te[ordre]
    n = len(ys)
    acc = np.arange(1, n + 1) / n
    taux = np.cumsum(ys) / np.arange(1, n + 1)
    fig, ax = plt.subplots(figsize=(5.4, 3.8))
    ax.plot(acc * 100, taux * 100, color="black", lw=1.4, label="Acceptation selon le score")
    ax.axhline(y_te.mean() * 100, color="grey", ls="--", lw=1,
               label=f"Sans score (tout accepter) : {y_te.mean():.1%}".replace(".", ","))
    pts = []
    for seuil, classe, *_ in CLASSES[:4]:
        a = float((p < seuil).mean())
        t = float(y_te[p < seuil].mean()) if a > 0 else float("nan")
        pts.append({"seuil": seuil, "jusqua_classe": classe, "taux_acceptation": r3(a),
                    "taux_defaut_acceptes": r3(t)})
        ax.plot(a * 100, t * 100, "o", color="black", mfc="white")
        ax.annotate(f"seuil {seuil:.2f}".replace(".", ","), (a * 100, t * 100),
                    textcoords="offset points", xytext=(4, -12), fontsize=7)
    ax.set_xlabel("Part des dossiers acceptés (%)")
    ax.set_ylabel("Taux de défaut parmi les acceptés (%)")
    ax.set_xlim(0, 100), ax.set_ylim(0, 35)
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    virgule(ax)
    fig.tight_layout(), fig.savefig(chemin, dpi=200), plt.close(fig)
    return pts


def figure_ablation(ablation: dict, chemin: Path) -> None:
    noms = list(ablation)
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for i, nom in enumerate(noms):
        r = ablation[nom]
        lo, hi = r["auc_test_ic95"]
        ax.errorbar(r["auc_test"], i, xerr=[[r["auc_test"] - lo], [hi - r["auc_test"]]],
                    fmt="o", color="black", capsize=3)
    ax.set_yticks(range(len(noms)), [n.replace(" (", "\n(") for n in noms], fontsize=8)
    ax.invert_yaxis()
    ax.axvline(0.5, color="grey", lw=0.8)
    ax.set_xlabel("AUC sur le jeu de test (IC 95 %), régression logistique")
    ax.set_xlim(0.45, 0.85)
    ax.grid(axis="x", color="0.9")
    virgule(ax)
    fig.tight_layout(), fig.savefig(chemin, dpi=200), plt.close(fig)


def figure_explication(facteurs: list[dict], titre: str, chemin: Path) -> None:
    fig, ax = plt.subplots(figsize=(5.6, 2.4))
    fs = facteurs[::-1]
    vals = [f["contribution"] for f in fs]
    ax.barh(range(len(fs)), vals, color=["0.25" if v > 0 else "0.75" for v in vals],
            edgecolor="black", lw=0.6)
    ax.set_yticks(range(len(fs)), [f"{f['libelle']} = {f['valeur']:.2f}".replace(".", ",")
                                   for f in fs], fontsize=8)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("Contribution au log-odds (> 0 : augmente le risque)")
    ax.set_title(titre, fontsize=9)
    virgule(ax)
    fig.tight_layout(), fig.savefig(chemin, dpi=200), plt.close(fig)


def main() -> None:
    SORTIES.mkdir(exist_ok=True)
    resultats_train = json.loads((RACINE / "models" / "resultats.json").read_text(encoding="utf-8"))
    out: dict = {"graine": GRAINE, "n": N, "n_test": N_TEST, "n_bootstrap": N_BOOT}

    df = generer(N, "mixte", GRAINE)
    X_tr, X_te, y_tr, y_te, _, _ = separer(df)
    boots = indices_bootstrap(len(y_te), y_te)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=GRAINE)

    # --- Modèle de production : vérification qu'on retrouve bien le JSON versionné -------
    prod = ModeleLogistique.charger()
    p_prod = np.array([prod.probabilite(r) for r in X_te.to_dict("records")])
    out["version_modele"] = prod.version
    out["auc_production_recalculee"] = r3(roc_auc_score(y_te, p_prod))

    # --- 1. Brier de référence ----------------------------------------------------------
    taux = float(y_tr.mean())
    out["brier"] = {
        "taux_defaut_apprentissage": r3(taux),
        "taux_defaut_test": r3(y_te.mean()),
        "brier_reference_constante": r3(brier_score_loss(y_te, np.full(len(y_te), taux))),
        "brier_modele": r3(brier_score_loss(y_te, p_prod)),
    }
    out["brier"]["brier_skill_score"] = r3(
        1 - out["brier"]["brier_modele"] / out["brier"]["brier_reference_constante"])

    # --- 2-4. Calibration, classes, stratégie -------------------------------------------
    out["calibration"] = figure_calibration(y_te, p_prod, SORTIES / "fig_calibration.png")
    bornes = [0.0] + [c[0] for c in CLASSES]
    classes = []
    for (bas, haut), (_, cl, lib, reco) in zip(zip(bornes, bornes[1:]), CLASSES):
        m = (p_prod >= bas) & (p_prod < haut)
        classes.append({"classe": cl, "libelle": lib, "recommandation": reco,
                        "intervalle": [bas, min(haut, 1.0)], "dossiers": int(m.sum()),
                        "part": r3(m.mean()),
                        "defaut_observe": r3(y_te[m].mean()) if m.any() else None,
                        "proba_moyenne": r3(p_prod[m].mean()) if m.any() else None})
    out["classes"] = classes
    out["strategie"] = figure_strategie(y_te, p_prod, SORTIES / "fig_strategie.png")

    # Matrice de confusion au seuil « avis favorable » (classes A-B, p < 0,20)
    fav = p_prod < CLASSES[1][0]
    out["confusion_seuil_favorable"] = {
        "seuil": CLASSES[1][0],
        "favorable_et_rembourse": int((fav & (y_te == 0)).sum()),
        "favorable_et_defaut": int((fav & (y_te == 1)).sum()),
        "non_favorable_et_rembourse": int((~fav & (y_te == 0)).sum()),
        "non_favorable_et_defaut": int((~fav & (y_te == 1)).sum()),
    }

    # --- 5. Ablation --------------------------------------------------------------------
    ablation = {}
    p_complet = None
    for nom, cols in ENSEMBLES.items():
        m = modeles(GRAINE)["Régression logistique"]
        cv_auc = cross_val_score(m, X_tr[cols], y_tr, cv=cv, scoring="roc_auc")
        m.fit(X_tr[cols], y_tr)
        p = m.predict_proba(X_te[cols])[:, 1]
        aucs = [roc_auc_score(y_te[i], p[i]) for i in boots]
        ablation[nom] = {"variables": cols, "auc_cv": r3(cv_auc.mean()),
                         "auc_cv_ecart_type": r3(cv_auc.std()),
                         "auc_test": r3(roc_auc_score(y_te, p)), "auc_test_ic95": ic(aucs),
                         "brier_test": r3(brier_score_loss(y_te, p)), "_p": p}
        if cols == VARIABLES:
            p_complet = p
    for nom, r in ablation.items():
        p = r.pop("_p")
        diffs = [roc_auc_score(y_te[i], p_complet[i]) - roc_auc_score(y_te[i], p[i]) for i in boots]
        r["ecart_avec_complet"] = r3(np.mean(diffs))
        r["ecart_avec_complet_ic95"] = ic(diffs)
    out["ablation"] = ablation
    figure_ablation(ablation, SORTIES / "fig_ablation.png")

    # --- 6. Comparaison appariée des trois algorithmes ----------------------------------
    probas = {}
    for nom, m in modeles(GRAINE).items():
        m.fit(X_tr, y_tr)
        probas[nom] = m.predict_proba(X_te)[:, 1]
    ref = probas["Régression logistique"]
    out["ecarts_algorithmes"] = {}
    for nom in ("Forêt aléatoire", "Gradient boosting"):
        diffs = [roc_auc_score(y_te[i], ref[i]) - roc_auc_score(y_te[i], probas[nom][i]) for i in boots]
        out["ecarts_algorithmes"][f"Logistique - {nom}"] = {
            "ecart_auc": r3(np.mean(diffs)), "ic95": ic(diffs),
            "part_bootstrap_logistique_meilleure": r3(np.mean(np.array(diffs) > 0))}
    figure_roc(y_te, probas, SORTIES / "fig_roc_mixte.png")
    figure_scenarios(resultats_train, SORTIES / "fig_auc_scenarios.png")

    # --- 7. Coefficients avec IC bootstrap (sur l'apprentissage) -------------------------
    rng = np.random.default_rng(GRAINE)
    coefs = []
    for _ in range(300):
        idx = rng.integers(0, len(y_tr), len(y_tr))
        m = modeles(GRAINE)["Régression logistique"].fit(X_tr.iloc[idx], y_tr[idx])
        coefs.append(m.named_steps["logisticregression"].coef_[0])
    coefs = np.array(coefs)
    out["coefficients"] = [
        {"variable": v, "libelle": LIBELLES[v], "coefficient": r3(prod.coefficients[v]),
         "ic95": ic(coefs[:, j]), "rapport_de_cotes_par_ecart_type": r3(np.exp(prod.coefficients[v])),
         "ecart_type_variable": r3(prod.ecarts_types[v])}
        for j, v in enumerate(VARIABLES)
    ]
    out["constante"] = r3(prod.constante)

    # --- 8. Deux dossiers types expliqués ------------------------------------------------
    exemples = {
        "commercante_reguliere": DonneesBrutes(12, 11, 9, 24, 1, 300_000, 60_000),
        "artisan_fragile": DonneesBrutes(12, 6, 2, 12, 5, 150_000, 135_000),
    }
    out["exemples"] = {}
    depot = DepotSQLite(":memory:")
    agent = Utilisateur("agent-demo", "agent")
    for k, (nom, brutes) in enumerate(exemples.items()):
        ev = evaluer_demande(depot, prod, agent, f"EX-{k + 1:03d}", "urbaine", 300_000, 12,
                             "Fonds de roulement", brutes)
        out["exemples"][nom] = {k2: ev[k2] for k2 in ("indicateurs", "probabilite", "classe",
                                                      "recommandation", "facteurs")}
        figure_explication(ev["facteurs"],
                           f"Dossier {k + 1} : p = {ev['probabilite']:.1%}, classe {ev['classe']}"
                           .replace(".", ","),
                           SORTIES / f"fig_explication_{k + 1}.png")
    nc = ModeleLogistique.charger(CHEMIN_MODELE_NOUVEAU_CLIENT)
    sans_historique = evaluer_demande(depot, prod, agent, "EX-003", "rurale", 150_000, 6,
                                      "Premier crédit", DonneesBrutes(12, 10, 6, 0, 0, 120_000, 18_000),
                                      modele_nouveau_client=nc)
    out["exemples"]["premier_credit"] = {k2: sans_historique[k2] for k2 in (
        "statut", "version_modele", "indicateurs", "probabilite", "classe", "recommandation",
        "facteurs", "avertissements")}
    figure_explication(sans_historique["facteurs"],
                       f"Dossier 3 (premier crédit) : p = {sans_historique['probabilite']:.1%}, "
                       f"classe {sans_historique['classe']}".replace(".", ","),
                       SORTIES / "fig_explication_3.png")

    # --- 9. Temps de calcul ---------------------------------------------------------------
    ind = out["exemples"]["commercante_reguliere"]["indicateurs"]
    t0 = time.perf_counter()
    for _ in range(10_000):
        prod.scorer(ind)
    t_score = (time.perf_counter() - t0) / 10_000
    t0 = time.perf_counter()
    for i in range(500):
        evaluer_demande(depot, prod, agent, f"PERF-{i}", "urbaine", 200_000, 12, "test",
                        exemples["commercante_reguliere"])
    t_eval = (time.perf_counter() - t0) / 500
    out["temps"] = {"score_ms": round(t_score * 1000, 4),
                    "evaluation_complete_sqlite_ms": round(t_eval * 1000, 3),
                    "remarque": "Mesure locale, base SQLite en mémoire ; Supabase ajoute la latence réseau."}

    (SORTIES / "resultats_complementaires.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
