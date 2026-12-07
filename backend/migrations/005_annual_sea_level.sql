-- =============================================================================
-- 005 — Annual mean sea level of Israel ("מפלס הים בישראל" tab) — idempotent; safe to re-run
--
--   "Annual_Sea_Level"        one row per (series, year): the published annual mean in metres relative to
--                             the national geodetic zero, its status and where it came from
--   "Annual_Sea_Level_Audit"  one row per admin change (set / approve / recompute / delete): who, when, old → new
--
-- Series ("Sea"):
--   mediterranean        national Mediterranean mean (all Mediterranean stations, Eilat excluded)
--   red_sea              Eilat (Gulf of Eilat / Red Sea)
--   psmsl_rlr_reference  sheet 2 of "מפלס ממוצע 1958-2024.xlsx": an earlier calculation of the Mediterranean
--                        annual mean by the previous sea level officer (Yafo, Ashdod, Haifa gauges) in the PSMSL
--                        RLR annual format — metres above a local reference datum, NOT the geodetic zero;
--                        kept for comparison only
--
-- Status: official (approved / published) · provisional (computed from the gauges, not approved yet)
--         · reference (comparison series, never charted as Israel's sea level)
--
-- Seed: Ben's workbook "מפלס ממוצע 1958-2024.xlsx" (06.12.2026). ON CONFLICT DO NOTHING, so re-running
-- the migration never overwrites a value an admin has changed since.
-- =============================================================================

CREATE TABLE IF NOT EXISTS "Annual_Sea_Level" (
    "Sea"         TEXT             NOT NULL CHECK ("Sea" IN ('mediterranean', 'red_sea', 'psmsl_rlr_reference')),
    "Year"        INTEGER          NOT NULL CHECK ("Year" BETWEEN 1900 AND 2200),
    "Value_m"     DOUBLE PRECISION,                       -- NULL = no value for that year
    "Status"      TEXT             NOT NULL DEFAULT 'provisional'
                                   CHECK ("Status" IN ('official', 'provisional', 'reference')),
    "Source"      TEXT             NOT NULL DEFAULT 'computed',   -- mapi_history | computed | admin | psmsl_rlr_annual
    "Computed_m"  DOUBLE PRECISION,                       -- last value computed from the gauges (for comparison)
    "Computed_At" TIMESTAMPTZ,
    "Stations"    TEXT,                                   -- stations that went into the computed value
    "Notes"       TEXT,
    "Updated_By"  TEXT,
    "Updated_At"  TIMESTAMPTZ      NOT NULL DEFAULT now(),
    PRIMARY KEY ("Sea", "Year")
);

CREATE TABLE IF NOT EXISTS "Annual_Sea_Level_Audit" (
    "Id"         BIGSERIAL PRIMARY KEY,
    "Sea"        TEXT        NOT NULL,
    "Year"       INTEGER     NOT NULL,
    "Action"     TEXT        NOT NULL CHECK ("Action" IN ('set', 'approve', 'recompute', 'delete')),
    "Old_Value"  DOUBLE PRECISION,
    "New_Value"  DOUBLE PRECISION,
    "Old_Status" TEXT,
    "New_Status" TEXT,
    "Note"       TEXT,
    "User_Email" TEXT        NOT NULL,
    "Created_At" TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_annual_sl_audit_sea_year ON "Annual_Sea_Level_Audit" ("Sea", "Year", "Created_At" DESC);

INSERT INTO "Annual_Sea_Level" ("Sea", "Year", "Value_m", "Status", "Source", "Notes") VALUES
    ('mediterranean', 1958, 0.055, 'official', 'mapi_history', NULL),
    ('mediterranean', 1959, 0.039, 'official', 'mapi_history', NULL),
    ('mediterranean', 1960, 0.133, 'official', 'mapi_history', NULL),
    ('mediterranean', 1961, 0.095, 'official', 'mapi_history', NULL),
    ('mediterranean', 1962, 0.092, 'official', 'mapi_history', NULL),
    ('mediterranean', 1963, 0.157, 'official', 'mapi_history', NULL),
    ('mediterranean', 1964, 0.099, 'official', 'mapi_history', NULL),
    ('mediterranean', 1965, 0.121, 'official', 'mapi_history', NULL),
    ('mediterranean', 1966, 0.11, 'official', 'mapi_history', NULL),
    ('mediterranean', 1967, 0.101, 'official', 'mapi_history', NULL),
    ('mediterranean', 1968, 0.076, 'official', 'mapi_history', NULL),
    ('mediterranean', 1969, 0.077, 'official', 'mapi_history', NULL),
    ('mediterranean', 1970, 0.056, 'official', 'mapi_history', NULL),
    ('mediterranean', 1971, 0.041, 'official', 'mapi_history', NULL),
    ('mediterranean', 1972, 0.03, 'official', 'mapi_history', NULL),
    ('mediterranean', 1973, 0.055, 'official', 'mapi_history', NULL),
    ('mediterranean', 1974, 0.058, 'official', 'mapi_history', NULL),
    ('mediterranean', 1975, 0.039, 'official', 'mapi_history', NULL),
    ('mediterranean', 1976, 0.0483, 'official', 'mapi_history', NULL),
    ('mediterranean', 1977, 0.02, 'official', 'mapi_history', NULL),
    ('mediterranean', 1978, 0.1036, 'official', 'mapi_history', NULL),
    ('mediterranean', 1979, 0.1345, 'official', 'mapi_history', NULL),
    ('mediterranean', 1980, 0.1236, 'official', 'mapi_history', NULL),
    ('mediterranean', 1981, 0.0591, 'official', 'mapi_history', NULL),
    ('mediterranean', 1982, 0.0391, 'official', 'mapi_history', NULL),
    ('mediterranean', 1983, 0.0282, 'official', 'mapi_history', NULL),
    ('mediterranean', 1984, 0.0836, 'official', 'mapi_history', NULL),
    ('mediterranean', 1985, 0.03, 'official', 'mapi_history', NULL),
    ('mediterranean', 1986, 0.0291, 'official', 'mapi_history', NULL),
    ('mediterranean', 1987, 0.0436, 'official', 'mapi_history', NULL),
    ('mediterranean', 1988, 0.0282, 'official', 'mapi_history', NULL),
    ('mediterranean', 1989, -0.0255, 'official', 'mapi_history', NULL),
    ('mediterranean', 1990, -0.0155, 'official', 'mapi_history', NULL),
    ('mediterranean', 1991, 0.0155, 'official', 'mapi_history', NULL),
    ('mediterranean', 1992, -0.0073, 'official', 'mapi_history', NULL),
    ('mediterranean', 1993, -0.0055, 'official', 'mapi_history', NULL),
    ('mediterranean', 1994, 0.04, 'official', 'mapi_history', NULL),
    ('mediterranean', 1995, 0.0036, 'official', 'mapi_history', NULL),
    ('mediterranean', 1996, 0.073, 'official', 'mapi_history', NULL),
    ('mediterranean', 1997, 0.0309, 'official', 'mapi_history', NULL),
    ('mediterranean', 1998, 0.082, 'official', 'mapi_history', NULL),
    ('mediterranean', 1999, 0.102, 'official', 'mapi_history', NULL),
    ('mediterranean', 2000, 0.103, 'official', 'mapi_history', NULL),
    ('mediterranean', 2001, 0.121, 'official', 'mapi_history', NULL),
    ('mediterranean', 2002, 0.122, 'official', 'mapi_history', NULL),
    ('mediterranean', 2003, 0.125, 'official', 'mapi_history', NULL),
    ('mediterranean', 2004, 0.107, 'official', 'mapi_history', NULL),
    ('mediterranean', 2005, 0.131, 'official', 'mapi_history', NULL),
    ('mediterranean', 2006, 0.121, 'official', 'mapi_history', NULL),
    ('mediterranean', 2007, 0.106, 'official', 'mapi_history', NULL),
    ('mediterranean', 2008, 0.083, 'official', 'mapi_history', NULL),
    ('mediterranean', 2009, 0.106, 'official', 'mapi_history', NULL),
    ('mediterranean', 2010, 0.164, 'official', 'mapi_history', NULL),
    ('mediterranean', 2011, 0.121, 'official', 'mapi_history', NULL),
    ('mediterranean', 2012, 0.133, 'official', 'mapi_history', NULL),
    ('mediterranean', 2013, 0.15, 'official', 'mapi_history', NULL),
    ('mediterranean', 2014, 0.133, 'official', 'mapi_history', NULL),
    ('mediterranean', 2015, 0.103, 'official', 'mapi_history', NULL),
    ('mediterranean', 2016, 0.109, 'official', 'mapi_history', NULL),
    ('mediterranean', 2017, 0.078, 'official', 'mapi_history', NULL),
    ('mediterranean', 2018, 0.134, 'official', 'mapi_history', NULL),
    ('mediterranean', 2019, 0.13, 'official', 'mapi_history', NULL),
    ('mediterranean', 2020, 0.15, 'official', 'mapi_history', NULL),
    ('mediterranean', 2021, 0.148, 'official', 'mapi_history', NULL),
    ('mediterranean', 2022, 0.134, 'official', 'mapi_history', NULL),
    ('mediterranean', 2023, 0.158, 'official', 'mapi_history', NULL),
    ('mediterranean', 2024, 0.183, 'official', 'mapi_history', NULL),
    ('mediterranean', 2025, 0.15, 'official', 'mapi_history', NULL),
    ('red_sea', 1965, 0.185, 'official', 'mapi_history', NULL),
    ('red_sea', 1966, 0.238, 'official', 'mapi_history', NULL),
    ('red_sea', 1967, 0.132, 'official', 'mapi_history', NULL),
    ('red_sea', 1968, 0.148, 'official', 'mapi_history', NULL),
    ('red_sea', 1969, 0.322, 'official', 'mapi_history', NULL),
    ('red_sea', 1970, 0.177, 'official', 'mapi_history', NULL),
    ('red_sea', 1975, 0.194, 'official', 'mapi_history', NULL),
    ('red_sea', 1976, 0.226, 'official', 'mapi_history', NULL),
    ('red_sea', 1977, 0.23, 'official', 'mapi_history', NULL),
    ('red_sea', 1978, 0.208, 'official', 'mapi_history', NULL),
    ('red_sea', 1979, 0.267, 'official', 'mapi_history', NULL),
    ('red_sea', 1980, 0.24, 'official', 'mapi_history', NULL),
    ('red_sea', 1981, 0.241, 'official', 'mapi_history', NULL),
    ('red_sea', 1982, 0.225, 'official', 'mapi_history', NULL),
    ('red_sea', 1983, 0.21, 'official', 'mapi_history', NULL),
    ('red_sea', 1984, 0.247, 'official', 'mapi_history', NULL),
    ('red_sea', 1985, 0.193, 'official', 'mapi_history', NULL),
    ('red_sea', 1986, 0.22, 'official', 'mapi_history', NULL),
    ('red_sea', 1987, 0.276, 'official', 'mapi_history', NULL),
    ('red_sea', 1988, 0.331, 'official', 'mapi_history', NULL),
    ('red_sea', 1989, 0.263, 'official', 'mapi_history', NULL),
    ('red_sea', 1990, 0.253, 'official', 'mapi_history', NULL),
    ('red_sea', 1991, 0.256, 'official', 'mapi_history', NULL),
    ('red_sea', 1992, 0.281, 'official', 'mapi_history', NULL),
    ('red_sea', 1993, 0.319, 'official', 'mapi_history', NULL),
    ('red_sea', 1994, 0.31, 'official', 'mapi_history', NULL),
    ('red_sea', 1995, 0.3, 'official', 'mapi_history', NULL),
    ('red_sea', 1996, 0.333, 'official', 'mapi_history', NULL),
    ('red_sea', 1997, 0.32, 'official', 'mapi_history', NULL),
    ('red_sea', 1998, 0.288, 'official', 'mapi_history', NULL),
    ('red_sea', 1999, 0.278, 'official', 'mapi_history', NULL),
    ('red_sea', 2000, 0.238, 'official', 'mapi_history', NULL),
    ('red_sea', 2001, 0.258, 'official', 'mapi_history', NULL),
    ('red_sea', 2002, 0.286, 'official', 'mapi_history', NULL),
    ('red_sea', 2003, 0.283, 'official', 'mapi_history', NULL),
    ('red_sea', 2005, 0.28, 'official', 'mapi_history', NULL),
    ('red_sea', 2006, 0.31, 'official', 'mapi_history', NULL),
    ('red_sea', 2007, 0.253, 'official', 'mapi_history', NULL),
    ('red_sea', 2008, 0.311, 'official', 'mapi_history', NULL),
    ('red_sea', 2009, 0.32, 'official', 'mapi_history', NULL),
    ('red_sea', 2010, 0.38, 'official', 'mapi_history', NULL),
    ('red_sea', 2011, 0.291, 'official', 'mapi_history', NULL),
    ('red_sea', 2012, 0.302, 'official', 'mapi_history', NULL),
    ('red_sea', 2013, 0.304, 'official', 'mapi_history', NULL),
    ('red_sea', 2014, 0.332, 'official', 'mapi_history', NULL),
    ('red_sea', 2015, 0.331, 'official', 'mapi_history', NULL),
    ('red_sea', 2016, 0.348, 'official', 'mapi_history', NULL),
    ('red_sea', 2017, 0.281, 'official', 'mapi_history', NULL),
    ('red_sea', 2018, 0.316, 'official', 'mapi_history', NULL),
    ('red_sea', 2019, 0.325, 'official', 'mapi_history', NULL),
    ('red_sea', 2020, 0.333, 'official', 'mapi_history', NULL),
    ('red_sea', 2021, 0.316, 'official', 'mapi_history', NULL),
    ('psmsl_rlr_reference', 1958, 6.983, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1959, 6.986, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1960, 7.028, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1961, 7.039, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1962, 7.029, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1963, 7.067, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1964, 6.981, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1965, 7.01, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1966, 7.017, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1967, 7.009, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1968, 7.02, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1969, 7.024, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1970, 7.033, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1971, 6.999, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1972, 6.977, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1973, 6.984, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1974, 7.0, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1975, 6.986, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1976, 7.031, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1977, 7.034, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1978, 7.053, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1979, 7.057, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1980, 7.049, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1981, 7.035, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1982, 7.007, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1983, 7.054, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1984, 7.05, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1985, 7.054, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1986, 7.028, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1987, 7.144, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1988, 7.026, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1989, 7.026, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1990, 7.053, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1991, 7.019, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1992, NULL, 'reference', 'psmsl_rlr_annual', 'missing in source (-99999)'),
    ('psmsl_rlr_reference', 1993, 6.991, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1994, 7.054, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1995, NULL, 'reference', 'psmsl_rlr_annual', 'missing in source (-99999)'),
    ('psmsl_rlr_reference', 1996, 7.1, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1997, 7.056, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1998, 7.08, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 1999, 7.058, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2000, 7.074, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2001, 7.069, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2002, 7.096, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2003, 7.087, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2004, 7.086, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2005, 7.06, 'reference', 'psmsl_rlr_annual', NULL),
    ('psmsl_rlr_reference', 2006, 7.105, 'reference', 'psmsl_rlr_annual', 'PSMSL flag for attention = Y')
ON CONFLICT ("Sea", "Year") DO NOTHING;

-- Roles (004): the API reads; only the calibration writer (admin routes under /api/calibration/*) writes.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sealevel_reader') THEN
        GRANT SELECT ON "Annual_Sea_Level", "Annual_Sea_Level_Audit" TO sealevel_reader, sealevel_calibrator, sealevel_sync;
        GRANT INSERT, UPDATE, DELETE ON "Annual_Sea_Level", "Annual_Sea_Level_Audit" TO sealevel_calibrator;
        GRANT USAGE ON SEQUENCE "Annual_Sea_Level_Audit_Id_seq" TO sealevel_calibrator;
        REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON "Annual_Sea_Level", "Annual_Sea_Level_Audit" FROM sealevel_reader;
    END IF;
END $$;

-- On-prem server (FUJITSU) roles: "SeaLevel" = the dashboard's own login (reads + admin edits from the tab),
-- sealevel and sl_aws_sync = read-only logins. Each grant only runs if that role exists on this server.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'SeaLevel') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON "Annual_Sea_Level", "Annual_Sea_Level_Audit" TO "SeaLevel";
        GRANT USAGE, SELECT ON SEQUENCE "Annual_Sea_Level_Audit_Id_seq" TO "SeaLevel";
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sealevel') THEN
        GRANT SELECT ON "Annual_Sea_Level" TO sealevel;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sl_aws_sync') THEN
        GRANT SELECT ON "Annual_Sea_Level" TO sl_aws_sync;
    END IF;
END $$;
