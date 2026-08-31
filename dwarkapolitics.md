# Phase 1 Collection Spec — Devbhumi Dwarka

**Version:** 1.0
**Date:** 20 August 2026
**Scope:** Devbhumi Dwarka district, Gujarat
**Status:** Research-verified. Counts marked ✅ are confirmed against official sources.

Companion to `political_intelligence_data_acquisition_blueprint.md` v1.0. Where this
document and the blueprint disagree, this document is newer.

---

## 0. Corrections to the blueprint

| Blueprint says | Reality | Action |
|---|---|---|
| ECI portals as listed | ECINET launched Jan 2026, consolidated 40+ portals | Expect scraper breakage; affidavit URLs still resolve |
| MPLADS at `mplads.gov.in` | Moved to `mplads.mospi.gov.in` (eSAKSHI) from 1 Apr 2023 | Update source; **no granular data before FY2023-24** |
| ECI covers elections | Local body elections are **Gujarat SEC**, not ECI | Add `sec.gujarat.gov.in` as Tier 1 |
| CPPP for tenders | Gujarat state tenders are on **nProcure** | Add `tender.nprocure.com` |
| Gujarat NeVA 95–99% | NeVA live only from **Sept 2023** | No pre-2023 assembly data |
| eGramSwaraj 95–99% | Govt's own assessment: inconsistent data entry across states | Revise to **70–90%, measure per district** |
| RTI as reliable gap-filler | DPDP s.44(3) amended RTI s.8(1)(j), removed public-interest override | Do not budget RTI as a dependable moat |
| "Obtain legal advice before scale" | DPDP Rules notified 14 Nov 2025; compliance due 14 May 2027 | Hard deadline, not a to-do |

**Missing from blueprint entirely:** Gujarat SEC, nProcure, Local Government Directory (LGD),
PRS Legislative Research (CC BY 4.0), IT Rules 2021 Part III, Constitution Article 361A.

---

## 1. Verified district structure ✅

Source: `devbhumidwarka.nic.in/about-district/` and `/village-panchayats/`

```
Devbhumi Dwarka district (est. 15 Aug 2013, from Jamnagar)
├── Population 752,484 (2011 Census)
├── Area 4,051 km²
├── HQ: Jamkhambhaliya
├── 2 Prant (sub-divisions)
│   ├── Khambhalia  → Khambhaliya + Bhanvad talukas
│   └── Dwarka      → Okhamandal + Kalyanpur talukas
├── 4 Talukas
├── 249 Villages  (⚠ panchayat data says 248 — reconcile via LGD)
├── 239 Gram Panchayats
├── 4 Taluka Panchayats (Panchayat Samitis)
├── 1 District Panchayat
└── 6 Nagarpalika
```

### Gram panchayats by taluka ✅

| Taluka | GPs | Villages | PDF list |
|---|---:|---:|---|
| Khambhaliya | 86 | 93 | `GP-Khambhaliya.pdf` |
| Kalyanpur | 62 | — | `GP-Kalyanpur.pdf` |
| Bhanvad | 52 | ~55–82 | `GP-Bhanvad.pdf` |
| Dwarka (Okhamandal) | 39 | — | `GP-Dwarka.pdf` |
| **Total** | **239** | **248–249** | |

> **Schema warning:** villages ≠ gram panchayats. Some GPs cover multiple villages.
> Model `Village` and `GramPanchayat` as separate entities linked via LGD codes.
> Do not assume 1:1.

---

## 2. Verified constituencies and representatives ✅

Source: `devbhumidwarka.nic.in/constituencies/`

| Level | No. | Name | Holder | Party | Since |
|---|---|---|---|---|---|
| PC | 12 | Jamnagar | Poonamben Maadam | BJP | 2024 |
| AC | 81 | Khambhaliya | Mulubhai Bera | BJP | 2022 |
| AC | 82 | Dwarka | Pabubha Manek | BJP | 2022 |

### AC segment mapping ✅

- **81-Khambhaliya** = Khambhaliya Taluka + Bhanvad Taluka (part — all villages except
  Manpar, Jogra, Chokhanda, Bhangol, Bhoria, Kabarka, Shedhakhai, Bodki, Fotdi,
  Dharagar, Krushnagadh, Vanavad, Katkola)
