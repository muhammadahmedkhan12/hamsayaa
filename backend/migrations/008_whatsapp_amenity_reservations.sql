BEGIN;

ALTER TABLE amenity_bookings ADD COLUMN party_size integer NOT NULL DEFAULT 1 CHECK (party_size > 0);

CREATE INDEX amenity_bookings_live_slots_idx
    ON amenity_bookings (amenity_id, start_time, end_time)
    WHERE status IN ('confirmed', 'pending');

CREATE FUNCTION reserve_whatsapp_amenity(
    p_society uuid, p_resident uuid, p_amenity uuid, p_start timestamptz, p_party_size integer
) RETURNS uuid
LANGUAGE plpgsql SET search_path = public AS $$
DECLARE
    facility amenities%ROWTYPE;
    hours text[];
    local_start timestamp := p_start AT TIME ZONE 'Asia/Karachi';
    local_end timestamp := local_start + interval '1 hour';
    slot_end timestamptz := p_start + interval '1 hour';
    booking uuid;
BEGIN
    -- Serialize checks and writes for this facility, including simultaneous taps.
    SELECT * INTO facility FROM amenities
    WHERE id = p_amenity AND society_id = p_society AND is_bookable FOR UPDATE;
    IF NOT FOUND OR facility.capacity IS NULL OR facility.capacity < 1
       OR NOT EXISTS (SELECT 1 FROM residents WHERE id = p_resident AND society_id = p_society)
       OR p_start IS NULL OR p_party_size IS NULL
       OR p_party_size NOT BETWEEN 1 AND LEAST(facility.capacity, 8) THEN
        RETURN NULL;
    END IF;

    SELECT id INTO booking FROM amenity_bookings
    WHERE amenity_id = p_amenity AND resident_id = p_resident
      AND start_time = p_start AND end_time = slot_end AND party_size = p_party_size AND status = 'confirmed' LIMIT 1;
    IF FOUND THEN RETURN booking; END IF;

    hours := regexp_match(facility.timings, '^([0-2][0-9]:[0-5][0-9])\s*[-–]\s*([0-2][0-9]:[0-5][0-9])(?:\s+Daily)?$', 'i');
    IF hours IS NULL OR p_start <= statement_timestamp()
       OR local_start::date > (statement_timestamp() AT TIME ZONE 'Asia/Karachi')::date + 6
       OR local_end::date <> local_start::date
       OR NOT (hours[1] < '24:00' AND hours[2] < '24:00')
       OR local_start::time < hours[1]::time OR local_end::time > hours[2]::time
       OR EXTRACT(EPOCH FROM (local_start::time - hours[1]::time)) % 3600 <> 0 THEN
        RETURN NULL;
    END IF;

    IF EXISTS (
        SELECT 1 FROM amenity_bookings b JOIN residents occupant ON occupant.id = b.resident_id
        JOIN residents requester ON requester.id = p_resident
        WHERE b.amenity_id = p_amenity AND b.society_id = p_society
          AND occupant.building = requester.building AND occupant.unit_number = requester.unit_number
          AND b.status IN ('pending', 'confirmed') AND b.start_time < slot_end AND b.end_time > p_start
    ) OR (
        SELECT COALESCE(sum(party_size), 0) FROM amenity_bookings WHERE amenity_id = p_amenity
          AND status IN ('pending', 'confirmed') AND start_time < slot_end AND end_time > p_start
    ) + p_party_size > facility.capacity THEN
        RETURN NULL;
    END IF;

    INSERT INTO amenity_bookings (society_id, amenity_id, resident_id, start_time, end_time, status, party_size)
    VALUES (p_society, p_amenity, p_resident, p_start, slot_end, 'confirmed', p_party_size) RETURNING id INTO booking;
    RETURN booking;
END;
$$;

REVOKE EXECUTE ON FUNCTION reserve_whatsapp_amenity(uuid, uuid, uuid, timestamptz, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION reserve_whatsapp_amenity(uuid, uuid, uuid, timestamptz, integer) TO service_role;

CREATE FUNCTION cast_resident_poll_vote(p_poll uuid, p_resident uuid, p_option text)
RETURNS jsonb
LANGUAGE plpgsql SET search_path = public AS $$
DECLARE
    ballot polls%ROWTYPE;
    voter residents%ROWTYPE;
    previous poll_votes%ROWTYPE;
BEGIN
    SELECT * INTO ballot FROM polls WHERE id = p_poll FOR UPDATE;
    IF NOT FOUND THEN RETURN jsonb_build_object('status', 'not_found'); END IF;

    SELECT * INTO voter FROM residents WHERE id = p_resident AND society_id = ballot.society_id;
    IF NOT FOUND THEN RETURN jsonb_build_object('status', 'not_found'); END IF;
    IF ballot.is_closed OR ballot.expiry_timestamp <= clock_timestamp() THEN
        RETURN jsonb_build_object('status', 'expired', 'poll_title', ballot.title);
    END IF;
    IF p_option IS NULL OR NOT COALESCE(ballot.options ? p_option, false) THEN
        RETURN jsonb_build_object('status', 'invalid_option');
    END IF;

    SELECT vote.* INTO previous FROM poll_votes vote JOIN residents occupant ON occupant.id = vote.resident_id
    WHERE vote.poll_id = p_poll AND occupant.society_id = ballot.society_id
      AND occupant.building IS NOT DISTINCT FROM voter.building AND occupant.unit_number = voter.unit_number
    ORDER BY (vote.resident_id <> p_resident), vote.created_at LIMIT 1;
    IF FOUND THEN
        IF previous.selected_option = p_option OR previous.resident_id <> p_resident THEN
            RETURN jsonb_build_object('status', 'already_voted', 'existing_option', previous.selected_option);
        END IF;
        UPDATE poll_votes SET selected_option = p_option, created_at = now() WHERE id = previous.id;
        RETURN jsonb_build_object('status', 'updated', 'previous_option', previous.selected_option, 'new_option', p_option);
    END IF;

    INSERT INTO poll_votes (poll_id, resident_id, selected_option) VALUES (p_poll, p_resident, p_option);
    RETURN jsonb_build_object('status', 'success');
END;
$$;

REVOKE EXECUTE ON FUNCTION cast_resident_poll_vote(uuid, uuid, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION cast_resident_poll_vote(uuid, uuid, text) TO service_role;

COMMIT;
