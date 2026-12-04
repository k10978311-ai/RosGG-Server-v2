# File migration map

The V4 map, including what was kept, moved, and not deleted, is [`../../docs/FILE_MIGRATION_MAP.md`](../../docs/FILE_MIGRATION_MAP.md).

Architecture, gameplay, QA, and the two performance samples are in `RoS_Server/docs/`:

- `ARCHITECTURE_V4.md`
- `GAMEPLAY_VALIDATION.md`
- `QA_REGRESSION_REPORT.md`
- `PERFORMANCE_REPORT.md`
- `FPS_ANALYSIS.md`
- `REMOVED_FILES.md`
- `NEW_FILES.md`
- `UPDATED_FILES.md`

`server/` is still the import root. `MatchSession` still loads `battle/modules/*.py`. Those files execute the package sources listed in the parent map.
