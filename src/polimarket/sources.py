"""Source register (spec §4), including explicit reuse boundaries.

Public access is not the same thing as an open licence. ``redistributable`` is
therefore conservative: it is true only where an affirmative reuse grant has
been verified, not merely because a government document can be downloaded.
"""

from __future__ import annotations

import sqlite3

from polimarket.db import repo

TIER1: tuple[dict[str, object], ...] = (
    {
        "slug": "eci_affidavit", "name": "ECI candidate affidavits",
        "url": "https://affidavit.eci.gov.in", "access_method": "URL_PARAMS",
        "licence": "Permission required for reproduction/bulk reuse",
        "is_statutory": 1, "redistributable": 0, "coverage_from": "2019",
        "stale_after_days": 365,
        "known_gaps": "Pre-2019 patchy. Retain derived facts and source hashes; do not "
                      "republish affidavit PDFs without ECI clearance.",
    },
    {
        "slug": "eci_results", "name": "ECI statistical reports",
        "url": "https://eci.gov.in/statistical-reports", "access_method": "PDF",
        "licence": "Permission required for reproduction/bulk reuse",
        "is_statutory": 1, "redistributable": 0, "coverage_from": "1951",
        "known_gaps": "No API. Scanned PDFs for older years. Keep derived factual results "
                      "with citations; obtain ECI clearance before redistributing files.",
    },
    {
        "slug": "gujarat_sec", "name": "Gujarat State Election Commission",
        "url": "https://sec.gujarat.gov.in", "access_method": "STATIC_HTML",
        "licence": "Statutory publication", "is_statutory": 1, "redistributable": 1,
        "coverage_to": "2026-04", "stale_after_days": 180,
        "notes": "Local body elections are SEC, NOT ECI. Authoritative for GP/TP/DP/nagarpalika.",
    },
    {
        "slug": "prs", "name": "PRS Legislative Research",
        "url": "https://prsindia.org", "access_method": "STATIC_HTML",
        "licence": "CC BY 4.0", "redistributable": 1, "attribution_required": 1,
        "attribution_text": "Source: PRS Legislative Research (CC BY 4.0)",
        "stale_after_days": 90,
    },
    {
        "slug": "lgd", "name": "Local Government Directory",
        "url": "https://lgdirectory.gov.in", "access_method": "STATIC_HTML",
        "licence": "OGL India", "redistributable": 1, "stale_after_days": 30,
        "notes": "Authority for village/GP codes. Its OGD API mirror is obsolete -- use the site.",
    },
    {
        "slug": "district_site", "name": "Devbhumi Dwarka district portal",
        "url": "https://devbhumidwarka.nic.in", "access_method": "STATIC_HTML",
        "licence": "Government public information", "redistributable": 1,
        "coverage_to": "2024-12", "stale_after_days": 90,
        "known_gaps": "Last updated Dec 2024. Treat every fact from here as stale.",
    },
    {
        "slug": "district_panchayat", "name": "Devbhumi Dwarka District Panchayat",
        "url": "https://devbhumidwarkadp.gujarat.gov.in", "access_method": "STATIC_HTML",
        "licence": "Government public information", "redistributable": 1,
        "stale_after_days": 90,
    },
    {
        "slug": "bjp_gujarat", "name": "BJP Gujarat official website",
        "url": "https://bjpgujarat.org", "access_method": "STATIC_HTML",
        "licence": "Copyright; internal research and source linking only",
        "redistributable": 0, "stale_after_days": 30,
        "known_gaps": "The district-president directory currently renders no roster rows. "
                      "Use dated appointment posts and recent corroboration; never infer "
                      "continuity from an empty directory.",
    },
    {
        "slug": "nobat", "name": "Nobat local news",
        "url": "https://www.nobat.com", "access_method": "STATIC_HTML", "tier": 2,
        "licence": "Copyright; internal research and source linking only",
        "redistributable": 0, "stale_after_days": 30,
        "notes": "Local reporting used for dated party appointments and political careers.",
    },
    {
        "slug": "sanj_samachar", "name": "Sanj Samachar",
        "url": "https://sanjsamachar.net", "access_method": "STATIC_HTML", "tier": 2,
        "licence": "Copyright; internal research and source linking only",
        "redistributable": 0, "stale_after_days": 30,
        "notes": "Recent local reporting used to check whether party roles remain current.",
    },
    {
        "slug": "aajkaal_daily", "name": "Aajkaal Daily",
        "url": "https://www.aajkaaldaily.com", "access_method": "STATIC_HTML", "tier": 2,
        "licence": "Copyright; internal research and source linking only",
        "redistributable": 0, "stale_after_days": 30,
        "notes": "Recent local reporting used as independent continuity evidence.",
    },
    {
        "slug": "sansad", "name": "Sansad (Parliament of India)",
        "url": "https://sansad.in", "access_method": "STATIC_HTML",
        "licence": "Research-only absent permission (Lok Sabha copyright policy)",
        "redistributable": 0, "stale_after_days": 30,
        "known_gaps": "No API or bulk endpoint. Non-commercial research may use accurate, "
                      "attributed excerpts; other reproduction requires permission.",
    },
    {
        "slug": "neva_gujarat", "name": "Gujarat NeVA",
        "url": "https://gujarat.neva.gov.in", "access_method": "STATIC_HTML",
        "licence": "Permission required; reproduction prohibited by site policy",
        "redistributable": 0,
        "coverage_from": "2023-09", "stale_after_days": 30,
        "known_gaps": "Live only from Sept 2023. Use cited private research snapshots; "
                      "do not reproduce NeVA content without permission.",
    },
    {
        "slug": "nprocure", "name": "nProcure (Gujarat state tenders)",
        "url": "https://tender.nprocure.com", "access_method": "STATIC_HTML",
        "licence": "Research-only; no blanket reuse licence located",
        "redistributable": 0, "stale_after_days": 7,
        "known_gaps": "Public notices may contain third-party bidder material and contacts. "
                      "Store derived tender facts; do not mirror attachments.",
    },
    {
        "slug": "cppp", "name": "Central Public Procurement Portal",
        "url": "https://eprocure.gov.in", "access_method": "STATIC_HTML",
        "licence": "Research-only; no blanket reuse licence located",
        "redistributable": 0, "stale_after_days": 7,
        "known_gaps": "XML module is publisher-side, not a consumer API. Tender attachments "
                      "may carry third-party rights and personal contacts.",
    },
    {
        "slug": "gem", "name": "GeM bids",
        "url": "https://bidplus.gem.gov.in/all-bids", "access_method": "STATIC_HTML",
        "licence": "Research-only; no affirmative open reuse licence located",
        "redistributable": 0, "stale_after_days": 7,
        "known_gaps": "No public API; third-party 'GeM APIs' are scrapers. Do not automate "
                      "gated workflows or mirror bidder documents.",
    },
    {
        "slug": "cag", "name": "CAG audit reports (Gujarat)",
        "url": "https://cag.gov.in/ag1/gujarat/", "access_method": "PDF",
        "licence": "CAG copyright policy permits accurate attributed reproduction",
        "is_statutory": 1, "redistributable": 1, "attribution_required": 1,
        "attribution_text": "Source: Comptroller and Auditor General of India",
    },
    {
        "slug": "egramswaraj", "name": "eGramSwaraj",
        "url": "https://egramswaraj.gov.in", "access_method": "URL_PARAMS",
        "licence": "Research-only; no affirmative open reuse licence located",
        "redistributable": 0,
        "stale_after_days": 90,
        "known_gaps": "Inconsistent data entry across states. Use public aggregate reports "
                      "for research; do not mirror voucher/payment/person-level data.",
    },
    {
        "slug": "auditonline", "name": "AuditOnline",
        "url": "https://auditonline.gov.in", "access_method": "REST_API",
        "licence": "Research-only; no affirmative open reuse licence located",
        "redistributable": 0, "stale_after_days": 90,
        "known_gaps": "Only public aggregate GET reports are collected. Consolidated and "
                      "audit-document exports use per-session CSRF workflows; do not bypass "
                      "them or collect auditor/auditee person-level details.",
    },
    {
        "slug": "gujarat_gr", "name": "Gujarat Government Resolutions",
        "url": "https://gil.gujarat.gov.in/GovernmentResolutions.aspx",
        "access_method": "STATIC_HTML", "licence": "Statutory publication",
        "is_statutory": 1, "redistributable": 1, "stale_after_days": 1,
    },
    {
        "slug": "mplads", "name": "MPLADS eSAKSHI",
        "url": "https://mplads.mospi.gov.in", "access_method": "STATIC_HTML",
        "licence": "Permission required for bulk export/republication",
        "redistributable": 0,
        "coverage_from": "2023-04",
        "known_gaps": "Moved from mplads.gov.in on 1 Apr 2023. No granular data before "
                      "FY2023-24. Retain cited derived work facts, not a public mirror.",
    },
    # --- added by sources-research.md, 20 Aug 2026 ---------------------------
    {
        "slug": "myneta", "name": "MyNeta (Association for Democratic Reforms)",
        "url": "https://www.myneta.info", "access_method": "STATIC_HTML",
        # No open licence is stated. The underlying facts are ECI-published and
        # uncopyrightable in India (EBC v. D.B. Modak), but ADR's selection and
        # arrangement are theirs -- use as a second source, never mirror.
        "licence": "No explicit licence; underlying ECI data public domain",
        "redistributable": 0, "attribution_required": 1,
        "attribution_text": "Affidavit data compiled by ADR (myneta.info) from ECI filings",
        "coverage_from": "2004", "stale_after_days": 180,
        "notes": "Form 26 pre-extracted per candidate, incl. declared-asset time series "
                 "across elections. 'PAN Given' is a yes/no flag, not the PAN.",
        "known_gaps": "ADR terms prohibit systematic/automated collection without written "
                      "consent. Do not run collectors or republish tables; request bulk access.",
    },
    {
        "slug": "lokdhaba", "name": "Lok Dhaba (TCPD, Ashoka University)",
        "url": "https://lokdhaba.ashoka.edu.in", "access_method": "STATIC_HTML",
        "licence": "Free for any purpose with citation",
        "redistributable": 1, "attribution_required": 1,
        "attribution_text": '"TCPD Indian Elections Data v2.0", Trivedi Centre for '
                            "Political Data, Ashoka University",
        "coverage_from": "1962", "stale_after_days": 180,
        "notes": "Candidate-level LS + state assembly results 1962 onward. Also the "
                 "Political Career Tracker and Individual Incumbency datasets.",
        "known_gaps": "React SPA; CSV endpoints not yet identified. /browse-data responds.",
    },
    {
        "slug": "gujarat_panchayat", "name": "Gujarat Panchayat, Rural Housing & Rural Development Dept",
        "url": "https://panchayat.gujarat.gov.in", "access_method": "PDF",
        "licence": "Government public information", "redistributable": 1,
        "stale_after_days": 180,
        "notes": "TPDP-May-2018.pdf gives District Panchayat seat composition "
                 "(Devbhumi Dwarka = 22 seats). Y-423-TDO-Civil-List-2025.pdf is a "
                 "current officer directory -- and contains mobile numbers, so the "
                 "PHONE redaction rule must be active.",
        "known_gaps": "Seat table is May 2018; Gujarat SEC April 2026 supersedes it.",
    },
    {
        "slug": "shrug", "name": "SHRUG (Development Data Lab)",
        "url": "https://www.devdatalab.org/shrug", "access_method": "GATED",
        # NON-COMMERCIAL. Excluded from anything sellable until DDL agrees terms.
        "licence": "CC BY-NC-SA 4.0 (non-commercial)",
        "redistributable": 0, "attribution_required": 1,
        "tier": 3,
        "notes": "Only large-scale socioeconomic data at assembly-constituency level. "
                 "Commercial use requires contacting DDL first.",
        "known_gaps": "NC clause blocks the monetised product. Do not ingest before terms are agreed.",
    },
    {
        "slug": "indiavotes", "name": "IndiaVotes",
        "url": "https://www.indiavotes.com", "access_method": "GATED",
        "licence": "Permission required", "redistributable": 0, "tier": 3,
        "notes": "robots.txt names and blocks ClaudeBot, anthropic-ai, GPTBot, CCBot and "
                 "~25 other AI crawlers; Disallow: /data/ applies to everyone.",
        "known_gaps": "Do not scrape. Write and ask.",
    },
    {
        "slug": "indiankanoon", "name": "IndianKanoon (court judgments)",
        "url": "https://indiankanoon.org", "access_method": "STATIC_HTML",
        "licence": "Judgments are government works; IK compilation unlicensed",
        "redistributable": 0, "attribution_required": 1,
        "stale_after_days": 90,
        "notes": "Yields FINDINGS (judgments), unlike Form 26 which yields declarations. "
                 "Verified: Gujarat HC election petitions against the 82-Dwarka MLA, 2018-19.",
        "known_gaps": "Namesake risk is a defamation exposure -- keep court links PROBABLE "
                      "until a second identifier agrees. Never report a pending matter as an outcome.",
    },
    {
        "slug": "mca_ogd", "name": "MCA Company Master Data (Gujarat) via OGD",
        "url": "https://api.data.gov.in/resource/0bd2c054-87d4-4b58-b134-cedd3d182d10",
        "access_method": "REST_API", "licence": "GODL-India, commercial OK",
        "redistributable": 1, "attribution_required": 1,
        "attribution_text": "Source: data.gov.in, Ministry of Corporate Affairs (GODL-India)",
        "coverage_to": "2021-03-31", "stale_after_days": 365,
        "notes": "Company-level only: CIN, name, status, registered office, capital.",
        "known_gaps": "NO director names -- there is no person->company join here, so "
                      "§5.6 'undeclared business interests: cannot obtain' still stands.",
    },
    {
        "slug": "census_village_amenities",
        "name": "Census 2011 Village Amenities (Jamnagar district file)",
        "url": "https://api.data.gov.in/resource/005e68a0-9354-423f-82f9-ae900bfdd52d",
        "access_method": "REST_API", "licence": "GODL-India, commercial OK",
        "redistributable": 1, "attribution_required": 1,
        "coverage_to": "2011",
        "notes": "Commercially usable substitute for SHRUG's village layer. Devbhumi Dwarka "
                 "villages are in the JAMNAGAR file -- the 2011 Census predates the 2013 split.",
    },
    {
        "slug": "mgnrega", "name": "MGNREGA (nrega.nic.in)",
        "url": "https://nrega.nic.in", "access_method": "STATIC_HTML",
        "licence": "Government public information", "redistributable": 1,
        "stale_after_days": 30,
        "notes": "Panchayat-level works and spending. No robots.txt served.",
        "known_gaps": "Page structure not yet mapped.",
    },
    {
        "slug": "zaubacorp", "name": "ZaubaCorp (MCA mirror)",
        "url": "https://www.zaubacorp.com", "access_method": "STATIC_HTML",
        "licence": "No open licence", "redistributable": 0, "tier": 3,
        "notes": "Holds the director<->company links MCA's OGD data omits.",
        "known_gaps": "Third-party compilation, no licence. Treat as a lead, not a source of record.",
    },
    {
        "slug": "electoral_rolls_gujarat",
        "name": "Gujarat electoral rolls (ERMS) -- DO NOT INGEST",
        "url": "https://erms.gujarat.gov.in/ceo-gujarat/master/frmEPDFRoll.aspx",
        "access_method": "GATED", "licence": "Excluded by policy",
        "redistributable": 0, "tier": 3,
        "notes": "~600,000 electors across AC 81 and 82. Every one is a PRIVATE INDIVIDUAL. "
                 "Technically fetchable (empty robots.txt); deliberately excluded.",
        "known_gaps": "Name-plus-address on private individuals is the paradigm DPDP exposure "
                      "and buys nothing the product sells (§3: ~90 people carry ~90% of value). "
                      "Recorded here so the refusal is documented, not remembered.",
    },
    {
        "slug": "ceo_gujarat", "name": "Chief Electoral Officer, Gujarat",
        "url": "https://ceo.gujarat.gov.in", "access_method": "PDF",
        "licence": "Statutory publication", "is_statutory": 1, "redistributable": 1,
        "coverage_from": "2002", "stale_after_days": 180,
        "notes": "Form 20 polling-station-level vote counts (2012/2014/2017/2019) plus "
                 "constituency results AE2002, AE2007, PC2004, PC2009 and bye-elections. "
                 "File naming is by AC number: download/Form20_2017/AC081.PDF is "
                 "81-Khambhaliya. Text extracts cleanly, but Form 20 table COLUMNS "
                 "collapse under plain text extraction -- needs layout-aware parsing.",
        "known_gaps": "Electoral rolls are also on this host via erms.gujarat.gov.in and "
                      "are EXCLUDED by policy -- see electoral_rolls_gujarat.",
    },
    {
        "slug": "adr_reports", "name": "ADR published analysis reports (adrindia.org)",
        "url": "https://adrindia.org", "access_method": "STATIC_HTML",
        "licence": "ADR publication; attribution required", "redistributable": 0,
        "attribution_required": 1,
        "attribution_text": "Association for Democratic Reforms, adrindia.org",
        "stale_after_days": 365,
        "notes": "ADR's own analysis write-ups, distinct from the myneta.info candidate "
                 "pages. Useful as an INDEPENDENT check on figures scraped from MyNeta, "
                 "since it is a different publication path over the same affidavits.",
    },
    {
        "slug": "ourneta", "name": "OurNeta (third-party affidavit aggregator)",
        "url": "https://ourneta.com", "access_method": "STATIC_HTML",
        "licence": "No open licence", "redistributable": 0, "tier": 3,
        "notes": "Independent aggregator of the same ECI affidavits. Registered because "
                 "it DISAGREES with ADR on at least one figure, which makes it useful as "
                 "a dispute signal rather than as a source of record.",
        "known_gaps": "Methodology unpublished -- unclear whether its totals are net of "
                      "liabilities or self-only, which is the likely cause of divergence.",
    },
    {
        "slug": "eci_affidavit_portal",
        "name": "ECI candidate affidavit portal (affidavit.eci.gov.in)",
        "url": "https://affidavit.eci.gov.in", "access_method": "URL_PARAMS",
        "licence": "Statutory publication (RP Act s.33A)", "is_statutory": 1,
        "redistributable": 1, "coverage_from": "2019", "stale_after_days": 180,
        "notes": "THE primary source, not a mirror: the Commission's own repository of "
                 "filed affidavits. robots.txt is 'Disallow:' -- everything permitted. "
                 "Laravel app, POST + CSRF token from the homepage meta tag, no login. "
                 "Yields candidate name, PARTY, and NOMINATION STATUS "
                 "(Accepted/Rejected/Withdrawn), plus the affidavit PDF itself.",
        "known_gaps": "32 election types cover 2019 onward only. Affidavit PDF links sit "
                      "behind an increaseDownloadCount POST rather than plain hrefs.",
    },
    {
        "slug": "manual", "name": "Manual entry / analyst research",
        "access_method": "MANUAL", "licence": "Internal", "redistributable": 0,
        "notes": "Only for reconciliation decisions. Never a substitute for a primary source.",
    },
)


def register_all(conn: sqlite3.Connection) -> dict[str, int]:
    from polimarket.collectors import ogd

    ids = {spec["slug"]: repo.register_source(conn, **spec) for spec in TIER1}  # type: ignore[arg-type]
    ids["ogd_api"] = ogd.register(conn)
    return ids
