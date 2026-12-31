ALTER TABLE models ADD UNIQUE(project_id,id);
CREATE TABLE path_rules(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL REFERENCES projects,
 selector text NOT NULL, version int NOT NULL CHECK(version>0), policy jsonb NOT NULL,
 author uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(project_id,selector,version), UNIQUE(project_id,id)
);
CREATE TABLE path_specs(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL, model_id uuid NOT NULL,
 revision_id uuid NOT NULL, target_id uuid, series uuid NOT NULL, version int NOT NULL CHECK(version>0),
 nominal jsonb NOT NULL, normalized jsonb NOT NULL,
 author uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(revision_id,series,version), UNIQUE(project_id,revision_id,id),
 FOREIGN KEY(project_id,model_id) REFERENCES models(project_id,id),
 FOREIGN KEY(model_id,revision_id) REFERENCES revisions(model_id,id),
 FOREIGN KEY(revision_id,target_id) REFERENCES occurrences(revision_id,id)
);
CREATE TABLE path_results(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), project_id uuid NOT NULL, revision_id uuid NOT NULL,
 spec_id uuid NOT NULL, run_id uuid NOT NULL, configuration char(64) NOT NULL,
 inputs jsonb NOT NULL, outcome text NOT NULL CHECK(outcome IN ('blocked','clear','review','incomplete')),
 reason text, overlay jsonb, retryable boolean NOT NULL,
 author uuid NOT NULL REFERENCES users, created timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK((outcome='incomplete')=(reason IS NOT NULL)), CHECK(NOT retryable OR outcome='incomplete'),
 UNIQUE(project_id,revision_id,id),
 FOREIGN KEY(project_id,revision_id,spec_id) REFERENCES path_specs(project_id,revision_id,id),
 FOREIGN KEY(revision_id,run_id) REFERENCES validation_runs(revision_id,id)
);
CREATE UNIQUE INDEX path_once ON path_results(configuration) WHERE NOT retryable;
CREATE TABLE path_obstacles(
 project_id uuid NOT NULL, revision_id uuid NOT NULL, result_id uuid NOT NULL,
 obstacle_id uuid NOT NULL, rule_id uuid, measurement jsonb NOT NULL, PRIMARY KEY(result_id,obstacle_id),
 FOREIGN KEY(project_id,revision_id,result_id) REFERENCES path_results(project_id,revision_id,id),
 FOREIGN KEY(project_id,rule_id) REFERENCES path_rules(project_id,id),
 FOREIGN KEY(revision_id,obstacle_id) REFERENCES occurrences(revision_id,id)
);
DO $$ DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['path_rules','path_specs','path_results','path_obstacles'] LOOP
 EXECUTE format('CREATE TRIGGER freeze_path_history BEFORE UPDATE OR DELETE OR TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION immutable_engineering()',t);
 END LOOP;
END $$;
