import json
from pathlib import Path

import pandas as pd
import streamlit as st

from scoring import LIBELLES
from scoring.modele import CHEMIN_MODELE, CLASSES
from vues.commun import exiger, modele, modele_nouveau_client

exiger("modele")
st.title("Fiche du modèle")
m = modele()
brut = json.loads(Path(CHEMIN_MODELE).read_text(encoding="utf-8"))

st.markdown(f"""
- **Version** : `{m.version}`
- **Type** : régression logistique sur 4 indicateurs standardisés
- **Données** : 2 000 dossiers **simulés** (scénario `{brut['scenario_simulation']}`,
  graine {brut['graine']}), 1 600 en apprentissage et 400 en test
- **Usage** : aide à la décision. La décision et son motif reviennent à l'instance habilitée.
""")

st.subheader("Coefficients")
st.caption("Effet d'une hausse d'un écart-type de l'indicateur sur le log-odds du défaut.")
st.dataframe(pd.DataFrame({
    "Indicateur": [LIBELLES[v] for v in m.coefficients],
    "Coefficient": [round(c, 3) for c in m.coefficients.values()],
    "Rapport de cotes": [f"× {pow(2.718281828, c):.2f}" for c in m.coefficients.values()],
    "Moyenne d'entraînement": [round(m.moyennes[v], 3) for v in m.coefficients],
}), hide_index=True, width="stretch")

nc = modele_nouveau_client()
st.subheader("Modèle « nouveau client » (premier crédit)")
st.caption(f"Version `{nc.version}`. Même méthode, sans l'indicateur de retards, pour les "
           "clients qui n'ont jamais emprunté. Moins discriminant : voir le rapport ci-dessous.")
st.dataframe(pd.DataFrame({
    "Indicateur": [LIBELLES[v] for v in nc.coefficients],
    "Coefficient": [round(c, 3) for c in nc.coefficients.values()],
    "Rapport de cotes": [f"× {pow(2.718281828, c):.2f}" for c in nc.coefficients.values()],
}), hide_index=True, width="stretch")

st.subheader("Classes de risque")
st.dataframe(pd.DataFrame(
    [(c, lib, f"< {seuil:.0%}" if seuil <= 1 else "≥ 50 %", reco) for seuil, c, lib, reco in CLASSES],
    columns=["Classe", "Libellé", "Probabilité", "Recommandation"]),
    hide_index=True, width="stretch")

rapport = Path(CHEMIN_MODELE).with_name("rapport_entrainement.md")
if rapport.exists():
    st.subheader("Rapport d'entraînement")
    st.markdown(rapport.read_text(encoding="utf-8").split("\n", 1)[1])
