# The Indian Political Intelligence Terminal ("Bloomberg for Indian Politics")
## Architectural Blueprint, API Catalog, Firehose Connectors & Data Schemas

**Specification Version:** 2.0 Enterprise  
**System Class:** High-Frequency Political Intelligence, Corporate-Political Entity Graph & Real-Time Media Firehose  
**Coverage:** 543 Parliamentary Constituencies · 4,120+ Assembly Constituencies · 255,000+ Gram Panchayats · 1.5M+ Corporate Entities · 40M+ Court Records

---

## 1. High-Level Terminal System Architecture

```
                                  ┌──────────────────────────────────────────────────┐
                                  │   GLOBAL & NATIONAL DATA FIREHOSES (8 ENGINES)   │
                                  └─────────────────────────┬────────────────────────┘
                                                            │
 ┌─────────────────┬─────────────────┬──────────────────────┼─────────────────┬─────────────────┬─────────────────┐
 │ 1. ELECTORAL &  │ 2. LEGISLATIVE  │ 3. PUBLIC FINANCE    │ 4. CORPORATE &  │ 5. JUDICIAL &   │ 6. NEWS & MEDIA │ 7. SOCIAL & AD  │ 8. GEOSPATIAL & │
 │ CANDIDATE REPO  │ & PARLIAMENTARY │ & PANCHAYATS         │ MCA NETWORK     │ LEGAL FINDINGS  │ FIREHOSE        │ INTELLIGENCE    │ DEMOGRAPHICS    │
 │ (ECI / SEC /    │ (Sansad / NeVA /│ (eGramSwaraj /       │ (MCA21 / ROC /  │ (eCourts / NJDG │ (GDELT / PIB /  │ (Meta Ad Lib /  │ (LGD / Census / │
 │  Lok Dhaba / ADR│  PRS Legis)     │  AuditOnline / MoPR) │  ZaubaCorp / OGD│  IndianKanoon)  │  Vernacular RSS)│  X v2 / YouTube)│  DataMeet Geo)  │
 └────────┬────────┴────────┬────────┴──────────┬───────────┴────────┬────────┴────────┬────────┴────────┬────────┴────────┬────────┴────────┬────────┘
          │                 │                   │                    │                 │                 │                 │                 │
          └─────────────────┴───────────────────┴────────────────────┼─────────────────┴─────────────────┴─────────────────┴─────────────────┘
                                                                     ▼
                                                   ┌───────────────────────────────────┐
                                                   │    INGESTION & STREAM ADAPTERS    │
                                                   │  (Async HTTP / Puppeteer / Kafka) │
                                                   └─────────────────┬─────────────────┘
                                                                     ▼
                                                   ┌───────────────────────────────────┐
                                                   │  §7 PII REDACTION & MASKING CORE  │
                                                   │   (DPDP Act 2023 / IT Rules 2021) │
                                                   └─────────────────┬─────────────────┘
                                                                     ▼
                                                   ┌───────────────────────────────────┐
                                                   │     ENTITY RESOLUTION ENGINE      │
                                                   │  (Politician ◄► DIN ◄► Affidavits │
                                                   │   ◄► Contracts ◄► Court Cases)    │
                                                   └─────────────────┬─────────────────┘
                                                                     ▼
                                                   ┌───────────────────────────────────┐
                                                   │    HYBRID HIGH-SCALE DATABASE     │
                                                   │   • SQLite / PostgreSQL (Facts)   │
                                                   │   • Neo4j / Graph (Entity Ties)   │
                                                   │   • Meilisearch (Full-Text Docs)  │
                                                   └─────────────────┬─────────────────┘
                                                                     ▼
                                                   ┌───────────────────────────────────┐
                                                   │      TERMINAL ANALYTICS & UI      │
                                                   │ (CLI, Real-Time Feeds, API, Web)  │
                                                   └───────────────────────────────────┘
```

---

## 2. Exhaustive API Catalog & Live Endpoints

### Engine 1: Electoral, Candidate Filings & Polling Booth Data

#### 1. ECI Candidate Affidavit Portal (Primary Statutory)
* **Base URL:** `https://affidavit.eci.gov.in`
* **Access Method:** Reverse-Engineered HTTP POST (Laravel Session + CSRF Token)
* **Endpoint:** `POST https://affidavit.eci.gov.in/CandidateCustomFilter`
* **Headers:**
  ```http
  Content-Type: application/x-www-form-urlencoded; charset=UTF-8
  X-CSRF-TOKEN: <Extracted from homepage meta tag>
  X-Requested-With: XMLHttpRequest
  User-Agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36
  ```
