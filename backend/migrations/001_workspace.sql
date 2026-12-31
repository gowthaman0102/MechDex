-- Existing starter snapshots have no source files or reliable ancestry.
CREATE TABLE IF NOT EXISTS reviews (
 id uuid PRIMARY KEY, created timestamptz DEFAULT now(), digest text NOT NULL, data jsonb NOT NULL
);
CREATE TABLE projects (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 name text NOT NULL UNIQUE CHECK(length(name) BETWEEN 1 AND 80)
);
CREATE TABLE models (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 project_id uuid NOT NULL REFERENCES projects,
 name text NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
 UNIQUE(project_id,name)
);
CREATE TABLE rule_versions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 model_id uuid NOT NULL REFERENCES models, version int NOT NULL CHECK(version>0),
 minimum_mm double precision NOT NULL CHECK(minimum_mm BETWEEN 0 AND 10000),
 UNIQUE(model_id,version), UNIQUE(model_id,minimum_mm), UNIQUE(model_id,id)
);
CREATE TABLE revisions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 model_id uuid NOT NULL REFERENCES models, number int NOT NULL CHECK(number>0),
 parent_id uuid, filename text NOT NULL, digest char(64) NOT NULL,
 source_step bytea NOT NULL CHECK(octet_length(source_step) BETWEEN 1 AND 5000000),
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(model_id,number), UNIQUE(model_id,id),
 FOREIGN KEY(model_id,parent_id) REFERENCES revisions(model_id,id),
 CHECK((number=1)=(parent_id IS NULL))
);
CREATE TABLE validation_runs (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 model_id uuid NOT NULL, revision_id uuid NOT NULL, rule_id uuid NOT NULL,
 engine text NOT NULL, elapsed_ms int NOT NULL CHECK(elapsed_ms>=0),
 review_state text NOT NULL DEFAULT 'Pending review' CHECK(review_state='Pending review'),
 FOREIGN KEY(model_id,revision_id) REFERENCES revisions(model_id,id),
 FOREIGN KEY(model_id,rule_id) REFERENCES rule_versions(model_id,id),
 UNIQUE(revision_id,rule_id,engine), UNIQUE(revision_id,id)
);
CREATE TABLE occurrences (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), revision_id uuid NOT NULL REFERENCES revisions,
 ordinal int NOT NULL CHECK(ordinal BETWEEN 0 AND 24),
 signature text NOT NULL, properties jsonb NOT NULL, mesh jsonb NOT NULL,
 UNIQUE(revision_id,ordinal), UNIQUE(revision_id,id)
);
CREATE TABLE findings (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 revision_id uuid NOT NULL, run_id uuid NOT NULL, left_id uuid NOT NULL, right_id uuid NOT NULL,
 status text NOT NULL CHECK(status IN ('clash','contact','clearance','clear')),
 severity text NOT NULL CHECK(severity IN ('high','medium','review','none')),
 gap_mm double precision NOT NULL CHECK(gap_mm>=0),
 deficit_mm double precision NOT NULL CHECK(deficit_mm>=0),
 overlap_mm3 double precision NOT NULL CHECK(overlap_mm3>=0),
 points_mm jsonb NOT NULL CHECK(jsonb_array_length(points_mm)=2),
 FOREIGN KEY(revision_id,run_id) REFERENCES validation_runs(revision_id,id),
 FOREIGN KEY(revision_id,left_id) REFERENCES occurrences(revision_id,id),
 FOREIGN KEY(revision_id,right_id) REFERENCES occurrences(revision_id,id),
 CHECK(left_id<>right_id), UNIQUE(run_id,left_id,right_id)
);
CREATE INDEX findings_right ON findings(right_id);
CREATE INDEX revisions_created ON revisions(created DESC);
