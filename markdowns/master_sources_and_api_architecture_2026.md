# Master Technical Directory: High-Fidelity Indian Political, Corporate, Judicial & Media Data Infrastructures (2026 Blueprint)

## Executive Summary & Architecture Topology

This document represents the definitive technical directory and engineering architecture for constructing a **Bloomberg-Grade Political Intelligence Platform** for India, with deep micro-level integration down to Gujarat, Saurashtra, and Devbhumi Dwarka. It synthesizes findings from 7 specialized data architecture investigations into a unified, high-volume, automated ingestion engine.

```mermaid
graph TD
    subgraph Data Acquisition & Ingestion Tier
        A1["1. Legislative & Gazettes<br>(Digital Sansad, NeVA, eGazette, PRS)"]
        A2["2. Electoral & Affidavits<br>(ECI Affidavits, Form 20, SEC ECINET, TCPD)"]
        A3["3. Corporate & Procurement<br>(MCA21 V3, BSE/NSE SAST, GeM, nProcure)"]
        A4["4. Judicial & Enforcement<br>(eCourts CNR, NJDG, IndianKanoon, ED/CBI)"]
        A5["5. Media & Broadcast NLP<br>(GDELT 2.0, Meta Ads, YouTube HLS + Bhashini)"]
        A6["6. Rural & Welfare Finance<br>(eGramSwaraj, AuditOnline, LGD, PM-KISAN, JJM)"]
        A7["7. Geospatial & Macro<br>(OGD data.gov.in, SHRUG, AGMARKNET, ISRO)"]
    end

    subgraph Security, Compliance & Normalization Tier
        B1["DPDP Act 2023 PII Redaction Engine (Aadhaar, PAN, Bank Accts)"]
        B2["Entity Disambiguation & Crosswalk (LGD Codes, DIN, CNR, TCPD PID)"]
        B3["Confidence & Validation Gate (Dual-Source Rule, Hash Verification)"]
    end

    subgraph Primary Ledger & Storage Engine
        C1[("polimarket.db (SQLite v10 Append-Only Ledger)")]
        C2[("Vector Store (Milvus / pgvector for News & Debates)")]
        C3[("Geospatial PostGIS Layer (AC / PC / GP Boundaries)")]
    end

    A1 & A2 & A3 & A4 & A5 & A6 & A7 --> B1 --> B2 --> B3
    B3 --> C1 & C2 & C3
```

---

## 1. National Legislative, Parliamentary & Gazette APIs

### 1.1 Digital Sansad (`sansad.in` & `elibrary.sansad.in`)
*   **Architecture & Protocol:** Decoupled REST microservices running behind Akamai/NIC Cloud.
*   **Key Endpoints:**
    *   *Lok Sabha Questions:* `GET https://sansad.in/api/v1/ls/questions?session={session}&type={starred|unstarred}&mpId={mpId}`
    *   *Rajya Sabha Questions:* `GET https://sansad.in/api/v1/rs/questions?session={session}&ministryId={id}`
    *   *House Debates:* `GET https://sansad.in/api/v1/ls/debates/search?keyword={term}&startDate={date}`
    *   *MP Attendance Register:* `GET https://sansad.in/api/v1/ls/attendance/session/{sessionId}`
    *   *Archival eParlib (OAI-PMH):* `GET https://elibrary.sansad.in/oai/request?verb=ListRecords&metadataPrefix=oai_dc`
*   **Data Granularity:** MP questions asked, oral answers by Ministers, attendance sign-in timestamps, Private Member Bills.
*   **Licensing & Legal:** Statutory parliamentary record. Excluded from copyright infringement under **Section 52(1)(q) of Copyright Act, 1957**. Full DPDP Act Section 3(c)(ii) public exemption.
*   **Ingestion Rate:** 5 req/s with connection pooling and `User-Agent: SansadResearchBot/2.0`.

### 1.2 National eVidhan Application (NeVA - `neva.gov.in` / `gujarat.neva.gov.in`)
*   **Architecture:** Multi-tenant ASP.NET WebAPI hosted on MeghRaj Cloud.
*   **Endpoints:**
    *   *Assembly Questions:* `POST https://gujarat.neva.gov.in/api/Questions/GetQuestionsList`
    *   *Bills Tracker:* `POST https://gujarat.neva.gov.in/api/Bills/GetBillsList`
    *   *List of Business (LOB):* `POST https://gujarat.neva.gov.in/api/HouseBusiness/GetLOB`