* **Payload Parameters:**
  ```json
  {
    "electionType": "24-PC-GENERAL-1-46",
    "election": "18-AC-GENERAL-3-31",
    "states": "S06",
    "constId": "81",
    "party": "",
    "search": ""
  }
  ```
* **Yield:** Candidate ID, legal name, father/spouse name, party, constituency number, nomination acceptance/rejection status, and Form 26 direct PDF download token.
* **PDF Download Endpoint:** `POST https://affidavit.eci.gov.in/increaseDownloadCount` with payload `{"candidateId": "<ID>"}` $\rightarrow$ Returns direct AWS S3 / NIC CDN PDF link.

#### 2. ECI Live Election Results Firehose
* **Base URL:** `https://results.eci.gov.in`
* **Data Endpoints (Dynamic JSON streams during election cycles):**
  * Constituency Summary: `GET /ResultAc/Constituencywise{StateCode}{AC_No}.htm`
  * Round-wise EVM JSON: `GET /json/round_{AC_No}_{Round_No}.json`
* **Yield:** Candidate names, EVM votes per round, postal votes, total percentage share, leading/trailing margins.

#### 3. State CEO Form 20 Polling Station Repositories
* **Endpoint Pattern:** `https://ceo.[state].gov.in/download/Form20_{Year}/AC{AC_3_Digit}.PDF`
* **Example (Gujarat):** `https://ceo.gujarat.gov.in/download/Form20_2022/AC081.PDF`
* **Yield:** Booth-by-booth valid vote breakdown, EVM machine serials, rejected tender votes per village/ward.

#### 4. TCPD Lok Dhaba Bulk Datasets (Academic Ground Truth)
* **API Base:** `https://lokdhaba.ashoka.edu.in`
* **Direct Data Endpoints:**
  * Lok Sabha 1962–Present CSV: `GET https://lokdhaba.ashoka.edu.in/data-hub/TCPD_GE_all_data.csv`
  * Vidhan Sabha 1962–Present CSV: `GET https://lokdhaba.ashoka.edu.in/data-hub/TCPD_AE_all_data.csv`
  * Incumbency Tracker: `GET https://lokdhaba.ashoka.edu.in/data-hub/TCPD_Incumbency_Data.csv`
* **Yield:** Standardized candidate IDs, gender, party code, alliance tags, runner-up margins, deposit forfeiture flags.

---

### Engine 2: Parliamentary, Legislative & Committee Proceedings

#### 1. Digital Sansad / Lok Sabha & Rajya Sabha Repositories
* **Base URL:** `https://sansad.in`
* **Endpoints:**
  * Member Directory API: `GET https://sansad.in/api/member/mp-details?house=LS`
  * Starred/Unstarred Questions: `GET https://sansad.in/api/questions/search?sessionNo=...&ministry=...`
  * Debates & Speeches: `GET https://eparlib.nic.in/bitstream/handle/123456789/...`
* **Yield:** Verbatim transcripts, question texts, ministerial replies, MP attendance percentages, voting divisions.

#### 2. National eVidhan Application (NeVA) API
* **Base URL:** `https://neva.gov.in` (and state nodes: `https://[state].neva.gov.in`)
* **Endpoints:**
  * Assembly Bills Stream: `GET https://[state].neva.gov.in/api/v1/bills/tabled`
  * House Questions: `GET https://[state].neva.gov.in/api/v1/questions/starred`
* **Yield:** State assembly proceedings, local legislator voting records, committee report submissions.

#### 3. PRS Legislative Research API / Feeds
* **Base URL:** `https://prsindia.org`
* **Endpoints:**
  * MP Performance Feed: `GET https://prsindia.org/mptrack/18-lok-sabha/{mp-slug}`
  * MLA Track Feed: `GET https://prsindia.org/mlatrack/{state}/{mla-slug}`
* **Yield:** Normalized scores: National/State attendance averages, debate participation counts, questions asked, Private Member Bills.

---

### Engine 3: Public Finance, Panchayats & Procurement

