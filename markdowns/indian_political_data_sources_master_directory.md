# Master Directory: Indian Political Data Sources, APIs & Raw Data Repositories

**Scope:** All-India Political Intelligence, Candidate Networks, Governance, Local Bodies, Legislative, Financial & Procurement Data  
**Objective:** Maximum Raw & Structured Data Acquisition across all Verified Sources  
**Updated:** 27 August 2026

---

## 1. Electoral & Candidate Filings (The Ground Truth Core)

### A. Election Commission of India (ECI) Primary Portals

| Portal / API | Endpoint / URL | Access Method | Format / Structure | Data Yield |
|---|---|---|---|---|
| **ECI Candidate Affidavit Repository** | `https://affidavit.eci.gov.in` | POST + CSRF token via Laravel web form | HTML tables & Form 26 PDF scans | **Every candidate since 2019** (Lok Sabha & State Assemblies): Name, party, nomination status (Accepted/Rejected/Withdrawn), age, education, declared assets, liabilities, pending criminal cases. |
| **ECI Statistical Reports & Results Archive** | `https://eci.gov.in/statistical-reports/` | Direct PDF / HTML table links | PDF / Historical Tabular Data | **1951 to Present:** Complete election results for every General Election and State Assembly election. Constituency-wise voter counts, winning margins, vote shares, polling station counts. |
| **ECI Bye-Election & Result Portals** | `https://results.eci.gov.in` | URL Params / Static HTML tables | JSON / Dynamic HTML | Real-time counting rounds, candidate vote tallies, postal ballot vs EVM vote splits. |
| **Chief Electoral Officer (CEO) State Portals (e.g. Gujarat)** | `https://ceo.gujarat.gov.in`<br/>*(Also `ceomaharashtra.gov.in`, `ceouttarpradesh.nic.in`, etc.)* | Static PDF downloads | Scanned / Text Form 20 PDFs | **Form 20 (Booth-Level Result Sheets):** Exact vote counts per polling booth for every village/ward. Polling station voter roll sizes, valid votes, EVM counts. |

#### 🛠️ Automation Recipe for `affidavit.eci.gov.in`:
1. `GET https://affidavit.eci.gov.in/` $\rightarrow$ Extract CSRF token from `<meta name="csrf-token" content="...">` and store session cookie.
2. `POST /CandidateCustomFilter` with parameters:
   * `electionType`: e.g. `18-AC-GENERAL-3-31` (Gujarat 2022) or `24-PC-GENERAL-1-46` (LS 2024).
   * `states`: State code (e.g. `S06` for Gujarat, `S13` for Maharashtra).
   * `constId`: Assembly/Parliamentary Constituency Number.
3. Extract Candidate ID, nomination status, and trigger `increaseDownloadCount` POST to obtain Form 26 PDF download link `/affidavit-pdf-download/{pdfUrl}`.

---

### B. State Election Commissions (Local Body Elections: SECs)
*Local body elections (Panchayats & Municipalities) are administered by **State Election Commissions**, NOT the ECI.*

| Portal | URL / Endpoints | Access Method | Data Yield |
|---|---|---|---|
| **Gujarat SEC** | `https://sec.gujarat.gov.in` | HTML / PDF Gazette Downloads | Nagarpalika, Taluka Panchayat, District Panchayat election notifications, candidate rosters, winner names, party affiliations. |
| **Maharashtra SEC** | `https://mahasec.maharashtra.gov.in` | Static HTML / PDF lists | Zilla Parishad, Panchayat Samiti, Municipal Corporation & Council candidates and winners. |
| **State SECs (All India)** | `sec.[statename].gov.in` or `sec.[state].nic.in` | HTML / PDF Gazettes | 3-tier Panchayati Raj and Urban Local Body representatives across all 28 states. |

---

### C. Academic & Cleaned Curated Election Datasets

