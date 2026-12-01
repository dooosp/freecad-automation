# Move a local Vision registry

Pause writes to the old Vision installation, including case imports, exports and E1 runs. Run the migration from the FreeCAD repository. The source is the old `MVS_DATA_DIR` containing `cases.sqlite3`, `blobs/` and `exports/`. Choose a fresh directory for each installation.

```sh
uv run --directory packages/vision-inspection --locked mvs-migrate-data \
  /absolute/path/to/old/data \
  "$PWD/packages/vision-inspection/private-data/recovered-inspections"
```

The command prints JSON with row counts for every table, the logical database digest, the copied-file inventory digest, verified references and exports, and the number of unreferenced blob files retained. IDs, revisions, human decisions and original ZIP bytes carry over. Extra files and directories under the source, including E1 results, also carry over. Files stored outside the source data directory require a separate copy.

The published v0.1.0 demo can receive additional reviews after migration. Its three original image records retain their historical PNG encoding. A new ZIP includes the appended decisions and can be verified and imported into a fresh registry.

The command copies regular files to private staging, rebuilds SQLite's transient WAL index there and uses SQLite's backup API to include committed WAL transactions. It compares all schema and row contents, checks relational integrity, checks the stored document and file digests, verifies image pixels and runs the evidence verifier on each ZIP in `exports/`. The complete copy is published atomically. An existing destination, changing source, unresolved rollback journal, ambiguous WAL, symlink, missing reference, or unverifiable archive stops publication. The original stays available for recovery. A nonzero count of unreferenced blobs means those files exist on disk without a corresponding image, analysis or CAD reference.

After reviewing the counts, start Studio against the copy. From the FreeCAD repository root run

```sh
MVS_DATA_DIR="$PWD/packages/vision-inspection/private-data/recovered-inspections" npm run serve
```

For standalone Vision, pass the same absolute directory explicitly.

```sh
uv run --directory packages/vision-inspection --locked mvs-api \
  --data-dir "$PWD/packages/vision-inspection/private-data/recovered-inspections"
```

To return to the package default, stop Studio and restart it with `MVS_DATA_DIR` unset. Keep the recovered directory for any cases or decisions written after the switch. Repeat the migration into another fresh directory to take a later snapshot.
