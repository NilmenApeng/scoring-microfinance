"""Ressources partagées entre les pages (dépôt, modèle, utilisateur, graphiques)."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from scoring.auth import Utilisateur
from scoring.modele import CHEMIN_MODELE_NOUVEAU_CLIENT, ModeleLogistique
from scoring.stockage import Depot, creer_depot
from seed.peupler_base import charger_si_vide

# Palette (pôles divergents bleu/rouge, rampe bleue séquentielle).
BLEU, ROUGE, GRIS = "#257de0", "#ec4647", "#666666"
CLASSES_COULEURS = {"A": "#1757ac", "B": "#338ced", "C": "#9dc8f7", "D": "#f18a59", "E": "#dc3c3d"}

LIBELLES_DECISION = {"accorde": "Accordé", "refuse": "Refusé", "complement": "Complément demandé"}


def lire_secrets():
    try:
        return st.secrets.to_dict()
    except Exception:  # aucun fichier secrets.toml
        return {}


@st.cache_resource
def depot() -> Depot:
    d = creer_depot(lire_secrets())
    # Base locale vide : on la remplit avec les données fictives de démonstration.
    charger_si_vide(d)
    return d


@st.cache_resource
def modele() -> ModeleLogistique:
    return ModeleLogistique.charger()


@st.cache_resource
def modele_nouveau_client() -> ModeleLogistique:
    """Modèle sans historique de remboursement, utilisé pour les premiers crédits."""
    return ModeleLogistique.charger(CHEMIN_MODELE_NOUVEAU_CLIENT)


def utilisateur() -> Utilisateur:
    return st.session_state["utilisateur"]


def exiger(droit: str) -> Utilisateur:
    u = utilisateur()
    if not u.peut(droit):
        st.error("Votre rôle ne donne pas accès à cette page.")
        st.stop()
    return u


def graphique_facteurs(facteurs: list[dict]) -> go.Figure:
    """Contributions au score, par rapport à un dossier moyen (log-odds)."""
    f = sorted(facteurs, key=lambda x: x["contribution"])
    fig = go.Figure(go.Bar(
        x=[x["contribution"] for x in f],
        y=[f"{x['libelle']} ({x['valeur']:.2f})" for x in f],
        orientation="h",
        marker_color=[ROUGE if x["contribution"] > 0 else BLEU for x in f],
        text=[("+" if x["contribution"] > 0 else "−") + f"{abs(x['contribution']):.2f}" for x in f],
        textposition="outside",
        hovertemplate="%{y}<br>Contribution : %{x:+.2f}<extra></extra>",
    ))
    borne = max(0.5, max(abs(x["contribution"]) for x in f) * 1.35)
    fig.update_layout(
        height=230, margin=dict(l=10, r=10, t=10, b=30), bargap=0.35,
        xaxis=dict(range=[-borne, borne], zeroline=True, zerolinecolor=GRIS,
                   title="← réduit le risque      augmente le risque →", showgrid=False),
        yaxis=dict(showgrid=False),
    )
    return fig
