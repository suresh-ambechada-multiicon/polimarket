# Next session

State as of 21 Aug 2026. `sources-research.md` has source findings;
`dwarkapolitics.md` is the spec.

## Where the data stands

```
uv run polimarket status
uv run polimarket profile "Pabubha Virambha"
uv run polimarket accuracy --caveats
```

~3,400 facts · 1,721 persons · 1,622 elected gram-panchayat members ·
240 gram panchayats · 128 affidavits · 6,452 documents catalogued

**71 VERIFIED facts, 69 PUBLISHABLE** (was 0 for the whole project until the
cross-verification pass).

## THE VERIFICATION PATTERN THAT WORKS -- reuse it

`v_publishable_fact` requires `status='VERIFIED'` **and** `redistributable=1`.
That second condition is why the project had zero publishable facts for so long:
everything came from MyNeta, which carries no redistribution licence, so no
amount of verification could ever publish it.

The pattern that works pairs a **redistributable statutory source** with an
**independent mirror**:

| Source | Role | Licence |
|---|---|---|
| `ceo_gujarat` (Form 20) | statutory primary — the RO's own count | redistributable |
| `myneta` (ADR) | independent mirror of the ECI affidavit | NOT redistributable |

`uv run polimarket cross-verify` confirms a CEO vote fact when MyNeta
independently records the same person as a candidate in that election. 69 of 69
confirmed. **Apply this shape to every new source: cite the redistributable one,
corroborate with the other.**

It also runs a standing turnout guard — a Form 20 total above 90% or below 20%
of the electorate means the parse swallowed an aggregate column. That caught a
152% "turnout" before it reached anything publishable. `election.electors` must
be populated or the guard silently passes.

## THE PROPER SOURCE -- mapped and verified, not yet built

`affidavit.eci.gov.in` -- the Election Commission's OWN affidavit repository.
Not a mirror. `robots.txt` is `Disallow:` (everything permitted). Laravel app,
POST + CSRF, no login. Statutory AND redistributable, so facts cited to it can
be PUBLISHED -- which MyNeta facts never can.

Yields candidate name, **party**, **nomination status**
(Accepted/Rejected/Withdrawn -- data we hold none of), and the affidavit PDF.

**Complete working recipe, verified 21 Aug 2026:**

```
GET  https://affidavit.eci.gov.in/           -> csrf token from
                                                <meta name="csrf-token" content="...">
                                                (keep the cookie jar)
```

`electionType` is a packed key. `18-AC-GENERAL-3-31` splits on "-" as:

| index | value | param name |
|---|---|---|
| 0 | 18 | `electionId` |
| 1 | AC | `constType` |
| 2 | GENERAL | `ElectType` |
| 4 | 31 | `dbId` |

Election types we need (32 available, 2019 onward):
- `18-AC-GENERAL-3-31` — Gujarat Assembly Oct-Dec 2022
- `24-PC-GENERAL-1-46` — Lok Sabha 2024
- `1-PC-GENERAL-1-1` — Lok Sabha 2019

Chain (all POST, all take `_token` plus the four unpacked params):
```
getElectionState                        -> S06 = Gujarat
getElectionPhase   + st_code=S06        -> Gujarat 2022 has phases "2" and "3"
allConstListPhs    + st_code, phaseid   -> phase "2": Khambhalia=81, Dwarka=82
CandidateCustomFilter                   -> the candidate list
     _token, electionType, election, states=S06, phase=2, constId=82
```

Verified response for 82-Dwarka 2022: "List of Candidates — Parmani Kishankumar
Himantlal, Party: Garvi Gujarat Party, Status: Accepted, Constituency: Dwarka".

**To finish it:** the affidavit PDF links are not plain hrefs — they sit behind
an `increaseDownloadCount` POST (`nomid`, `candidateid`, `db_name`, `electionId`,
`consType`) which then redirects to `/affidavit-pdf-download/{pdfUrl}`. Read
those hidden field values out of the results page.

**Why this matters more than anything else queued:** it replaces MyNeta as the
CITED source for every financial fact. 1,200+ affidavit facts are currently
unpublishable purely because ADR carries no redistribution licence.

## THE LATEST-DATA ROUTE -- verified, not yet built

`https://sec.gujarat.gov.in/images/pdf/khambhariya-np-doc.pdf`

**Gujarat Government Gazette, Extraordinary, Part IV-C, No. 372, 28 April 2026.**
Verified: 5 pages, 10,717 chars, 7,505 Gujarati Unicode codepoints — genuinely
text-based, **no OCR needed**. Extract with `pdftotext -layout`.

