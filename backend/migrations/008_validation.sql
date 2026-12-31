-- Derivations preserve the original path series independently of target UUIDs.
CREATE TABLE path_origins (
 spec_id uuid PRIMARY KEY REFERENCES path_specs,
 parent_spec uuid NOT NULL REFERENCES path_specs,
 root_series uuid NOT NULL,
 CHECK(spec_id<>parent_spec)
);
CREATE TABLE validation_bundles (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL, model_id uuid NOT NULL, revision_id uuid NOT NULL, run_id uuid NOT NULL,
 configuration char(64) NOT NULL, snapshot jsonb NOT NULL, retryable boolean NOT NULL,
 author uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(project_id,model_id) REFERENCES models(project_id,id),
 FOREIGN KEY(model_id,revision_id) REFERENCES revisions(model_id,id),
 FOREIGN KEY(revision_id,run_id) REFERENCES validation_runs(revision_id,id),
 UNIQUE(project_id,model_id,id)
);
CREATE UNIQUE INDEX bundle_once ON validation_bundles(revision_id,configuration) WHERE NOT retryable;
CREATE TABLE request_receipts (
 actor uuid NOT NULL REFERENCES users, token uuid NOT NULL, operation text NOT NULL,
 payload char(64) NOT NULL, result uuid NOT NULL, PRIMARY KEY(actor,token)
);
CREATE TABLE reviewer_scope (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL, model_id uuid NOT NULL, reviewer uuid NOT NULL REFERENCES users,
 active boolean NOT NULL, reason text NOT NULL, author uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(), membership_event bigint NOT NULL REFERENCES audit_events,
 FOREIGN KEY(project_id,model_id) REFERENCES models(project_id,id)
);
CREATE TABLE review_events (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL, model_id uuid NOT NULL,
 bundle_id uuid NOT NULL, designation uuid NOT NULL REFERENCES reviewer_scope,
 version int NOT NULL CHECK(version>0), previous uuid,
 decision text NOT NULL CHECK(decision IN ('approve','reject','request_changes')),
 reason text NOT NULL, actor uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(bundle_id,version), UNIQUE(bundle_id,id),
 FOREIGN KEY(bundle_id,previous) REFERENCES review_events(bundle_id,id),
 FOREIGN KEY(project_id,model_id,bundle_id) REFERENCES validation_bundles(project_id,model_id,id)
);
DO $$ DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['path_origins','validation_bundles','request_receipts','reviewer_scope','review_events'] LOOP
 EXECUTE format('CREATE TRIGGER preserve_history BEFORE UPDATE OR DELETE OR TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_change()',t);
 END LOOP;
END $$;
