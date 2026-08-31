# Indian Political Intelligence Terminal: Political Matrix, Party Networks & Data Architecture

**Scope:** Devbhumi Dwarka District & Saurashtra Region (Gujarat Baseline) + All-India Political Intelligence Architecture  
**Date:** 27 August 2026  
**Status:** Multi-source Verified & Synthesized against Primary Statutory Portals

---

## 1. Core Operating Axioms & Intelligence Architecture

Any rigorous political intelligence knowledge graph operates under four fundamental engineering and compliance rules:

```
                      ┌────────────────────────┐
                      │   Raw Ingestion Layer  │
                      │  (Multi-Source Fetch)  │
                      └───────────┬────────────┘
                                  │
         ┌────────────────────────┼────────────────────────┐
         ▼                        ▼                        ▼
┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐
│Statutory Primary │    │Curated Academic  │    │Statutory Mirror  │
│(ECI, SEC, NeVA,  │    │(TCPD Lok Dhaba,  │    │(ADR/MyNeta,      │
│ Sansad, Gazette) │    │ PRS Legislative) │    │ IndianKanoon)    │
└────────┬─────────┘    └────────┬─────────┘    └────────┬─────────┘
         │                       │                       │
         └───────────────────────┼───────────────────────┘
                                 ▼
                     ┌───────────────────────┐
                     │ §7 Redaction Pipeline │
                     │ (PAN, Bank, Reg, Addr)│
                     └───────────┬───────────┘
                                 ▼
                     ┌───────────────────────┐
                     │  Append-Only Fact DB  │
                     │  (SQLite Graph Store) │
                     └───────────┬───────────┘
                                 ▼
                     ┌───────────────────────┐
                     │ Cross-Verification    │
                     │ (Primary + Mirror)    │
                     └───────────┬───────────┘
                                 ▼
                     ┌───────────────────────┐
                     │   Publication Gate    │
                     │  (Redistributable=1   │
                     │   & Multi-Verified)   │
                     └───────────────────────┘
```

1. **No Source = No Fact:** Every atomic data point is tied to an explicit `source_id`, content-addressed `snapshot_id`, and `observed_at` timestamp.
2. **Old Source ≠ Current Fact:** Facts carry finite freshness decay windows (`stale_after_days`, `last_checked_at`, `valid_from`/`valid_to`).
3. **Never Overwrite:** Updates insert superseding records (`is_current=0` for older revisions) preserving full historical auditability.
4. **Declared ≠ Verified:** Self-attested declarations (Form 26, nomination papers) are strictly differentiated from independently corroborated findings and judicial judgments (*Allegation ≠ Finding ≠ Conviction*).

---

## 2. Devbhumi Dwarka & Saurashtra: Key Political Figures & Network Matrix

```mermaid
graph TD
    subgraph National_State_Reps ["National & State Representatives"]
        PM["Poonamben Maadam (BJP)<br/>MP, 12-Jamnagar PC (3rd Term)"]
        MB["Mulubhai Bera (BJP)<br/>MLA, 81-Khambhaliya<br/>Cabinet Minister (Tourism/Environment)"]
        PVM["Pabubha Manek (BJP)<br/>MLA, 82-Dwarka<br/>8-Term Record (1990-2026)"]
    end

    subgraph Party_District_Command ["District & State Party Apparatus"]
        MG["Mayur Gadhvi<br/>BJP Devbhumi Dwarka President"]
        PA["Palbhai Ambaliya<br/>INC Devbhumi Dwarka President"]
        IG["Isudan Gadhvi<br/>AAP Gujarat State President"]
    end

    subgraph Opposition_Challengers ["Key Challengers & Network"]
        JPM["Advocate J.P. Maraviya (INC)<br/>2024 LS Runner-up"]
        MRK["Mulubhai Kandoriya (INC)<br/>2022 Dwarka Runner-up"]
        VM["Vikrambhai Maadam (INC)<br/>Former MP & MLA Khambhaliya"]
    end

    subgraph Local_Government ["Local Body Governance (April 2026 SEC Cycle)"]
        DP["Devbhumi Dwarka District Panchayat<br/>(22 Seats: 1 SC, 1 ST, 2 SEBC, 18 Gen)"]
        TP["4 Taluka Panchayats<br/>(Khambhaliya, Kalyanpur, Bhanvad, Dwarka)"]
        NP["6 Nagarpalikas<br/>(Khambhaliya, Dwarka, Raval, Bhanvad, Salaya, Okha)"]
        GP["239 Gram Panchayats<br/>(Non-Party Elections, 248-249 Villages)"]
    end

    PM --- MG
    MB --- MG
    PVM --- MG
    JPM --- PA
    MRK --- PA
    VM --- PA
    DP --- TP
    TP --- GP
```

