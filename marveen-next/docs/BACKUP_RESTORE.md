# Backup and restore

The staging coordinator persists SQLite audit records in the configured data directory. Export a consistent live SQLite copy with the SQLite backup API. Copying the main database file while the service is running can omit WAL records. Back up the reviewed registry and secret material under their respective access controls.

To verify a restore, start a separate staging instance with the restored database. Check that the SQLite integrity check returns `ok` and that an auditor in the restored tenant can retrieve its expected records. Restore automation and recovery-time acceptance tests are still open.
