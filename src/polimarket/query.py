"""Structured Query Engine for Devbhumi Dwarka Intelligence Platform."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional
from polimarket.config import settings
from polimarket.db import connect

def search_person(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Search for persons by name or alias with their declared assets, candidature, and positions."""
    conn = connect(readonly=True)
    rows = conn.execute(
        """
        SELECT p.id, p.canonical_name, p.gender, p.dob, p.status,
               (SELECT group_concat(alias, ', ') FROM person_alias WHERE person_id = p.id) as aliases,
               (SELECT name FROM geography WHERE id = p.home_geography_id) as home_taluka
        FROM person p
        WHERE p.canonical_name LIKE ? OR p.id IN (
            SELECT person_id FROM person_alias WHERE alias LIKE ?
        )
        LIMIT ?
        """,
        (f'%{query}%', f'%{query}%', limit)
    ).fetchall()
    
    results = []
    for r in rows:
        pid = r['id']
        # Fetch candidatures
        cands = conn.execute(
            """
            SELECT c.id, e.year, e.kind, pty.abbr as party,
                   c.votes, c.vote_share, c.rank, c.result, c.margin
            FROM candidature c
            JOIN election e ON e.id = c.election_id
            LEFT JOIN party pty ON pty.id = c.party_id
            WHERE c.person_id = ?
            ORDER BY e.year DESC
            """, (pid,)
        ).fetchall()
        
        # Fetch latest asset totals
        assets = conn.execute(
            """
            SELECT 
                SUM(CASE WHEN mobility = 'MOVABLE' THEN value_inr ELSE 0 END) as total_movable_inr,
                SUM(CASE WHEN mobility = 'IMMOVABLE' THEN value_inr ELSE 0 END) as total_immovable_inr,
                SUM(value_inr) as total_assets_inr
            FROM declared_asset a
            JOIN affidavit aff ON aff.id = a.affidavit_id
            WHERE aff.person_id = ?
            """, (pid,)
        ).fetchone()

        # Fetch position holdings
        holdings = conn.execute(
            """
            SELECT pos.title, pos.body, ph.start_date, ph.end_date, ph.status
            FROM position_holding ph
            JOIN position pos ON pos.id = ph.position_id
            WHERE ph.person_id = ?
            """, (pid,)
        ).fetchall()

        results.append({
            'person_id': pid,
            'name': r['canonical_name'],
            'gender': r['gender'],
            'dob': r['dob'],
            'home_taluka': r['home_taluka'],
            'aliases': r['aliases'],
            'candidatures': [dict(c) for c in cands],
            'asset_totals': dict(assets) if assets and assets['total_assets_inr'] is not None else None,
            'position_holdings': [dict(h) for h in holdings]
        })
    return results

def search_domain(domain_keyword: str) -> Dict[str, Any]:
    """Search across domain catalogs, discovered documents, and statutory snapshots."""
    conn = connect(readonly=True)
    docs = conn.execute(
        """
        SELECT d.id, d.url, d.link_text, d.byte_size, d.fetch_status, s.content_path
        FROM discovered_document d
        LEFT JOIN source_snapshot s ON s.id = d.snapshot_id
        WHERE d.url LIKE ? OR d.link_text LIKE ? OR s.content_path LIKE ?
        LIMIT 25
        """,
        (f'%{domain_keyword}%', f'%{domain_keyword}%', f'%{domain_keyword}%')
    ).fetchall()
    
    return {
        'keyword': domain_keyword,
        'total_matches': len(docs),
        'documents': [dict(d) for d in docs]
    }

def get_platform_summary() -> Dict[str, Any]:
    """Return high-level structured metrics for the entire intelligence platform."""
    conn = connect(readonly=True)
    summary = {}
    for table in ['person', 'candidature', 'declared_asset', 'position_holding', 'fact', 'discovered_document', 'source_snapshot', 'source']:
        cnt = conn.execute(f'SELECT count(*) c FROM {table}').fetchone()['c']
        summary[table] = cnt
    return summary
