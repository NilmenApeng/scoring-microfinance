"""Script d'entraînement reproductible.

Usage :
    python train.py                    # scénario « mixte », graine 42
    python train.py --scenario lineaire --graine 7

Le script :
1. génère 2 000 dossiers synthétiques pour CHAQUE scénario (lineaire, non_lineaire, mixte) ;
2. sépare 1 600 dossiers d'apprentissage et 400 de test (stratifié sur le défaut) ;
3. compare trois modèles avec les MÊMES données, la même validation croisée (5 plis)
   et des hyperparamètres fixés à l'avance (aucun réglage sur le jeu de test) ;
4. mesure AUC ROC (avec intervalle bootstrap à 95 %) et score de Brier sur le test ;
5. audite les écarts entre zones (variable non utilisée par le modèle) ;
6. exporte le modèle de production (régression logistique du scénario choisi) en JSON,
   ainsi qu'un modèle « nouveau client » sans l'indicateur de retards, pour les premiers
   crédits, le jeu de données en CSV et un rapport Markdown.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from scoring import VARIABLES
from scoring.modele import CLASSES
from scoring.simulation import SCENARIOS, generer

# Modèle « nouveau client » : sans historique de remboursement (premier crédit).
VARIABLES_NOUVEAU_CLIENT = [v for v in VARIABLES if v != "retards"]

RACINE = Path(__file__).resolve().parent
N, N_TEST = 2000, 400
N_BOOTSTRAP = 1000
ECART_AUC_TOLERE = 0.02  # règle de choix fixée AVANT les essais


def modeles(graine: int) -> dict:
    """Hyperparamètres fixés à l'avance, raisonnables pour chaque famille, non optimisés."""
    return {
        "Régression logistique": make_pipeline(StandardScaler(), LogisticRegression()),  # L2, C=1 par défaut
        "Forêt aléatoire": RandomForestClassifier(
            n_estimators=300, min_samples_leaf=10, random_state=graine, n_jobs=-1
        ),
        "Gradient boosting": HistGradientBoostingClassifier(
            learning_rate=0.05, max_iter=200, max_leaf_nodes=15, min_samples_leaf=20,
            random_state=graine,
        ),
    }


def auc_bootstrap(y: np.ndarray, p: np.ndarray, graine: int) -> tuple[float, float]:
    rng = np.random.default_rng(graine)
    aucs = []
    for _ in range(N_BOOTSTRAP):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        aucs.append(roc_auc_score(y[idx], p[idx]))
    return float(np.percentile(aucs, 2.5)), float(np.percentile(aucs, 97.5))


def evaluer_scenario(scenario: str, graine: int) -> tuple[dict, pd.DataFrame, dict]:
    df = generer(N, scenario, graine)
    X, y = df[VARIABLES], df["defaut"].to_numpy()
    X_tr, X_te, y_tr, y_te, _, zone_te = train_test_split(
        X, y, df["zone"], test_size=N_TEST, stratify=y, random_state=graine
    )
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=graine)

    resultats, ajustes = {}, {}
    for nom, m in modeles(graine).items():
        cv_auc = cross_val_score(m, X_tr, y_tr, cv=cv, scoring="roc_auc")
        m.fit(X_tr, y_tr)
        p = m.predict_proba(X_te)[:, 1]
        bas, haut = auc_bootstrap(y_te, p, graine)
        resultats[nom] = {
            "auc_cv_moyenne": round(float(cv_auc.mean()), 3),
            "auc_cv_ecart_type": round(float(cv_auc.std()), 3),
            "auc_test": round(float(roc_auc_score(y_te, p)), 3),
            "auc_test_ic95": [round(bas, 3), round(haut, 3)],
            "brier_test": round(float(brier_score_loss(y_te, p)), 3),
        }
        ajustes[nom] = (m, p)

    # Audit d'équité sur le modèle de production (logistique).
    _, p_log = ajustes["Régression logistique"]
    seuil_favorable = CLASSES[1][0]  # classes A et B = avis favorable
    audit = (
        pd.DataFrame({"zone": zone_te.to_numpy(), "defaut": y_te, "p": p_log})
        .assign(favorable=lambda d: d["p"] < seuil_favorable)
        .groupby("zone")
        .agg(dossiers=("defaut", "size"), defaut_observe=("defaut", "mean"),
             defaut_predit=("p", "mean"), taux_avis_favorable=("favorable", "mean"))
        .round(3)
    )
    # Modèle « nouveau client » : mêmes données, sans l'indicateur de retards.
    nc = modeles(graine)["Régression logistique"]
    cv_nc = cross_val_score(nc, X_tr[VARIABLES_NOUVEAU_CLIENT], y_tr, cv=cv, scoring="roc_auc")
    nc.fit(X_tr[VARIABLES_NOUVEAU_CLIENT], y_tr)
    p_nc = nc.predict_proba(X_te[VARIABLES_NOUVEAU_CLIENT])[:, 1]
    bas, haut = auc_bootstrap(y_te, p_nc, graine)
    perf_nc = {
        "auc_cv_moyenne": round(float(cv_nc.mean()), 3),
        "auc_cv_ecart_type": round(float(cv_nc.std()), 3),
        "auc_test": round(float(roc_auc_score(y_te, p_nc)), 3),
        "auc_test_ic95": [round(bas, 3), round(haut, 3)],
        "brier_test": round(float(brier_score_loss(y_te, p_nc)), 3),
    }
    contexte = {
        "df": df, "modele": ajustes["Régression logistique"][0], "X_tr": X_tr,
        "modele_nc": nc, "perf_nc": perf_nc,
        "taux_defaut": round(float(y.mean()), 3), "audit": audit,
    }
    return resultats, df, contexte


