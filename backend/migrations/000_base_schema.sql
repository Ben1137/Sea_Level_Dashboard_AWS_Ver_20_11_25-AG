-- =============================================================================
-- 000 — Base schema: Locations + Monitors_info2 (idempotent, Aurora-safe)
--
-- CREATE TABLE IF NOT EXISTS / CREATE INDEX IF NOT EXISTS throughout.
-- Safe to run on a fresh Aurora cluster or re-run on an existing one.
-- pg_dump noise (SET statements, ALTER OWNER, sequence ownership,
-- SELECT pg_catalog.set_config) is intentionally omitted — it doesn't apply
-- to Aurora and would error.
-- SeaTides is a materialized view on-prem; it is NOT created here.
-- The dashboard computes tides from Monitors_info2 (shared/tides.py).
-- =============================================================================

-- Locations must exist before Monitors_info2 (FK below)
CREATE TABLE IF NOT EXISTS public."Locations" (
    "Country"        character varying NOT NULL,
    "Station"        character varying NOT NULL,
    "Tab_TabularTag" character varying NOT NULL,
    "X"              double precision  NOT NULL,
    "Y"              double precision  NOT NULL,
    "Latitude"       numeric           NOT NULL,
    "Longitude"      numeric           NOT NULL,
    locations        point             NOT NULL,
    CONSTRAINT "Locations_pkey" PRIMARY KEY ("Tab_TabularTag")
);

CREATE INDEX IF NOT EXISTS idx_locations_station ON public."Locations" USING btree ("Station");
CREATE INDEX IF NOT EXISTS idx_locations_tag     ON public."Locations" USING btree ("Tab_TabularTag");

CREATE TABLE IF NOT EXISTS public."Monitors_info2" (
    "Tab_DateTime"        timestamp without time zone NOT NULL,
    "Tab_Value_mDepth"    double precision            NOT NULL,
    "Tab_TabularTag"      character varying           NOT NULL,
    "Tab_DateTime_Source" timestamp without time zone NOT NULL,
    "Tab_Value_mDepthC1"  double precision            NOT NULL,
    "Tab_Value_monT2m"    double precision            NOT NULL,
    "Calibration_Offset"  numeric                     DEFAULT 0,
    CONSTRAINT chk_monitors_info2_no_nan CHECK (
        ("Tab_Value_mDepth"   <> ALL (ARRAY['NaN'::double precision,  'Infinity'::double precision, '-Infinity'::double precision])) AND
        ("Tab_Value_mDepthC1" <> ALL (ARRAY['NaN'::double precision,  'Infinity'::double precision, '-Infinity'::double precision])) AND
        ("Tab_Value_monT2m"   <> ALL (ARRAY['NaN'::double precision,  'Infinity'::double precision, '-Infinity'::double precision]))
    )
);

COMMENT ON COLUMN public."Monitors_info2"."Calibration_Offset" IS
    'Non-destructive correction applied at query time. Raw Tab_Value_mDepthC1 is never modified.';

-- Foreign key intentionally omitted.
-- Aurora is a replica populated by the sync Lambda. On first run the sync inserts
-- Monitors_info2 rows before Locations exists (or is populated), which would
-- immediately violate an FK. Additionally, sync_locations refreshes Locations with
-- DELETE + INSERT; once measurements exist the DELETE would be blocked by the FK.
-- Referential integrity is enforced on-prem; Aurora is a read replica of that
-- authoritative source.

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_monitor_reading
    ON public."Monitors_info2" USING btree ("Tab_DateTime", "Tab_TabularTag", "Tab_Value_mDepthC1");

CREATE UNIQUE INDEX IF NOT EXISTS ux_monitors_info2_tag_time
    ON public."Monitors_info2" USING btree ("Tab_TabularTag", "Tab_DateTime");

CREATE INDEX IF NOT EXISTS "fki_Tab_TabularTag"
    ON public."Monitors_info2" USING btree ("Tab_TabularTag");

CREATE INDEX IF NOT EXISTS idx_monitors_datetime
    ON public."Monitors_info2" USING btree ("Tab_DateTime");

CREATE INDEX IF NOT EXISTS idx_monitors_datetime_tag
    ON public."Monitors_info2" USING btree ("Tab_DateTime", "Tab_TabularTag");

CREATE INDEX IF NOT EXISTS idx_monitors_datetime_value
    ON public."Monitors_info2" USING btree ("Tab_DateTime", "Tab_Value_mDepthC1")
    WHERE ("Tab_Value_mDepthC1" IS NOT NULL);

CREATE INDEX IF NOT EXISTS idx_monitors_station_date
    ON public."Monitors_info2" USING btree ("Tab_TabularTag", "Tab_DateTime");

CREATE INDEX IF NOT EXISTS idx_monitors_tag
    ON public."Monitors_info2" USING btree ("Tab_TabularTag");

CREATE INDEX IF NOT EXISTS idx_monitors_tag_datetime
    ON public."Monitors_info2" USING btree ("Tab_TabularTag", "Tab_DateTime");

CREATE INDEX IF NOT EXISTS idx_monitors_date_only
    ON public."Monitors_info2" USING btree (date("Tab_DateTime"));
