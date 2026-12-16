import pandas as pd
import streamlit as st

from scoring.service import AccesRefuse, enregistrer_decision, vue_dossiers
from vues.commun import LIBELLES_DECISION, depot, exiger, graphique_facteurs

u = exiger("dossiers")
st.title("Dossiers et décisions")

df = vue_dossiers(depot())
if df.empty:
    st.info("Aucune évaluation pour l'instant.")
    st.stop()

c1, c2, c3 = st.columns(3)
filtre_statut = c1.selectbox("Afficher", ["En attente de décision", "Tous", "Décidés"])
recherche = c2.text_input("Client (identifiant)")
classes = c3.multiselect("Classes", ["A", "B", "C", "D", "E"], placeholder="Toutes les classes")

vue = df
if filtre_statut == "En attente de décision":
    vue = vue[vue["decision"].isna()]
elif filtre_statut == "Décidés":
    vue = vue[vue["decision"].notna()]
if recherche:
    vue = vue[vue["id_client"].str.contains(recherche.strip(), case=False, na=False)]
if classes:
    vue = vue[vue["classe"].isin(classes)]

tableau = pd.DataFrame({
    "Date": vue["cree_le"].dt.tz_convert(None).dt.strftime("%d/%m/%Y %H:%M"),
    "Client": vue["id_client"],
    "Localité": vue["ville"].fillna("—"),
    "Montant (FCFA)": vue["montant"].map(lambda m: f"{m:,.0f}".replace(",", " ")),
    "Statut": vue["statut"].map({"score": "Scoré", "examen_manuel": "Examen manuel"}),
    "Proba. défaut": vue["probabilite"].map(lambda p: "" if pd.isna(p) else f"{p:.1%}"),
    "Classe": vue["classe"].fillna("—"),
    "Décision": vue["decision"].map(LIBELLES_DECISION).fillna("En attente"),
    "Agent": vue["agent"],
})
st.dataframe(tableau, hide_index=True, width="stretch")
st.download_button("Exporter en CSV", tableau.to_csv(index=False).encode("utf-8-sig"),
                   "dossiers.csv", "text/csv")

if vue.empty:
    st.stop()

st.divider()
etiquettes = {
    row.id_evaluation: f"{row.id_client} · {row.cree_le:%d/%m/%Y %H:%M} · "
                       f"{row.classe if pd.notna(row.classe) else 'examen manuel'}"
    for row in vue.itertuples()
}
choix = st.selectbox("Ouvrir un dossier", list(etiquettes), format_func=etiquettes.get)
r = vue.set_index("id_evaluation").loc[choix]

c1, c2 = st.columns([3, 2])
with c1:
    st.markdown(f"**Client** `{r['id_client']}` · {r['ville'] if pd.notna(r['ville']) else 'localité non précisée'} ({r['zone']}) · "
                f"**{r['montant']:,.0f} FCFA** sur {r['duree_mois']} mois".replace(",", " "))
    if r["statut"] == "score":
        st.markdown(f"Probabilité de défaut **{r['probabilite']:.1%}** · classe **{r['classe']}** "
                    f"· {r['recommandation']}")
        st.plotly_chart(graphique_facteurs(r["facteurs"]), width="stretch")
    else:
        st.warning(f"Examen manuel : {r['motif_examen']}")
    with st.expander("Données utilisées pour l'évaluation"):
        st.json({"donnees_brutes": r["donnees_brutes"], "indicateurs": r["indicateurs"],
                 "version_modele": r["version_modele"]})

with c2:
    st.subheader("Décision")
    if pd.notna(r["decision"]):
        st.markdown(f"**{LIBELLES_DECISION[r['decision']]}** par {r['decideur']}")
        st.caption(r["motif_decision"])
    if u.peut("decision"):
        with st.form("decision"):
            decision = st.radio("Décision", list(LIBELLES_DECISION),
                                format_func=LIBELLES_DECISION.get, horizontal=True)
            motif = st.text_area("Motif (obligatoire)",
                                 help="Expliquez la décision, surtout si elle s'écarte de la "
                                      "recommandation de l'outil.")
            if st.form_submit_button("Enregistrer la décision", type="primary"):
                try:
                    enregistrer_decision(depot(), u, choix, decision, motif)
                    st.success("Décision enregistrée.")
                    st.rerun()
                except (ValueError, AccesRefuse) as e:
                    st.error(str(e))
    else:
        st.caption("La décision revient à l'instance habilitée (rôle « comité »).")
