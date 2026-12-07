# Traceability

Every requirement names a proving test, or is marked unverified. Every test
names the requirement it proves. Test IDs match `docs/testing/cases.md`.

## REQ → module → T

| REQ | Module | Test(s) | Verified |
| --- | --- | --- | --- |
| `REQ-ICON-001` | `MOD-1002` | `T-ICON-001`, `T-ICON-018` | passing |
| `REQ-ICON-002` | `MOD-1002` | `T-ICON-002`, `T-ICON-018b` | passing |
| `REQ-ICON-003` | `MOD-1002` | `T-ICON-001` (reload clause) | passing |
| `REQ-ICON-004` | `MOD-1002` | `T-ICON-005` (first load wins) | passing |
| `REQ-ICON-005` | `MOD-1002` | `T-ICON-011` | passing |
| `REQ-ICON-014` | `MOD-1002` | `T-ICON-011`, `T-ICON-012`, `T-ICON-012b` | passing |
| `REQ-ICON-015` | `MOD-1002` | `T-ICON-013` | passing |
| `REQ-ICON-016` | `MOD-1002` + `apps.js` save path | `T-ICON-015` (clear); generation guard | *partly unverified* |
| `REQ-ICON-017` | `MOD-1002` | `T-ICON-014` | passing |
| `REQ-ICON-018` | `MOD-1002` | `T-ICON-016` | passing |
| `REQ-ICON-023` | `frontend/sw.js` | `T-ICON-023` (static) | passing, static only |
| `REQ-ICON-024` | `MOD-1002` | `T-ICON-004` (`/api/favicon` absent from resources) | passing |
| `REQ-ICON-025` | `MOD-1002` (`iconCandidatesFor`) + `_probe_urls` | `T-ICON-004`, `T-ICON-005`, `T-ICON-025b`..`T-ICON-025d` | passing |
| `REQ-ICON-026` | `MOD-1002` | `T-ICON-011`, `T-ICON-030` | passing |
| `REQ-ICON-027` | route `apps.py` | `T-ICON-027` | passing |
| `REQ-ICON-028` | `MOD-1002` (`setIcon`) | `T-ICON-019` | passing |
| `REQ-ICON-029` | `MOD-1002` (`probeUrl`, `lookupApp`) | `T-ICON-029` | passing |
| `REQ-ICON-031` | `MOD-1002` (`waitLoad`) | `T-ICON-031` | passing |
| `REQ-ICON-032` | `MOD-1002` (`discoverIconUrls`) | `T-ICON-032` | passing |
| `REQ-ICON-006`..`013`, `019`..`022` | — | none | retired (`ADR-0002`) |
| `REQ-ICON-N1`..`N4` | — | none | non-requirements |

## T → REQ

| Test | REQ |
| --- | --- |
| `T-ICON-001` | `REQ-ICON-001`, `-003` |
| `T-ICON-002` | `REQ-ICON-002` |
| `T-ICON-004` | `REQ-ICON-024`, `-025` |
| `T-ICON-005` | `REQ-ICON-004`, `-025` |
| `T-ICON-025b` | `REQ-ICON-025` |
| `T-ICON-025d` | `REQ-ICON-025` (conventional paths) |
| `T-ICON-025c` | `REQ-ICON-025` (`probe_urls`) |
| `T-ICON-011` | `REQ-ICON-005`, `-014`, `-026` |
| `T-ICON-012` | `REQ-ICON-014` |
| `T-ICON-012b` | `REQ-ICON-014` (backoff) |
| `T-ICON-013` | `REQ-ICON-015` |
| `T-ICON-014` | `REQ-ICON-017` |
| `T-ICON-015` | `REQ-ICON-016` |
| `T-ICON-016` | `REQ-ICON-018` |
| `T-ICON-018` | `REQ-ICON-001` |
| `T-ICON-018b` | `REQ-ICON-002` |
| `T-ICON-019` | `REQ-ICON-028` |
| `T-ICON-029` | `REQ-ICON-029` |
| `T-ICON-030` | `REQ-ICON-026` |
| `T-ICON-031` | `REQ-ICON-031` |
| `T-ICON-032` | `REQ-ICON-032` |
| `T-ICON-023` | `REQ-ICON-023` |
| `T-ICON-027` | `REQ-ICON-027` |

## Unverified

- `REQ-ICON-016`'s in-flight clause (the generation guard). The clear is tested;
  the race is not (see `testing/cases.md`).
- `REQ-ICON-023` is proven by reading the served `sw.js`, not by driving a
  service-worker activation.
- Contract clauses declared unverified in `MOD-1002`: the memory profile,
  localStorage quota exhaustion, and "at most one icon node per card" (true by
  construction: one insertion primitive).
