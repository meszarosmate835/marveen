# Migration

Use the [feature parity matrix](FEATURE_PARITY_MATRIX.md) as the mapping ledger. The original Marveen database and files remain the authoritative source until each importer is accepted. Read a snapshot during migration and retain original IDs in the target mapping. Use a separate target store during each dry run and reconcile import counts before activation.

The first milestone creates new Hermes profiles. The archive below preserves selected SQLite records. Translation into native Hermes identities, memory, Kanban, schedules and integrations remains open. Session import should initially preserve legacy transcripts as searchable historical data if native session round-tripping cannot be verified.

## Archive legacy SQLite records

Create a clean consistent SQLite snapshot before running the archive tool. The input snapshot must contain no journal sidecars. Keep the staging archive in an operator-only directory because rows can contain business information, messages and legacy approval parameters.

```sh
python3 migration/archive.py import legacy-snapshot.sqlite history.sqlite \
  --source-id site_a --table sessions --table conversation_log --table kanban_cards --dry-run
python3 migration/archive.py import legacy-snapshot.sqlite history.sqlite \
  --source-id site_a --table sessions --table conversation_log --table kanban_cards
python3 migration/archive.py search history.sqlite --source-id site_a "search phrase"
python3 migration/archive.py rollback history.sqlite 1
```

Use the same source ID for later snapshots of the same installation. Imports preserve unique versions by source, table, original key and full content. The report lists omitted tables and duplicate counts. Rollback applies to the most recent committed batch. Archive records are historical evidence. They are never used as active schedules, approvals, credentials or runtime sessions.