def ajuster_production(scenario: str, graine: int, variables: list[str] = VARIABLES) -> dict:
    """Réentraîne seulement un modèle logistique (utilisé par les tests de reproductibilité)."""
    df = generer(N, scenario, graine)
    X, y = df[VARIABLES], df["defaut"].to_numpy()
    X_tr, _, y_tr, _ = train_test_split(X, y, test_size=N_TEST, stratify=y, random_state=graine)
    pipe = modeles(graine)["Régression logistique"].fit(X_tr[variables], y_tr)
    return exporter_modele(pipe, X_tr[variables], scenario, graine, "")


def exporter_modele(pipe, X_tr: pd.DataFrame, scenario: str, graine: int, version: str) -> dict:
    scaler, lr = pipe.named_steps["standardscaler"], pipe.named_steps["logisticregression"]
    variables = list(X_tr.columns)
    return {
        "version": version,
        "type": "regression_logistique",
        "scenario_simulation": scenario,
        "graine": graine,
        "variables": variables,
        "standardisation": {
            "moyennes": dict(zip(variables, map(float, scaler.mean_))),
            "ecarts_types": dict(zip(variables, map(float, scaler.scale_))),
        },
        "coefficients": dict(zip(variables, map(float, lr.coef_[0]))),
        "constante": float(lr.intercept_[0]),
        "bornes_entrainement": {
            v: [float(X_tr[v].min()), float(X_tr[v].max())] for v in variables
        },
    }


def version(modele: dict, prefixe: str, scenario: str, graine: int) -> str:
    """Version déterministe : même graine + même scénario + mêmes bibliothèques = même version."""
    empreinte = hashlib.sha256(json.dumps(modele["coefficients"], sort_keys=True).encode()).hexdigest()
    return f"{prefixe}-{scenario}-g{graine}-{empreinte[:8]}"


