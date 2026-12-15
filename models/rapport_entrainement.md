# Rapport d'entraînement

Généré le 2026-12-15 23:05 UTC par `python train.py --scenario mixte --graine 42`.

Environnement : python 3.13.18, numpy 2.5.3, pandas 3.0.5, scikit-learn 1.10.0.

Protocole : 2000 dossiers par scénario, 1600 en apprentissage et 400 en test (stratifié), validation croisée à 5 plis sur l'apprentissage, IC bootstrap (1000 tirages) sur le test. Hyperparamètres fixés à l'avance (voir `train.py`).

## Scénario `lineaire`

Taux de défaut simulé : 30.6%.

| Modèle | AUC CV (moy. ± é.-t.) | AUC test [IC 95 %] | Brier test |
|---|---|---|---|
| Régression logistique | 0.761 ± 0.021 | 0.767 [0.717 ; 0.815] | 0.171 |
| Forêt aléatoire | 0.738 ± 0.028 | 0.756 [0.704 ; 0.804] | 0.175 |
| Gradient boosting | 0.715 ± 0.034 | 0.722 [0.672 ; 0.778] | 0.189 |

## Scénario `non_lineaire`

Taux de défaut simulé : 26.9%.

| Modèle | AUC CV (moy. ± é.-t.) | AUC test [IC 95 %] | Brier test |
|---|---|---|---|
| Régression logistique | 0.756 ± 0.012 | 0.741 [0.682 ; 0.800] | 0.165 |
| Forêt aléatoire | 0.778 ± 0.029 | 0.756 [0.700 ; 0.815] | 0.157 |
| Gradient boosting | 0.758 ± 0.028 | 0.760 [0.708 ; 0.818] | 0.161 |

## Scénario `mixte` (modèle de production)

Taux de défaut simulé : 28.1%.

| Modèle | AUC CV (moy. ± é.-t.) | AUC test [IC 95 %] | Brier test |
|---|---|---|---|
| Régression logistique | 0.769 ± 0.024 | 0.740 [0.686 ; 0.795] | 0.171 |
| Forêt aléatoire | 0.761 ± 0.018 | 0.724 [0.668 ; 0.781] | 0.176 |
| Gradient boosting | 0.739 ± 0.011 | 0.703 [0.643 ; 0.763] | 0.186 |

## Choix du modèle de production

La régression logistique reste à moins de 0.02 d'AUC du meilleur modèle en validation croisée (écart : 0.000). Elle est retenue pour son explicabilité, conformément à la règle fixée.

Version : `logit-mixte-g42-758049db`.

## Modèle « nouveau client » (premier crédit)

Un client sans prêt antérieur n'a pas d'indicateur de retards. Une seconde régression logistique, entraînée sur les mêmes dossiers sans cet indicateur, le score à partir des seules données Mobile Money, épargne et charge de dette.

| Modèle | AUC CV (moy. ± é.-t.) | AUC test [IC 95 %] | Brier test |
|---|---|---|---|
| Régression logistique sans retards | 0.725 ± 0.027 | 0.694 [0.639 ; 0.751] | 0.182 |
| Régression logistique complète | 0.769 ± 0.024 | 0.740 [0.686 ; 0.795] | 0.171 |

Version : `logit-nc-mixte-g42-0d20850f`. Limite : il est entraîné sur des clients qui ont un historique ; de vrais primo-emprunteurs peuvent avoir un profil différent.

## Audit d'équité par zone (modèle de production, jeu de test)

La zone n'est pas une variable du modèle. Des écarts peuvent tout de même apparaître par des variables corrélées (ici, la régularité des flux).

| zone    |   dossiers |   defaut_observe |   defaut_predit |   taux_avis_favorable |
|:--------|-----------:|-----------------:|----------------:|----------------------:|
| rurale  |        159 |            0.283 |           0.306 |                 0.371 |
| urbaine |        241 |            0.282 |           0.262 |                 0.465 |

## Limites

Ces résultats décrivent le comportement des modèles sur des données simulées. Ils ne mesurent ni le risque réel des clients ni la valeur d'un seuil de décision.
