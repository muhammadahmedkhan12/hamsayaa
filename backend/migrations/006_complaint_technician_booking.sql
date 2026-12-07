-- Derive routing roles from existing job titles, including legacy directory titles.
CREATE OR REPLACE FUNCTION public.employee_service_role(job_title text)
RETURNS text
LANGUAGE sql IMMUTABLE STRICT
SET search_path = ''
AS $$
    SELECT CASE
        WHEN title ~ '\m(plumbers?|plumbing)\M' THEN 'plumbing'
        WHEN title ~ '\m(elevators?|lifts?)\M' THEN 'elevator'
        WHEN title ~ '\m(generator|hvac|power backup)\M' THEN 'power_backup'
        WHEN title ~ '\m(electricians?|electrical)\M' THEN 'electrical'
        WHEN title ~ '\m(sanitation|janitorial|janitor|cleaner|cleaning|sweeper|waste)\M' THEN 'sanitation'
        WHEN title ~ '\m(security|guard|parking)\M' THEN 'security'
        WHEN title ~ '\m(gardener|landscaper|landscaping)\M' THEN 'grounds'
        WHEN title IN ('technician', 'maintenance', 'maintenance technician', 'general technician',
                       'general maintenance technician', 'maintenance worker', 'handyman', 'repair technician')
            THEN 'general_maintenance'
        WHEN title ~ '\m(supervisor|manager|administrator|admin)\M' THEN 'administration'
        ELSE 'other'
    END
    FROM (SELECT lower(btrim(job_title)) AS title) AS normalized;
$$;

ALTER TABLE public.employees
    ADD COLUMN service_role text GENERATED ALWAYS AS (public.employee_service_role(role)) STORED;
CREATE INDEX employees_society_service_role_idx ON public.employees (society_id, service_role);

ALTER TABLE public.complaints
    ADD COLUMN technician_id uuid REFERENCES public.employees(id) ON DELETE SET NULL,
    ADD COLUMN technician_name text,
    ADD COLUMN resident_availability text;
CREATE INDEX complaints_technician_id_idx ON public.complaints (technician_id);

CREATE TABLE public.complaint_drafts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    resident_id uuid UNIQUE NOT NULL REFERENCES public.residents(id) ON DELETE CASCADE,
    society_id uuid NOT NULL REFERENCES public.societies(id) ON DELETE CASCADE,
    category varchar(50) NOT NULL,
    description text NOT NULL,
    photo_url text,
    service_role text NOT NULL,
    resident_availability text,
    technician_options jsonb NOT NULL DEFAULT '[]'::jsonb
);
ALTER TABLE public.complaint_drafts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.complaint_drafts FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.complaint_drafts TO service_role;

CREATE FUNCTION public.finalize_complaint_booking(
    p_draft_id uuid, p_resident_id uuid, p_society_id uuid, p_technician_id uuid
)
RETURNS SETOF public.complaints
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    draft public.complaint_drafts%ROWTYPE;
    technician public.employees%ROWTYPE;
BEGIN
    SELECT * INTO draft FROM public.complaint_drafts
        WHERE id = p_draft_id AND resident_id = p_resident_id AND society_id = p_society_id
        FOR UPDATE;
    IF NOT FOUND THEN
        -- A concurrent request or retry may already have booked this draft.
        RETURN QUERY SELECT * FROM public.complaints
            WHERE id = p_draft_id AND resident_id = p_resident_id AND society_id = p_society_id;
        RETURN;
    END IF;

    IF nullif(btrim(draft.resident_availability), '') IS NULL
       OR NOT (draft.technician_options @> jsonb_build_array(jsonb_build_object('id', p_technician_id))) THEN
        RETURN;
    END IF;

    SELECT * INTO technician FROM public.employees
        WHERE id = p_technician_id AND society_id = draft.society_id AND service_role = draft.service_role
        FOR SHARE;
    IF NOT FOUND THEN
        RETURN;
    END IF;

    RETURN QUERY INSERT INTO public.complaints (
        id, ticket_number, resident_id, society_id, category, description, photo_url,
        status, technician_id, technician_name, resident_availability
    ) VALUES (
        draft.id, 'TCK-' || upper(substr(replace(draft.id::text, '-', ''), 1, 16)),
        draft.resident_id, draft.society_id, draft.category, draft.description, draft.photo_url,
        'open', technician.id, technician.name, draft.resident_availability
    ) RETURNING *;

    DELETE FROM public.complaint_drafts WHERE id = draft.id;
END;
$$;
REVOKE EXECUTE ON FUNCTION public.finalize_complaint_booking(uuid, uuid, uuid, uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_complaint_booking(uuid, uuid, uuid, uuid) TO service_role;
