import streamlit as st

from scoring import VILLES
from scoring.features import DonneesBrutes
from scoring.service import evaluer_demande
from vues.commun import (CLASSES_COULEURS, depot, exiger, graphique_facteurs, modele,
                         modele_nouveau_client)

u = exiger("evaluation")
st.title("Nouvelle évaluation")
st.caption(
    "Saisissez les informations disponibles **avant** la décision. Laissez vide une "
    "information inconnue : le dossier partira en examen manuel, sans être pénalisé. "
    "Pour un premier crédit (0 échéance passée), le score est calculé sans historique."
)


def nombre(label: str, aide: str, entier: bool = True, maxi=None):
    v = st.number_input(label, min_value=0 if entier else 0.0, max_value=maxi, value=None,
                        step=1 if entier else 1000.0, help=aide,
                        format="%d" if entier else "%.0f")
    return None if v is None else (int(v) if entier else float(v))


with st.form("evaluation", clear_on_submit=False):
    st.subheader("Demande")
    c1, c2, c3, c4 = st.columns(4)
    id_client = c1.text_input("Identifiant pseudonymisé du client *",
                              help="Code interne (ex. CLI-00123). Jamais le nom ni le téléphone.")
    ville = c2.selectbox("Localité", [*VILLES, "Autre"],
                         help="Non utilisée par le modèle : sert au suivi et à l'audit d'équité.")
    zone_choisie = c3.selectbox("Zone (si « Autre »)", ["urbaine", "rurale"],
                                help="Pour une localité de la liste, la zone est déduite.")
    objet = c4.text_input("Objet du crédit", placeholder="Fonds de roulement, équipement…")
    c1, c2 = st.columns(2)
    montant = c1.number_input("Montant demandé (FCFA) *", min_value=1000, value=250_000, step=10_000)
    duree = c2.number_input("Durée (mois) *", min_value=1, max_value=60, value=12)

    st.subheader("Données de comportement financier")
    c1, c2, c3 = st.columns(3)
    with c1:
        mois_obs = nombre("Période observée (mois)", "Nombre de mois d'historique Mobile Money "
                          "ou bancaire consultés.", maxi=36)
        mois_entrees = nombre("Mois avec entrées d'argent", "Mois où le client a reçu au moins "
                              "un paiement.", maxi=36)
        mois_epargne = nombre("Mois avec dépôt d'épargne", "Mois avec au moins un dépôt "
                              "sur un compte d'épargne.", maxi=36)
    with c2:
        ech_total = nombre("Échéances passées", "Total des échéances de prêts antérieurs. "
                           "0 si premier crédit.")
        ech_retard = nombre("dont payées en retard", "Échéances réglées après la date prévue.")
    with c3:
        revenu = nombre("Revenu mensuel (FCFA)", "Revenu moyen estimé.", entier=False)
        charges = nombre("Remboursements mensuels en cours (FCFA)",
                         "Total des mensualités de dettes existantes.", entier=False)

    envoye = st.form_submit_button("Calculer le score", type="primary")

if envoye:
    brutes = DonneesBrutes(mois_obs, mois_entrees, mois_epargne, ech_total, ech_retard,
                           revenu, charges)
    try:
        zone = VILLES.get(ville, zone_choisie)
        ev = evaluer_demande(depot(), modele(), u, id_client, zone, montant, duree, objet, brutes,
                             ville=None if ville == "Autre" else ville,
                             modele_nouveau_client=modele_nouveau_client())
    except ValueError as e:
        st.error(str(e))
        st.stop()

    st.divider()
    if ev["statut"] == "examen_manuel":
        st.warning("**Examen manuel requis** : le dossier n'est pas scoré.")
        for motif in ev["motif_examen"].split(" ; "):
            st.markdown(f"- {motif}")
        st.caption("Un dossier incomplet ne permet pas de conclure à un risque de défaut.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Probabilité de défaut estimée", f"{ev['probabilite']:.1%}")
        couleur = CLASSES_COULEURS[ev["classe"]]
        c2.markdown(
            f"<div style='font-size:0.9rem'>Classe de risque</div>"
            f"<div style='font-size:2.2rem;font-weight:600'>"
            f"<span style='color:{couleur}'>■</span> {ev['classe']}</div>",
            unsafe_allow_html=True,
        )
        # Texte libre plutôt que st.metric, qui tronque les valeurs longues (« Examen approf… »).
        c3.markdown(
            "<div style='font-size:0.9rem'>Recommandation de l'outil</div>"
            f"<div style='font-size:1.6rem;font-weight:600;line-height:1.25;"
            f"white-space:normal'>{ev['recommandation']}</div>",
            unsafe_allow_html=True,
        )

        st.subheader("Facteurs principaux")
        st.plotly_chart(graphique_facteurs(ev["facteurs"]), width="stretch")
        for f in ev["facteurs"][:2]:
            sens = "augmente" if f["contribution"] > 0 else "réduit"
            st.markdown(f"- **{f['libelle']}** ({f['valeur']:.2f}) {sens} le risque par rapport "
                        "à un dossier moyen.")
    for a in ev["avertissements"]:
        st.caption(f"ℹ️ {a}")
    st.success(f"Évaluation enregistrée (modèle `{ev['version_modele']}`). Elle est transmise "
               "à l'instance de décision dans « Dossiers et décisions ».")