| Dataset / Portal | URL / Endpoint | Access Method | Licence | What it Gives |
|---|---|---|---|---|
| **TCPD Lok Dhaba (Ashoka Univ)** | `https://lokdhaba.ashoka.edu.in` | CSV Direct Download / REST | Free with citation | **1962–Present:** Candidate-level election data for all Lok Sabha and Vidhan Sabha elections. Incumbency datasets, party code standardization, constituency delimitation mapping. |
| **TCPD Indian Elections Data Portal** | `https://lokdhaba.ashoka.edu.in/docs` | CSV Bulk Downloads | Free with citation | Complete downloadable CSV files of all Indian legislative elections. |
| **ADR / MyNeta** | `https://www.myneta.info` | HTML Tables (`?action=show_candidates`) | Research / Attribution | Pre-extracted Form 26 tables, candidate wealth progression across past elections, criminal case breakdown. |
| **DataMeet Election Repositories** | `https://github.com/datameet/` | Git / GeoJSON / Shapefiles | ODbL / Open | Constituency shapefiles (PC and AC boundaries), delimitation geo-coordinates, polling station locations. |

---

## 2. Legislative & Parliamentary Data

| Portal | URL / Endpoint | Access Method | Data Available |
|---|---|---|---|
| **Sansad (Parliament of India)** | `https://sansad.in/ls` (Lok Sabha)<br/>`https://sansad.in/rs` (Rajya Sabha) | Static HTML / URL search | Parliamentary questions asked by MPs, ministry replies, participation in debates, private member bills, parliamentary committee assignments. |
| **Parliament Digital Library** | `https://eparlib.nic.in` | Search / PDF Downloads | Verbatim transcripts of Lok Sabha and Rajya Sabha proceedings since 1952. |
| **National eVidhan Application (NeVA)** | `https://neva.gov.in`<br/>*(State portals: `gujarat.neva.gov.in`, `up.neva.gov.in`, etc.)* | Static HTML / REST endpoints | State Assembly proceedings, Vidhan Sabha member questions, tabled bills, committee reports (Sept 2023 onward). |
| **PRS Legislative Research** | `https://prsindia.org/mptrack`<br/>`https://prsindia.org/mlatrack` | Static HTML scraping | **CC BY 4.0:** Cleaned metrics on MP/MLA attendance, questions, debates, private member bills introduced. |

---

## 3. Local Governance, Panchayats & Rural Development

| Portal / System | URL / Endpoint | Access Method | Data Yield |
|---|---|---|---|
| **eGramSwaraj (Ministry of Panchayati Raj)** | `https://egramswaraj.gov.in` | URL Params / REST endpoints | **250,000+ Gram Panchayats:** Elected Sarpanches, ward members, GP development plans, approved budget allocations, receipts & expenditures. |
| **AuditOnline (MoPR)** | `https://auditonline.gov.in` | REST API / GET reports | Financial audit reports for Gram Panchayats, Taluka Panchayats, and District Panchayats. |
| **Local Government Directory (LGD)** | `https://lgdirectory.gov.in` | Web / OGD REST API | Master administrative hierarchy codes: State $\rightarrow$ District $\rightarrow$ Sub-Division $\rightarrow$ Taluka/Block $\rightarrow$ Gram Panchayat $\rightarrow$ Village $\rightarrow$ Urban Local Body $\rightarrow$ Ward. |
| **MPLADS eSAKSHI Portal** | `https://mplads.mospi.gov.in` | Static HTML / Work search | Lok Sabha & Rajya Sabha MP Local Area Development Scheme expenditure, recommended works, sanctioned amounts, contractor allocations. |
| **MGNREGA Public Data** | `https://nrega.nic.in` | Static HTML / Report links | Gram Panchayat-level works, expenditure, labor muster rolls, asset creation lists, social audit reports. |
| **Pradhan Mantri Awas Yojana - Gramin (PMAY-G)** | `https://rhreporting.nic.in` | URL Params / Static Reports | Village-wise beneficiary lists, housing sanctions, installment disbursements. |
| **Swachh Bharat Mission (Gramin)** | `https://sbm.gov.in/sbmphase2/` | URL Params / Reports | Village-level sanitation infrastructure, toilet coverage, ODF status records. |

---

## 4. Public Procurement, Government Tenders & Corporate Links

