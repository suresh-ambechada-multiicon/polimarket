"""Per-source accuracy assessments.

Spec §10: "ACCURACY -- documented error rates, audit findings, official caveats.
Cite evidence. Do not assert a percentage without a source."

So `measured_accuracy` is NULL for almost everything here, and that is the
correct answer. None of these sources publishes an error rate. What can be
stated with evidence is structural: whether the publisher verifies the content
(ECI does not -- affidavits are self-attested), whether a transcription step
sits between us and the filing (ADR), and how stale the source is.

The distinction that matters most: **faithfully published != true**. An ECI
affidavit is a statutory primary source for *what the candidate declared*, and
no evidence at all for whether the declaration is accurate.
"""

from __future__ import annotations

import sqlite3

from polimarket.db import repo

ASSESSMENTS: tuple[dict[str, object], ...] = (
    {
        "slug": "eci_affidavit", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 0, "self_attested": 1,
        "transcription_risk": "NONE",
        "accuracy_basis": "Statutory filing under RP Act s.33A, published by ECI. "
                          "Authoritative for WHAT WAS DECLARED. ECI does not verify contents.",
        "accuracy_evidence": "RP Act 1951 s.33A; s.125A penalises false declaration, "
                             "which presupposes ECI does not itself verify.",
        "caveat": "Declared assets are not verified wealth. Education and occupation "
                  "are self-attested. Never store as verified_*.",
    },
    {
        "slug": "eci_results", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "ECI statistical reports are the authoritative record of "
                          "votes polled and results.",
        "accuracy_evidence": "Constitution Art. 324; ECI is the returning authority.",
        "caveat": "Older years are scanned PDFs, so OCR error is possible on transcription.",
    },
    {
        "slug": "myneta", "tier": "STATUTORY_MIRROR",
        "content_is_verified_by_source": 0, "self_attested": 1,
        "transcription_risk": "MEDIUM",
        "accuracy_basis": "ADR transcribes ECI affidavit PDFs into structured tables. "
                          "Faithful in intent, but a human/OCR transcription step sits "
                          "between the filing and us, and ADR publishes no error rate.",
        "accuracy_evidence": "myneta.info disclaimer: data 'taken by ADR from the website "
                             "of the Election Commission of India'; no accuracy figure or "
                             "method is published.",
        "caveat": "Inherits the self-attested caveat from the affidavit AND adds "
                  "transcription risk. Corroborate against the ECI PDF before publishing. "
                  "Observed: the site throttles by returning HTTP 200 with a near-empty "
                  "table, so completeness must be validated, not assumed.",
    },
    {
        "slug": "lokdhaba", "tier": "ACADEMIC_CURATED",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "TCPD cleans and reconciles ECI results with a documented "
                          "codebook and versioned releases.",
        "accuracy_evidence": "Lok Dhaba Codebook 2.1; TCPD-IED v2.0 citation requirement.",
        "caveat": "Curation involves judgement calls on name and constituency matching.",
    },
    {
        "slug": "gujarat_sec", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "State Election Commission is the constitutional authority for "
                          "local body elections.",
        "accuracy_evidence": "Constitution Art. 243K / 243ZA.",
        "caveat": "Authority for local bodies; ECI is NOT a source for these.",
    },
    {
        "slug": "lgd", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "LGD is the government's own registry of local government codes.",
        "accuracy_evidence": "Observed directly: the OGD-published LGD resources return "
                             "232 Gujarat rows covering urban bodies only, with zero "
                             "panchayat-type rows.",
        "caveat": "The OGD mirror holds NO gram panchayats and is not a substitute for "
                  "the LGD site. Blueprint claim that its APIs are usable is wrong.",
    },
    {
        "slug": "district_site", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "District administration's own publication.",
        "accuracy_evidence": "Observed: site's own last-updated date is Dec 2024; the GP "
                             "list PDFs are dated 2018.",
        "caveat": "Stale. GP counts matched the spec exactly (86/52/39/62 = 239), but "
                  "office-holder data may be years out of date.",
    },
    {
        "slug": "gujarat_panchayat", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "State department publication of seat composition and officer lists.",
        "accuracy_evidence": "Internally validated: all 61 district rows in TPDP-May-2018.pdf "
                             "satisfy total == SC + ST + SEBC + General.",
        "caveat": "Seat table is May 2018 and is superseded by the SEC April 2026 "
                  "notification. TDO civil list contains mobile numbers -- redact.",
    },
    {
        "slug": "indiankanoon", "tier": "THIRD_PARTY",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Reproduces court judgments, which are authoritative FINDINGS. "
                          "The compilation itself has no published method.",
        "accuracy_evidence": "Observed: full-text Gujarat HC judgments retrievable by name search.",
        "caveat": "Namesake risk is the dominant error mode and is a defamation exposure. "
                  "A judgment link needs a second identifier before it is asserted. "
                  "Never present a pending matter as an outcome.",
    },
    {
        "slug": "mca_ogd", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "MCA registry extract published as open data under GODL.",
        "accuracy_evidence": "Observed fields: CIN, company name, status, registered office, "
                             "capital. No director names present.",
        "caveat": "Company-level only. There is NO person->company join here, so it cannot "
                  "establish a politician's business interest.",
    },
    {
        "slug": "census_village_amenities", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "Census of India enumeration.",
        "accuracy_evidence": "Census Act 1948.",
        "caveat": "2011 vintage. Devbhumi Dwarka villages appear under JAMNAGAR because "
                  "the census predates the 2013 district split.",
    },
    {
        "slug": "ogd_api", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "Government open data platform; accuracy is that of the "
                          "publishing ministry, which varies per resource.",
        "accuracy_evidence": "Observed: 285,823 catalogue resources; no per-resource "
                             "accuracy metadata is published.",
        "caveat": "Assess accuracy per resource, not for the platform. Many resources "
                  "are stale or user-uploaded samples.",
    },
    {
        "slug": "manual", "tier": "DERIVED",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "Analyst reconciliation decision, not a source of record.",
        "accuracy_evidence": None,
        "caveat": "Never publishable on its own. Must cite the underlying source.",
    },
    {
        "slug": "prs", "tier": "ACADEMIC_CURATED",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "PRS compiles legislative records from Parliament and state "
                          "assembly sources; CC BY 4.0 with attribution.",
        "accuracy_evidence": "prsindia.org publishes under CC BY 4.0; robots.txt sets "
                             "Crawl-delay: 10, which the fetcher honours.",
        "caveat": "Secondary compilation of primary legislative records.",
    },
    {
        "slug": "sansad", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "Parliament's own record of questions, bills and attendance.",
        "accuracy_evidence": "Constitution Art. 105; proceedings reportable under Art. 361A.",
        "caveat": "No API and no bulk endpoint.",
    },
    {
        "slug": "neva_gujarat", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "Gujarat assembly's own digital record.",
        "accuracy_evidence": "Observed in the spec: NeVA live only from Sept 2023.",
        "caveat": "NO data before Sept 2023. Absence is a coverage gap, not a nil return.",
    },
    {
        "slug": "district_panchayat", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "District Panchayat's own publication.",
        "accuracy_evidence": None,
        "caveat": "Currency unverified -- not yet fetched.",
    },
    {
        "slug": "bjp_gujarat", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "The party's own website is primary evidence for its internal "
                          "appointments and organization, but not an independent source.",
        "accuracy_evidence": "BJP Gujarat publishes dated office-bearer and organization posts.",
        "caveat": "The district-president directory currently exposes no roster rows. "
                  "A named dated post is evidence; an empty page is not.",
    },
    {
        "slug": "nobat", "tier": "THIRD_PARTY",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Local-news reporting with named events and participants; no "
                          "published fact-checking or error-rate methodology.",
        "accuracy_evidence": "Dated appointment reports can be checked against later reports "
                             "and official organization material.",
        "caveat": "Use for leads and dated appointment evidence; corroborate current roles.",
    },
    {
        "slug": "sanj_samachar", "tier": "THIRD_PARTY",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Dated local-news reporting; no published accuracy methodology.",
        "accuracy_evidence": "Articles identify event date, place, role and named attendees.",
        "caveat": "A current title in event coverage confirms use of that title on that date, "
                  "not a formal appointment instrument.",
    },
    {
        "slug": "aajkaal_daily", "tier": "THIRD_PARTY",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Dated local-news reporting; no published accuracy methodology.",
        "accuracy_evidence": "Event coverage supplies an independent named-role observation.",
        "caveat": "Corroborate organizational titles against a second dated source.",
    },
    {
        "slug": "mplads", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "NONE",
        "accuracy_basis": "MoSPI eSAKSHI record of MP fund allocations.",
        "accuracy_evidence": "Moved from mplads.gov.in on 1 Apr 2023.",
        "caveat": "No granular data before FY2023-24.",
    },
    {
        "slug": "cag", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Constitutional audit authority; findings are audited conclusions.",
        "accuracy_evidence": "Constitution Art. 148-151.",
        "caveat": "An audit observation is a FINDING, not a conviction.",
    },
    {"slug": "nprocure", "tier": "OFFICIAL_SECONDARY", "content_is_verified_by_source": 1,
     "self_attested": 0, "transcription_risk": "NONE",
     "accuracy_basis": "Gujarat state tender portal of record.",
     "accuracy_evidence": None, "caveat": "Gujarat state tenders are here, not on CPPP."},
    {"slug": "cppp", "tier": "OFFICIAL_SECONDARY", "content_is_verified_by_source": 1,
     "self_attested": 0, "transcription_risk": "NONE",
     "accuracy_basis": "Central procurement portal of record.",
     "accuracy_evidence": "Its XML module is publisher-side, not a consumer API.",
     "caveat": "Central tenders only."},
    {"slug": "gem", "tier": "OFFICIAL_SECONDARY", "content_is_verified_by_source": 1,
     "self_attested": 0, "transcription_risk": "NONE",
     "accuracy_basis": "Government e-Marketplace bid record.",
     "accuracy_evidence": "No public API; third-party 'GeM APIs' are scrapers.",
     "caveat": None},
    {"slug": "gujarat_gr", "tier": "STATUTORY_PRIMARY", "content_is_verified_by_source": 1,
     "self_attested": 0, "transcription_risk": "NONE",
     "accuracy_basis": "Government Resolutions as issued by the state.",
     "accuracy_evidence": None, "caveat": None},
    {"slug": "mgnrega", "tier": "OFFICIAL_SECONDARY", "content_is_verified_by_source": 0,
     "self_attested": 0, "transcription_risk": "LOW",
     "accuracy_basis": "Panchayat-entered scheme data; entry quality varies by block.",
     "accuracy_evidence": "No robots.txt served; page structure not yet mapped.",
     "caveat": "Same data-entry caveat as eGramSwaraj applies."},
    {"slug": "shrug", "tier": "ACADEMIC_CURATED", "content_is_verified_by_source": 1,
     "self_attested": 0, "transcription_risk": "LOW",
     "accuracy_basis": "Development Data Lab curated linkage with documented method.",
     "accuracy_evidence": "CC BY-NC-SA 4.0 licence text on devdatalab.org/shrug.",
     "caveat": "NON-COMMERCIAL licence. Do not ingest for a paid product."},
    {"slug": "indiavotes", "tier": "THIRD_PARTY", "content_is_verified_by_source": 0,
     "self_attested": 0, "transcription_risk": "MEDIUM",
     "accuracy_basis": "Third-party compilation; no published method.",
     "accuracy_evidence": "robots.txt names and blocks ClaudeBot, anthropic-ai, GPTBot, "
                          "CCBot and ~25 other agents; Disallow: /data/ for all.",
     "caveat": "Permission required. Do not scrape."},
    {"slug": "zaubacorp", "tier": "THIRD_PARTY", "content_is_verified_by_source": 0,
     "self_attested": 0, "transcription_risk": "MEDIUM",
     "accuracy_basis": "Unofficial MCA mirror; no published method or update guarantee.",
     "accuracy_evidence": None,
     "caveat": "Lead only, never a source of record for a person->company claim."},
    {"slug": "electoral_rolls_gujarat", "tier": "STATUTORY_PRIMARY",
     "content_is_verified_by_source": 1, "self_attested": 0, "transcription_risk": "NONE",
     "accuracy_basis": "Authoritative, and deliberately EXCLUDED regardless of accuracy.",
     "accuracy_evidence": "~600,000 electors across AC 81 and 82.",
     "caveat": "Excluded by policy: bulk personal data on private individuals. "
               "Accuracy is irrelevant when the source must not be ingested."},
    {
        "slug": "ceo_gujarat", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 1, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "The CEO is the state's returning authority. Form 20 is the "
                          "statutory polling-station-level count -- the most granular "
                          "authoritative electoral record that exists.",
        "accuracy_evidence": "Observed: 31 result documents fetched for AC 81/82 and PC "
                             "segments, all with a readable text layer; the 2017 "
                             "81-Khambhaliya file lists 22 candidates plus NOTA and "
                             "per-booth vote rows.",
        "caveat": "Form 20 table columns MERGE under plain text extraction, so per-booth "
                  "figures need layout-aware parsing before they can be trusted. The "
                  "candidate list extracts reliably and is a genuine second source for "
                  "cross-verifying ADR/MyNeta.",
    },
    {
        "slug": "adr_reports", "tier": "STATUTORY_MIRROR",
        "content_is_verified_by_source": 0, "self_attested": 1,
        "transcription_risk": "LOW",
        "accuracy_basis": "ADR's published analysis of the same ECI affidavits, on a "
                          "different publication path from the myneta.info candidate "
                          "pages -- so agreement between the two is a real check on our "
                          "scrape, not a circular one.",
        "accuracy_evidence": "Verified 21 Aug 2026: ADR/press reporting gives the "
                             "12-Jamnagar MP's 2024 declared assets as Rs 147.7 crore "
                             "(Rs 60.6cr movable + Rs 87.1cr immovable), matching our "
                             "extracted 1,477,002,341 exactly.",
        "caveat": "Still the candidate's own declaration -- confirms the FIGURE was "
                  "declared, never that it is true.",
    },
    {
        "slug": "ourneta", "tier": "THIRD_PARTY",
        "content_is_verified_by_source": 0, "self_attested": 1,
        "transcription_risk": "MEDIUM",
        "accuracy_basis": "Third-party compilation of ECI affidavits with no published "
                          "method.",
        "accuracy_evidence": "Observed 21 Aug 2026: reports Rs 88,42,28,456 for the "
                             "82-Dwarka MLA's 2022 filing where ADR/MyNeta carries "
                             "Rs 1,15,58,97,789 verbatim.",
        "caveat": "Use only as a disagreement signal. A divergence here means the figure "
                  "needs the primary ECI affidavit PDF to settle it, not that either "
                  "aggregator is wrong.",
    },
    {
        "slug": "eci_affidavit_portal", "tier": "STATUTORY_PRIMARY",
        "content_is_verified_by_source": 0, "self_attested": 1,
        "transcription_risk": "NONE",
        "accuracy_basis": "The Commission's own repository of filed affidavits. No "
                          "transcription step between the filing and us -- unlike ADR, "
                          "which is a faithful but human/OCR-mediated copy.",
        "accuracy_evidence": "Verified 21 Aug 2026: CandidateCustomFilter returns the "
                             "82-Dwarka 2022 candidate list with party and nomination "
                             "status direct from the ECI.",
        "caveat": "Still SELF-ATTESTED: authoritative for what was declared, silent on "
                  "whether it is true. Its value over ADR is licensing and provenance -- "
                  "statutory and redistributable, so facts cited to it can actually be "
                  "published.",
    },
    {
        "slug": "egramswaraj", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Panchayat-entered data. The government's own assessment "
                          "reports inconsistent data entry across states.",
        "accuracy_evidence": "Cited in the collection spec §0 as the government's own "
                             "assessment; fill rate for this district is UNMEASURED.",
        "caveat": "Measure the actual fill rate for the 239 GPs before publishing "
                  "anything derived from it.",
    },
    {
        "slug": "auditonline", "tier": "OFFICIAL_SECONDARY",
        "content_is_verified_by_source": 0, "self_attested": 0,
        "transcription_risk": "LOW",
        "accuracy_basis": "Ministry of Panchayati Raj audit workflow aggregates. "
                          "Completeness depends on state and panchayat participation.",
        "accuracy_evidence": "The public district drill-down exposes registered local-body "
                             "and audit-coverage counts but publishes no error or fill rate.",
        "caveat": "Completeness is unmeasured. Collect public aggregate reports only; "
                  "do not automate session-bound exports or person-level audit details.",
    },
)


