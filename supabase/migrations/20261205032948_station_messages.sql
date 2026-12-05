ALTER TABLE productionrunner.job_threads ALTER COLUMN ticket_id DROP NOT NULL;
ALTER TABLE productionrunner.job_threads ADD CONSTRAINT job_threads_tenant_identity UNIQUE(tenant_id,id);
ALTER TABLE productionrunner.job_threads ADD CONSTRAINT job_threads_destination CHECK(ticket_id IS NOT NULL OR station_id IS NOT NULL);
ALTER TABLE productionrunner.job_threads ADD CONSTRAINT job_threads_unit_context CHECK(unit_id IS NULL OR ticket_id IS NOT NULL);
ALTER TABLE productionrunner.job_messages ALTER COLUMN ticket_id DROP NOT NULL;
ALTER TABLE productionrunner.job_messages ADD CONSTRAINT job_messages_thread_tenant FOREIGN KEY(tenant_id,thread_id) REFERENCES productionrunner.job_threads(tenant_id,id);
ALTER TABLE productionrunner.job_message_reads ALTER COLUMN ticket_id DROP NOT NULL;
ALTER TABLE productionrunner.job_message_reads ADD CONSTRAINT job_message_reads_thread_tenant FOREIGN KEY(tenant_id,thread_id) REFERENCES productionrunner.job_threads(tenant_id,id);