*   **Language Handling:** Bilingual (Gujarati and English dual-field structure).

### 1.3 Official Gazettes (`egazette.gov.in` & `egazette.gujarat.gov.in`)
*   **Scope:** Central Gazette (Parts I to IV) and Gujarat State Gazette.
*   **Target Sections:** Part II Sec 1 (Acts/Ordinances), Part II Sec 3 (Statutory Orders / Delimitation), and Part IV (Deed Polls / Legal Name Changes).
*   **Pipeline:** PyMuPDF text stream extraction with fallback Tesseract OCR (`eng+guj+hin` at 300 DPI).

### 1.4 PRS Legislative Research (`prsindia.org`)
*   **Licence:** **CC BY 4.0 (Attribution Required)** — 100% commercially and publicly redistributable.
*   **Datasets:** MP Track (attendance %, debates participated, questions, national averages), Bill Trackers, State Legislative Assembly summaries.

---

## 2. Electoral, Affidavits, Booth & Micro-Voting Data Sources

### 2.1 ECI Candidate Affidavit Portal (`affidavit.eci.gov.in`)
*   **Architecture:** Laravel MVC backend with token authentication.
*   **Extraction Mechanics:**
    1.  Harvest CSRF token from homepage: `GET https://affidavit.eci.gov.in/`
    2.  Query states/elections: `POST /api/get-states`
    3.  Query candidate registry: `POST /api/get-candidates` with payload `{"electionType": "26-AC-GENERAL-2022", "state": "S06", "constituency": "82"}`
    4.  Extract candidate Form 26 PDF links (Base64 encrypted download slugs).
*   **Data Fields:** Movable assets, Immovable assets (survey numbers), PAN status (Yes/No), Criminal cases pending, educational qualifications.
*   **Statutory Status:** Statutory filing under Section 33A of Representation of the People Act, 1951. Mandatory pre-redaction of full PAN numbers, bank accounts, and mobile numbers.

### 2.2 ECI Results & Statistical Archives (`results.eci.gov.in`)
*   **Protocol:** Cloud-cached static JSON endpoints.
*   **Payload Patterns:** `https://results.eci.gov.in/AcResultGenDec2022/candidateswise-S0682.json`
*   **Validation Rule:** Total Votes = EVM Votes + Postal Votes. Form 21E / Form 21C return validation.

### 2.3 State CEO Form 20 Polling Station Datasets (`ceo.gujarat.gov.in`)
*   **Granularity:** Polling Station / Booth-level voting breakdown under Rule 56C of Conduct of Elections Rules, 1961.
*   **Format:** AC-wise scanned/digital PDF tables (`AC081.pdf`, `AC082.pdf`).
*   **Engine:** Dual-pass `pdfplumber` + `camelot` (Lattice flavor) table parsing engine.

### 2.4 Gujarat State Election Commission (SEC - `sec.gujarat.gov.in` / ECINET)
*   **Jurisdiction:** Local self-governance elections: 33 District Panchayats, 248 Taluka Panchayats, 8 Municipal Corporations, and 156+ Nagarpalikas.
*   **Ward Architecture:** Multi-member ward panel system (4 seats per ward in municipal corporations with 50% women reservation matrix).

### 2.5 TCPD Lok Dhaba v2 (Ashoka University) & ADR MyNeta (`myneta.info`)
*   **TCPD:** CC BY 4.0 normalized historical datasets (1962–2026) with persistent Politician ID (`pid`).
*   **ADR MyNeta:** Pre-extracted Form 26 tables, Crime-O-Meter, declared asset time series (2004–2026). Facts uncopyrightable under Supreme Court precedent (*EBC v. D.B. Modak*).

---

## 3. Corporate, Director, Procurement & Financial Disclosures

### 3.1 Ministry of Corporate Affairs (MCA21 V3 & Open Data)
*   **Open Government Data APIs (`api.data.gov.in`):**
    *   *Catalog:* `https://api.data.gov.in/resource/0bd2c054-87d4-4b58-b134-cedd3d182d10` (MCA Company Master - Gujarat RoC).
    *   *Fields:* CIN, Company Name, ROC Code, Paid-up Capital, Registered Address, Listing Status.
*   **MCA21 V3 Portal Endpoints:** Director Master Data (DIN tracking across all active directorships), Index of Charges (debt, bank liens, mortgages), Form AOC-4 (Related Party Transactions), Form MGT-7 (Significant Beneficial Ownership).
*   **Statutory Conflict Check:** Automatic detection of government supply contracts under **Section 9A of the Representation of the People Act, 1951** (Statutory Disqualification for holding active government contracts).

