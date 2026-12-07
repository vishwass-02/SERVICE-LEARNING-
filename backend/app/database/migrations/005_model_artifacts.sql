-- Phase 5: trained models are files on disk; the DB row points at them and keeps their calibration.
alter table model_versions add column if not exists artifact_path text;       -- folder name under MODELS_DIR (null = demo)
alter table model_versions add column if not exists temperature numeric(6,4) not null default 1.0;
alter table model_versions add column if not exists input_size int;
alter table model_versions add column if not exists activated_at timestamptz;
alter table model_versions add column if not exists notes text;