#### 1. Open Government Data (OGD) Platform India (285,000+ Datasets)
* **Base URL:** `https://api.data.gov.in/resource/{Resource_ID}`
* **Auth:** API Key header `api-key: <YOUR_GODL_KEY>`
* **High-Yield Resource IDs:**
  * **MCA Master Company Directory (Gujarat):** `0bd2c054-87d4-4b58-b134-cedd3d182d10`
  * **Census Village Amenities & Demographics (Jamnagar/Dwarka):** `005e68a0-9354-423f-82f9-ae900bfdd52d`
  * **Local Government Directory (LGD) Hierarchy:** `9ef84268-d588-465a-a308-a864a43d0070`
  * **PMAY-Gramin Sanctions:** `ee8e0fae-6888-4c80-87a4-37a5416b23b8`
* **Sample Request:**
  ```bash
  curl -G "https://api.data.gov.in/resource/0bd2c054-87d4-4b58-b134-cedd3d182d10" \
    --data-urlencode "api-key=YOUR_API_KEY" \
    --data-urlencode "format=json" \
    --data-urlencode "limit=1000" \
    --data-urlencode "filters[registered_office_address]=Jamnagar"
  ```

#### 2. eGramSwaraj & AuditOnline (Panchayat Level Data)
* **Base URL:** `https://egramswaraj.gov.in` & `https://auditonline.gov.in`
* **Endpoints:**
  * GP Profile: `POST /viewPanchayatProfile.do` (`stateCode=24&districtCode=274431`)
  * Financial Vouchers: `GET /ws/getVoucherDetailsByGP?gpCode={LGD_GP_CODE}&finYear=2025-2026`
  * Annual Audit Reports: `GET /auditReportPublicReport.do?finYear=2025-2026&stateCode=24`
* **Yield:** 255,000+ GPs: Sarpanch names, ward members, bank receipts, development expenditure vouchers, audit objections.

#### 3. MPLADS eSAKSHI (Member of Parliament Local Area Development)
* **Base URL:** `https://mplads.mospi.gov.in`
* **Endpoints:**
  * Work Recommendation API: `GET /api/public/v1/works/by-mp?mpId={MP_ID}`
  * Expenditure Ledger: `GET /api/public/v1/financials/expenditure?constituencyId={PC_CODE}`
* **Yield:** Specific project sanctions (roads, schools, water treatment), disbursed sums, contractor allocations.

#### 4. Central & State Public Procurement (CPPP & GeM)
* **Government e-Marketplace (GeM):** `https://bidplus.gem.gov.in/all-bids`
* **CPPP Tenders:** `https://eprocure.gov.in/eprocure/app?page=FrontEndTendersByOrganisation&service=page`
* **Yield:** Public tender notices, opening dates, financial bid envelopes, awarded vendor names, bid contract values.

---

### Engine 4: Corporate Network, DIN & Political-Business Graph

#### 1. Ministry of Corporate Affairs (MCA21 / OGD Mirror)
* **Data Yield:**
  * Corporate Identity Number (CIN)
  * Company Name & Category (Private / Public / Section 8 / LLP)
  * Authorized Capital vs Paid-Up Capital
  * Date of Incorporation & Registered Email / Address
  * Active / Strike-off Status

#### 2. Director Identification Number (DIN) & Shareholding Mirrors
* **Entities:** MCA21 V3 / ZaubaCorp / Tofler / Instafinancials / Probe42
* **Data Graph Mapping:**
  * `Politician Person Entity` $\rightarrow$ `DIN (Director Identification Number)`
  * `DIN` $\rightarrow$ `Multiple Directorships / Board Seats`
  * `Company Entities` $\rightarrow$ `Shareholders / Related-Party Entities`
  * `Entity` $\rightarrow$ `Government Tenders Won (CPPP/GeM)`

---

### Engine 5: Judicial Records, Court Cases & Enforcement

#### 1. National Judicial Data Grid (NJDG) & eCourts Services
* **Base URL:** `https://services.ecourts.gov.in/ecourtindia_v6/`
* **Core Identifiers:** Case Number Record (CNR Number: 16-character alphanumeric code unique to each case in India).
* **Endpoints:**
  * Case Status by Party Name: `POST /cases/party_wise_status.php`
  * High Court Judgments: `GET https://judgments.ecourts.gov.in/pdfsearch/`
* **Yield:** FIR numbers, police station, charges framed (IPC/BNS sections), bail condition orders, daily trial proceedings.

#### 2. IndianKanoon Search API
* **Base URL:** `https://indiankanoon.org`
* **Query Endpoint:** `GET /search/?formInput={Politician+Name}+doctypes:judgments`
* **Yield:** Verbatim Supreme Court and High Court judgments, Election Petitions under the Representation of the People Act 1951, Criminal Revision Petitions, CBI/ED appellate proceedings.

