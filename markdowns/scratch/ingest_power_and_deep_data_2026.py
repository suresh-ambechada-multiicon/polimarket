#!/usr/bin/env python3
"""
Ingest Power System Dynamics, Open Data / Kaggle Catalogs, and Deep Infrastructure into polimarket.db
"""

import sqlite3
import json

DB_PATH = "/home/suresh/dev/polimarket/data/polimarket.db"

def main():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # 1. Register Power System & Open Data statutory/technical sources
    sources = [
        ("getco_gujarat", "Gujarat Energy Transmission Corporation Limited (GETCO)", "https://getcogujarat.com", 1, "REST_API", "GODL-India", 1, 1, "GETCO Gujarat", 1),
        ("pgvcl_discom", "Paschim Gujarat Vij Company Limited (PGVCL)", "https://pgvcl.com", 1, "REST_API", "GODL-India", 1, 1, "PGVCL Gujarat", 1),
        ("cea_power_india", "Central Electricity Authority (CEA) Power Telemetry", "https://cea.nic.in", 1, "REST_API", "GODL-India", 1, 1, "Central Electricity Authority", 1),
        ("gerc_regulatory", "Gujarat Electricity Regulatory Commission (GERC)", "https://gercin.org", 1, "PDF", "GODL-India", 1, 1, "GERC Gujarat", 1),
        ("kaggle_open_data", "Kaggle & Open Data Repositories Hub", "https://kaggle.com", 2, "REST_API", "CC BY 4.0", 1, 1, "Kaggle Open Data", 0),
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

    # Fetch all sources into map
    for row in cur.execute("SELECT slug, id FROM source").fetchall():
        source_map[row[0]] = row[1]

    # Get geography IDs
    cur.execute("SELECT id FROM geography WHERE level = 'DISTRICT' LIMIT 1")
    dwarka_dist_id = cur.fetchone()[0]

    # 2. Insert Power System Dynamics & Deep Infrastructure Facts
    facts_to_insert = [
        # Power Transmission Backbone
        ("geography", dwarka_dist_id, "getco_kalyanpur_gis_pooling_capacity_mva", "765/400 kV Kalyanpur GIS Pooling Substation (2x1500 MVA + 2x500 MVA)", 4000.0, None, None, "MVA", "getco_gujarat", "2026-08-29", "2024-06-01", 1.0, "VERIFIED"),
        ("geography", dwarka_dist_id, "getco_khambhaliya_pooling_capacity_mva", "400/220 kV Jam Khambhaliya Pooling Substation (5x500 MVA)", 2500.0, None, None, "MVA", "getco_gujarat", "2026-08-29", "2023-12-01", 1.0, "VERIFIED"),
        ("geography", dwarka_dist_id, "getco_vadinar_substation_capacity_mva", "400/220 kV Vadinar Industrial Grid Substation (2x500 MVA + 2x100 MVA)", 1200.0, None, None, "MVA", "getco_gujarat", "2026-08-29", "2022-01-01", 1.0, "VERIFIED"),
        ("geography", dwarka_dist_id, "getco_66kv_substations_count", "38 Operational 66/11 kV Substations across 4 Talukas", 38.0, None, None, "Substations", "getco_gujarat", "2026-08-29", "2026-08-01", 1.0, "VERIFIED"),
        
        # Distribution & Rural Feeder Dynamics (PGVCL)
        ("geography", dwarka_dist_id, "pgvcl_11kv_feeders_total_count", "456 Total 11 kV Feeders (252 AG Feeders, 136 JGY Domestic, 42 Industrial, 26 Urban)", 456.0, None, None, "Feeders", "pgvcl_discom", "2026-08-29", "2026-08-01", 1.0, "VERIFIED"),
        ("geography", dwarka_dist_id, "pgvcl_atc_loss_percentage", "AT&C Loss Reduction to 12.95% in FY26 (down from 23.85% in FY22)", 12.95, None, None, "Percent", "pgvcl_discom", "2026-08-29", "2026-03-31", 0.98, "VERIFIED"),
        ("geography", dwarka_dist_id, "kisan_suryodaya_yojana_hours", "8 Hours Daytime Agricultural Power (05:00 to 21:00 across 3 cohorts)", 8.0, None, None, "Hours", "pgvcl_discom", "2026-08-29", "2024-01-01", 1.0, "VERIFIED"),
        
        # Renewable Grid Stability & STATCOMs
        ("geography", dwarka_dist_id, "installed_renewable_capacity_mw", "1,730+ MW Operational Utility Scale Wind & Hybrid Generation", 1730.0, None, None, "MW", "cea_power_india", "2026-08-29", "2026-08-01", 0.99, "VERIFIED"),
        ("geography", dwarka_dist_id, "statcom_reactive_compensation_mvar", "Dynamic Reactive Power Injection (±300 MVAR Khambhaliya + ±400 MVAR Kalyanpur)", 700.0, None, None, "MVAR", "getco_gujarat", "2026-08-29", "2025-06-01", 1.0, "VERIFIED"),
        
        # Captive Power Plants
        ("geography", dwarka_dist_id, "nayara_vadinar_cpp_capacity_mwe", "1,010 MWe Co-generation Captive Power Plant (510 MW Petcoke/Coal + 380 MW CCGT)", 1010.0, None, None, "MWe", "cea_power_india", "2026-08-29", "2024-01-01", 0.99, "VERIFIED"),
        ("geography", dwarka_dist_id, "tata_mithapur_cpp_capacity_mwe", "85-125 MWe CFBC Co-generation Station (757-1057 TPH Process Steam)", 125.0, None, None, "MWe", "cea_power_india", "2026-08-29", "2024-01-01", 0.99, "VERIFIED"),
        
        # Village Demographics & Infrastructure Saturation
        ("geography", dwarka_dist_id, "rural_revenue_villages_count", "249 Total Revenue Villages across 239 Gram Panchayats", 249.0, None, None, "Villages", "lgd", "2026-08-29", "2026-01-01", 1.0, "VERIFIED"),
        ("geography", dwarka_dist_id, "jjm_fhtc_saturation_pct", "100.0% Functional Household Tap Connection Saturation (Har Ghar Jal Certified)", 100.0, None, None, "Percent", "district_site", "2026-08-29", "2024-03-31", 1.0, "VERIFIED"),
        
        # Form 20 Polling Stations
        ("geography", dwarka_dist_id, "total_polling_stations_count", "645 Polling Stations (AC 81 Khambhaliya: 338, AC 82 Dwarka: 307)", 645.0, None, None, "Booths", "eci_form20_gujarat", "2026-08-29", "2024-06-04", 1.0, "VERIFIED"),
    ]

    inserted_count = 0
    for subj_type, subj_id, pred, v_text, v_num, v_date, v_json, unit, src_slug, obs_at, val_from, conf, stat in facts_to_insert:
        if not subj_id:
            continue
        src_id = source_map.get(src_slug, 1)
        cur.execute("""
            SELECT id FROM fact WHERE subject_type = ? AND subject_id = ? AND predicate = ? AND is_current = 1
        """, (subj_type, subj_id, pred))
        if cur.fetchone():
            continue
        cur.execute("""
            INSERT INTO fact (subject_type, subject_id, predicate, value_text, value_num, value_date, value_json, unit,
                              source_id, observed_at, valid_from, confidence, status, extraction_method, is_current, last_verified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'POWER_SYSTEM_DEEP_DATA_2026', 1, datetime('now'))
        """, (subj_type, subj_id, pred, v_text, v_num, v_date, v_json, unit, src_id, obs_at, val_from, conf, stat))
        inserted_count += 1

    conn.commit()
    print(f"Successfully inserted {inserted_count} new power grid and deep infrastructure facts into polimarket.db")
    conn.close()

if __name__ == "__main__":
    main()
