-- All earlier revisions had one run. Record no invented timestamps or rule snapshots.
ALTER TABLE validation_runs DROP CONSTRAINT validation_runs_revision_id_rule_id_engine_key,
 ADD COLUMN is_initial boolean NOT NULL DEFAULT true,
 ADD COLUMN configuration text,
 ADD COLUMN inputs jsonb,
 ADD COLUMN evaluated_at timestamptz,
 ADD COLUMN evaluated_by uuid REFERENCES users,
 ADD UNIQUE(revision_id,configuration);
CREATE UNIQUE INDEX original_run ON validation_runs(revision_id) WHERE is_initial;
ALTER TABLE findings ADD COLUMN evaluation jsonb,
 ADD COLUMN policy_version uuid REFERENCES engineering_versions,
 ALTER COLUMN deficit_mm DROP NOT NULL,
 DROP CONSTRAINT findings_status_check,
 ADD CHECK(status IN ('clash','contact','clearance','clear','incomplete')),
 DROP CONSTRAINT findings_severity_check,
 ADD CHECK(severity IN ('high','medium','low','review','none')),
 ADD UNIQUE(run_id,left_id,right_id);
