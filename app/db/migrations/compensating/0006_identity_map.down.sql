-- Compensating rollback for 0006_identity_map.sql.
-- Export identity_map and verify counts before running this file.
-- Dropping the table deletes the external subject to application owner
-- to Neon identifier binding, so direct user-role reads must stay
-- closed after rollback until the map is restored and recounted.
BEGIN;

DROP TABLE IF EXISTS identity_map;

COMMIT;
