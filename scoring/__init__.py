"""Moteur de scoring de crédit pour une institution de microfinance (projet académique)."""

VARIABLES = ["regularite_flux", "epargne", "retards", "charge_dette"]

LIBELLES = {
    "regularite_flux": "Régularité des flux",
    "epargne": "Régularité de l'épargne",
    "retards": "Retards de paiement",
    "charge_dette": "Charge de dette",
}

# Localités proposées à la saisie, avec la zone utilisée pour l'audit d'équité.
# Classement simplifié pour la démonstration, à valider avec l'institution.
VILLES = {
    "Abidjan": "urbaine", "Bouaké": "urbaine", "Daloa": "urbaine", "Yamoussoukro": "urbaine",
    "San-Pédro": "urbaine", "Korhogo": "urbaine", "Man": "urbaine", "Gagnoa": "urbaine",
    "Soubré": "rurale", "Méagui": "rurale", "Divo": "rurale", "Duékoué": "rurale",
    "Issia": "rurale", "Bouaflé": "rurale", "Ferkessédougou": "rurale", "Boundiali": "rurale",
    "Katiola": "rurale",
}
