# Source Research — beyond the Phase 1 spec

**Date:** 20 August 2026
**Method:** live probe (HTTP status, robots.txt, actual parse of a real page or PDF),
plus licence verification. Nothing below is asserted from memory.
Companion to `dwarkapolitics.md`.

---

## 1. The finding that changes the build order

**MyNeta (ADR) has already extracted Form 26.** The spec's §9 week 3–5 assumes we
parse ~90 affidavit PDFs ourselves. ADR has done it, per candidate, in HTML tables.

Verified on `Gujarat2022`, AC 81-Khambhalia (`constituency_id=451`), candidate
Mulubhai Bera (`candidate_id=5654`) — 17 tables on one page, including:

| Table | Contents |
|---|---|
| Income | Relation Type · **PAN Given (yes/no)** · Financial Year · Total Income Shown in ITR |
| Assets | Sr No · Description · `self` · `spouse` · `huf` · `dependent1/2/3` |
| Summary | Total assets, total liabilities |
| Crime-O-Meter | Case counts, IPC/BNS sections |
| Other Elections | **Declared assets per past election** — 2007: ₹85,72,125 · 2012: ₹1,71,99,453 · 2014 bye: ₹1,84,05,347 · 2022: ₹5,93,58,379 |

Two things worth naming:

1. **The asset time series already exists.** §5.3 says "time series only for repeat
   contestants" and treats it as something to assemble. ADR links a candidate's
   elections and shows declared wealth at each one. For Bera that is a 15-year
   wealth trajectory, retrieved in one request.
2. **ADR publishes "PAN Given" as a flag, not the PAN.** Their extraction is already
   consistent with §7 on the single most sensitive field.

Constituency index → candidate list → candidate detail is a three-level crawl with
stable query-string URLs. No JS, no CAPTCHA.

---

## 2. Verified source register

### Recommended — build against these

| Source | URL | Access | Licence | What it gives |
|---|---|---|---|---|
| **MyNeta (ADR)** | `myneta.info/{state}{year}/` | Static HTML, `?action=show_candidates&constituency_id=N` | **No explicit licence.** States ECI data is "available in public domain" | Form 26 pre-extracted; declared-asset time series; case counts; election expenses |
| **Lok Dhaba (TCPD)** | `lokdhaba.ashoka.edu.in` | SPA + CSV download | **Free, any purpose, citation required** | Candidate-level results **1962→**, all LS + state assembly |
| **TCPD Political Career Tracker / Individual Incumbency** | via Lok Dhaba `/docs` | CSV | Same as Lok Dhaba | Career histories 1962→current — the §2 Manek spine, as data |
| **Gujarat Panchayat Dept** | `panchayat.gujarat.gov.in` | Static HTML + PDF | Government public information | DP/TP seat composition; **TDO civil list 2025** |

robots.txt: MyNeta disallows only `*print=true`. Gujarat Panchayat serves an empty
robots.txt. Both permit the paths above.

### Restricted — do not build against without action

| Source | Why | Action |
|---|---|---|
| **SHRUG** (devdatalab.org/shrug) | **CC BY-NC-SA 4.0 — non-commercial.** "You may use the data for your private research, on condition that you share your own data with SHRUG identifiers when your research paper is published." | Commercial use requires contacting DDL. Otherwise excluded — this is the only large-scale socioeconomic data at assembly-constituency level, so it is worth the email |
| **IndiaVotes** | robots.txt names and blocks `ClaudeBot`, `anthropic-ai`, `GPTBot`, `CCBot` and ~25 other AI crawlers; `Disallow: /data/` for everyone | Intent is unambiguous. Write and ask for permission; do not scrape |
| **cdn.s3waas.gov.in** | Blanket `Disallow: /`, hosts every district-site PDF | Already handled: manual download + `--from-dir` ingest |

### Checked and not worth a collector yet

| Source | Finding |
|---|---|
| `gujaratassembly.gov.in` | Does not resolve (connection failure, not 404) |
| NJDG (`njdg.ecourts.gov.in`) | Live, but aggregate pendency statistics — not per-person. §4 already rules out eCourts for individuals |
| LGD via OGD API | **Urban bodies only.** Gujarat returns 232 rows — 158 Municipality, 73 Municipal Corporation, 1 Notified Area Council, **zero panchayats** |

---

## 3. Spec corrections this research produced

### District Panchayat seats: 22, not 28–34 ✅

`panchayat.gujarat.gov.in/panchayat/documents/TPDP-May-2018.pdf`, row 11:

```
Devbhumi Dwarka District Panchayat — 22 seats
  SC 1 · ST 1 · SEBC 2 · General 18
```