def tableau_md(resultats: dict) -> str:
    lignes = [
        "| Modèle | AUC CV (moy. ± é.-t.) | AUC test [IC 95 %] | Brier test |",
        "|---|---|---|---|",
    ]
    for nom, r in resultats.items():
        lignes.append(
            f"| {nom} | {r['auc_cv_moyenne']:.3f} ± {r['auc_cv_ecart_type']:.3f} | "
            f"{r['auc_test']:.3f} [{r['auc_test_ic95'][0]:.3f} ; {r['auc_test_ic95'][1]:.3f}] | "
            f"{r['brier_test']:.3f} |"
        )
    return "\n".join(lignes)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--scenario", choices=SCENARIOS, default="mixte",
                    help="scénario utilisé pour le modèle de production (défaut : mixte)")
    ap.add_argument("--graine", type=int, default=42)
    args = ap.parse_args()

    tous, ctx_prod = {}, None
    for s in SCENARIOS:
        print(f"Scénario {s}…")
        res, _, ctx = evaluer_scenario(s, args.graine)
        tous[s] = {"taux_defaut": ctx["taux_defaut"], "modeles": res}
        if s == args.scenario:
            ctx_prod = ctx

    modele = exporter_modele(ctx_prod["modele"], ctx_prod["X_tr"], args.scenario, args.graine, "")
    modele["version"] = version(modele, "logit", args.scenario, args.graine)
    modele["performances_test"] = tous[args.scenario]["modeles"]["Régression logistique"]

    modele_nc = exporter_modele(ctx_prod["modele_nc"], ctx_prod["X_tr"][VARIABLES_NOUVEAU_CLIENT],
                                args.scenario, args.graine, "")
    modele_nc["version"] = version(modele_nc, "logit-nc", args.scenario, args.graine)
    modele_nc["performances_test"] = ctx_prod["perf_nc"]

    (RACINE / "models").mkdir(exist_ok=True)
    (RACINE / "data").mkdir(exist_ok=True)
    (RACINE / "models" / "modele_production.json").write_text(
        json.dumps(modele, indent=2, ensure_ascii=False), encoding="utf-8")
    (RACINE / "models" / "modele_nouveau_client.json").write_text(
        json.dumps(modele_nc, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx_prod["df"].to_csv(RACINE / "data" / f"donnees_simulees_{args.scenario}.csv", index=False)

    environnement = {
        "python": platform.python_version(), "numpy": np.__version__,
        "pandas": pd.__version__, "scikit-learn": sklearn.__version__,
    }
    (RACINE / "models" / "resultats.json").write_text(json.dumps(
        {"graine": args.graine, "n": N, "n_test": N_TEST, "environnement": environnement,
         "scenarios": tous}, indent=2, ensure_ascii=False), encoding="utf-8")

    # Règle de choix décidée avant les essais.
    prod = tous[args.scenario]["modeles"]
    meilleur = max(prod, key=lambda k: prod[k]["auc_cv_moyenne"])
    ecart = prod[meilleur]["auc_cv_moyenne"] - prod["Régression logistique"]["auc_cv_moyenne"]
    if ecart > ECART_AUC_TOLERE:
        verdict = (f"⚠️ {meilleur} dépasse la régression logistique de {ecart:.3f} d'AUC en "
                   f"validation croisée (> {ECART_AUC_TOLERE}). La règle de choix impose de "
                   "réexaminer le modèle de production.")
    else:
        verdict = (f"La régression logistique reste à moins de {ECART_AUC_TOLERE} d'AUC du "
                   f"meilleur modèle en validation croisée (écart : {max(ecart, 0):.3f}). "
                   "Elle est retenue pour son explicabilité, conformément à la règle fixée.")

    sections = [
        "# Rapport d'entraînement",
        f"Généré le {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC par `python train.py "
        f"--scenario {args.scenario} --graine {args.graine}`.",
        f"Environnement : {', '.join(f'{k} {v}' for k, v in environnement.items())}.",
        f"Protocole : {N} dossiers par scénario, {N - N_TEST} en apprentissage et {N_TEST} en "
        "test (stratifié), validation croisée à 5 plis sur l'apprentissage, IC bootstrap "
        f"({N_BOOTSTRAP} tirages) sur le test. Hyperparamètres fixés à l'avance (voir `train.py`).",
    ]
    for s, r in tous.items():
        marque = " (modèle de production)" if s == args.scenario else ""
        sections += [f"## Scénario `{s}`{marque}",
                     f"Taux de défaut simulé : {r['taux_defaut']:.1%}.", tableau_md(r["modeles"])]
    sections += [
        "## Choix du modèle de production", verdict,
        f"Version : `{modele['version']}`.",
        "## Modèle « nouveau client » (premier crédit)",
        "Un client sans prêt antérieur n'a pas d'indicateur de retards. Une seconde régression "
        "logistique, entraînée sur les mêmes dossiers sans cet indicateur, le score à partir des "
        "seules données Mobile Money, épargne et charge de dette.",
        tableau_md({"Régression logistique sans retards": ctx_prod["perf_nc"],
                    "Régression logistique complète": prod["Régression logistique"]}),
        f"Version : `{modele_nc['version']}`. Limite : il est entraîné sur des clients qui ont "
        "un historique ; de vrais primo-emprunteurs peuvent avoir un profil différent.",
        "## Audit d'équité par zone (modèle de production, jeu de test)",
        "La zone n'est pas une variable du modèle. Des écarts peuvent tout de même apparaître "
        "par des variables corrélées (ici, la régularité des flux).",
        ctx_prod["audit"].to_markdown(),
        "## Limites",
        "Ces résultats décrivent le comportement des modèles sur des données simulées. Ils ne "
        "mesurent ni le risque réel des clients ni la valeur d'un seuil de décision.",
    ]
    (RACINE / "models" / "rapport_entrainement.md").write_text(
        "\n\n".join(sections) + "\n", encoding="utf-8")
    print("\n\n".join(sections[4:]))


if __name__ == "__main__":
    main()