- **82-Dwarka** = Kalyanpur Taluka + Okhamandal Taluka

### Electoral baseline ✅

| Metric | 81-Khambhaliya | 82-Dwarka |
|---|---|---|
| Electors | 302,785 | 292,843–295,284 |
| Polling stations | ~338 (2019) | 307 (2024) |
| 2022 turnout | — | 61.61% |
| 2024 LS turnout | — | 53.36% |

**2022 results:**
- Khambhaliya: Bera (BJP) 77,834 / 41.0% def. Isudan Gadhvi (AAP) 59,089 — margin 18,745
- Dwarka: Pabubha Manek (BJP) def. Mulubhai Kandoriya (INC) — margin 5,327

**2024 LS:** Poonamben Maadam (BJP) won Jamnagar by 238,008 over Jp Maraviya (INC)

### Reference case for schema testing

**Pabubha Virambha Manek** — MLA, Dwarka, continuously since 1990:

```
1990 Independent → 1995 Independent → 1998 Independent
→ 2002 INC → 2007 BJP → 2012 BJP → 2017 BJP → 2022 BJP
```

Eight consecutive terms, three party affiliations. Use this record to validate
`PositionHolding` versioning, party-history tracking, and the never-overwrite rule.

---

## 3. Person volume estimate

| Category | Count | Confidence |
|---|---:|---|
| GP elected members (239 × ~9) | 2,150–2,400 | Estimate |
| Taluka panchayat members (4 × ~22) | 90–100 | Estimate |
| District panchayat members | 28–34 | Estimate |
| Municipal councillors (6 × ~30) | 170–210 | Estimate |
| **Local elected subtotal** | **~2,450–2,750** | |
| AC candidates 2012/17/22 | 55–70 | Estimate |
| PC candidates 2014/19/24 | 25–35 | Estimate |
| Senior officers | 100–130 | Estimate |
| Party functionaries | 120–180 | Estimate |
| **TOTAL PERSONS** | **~2,800–3,200** | |

### Value concentration

> **~90 people carry ~90% of the queryable value.**
> MP + 2 MLAs + ~90 candidates + district officers + party heads hold the affidavit
> financials, legislative records and career histories users would pay for.
>
> The other ~2,700 (gram panchayat members) are 85% of headcount, single-sourced,
> and will sit at `PROBABLE` indefinitely.

---

## 4. Source register

### Tier 1 — build against these

| Source | URL | Access | Licence | Currency |
|---|---|---|---|---|
| OGD API | `api.data.gov.in/resource/{id}` | REST + key | GODL-India, commercial OK | Varies |
| ECI affidavits | `affidavit.eci.gov.in` | URL params | Statutory | 2019→ |
| ECI results | `eci.gov.in/statistical-reports` | PDF/web | Statutory | 1951→ |
| **Gujarat SEC** | `sec.gujarat.gov.in` | Static HTML | Statutory | **Apr 2026** |
| PRS | `prsindia.org/mptrack`, `/mlatrack` | HTML | **CC BY 4.0** | Current |
| LGD | `lgdirectory.gov.in` | Web + OGD API | OGL India | Monthly |
| District site | `devbhumidwarka.nic.in` | Static HTML | Public | Dec 2024 ⚠ |
| District Panchayat | `devbhumidwarkadp.gujarat.gov.in` | Static HTML | Public | Check |
| Sansad | `sansad.in/ls/...` | HTML | Public | Current |
| Gujarat NeVA | `gujarat.neva.gov.in` | HTML | Public | Sept 2023→ |
| nProcure | `tender.nprocure.com` | HTML | Public | Live |
| CPPP | `eprocure.gov.in` | HTML | Public | Live |
| GeM | `bidplus.gem.gov.in/all-bids` | HTML | Public | Live |
| CAG | `cag.gov.in/ag1/gujarat/`, `/ag2/gujarat/` | PDF | Public | On publication |
| eGramSwaraj | `egramswaraj.gov.in/*.do` | Params | Public | Variable |
| Gujarat GRs | `gil.gujarat.gov.in/GovernmentResolutions.aspx` | HTML/PDF | Statutory | Daily |

### OGD API call pattern

