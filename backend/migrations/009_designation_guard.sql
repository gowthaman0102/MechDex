-- audit_events is append-only, including a BEFORE TRUNCATE trigger.
-- A referencing FK preempts the B01 audit error on TRUNCATE. Check inserts
-- against the immutable source, including actor scope and membership action.
CREATE FUNCTION validate_reviewer_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (
    SELECT 1 FROM audit_events
    WHERE id=NEW.membership_event AND project_id=NEW.project_id
      AND subject=NEW.reviewer AND action='member.set' AND role='reviewer'
 ) THEN
    RAISE EXCEPTION 'Invalid reviewer membership event';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER validate_membership BEFORE INSERT ON reviewer_scope
 FOR EACH ROW EXECUTE FUNCTION validate_reviewer_event();
ALTER TABLE reviewer_scope DROP CONSTRAINT reviewer_scope_membership_event_fkey;
