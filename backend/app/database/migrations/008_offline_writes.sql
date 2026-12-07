-- Phase 9: records written offline are queued on the phone and replayed later.
-- client_id makes the replay idempotent (a retry after a dropped connection doesn't create a duplicate).
alter table plant_health_logs add column if not exists client_id uuid;
create unique index if not exists phl_client_id on plant_health_logs (plant_id, client_id) where client_id is not null;
