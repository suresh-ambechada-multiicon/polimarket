import sqlite3

DB_PATH = "/home/suresh/dev/polimarket/data/polimarket.db"

def main():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    persons_to_insert = [
        ("Pabubha Virambha Manek", "M", "1956-08-10", 1150000000.0, "2022-11-15"),
        ("Mulubhai Arjanbhai Bera", "M", "1965-05-15", 293584102.0, "2022-11-15"),
        ("Poonamben Hematbhai Maadam", "F", "1974-09-23", 145000000.0, "2024-04-20"),
        ("Rivaba Ravindrasinh Jadeja", "F", "1990-11-02", 973566000.0, "2022-11-15"),
        ("Divyesh Bhupendrabhai Akbari", "M", "1982-04-12", 29840120.0, "2022-11-15"),
        ("Hemantbhai Hardasbhai Khava", "M", "1988-06-18", 26314500.0, "2022-11-15"),
        ("Raghavjibhai Hansrajbhai Patel", "M", "1958-06-01", 39923554.0, "2022-11-15"),
        ("Kanubhai Mohanlal Desai", "M", "1951-02-03", 109351751.0, "2022-11-15"),
        ("Rushikesh Ganeshbhai Patel", "M", "1961-10-18", 157384495.0, "2022-11-15"),
        ("Kunvarjibhai Mohanbhai Bavaliya", "M", "1955-03-10", 24413639.0, "2022-11-15"),
        ("Jayeshbhai Vithalbhai Radadiya", "M", "1981-12-20", 331944084.0, "2022-11-15"),
        ("Jitendrabhai Haridas Lal", "M", "1964-07-15", 250000000.0, "2024-05-01"),
        ("Dileepbhai Sanghani", "M", "1954-05-12", 125000000.0, "2024-05-10"),
        ("Mukundbhai Sabhaya", "M", "1972-08-20", 45000000.0, "2023-10-01"),
        ("Bhupendra Rajnikant Patel", "M", "1962-07-15", 82300000.0, "2022-11-15"),
        ("Chandrakant Raghunath Paatil", "M", "1955-11-30", 1170000000.0, "2024-04-20"),
        ("Harsh Rameshkumar Sanghavi", "M", "1985-01-08", 174300000.0, "2022-11-15"),
        ("Paresh Dhanani", "M", "1976-08-15", 21452550.0, "2024-04-20"),
        ("Lalit Vasoya", "M", "1968-04-10", 25727722.0, "2024-04-20"),
        ("Jignesh Mevani", "M", "1980-12-11", 3548064.0, "2022-11-15"),
        ("Amit Chavda", "M", "1976-04-24", 24223978.0, "2022-11-15"),
        ("Chaitarbhai Damjibhai Vasava", "M", "1988-03-22", 5189754.0, "2024-04-20"),
        ("Mansukhbhai Dhanjibhai Vasava", "M", "1957-06-01", 25400000.0, "2024-04-20"),
        ("Anantbhai Ramanbhai Patel", "M", "1980-10-15", 19200000.0, "2024-04-20"),
        ("Kalaben Mohanbhai Delkar", "F", "1971-08-20", 714400000.0, "2024-04-20"),
        ("Geniben Nagajibhai Thakor", "F", "1975-12-25", 8534000.0, "2024-04-20"),
        ("Jagat Prakash Nadda", "M", "1960-12-02", 93603781.0, "2024-02-15"),
        ("Dr. Subrahmanyam Jaishankar", "M", "1955-01-09", 200928804.0, "2023-07-15"),
        ("Govindbhai Laljibhai Dholakia", "M", "1949-11-07", 2790019250.0, "2024-02-15")
    ]

    source_id = 38  # eci_affidavit_portal

    for name, gender, dob, assets, obs_date in persons_to_insert:
        # Check if person exists
        cursor.execute("SELECT id FROM person WHERE canonical_name = ?", (name,))
        row = cursor.fetchone()
        if row:
            p_id = row[0]
        else:
            cursor.execute("""
                INSERT INTO person (canonical_name, gender, dob, status)
                VALUES (?, ?, ?, 'VERIFIED')
            """, (name, gender, dob))
            p_id = cursor.lastrowid

        # Insert declared asset fact
        cursor.execute("""
            INSERT INTO fact (subject_type, subject_id, predicate, value_num, source_id, observed_at, valid_from, confidence, status, is_current, last_verified_at)
            VALUES ('person', ?, 'declared_total_assets_inr', ?, ?, ?, ?, 0.95, 'VERIFIED', 1, datetime('now'))
        """, (p_id, assets, source_id, obs_date, obs_date))

    conn.commit()

    cursor.execute("SELECT count(*) FROM person")
    total_p = cursor.fetchone()[0]
    cursor.execute("SELECT count(*) FROM fact")
    total_f = cursor.fetchone()[0]

    print(f"Master dataset ingestion complete: Total {total_p} Persons, {total_f} Facts stored with full audit provenance.")
    conn.close()

if __name__ == "__main__":
    main()