def load(conn: sqlite3.Connection) -> dict[str, int]:
    applied = skipped = 0
    for spec in ASSESSMENTS:
        slug = str(spec["slug"])
        try:
            source_id = repo.source_id(conn, slug)
        except KeyError:
            skipped += 1
            continue
        conn.execute(
            """INSERT INTO source_accuracy
               (source_id, tier, content_is_verified_by_source, self_attested,
                transcription_risk, measured_accuracy, accuracy_basis,
                accuracy_evidence, caveat, assessed_at)
               VALUES (?,?,?,?,?,?,?,?,?,datetime('now'))
               ON CONFLICT(source_id) DO UPDATE SET
                   tier=excluded.tier,
                   content_is_verified_by_source=excluded.content_is_verified_by_source,
                   self_attested=excluded.self_attested,
                   transcription_risk=excluded.transcription_risk,
                   measured_accuracy=excluded.measured_accuracy,
                   accuracy_basis=excluded.accuracy_basis,
                   accuracy_evidence=excluded.accuracy_evidence,
                   caveat=excluded.caveat, assessed_at=datetime('now')""",
            (source_id, spec["tier"], spec["content_is_verified_by_source"],
             spec["self_attested"], spec.get("transcription_risk"),
             # NULL unless a real published figure exists. None do.
             spec.get("measured_accuracy"), spec["accuracy_basis"],
             spec.get("accuracy_evidence"), spec.get("caveat")),
        )
        applied += 1
    return {"assessed": applied, "source_missing": skipped}
