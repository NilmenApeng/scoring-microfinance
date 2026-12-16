"""Accès aux données : Supabase en ligne, SQLite en local.

L'application choisit Supabase si les secrets ``[supabase]`` sont présents, sinon une base
SQLite locale (``data/local.db``) avec le même schéma logique. Le reste du code ne voit que
l'interface ``Depot``.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

TABLES = ("clients", "demandes", "evaluations", "decisions", "journal")
CHAMPS_JSON = {"donnees_brutes", "indicateurs", "facteurs", "details"}
CLES = {
    "clients": "id_client", "demandes": "id_demande", "evaluations": "id_evaluation",
    "decisions": "id_decision", "journal": "id",
}


class Depot(Protocol):
    nom: str

    def ajouter(self, table: str, ligne: dict[str, Any]) -> dict[str, Any]: ...

    def lister(self, table: str, **filtres: Any) -> list[dict[str, Any]]: ...


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SCHEMA_SQLITE = """
create table if not exists clients (
    id_client text primary key, zone text, ville text, cree_le text not null);
create table if not exists demandes (
    id_demande text primary key, id_client text not null references clients(id_client),
    montant real not null check (montant > 0), duree_mois integer not null check (duree_mois > 0),
    objet text, agent text not null, cree_le text not null);
create table if not exists evaluations (
    id_evaluation text primary key, id_demande text not null references demandes(id_demande),
    statut text not null check (statut in ('score', 'examen_manuel')),
    donnees_brutes text not null, indicateurs text, probabilite real, classe text,
    recommandation text, facteurs text, motif_examen text, version_modele text not null,
    agent text not null, cree_le text not null);
create table if not exists decisions (
    id_decision text primary key, id_evaluation text not null references evaluations(id_evaluation),
    decision text not null check (decision in ('accorde', 'refuse', 'complement')),
    motif text not null check (length(trim(motif)) >= 10),
    utilisateur text not null, cree_le text not null);
create table if not exists journal (
    id integer primary key autoincrement, horodatage text not null,
    utilisateur text not null, action text not null, details text);
"""


class DepotSQLite:
    nom = "SQLite (local)"

    def __init__(self, chemin: str | Path = ":memory:"):
        if chemin != ":memory:":
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        self.cx = sqlite3.connect(str(chemin), check_same_thread=False)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("pragma foreign_keys = on")
        self.cx.executescript(SCHEMA_SQLITE)
        # Migration d'une base locale créée avant l'ajout de la colonne « ville ».
        colonnes = {r["name"] for r in self.cx.execute("pragma table_info(clients)")}
        if "ville" not in colonnes:
            with self.cx:
                self.cx.execute("alter table clients add column ville text")

    def ajouter(self, table: str, ligne: dict[str, Any]) -> dict[str, Any]:
        assert table in TABLES
        ligne = dict(ligne)
        if table == "journal":
            ligne.setdefault("horodatage", _maintenant())
        else:
            ligne.setdefault("cree_le", _maintenant())
            if table != "clients":
                ligne.setdefault(CLES[table], str(uuid.uuid4()))
        valeurs = {k: json.dumps(v, ensure_ascii=False) if k in CHAMPS_JSON and v is not None else v
                   for k, v in ligne.items()}
        cols = ", ".join(valeurs)
        marques = ", ".join("?" for _ in valeurs)
        with self.cx:
            self.cx.execute(f"insert into {table} ({cols}) values ({marques})", list(valeurs.values()))
        return ligne

    def lister(self, table: str, **filtres: Any) -> list[dict[str, Any]]:
        assert table in TABLES and all(k.isidentifier() for k in filtres)
        where = " and ".join(f"{k} = ?" for k in filtres)
        sql = f"select * from {table}" + (f" where {where}" if where else "")
        lignes = []
        for row in self.cx.execute(sql, list(filtres.values())):
            d = dict(row)
            for k in CHAMPS_JSON & d.keys():
                if d[k] is not None:
                    d[k] = json.loads(d[k])
            lignes.append(d)
        return lignes


class DepotSupabase:
    nom = "Supabase (PostgreSQL)"

    def __init__(self, url: str, cle: str):
        from supabase import create_client

        self.client = create_client(url, cle)

    def ajouter(self, table: str, ligne: dict[str, Any]) -> dict[str, Any]:
        assert table in TABLES
        rep = self.client.table(table).insert(ligne).execute()
        return rep.data[0] if rep.data else ligne

    def lister(self, table: str, **filtres: Any) -> list[dict[str, Any]]:
        assert table in TABLES
        req = self.client.table(table).select("*")
        for k, v in filtres.items():
            req = req.eq(k, v)
        return req.execute().data


def creer_depot(secrets: Any) -> Depot:
    """``secrets`` : ``st.secrets`` ou tout objet de type dictionnaire."""
    conf = secrets.get("supabase") if secrets is not None else None
    if conf and conf.get("url") and conf.get("service_role_key"):
        return DepotSupabase(conf["url"], conf["service_role_key"])
    return DepotSQLite(Path(__file__).resolve().parent.parent / "data" / "local.db")