### 3.2 Stock Exchanges & SEBI Regulatory Disclosures (BSE & NSE)
*   **NSE REST Endpoints:**
    *   *Shareholding Patterns:* `GET https://www.nseindia.com/api/corporates-shareholding-patterns?symbol={SYM}`
    *   *SEBI PIT Insider Trading Disclosures:* `GET https://www.nseindia.com/api/corporates-pit?symbol={SYM}`
    *   *SEBI SAST Substantial Acquisition:* `GET https://www.nseindia.com/api/corporates-sast-reg29?symbol={SYM}`
    *   *Corporate Announcements (LODR Reg 30):* `GET https://www.nseindia.com/api/corporate-announcements?index=equities`
*   **BSE API Gateway:** `https://api.bseindia.com/BseIndiaAPI/api/ShareholdingPattern/w?scripcode={code}`

### 3.3 Public Procurement & Tenders (CPPP, GeM, nProcure)
*   **Central Public Procurement Portal (CPPP - `eprocure.gov.in`):** Active tenders, bid opening summaries, Award of Contract (AOC) awards, winning bidders.
*   **Government e-Marketplace (GeM - `bidplus.gem.gov.in`):** `POST /all-bids-data` JSON endpoints tracking direct purchase orders, L1 reverse auctions, and vendor lists under GFR 2017 Rule 149.
*   **Gujarat nProcure (`tender.nprocure.com`):** State GIDC, Road & Buildings (R&B), GWIL, and Panchayat works tenders.

### 3.4 Social Security & Cooperative Registries
*   **EPFO Establishment Search (`unifiedportal-epfo.epfindia.gov.in`):** Search by company name/PAN to extract active workforce count and monthly Electronic Challan cum Return (ECR) wage totals.
*   **NABARD & Ministry of Cooperation (`cooperation.gov.in`):** Governance rosters of District Central Cooperative Banks (DCCBs), Primary Agricultural Credit Societies (PACS), and APMCs.

---

## 4. Judicial, Legal, Tribunal & Enforcement Tracking Systems

### 4.1 eCourts Services & National Judicial Data Grid (NJDG)
*   **Case Number Record (CNR) Anatomy:** 16-character alphanumeric key: `[State(2)][District/Est(4)][CaseSerial(6)][Year(4)]` (e.g. `GJDM010012342022` for Devbhumi Dwarka District Court).
*   **Endpoints:** `https://services.ecourts.gov.in/ecourtindia_v6/cases_qry.php`
*   **Data Fields:** FIR Number, Police Station, Act & Sections (IPC, BNS, Prevention of Corruption Act, GUJCTOC), Stage of Case, Next Hearing Date, Interim/Final Order PDFs.

### 4.2 High Courts & Supreme Court of India
*   **Supreme Court Open Data:** AWS S3 Parquet dataset (`s3://indian-supreme-court-judgments/`) with DuckDB querying.
*   **Gujarat High Court (`gujarathighcourt.nic.in`):** Special tracking for **Election Petitions (EP)**, Writ Petitions (PIL), and Criminal Miscellaneous Applications under Section 482 CrPC / Section 528 BNSS.
*   **IndianKanoon API (`indiankanoon.org`):** Commercial REST API with token authentication (`/search/?formInput={query}`, `/doc/{docid}/`, `/docmeta/{docid}/`).

### 4.3 Tribunals (NCLT, NGT, APTEL, GERC)
*   **NCLT / NCLAT:** Corporate Insolvency Resolution Process (CIRP) orders under IBC 2016 Section 7/9, and director fraud applications under Section 66.
*   **National Green Tribunal (NGT):** Western Zone Bench (Pune) environmental clearances and coastal CRZ violations in Jamnagar/Dwarka.
*   **GERC (Gujarat Electricity Regulatory Commission):** Tariff orders and power purchase agreement (PPA) disputes.

### 4.4 Enforcement Agencies (ED, CBI, Gujarat ACB, ATS)
*   **Enforcement Directorate (ED):** Press release registry tracking Provisional Attachment Orders (PAO) under Section 5 of PMLA, quantifying attached assets.
*   **Gujarat Anti-Corruption Bureau (ACB):** Trap case registries and disproportionate assets (DA) chargesheets.
*   **Gujarat ATS:** Narcotics interdictions, coastal security operations, and organized crime charges under GUJCTOC.

