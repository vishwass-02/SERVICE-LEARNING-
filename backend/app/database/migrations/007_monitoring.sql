-- Phase 7: structured plant-health logs, reminders, archiving.
alter table plant_health_logs add column if not exists kind text not null default 'note';
alter table plant_health_logs add column if not exists treatment_category text;
alter table plant_health_logs add column if not exists dose text;
alter table plant_health_logs add column if not exists applied_on date;
alter table plant_health_logs add column if not exists reassess_done_at timestamptz;
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'phl_kind_check') then
    alter table plant_health_logs add constraint phl_kind_check check (kind in ('note', 'treatment', 'scan'));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'phl_treatment_category_check') then
    alter table plant_health_logs add constraint phl_treatment_category_check
      check (treatment_category is null or treatment_category in ('cultural', 'biological', 'organic', 'chemical', 'other'));
  end if;
end $$;
update plant_health_logs set kind = 'scan' where scan_id is not null and kind = 'note';
create index if not exists phl_reassess on plant_health_logs (reassess_on) where reassess_on is not null and reassess_done_at is null;

alter table plants add column if not exists archived_at timestamptz;