Columns: ward · seat reservation · **winner name** · address · **party**.
57 numbered seat rows = Khambhaliya + Raval nagarpalikas.

This is the only route found to *current* local data **with party affiliation**.

Two things to handle when building it:
1. **The `KrishnaUni` ToUnicode map is partially wrong.** Systematic single-glyph
   substitutions: `જ→િ`, so `ભારતીય જનતા પાર્ટી` (BJP) reads
   `ભારતીય િનતા પાટી`. A naive count found 21 INC but only 3 BJP — the rest are
   hiding behind mangled variants. Build a remap table from ~20 known words
   before trusting any name or party string.
2. **Rows wrap across lines** and carry a **residential address** column. §7
   requires redacting the address — store ward/town only.

Index pages: `result-nagarpalika-2026.htm`,
`result-taluka-district-panchayat-2026.htm`.

**Gap:** only Khambhaliya and Raval polled in the 2026 cycle. Dwarka, Bhanvad,
Salaya and Okha are on a different rotation, year unidentified.

## Still blocked

- **22 district panchayat + ~90 taluka panchayat seats.**
  `devbhumi-dwarka-tpdp-2026-re.pdf` is pure raster — `pdffonts` returns nothing,
  every page a 300dpi JPEG + CCITT stencil. Gujarati OCR (`tesseract-data-guj`,
  a system install) is the only path. 18 pages, bounded job.
- **eGramSwaraj is the previous term, not 2026.** The `year` parameter is inert —
  identical figures for 2021-2022 and 2026-2027. Rolling register, cohort
  unverified. 1,622 members loaded at confidence 0.55.
- **No party affiliation for gram panchayats** at all. GP polls in Gujarat are
  formally non-party — a property of the source, not a gap to close.
- **Publishable affidavit facts need the ECI PDFs.** `affidavit.eci.gov.in` is
  statutory and redistributable; MyNeta is not. Until those are fetched, no
  financial fact can be published however well verified.

## Known defects, ranked

1. **Form 20 name/column alignment.** Fixed by reading names from the rotated
   table CELLS (alignment guaranteed) instead of pairing text-layer names by
   order — the old way gave Manek's 69,451 votes to another candidate. Two files
   (`Form20_2014/AC081`, `AC082`) still have no LS-2014 election row to attach to.
2. **`declared_asset.category` holds a rupee string on some rows** — the column
   shift fixed for summaries was never applied to line items. Visible in
   `polimarket profile` under LARGEST DECLARED ASSETS.
3. **2017 missing from Manek's contested list** despite the term-7 holding —
   his 2017 candidature sits under an unmerged identity. Run `resolve`.
4. **Roster facts are opaque blobs.** 328 `roster_entry` rows store a whole
   Gujarati line at confidence 0.5; name and jurisdiction are never split.

## Guards that earned their place

- `add_alias` refuses an alias that is another live person's canonical name.
  Without it the 82-Dwarka MLA became an alias of the 12-Jamnagar MP, so a male
  MLA's name surfaced on a female MP's profile. 4 contaminated rows removed.
- `verify_fact` refuses `SECOND_SOURCE` without a registered corroborating
  source.
- `fact` is append-only; corrections supersede and the wrong value stays visible.
- `profile` ranks name search by depth of record — ranking by shortest name
  returned a sarpanch instead of the eight-term MLA.

## Decisions made (do not re-litigate)

- Electoral rolls (`erms.gujarat.gov.in`): **excluded**. ~600k private
  individuals, DPDP exposure, no product value.
- SHRUG: CC BY-NC-SA — non-commercial, blocked for a paid product.
- IndiaVotes: robots.txt blocks AI crawlers by name — ask permission.
- `cdn.s3waas.gov.in`: blanket `Disallow: /` — manual download only, 7 documents
  listed in `data/manual/DOWNLOAD.md` including the April 2026 district file.
- MCA: Akamai-blocks everything including its own robots.txt. No licence-clean
  person→company dataset exists in India.

## Corrections to the spec

- District Panchayat has **22 seats** (SC 1 · ST 1 · SEBC 2 · General 18), not
  §3's estimated 28-34. Validated against all 61 district rows of TPDP-May-2018.
- The 6th nagarpalika is **Raval** (LGD 253143, PIN 361325). §11 item closed.
- LGD's OGD resources are **urban bodies only** — no gram panchayats.