Validated: the table's 61 district rows all satisfy
`total == SC + ST + SEBC + General`, so the column reading is not a guess.

- §3 estimated **28–34** district panchayat members. Actual is **22**.
- §11's open item "Confirm DP and TP seat counts" is answered for DP.
- Caveat: this is a **May 2018** document. The Gujarat SEC April 2026 notification
  supersedes it. Load as `PROBABLE`, not `VERIFIED`.

### Senior officers are obtainable and current

`Y-423-TDO-Civil-List-2025.pdf` — 38 pages, clean text layer. Taluka Development
Officers with posting and date of posting, including Khambhaliya, Bhanvad and
Kalyanpur, all posted 24-10-2023. Fresher than the district site (Dec 2024).

**Contains mobile numbers.** The `PHONE` redaction rule must be active on ingestion;
this is the first source that will actually exercise it.

---

## 4. Revised fact-volume outlook

§6 projects ~36,000 theoretical facts for the district. MyNeta changes the cost, not
the ceiling:

| | Spec assumption | With MyNeta |
|---|---|---|
| Retrieval | 85–95% (portal gaps) | Higher — one host, stable URLs |
| Text extraction | 80–92% (scanned PDFs, Gujarati) | **Not needed** — already HTML tables |
| Field extraction | 85–93% | Higher — labelled columns, not free text |
| Cross-verification | 40–60% | **Improves** — MyNeta vs ECI affidavit is a genuine second source |

The compound 0.60 in §6 is driven mostly by the text- and field-extraction stages.
Removing OCR from the affidavit path is the single biggest available improvement to
that number.

---

## 5. Legal posture on MyNeta

MyNeta states no open licence. That is not a blocker for facts, and is a blocker for
bulk copying:

- §8 already cites *EBC v. D.B. Modak* (2008): Indian copyright does not protect
  facts; sweat-of-brow is rejected. A declared asset figure is a fact.
- ADR's **selection, arrangement and presentation** may attract protection. Do not
  mirror their pages or republish their tables wholesale.
- Correct posture: treat MyNeta as a **second source for verification** and a
  discovery index, attribute it, and where a fact matters, cite the ECI affidavit as
  primary. That keeps the §8 monetisation position intact — sell the service, not the
  data.
- ADR is a transparency organisation with aligned goals. Ask for bulk access.

---

## 6. Open items after this research

- [ ] Email ADR requesting bulk/API access, stating intended use
- [ ] Email Development Data Lab about SHRUG commercial terms
- [ ] Email IndiaVotes for permission (do not scrape meanwhile)
- [ ] Confirm the **Taluka Panchayat** seat counts — TPDP-May-2018 gives DP; TP still open
- [ ] Recheck DP seats against the Gujarat SEC April 2026 notification
- [ ] Locate the 6th nagarpalika — LGD lists 5 (Okha, Dwarka, Salaya, Khambhalia, Bhanvad); Bhatiya is absent
- [ ] Find Lok Dhaba's actual CSV/API endpoints (the site is a React SPA; `/browse-data` responds, `/api/assembly-elections` returns 502)

---

*Every count here was read off a live source on 20 August 2026 and, where arithmetic
allowed, cross-checked internally. Percentages remain engineering targets, not source
guarantees.*

---

# Part 2 — Categories the spec has no source for

Probed 20 August 2026. Same method: live HTTP, robots.txt, and an actual parse.

## 7. New usable sources

| Source | URL | Access | Licence | What it gives |
|---|---|---|---|---|
| **IndianKanoon** | `indiankanoon.org/search/?formInput=` | Static HTML | Judgments are government works; IK's compilation is theirs | **Court judgments naming politicians**, full text |
| **MCA Company Master Data (Gujarat)** | OGD `0bd2c054-87d4-4b58-b134-cedd3d182d10` | REST API | **GODL-India, commercial OK** | CIN, company name, status, class, registered office, paid-up capital, ROC — to 31 Mar 2021 |
| **Census Village Amenities** | OGD `005e68a0-9354-423f-82f9-ae900bfdd52d` (Jamnagar) | REST API | **GODL-India, commercial OK** | Village-level amenities: schools, banks, roads, cooperative banks, agricultural credit societies, **whether the village has a polling station** |
| **MGNREGA** | `nrega.nic.in` | Static HTML | Government public information | Panchayat-level works and spending. **No robots.txt** (404) |
| **ZaubaCorp** | `zaubacorp.com` | Static HTML | Third-party MCA mirror, no open licence | **Director ↔ company links** — the part MCA's OGD data omits. robots allows all but PDFs |

