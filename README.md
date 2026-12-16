# Scoring de crédit pour une institution de microfinance

Prototype académique d'outil d'aide à la décision de crédit (thème 5, module « Méthodologie de
la rédaction scientifique »). L'agent saisit une demande, l'outil calcule une probabilité de
défaut expliquée, et l'instance habilitée enregistre une décision motivée.

> ⚠️ Le modèle est entraîné sur **données simulées**. Les scores illustrent la méthode ; ils ne
> mesurent pas le risque réel de clients et ne doivent pas servir à décider d'un vrai crédit.

## Fonctions

| Exigence du mémoire | Où dans l'app |
|---|---|
| F01 Connexion par rôle | Écran de connexion ; rôles `agent`, `comite`, `admin` |
| F02 Dossier, identifiant pseudonymisé | « Nouvelle évaluation » |
| F03 Contrôles de format et de cohérence | `scoring/features.py` |
| F04 Probabilité et version du modèle | Résultat de l'évaluation, enregistré en base |
| F05 Facteurs et limites | Graphique des contributions + avertissements |
| F06 Décision et motif humain | « Dossiers et décisions » (rôle `comite`) |
| F07 Historique consultable | « Dossiers et décisions », filtres, export CSV |
| F09 Journal horodaté | « Journal » (rôle `admin`) |
| Équité (annexe O) | Audit par zone : rapport d'entraînement et tableau de bord |

Non couverts : export PDF (F08), sauvegarde/restauration testée (F10), rectification tracée (F11).

**Données manquantes** : si une information manque ou se contredit, le dossier n'est pas scoré
et part en **examen manuel**. Une absence d'information n'est jamais traitée comme un risque.

**Premier crédit** : un client qui n'a jamais emprunté n'a pas d'indicateur de retards. Il est
scoré par un second modèle, « nouveau client » (`models/modele_nouveau_client.json`), entraîné
sans cet indicateur, avec un avertissement : ce modèle est moins discriminant (voir le rapport
d'entraînement).

## Données simulées et entraînement

```bash
python train.py                          # scénario « mixte », graine 42
python train.py --scenario lineaire      # autre scénario pour le modèle de production
```

Le premier protocole simulait le défaut avec une fonction logistique linéaire, ce qui avantage
mécaniquement la régression logistique. `train.py` compare désormais les trois modèles sur
**trois scénarios de génération** (`lineaire`, `non_lineaire`, `mixte`, voir
`scoring/simulation.py`), avec :

- 2 000 dossiers, 1 600 en apprentissage et 400 en test (stratifié), graine 42 ;
- validation croisée à 5 plis, puis AUC (IC bootstrap 95 %) et score de Brier sur le test ;
- hyperparamètres fixés à l'avance, sans réglage sur le test ;
- une règle de choix fixée avant les essais : la régression logistique est retenue pour son
  explicabilité si elle reste à moins de 0,02 d'AUC du meilleur modèle en validation croisée.

Sorties : `models/modele_production.json` (coefficients lisibles), `models/modele_nouveau_client.json`,
`models/rapport_entrainement.md`,
`models/resultats.json`, `data/donnees_simulees_mixte.csv`. Un test vérifie que le réentraînement
redonne les coefficients versionnés.

Analyses complémentaires utilisées dans le mémoire (calibration, classes de risque, ablation
par famille de données, écarts appariés entre modèles, exemples expliqués, temps de calcul) :

```bash
pip install matplotlib
python analyses/analyse_complementaire.py   # sorties dans analyses/sorties/
```

## Lancer en local

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q
streamlit run app.py
```

Sans fichier de secrets, l'app fonctionne en **mode démo** : base SQLite locale (`data/local.db`)
et comptes `demo-agent`, `demo-comite`, `demo-admin` (mot de passe `demo`).

Pour remplir la base avec des dossiers de démonstration, voir `seed/README.md`.

## Démo publique sur Streamlit Community Cloud (sans Supabase)

Pour une démonstration sur données fictives, aucun secret n'est nécessaire :

1. Sur [share.streamlit.io](https://share.streamlit.io), connectez-vous avec GitHub (autorisez
   l'accès aux dépôts privés si le dépôt est privé).
2. *Create app* > *Deploy a public app from GitHub* : ce dépôt, branche `main`, fichier `app.py`.
   Dans *Advanced settings*, choisissez Python 3.12 et laissez *Secrets* vide.
3. Une fois l'app lancée : *Share* > *Make this app public* (une app issue d'un dépôt privé est
   privée par défaut).

Sans secrets, l'app utilise une base SQLite locale remplie automatiquement au démarrage avec
les données fictives (`seed/donnees_demo.json`) et passe en mode démo (comptes `demo-agent`,
`demo-comite`, `demo-admin`, mot de passe `demo`). La base repart des données fictives à chaque
redémarrage du serveur : ce que saisissent les visiteurs n'est pas conservé. Ne saisissez
jamais de vraies données clients dans cette démo.

## Déploiement avec de vraies données : Supabase + Streamlit Community Cloud

1. **Supabase** : créez un projet, puis *SQL Editor* > collez `supabase/schema.sql` > *Run*.
   Récupérez l'URL du projet et la clé `service_role` (*Project Settings* > *API*).
2. **Comptes** : pour chaque personne, `python scripts/hacher_mot_de_passe.py <identifiant> <role>`
   et gardez le bloc affiché.
3. **Streamlit Community Cloud** : *Create app* > ce dépôt, branche `main`, fichier `app.py`.
   Dans *Advanced settings* > *Secrets*, collez le contenu de `.streamlit/secrets.toml.example`
   complété (bloc `[supabase]` + blocs `[utilisateurs.*]`).

La clé `service_role` reste côté serveur (secrets Streamlit) et n'est jamais envoyée au
navigateur. Les tables ont la sécurité par ligne (RLS) activée sans politique : la clé publique
`anon` n'y a donc aucun accès. Ne committez jamais `.streamlit/secrets.toml`.

## Structure

```
app.py                  connexion et navigation
vues/                   pages Streamlit
scoring/simulation.py   génération des données (3 scénarios)
scoring/features.py     calcul des indicateurs et contrôles
scoring/modele.py       score, classes de risque, explication
scoring/service.py      parcours métier (évaluer, décider, journaliser)
scoring/stockage.py     Supabase ou SQLite
scoring/auth.py         comptes et droits par rôle
train.py                entraînement reproductible
supabase/schema.sql     schéma PostgreSQL
tests/                  tests automatiques (pytest)
```