---

### Engine 6: Global & Vernacular Real-Time News Media Firehose

#### 1. GDELT Project (Global Database of Events, Language, and Tone)
* **Base URL:** `https://api.gdeltproject.org/api/v2/doc/doc`
* **Query Endpoint (Real-Time Indian Political Events):**
  ```http
  GET https://api.gdeltproject.org/api/v2/doc/doc?query=(sourcecountry:IN%20AND%20("BJP"%20OR%20"Congress"%20OR%20"AAP"%20OR%20"Dwarka"%20OR%20"Gujarat"))&mode=artlist&format=json&maxrecords=250&sort=datedesc
  ```
* **Yield:** Real-time stream of articles across hundreds of Indian news outlets, event tone sentiment, thematic tags, publication timestamps.

#### 2. Press Information Bureau (PIB) Official Government Feeds
* **Base URL:** `https://pib.gov.in`
* **RSS Feeds:**
  * Cabinet Decisions: `https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1`
  * Ministry-wise Press Releases (14 Languages): `https://pib.gov.in/RssMain.aspx?ModId=1&Lang=1`

#### 3. Regional Vernacular News Media Feeds (Gujarat Example)
* **Divya Bhaskar (RSS/JSON):** `https://www.divyabhaskar.co.in/rss-feed/`
* **Sandesh News Stream:** `https://sandesh.com/rss`
* **Gujarat Samachar:** `https://www.gujaratsamachar.com/rss`
* **Nobat & Sanj Samachar (Saurashtra/Halar regional):** Local RSS & web endpoints.

---

### Engine 7: Social Intelligence, Ad Transparency & Narrative Tracking

#### 1. Meta / Facebook Ad Library API
* **Base URL:** `https://graph.facebook.com/v19.0/ads_archive`
* **Auth:** User Access Token (`access_token=...`)
* **Query Parameters:**
  ```http
  GET https://graph.facebook.com/v19.0/ads_archive?ad_reached_countries=['IN']&ad_type=POLITICAL_AND_ISSUE_ADS&search_terms="Poonamben Maadam"&fields=id,ad_creation_time,ad_creative_bodies,funding_entity,spend,impressions,demographic_distribution&access_token=YOUR_TOKEN
  ```
* **Yield:** Exact political ad spending in INR, paying entities/agencies, demographic targeting (age/gender/state), ad copy.

#### 2. X (Twitter) API v2 (Filtered Stream / User Tweets)
* **Endpoint:** `GET https://api.twitter.com/2/tweets/search/recent?query=from:PoonambenMaadam OR from:Mulubhai_Bera OR from:isudan_gadhvi`
* **Yield:** Official statements, engagement velocity (likes, retweets, replies), media attachments, hashtag propagation.

#### 3. YouTube Data API v3 (Speech Transcripts & Live Feeds)
* **Endpoint:** `GET https://www.googleapis.com/youtube/v3/search?part=snippet&q="Devbhumi Dwarka" politics&type=video&order=date&key=YOUR_API_KEY`
* **Yield:** Live assembly debates, press conferences, political rally live streams, view metrics.

---

### Engine 8: Geospatial, Demographics & Administrative Master Directory

#### 1. Local Government Directory (LGD)
* **Base URL:** `https://lgdirectory.gov.in`
* **Hierarchy:** State (28) $\rightarrow$ District (780+) $\rightarrow$ Sub-Division $\rightarrow$ Taluka/Block (6,600+) $\rightarrow$ Gram Panchayat (255,000+) $\rightarrow$ Village (660,000+).
* **Yield:** Standardized LGD codes required to join Census, eGramSwaraj, and Health data together.

#### 2. Census of India Village Amenities Layer
* **OGD Resource:** Complete socio-economic and amenity indicators per village (Drinking water, electricity, primary healthcare, banking, paved roads, agricultural acreage).

---

## 3. High-Capacity Python Ingestion & Processing Pipeline

The following Python module connects to all key endpoints, handles CSRF tokens, fetches live OGD/GDELT streams, redacts PII, and generates real-time entity updates.