### Detailed Person Dossiers

#### 1. Poonamben Hematbhai Maadam (BJP)
* **Constituency / Role:** Member of Parliament (MP), 12-Jamnagar Parliamentary Constituency (encompassing Jamnagar + Devbhumi Dwarka districts).
* **Tenure:** 16th, 17th, and 18th Lok Sabha (elected in 2014, 2019, 2024).
* **Parliamentary & District Portfolios (18th Lok Sabha):**
  * Member, Committee on Public Undertakings (since Aug 2024).
  * Member, Standing Committee on Communications & Information Technology (since Sept 2024).
  * Chairperson, District Development Coordination and Monitoring Committee (DISHA) for Jamnagar and Devbhumi Dwarka.
* **2024 Lok Sabha Victory:**
  * **Votes Polled:** 620,049 (58.98%)
  * **Victory Margin:** 238,008 votes over Advocate J.P. Maraviya (INC - 382,041 votes / 36.34%).
* **Lineage & Network:** Prominent Ahir community leader; daughter of 4-term MLA Hematbhai Maadam; niece of veteran Congress leader Vikrambhai Maadam.

#### 2. Mulubhai Arjanbhai Bera (BJP)
* **Constituency / Role:** Member of Legislative Assembly (MLA), 81-Khambhaliya; Cabinet Minister, Government of Gujarat (Bhupendra Patel Ministry).
* **Cabinet Portfolios (2022–2026):**
  * Minister of Tourism
  * Minister of Cultural Activities
  * Minister of Forest and Environment
  * Minister of Climate Change
* **2022 Assembly Victory:**
  * **Votes Polled:** 77,834 (40.99%)
  * **Margin:** 18,745 votes over Isudan Gadhvi (AAP - 59,089 / 31.12%) and Vikrambhai Maadam (INC - 48,046 / 25.30%).
* **Historical Trajectory:** MLA in 1990, 1995, 1998, 2007, 2022.
* **Financial Wealth Trajectory (Form 26 declared):**
  * 2007: ₹85,72,125
  * 2012: ₹1,71,99,453
  * 2014 Bye-election: ₹1,84,05,347
  * 2022: ₹5,93,58,379

#### 3. Pabubha Virambha Manek (BJP)
* **Constituency / Role:** Member of Legislative Assembly (MLA), 82-Dwarka (Serving 8 consecutive terms since 1990).
* **Party Affiliation Evolution (Validation case for career versioning):**
  * `1990` Independent $\rightarrow$ `1995` Independent $\rightarrow$ `1998` Independent $\rightarrow$ `2002` INC $\rightarrow$ `2007` BJP $\rightarrow$ `2012` BJP $\rightarrow$ `2017` BJP $\rightarrow$ `2022` BJP.
* **2022 Assembly Victory:**
  * **Votes Polled:** 74,018 (41.08%)
  * **Margin:** 5,327 votes over Mulubhai Kandoriya (INC - 68,691 / 38.12%) & Lakhmanbhai Nakum (AAP - 28,381 / 15.75%).
* **Landmark Judicial Case (*Ahir Meramanbhai Marakhibhai vs Pabubha Manek*):**
  * *High Court Verdict (12 April 2019):* Gujarat HC voided his 2017 election under RPA 1951 s.100 due to omitting the constituency name/number on his nomination form ("defect of substantial character").
  * *Supreme Court Proceedings:* Stayed the vacancy notice but declined to stay disqualification; term ended before final decision, and he was re-elected in 2022.

#### 4. Party Organizational Leadership & Regional Challengers
* **Mayur Gadhvi:** BJP District President, Devbhumi Dwarka (leads party operations, mandal committees, and candidate selection coordination).
* **Palbhai Ambaliya:** INC District President, Devbhumi Dwarka (prominent Kisan Congress farmer leader in Saurashtra).
* **Isudan Gadhvi:** AAP Gujarat State President (State chief 2023–2026; former leading news editor/anchor, native of Pipaliya village, Khambhaliya).
* **Advocate J.P. Maraviya:** Congress 2024 Lok Sabha candidate (Jamnagar District Panchayat member and Patidar community leader).
* **Mulubhai Ranmalbhai Kandoriya:** Congress 2022 Dwarka Assembly runner-up.

---

## 3. Local Governance & Electoral Geography

