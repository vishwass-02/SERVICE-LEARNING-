-- Local development only. Supabase already provides all of this — do NOT run on Supabase.
-- Mimics Supabase's auth schema closely enough for the app schema, RLS policies and tests.
create schema if not exists auth;

create table if not exists auth.users (
  id         uuid primary key default gen_random_uuid(),
  phone      text unique,
  email      text unique,
  created_at timestamptz not null default now()
);

-- Supabase reads the caller's JWT claims from this setting; so do we.
create or replace function auth.uid() returns uuid language sql stable as $$
  select nullif(coalesce(
    current_setting('request.jwt.claim.sub', true),
    (nullif(current_setting('request.jwt.claims', true), '')::json ->> 'sub')
  ), '')::uuid
$$;

do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
end $$;
grant usage on schema auth to authenticated, anon;