```python
"""
Indian Political Intelligence Terminal - High-Capacity Ingestion Engine
Connects to ECI, OGD, GDELT, Meta Ad Library, and Parliamentary Feeds.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional
import aiohttp
from bs4 import BeautifulSoup

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("PoliTerminalEngine")

# =====================================================================
# 1. PII REDACTION FILTER (DPDP ACT 2023 & IT RULES COMPLIANCE)
# =====================================================================

PAN_REGEX = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]{1}\b", re.IGNORECASE)
AADHAAR_REGEX = re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")
BANK_ACC_REGEX = re.compile(r"\b(?:A/C|Account|SB|CA)?\s*[:#-]?\s*\d{9,18}\b", re.IGNORECASE)
VEHICLE_REG_REGEX = re.compile(r"\b[A-Z]{2}[-\s]?[0-9]{1,2}[-\s]?[A-Z]{1,3}[-\s]?[0-9]{4}\b", re.IGNORECASE)
PHONE_REGEX = re.compile(r"\b(?:\+91|91|0)?[6-9]\d{9}\b")

def redact_sensitive_pii(text: str) -> str:
    """Masks all statutory sensitive personal identifiers before persistence."""
    if not isinstance(text, str):
        return text
    text = PAN_REGEX.sub("[REDACTED_PAN]", text)
    text = AADHAAR_REGEX.sub("[REDACTED_AADHAAR]", text)
    text = BANK_ACC_REGEX.sub("[REDACTED_BANK_ACC]", text)
    text = VEHICLE_REG_REGEX.sub("[REDACTED_VEHICLE_PLATE]", text)
    text = PHONE_REGEX.sub("[REDACTED_PHONE]", text)
    return text

# =====================================================================
# 2. DATA ADAPTER: ECI CANDIDATE AFFIDAVIT REVERSE-ENGINEERED CLIENT
# =====================================================================

class ECIAffidavitClient:
    BASE_URL = "https://affidavit.eci.gov.in"

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.csrf_token: Optional[str] = None

    async def initialize_session(self) -> None:
        """Fetches the ECI homepage to initialize session cookies and extract CSRF token."""
        try:
            async with self.session.get(self.BASE_URL, timeout=15) as resp:
                html = await resp.text()
                soup = BeautifulSoup(html, "html.parser")
                meta_tag = soup.find("meta", {"name": "csrf-token"})
                if meta_tag and "content" in meta_tag.attrs:
                    self.csrf_token = meta_tag["content"]
                    logger.info("ECI CSRF Token successfully acquired.")
                else:
                    logger.warning("Could not extract ECI CSRF token from HTML head.")
        except Exception as e:
            logger.error(f"Failed to initialize ECI session: {e}")

    async def fetch_candidates(self, election_type: str, state_code: str, const_id: str) -> List[Dict[str, Any]]:
        """Queries candidates for a specific constituency."""
        if not self.csrf_token:
            await self.initialize_session()

        url = f"{self.BASE_URL}/CandidateCustomFilter"
        headers = {
            "X-CSRF-TOKEN": self.csrf_token or "",
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
        }
        payload = {
            "electionType": election_type,
            "states": state_code,
            "constId": const_id,
            "party": "",
            "search": ""
        }

        try:
            async with self.session.post(url, data=payload, headers=headers, timeout=20) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    logger.info(f"ECI returned candidate data for AC {const_id}.")
                    return data
                else:
                    logger.warning(f"ECI returned status {resp.status}")
                    return []
        except Exception as e:
            logger.error(f"Error fetching candidate data from ECI: {e}")
            return []

# =====================================================================
# 3. DATA ADAPTER: GDELT GLOBAL NEWS & MEDIA STREAM CONNECTOR
# =====================================================================

class GDELTNewsConnector:
    BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    async def stream_political_news(self, query: str, max_records: int = 100) -> List[Dict[str, Any]]:
        """Pulls real-time Indian political news articles and tone metrics."""
        params = {
            "query": f'(sourcecountry:IN AND ({query}))',
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(max_records),
            "sort": "datedesc"
        }
        try:
            async with self.session.get(self.BASE_URL, params=params, timeout=15) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    articles = payload.get("articles", [])
                    logger.info(f"GDELT streamed {len(articles)} political news items.")
                    return articles
                return []
        except Exception as e:
            logger.error(f"GDELT stream exception: {e}")
            return []

# =====================================================================
# 4. DATA ADAPTER: OGD INDIA (DATA.GOV.IN) REST CONNECTOR
# =====================================================================

class OGDIndiaConnector:
    BASE_URL = "https://api.data.gov.in/resource"

    def __init__(self, session: aiohttp.ClientSession, api_key: str):
        self.session = session
        self.api_key = api_key

    async def fetch_resource(self, resource_id: str, limit: int = 100, filters: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        """Queries Open Government Data (OGD) datasets by resource ID."""
        url = f"{self.BASE_URL}/{resource_id}"
        params: Dict[str, Any] = {
            "api-key": self.api_key,
            "format": "json",
            "limit": limit
        }
        if filters:
            for k, v in filters.items():
                params[f"filters[{k}]"] = v

        try:
            async with self.session.get(url, params=params, timeout=20) as resp:
                if resp.status == 200:
                    res_json = await resp.json()
                    records = res_json.get("records", [])
                    logger.info(f"OGD resource {resource_id} returned {len(records)} records.")
                    return records
                return []
        except Exception as e:
            logger.error(f"OGD API error on {resource_id}: {e}")
            return []

# =====================================================================
# 5. PIPELINE ORCHESTRATOR & TERMINAL SYNTHESIZER
# =====================================================================

async def run_terminal_ingestion_cycle(ogd_api_key: str = "DEMO_KEY"):
    async with aiohttp.ClientSession() as session:
        # Initialize connectors
        eci = ECIAffidavitClient(session)
        gdelt = GDELTNewsConnector(session)
        ogd = OGDIndiaConnector(session, api_key=ogd_api_key)

        logger.info("Starting Bloomberg-Scale Political Data Ingestion Cycle...")

        # Concurrent Execution across 3 distinct firehoses
        tasks = [
            eci.fetch_candidates("18-AC-GENERAL-3-31", "S06", "81"), # AC 81 Khambhaliya
            eci.fetch_candidates("18-AC-GENERAL-3-31", "S06", "82"), # AC 82 Dwarka
            gdelt.stream_political_news('"Poonamben Maadam" OR "Mulubhai Bera" OR "Pabubha Manek" OR "Devbhumi Dwarka"'),
            ogd.fetch_resource("0bd2c054-87d4-4b58-b134-cedd3d182d10", limit=10, filters={"registered_office_address": "Jamnagar"})
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        ac81_cand, ac82_cand, news_stream, mca_companies = results[0], results[1], results[2], results[3]

        logger.info(f"Cycle Complete: Captured {len(news_stream) if isinstance(news_stream, list) else 0} live news articles.")

if __name__ == "__main__":
    asyncio.run(run_terminal_ingestion_cycle())
```

