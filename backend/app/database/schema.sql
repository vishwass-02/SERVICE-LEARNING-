-- Plant Disease Detection — PostgreSQL / Supabase schema (Phase 1 design; Phase 3 additions marked P3)
-- Conventions: snake_case, UUID keys, timestamptz in UTC, row-level security on every user-owned table.
-- Supabase provides auth.users and auth.uid(). For plain Postgres, create a stub auth schema first.

create extension if not exists "pgcrypto";

-- ---------- Enums ----------
create type pathogen_type   as enum ('fungus', 'oomycete', 'bacterium', 'virus', 'none');
create type verification_st as enum ('partially_cited', 'source_cited', 'expert_verified');
create type review_st       as enum ('not_applicable', 'pending', 'approved', 'rejected');
create type scan_status     as enum ('pending_upload', 'processing', 'completed', 'uncertain', 'failed');
create type data_source     as enum ('SIMULATED', 'WEATHER_API', 'LIVE_SENSOR');
create type device_status   as enum ('LIVE', 'OFFLINE', 'STALE', 'SIMULATED');
create type alert_level     as enum ('low', 'elevated', 'high');
create type app_language    as enum ('en', 'kn', 'hi');

-- ---------- Users & farms ----------
create table users (
  id            uuid primary key references auth.users(id) on delete cascade,
  full_name     text,
  phone         text,
  language      app_language not null default 'kn',
  is_admin      boolean not null default false,
  created_at    timestamptz not null default now()
);

create table farms (
  id            uuid primary key default gen_random_uuid(),
  owner_id      uuid not null references users(id) on delete cascade,
  name          text not null,
  latitude      numeric(8,5) check (latitude between -90 and 90),
  longitude     numeric(8,5) check (longitude between -180 and 180),
  district      text,
  state         text default 'Karnataka',
  area_acres    numeric(8,2) check (area_acres >= 0),
  created_at    timestamptz not null default now()
);