### IndianKanoon — verified, and it maps onto the spec's evidence hierarchy

Searching `Pabubha Manek` returns real Gujarat High Court matter:

```
Ahir Meramanbhai Marakhibhai vs Pabubha Viramabha Manek
  Gujarat High Court — 3 Dec 2018, 7 Jan 2019, 17 Jan 2019, 6 Feb 2019, 12 Apr 2019
```

An election petition against the sitting MLA, with full judgment text. This is the
first source that yields **findings** rather than declarations — §5.4 currently gets
criminal-record data only from the candidate's own Form 26.

The spec's rule `ALLEGATION ≠ FINDING ≠ CONVICTION` maps directly onto document type:
a Form 26 disclosure is a declaration, an FIR is an allegation, a judgment is a
finding. Model them as different predicates, never merged.

**Two risks, both serious:**
1. **Namesakes.** "Pabubha Viramabha Manek" vs our "Pabubha Virambha Manek" — one
   letter apart. A wrong link is a defamation exposure, which §8 ranks as risk #1
   *triggered by the interface*. Court links must stay `PROBABLE` until a second
   identifier (constituency, father's name, case reference in an affidavit) agrees.
2. **Sub judice and reporting limits.** Do not summarise a pending matter as an
   outcome.

### MCA data — less than hoped, and worth saying so

§5.6 lists "undeclared business interests" under *cannot obtain*. I expected MCA to
flip that. It only partly does:

- The OGD resource is **company-level**: CIN, name, status, registered office, capital.
  **It contains no director names.**
- So there is no person → company join in the GODL-licensed data. Matching a
  politician by registered-office address is weak and would generate false positives.
- Director links exist on ZaubaCorp (an MCA mirror) but under no open licence.

Verdict: §5.6 stands. Business interests remain largely unobtainable at
commercial-grade confidence. Do not promise this capability.

### Census Village Amenities — the commercially usable SHRUG substitute

SHRUG is blocked by its NC clause (§2 above). Census Village Amenities on OGD covers
much of the same village layer under **GODL, which permits commercial use**. Devbhumi
Dwarka villages sit in the **Jamnagar** district file, because the 2011 Census predates
the 2013 district split — the same reason §1's population figure is a Jamnagar-era number.

---

## 8. Refuse this source: electoral rolls

`ceo.gujarat.gov.in` links `erms.gujarat.gov.in/ceo-gujarat/master/frmEPDFRoll.aspx`,
which serves electoral roll PDFs. Its robots.txt is empty, so nothing technical stops
ingestion.

**Do not ingest it.** Reasoning, not squeamishness:

- The two ACs hold ~600,000 electors (§2: 302,785 + ~293,000). Every one is a
  **private individual**, not a public figure.
- §7 already forbids storing a residential address for *candidates*, who at least
  chose public life. Rolls are name-plus-address for people who did not.
- DPDP is §8's highest financial exposure and bites hardest on the **derived** layer.
  A resolved, queryable copy of 600k voters is the paradigm case, with no
  public-interest defence available for private individuals.
- It buys nothing the product sells. §3 is explicit that ~90 people carry ~90% of
  queryable value.

Registered in code as `redistributable=0` with a refusal note, so the decision is
recorded rather than remembered.

**Form 20** (polling-station-level vote counts) is a different matter and is worth
pursuing: aggregate counts per booth, no personal data, statutory publication. Not
linked from the CEO homepage; it usually sits in the results archive. Still to locate.

---

## 9. Probed and rejected

| Source | Finding |
|---|---|
| `eci.gov.in` expenditure / electoral-bond pages | **403** to our user agent. `affidavit.eci.gov.in` responds 200 |
| Electoral bonds, party contribution reports | **Zero** hits in the 285,823-resource OGD catalogue. They are ECI-site documents, not open data |
| `cooperation.gujarat.gov.in`, `apmcgujarat.gov.in` | Do not resolve. Gujarat cooperatives and APMCs are real political power bases and remain an unsourced gap |
| `gujaratassembly.gov.in` | Does not resolve |
| `pmayg.nic.in` | Does not resolve |

---

## 10. Where the remaining gaps are

Ranked by value, after everything above:

1. **Form 20 booth-level results** — highest-accuracy granular data available, statutory, no privacy issue. Location unknown.
2. **Gujarat SEC April 2026 results** — the only route to the ~2,500 local elected members, and the authority that supersedes the 2018 seat table.
3. **Cooperatives and APMCs** — in Gujarat these are where district power is actually held. No working source found.
4. **Election expenditure statements** — filed with ECI, surfaced by MyNeta ("View Candidate Election Expenses"), not in open data.