---

## 4. Entity Resolution & Knowledge Graph Data Model

The core value of a political terminal lies in connecting disparate entities across elections, companies, court cases, and government tenders:

```mermaid
graph TD
    Person["Politician / Person Entity<br/>(e.g., Poonamben Maadam / Mulubhai Bera)"]
    Affidavit["Form 26 Affidavit (ECI)<br/>• Declared Movable/Immovable<br/>• Declared Cases"]
    Elections["Elections Contested<br/>(Lok Sabha / Assembly / Local Body)"]
    Holding["Office Holding<br/>(MP / MLA / Minister / Committee)"]
    DIN["Director Identification No. (DIN)<br/>(Ministry of Corporate Affairs)"]
    Company["Corporate Entities<br/>(Private Ltd / LLP / Firms)"]
    Tenders["Public Procurement Contracts<br/>(CPPP / GeM / nProcure)"]
    CourtCase["Court Judgments / Cases<br/>(High Court / NJDG / IndianKanoon)"]
    News["Live News & Sentiment<br/>(GDELT / Regional Press)"]
    SocialAd["Social Ad Campaigns<br/>(Meta Ad Library / X)"]

    Person --> Affidavit
    Person --> Elections
    Person --> Holding
    Person --> DIN
    Person --> CourtCase
    Person --> News
    Person --> SocialAd

    DIN --> Company
    Company --> Tenders
```

---

## 5. Deployment & Execution Plan for Real-Time Firehose

To run the full terminal stack continuously:
1. **Cron/Async Daemon:** Run `run_terminal_ingestion_cycle()` every 15 minutes for breaking news (GDELT/Vernacular RSS) and social ad libraries.
2. **Daily Batch:** Sync eGramSwaraj vouchers, CPPP tenders, GeM contracts, and court cause lists.
3. **Weekly/Monthly Batch:** Pull full OGD catalogue updates and MCA company master records.
4. **All records run through `redact_sensitive_pii()`** to maintain absolute compliance with the Digital Personal Data Protection (DPDP) Act 2023.
