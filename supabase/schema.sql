-- Schéma de la base Supabase (PostgreSQL).
-- À exécuter une fois dans Supabase : SQL Editor > New query > coller > Run.
-- Reprend le modèle relationnel du mémoire (annexe H). Les utilisateurs et leurs rôles
-- sont gérés dans les secrets de l'application (voir README).

create extension if not exists pgcrypto;

create table if not exists clients (
    id_client   text primary key,              -- identifiant pseudonymisé (jamais le nom)
    zone        text check (zone in ('urbaine', 'rurale')),
    ville       text,
    cree_le     timestamptz not null default now()
);

-- Pour une base créée avant l'ajout de la colonne :
alter table clients add column if not exists ville text;

create table if not exists demandes (
    id_demande  uuid primary key default gen_random_uuid(),
    id_client   text not null references clients(id_client),
    montant     numeric(14, 0) not null check (montant > 0),   -- FCFA
    duree_mois  integer not null check (duree_mois > 0),
    objet       text,
    agent       text not null,
    cree_le     timestamptz not null default now()
);

create table if not exists evaluations (
    id_evaluation   uuid primary key default gen_random_uuid(),
    id_demande      uuid not null references demandes(id_demande),
    statut          text not null check (statut in ('score', 'examen_manuel')),
    donnees_brutes  jsonb not null,          -- données autorisées utilisées pour l'évaluation
    indicateurs     jsonb,
    probabilite     double precision,
    classe          text,
    recommandation  text,
    facteurs        jsonb,
    motif_examen    text,                    -- pourquoi le dossier n'a pas été scoré
    version_modele  text not null,
    agent           text not null,
    cree_le         timestamptz not null default now()
);

create table if not exists decisions (
    id_decision     uuid primary key default gen_random_uuid(),
    id_evaluation   uuid not null references evaluations(id_evaluation),
    decision        text not null check (decision in ('accorde', 'refuse', 'complement')),
    motif           text not null check (length(trim(motif)) >= 10),
    utilisateur     text not null,
    cree_le         timestamptz not null default now()
);

create table if not exists journal (
    id          bigint generated always as identity primary key,
    horodatage  timestamptz not null default now(),
    utilisateur text not null,
    action      text not null,
    details     jsonb
);

-- RLS activé sans politique : la clé publique « anon » n'a accès à rien.
-- L'application utilise la clé « service_role », conservée côté serveur dans les secrets
-- Streamlit et jamais envoyée au navigateur.
alter table clients     enable row level security;
alter table demandes    enable row level security;
alter table evaluations enable row level security;
alter table decisions   enable row level security;
alter table journal     enable row level security;
