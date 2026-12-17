"""Point d'entrée Streamlit : connexion et navigation.

Lancer en local :  streamlit run app.py
"""

import base64
from pathlib import Path

import streamlit as st

from scoring.auth import ROLES, comptes, verifier
from vues.commun import depot, lire_secrets, modele
from scoring.service import journaliser

LOGO = Path(__file__).parent / "assets" / "logo.svg"
LOGO_B64 = base64.b64encode(LOGO.read_bytes()).decode()

st.set_page_config(page_title="Scoring crédit microfinance", page_icon=str(LOGO), layout="wide")
st.logo(str(LOGO), size="large")
# En-tête de page teinté d'un bleu doux, assorti à la couleur principale du thème.
st.html(
    """<style>
    header[data-testid="stHeader"] {
        background-color: #eaf1fb;
        border-bottom: 1px solid #d6e2f3;
    }
    </style>"""
)


def page_connexion() -> None:
    # Colonne centrale d'environ un tiers de la largeur : formulaire compact.
    _, centre, _ = st.columns([1, 1, 1])
    with centre:
        st.markdown(
            f'<h1 style="display:flex;align-items:center;gap:0.6rem;">'
            f'<img src="data:image/svg+xml;base64,{LOGO_B64}" alt="" style="height:2.6rem;">'
            "Scoring de crédit</h1>",
            unsafe_allow_html=True,
        )
        st.caption("Outil d'aide à la décision : prototype académique sur données simulées.")
        liste, demo = comptes(lire_secrets())
        if demo:
            st.info(
                "**Mode démo** : aucun compte n'est configuré dans les secrets. Comptes disponibles : "
                "`demo-agent`, `demo-comite`, `demo-admin` (mot de passe `demo`)."
            )
        with st.form("connexion"):
            identifiant = st.text_input("Identifiant")
            mdp = st.text_input("Mot de passe", type="password")
            if st.form_submit_button("Se connecter", type="primary"):
                u = verifier(identifiant.strip(), mdp, liste)
                if u:
                    st.session_state["utilisateur"] = u
                    journaliser(depot(), u, "connexion")
                    st.rerun()
                else:
                    st.error("Identifiant ou mot de passe incorrect.")


if "utilisateur" not in st.session_state:
    st.navigation([st.Page(page_connexion, title="Connexion")]).run()
    st.stop()

u = st.session_state["utilisateur"]
pages = {
    "evaluation": st.Page("vues/evaluation.py", title="Nouvelle évaluation", icon="📝"),
    "dossiers": st.Page("vues/dossiers.py", title="Dossiers et décisions", icon="📂"),
    "tableau_de_bord": st.Page("vues/tableau_de_bord.py", title="Tableau de bord", icon="📈"),
    "modele": st.Page("vues/modele.py", title="Fiche du modèle", icon="🧮"),
    "journal": st.Page("vues/journal.py", title="Journal", icon="🗒️"),
}
visibles = [p for droit, p in pages.items() if u.peut(droit)]

with st.sidebar:
    st.markdown(f"**{u.identifiant}** · {ROLES[u.role]}")
    st.caption(f"Base : {depot().nom}  \nModèle : `{modele().version}`")
    if depot().nom.startswith("SQLite"):
        st.caption("⚠️ Base locale : sur Streamlit Cloud elle est effacée à chaque redémarrage.")
    if st.button("Se déconnecter"):
        journaliser(depot(), u, "deconnexion")
        del st.session_state["utilisateur"]
        st.rerun()

st.navigation(visibles).run()
