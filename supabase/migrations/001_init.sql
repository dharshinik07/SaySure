-- SaySure initial schema (Supabase / Postgres + pgvector)
-- Hackathon cut: no accounts, so user_id is nullable and unused for now.
-- Privacy (G8): documents default to deletion at session end via expires_at.

create extension if not exists vector;

create table if not exists documents (
    id            uuid primary key default gen_random_uuid(),
    user_id       uuid null,                       -- accounts come after the hackathon cut
    filename      text not null,
    storage_path  text null,                       -- Supabase Storage object (encrypted at rest)
    document_type text null,                       -- filled in Step 3 (classification)
    page_count    int  not null,
    used_ocr      boolean not null default false,
    saved_by_user boolean not null default false,  -- only true if the user chooses to keep it
    expires_at    timestamptz not null default (now() + interval '2 hours'),
    created_at    timestamptz not null default now()
);

create table if not exists clauses (
    id                    uuid primary key default gen_random_uuid(),
    document_id           uuid not null references documents(id) on delete cascade,
    clause_id             text not null,           -- '7.2' or 'preamble'
    parent_id             text null,
    title                 text null,
    text                  text not null,
    page_start            int  not null,
    page_end              int  not null,
    "references"          text[] not null default '{}',
    -- Dimension is set in Step 3 once the embedding model is chosen
    -- (the document leaves the provider open). Add an HNSW index then.
    embedding             vector null,
    unique (document_id, clause_id)
);

create table if not exists extractions (
    document_id uuid primary key references documents(id) on delete cascade,
    data        jsonb not null,                    -- matches app/models/schemas.py::Extraction
    created_at  timestamptz not null default now()
);

-- "Log every answer with its source clauses so you can evaluate faithfulness."
create table if not exists qa_logs (
    id          uuid primary key default gen_random_uuid(),
    document_id uuid not null references documents(id) on delete cascade,
    question    text not null,
    answer      jsonb not null,                    -- matches schemas.py::Answer
    latency_ms  int null,
    created_at  timestamptz not null default now()
);

-- Session-end auto-delete. Schedule with pg_cron, e.g. every 15 minutes:
--   select cron.schedule('saysure-expire', '*/15 * * * *', 'select delete_expired_documents()');
create or replace function delete_expired_documents() returns void
language sql as $$
    delete from documents where saved_by_user = false and expires_at < now();
$$;
