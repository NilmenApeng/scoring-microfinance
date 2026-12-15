"""Génère le bloc de secrets d'un compte utilisateur.

Usage : python scripts/hacher_mot_de_passe.py awa agent
Le mot de passe est demandé sans être affiché.
"""

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scoring.auth import ROLES, hacher  # noqa: E402

if len(sys.argv) != 3 or sys.argv[2] not in ROLES:
    sys.exit(f"Usage : python {sys.argv[0]} <identifiant> <{'|'.join(ROLES)}>")

identifiant, role = sys.argv[1:]
mdp = getpass.getpass("Mot de passe : ")
if len(mdp) < 10:
    sys.exit("Choisissez au moins 10 caractères.")
if mdp != getpass.getpass("Confirmation : "):
    sys.exit("Les deux saisies diffèrent.")
sel, empreinte = hacher(mdp)
print(f'\n[utilisateurs.{identifiant}]\nrole = "{role}"\nsel = "{sel}"\nempreinte = "{empreinte}"')
