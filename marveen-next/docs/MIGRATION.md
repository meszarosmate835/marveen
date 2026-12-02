# Migration

Use the [feature parity matrix](FEATURE_PARITY_MATRIX.md) as the mapping ledger. The original Marveen database and files remain the authoritative source until each importer is accepted. Read a snapshot during migration and retain original IDs in the target mapping. Use a separate target store during each dry run and reconcile import counts before activation.

The first milestone creates new Hermes profiles. Legacy identity, memory, sessions, boards, schedules, approval history and integration import tooling remain open. Session import should initially preserve legacy transcripts as searchable historical data if native session round-tripping cannot be verified.