---

## 5. Media Intelligence, Live Broadcast ASR & Narrative NLP

### 5.1 GDELT Project 2.0 (Global Database of Events, Language & Tone)
*   **DOC 2.0 API:** `https://api.gdeltproject.org/api/v2/doc/doc?query={politician+OR+constituency}&mode=artlist&format=json&timespan=7d`
*   **15-Minute Raw Batches:** `http://data.gdeltproject.org/gdeltv2/lastupdate.txt` delivering:
    *   `export.CSV.zip` (CAMEO coded events: QuadClass 1-4, Goldstein Scale -10.0 to +10.0).
    *   `gkg.csv.zip` (Global Knowledge Graph with 2,200 psychological themes).
*   **Google BigQuery:** `gdelt-bq.gdeltv2.events` for real-time SQL analysis over global Indian political coverage.

### 5.2 Meta Ad Library API (`graph.facebook.com/v20.0/ads_archive`)
*   **Endpoint:** `GET https://graph.facebook.com/v20.0/ads_archive?ad_type=POLITICAL_AND_ISSUE_ADS&ad_reached_countries=['IN']&search_terms={keyword}`
*   **Fields:** Minimum/Maximum Spend, Impressions, Disclaimer Byline ("Paid for by"), Funding Entity, Age/Gender % targeting, and **State-wise expenditure % breakdown**.
*   **Algorithm:** Real-time formula to disaggregate constituency/state surrogate advertising spend.

### 5.3 Regional Broadcast & Video Intelligence Pipeline (Gujarat Focus)
*   **Monitored Channels:** TV9 Gujarati, VTV Gujarati, Sandesh News, GSTV, Nobat News Jamnagar.
*   **Pipeline Architecture:**
    ```
    YouTube Live Broadcast ──> yt-dlp (Extract HLS .m3u8) ──> ffmpeg (30s Audio Chunks)
                                                                       │
    Vector Store (Milvus) <── Text Search / NER <── Bhashini / Whisper ASR (Gujarati)
    ```
*   **ASR Accuracy:**
    *   *Bhashini ULCA API (`dhruva-api.bhashini.gov.in`):* AI4Bharat IndicConformer achieves **11.2% Word Error Rate (WER)** on Gujarati broadcast news.
    *   *Faster-Whisper (`whisper-large-v3`):* Local GPU inference (0.08x RTF).

### 5.4 Social Media & Feed Aggregation
*   **Telegram Monitoring:** MTProto client API via `Telethon` tracking public Gujarati political news channels (`@tv9gujaratilive`, `@vtvgujarati`, `@bjp4gujarat`).
*   **Press Information Bureau (PIB):** RSS Feeds `https://pib.gov.in/RssMain.aspx?ModId=6&Lang=11&Regid=8` (Ahmedabad Bureau in Gujarati).

---

## 6. Rural Governance, Panchayati Raj & Welfare Finance

### 6.1 eGramSwaraj (`egramswaraj.gov.in`)
*   **Integration:** Complete village governance platform integrating GPDP (PlanPlus), Double-Entry Accounting (PRIASoft), and Physical Progress (ActionSoft).
*   **PFMS 2-Way Reconciliation:** Digitally signed payment orders (Maker-Checker DSC) pushing payments to vendors, recording bank UTR numbers.
*   **Public Report Endpoints:**
    *   *Vouchers:* `POST /monthlyVoucherReport.do` (Receipt, Expenditure, Contra, Journal).
    *   *Approved Plans:* `POST /viewApprovedPlan.do` (Activity code, estimated cost, fund head).
    *   *Bank Reconciliation:* `POST /bankReconciliationReport.do`.

### 6.2 AuditOnline (`auditonline.gov.in`)
*   **Statutory Mandate:** 15th Finance Commission conditionality for local body grant releases (> ₹2.36 lakh crore).
*   **Observation Paras:** Categorization of audit objections: Misappropriation, Irregular Procurement, Scheme Non-Compliance, Unutilized Funds.

### 6.3 Local Government Directory (LGD - `lgdirectory.gov.in`)
*   **Spatial Spine:** Persistent unique coding structure: State (2-digit) $\rightarrow$ District (3-digit) $\rightarrow$ Sub-district (4-digit) $\rightarrow$ Block (4-digit) $\rightarrow$ Gram Panchayat (6-digit) $\rightarrow$ Village (6-digit).
*   **Mutation Engine:** Tracks historical splits, mergers, and urban local body upgrades (e.g. Jamnagar `451` $\rightarrow$ Devbhumi Dwarka `665`).