| Local Governance Tier | Unit Count | Structure & Source Breakdown |
|---|---|---|
| **District Panchayat (DP)** | 1 | **22 Seats:** SC 1 · ST 1 · SEBC 2 · General 18 (Gujarat SEC & Panchayat Dept verified). |
| **Taluka Panchayats (TP)** | 4 | Khambhaliya, Kalyanpur, Bhanvad, Dwarka (Okhamandal) (~90 elected members). |
| **Nagarpalikas (Urban Bodies)** | 6 | Khambhaliya, Dwarka, Raval (LGD 253143), Bhanvad, Salaya, Okha.<br/>*April 2026 SEC Gazette (No. 372):* Clean text-layer results for Khambhaliya and Raval. |
| **Gram Panchayats (GPs)** | 239 | Covering 248–249 villages. **Statutorily non-party** polls in Gujarat. |

---

## 4. Comprehensive Authoritative Data Sources Register

| Source Slug | Authority / Portal | URL / Endpoint | Access Method | Rights / Licence | Primary Data Yield |
|---|---|---|---|---|---|
| `eci_affidavit_portal` | Election Commission of India | `affidavit.eci.gov.in` | Laravel POST + CSRF | Statutory (RP Act s.33A) / Redistributable | Primary Form 26 PDFs, candidate name, party, nomination status (Accepted/Rejected/Withdrawn). |
| `ceo_gujarat` | Chief Electoral Officer Gujarat | `ceo.gujarat.gov.in` | PDF Downloads | Statutory / Redistributable | Form 20 booth-level valid votes (AC081, AC082), historical 2002–2024 constituency data. |
| `gujarat_sec` | Gujarat State Election Commission | `sec.gujarat.gov.in` | Static HTML / PDF | Statutory / Redistributable | Municipalities, District & Taluka Panchayat election results, candidate parties. |
| `prs` | PRS Legislative Research | `prsindia.org/mptrack`, `/mlatrack` | Static HTML | **CC BY 4.0** (Attribution required) | MP/MLA performance: questions, debates, attendance, private member bills. |
| `sansad` | Parliament of India | `sansad.in/ls` | Static HTML | Research-only / Lok Sabha Policy | Parliamentary questions, verbatim speeches, committee reports. |
| `neva_gujarat` | Gujarat Legislative Assembly | `gujarat.neva.gov.in` | Static HTML | Research-only | State assembly proceedings, member questions (Sept 2023 onward). |
| `lokdhaba` | TCPD, Ashoka University | `lokdhaba.ashoka.edu.in` | CSV Download / Web | Free with citation | Candidate-level Lok Sabha & Vidhan Sabha data 1962–present, incumbency trajectories. |
| `myneta` | Association for Democratic Reforms | `myneta.info` | Static HTML | Private mirror (No open license) | Pre-extracted Form 26 tables, declared assets/liabilities/cases across elections. |
| `indiankanoon` | IndianKanoon | `indiankanoon.org` | Search / Static HTML | Government works (compilation unlicensed) | Judicial findings, High Court / Supreme Court election petitions, criminal case appeals. |
| `ogd_api` | National Informatics Centre | `api.data.gov.in/resource/{id}` | REST API + Key | GODL-India (Commercial OK) | LGD hierarchy, Census amenities (Jamnagar file), MCA company master data. |
| `egramswaraj` | Ministry of Panchayati Raj | `egramswaraj.gov.in` | URL Params | Public Research | Panchayat profiles, accounting reports, local development plans. |
| `cag` | Comptroller and Auditor General | `cag.gov.in/ag1/gujarat/` | PDF | Statutory / CC/Attribution | State audit reports, fiscal performance, departmental discrepancies. |

---

## 5. Mandatory Redaction & Legal Compliance Filter (§7)

Under the **Digital Personal Data Protection (DPDP) Act 2023 / Rules 2025** and **Bharatiya Nyaya Sanhita (BNS) 2023 s.356**:

```
[INGESTION ENGINE]
       │
       ▼
[REDACTION FILTER - redaction.py]
  ├── PAN Numbers (Self, Spouse, HUF, Dependents) ───────► REDACT (Log hit)
  ├── Bank Account Numbers & IFSC ───────────────────────► REDACT (Log hit)
  ├── Vehicle Registration Plates ───────────────────────► REDACT (Log hit)
  ├── Residential Street Addresses ──────────────────────► MASK (Village/AC only)
  ├── Minor Dependents' Names ───────────────────────────► MASK
  └── Digits Sequences (11+ continuous digits) ──────────► REDACT (Preserves 9-10 digit asset INR)
       │
       ▼
[WRITTEN TO FACT DATABASE]
```

* **Verification Pairing Rule:** Facts are published under `v_publishable_fact` by citing the **statutory redistributable primary source** (`ceo_gujarat`, `eci_affidavit_portal`, `gujarat_sec`) corroborated against the **independent mirror** (`myneta`, `prs`).
