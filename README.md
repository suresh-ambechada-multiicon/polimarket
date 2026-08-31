# polimarket

Source-backed political intelligence graph. Phase 1 scope: **Devbhumi Dwarka
district, Gujarat** (`dwarkapolitics.md` is the collection spec this implements).

SQLite storage layer, snapshot-first collectors, append-only fact history.

## Quick start

```bash
uv sync
cp .env.example .env          # then set OPEN_DATA_API_KEY
# also set a descriptive POLIMARKET_USER_AGENT with a project contact
uv run polimarket init-db     # schema + source register + verified baseline
uv run polimarket status
```

## Commands

| Command | Purpose |
|---|---|
| `polimarket init-db [--no-seed]` | Create/upgrade schema, register sources, seed the verified baseline |
| `polimarket status` | Row counts, review-queue depth, staleness, publication-gate failures |
| `polimarket sources [--json]` | Source register with licence and redistributability flags |
| `polimarket serve [--host 127.0.0.1] [--port 8000]` | Start the read-only local HTML data browser |
| `polimarket ogd-sync [--page-size N] [--max-pages N] [--start-offset N]` | Sync the data.gov.in resource catalogue locally |
| `polimarket ogd-search QUERY [--raw]` | Full-text search the synced catalogue |
| `polimarket collect-ogd-raw [--curated-priority\|--district-named] [--max-resources N] [--max-records N] [--cursor TOKEN]` | Snapshot bounded raw OGD pages; use curated identifiers first, then direct district-named resources or resumable generic filtering |
| `polimarket collect-official-raw [--limit N] [--category NAME]` | Fetch the allowlisted district Panchayat, Gujarat SEC, and CAG raw-document manifest |
| `polimarket collect-local-finance-raw [--limit N] [--source NAME] [--year YYYY-YYYY]` | Capture district/block aggregate eGramSwaraj and AuditOnline reports; excludes voucher/person detail |
| `polimarket collect-legislative-raw [--limit N]` | Snapshot six PRS CC-BY pages and register Sansad/eParl/NeVA research links without mirroring them |
| `polimarket collect-works-raw [--source all\|mplads\|mgnrega\|gem]` | Capture bounded public works/procurement results; CPPP/nProcure blocks are recorded explicitly |
| `polimarket collect-party-organization` | Snapshot curated district party evidence and load corroborated officeholders, starting with Mayur Gadhvi |
| `polimarket collect-myneta --adr-permission-record REF ...` | Run the ADR/MyNeta collector only when written automation consent has been recorded |
| `polimarket review [--limit N]` | List open review-queue items |
| `polimarket verify FACT_ID OUTCOME` | Record a human verification (`CONFIRMED`/`CORRECTED`/`REJECTED`/`UNRESOLVED`) |

## Layout

```
src/polimarket/
├── config.py            settings from .env (frozen dataclass)
├── db/
│   ├── schema.sql        tables, provenance/accuracy views, and append-only triggers
│   ├── __init__.py       connect / init_db / _migrate / transaction
│   └── repo.py           every write path; provenance is a required argument
├── redaction.py         §7 identifier stripping, applied before the DB write
├── fetch.py             HTTP -> source_snapshot -> parse (never the other order)
├── sources.py           source register + conservative reuse boundary (§4)
├── collectors/          OGD, official documents, local finance, legislative,
│                        works/procurement, and structured parsers
└── seed/dwarka.py       research-verified district baseline (§1, §2)
```

## The four rules, and where they are enforced

| Rule | Enforcement |
|---|---|
| **No source = no fact** | `fact.source_id NOT NULL`; `repo.add_fact` takes `source_slug` positionally-required |
| **Old source ≠ current fact** | `observed_at`, `valid_from/to`, `is_current`, `v_stale_fact` against `source.stale_after_days` |
| **Never overwrite** | `trg_fact_no_value_update` and `trg_fact_no_delete` raise on UPDATE/DELETE; changed values insert a superseding row and queue a review |
| **Declared ≠ verified** | `declared_*` tables are separate from `fact.status='VERIFIED'`; `verify_fact` is the only path to that status |

`v_publishable_fact` is the publication gate: `VERIFIED` + `last_verified_at`
present + not redacted + a redistributable source. `v_publishable_officeholder`
applies the same evidence and rights gate to current roles.

### Redaction

`redaction.py` strips PAN, Aadhaar, bank/deposit numbers, IFSC, vehicle
registrations, addresses, PIN codes, phone and email — at ingestion, before the
database write, with every hit recorded in `redaction_log`. The bare digit-run
rule starts at 11 digits on purpose: a 9–10 digit run is far more often a rupee
value, and silently masking asset figures would destroy the financial data the
project exists to serve.

### Snapshots

Every byte that a fact derives from is content-addressed into `data/blobs/` and
recorded in `source_snapshot`. Identical bytes on refetch return the existing
snapshot, which is how "unchanged" is distinguished from "never fetched".
Discovery traffic (OGD catalogue index pages) passes `snapshot=False` — it is an
index, not evidence, and blobbing it would cost ~450 MB.

## Known source constraints

- **Local body elections are Gujarat SEC, not ECI.** `election.authority` records which.
- **No OGD resource search API.** `/lists` is paged into `ogd_resource` and searched locally; server-side `filters[]` on that endpoint times out.
- **Public access is not an open licence.** ECI, Sansad, NeVA, eGramSwaraj, MPLADS, CPPP, nProcure, and GeM raw material is private/research-only or permission-bound; public export must respect `source.redistributable=0`.
- **ADR/MyNeta forbids systematic automated collection without written consent.** Its CLI commands fail closed unless a permission record is supplied.
- **NeVA has no pre-Sept-2023 data.** MPLADS has none before FY2023-24.
- **Gram panchayats ≠ villages.** Older baselines say 239–240 GPs and 248–249 villages, while the current raw OGD pulls returned 244 sanitation rows and 303 LGD village rows. Preserve and reconcile those versions; do not coerce them into one count.
- **eGramSwaraj fill rate is unmeasured.** Measure per district before publishing anything from it.

## Tests

```bash
uv run pytest -q
```

The suite asserts invariants against a real SQLite file: append-only
enforcement, supersession, redaction-before-write, the publication gate,
content-addressed snapshots, bounded/resumable raw acquisition, credential-safe
provenance, current-role corroboration, and the eight-term/three-party career case.

## Local data browser

```bash
uv run polimarket serve
```

Open <http://127.0.0.1:8000>. The browser reads SQLite in read-only mode and
opens on a political-structure view of current party offices, elected
representatives, freshness, and evidence. The remaining views show source
rights, acquisition progress, people, elections, facts, and review items. It
exposes metadata and original source links only; stored raw blobs are not served.