```
GET https://api.data.gov.in/resource/{resource_id}
    ?api-key={KEY}
    &format=json
    &offset=0
    &limit=100
    &filters[field]=value
    &fields=col1,col2
    &sort[field]=asc
```

⚠ **No search API for resources.** Sync the metadata catalogue once, store resource IDs
locally, then call by ID. LGD block/panchayat APIs return obsolete data — use the
LGD site directly for those.

### Not available — stop looking

| Source | Status |
|---|---|
| ECI / ECINET | No public API. Closed system, EC officials only. |
| Sansad | No API. Parliament Digital Library has no bulk endpoint. |
| API Setu | Consent-based KYC exchange (DigiLocker, PAN, DL). Nothing political. Approval-gated. |
| NDAP | Download portal, no REST API. |
| CPPP | XML module is publisher-side (inbound), not a consumer API. |
| GeM | No public API. All "GeM APIs" are commercial scrapers. |
| eCourts | Built for single lookups. CAPTCHA. **Do not bypass.** |

---

## 5. Person entity — field spec

### 5.1 Identity

| Field | Source | Confidence |
|---|---|---|
| `canonical_name` | Form 26 / nomination | 98–100% |
| `aliases[]`, `names_in_scripts[]` | Ballot, party sites, manual | 85–95% |
| `father_or_husband_name` | Form 26 | 98–100% |
| `age`, `dob` | Form 26 | 95–99% |
| `gender` | ECI candidate list | 98–100% |
| `photo_url` | Form 26 (affixed photo), Sansad, NeVA | 95% |
| `constituency_id` | Form 26 field 3 | 98–100% |
| `party_at_nomination` | Form 26 field 4 | 98–100% |

### 5.2 Declared education & occupation

| Field | Note |
|---|---|
| `declared_education` | Degree, institution, year. **Self-attested; ECI does not verify.** |
| `declared_occupation` | Free text, messy |

Never store as `verified_education`.

### 5.3 Declared financials — Form 26

Covers **five parties**: self, spouse, HUF, dependent 1/2/3.

| Field group | Contents |
|---|---|
| Income tax | PAN*, last ITR year, total income shown — per party, last 5 years |
| Movable assets | Deposits (serial no*, amount, date, scheme, bank*, branch*), bonds/shares at market value |
| Vehicles | Make, registration number* |
| Immovable | Each land/building/apartment separately, joint-ownership extent |
| Purchase price | Self-acquired immovable property |
| Offshore | Foreign bank deposits, investments, assets and liabilities abroad |
| Liabilities | Dues to public financial institutions and government, by named entity |

`*` = **REDACT AT INGESTION** (see §7)

Coverage: one snapshot per election contested. Time series only for repeat contestants.

### 5.4 Declared criminal record

| Field | Form 26 ref |
|---|---|
| `total_pending_cases` | Field 5 |
| `total_convictions` | Field 6 |
| `charges_framed[]` | FIR no, court, case no, sections (offences ≥2 yrs) |
| `conviction_details[]` | Including appeal filed + status |
| `party_disclosure_declared` | Field 6A |

Safest route to case data — declared by the person, statutory publication, no
identity-matching risk.

### 5.5 Career

| Field | Source | Confidence |
|---|---|---|
| Elections contested | ECI, Lok Dhaba | 95–99% |
| Result, votes, margin | ECI | 98–100% *as declared* |
| Party switches | Derived | 90–95% |
| MP/MLA tenure | Sansad, NeVA, PRS | 95–99% |
| Ministerial portfolios | Gazette, PRS | 92–98% |
| Committee memberships | Sansad, NeVA, PRS | 95–99% |
| Party org posts | Party sites, releases, news | 80–95% |
| Local body office | **Gujarat SEC** | 85–95% |

### 5.6 Cannot obtain

Actual wealth · undeclared/benami assets · caste (never infer from surname) ·
asset changes between elections · non-dependent family · health · private movements ·
internal party standing · undeclared business interests

---

## 6. Fact yield model

### Extraction cascade

| Stage | Yield | Loss driver |
|---|---:|---|
| Document retrieval | 85–95% | Portal gaps, missing uploads |
| Text extraction | 80–92% | Scanned images, Gujarati script, tables |
| Field extraction | 85–93% | Free text, non-standard formats |
| Entity resolution | 80–92% | Name variants, no unique ID |
| Cross-verification | 40–60% | Most facts are single-source |