| Portal / API | URL / Endpoint | Access Method | Data Yield |
|---|---|---|---|
| **Open Government Data (OGD) Platform India** | `https://data.gov.in`<br/>API: `https://api.data.gov.in/resource/{id}` | REST API with API Key (JSON/XML) | 285,000+ datasets: MCA company master data, Census amenities, infrastructure, agriculture, public finance. |
| **Central Public Procurement Portal (CPPP)** | `https://eprocure.gov.in` | Static HTML / Search | Central ministry tenders, tender awards, contractor names, bid values. |
| **State e-Procurement Portals** | e.g. `https://tender.nprocure.com` (Gujarat), `https://mahatenders.gov.in` | Static HTML / Search | State, district, and municipal public works tenders and contractor assignments. |
| **Government e-Marketplace (GeM)** | `https://bidplus.gem.gov.in/all-bids` | Public Bid Search | Government procurement bids, purchase contracts, participating suppliers. |
| **MCA Company Master Data on OGD** | OGD Resource: `0bd2c054-87d4-4b58-b134-cedd3d182d10` | REST API | Corporate details: CIN, Company Name, Class, Paid-up Capital, Registered Office address, ROC. |
| **ZaubaCorp / Tofler / Instafinancials** | `https://www.zaubacorp.com` | Web Search | Director-to-company links, DIN search (mapping politicians to corporate directorships). |

---

## 5. Judicial, Court Cases & Legal Findings

| Portal | URL / Endpoint | Access Method | Data Yield |
|---|---|---|---|
| **IndianKanoon** | `https://indiankanoon.org` | Search API / Static HTML (`/search/?formInput=...`) | **Full-text Court Judgments:** Supreme Court, all High Courts, and Tribunals. Election petitions (e.g. *RPA 1951* challenges), criminal revision petitions, corruption trials. |
| **Supreme Court of India Case Portal** | `https://main.sci.gov.in` / `https://judgments.ecourts.gov.in` | Search / Case Number | Supreme Court orders, Special Leave Petitions (SLPs), Constitution Bench verdicts on electoral laws. |
| **National Judicial Data Grid (NJDG) / eCourts** | `https://njdg.ecourts.gov.in`<br/>`https://services.ecourts.gov.in` | Search (Single lookup/CAPTCHA) | District court criminal and civil trial status, case pendency records. |

---

## 6. Political Party Organizations & Local News Intelligence

| Source Type | Source Name & URLs | Yield / Purpose |
|---|---|---|
| **Party Official Portals** | `https://www.bjp.org`, `https://bjpgujarat.org`<br/>`https://www.inc.in`, `https://incgujarat.com`<br/>`https://aamaadmiparty.org` | National/State office-bearers, district party presidents, state executive lists, candidate announcement lists. |
| **State Government Gazettes** | e.g. Gujarat Government Resolutions: `https://gil.gujarat.gov.in/GovernmentResolutions.aspx` | Official administrative transfers, District Collectors, DDOs, SPs, TDO civil lists. |
| **Regional Vernacular Media** | Nobat (`nobat.com`), Sanj Samachar (`sanjsamachar.net`), Sandesh (`sandesh.com`), Divya Bhaskar (`divyabhaskar.co.in`), Aajkaal Daily (`aajkaaldaily.com`) | District party appointments, mandal heads, municipal council alliances, local political defections. |

---

## 7. Polimarket Acquisition Pipelines & CLI Recipes

```bash
# 1. Sync 285,000+ Open Government Data (data.gov.in) datasets catalogue
uv run polimarket ogd-sync --page-size 500

# 2. Extract priority raw Census/LGD/Sanitation files
uv run polimarket collect-ogd-raw --curated-priority

# 3. Pull Gujarat SEC & Official District manifest documents
uv run polimarket collect-official-raw --limit 20

# 4. Ingest eGramSwaraj and AuditOnline Panchayat reports
uv run polimarket collect-local-finance-raw --limit 20

# 5. Harvest PRS Legislative Research & Sansad links
uv run polimarket collect-legislative-raw

# 6. Harvest Public Works (MPLADS / MGNREGA / GeM)
uv run polimarket collect-works-raw --source all

# 7. Harvest District Party Organization Networks
uv run polimarket collect-party-organization

# 8. Cross-verify primary statutory records against mirrors
uv run polimarket verify-cross
```
