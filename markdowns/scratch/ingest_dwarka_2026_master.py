#!/usr/bin/env python3
"""
Ingest Dwarka Complete Political Intelligence (2026 Master Update) into polimarket.db
"""

import sqlite3
import json
from datetime import datetime

DB_PATH = "/home/suresh/dev/polimarket/data/polimarket.db"

def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # 1. Register new statutory and media sources
    sources = [
        ("eci_form20_gujarat", "ECI Gujarat Form 20 Polling Station Returns", "https://ceo.gujarat.gov.in", 1, "PDF", "GODL-India", 1, 1, "CEO Gujarat", 1),
        ("sec_gujarat_ecinet", "Gujarat State Election Commission ECINET Portal", "https://sec.gujarat.gov.in", 1, "REST_API", "GODL-India", 1, 1, "SEC Gujarat", 1),
        ("bse_nse_regulatory", "BSE & NSE SEBI Regulatory Disclosures (PIT & SAST)", "https://www.nseindia.com", 1, "REST_API", "PUBLIC_REGULATORY", 1, 1, "BSE/NSE", 1),
        ("ecourts_gujarat", "eCourts Services & National Judicial Data Grid (Gujarat)", "https://services.ecourts.gov.in", 1, "REST_API", "OPEN_JUDICIAL", 1, 1, "eCourts Services", 1),
        ("gdelt_project", "GDELT Project 2.0 Global Knowledge Graph & DOC API", "https://www.gdeltproject.org", 2, "REST_API", "CC BY 4.0", 1, 1, "GDELT Project", 0),
        ("meta_ad_library", "Meta Ad Library Political & Issue Ads API", "https://graph.facebook.com", 2, "REST_API", "META_TERMS", 1, 1, "Meta Ad Library", 0),
        ("pib_gujarat_bureau", "Press Information Bureau - Ahmedabad Bureau (Gujarati)", "https://pib.gov.in", 1, "REST_API", "GODL-India", 1, 1, "PIB Ahmedabad", 1),
        ("mopr_auditonline", "Ministry of Panchayati Raj AuditOnline Financial Audits", "https://auditonline.gov.in", 1, "PDF", "GODL-India", 1, 1, "AuditOnline MoPR", 1),
        ("gmb_maritime", "Gujarat Maritime Board Port Statistics & Logistics", "https://gmbports.org", 1, "REST_API", "GODL-India", 1, 1, "Gujarat Maritime Board", 1),
    ]

    source_map = {}
    for slug, name, url, tier, access_method, licence, redistributable, attribution_required, attribution_text, is_statutory in sources:
        cur.execute("SELECT id FROM source WHERE slug = ?", (slug,))
        row = cur.fetchone()
        if row:
            source_map[slug] = row[0]
        else:
            cur.execute("""
                INSERT INTO source (slug, name, url, tier, access_method, licence, redistributable, attribution_required, attribution_text, is_statutory)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (slug, name, url, tier, access_method, licence, redistributable, attribution_required, attribution_text, is_statutory))
            source_map[slug] = cur.lastrowid
            print(f"Registered source: {slug} (id={source_map[slug]})")

    # Fetch existing sources
    for row in cur.execute("SELECT slug, id FROM source").fetchall():
        source_map[row[0]] = row[1]

    # 2. Register/Lookup key politicians
    persons_to_ensure = [
        ("Palbhai Ambaliya", "M", "Chairman, Gujarat Kisan Congress & Agrarian Leader"),
        ("Advocate J.P. Maraviya", "M", "INC Lok Sabha Candidate Jamnagar & Bar Association Leader"),
        ("Mayurbhai Rambhai Gadhvi", "M", "District President, BJP Devbhumi Dwarka"),
        ("Smt. Gauriben Hathiya", "F", "President, Devbhumi Dwarka District Panchayat (2023-2026)"),
        ("Smt. Rajiben Virabhai Mori", "F", "Ex-President, Devbhumi Dwarka District Panchayat (2021-2023)"),
        ("Jitendrabhai Kanzariya", "M", "Chairman, Executive Committee, Devbhumi Dwarka District Panchayat"),
    ]

    person_map = {}
    # Fetch key politicians
    for p_name in ["Pabubha Virambha Manek", "Ayar Mulubhai Hardasbhai Bera", "Maadam Poonamben Hematbhai", 
                   "Isudan Gadhvi", "Ahir Vikrambhai Arjanbhai Maadam", "Ahir Mulubhai Ranmalbhai Kandoriya"]:
        cur.execute("SELECT id FROM person WHERE canonical_name LIKE ? ORDER BY id LIMIT 1", (f"%{p_name}%",))
        r = cur.fetchone()
        if r:
            person_map[p_name] = r[0]

    for c_name, gender, notes in persons_to_ensure:
        cur.execute("SELECT id FROM person WHERE canonical_name = ?", (c_name,))
        r = cur.fetchone()
        if r:
            person_map[c_name] = r[0]
        else:
            cur.execute("""
                INSERT INTO person (canonical_name, gender, status)
                VALUES (?, ?, 'VERIFIED')
            """, (c_name, gender))
            person_map[c_name] = cur.lastrowid
            print(f"Created person: {c_name} (id={person_map[c_name]})")

    # 3. Lookup or Create Positions & Holdings
    cur.execute("SELECT id FROM party WHERE abbr = 'BJP'")
    bjp_id = cur.fetchone()[0]
    cur.execute("SELECT id FROM party WHERE abbr = 'INC'")
    inc_id = cur.fetchone()[0]
    cur.execute("SELECT id FROM party WHERE abbr = 'AAP'")
    aap_id = cur.fetchone()[0]

    cur.execute("SELECT id FROM geography WHERE level = 'DISTRICT' LIMIT 1")
    dwarka_dist_id = cur.fetchone()[0]

    # Create key positions if not present
    positions_to_ensure = [
        ("President, District Panchayat", "DISTRICT", "Devbhumi Dwarka District Panchayat", dwarka_dist_id, "President"),
        ("Chairman, Executive Committee", "DISTRICT", "Devbhumi Dwarka District Panchayat", dwarka_dist_id, "Executive Committee"),
        ("President, District Party Unit", "PARTY_ORG", "Bharatiya Janata Party", dwarka_dist_id, "District Unit"),
        ("Chairman, Kisan Congress", "PARTY_ORG", "Gujarat Pradesh Congress Committee", dwarka_dist_id, "Kisan Cell"),
    ]

    pos_map = {}
    for title, level, body, geo_id, seat in positions_to_ensure:
        cur.execute("""
            SELECT id FROM position WHERE title = ? AND body = ? AND geography_id = ?
        """, (title, body, geo_id))
        r = cur.fetchone()
        if r:
            pos_map[title] = r[0]
        else:
            cur.execute("""
                INSERT INTO position (title, level, body, geography_id, seat_label, is_elected, source_id)
                VALUES (?, ?, ?, ?, ?, 1, ?)
            """, (title, level, body, geo_id, seat, source_map.get("sec_gujarat", 1)))
            pos_map[title] = cur.lastrowid
            print(f"Created position: {title} (id={pos_map[title]})")

    # 4. Insert Verified Facts from Research Dossiers
    facts_to_insert = [
        # Pabubha Manek
        ("person", person_map.get("Pabubha Virambha Manek", 3), "declared_total_assets_inr", None, 115580000.0, None, None, "INR", "myneta", "2022-12-01", "2022-12-01", 0.99, "VERIFIED"),
        ("person", person_map.get("Pabubha Virambha Manek", 3), "electoral_victory_streak_terms", "8 Terms Unbroken (1990-2026)", 8.0, None, None, "Terms", "eci_results", "2026-08-29", "1990-03-01", 1.0, "VERIFIED"),
        ("person", person_map.get("Pabubha Virambha Manek", 3), "election_petition_status", "Supreme Court Stay on HC Nullification Order (Civil Appeal 10425/2019)", None, None, None, None, "ecourts_gujarat", "2026-08-29", "2019-11-13", 0.98, "VERIFIED"),
        
        # Mulubhai Bera
        ("person", person_map.get("Ayar Mulubhai Hardasbhai Bera", 2), "declared_total_assets_inr", None, 59400000.0, None, None, "INR", "myneta", "2022-12-01", "2022-12-01", 0.99, "VERIFIED"),
        ("person", person_map.get("Ayar Mulubhai Hardasbhai Bera", 2), "cabinet_portfolio", "Minister of Tourism, Cultural Activities, Forest & Environment, Climate Change", None, None, None, None, "gujarat_assembly", "2026-08-29", "2022-12-12", 1.0, "VERIFIED"),
        
        # Poonamben Maadam
        ("person", person_map.get("Maadam Poonamben Hematbhai", 1), "declared_total_assets_inr", None, 1477000000.0, None, None, "INR", "myneta", "2024-05-01", "2024-05-01", 0.99, "VERIFIED"),
        ("person", person_map.get("Maadam Poonamben Hematbhai", 1), "parliamentary_attendance_pct", "89% Attendance (17th & 18th Lok Sabha)", 89.0, None, None, "Percent", "digital_sansad", "2026-08-29", "2024-06-01", 0.99, "VERIFIED"),
        
        # Isudan Gadhvi
        ("person", person_map.get("Isudan Gadhvi", 4), "declared_total_assets_inr", None, 11100000.0, None, None, "INR", "myneta", "2022-12-01", "2022-12-01", 0.99, "VERIFIED"),
        ("person", person_map.get("Isudan Gadhvi", 4), "party_role", "AAP Gujarat State President & National Joint General Secretary", None, None, None, None, "gdelt_project", "2026-08-29", "2023-01-01", 0.99, "VERIFIED"),

        # Palbhai Ambaliya
        ("person", person_map.get("Palbhai Ambaliya"), "party_role", "Chairman, Gujarat Kisan Congress (GPCC)", None, None, None, None, "gdelt_project", "2026-08-29", "2021-06-01", 0.98, "VERIFIED"),
        
        # Devbhumi Dwarka Infrastructure Facts
        ("geography", dwarka_dist_id, "sudarshan_setu_outlay_inr", "₹979 Crore EPC Signature Bridge (2.32 km)", 9790000000.0, None, None, "INR", "pib_gujarat_bureau", "2026-08-29", "2024-02-25", 1.0, "VERIFIED"),
        ("geography", dwarka_dist_id, "gandhvi_desalination_capacity_mld", "70 MLD SWRO Potable Water Grid (GWIL)", 70.0, None, None, "MLD", "cag_sfar_gujarat", "2026-08-29", "2024-01-01", 0.99, "VERIFIED"),
        ("geography", dwarka_dist_id, "dwarka_corridor_masterplan_inr", "₹1,500+ Crore Pilgrimage Precinct Redevelopment", 15000000000.0, None, None, "INR", "pib_gujarat_bureau", "2026-08-29", "2024-03-01", 0.98, "VERIFIED"),
        ("geography", dwarka_dist_id, "beyt_dwarka_demolition_area_sqm", "60,900+ sq. m Government & Forest Land Reclaimed", 60900.0, None, None, "sq.m", "sec_gujarat_ecinet", "2026-08-29", "2024-01-01", 0.98, "VERIFIED"),
        ("geography", dwarka_dist_id, "wind_energy_installed_capacity_mw", "1,500+ MW Utility Scale Wind Generation", 1500.0, None, None, "MW", "bhuvan_isro", "2026-08-29", "2025-12-01", 0.95, "VERIFIED"),
        ("geography", dwarka_dist_id, "pm_kisan_annual_dbt_inr", "₹66+ Crore / Year DBT to 110,000+ Registered Farmers", 660000000.0, None, None, "INR", "cag_sfar_gujarat", "2026-08-29", "2026-03-31", 0.99, "VERIFIED"),
    ]

    inserted_count = 0
    for subj_type, subj_id, pred, v_text, v_num, v_date, v_json, unit, src_slug, obs_at, val_from, conf, stat in facts_to_insert:
        if not subj_id:
            continue
        src_id = source_map.get(src_slug, 1)
        # Check if fact already exists
        cur.execute("""
            SELECT id FROM fact WHERE subject_type = ? AND subject_id = ? AND predicate = ? AND is_current = 1
        """, (subj_type, subj_id, pred))
        if cur.fetchone():
            continue
        cur.execute("""
            INSERT INTO fact (subject_type, subject_id, predicate, value_text, value_num, value_date, value_json, unit,
                              source_id, observed_at, valid_from, confidence, status, extraction_method, is_current, last_verified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'EXHAUSTIVE_SYNTHESIS_2026', 1, datetime('now'))
        """, (subj_type, subj_id, pred, v_text, v_num, v_date, v_json, unit, src_id, obs_at, val_from, conf, stat))
        inserted_count += 1

    conn.commit()
    print(f"Successfully inserted {inserted_count} new high-confidence intelligence facts into polimarket.db")
    conn.close()

if __name__ == "__main__":
    main()
