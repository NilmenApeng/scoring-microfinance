"""Parcours métier, indépendant de l'interface : évaluer une demande, décider, journaliser."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import pandas as pd

from .auth import Utilisateur
from .features import DonneesBrutes, calculer_indicateurs
from .modele import ModeleLogistique
from .stockage import Depot


class AccesRefuse(PermissionError):
    pass


def journaliser(depot: Depot, u: Utilisateur, action: str, details: dict | None = None) -> None:
    depot.ajouter("journal", {"utilisateur": u.identifiant, "action": action, "details": details})


def evaluer_demande(
    depot: Depot,
    modele: ModeleLogistique,
    u: Utilisateur,
    id_client: str,
    zone: str | None,
    montant: float,
    duree_mois: int,
    objet: str,
    brutes: DonneesBrutes,
    ville: str | None = None,
    modele_nouveau_client: ModeleLogistique | None = None,
) -> dict[str, Any]:
    """Évalue une demande et l'enregistre.

    Un premier crédit (aucune échéance passée) n'a pas d'indicateur de retards. Si
    ``modele_nouveau_client`` est fourni, le dossier est scoré par ce modèle sans historique,
    avec un avertissement ; sinon il part en examen manuel. Toute autre information manquante
    ou incohérente envoie le dossier en examen manuel.
    """
    if not u.peut("evaluation"):
        raise AccesRefuse("Ce rôle ne peut pas créer d'évaluation.")
    id_client = id_client.strip()
    if not id_client:
        raise ValueError("L'identifiant pseudonymisé du client est obligatoire.")

    if not depot.lister("clients", id_client=id_client):
        depot.ajouter("clients", {"id_client": id_client, "zone": zone, "ville": ville})
    demande = depot.ajouter("demandes", {
        "id_client": id_client, "montant": montant, "duree_mois": duree_mois,
        "objet": objet, "agent": u.identifiant,
    })

    calcul = calculer_indicateurs(brutes)
    premier_credit = (
        modele_nouveau_client is not None
        and not calcul.erreurs
        and calcul.manquants == ["historique_de_remboursement"]
    )
    modele_utilise = modele_nouveau_client if premier_credit else modele
    evaluation: dict[str, Any] = {
        "id_demande": demande["id_demande"],
        "donnees_brutes": asdict(brutes),
        "indicateurs": calcul.indicateurs or None,
        "version_modele": modele_utilise.version,
        "agent": u.identifiant,
    }
    if calcul.complet or premier_credit:
        s = modele_utilise.scorer(calcul.indicateurs)
        evaluation.update(
            statut="score", probabilite=s.probabilite, classe=s.classe,
            recommandation=s.recommandation,
            facteurs=[{"variable": f.variable, "libelle": f.libelle, "valeur": f.valeur,
                       "contribution": f.contribution} for f in s.facteurs],
        )
        avertissements = calcul.avertissements + s.avertissements
        if premier_credit:
            avertissements.insert(0, (
                "Premier crédit : aucun historique de remboursement. Le score est calculé par "
                "le modèle « nouveau client » (sans l'indicateur de retards), moins "
                "discriminant que le modèle complet. Un examen attentif est recommandé."))
    else:
        motifs = [f"Information manquante : {m}" for m in calcul.manquants] + calcul.erreurs
        evaluation.update(statut="examen_manuel", motif_examen=" ; ".join(motifs),
                          probabilite=None, classe=None, recommandation=None, facteurs=None)
        avertissements = calcul.avertissements

    evaluation = depot.ajouter("evaluations", evaluation)
    journaliser(depot, u, "evaluation", {
        "id_evaluation": evaluation["id_evaluation"], "statut": evaluation["statut"],
        "version_modele": modele_utilise.version,
    })
    evaluation["avertissements"] = avertissements
    return evaluation


def enregistrer_decision(depot: Depot, u: Utilisateur, id_evaluation: str,
                         decision: str, motif: str) -> dict[str, Any]:
    if not u.peut("decision"):
        raise AccesRefuse("Seule l'instance habilitée peut enregistrer une décision.")
    motif = motif.strip()
    if len(motif) < 10:
        raise ValueError("Le motif doit être rédigé (10 caractères au moins).")
    if not depot.lister("evaluations", id_evaluation=id_evaluation):
        raise ValueError("Évaluation introuvable.")
    d = depot.ajouter("decisions", {"id_evaluation": id_evaluation, "decision": decision,
                                    "motif": motif, "utilisateur": u.identifiant})
    journaliser(depot, u, "decision", {"id_evaluation": id_evaluation, "decision": decision})
    return d


def vue_dossiers(depot: Depot) -> pd.DataFrame:
    """Une ligne par évaluation, avec la demande, le client et la dernière décision."""
    ev = pd.DataFrame(depot.lister("evaluations"))
    if ev.empty:
        return ev
    dem = pd.DataFrame(depot.lister("demandes")).rename(columns={"cree_le": "demande_le",
                                                                 "agent": "agent_demande"})
    cli = pd.DataFrame(depot.lister("clients")).reindex(columns=["id_client", "zone", "ville"])
    dec = pd.DataFrame(depot.lister("decisions"))
    df = ev.merge(dem, on="id_demande", how="left").merge(cli, on="id_client", how="left")
    if not dec.empty:
        dec = (dec.sort_values("cree_le").groupby("id_evaluation").tail(1)
               [["id_evaluation", "decision", "motif", "utilisateur"]]
               .rename(columns={"utilisateur": "decideur", "motif": "motif_decision"}))
        df = df.merge(dec, on="id_evaluation", how="left")
    else:
        df["decision"] = df["motif_decision"] = df["decideur"] = None
    df["cree_le"] = pd.to_datetime(df["cree_le"], utc=True, format="ISO8601")
    return df.sort_values("cree_le", ascending=False).reset_index(drop=True)
