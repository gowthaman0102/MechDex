-- G04 immutable engineering deliverables, checked artifacts, sourced materials and structural variant evidence.
CREATE TABLE review_drawings (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL REFERENCES projects,
 model_id uuid NOT NULL,
 revision_id uuid NOT NULL,
 bundle_id uuid NOT NULL,
 run_id uuid NOT NULL,
 approval_event_id uuid NOT NULL,
 approval_version int NOT NULL CHECK(approval_version > 0),
 configuration char(64) NOT NULL,
 template_version text NOT NULL,
 format text NOT NULL CHECK(format IN ('dxf')),
 filename text NOT NULL,
 digest char(64) NOT NULL,
 content_bytes bytea NOT NULL CHECK(octet_length(content_bytes) BETWEEN 1 AND 5000000),
 metadata jsonb NOT NULL,
 author uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(project_id, id),
 UNIQUE(bundle_id, approval_event_id, template_version, format),
 FOREIGN KEY(project_id, model_id) REFERENCES models(project_id, id),
 FOREIGN KEY(model_id, revision_id) REFERENCES revisions(model_id, id),
 FOREIGN KEY(project_id, model_id, bundle_id) REFERENCES validation_bundles(project_id, model_id, id),
 FOREIGN KEY(bundle_id, approval_event_id) REFERENCES review_events(bundle_id, id)
);
CREATE INDEX review_drawings_bundle ON review_drawings(bundle_id, seq DESC);

CREATE TABLE drawing_checks (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL REFERENCES projects,
 model_id uuid NOT NULL,
 revision_id uuid NOT NULL,
 bundle_id uuid,
 source_filename text NOT NULL,
 source_digest char(64) NOT NULL,
 source_format text NOT NULL,
 overall_status text NOT NULL CHECK(overall_status IN ('verified_match','mismatch','incomplete','unsupported')),
 report jsonb NOT NULL,
 author uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(project_id, id),
 FOREIGN KEY(project_id, model_id) REFERENCES models(project_id, id),
 FOREIGN KEY(model_id, revision_id) REFERENCES revisions(model_id, id),
 FOREIGN KEY(project_id, model_id, bundle_id) REFERENCES validation_bundles(project_id, model_id, id)
);
CREATE INDEX drawing_checks_revision ON drawing_checks(revision_id, seq DESC);

CREATE TABLE engineering_materials (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL REFERENCES projects,
 name text NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
 density_g_cm3 double precision NOT NULL CHECK(density_g_cm3 > 0 AND density_g_cm3 <= 30),
 yield_strength_mpa double precision CHECK(yield_strength_mpa IS NULL OR yield_strength_mpa > 0),
 elastic_modulus_gpa double precision CHECK(elastic_modulus_gpa IS NULL OR elastic_modulus_gpa > 0),
 unit_cost double precision CHECK(unit_cost IS NULL OR unit_cost >= 0),
 currency text CHECK(currency IS NULL OR currency ~ '^[A-Z]{3}$'),
 source_reference text NOT NULL CHECK(length(source_reference) BETWEEN 1 AND 500),
 author uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(project_id, id),
 UNIQUE(project_id, name)
);

CREATE TABLE class_materials (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL REFERENCES projects,
 class_id uuid NOT NULL,
 material_id uuid NOT NULL,
 reason text NOT NULL CHECK(length(reason) BETWEEN 1 AND 500),
 author uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(project_id, class_id) REFERENCES component_classes(project_id, id),
 FOREIGN KEY(project_id, material_id) REFERENCES engineering_materials(project_id, id)
);
CREATE INDEX class_materials_lookup ON class_materials(project_id, class_id, seq DESC);

CREATE TABLE structural_evidence (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 project_id uuid NOT NULL REFERENCES projects,
 model_id uuid NOT NULL,
 revision_id uuid NOT NULL,
 variant_role text NOT NULL CHECK(variant_role IN ('baseline','candidate')),
 material_id uuid,
 evidence_source text NOT NULL CHECK(evidence_source IN ('imported_external','geometry_only')),
 solver_name text,
 solver_version text,
 analysis_type text,
 load_case_id text,
 load_magnitude_n double precision CHECK(load_magnitude_n IS NULL OR load_magnitude_n > 0),
 load_direction text,
 boundary_conditions text,
 mesh_elements int CHECK(mesh_elements IS NULL OR mesh_elements > 0),
 convergence_verified boolean NOT NULL DEFAULT false,
 convergence_note text,
 max_von_mises_mpa double precision CHECK(max_von_mises_mpa IS NULL OR max_von_mises_mpa >= 0),
 max_displacement_mm double precision CHECK(max_displacement_mm IS NULL OR max_displacement_mm >= 0),
 evidence_digest char(64) NOT NULL,
 reference text NOT NULL CHECK(length(reference) BETWEEN 1 AND 500),
 raw_payload jsonb NOT NULL,
 author uuid NOT NULL REFERENCES users,
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(project_id, id),
 FOREIGN KEY(project_id, model_id) REFERENCES models(project_id, id),
 FOREIGN KEY(model_id, revision_id) REFERENCES revisions(model_id, id),
 FOREIGN KEY(project_id, material_id) REFERENCES engineering_materials(project_id, id)
);
CREATE INDEX structural_evidence_lookup ON structural_evidence(project_id, revision_id, seq DESC);

DO $$ DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['review_drawings','drawing_checks','engineering_materials','class_materials','structural_evidence'] LOOP
  EXECUTE format('CREATE TRIGGER preserve_g04_history BEFORE UPDATE OR DELETE OR TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_change()', t);
 END LOOP;
END $$;
