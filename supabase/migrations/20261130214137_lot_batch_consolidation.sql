SET LOCAL search_path TO productionrunner, pg_catalog;
CREATE TABLE IF NOT EXISTS lot_batch_conversions (
 tenant_id INTEGER NOT NULL,ticket_id TEXT PRIMARY KEY,event_id INTEGER NOT NULL,
 UNIQUE(tenant_id,ticket_id),
 FOREIGN KEY(tenant_id,ticket_id,event_id) REFERENCES events(tenant_id,ticket_id,id)
);
CREATE TABLE IF NOT EXISTS lot_batch_sources (
 tenant_id INTEGER NOT NULL,ticket_id TEXT NOT NULL,unit_id TEXT PRIMARY KEY,
 FOREIGN KEY(tenant_id,ticket_id) REFERENCES lot_batch_conversions(tenant_id,ticket_id),
 FOREIGN KEY(tenant_id,ticket_id,unit_id) REFERENCES serial_units(tenant_id,ticket_id,id)
);
CREATE INDEX IF NOT EXISTS lot_batch_sources_ticket ON lot_batch_sources(tenant_id,ticket_id);
CREATE TABLE IF NOT EXISTS lot_batch_carried_operations (
 tenant_id INTEGER NOT NULL,ticket_id TEXT NOT NULL,operation_id INTEGER PRIMARY KEY,
 FOREIGN KEY(tenant_id,ticket_id) REFERENCES lot_batch_conversions(tenant_id,ticket_id),
 FOREIGN KEY(tenant_id,ticket_id,operation_id) REFERENCES operations(tenant_id,ticket_id,id)
);
CREATE VIEW active_serial_units WITH (security_invoker=true) AS SELECT s.* FROM serial_units s WHERE NOT EXISTS(SELECT 1 FROM lot_batch_sources b WHERE b.tenant_id=s.tenant_id AND b.unit_id=s.id);
REVOKE ALL ON lot_batch_conversions FROM PUBLIC,productionrunner_runtime;
GRANT SELECT,INSERT ON lot_batch_conversions TO productionrunner_runtime;
CREATE TRIGGER lot_batch_conversions_immutable BEFORE UPDATE OR DELETE ON lot_batch_conversions FOR EACH ROW EXECUTE FUNCTION lot_check_immutable_fn();
REVOKE ALL ON lot_batch_sources FROM PUBLIC,productionrunner_runtime;
GRANT SELECT,INSERT ON lot_batch_sources TO productionrunner_runtime;
CREATE TRIGGER lot_batch_sources_immutable BEFORE UPDATE OR DELETE ON lot_batch_sources FOR EACH ROW EXECUTE FUNCTION lot_check_immutable_fn();
REVOKE ALL ON lot_batch_carried_operations FROM PUBLIC,productionrunner_runtime;
GRANT SELECT,INSERT ON lot_batch_carried_operations TO productionrunner_runtime;
CREATE TRIGGER lot_batch_carried_operations_immutable BEFORE UPDATE OR DELETE ON lot_batch_carried_operations FOR EACH ROW EXECUTE FUNCTION lot_check_immutable_fn();
REVOKE ALL ON active_serial_units FROM PUBLIC;
GRANT SELECT ON active_serial_units TO productionrunner_runtime;