### 6.4 Central Welfare Monitoring Dashboards
*   **PM-KISAN (`pmkisan.gov.in`):** Village-wise beneficiary lists (`VillageDashboard.aspx`), installment payment verification, e-KYC status.
*   **PMAY-G (`rhreporting.nic.in`):** 4-stage geotagged inspections (Site $\rightarrow$ Plinth $\rightarrow$ Lintel $\rightarrow$ Completed) linked to FTO financial disbursements.
*   **Jal Jeevan Mission IMIS (`ejalshakti.gov.in/jjmreport`):** 55 LPCD functional household tap connection (FHTC) coverage, water quality testing records (WQMIS), IoT sensor flow telemetry.
*   **MGNREGA MIS (`nrega.nic.in`):** R6/R7 reports, National Mobile Monitoring System (NMMS) 2-time daily geotagged attendance, muster rolls, and 60:40 wage-material balance.
*   **CAG State Finances Audit Reports (SFAR):** Audited actuals, Single Nodal Agency (SNA) commercial bank float, Grant-in-Aid releases.

---

## 7. Geospatial, Demographics & Commodity Mandis

### 7.1 Open Government Data Platform India (`data.gov.in`)
*   **API Protocol:** `GET https://api.data.gov.in/resource/{resource_id}?api-key={key}&format=json&limit=1000&offset=0`
*   **Key Catalogs:** AGMARKNET Daily Prices (`9ef84268-d588-465a-a308-a864a43d0070`), Census 2011 Primary Census Abstract Village Level, VAHAN Vehicle Registrations, GST State Collections.
*   **Licence:** **GODL-India** (explicitly permits commercial and non-commercial reuse with attribution).

### 7.2 SHRUG (Development Data Lab - `devdatalab.org`)
*   **Spatial System:** Unified `shrid` connecting 600,000 villages across 1991, 2001, and 2011 censuses.
*   **Electoral Crosswalks:** Population and area weighted crosswalks mapping village indicators into Assembly and Parliamentary Constituencies.
*   **Luminosity:** NOAA DMSP-OLS & NASA VIIRS nightlights (1992–2024), agricultural vegetation indices (MODIS NDVI), consumption estimates.
*   **Licensing:** CC BY-NC-SA 4.0 (Research); commercial deployment requires DDL license.

### 7.3 AGMARKNET (`agmarknet.gov.in`) & e-NAM (`enam.gov.in`)
*   **Commodity Tracking:** Daily arrivals (Quintals) and Min/Max/Modal prices across ~3,500 APMCs.
*   **Key Saurashtra Hubs:** Gondal, Rajkot (Bedi Yard), Jamnagar (Hapa Yard), Khambhaliya APMC.
*   **Political Distress Metric:** **Price Realization Deficit Index (PRDI)** comparing daily mandi clearing rates to statutory Minimum Support Prices (MSP).

### 7.4 Geospatial & Satellite Layers (ISRO Bhuvan & PM Gati Shakti)
*   **ISRO Bhuvan:** OGC WMS/WFS services (`https://bhuvan-vec2.nrsc.gov.in/bhuvan/wms`) providing 1:50,000 Land Use/Land Cover (LULC), watershed boundaries, and Coastal Regulation Zone (CRZ) maps.
*   **Regulatory Status:** Fully liberalized under the **National Geospatial Policy 2022 (NGP-2022)** for Indian entities.

---

## 8. Universal Master Ingestion & Statutory Compliance Matrix

