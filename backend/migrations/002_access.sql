-- Existing projects remain unassigned. Only an operator may attach the first owner.
ALTER TABLE projects ADD COLUMN minimum_mm double precision
  CHECK (minimum_mm BETWEEN 0 AND 10000);
CREATE TABLE users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 username text UNIQUE NOT NULL CHECK (username ~ '^[a-z0-9_.-]{3,64}$'),
 password_hash text NOT NULL,
 created timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE sessions (
 digest bytea PRIMARY KEY CHECK(octet_length(digest)=32),
 user_id uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires timestamptz NOT NULL,
 revoked timestamptz,
 CHECK(expires <= created + interval '8 hours')
);
CREATE INDEX user_sessions ON sessions(user_id);
CREATE TABLE project_members (
 project_id uuid NOT NULL REFERENCES projects,
 user_id uuid NOT NULL REFERENCES users,
 role text NOT NULL CHECK(role IN ('owner','engineer','reviewer','viewer')),
 PRIMARY KEY(project_id,user_id)
);
CREATE INDEX member_projects ON project_members(user_id);
CREATE TABLE audit_events (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 occurred timestamptz NOT NULL DEFAULT clock_timestamp(),
 actor uuid REFERENCES users,
 action text NOT NULL,
 project_id uuid REFERENCES projects,
 subject uuid,
 role text,
 minimum_mm double precision
);
CREATE FUNCTION reject_audit_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Audit events are append-only';
END;
$$;
CREATE TRIGGER immutable_audit BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events
 FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_change();

CREATE TABLE md_instance (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 mode text NOT NULL CHECK(mode IN ('protected','demo'))
);
INSERT INTO md_instance(mode) VALUES ('protected');
