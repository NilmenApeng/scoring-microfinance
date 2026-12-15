import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from scoring.service import vue_dossiers
from vues.commun import BLEU, CLASSES_COULEURS, depot, exiger

exiger("tableau_de_bord")
st.title("Tableau de bord")

df = vue_dossiers(depot())
if df.empty:
    st.info("Aucune évaluation pour l'instant : créez-en une dans « Nouvelle évaluation ».")
    st.stop()

periode = st.segmented_control("Période", ["7 jours", "30 jours", "Tout"], default="Tout")
if periode != "Tout":
    jours = int(periode.split()[0])
    df = df[df["cree_le"] >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=jours)]
if df.empty:
    st.info("Aucune évaluation sur cette période.")
    st.stop()

scores = df[df["statut"] == "score"]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Évaluations", len(df))
c2.metric("Examens manuels", f"{(df['statut'] == 'examen_manuel').mean():.0%}")
c3.metric("Probabilité moyenne", f"{scores['probabilite'].mean():.1%}" if len(scores) else "—")
c4.metric("En attente de décision", int(df["decision"].isna().sum()))

g, d = st.columns(2)
with g:
    st.subheader("Répartition par classe de risque")
    rep = scores["classe"].value_counts().reindex(list("ABCDE"), fill_value=0)
    fig = go.Figure(go.Bar(
        x=rep.index, y=rep.values, text=rep.values, textposition="outside",
        marker_color=[CLASSES_COULEURS[c] for c in rep.index],
        hovertemplate="Classe %{x} : %{y} dossier(s)<extra></extra>",
    ))
    fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), bargap=0.4,
                      yaxis=dict(showgrid=True, gridcolor="#eeeeee", rangemode="tozero", tickformat="d"))
    st.plotly_chart(fig, width="stretch")
    st.caption("A–B : avis favorable · C : examen approfondi · D–E : avis défavorable. "
               "Seuils provisoires, à calibrer avec l'institution.")

with d:
    st.subheader("Recommandation de l'outil et décision humaine")
    decides = scores[scores["decision"].notna()]
    if decides.empty:
        st.caption("Aucune décision enregistrée sur la période.")
    else:
        croise = pd.crosstab(decides["recommandation"], decides["decision"].map(
            {"accorde": "Accordé", "refuse": "Refusé", "complement": "Complément"}))
        st.dataframe(croise, width="stretch")
        ecart = ((decides["recommandation"] == "Avis favorable") & (decides["decision"] == "refuse")) | (
            (decides["recommandation"] == "Avis défavorable") & (decides["decision"] == "accorde"))
        st.caption(f"Décisions contraires à la recommandation : {ecart.mean():.0%}. "
                   "Chacune doit être motivée ; leur analyse aide à réviser le modèle.")

st.subheader("Audit d'équité par zone")
st.caption("La zone n'est pas utilisée par le modèle. Un écart peut venir de variables "
           "corrélées : il doit être expliqué avant toute mise en service.")
audit = (scores.assign(favorable=scores["recommandation"] == "Avis favorable")
         .groupby("zone").agg(Dossiers=("id_evaluation", "size"),
                              **{"Proba. moyenne": ("probabilite", "mean"),
                                 "Avis favorables": ("favorable", "mean")}))
if audit.empty:
    st.caption("Pas encore de dossier scoré.")
else:
    st.dataframe(audit.style.format({"Proba. moyenne": "{:.1%}", "Avis favorables": "{:.0%}"}),
                 width="stretch")

st.subheader("Par localité")
par_ville = (scores.assign(ville=scores["ville"].fillna("Non précisée"),
                           favorable=scores["recommandation"] == "Avis favorable")
             .groupby(["ville", "zone"]).agg(Dossiers=("id_evaluation", "size"),
                                             **{"Proba. moyenne": ("probabilite", "mean"),
                                                "Avis favorables": ("favorable", "mean")})
             .sort_values("Dossiers", ascending=False))
if not par_ville.empty:
    st.dataframe(par_ville.style.format({"Proba. moyenne": "{:.1%}", "Avis favorables": "{:.0%}"}),
                 width="stretch")
    st.caption("Sur de petits effectifs, les écarts entre localités ne sont pas interprétables.")

st.subheader("Évaluations par jour")
par_jour = df.groupby(df["cree_le"].dt.tz_convert(None).dt.date).size()
fig = go.Figure(go.Bar(x=[d.strftime("%d/%m/%Y") for d in par_jour.index], y=par_jour.values, marker_color=BLEU, width=0.5,
                       hovertemplate="%{x} : %{y} évaluation(s)<extra></extra>"))
fig.update_layout(height=250, margin=dict(l=10, r=10, t=10, b=10), xaxis=dict(type="category"),
                  yaxis=dict(gridcolor="#eeeeee", rangemode="tozero", tickformat="d"))
st.plotly_chart(fig, width="stretch")
