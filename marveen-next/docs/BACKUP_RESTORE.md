# Backup and restore

The staging coordinator persists SQLite audit records in the configured data directory. Export a consistent live SQLite copy with the SQLite backup API. Copying the main database file while the service is running can omit WAL records. Back up the reviewed registry and secret material under their respective access controls.

To verify a restore, start a separate staging instance with the restored database. Check that the SQLite integrity check returns `ok` and that an auditor in the restored tenant can retrieve its expected records. The staging restore remains a manual operation. Recovery-time acceptance tests are open.

Create and validate a snapshot:

```sh
python3 deployment/backup-audit.py .runtime/data/audit.sqlite /path/to/new-audit-backup.sqlite
```

The command opens the source read-only and refuses to replace an existing backup.
The automated restore check verifies committed WAL records on the snapshot.