**Compound: 0.90 × 0.88 × 0.90 × 0.85 ≈ 0.60**

```
Theoretical maximum:    ~36,000 facts
Auto-VERIFIED (60%):    ~21,500
Review queue (29%):     ~10,500
Unobtainable (11%):      ~4,000

After review:           ~28,000–30,000 verified facts
```

### Review load

| Phase | Queue | Person-hours | Person-months |
|---|---:|---:|---:|
| Devbhumi Dwarka | ~10,500 | ~220 | ~1.3 |
| Gujarat (33 districts) | ~350,000 | ~7,000 | ~44 |

At 40–60 facts/hour. **Gujarat = 4 reviewers for a year.** This, not infrastructure,
determines whether the business works.

### Ongoing freshness

~65 facts/month need human review per district. ~2,100/month across Gujarat ≈ 1.5 FTE
just to prevent staleness.

---

## 7. Redaction list — enforce at ingestion

Present in Form 26 and lawfully published. **No product value, real liability.**

```
PAN (self, spouse, HUF, dependents)
Bank account numbers, branch names, deposit serial numbers
Vehicle registration numbers
Residential address        → store constituency/village only
Spouse/dependent exact ITR figures
Names of minor dependents
```

Redact before the database write, not before display.

---

## 8. Legal register

### Constitutional articles

| Art. | Relevance |
|---|---|
| 19(1)(a) | Free speech — foundational |
| 19(2) | Restrictions, incl. defamation |
| 19(1)(g) | Right to trade — your right to monetise |
| 21 | Privacy (Puttaswamy) + reputation |
| 14 | Non-arbitrariness |
| **361A** | **Protection for reports of legislature proceedings — actively invoke this** |
| 324 / 243K / 243ZA | ECI / SEC / municipal elections |
| 105, 194 | Legislative privilege |

### Statutes

1. **DPDP Act 2023 + Rules 2025** — s.3 (exemptions), s.8, s.44(3). Compliance 14 May 2027. ₹250 cr.
2. **BNS 2023 s.356** — criminal defamation (replaced IPC 499/500, eff. 1 Jul 2024). Non-cognizable, bailable, compoundable. Up to 2 yrs. s.356(3) proviso: 3 yrs for group defamation.
3. **Civil defamation** — uncodified tort, no damages cap. Bigger commercial threat.
4. **RTI Act 2005** — s.4, s.6, s.8(1)(j) *as amended*, s.8(2)
5. **IT Act 2000** — s.43A, 66, 69A, 79, 87
6. **IT Rules 2021 Part III** — may bind you as news publisher. Grievance officer, 15-day resolution. Rules 9(1)/9(3) stayed by Bombay HC but MIB still issues directions.
7. **Copyright Act 1957** — s.13, 14, 17, 52, 2(o)
8. **RP Act 1951** — s.33A, 125A, 123, 126, 126A
9. **ECI Model Code of Conduct**
10. **Companies Act 2013 / LLP Act**
11. **Consumer Protection Act 2019** + E-Commerce Rules 2020
12. **GST law**

### Risk order

1. Defamation — triggered by *interface*, not database
2. DPDP — highest financial exposure, hard deadline, hits the **derived** layer
3. IT Rules Part III — cheap to comply with preemptively
4. RP Act s.126/126A + MCC — narrow, sharp, election windows only
5. Copyright — low if you never republish article text

### The monetisation position

| Layer | Sellable? | DPDP exposure | Copy-protected? |
|---|---|---|---|
| Public statutory data | Yes | Low (s.3 exempt) | No |
| Derived / resolved / verified | Yes | **High** | Weakly |
| Licensed third-party | With licence only | Varies | No |

Indian copyright does not protect facts (*EBC v. D.B. Modak*, 2008 — skill and judgment
required, sweat-of-brow rejected). Sell the **service**, not the data.

---

## 9. Build sequence

Inverted from blueprint §20 — value density, not geography.

