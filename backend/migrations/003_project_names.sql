-- A project label must not disclose another tenant's project through a conflict.
ALTER TABLE projects DROP CONSTRAINT projects_name_key;
CREATE INDEX project_labels ON projects(name);
