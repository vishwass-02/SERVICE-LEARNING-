-- Phase 6: severity segmentation. Models now have a kind; one active model per kind.
alter table model_versions add column if not exists kind text not null default 'classifier';
do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'model_versions_kind_check') then
    alter table model_versions add constraint model_versions_kind_check check (kind in ('classifier', 'segmenter'));
  end if;
end $$;
drop index if exists one_active_model;
create unique index if not exists one_active_model_per_kind on model_versions (kind) where is_active;

alter table scans add column if not exists severity_band text check (severity_band in ('low', 'moderate', 'high'));
alter table scans add column if not exists severity_provisional boolean;
alter table scans add column if not exists overlay_path text;
alter table scans add column if not exists severity_model_version_id uuid references model_versions(id);

-- Disease-specific validated severity cut-offs; null = use the generic provisional bands.
alter table diseases add column if not exists severity_bands jsonb;
