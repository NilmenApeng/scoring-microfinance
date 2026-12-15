"""Authentification simple par rôle.

Les comptes sont déclarés dans les secrets Streamlit (jamais dans le code) :

    [utilisateurs.awa]
    role = "agent"
    sel = "…"
    empreinte = "…"     # générée par : python scripts/hacher_mot_de_passe.py

Sans comptes configurés, l'application passe en MODE DÉMO avec trois comptes connus
(mot de passe « demo »), signalés par un bandeau. Ce mode ne doit pas être utilisé en ligne
avec de vraies données.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets as _secrets
from dataclasses import dataclass
from typing import Any

ROLES = {
    "agent": "Agent de crédit",
    "comite": "Instance de décision",
    "admin": "Administrateur",
}

# Pages accessibles par rôle.
DROITS = {
    "agent": {"evaluation", "dossiers", "tableau_de_bord", "modele"},
    "comite": {"dossiers", "tableau_de_bord", "modele", "decision"},
    "admin": {"evaluation", "dossiers", "tableau_de_bord", "modele", "decision", "journal"},
}

ITERATIONS = 200_000


@dataclass
class Utilisateur:
    identifiant: str
    role: str

    def peut(self, droit: str) -> bool:
        return droit in DROITS.get(self.role, set())


def hacher(mot_de_passe: str, sel: str | None = None) -> tuple[str, str]:
    sel = sel or _secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", mot_de_passe.encode(), bytes.fromhex(sel), ITERATIONS)
    return sel, h.hex()


def comptes(secrets: Any) -> tuple[dict[str, dict], bool]:
    """Retourne (comptes, mode_demo)."""
    conf = secrets.get("utilisateurs") if secrets is not None else None
    if conf:
        return {k: dict(v) for k, v in conf.items()}, False
    demo = {}
    for nom, role in (("demo-agent", "agent"), ("demo-comite", "comite"), ("demo-admin", "admin")):
        sel, emp = hacher("demo", "00" * 16)
        demo[nom] = {"role": role, "sel": sel, "empreinte": emp}
    return demo, True


def verifier(identifiant: str, mot_de_passe: str, liste: dict[str, dict]) -> Utilisateur | None:
    compte = liste.get(identifiant)
    if not compte or compte.get("role") not in ROLES:
        return None
    _, emp = hacher(mot_de_passe, compte["sel"])
    if hmac.compare_digest(emp, compte["empreinte"]):
        return Utilisateur(identifiant, compte["role"])
    return None