### Week 1–2 — Skeleton
- [ ] LGD pull: district → talukas → 239 GPs → 248 villages, with codes
- [ ] Reconcile 248 vs 249 village discrepancy
- [ ] Load AC/PC boundaries and segment mapping
- [ ] Core schema: `Source`, `SourceSnapshot`, `Person`, `Position`, `PositionHolding`, `Geography`, `Fact`, `Verification`
- [ ] Add `license`, `redistributable`, `attribution_required` to `Source`

### Week 3–5 — High-value persons (~90)
- [ ] Candidate lists: AC 81, AC 82 for 2012 / 2017 / 2022
- [ ] PC 12-Jamnagar for 2014 / 2019 / 2024
- [ ] Download + hash all affidavits
- [ ] Extract Form 26 fields, redaction filter active
- [ ] Human review of all financial line items
- [ ] Build Pabubha Manek's full 1990→2022 career record as schema validation

### Week 6–7 — Current office-holders
- [ ] Gujarat SEC April 2026 results: 6 nagarpalikas, 4 TPs, 1 DP
- [ ] District officer directory from `devbhumidwarka.nic.in`
- [ ] District Panchayat members from `devbhumidwarkadp.gujarat.gov.in`
- [ ] Flag district site as stale (last updated Dec 2024)

### Week 8–9 — Legislative
- [ ] PRS: MP + 2 MLA records (CC BY 4.0, attribute)
- [ ] Sansad: Poonamben Maadam questions, bills, attendance
- [ ] NeVA: Bera + Manek questions, Sept 2023 onward

### Week 10–12 — Local layer + money
- [ ] Bulk-load ~2,500 local elected members as `PROBABLE`
- [ ] Run eGramSwaraj data-entry report; measure actual fill rate before publishing
- [ ] nProcure + CPPP + GeM tender pull for the district
- [ ] CAG Gujarat reports, filter for district mentions

### Gate before any publication
- [ ] Every published fact has `source_id` + `last_verified_at`
- [ ] Redaction filter verified against a sample of 50 affidavits
- [ ] Corrections/dispute mechanism live
- [ ] Grievance officer named
- [ ] Counsel engaged on defamation + DPDP + IT Rules Part III

---

## 10. Reusable research prompt

Paste this to continue research on any district or source.

```
You are researching data sources for an India political-intelligence terminal.

CONTEXT
- Target: [DISTRICT], [STATE]
- Model: continuously updated, historically versioned, source-backed knowledge graph
- Rules: NO SOURCE = NO FACT · OLD SOURCE ≠ CURRENT FACT ·
  ALLEGATION ≠ FINDING ≠ CONVICTION · DECLARED ASSETS ≠ VERIFIED WEALTH

TASK
Research [SOURCE / ENTITY]. For each finding report:

1. EXACT URL or endpoint (not a homepage)
2. ACCESS METHOD — REST API / URL params / static HTML / JS-rendered / PDF / gated
3. COVERAGE — date range, completeness, known gaps
4. LICENCE — statutory publication? open licence? permission needed?
5. ACCURACY — documented error rates, audit findings, official caveats.
   Cite evidence. Do not assert a percentage without a source.
6. CURRENCY — last updated, refresh frequency

CONSTRAINTS
- Never bypass CAPTCHAs or access controls
- Distinguish "what the source published" from "what is true"
- Local body elections are the STATE Election Commission, not ECI
- Flag anything that changed after mid-2024 (BNS, DPDP Rules, ECINET, eSAKSHI)
- Redact PAN, bank details, vehicle registration, addresses at ingestion

OUTPUT
A table plus a short note on what would break a collector built against this source.
```

---

## 11. Open items

- [ ] Reconcile 248 vs 249 villages via LGD
- [ ] Confirm DP and TP seat counts (Gujarat SEC notification)
- [ ] Confirm 6 nagarpalika names — Dwarka, Salaya, Khambhaliya, Bhanvad, Okha + 1
- [ ] Measure eGramSwaraj fill rate for the 239 GPs before publishing anything from it
- [ ] Write to ECI, Gujarat SEC, MoSPI requesting bulk/API access under the Open API Policy
- [ ] Decide customer segment — journalists/researchers vs campaigns changes the legal posture
- [ ] Engage counsel

---

*Percentages are engineering confidence targets, not source guarantees.
Verify all counts against primary sources before building against them.*
