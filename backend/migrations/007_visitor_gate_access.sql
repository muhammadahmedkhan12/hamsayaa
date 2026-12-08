BEGIN;

ALTER TABLE visitor_passes ADD COLUMN revoked_at timestamptz;
ALTER TABLE visitor_passes DROP COLUMN pass_media_url;
UPDATE visitor_passes SET vehicle_plate = NULL
WHERE lower(btrim(vehicle_plate)) IN ('none (walk-in)', 'none', 'walk-in', '');
ALTER TABLE visitor_passes ADD CONSTRAINT visitor_passes_code_format
    CHECK (pass_code ~ '^([0-9]{6}|LV-[0-9]{4})$') NOT VALID;
CREATE UNIQUE INDEX visitor_passes_society_code_uidx
    ON visitor_passes (society_id, pass_code) WHERE pass_code ~ '^[0-9]{6}$';
CREATE INDEX visitor_passes_lookup_idx ON visitor_passes (society_id, pass_code);
CREATE INDEX visitor_passes_active_expiry_idx
    ON visitor_passes (society_id, valid_until) WHERE revoked_at IS NULL;
CREATE INDEX visitor_passes_recent_idx ON visitor_passes (society_id, valid_from DESC);

-- Keep historical visitor entries while removing resident entries and camera-specific metadata.
DELETE FROM vehicle_logs AS log
WHERE log.is_registered OR EXISTS (
    SELECT 1 FROM registered_vehicles AS resident_vehicle
    WHERE resident_vehicle.society_id = log.society_id
      AND regexp_replace(upper(resident_vehicle.vehicle_plate), '[^A-Z0-9]', '', 'g')
        = regexp_replace(upper(log.vehicle_plate), '[^A-Z0-9]', '', 'g')
);

ALTER TABLE vehicle_logs DROP CONSTRAINT IF EXISTS vehicle_logs_source_check;
UPDATE vehicle_logs SET source = 'legacy' WHERE source = 'camera';
ALTER TABLE vehicle_logs ADD CONSTRAINT vehicle_logs_source_check
    CHECK (source IN ('manual', 'excel_import', 'visitor_pass', 'legacy'));
ALTER TABLE vehicle_logs
    ADD COLUMN visitor_pass_id uuid REFERENCES visitor_passes(id) ON DELETE SET NULL,
    ADD COLUMN stay_until timestamptz,
    DROP COLUMN is_registered,
    DROP COLUMN is_flagged_overstay,
    DROP COLUMN resolved_by,
    ADD CONSTRAINT vehicle_logs_society_required CHECK (society_id IS NOT NULL) NOT VALID;
UPDATE vehicle_logs SET stay_until = entry_time + interval '3 hours' WHERE entry_time IS NOT NULL;

DROP INDEX IF EXISTS idx_vehicle_logs_society_id;
DROP INDEX IF EXISTS idx_visitor_passes_society_id;
CREATE INDEX vehicle_logs_society_entry_idx ON vehicle_logs (society_id, entry_time DESC);
CREATE INDEX vehicle_logs_pass_idx ON vehicle_logs (visitor_pass_id) WHERE visitor_pass_id IS NOT NULL;
CREATE INDEX vehicle_logs_open_stay_idx ON vehicle_logs (society_id, stay_until) WHERE exit_time IS NULL;
CREATE INDEX vehicle_logs_open_plate_idx ON vehicle_logs
    (society_id, (regexp_replace(upper(vehicle_plate), '[^A-Z0-9]', '', 'g')))
    WHERE exit_time IS NULL;
CREATE INDEX registered_vehicles_normalized_plate_idx ON registered_vehicles
    (society_id, (regexp_replace(upper(vehicle_plate), '[^A-Z0-9]', '', 'g')));

CREATE FUNCTION validate_visitor_vehicle_entry() RETURNS trigger
LANGUAGE plpgsql SET search_path = public AS $$
DECLARE
    pass visitor_passes%ROWTYPE;
    plate_key text;
BEGIN
    IF NEW.visitor_pass_id IS NOT NULL THEN
        SELECT * INTO pass FROM visitor_passes
        WHERE id = NEW.visitor_pass_id AND society_id = NEW.society_id
        FOR SHARE;
        IF NOT FOUND OR pass.revoked_at IS NOT NULL OR pass.vehicle_plate IS NULL
            OR statement_timestamp() < pass.valid_from OR statement_timestamp() >= pass.valid_until THEN
            RAISE EXCEPTION 'A valid vehicle pass is required' USING ERRCODE = '23514';
        END IF;
        NEW.vehicle_plate := pass.vehicle_plate;
        NEW.source := 'visitor_pass';
        NEW.stay_until := pass.valid_until;
    ELSE
        IF NEW.source IS NULL OR NEW.source NOT IN ('manual', 'excel_import') THEN
            RAISE EXCEPTION 'Invalid visitor log source' USING ERRCODE = '23514';
        END IF;
        NEW.stay_until := NEW.entry_time + interval '3 hours';
    END IF;

    NEW.vehicle_plate := upper(btrim(NEW.vehicle_plate));
    plate_key := regexp_replace(NEW.vehicle_plate, '[^A-Z0-9]', '', 'g');
    IF plate_key = '' THEN
        RAISE EXCEPTION 'Vehicle registration is required' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM registered_vehicles
        WHERE society_id = NEW.society_id
          AND regexp_replace(upper(vehicle_plate), '[^A-Z0-9]', '', 'g') = plate_key
    ) THEN
        RAISE EXCEPTION 'Resident vehicles are excluded from the visitor register' USING ERRCODE = '23514';
    END IF;

    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.society_id::text || ':' || plate_key, 0));
    IF NEW.exit_time IS NULL AND EXISTS (
        SELECT 1 FROM vehicle_logs WHERE society_id = NEW.society_id AND exit_time IS NULL
          AND regexp_replace(upper(vehicle_plate), '[^A-Z0-9]', '', 'g') = plate_key
    ) THEN
        RAISE EXCEPTION 'This vehicle already has an open entry' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER validate_visitor_vehicle_entry BEFORE INSERT ON vehicle_logs
    FOR EACH ROW EXECUTE FUNCTION validate_visitor_vehicle_entry();

COMMIT;
