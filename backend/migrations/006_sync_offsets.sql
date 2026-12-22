-- =============================================================================
-- 006 — During the move to AWS the corrections are made on the on-prem server; the reverse-API pull
-- (lambdas/pull_onprem, {"offsets": true}) mirrors Calibration_Offsets into Aurora every hour.
-- The sync role may therefore replace that one table. Idempotent.
-- =============================================================================
GRANT INSERT, DELETE ON "Calibration_Offsets" TO sealevel_sync;
