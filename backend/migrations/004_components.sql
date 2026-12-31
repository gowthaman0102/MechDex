ALTER TABLE occurrences ADD COLUMN identity_data jsonb;
CREATE TABLE component_classes (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 project_id uuid NOT NULL REFERENCES projects, name text NOT NULL,
 author uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(project_id,name), UNIQUE(project_id,id)
);
-- Every decision references its proposal. A correction references the previous event.
CREATE TABLE component_events (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL REFERENCES projects,
 revision_id uuid NOT NULL REFERENCES revisions,
 occurrence_id uuid NOT NULL,
 class_id uuid,
 target_revision uuid,
 target_id uuid,
 state text NOT NULL CHECK(state IN ('proposed','confirmed','rejected','withdrawn')),
 method text NOT NULL DEFAULT 'manual',
 source text NOT NULL, reason text NOT NULL,
 author uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 supersedes uuid UNIQUE REFERENCES component_events,
 CHECK((class_id IS NOT NULL AND target_revision IS NULL AND target_id IS NULL)
 OR (class_id IS NULL AND target_revision IS NOT NULL AND target_id IS NOT NULL
 AND revision_id<>target_revision AND occurrence_id<>target_id)),
 FOREIGN KEY(project_id,class_id) REFERENCES component_classes(project_id,id),
 FOREIGN KEY(revision_id,occurrence_id) REFERENCES occurrences(revision_id,id),
 FOREIGN KEY(target_revision,target_id) REFERENCES occurrences(revision_id,id)
);
CREATE INDEX event_history ON component_events(revision_id,target_revision,occurrence_id,seq DESC);
CREATE TRIGGER component_history BEFORE UPDATE OR DELETE OR TRUNCATE ON component_events
 FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_change();
CREATE TABLE confirmed_links (
 revision_id uuid NOT NULL, target_revision uuid NOT NULL,
 occurrence_id uuid NOT NULL, target_id uuid NOT NULL,
 event_id uuid UNIQUE NOT NULL REFERENCES component_events,
 PRIMARY KEY(revision_id,target_revision,occurrence_id),
 UNIQUE(revision_id,target_revision,target_id),
 FOREIGN KEY(revision_id,occurrence_id) REFERENCES occurrences(revision_id,id),
 FOREIGN KEY(target_revision,target_id) REFERENCES occurrences(revision_id,id)
);
