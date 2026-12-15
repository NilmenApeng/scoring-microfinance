# Données fictives de démonstration

Tout ce dossier sert à **peupler la base de démo**. Les données sont entièrement fictives : aucun nom,
téléphone ni adresse, seulement des identifiants `DEMO-0001`… et des montants en FCFA tirés au hasard.
L'entraînement du modèle n'utilise pas ces fichiers (il a ses propres données simulées dans `scoring/simulation.py`).

## Contenu

| Fichier | Rôle |
|---|---|
| `generer_donnees_demo.py` | Tire 120 clients et 208 demandes (graine fixe 2026, reproductible). |
| `donnees_demo.json` | Résultat de la génération, prêt à charger. |
| `peupler_base.py` | Charge le JSON en passant par `scoring.service` (score, facteurs, journal, décisions). |

## Ce que contiennent les données

- **Clients** : 72 en zone urbaine, 48 en zone rurale, répartis sur les 17 localités de `scoring.VILLES`
  (zone toujours cohérente avec la ville). Abidjan pèse le plus en ville ; côté rural, la boucle du cacao
  (Soubré, Méagui, Divo, Duékoué, Issia) et le nord (Ferkessédougou, Boundiali, Katiola).
- **Profils** : bons payeurs (38 %), intermédiaires (38 %), risqués (17 %), dossiers atypiques (7 %).
  Avec les modèles actuels, les 200 dossiers scorés se répartissent en A 89, B 37, C 38, D 7, E 29.
- **Dossiers atypiques** : premier crédit sans historique (scoré par le modèle « nouveau client »),
  et deux cas qui partent en examen manuel (8 dossiers) : retards supérieurs aux échéances,
  revenu non renseigné.
- **Demandes** : 100 000 à 2 325 000 FCFA, sur 3 à 24 mois. Objets : commerce, maquis, couture,
  moto-taxi, vivrier, campagne cacao/anacarde, élevage, attiéké, menuiserie.
- **Dates** : réparties sur les 6 derniers mois **avant le jour du chargement**, pour que le tableau de bord
  soit alimenté. Les dossiers de moins de 5 jours restent sans décision.
- **Décisions** : environ 85 % des autres dossiers, par le comité fictif `comite-1`, avec un motif rédigé
  et cohérent avec la classe (A/B surtout accordés, D/E surtout refusés, examen manuel surtout « complément »).
- **Auteurs fictifs** : agents `agent-koffi`, `agent-aya`, `agent-moussa`. Ce ne sont que des libellés :
  ils n'ont pas besoin d'exister dans les secrets.

## Utilisation

**En local et sur Streamlit Cloud sans Supabase, rien à faire** : au démarrage, l'app remplit
automatiquement la base SQLite si elle est vide (`charger_si_vide` dans `peupler_base.py`).
Une base qui contient déjà des données, ou une base Supabase, n'est jamais modifiée automatiquement.

Chargement manuel, depuis la racine du dépôt, après `pip install -r requirements.txt` :

```bash
python seed/peupler_base.py                 # base locale data/local.db
python seed/peupler_base.py --supabase      # Supabase (voir ci-dessous)
```

Pour Supabase, le script lit `SUPABASE_URL` et `SUPABASE_SERVICE_ROLE_KEY`, sinon la section `[supabase]`
de `.streamlit/secrets.toml`. Le schéma `supabase/schema.sql` doit déjà être appliqué.

Options : `--sans-decisions`, `--forcer` (charger même si des clients `DEMO-` existent), `--donnees autre.json`.
Pour un autre tirage : `python seed/generer_donnees_demo.py --graine 7 --clients 150 --demandes 260`.

## Repartir de zéro

- **SQLite** : arrêter l'app, supprimer `data/local.db` (Windows : `del data\local.db`) et relancer :
  les données de démo sont rechargées toutes seules.
- **Supabase** (éditeur SQL), supprime uniquement les données de démo :

```sql
delete from decisions where id_evaluation in (
  select e.id_evaluation from evaluations e join demandes d using (id_demande)
  where d.id_client like 'DEMO-%');
delete from evaluations where id_demande in (
  select id_demande from demandes where id_client like 'DEMO-%');
delete from demandes where id_client like 'DEMO-%';
delete from clients where id_client like 'DEMO-%';
delete from journal where utilisateur in ('agent-koffi', 'agent-aya', 'agent-moussa', 'comite-1');
```