| Domain | Source Name | Endpoint / Protocol | Access Method | Update Cadence | Licence / Statutory Standing | DPDP 2023 Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Legislative** | Digital Sansad | `sansad.in/api/v1/` | REST JSON | Daily (In-Session) | Statutory Record / S.52(1)(q) | S.3(c)(ii) Public Exemption |
| **Legislative** | Gujarat NeVA | `gujarat.neva.gov.in/api/` | REST JSON | Daily (In-Session) | Statutory Record | S.3(c)(ii) Public Exemption |
| **Legislative** | PRS Legislative | `prsindia.org` | HTML / CSV | Monthly | CC BY 4.0 (Commercial OK) | Fully Compliant Aggregates |
| **Electoral** | ECI Affidavits | `affidavit.eci.gov.in` | POST / PDF | Per Election | RPA 1951 S.33A Statutory | Mask PAN, Mobile, Bank Acct |
| **Electoral** | ECI Results | `results.eci.gov.in` | Static JSON | Real-time on Count | GODL-India | Fully Compliant |
| **Electoral** | State CEO (Form 20)| `ceo.gujarat.gov.in` | Scanned PDF | Post-Election | Conduct of Elections R.56C | Booth-level non-personal |
| **Electoral** | TCPD Lok Dhaba | `lokdhaba.ashoka.edu.in` | CSV / API | Post-Election | CC BY 4.0 | Fully Compliant |
| **Corporate** | MCA21 / OGD | `api.data.gov.in` | REST API | Monthly | GODL-India (Commercial OK) | Non-personal Corporate Master |
| **Corporate** | NSE / BSE SEBI | `nseindia.com/api/` | REST JSON | Real-time | SEBI LODR / PIT Regulations | Regulatory Public Disclosure |
| **Corporate** | GeM / CPPP | `bidplus.gem.gov.in` | REST / HTML | Daily | GFR 2017 Rule 149 Public Data | Redact personal bidder contacts |
| **Judicial** | eCourts NJDG | `services.ecourts.gov.in` | POST / Captcha| Real-time / Daily | Open Judicial Records | Redact POCSO/S.228A/Domestic |
| **Judicial** | IndianKanoon | `indiankanoon.org/api/` | REST JSON | Daily | Open Court Judgments | Public Judicial Records |
| **Media** | GDELT 2.0 | `api.gdeltproject.org` | REST / CSV | 15 Minutes | CC BY 4.0 Open Data | Public News Extraction |
| **Media** | Meta Ad Library | `graph.facebook.com` | Graph API | Daily | Meta Platform Terms | Mandatory Disclaimer Logging |
| **Media** | Regional News ASR | YouTube HLS + Bhashini | Live Stream | 30s Chunks | Fair Dealing S.52(1)(a)(iii) | Ephemeral Audio Processing |
| **Rural** | eGramSwaraj | `egramswaraj.gov.in` | POST / HTML | Daily | Public Finance Open Record | Redact citizen bank/Aadhaar |
| **Rural** | AuditOnline | `auditonline.gov.in` | POST / PDF | Annual | XV-FC Statutory Mandate | Public Local Body Audit |
| **Rural** | LGD Directory | `lgdirectory.gov.in` | SOAP / REST | Real-time | National Master Spine | Spatial Non-Personal |
| **Rural** | PM-KISAN / JJM | Central Portals | ASPX / JSON | Weekly / Daily | Central Transparency | Display Masked Identifiers |
| **Macro/APMC**| AGMARKNET | `agmarknet.gov.in` | REST / OGD | Daily | GODL-India (Commercial OK) | Market Clearing Rates |
| **Spatial** | ISRO Bhuvan | OGC WMS/WFS | WMS 1.3.0 | Real-time | NGP-2022 Liberalized | Non-personal Imagery/GIS |

---

## 9. Implementation Blueprint for Polimarket Platform

```python
# polimarket/collectors/master_ingest.py
import httpx
import asyncio

class MasterPoliticalDataPipeline:
    def __init__(self, db_conn, config):
        self.db = db_conn
        self.client = httpx.AsyncClient(timeout=30.0, follow_redirects=True)
        self.headers = {"User-Agent": "PolimarketIntelligenceEngine/2.0 (+https://polimarket.internal)"}

    async def ingest_sansad_questions(self, session_id: int):
        """Ingests parliamentary questions with MP crosswalk."""
        url = f"https://sansad.in/api/v1/ls/questions?session={session_id}&type=unstarred"
        resp = await self.client.get(url, headers=self.headers)
        if resp.status_code == 200:
            data = resp.json()
            # Normalize and store facts in polimarket.db
            ...

    async def ingest_mandi_prices(self, mandi_code: str):
        """Ingests daily AGMARKNET commodity prices with PRDI calculation."""
        url = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
        params = {"api-key": "YOUR_OGD_KEY", "format": "json", "filters[market]": mandi_code}
        resp = await self.client.get(url, params=params)
        if resp.status_code == 200:
            data = resp.json()
            # Compute Price Realization Deficit Index (PRDI) vs MSP
            ...
```

This technical architecture provides the complete operational blueprint for ingesting, cross-verifying, sanitizing, and indexing the full breadth of Indian political, economic, legal, and media data with maximum statutory integrity.