-- ---------- Knowledge base (read-only to farmers; seeded from knowledge_base/*.json) ----------
create table crops (
  id              text primary key,             -- 'tomato'
  scientific_name text not null,
  names           jsonb not null,               -- {"en": "...", "kn": null, "hi": null}
  v1_supported    boolean not null default true
);

create table diseases (
  id                    text primary key,       -- 'tomato_early_blight'
  crop_id               text not null references crops(id),
  is_healthy            boolean not null default false,
  names                 jsonb not null,
  pathogen_name         text,
  pathogen_type         pathogen_type not null default 'none',
  symptoms              jsonb not null default '[]',
  favourable_conditions jsonb not null default '[]',
  rule_hints            jsonb,
  verification_status   verification_st not null,
  reviewed_by           text,
  reviewed_at           timestamptz,
  source_ids            text[] not null default '{}'
);

create table treatments (
  id              uuid primary key default gen_random_uuid(),
  disease_id      text not null unique references diseases(id),
  cultural        jsonb not null default '[]',
  biological      jsonb not null default '[]',
  chemical        jsonb not null default '[]',   -- hidden by API unless chemical_review = 'approved'
  preventive      jsonb not null default '[]',
  seek_expert_if  jsonb not null default '[]',
  chemical_review review_st not null default 'pending',
  updated_at      timestamptz not null default now()
);

create table model_versions (
  id              uuid primary key default gen_random_uuid(),
  name            text not null unique,          -- 'mobilenetv3-small-v1'
  is_demo         boolean not null default false, -- P3: placeholder classifier until Phase 4
  class_map_hash  text not null,                 -- sha256 of class_map.json used at training
  metrics         jsonb not null,                -- per-class precision/recall/F1, controlled + field
  confidence_threshold numeric(4,3) not null check (confidence_threshold between 0 and 1),
  is_active       boolean not null default false,
  created_at      timestamptz not null default now()
);
create unique index one_active_model on model_versions (is_active) where is_active;

-- ---------- Plants, scans, monitoring ----------
create table plants (
  id            uuid primary key default gen_random_uuid(),
  owner_id      uuid not null references users(id) on delete cascade,
  farm_id       uuid references farms(id) on delete set null,
  crop_id       text not null references crops(id),
  label         text not null,                   -- 'Tomato — Plant #001'
  qr_token      text unique not null default encode(gen_random_bytes(12), 'hex'),
  planted_on    date,
  created_at    timestamptz not null default now()
);

create table scans (
  id               uuid primary key default gen_random_uuid(),
  owner_id         uuid not null references users(id) on delete cascade,
  plant_id         uuid references plants(id) on delete set null,
  crop_id          text not null references crops(id),        -- chosen by user before scanning
  image_path       text not null,                             -- private storage bucket path
  thumb_path       text,                                      -- P3: small JPEG for lists
  is_demo          boolean not null default false,            -- P3: produced by the demo classifier
  status           scan_status not null default 'processing',
  model_version_id uuid references model_versions(id),
  top_disease_id   text references diseases(id),
  top_confidence   numeric(4,3) check (top_confidence between 0 and 1),
  predictions      jsonb,                                     -- top-k [{disease_id, p}]
  severity_pct     numeric(5,2) check (severity_pct between 0 and 100), -- Phase 6, from segmentation only
  user_feedback    text check (user_feedback in ('correct', 'wrong')),
  client_id        text,                                      -- P3: idempotency key from offline queue
  captured_at      timestamptz not null,
  created_at       timestamptz not null default now()
);
create index scans_owner_time on scans (owner_id, captured_at desc);
create index scans_owner_created on scans (owner_id, created_at desc);   -- P3: rate limiting
create unique index scans_client_id on scans (owner_id, client_id) where client_id is not null;

create table plant_health_logs (
  id            uuid primary key default gen_random_uuid(),
  plant_id      uuid not null references plants(id) on delete cascade,
  scan_id       uuid references scans(id) on delete set null,
  note          text,
  treatment_applied text,
  reassess_on   date,
  created_at    timestamptz not null default now()
);

-- ---------- Environment, alerts, IoT ----------
create table weather_readings (
  id             bigserial primary key,
  farm_id        uuid not null references farms(id) on delete cascade,
  observed_at    timestamptz not null,
  temperature_c  numeric(5,2),
  humidity_pct   numeric(5,2) check (humidity_pct between 0 and 100),
  rainfall_mm    numeric(6,2) check (rainfall_mm >= 0),
  wind_kmh       numeric(5,2),
  leaf_wetness   boolean,
  source         data_source not null default 'WEATHER_API',
  unique (farm_id, observed_at, source)
);

create table alerts (
  id            uuid primary key default gen_random_uuid(),
  farm_id       uuid not null references farms(id) on delete cascade,
  disease_id    text references diseases(id),
  level         alert_level not null,
  reason        jsonb not null,           -- which rule fired, on which window of readings
  valid_from    timestamptz not null,
  valid_to      timestamptz not null,
  read_at       timestamptz,
  created_at    timestamptz not null default now()
);

create table devices (
  id            text primary key,          -- 'ESP32_001'
  farm_id       uuid not null references farms(id) on delete cascade,
  secret_hash   text not null,             -- per-device credential, never stored in plain text
  status        device_status not null default 'SIMULATED',
  last_seen_at  timestamptz,
  created_at    timestamptz not null default now()
);

create table sensor_readings (
  id                bigserial primary key,
  device_id         text not null references devices(id) on delete cascade,
  farm_id           uuid not null references farms(id) on delete cascade,
  recorded_at       timestamptz not null,
  received_at       timestamptz not null default now(),
  temperature_c     numeric(5,2) check (temperature_c between -20 and 60),
  humidity_pct      numeric(5,2) check (humidity_pct between 0 and 100),
  soil_moisture_pct numeric(5,2) check (soil_moisture_pct between 0 and 100),
  leaf_wetness      boolean,
  rainfall_mm       numeric(6,2) check (rainfall_mm >= 0),
  source            data_source not null,
  unique (device_id, recorded_at)
);

-- ---------- Row-level security ----------
alter table users             enable row level security;
alter table farms             enable row level security;
alter table plants            enable row level security;
alter table scans             enable row level security;
alter table plant_health_logs enable row level security;
alter table weather_readings  enable row level security;
alter table alerts            enable row level security;
alter table devices           enable row level security;
alter table sensor_readings   enable row level security;
alter table crops             enable row level security;
alter table diseases          enable row level security;
alter table treatments        enable row level security;
alter table model_versions    enable row level security;

create policy own_profile on users  for all using (id = auth.uid()) with check (id = auth.uid());
create policy own_farms   on farms  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
create policy own_plants  on plants for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
create policy own_scans   on scans  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
create policy own_logs    on plant_health_logs for all
  using (exists (select 1 from plants p where p.id = plant_id and p.owner_id = auth.uid()))
  with check (exists (select 1 from plants p where p.id = plant_id and p.owner_id = auth.uid()));
create policy farm_weather on weather_readings for select
  using (exists (select 1 from farms f where f.id = farm_id and f.owner_id = auth.uid()));
create policy farm_alerts  on alerts for select
  using (exists (select 1 from farms f where f.id = farm_id and f.owner_id = auth.uid()));
create policy farm_alerts_read on alerts for update
  using (exists (select 1 from farms f where f.id = farm_id and f.owner_id = auth.uid()));
create policy farm_devices on devices for select
  using (exists (select 1 from farms f where f.id = farm_id and f.owner_id = auth.uid()));
create policy farm_sensors on sensor_readings for select
  using (exists (select 1 from farms f where f.id = farm_id and f.owner_id = auth.uid()));
-- Knowledge base: readable by any signed-in user; writes only via the service role (admin backend).
create policy kb_crops      on crops          for select using (auth.uid() is not null);
create policy kb_diseases   on diseases       for select using (auth.uid() is not null);
create policy kb_treatments on treatments     for select using (auth.uid() is not null);
create policy kb_models     on model_versions for select using (auth.uid() is not null);
-- Sensor ingestion and weather/alert writes go through the FastAPI backend using the service role,
-- which bypasses RLS. Never expose the service-role key to the frontend or to devices.
