-- Logical identity and normalized selector are immutable. Edits append versions.
CREATE TABLE engineering_rules(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL REFERENCES projects,
 scope text NOT NULL CHECK(scope IN ('project','model','class','occurrence')),
 selectors uuid[] NOT NULL,
 UNIQUE(project_id,scope,selectors),
 CHECK(cardinality(selectors)=CASE scope WHEN 'project' THEN 0 WHEN 'model' THEN 1 ELSE 2 END),
 CHECK(cardinality(selectors)<2 OR selectors[1]<=selectors[2]),
 CHECK(scope<>'occurrence' OR selectors[1]<>selectors[2])
);
CREATE TABLE engineering_versions(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 rule_id uuid NOT NULL REFERENCES engineering_rules, version integer NOT NULL CHECK(version>0),
 source_value double precision NOT NULL CHECK(source_value>=0 AND source_value<'Infinity'),
 unit text NOT NULL CHECK(unit IN ('mm','cm','m','in')),
 minimum_mm double precision NOT NULL CHECK(minimum_mm BETWEEN 0 AND 10000),
 tolerance_mm double precision NOT NULL CHECK(tolerance_mm BETWEEN 0 AND 0.001),
 contact_allowed boolean NOT NULL, severity text NOT NULL CHECK(severity IN ('low','medium','high')),
 reference text NOT NULL CHECK(length(trim(reference))>0),
 author uuid REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 active boolean NOT NULL, UNIQUE(rule_id,version)
);
INSERT INTO engineering_rules(project_id,scope,selectors)
 SELECT id,'project','{}' FROM projects WHERE minimum_mm IS NOT NULL;
INSERT INTO engineering_versions(rule_id,version,source_value,unit,minimum_mm,tolerance_mm,contact_allowed,severity,reference,author,active)
 SELECT r.id,1,p.minimum_mm,'mm',p.minimum_mm,1e-7,false,'medium','Migrated B01 project setting',
 (SELECT a.actor FROM audit_events a WHERE a.project_id=p.id AND a.action IN ('project.create','project.configure')
  AND a.minimum_mm=p.minimum_mm ORDER BY a.id DESC LIMIT 1),true
 FROM projects p JOIN engineering_rules r ON p.id=r.project_id;
CREATE FUNCTION immutable_engineering() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Engineering policy history is immutable';
END;
$$;
CREATE TRIGGER freeze_versions BEFORE UPDATE OR DELETE OR TRUNCATE ON engineering_versions
 FOR EACH STATEMENT EXECUTE FUNCTION immutable_engineering();
CREATE TRIGGER freeze_selectors BEFORE UPDATE OR DELETE OR TRUNCATE ON engineering_rules
 FOR EACH STATEMENT EXECUTE FUNCTION immutable_engineering();
