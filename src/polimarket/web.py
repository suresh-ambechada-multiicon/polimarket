"""Small, dependency-free, read-only browser for the research database."""

from __future__ import annotations

import html
import math
import re
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qs, urlencode, urlsplit

from polimarket.config import settings
from polimarket.db import connect

PAGE_SIZE = 40
NAV = (
    ("/", "Political structure", "structure"),
    ("/people", "People", "people"),
    ("/elections", "Elections", "elections"),
    ("/data", "Data coverage", "data"),
    ("/sources", "Sources", "sources"),
    ("/snapshots", "Snapshots", "snapshots"),
    ("/documents", "Documents", "documents"),
    ("/facts", "Facts", "facts"),
    ("/reviews", "Review queue", "reviews"),
)

CSS = """
:root {
  color-scheme: light;
  --paper: #f6f6f3;
  --surface: #fff;
  --ink: #18201c;
  --muted: #66706a;
  --line: #dde1dc;
  --accent: #176b4d;
  --accent-soft: #e6f2ec;
  --warn: #8a5a13;
  --warn-soft: #fff4d6;
  --bad: #9b3d36;
  --bad-soft: #fbe9e7;
  --shadow: 0 0 0 1px rgba(0,0,0,.06), 0 1px 2px -1px rgba(0,0,0,.06), 0 2px 4px rgba(0,0,0,.04);
}
* { box-sizing: border-box; }
html { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 15px/1.5 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
a { color: var(--accent); text-decoration-thickness: 1px; text-underline-offset: 3px; }
a:hover { text-decoration-thickness: 2px; }
.site-header, .site-nav, main, footer { width: min(1180px, calc(100% - 32px)); margin-inline: auto; }
.site-header { display: flex; justify-content: space-between; gap: 24px; align-items: end; padding: 28px 0 18px; }
.brand { color: var(--ink); font-size: 18px; font-weight: 720; text-decoration: none; letter-spacing: -.02em; }
.site-header p, footer { margin: 0; color: var(--muted); font-size: 13px; }
.site-nav { overflow-x: auto; border-block: 1px solid var(--line); }
.site-nav ul { display: flex; gap: 4px; min-width: max-content; margin: 0; padding: 7px 0; list-style: none; }
.site-nav a { display: grid; min-height: 40px; place-items: center; padding: 0 12px; border-radius: 8px; color: var(--muted); text-decoration: none; transition: color 140ms ease-out, background-color 140ms ease-out, scale 100ms ease-out; }
.site-nav a:hover { background: #eceeea; color: var(--ink); }
.site-nav a[aria-current="page"] { background: var(--surface); color: var(--ink); box-shadow: var(--shadow); }
.site-nav a:active, button:active { scale: .96; }
main { min-height: calc(100vh - 190px); padding: 34px 0 52px; }
.page-head { max-width: 760px; margin-bottom: 26px; }
.eyebrow { margin: 0 0 4px; color: var(--accent); font-size: 12px; font-weight: 720; letter-spacing: .08em; text-transform: uppercase; }
h1, h2 { margin: 0; letter-spacing: -.03em; line-height: 1.15; text-wrap: balance; }
h1 { font-size: clamp(28px, 4vw, 42px); }
h2 { font-size: 19px; }
p, li, td, small { text-wrap: pretty; }
.page-head > p:last-child, .section-head p { color: var(--muted); }
.page-head > p:last-child { margin: 9px 0 0; font-size: 16px; }
.notice { margin: 0 0 24px; padding: 13px 16px; border-left: 3px solid var(--warn); background: var(--warn-soft); color: #66440f; }
.metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 12px; margin: 0 0 30px; }
.metric, .panel { background: var(--surface); box-shadow: var(--shadow); }
.metric { min-height: 100px; padding: 17px; border-radius: 12px; }
.metric strong { display: block; margin-bottom: 3px; font-size: 25px; font-variant-numeric: tabular-nums; letter-spacing: -.04em; }
.metric span { color: var(--muted); font-size: 13px; }
.office-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); gap: 14px; }
.officeholder { display: grid; align-content: start; gap: 14px; min-height: 250px; padding: 19px; border-top: 3px solid var(--accent); border-radius: 12px; background: var(--surface); box-shadow: var(--shadow); }
.officeholder header p { margin: 0 0 4px; color: var(--muted); font-size: 12px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; }
.officeholder h2 { font-size: 21px; }
.officeholder dl { display: grid; grid-template-columns: 82px 1fr; gap: 6px 12px; margin: 0; }
.officeholder dt { color: var(--muted); font-size: 12px; }
.officeholder dd { margin: 0; }
.officeholder > p { align-self: end; margin: 0; padding-top: 12px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; }
.coverage-gaps { margin: 0; padding-left: 20px; }
.coverage-gaps li + li { margin-top: 7px; }
section { margin-top: 28px; }
.section-head { display: flex; justify-content: space-between; gap: 20px; align-items: end; margin-bottom: 12px; }
.section-head p { margin: 0; font-size: 13px; }
.split { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.panel { margin: 0; padding: 18px; border-radius: 14px; }
.panel h2 { margin-bottom: 14px; }
.compact { display: grid; grid-template-columns: 1fr auto; gap: 8px 18px; margin: 0; }
.compact dt { color: var(--muted); }
.compact dd { margin: 0; font-variant-numeric: tabular-nums; font-weight: 650; text-align: right; }
.filters { display: flex; flex-wrap: wrap; gap: 10px; align-items: end; margin: 0 0 16px; }
.filters label { flex: 0 1 180px; }
.filters label:first-child { flex: 1 1 280px; }
label { color: var(--muted); font-size: 12px; font-weight: 650; }
input, select, button { width: 100%; min-height: 42px; margin-top: 4px; border: 1px solid #cbd1cb; border-radius: 8px; background: var(--surface); color: var(--ink); font: inherit; }
input, select { padding: 0 11px; }
button { width: auto; padding: 0 16px; border-color: var(--accent); background: var(--accent); color: white; font-weight: 680; cursor: pointer; transition: background-color 140ms ease-out, scale 100ms ease-out; }
button:hover { background: #105a40; }
:focus-visible { outline: 3px solid rgba(23,107,77,.25); outline-offset: 2px; }
.table-wrap { margin: 0; overflow-x: auto; border-radius: 12px; background: var(--surface); box-shadow: var(--shadow); }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { padding: 12px 14px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
th { background: #fafbf9; color: var(--muted); font-size: 11px; letter-spacing: .055em; text-transform: uppercase; white-space: nowrap; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: #fbfcfa; }
td small { display: block; margin-top: 3px; color: var(--muted); }
.number { text-align: right; white-space: nowrap; }
.clip { display: block; max-width: 440px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.badge { display: inline-flex; align-items: center; min-height: 24px; padding: 2px 8px; border-radius: 999px; background: #edf0ed; color: #4f5953; font-size: 11px; font-weight: 720; letter-spacing: .035em; text-transform: uppercase; white-space: nowrap; }
.badge.good { background: var(--accent-soft); color: var(--accent); }
.badge.warn { background: var(--warn-soft); color: var(--warn); }
.badge.bad { background: var(--bad-soft); color: var(--bad); }
.pager { display: flex; justify-content: space-between; align-items: center; min-height: 44px; margin-top: 14px; }
.pager a { display: inline-grid; min-height: 40px; min-width: 78px; place-items: center; padding: 0 12px; border-radius: 8px; background: var(--surface); box-shadow: var(--shadow); text-decoration: none; }
.pager span { color: var(--muted); font-size: 13px; }
.empty { padding: 32px; text-align: center; color: var(--muted); }
.person-head { display: flex; justify-content: space-between; gap: 20px; align-items: start; }
.back { display: inline-block; margin-bottom: 14px; font-size: 13px; }
footer { padding: 18px 0 30px; border-top: 1px solid var(--line); }
@media (max-width: 760px) {
  .site-header { align-items: start; flex-direction: column; gap: 4px; }
  .filters, .split { grid-template-columns: 1fr; }
  .section-head, .person-head { align-items: start; flex-direction: column; }
  th, td { padding: 10px 12px; }
}
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { scroll-behavior: auto !important; transition-duration: .01ms !important; } }
"""


def _h(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _query_value(params: Mapping[str, list[str]], name: str, default: str = "") -> str:
    return params.get(name, [default])[0].strip()[:160]


def _page_number(params: Mapping[str, list[str]]) -> int:
    try:
        return max(1, min(int(_query_value(params, "page", "1")), 100_000))
    except ValueError:
        return 1


def _pattern(query: str) -> str:
    return "%" + query.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def _choice(value: str, choices: Iterable[str]) -> str:
    return value if value in choices else ""


def _number(value: Any) -> str:
    return f"{int(value or 0):,}"


def _bytes(value: Any) -> str:
    size = float(value or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.0f} {unit}" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024
    return "0 B"


def _badge(value: Any, tone: str = "") -> str:
    return f'<span class="badge {_h(tone)}">{_h(value or "unknown")}</span>'


def _tone(value: Any) -> str:
    text = str(value or "").upper()
    if text in {"FETCHED", "OK", "VERIFIED", "CONFIRMED", "CURRENT", "OPEN REUSE", "DISTRICT"}:
        return "good"
    if text in {"FAILED", "UNREADABLE", "DISPUTED", "RETRACTED"}:
        return "bad"
    if text in {"PENDING", "PARTIAL", "PROBABLE", "UNVERIFIED", "SKIPPED", "STALE", "UNKNOWN", "RESTRICTED", "OPEN"}:
        return "warn"
    return ""


def _link(url: Any, label: Any, *, clip: bool = False) -> str:
    text = _h(label or url or "—")
    if clip:
        text = f'<span class="clip">{text}</span>'
    parts = urlsplit(str(url or ""))
    if parts.scheme not in {"http", "https"}:
        return text
    return f'<a href="{_h(url)}" target="_blank" rel="noopener noreferrer">{text}</a>'


def _table(headers: Iterable[str], rows: Iterable[Iterable[str]], empty: str) -> str:
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    if not body:
        return f'<p class="empty">{_h(empty)}</p>'
    head = "".join(f"<th scope=\"col\">{_h(item)}</th>" for item in headers)
    return f'<figure class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></figure>'


def _option(value: str, label: str, selected: str) -> str:
    mark = " selected" if value == selected else ""
    return f'<option value="{_h(value)}"{mark}>{_h(label)}</option>'


def _filters(path: str, q: str, selects: Iterable[tuple[str, str, str, Iterable[tuple[str, str]]]]) -> str:
    fields = [
        f'<label>Search<input type="search" name="q" value="{_h(q)}" placeholder="Name, source, or keyword"></label>'
    ]
    for name, label, selected, options in selects:
        fields.append(
            f'<label>{_h(label)}<select name="{_h(name)}">'
            + "".join(_option(value, text, selected) for value, text in options)
            + "</select></label>"
        )
    fields.append("<button type=\"submit\">Apply</button>")
    return f'<form class="filters" action="{_h(path)}" method="get">{"".join(fields)}</form>'


def _pager(path: str, params: Mapping[str, list[str]], page: int, total: int) -> str:
    pages = max(1, math.ceil(total / PAGE_SIZE))
    clean = {k: v[0] for k, v in params.items() if k != "page" and v and v[0]}

    def href(target: int) -> str:
        return path + "?" + urlencode(clean | {"page": target})

    previous = f'<a href="{_h(href(page - 1))}">Previous</a>' if page > 1 else "<span></span>"
    following = f'<a href="{_h(href(page + 1))}">Next</a>' if page < pages else "<span></span>"
    return f'<nav class="pager" aria-label="Pagination">{previous}<span>Page {_number(page)} of {_number(pages)} · {_number(total)} items</span>{following}</nav>'


def _layout(title: str, active: str, intro: str, content: str, *, status: int = 200) -> tuple[int, str]:
    links = "".join(
        f'<li><a href="{href}"' + (' aria-current="page"' if key == active else "") + f'>{label}</a></li>'
        for href, label, key in NAV
    )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_h(title)} · Dwarka Data</title><style>{CSS}</style></head>
<body><header class="site-header"><a class="brand" href="/">Dwarka Data</a><p>Read-only local research browser</p></header>
<nav class="site-nav" aria-label="Primary"><ul>{links}</ul></nav>
<main><header class="page-head"><p class="eyebrow">Devbhumi Dwarka district</p><h1>{_h(title)}</h1><p>{_h(intro)}</p></header>{content}</main>
<footer>Internal research data. Check source, observation date, reuse rights, and verification status before relying on any claim.</footer></body></html>"""
    return status, page


def _overview(conn: Any) -> tuple[str, str, str]:
    counts = conn.execute("""SELECT
        (SELECT count(*) FROM source) sources,
        (SELECT count(*) FROM source_snapshot) snapshots,
        (SELECT count(DISTINCT content_sha256) FROM source_snapshot) objects,
        (SELECT coalesce(sum(byte_size),0) FROM source_snapshot) bytes,
        (SELECT count(*) FROM discovered_document) documents,
        (SELECT count(*) FROM person WHERE merged_into_id IS NULL) people,
        (SELECT count(*) FROM election) elections,
        (SELECT count(*) FROM fact WHERE is_current=1 AND status!='RETRACTED' AND is_redacted=0) facts,
        (SELECT count(*) FROM verification) verifications,
        (SELECT count(*) FROM review_queue WHERE state='OPEN') reviews""").fetchone()
    metrics = (
        (counts["sources"], "Registered sources"),
        (counts["snapshots"], "Raw snapshots"),
        (_bytes(counts["bytes"]), "Stored evidence"),
        (counts["documents"], "Discovered documents"),
        (counts["people"], "Canonical people"),
        (counts["facts"], "Current facts"),
        (counts["verifications"], "Verifications"),
        (counts["reviews"], "Open reviews"),
    )
    metric_html = "".join(f'<article class="metric"><strong>{_h(_number(v) if isinstance(v, int) else v)}</strong><span>{_h(label)}</span></article>' for v, label in metrics)
    sources = conn.execute("""SELECT s.name,s.slug,s.url,s.redistributable,count(ss.id) snapshots,
        coalesce(sum(ss.byte_size),0) bytes,max(ss.fetched_at) last_fetched
        FROM source s LEFT JOIN source_snapshot ss ON ss.source_id=s.id
        GROUP BY s.id ORDER BY snapshots DESC,s.name LIMIT 10""").fetchall()
    source_rows = [
        (_link(row["url"], row["name"]), _badge("open reuse" if row["redistributable"] else "restricted", "good" if row["redistributable"] else "warn"), f'<span class="number">{_number(row["snapshots"])}</span>', f'<span class="number">{_bytes(row["bytes"])}</span>', _h((row["last_fetched"] or "—")[:10]))
        for row in sources
    ]
    doc_rows = conn.execute("SELECT fetch_status,count(*) n FROM discovered_document GROUP BY fetch_status ORDER BY n DESC").fetchall()
    fact_rows = conn.execute("SELECT status,count(*) n FROM fact WHERE is_current=1 GROUP BY status ORDER BY n DESC").fetchall()
    content = (
        '<p class="notice"><strong>Verification gate:</strong> no facts are currently publishable. Existing facts are research leads until reviewed against an eligible source.</p>'
        f'<section class="metrics" aria-label="Database totals">{metric_html}</section>'
        '<section><header class="section-head"><h2>Largest evidence sources</h2><p>Snapshot objects stored locally</p></header>'
        + _table(("Source", "Reuse", "Snapshots", "Size", "Latest"), source_rows, "No snapshots yet.") + "</section>"
        '<section class="split"><article class="panel"><h2>Document acquisition</h2><dl class="compact">'
        + "".join(f'<dt>{_h(r["fetch_status"])}</dt><dd>{_number(r["n"])}</dd>' for r in doc_rows)
        + '</dl></article><article class="panel"><h2>Current fact status</h2><dl class="compact">'
        + "".join(f'<dt>{_h(r["status"])}</dt><dd>{_number(r["n"])}</dd>' for r in fact_rows)
        + "</dl></article></section>"
    )
    return "Data coverage", "Coverage, evidence volume, and the current verification bottleneck.", content


def _political_structure(conn: Any) -> tuple[str, str, str]:
    rows = conn.execute("""SELECT o.*,
        pc.canonical_id,pc.canonical_name canonical_display,
        (SELECT cs.slug FROM holding_verification hv
         LEFT JOIN source cs ON cs.id=hv.corroborating_source_id
         WHERE hv.holding_id=o.holding_id AND hv.outcome='CONFIRMED'
         ORDER BY hv.verified_at DESC,hv.id DESC LIMIT 1) corroborating_source,
        (SELECT css.url FROM holding_verification hv
         LEFT JOIN source_snapshot css ON css.id=hv.corroborating_snapshot_id
         WHERE hv.holding_id=o.holding_id AND hv.outcome='CONFIRMED'
         ORDER BY hv.verified_at DESC,hv.id DESC LIMIT 1) corroborating_url
        FROM v_current_officeholder o
        JOIN v_person_canonical pc ON pc.person_id=o.person_id
        ORDER BY CASE o.level
            WHEN 'PARTY_ORG' THEN 0 WHEN 'UNION' THEN 1 WHEN 'STATE' THEN 2
            WHEN 'DISTRICT' THEN 3 WHEN 'MUNICIPAL' THEN 4 ELSE 5 END,
          CASE o.status WHEN 'VERIFIED' THEN 0 ELSE 1 END,
          o.last_checked_at DESC,o.start_date DESC""").fetchall()

    # Merge aliases and repeated seed holdings into one current role without
    # hiding the strongest available evidence for that role.
    roles: list[Any] = []
    seen: set[tuple[int, int]] = set()
    for row in rows:
        key = (int(row["canonical_id"]), int(row["position_id"]))
        if key not in seen:
            seen.add(key)
            roles.append(row)

    def cards(group: list[Any], empty: str) -> str:
        if not group:
            return f'<p class="empty">{_h(empty)}</p>'
        rendered = []
        for row in group:
            evidence_state = (
                "VERIFIED" if row["verification_count"] else
                row["status"] if row["status"] in {"DISPUTED", "RETRACTED"} else
                "UNVERIFIED"
            )
            check = _badge(evidence_state, _tone(evidence_state)) + " " + _badge(
                row["freshness"], _tone(row["freshness"])
            )
            corroboration = ""
            if row["verification_count"]:
                corroboration = (
                    f' · {_link(row["corroborating_url"], row["corroborating_source"] or "confirmation")}'
                )
            evidence = (
                _link(row["evidence_url"], row["source_slug"])
                if row["evidence_url"] else
                f'No captured evidence · source register: {_link(row["source_url"], row["source_slug"])}'
            )
            rendered.append(
                '<article class="officeholder">'
                f'<header><p>{_h(row["title"])}</p><h2><a href="/people/{row["canonical_id"]}">{_h(row["canonical_display"])}</a></h2></header>'
                '<dl>'
                f'<dt>Body</dt><dd>{_h(row["body"] or "—")}</dd>'
                f'<dt>Party</dt><dd>{_h(row["party"] or "Not recorded")}</dd>'
                f'<dt>Area</dt><dd>{_h(row["geography_name"] or "Not recorded")}</dd>'
                f'<dt>Since</dt><dd>{_h(row["start_date"] or "Date not loaded")}</dd>'
                f'<dt>Check</dt><dd>{check}</dd>'
                '</dl>'
                f'<p>Evidence: {evidence}{corroboration}'
                f'<br>Last checked: {_h(row["last_checked_at"] or "not yet refreshed")}</p>'
                '</article>'
            )
        return '<section class="office-grid">' + "".join(rendered) + "</section>"

    party_roles = [row for row in roles if row["level"] == "PARTY_ORG"]
    elected_roles = [
        row for row in roles
        if row["level"] != "PARTY_ORG" and bool(row["is_elected"])
    ]
    other_roles = [
        row for row in roles
        if row["level"] != "PARTY_ORG" and not bool(row["is_elected"])
    ]
    loaded_parties = {row["party"] for row in party_roles if row["party"]}
    major_parties = {row["abbr"] for row in conn.execute(
        "SELECT abbr FROM party WHERE abbr IN ('BJP','INC','AAP')"
    )}
    missing_parties = sorted(major_parties - loaded_parties)
    verified = sum(bool(row["verification_count"]) for row in roles)
    current = sum(row["freshness"] == "CURRENT" for row in roles)
    metrics = (
        (len(roles), "Current roles loaded"),
        (len(party_roles), "Party offices loaded"),
        (verified, "Independently verified"),
        (current, "Recently checked"),
    )
    metric_html = "".join(
        f'<article class="metric"><strong>{_number(value)}</strong><span>{_h(label)}</span></article>'
        for value, label in metrics
    )
    party_gap = (
        "District leadership is not yet loaded for " + ", ".join(missing_parties) + "."
        if missing_parties else "Major district party leadership is represented."
    )
    content = (
        '<p class="notice"><strong>Role status:</strong> “Verified” means a second dated source corroborates the holding. “Current” means it was checked within that source’s refresh window.</p>'
        f'<section class="metrics" aria-label="Political structure totals">{metric_html}</section>'
        '<section><header class="section-head"><h2>Party organization</h2><p>Appointed internal party offices</p></header>'
        + cards(party_roles, "No district party officeholders are loaded yet.") + '</section>'
        '<section><header class="section-head"><h2>Elected representatives</h2><p>Current parliamentary, assembly, and local-body holdings</p></header>'
        + cards(elected_roles, "No current elected representatives are loaded.") + '</section>'
        + ('<section><header class="section-head"><h2>Administrative leadership</h2></header>'
           + cards(other_roles, "No current administrative roles are loaded.") + '</section>' if other_roles else '')
        + '<section class="panel"><h2>Known structure gaps</h2><ul class="coverage-gaps">'
        f'<li>{_h(party_gap)}</li>'
        '<li>District Panchayat, taluka, and municipality presidents and committee chairs need a current named roster.</li>'
        '<li>Unknown or stale roles remain visible so missing coverage is not mistaken for a vacant office.</li>'
        '</ul></section>'
    )
    return (
        "Political structure",
        "Who currently holds elected, administrative, and party-organizational power in Devbhumi Dwarka, with dates and evidence.",
        content,
    )


def _sources(conn: Any, params: Mapping[str, list[str]]) -> tuple[str, str, str]:
    q = _query_value(params, "q")
    reuse = _choice(_query_value(params, "reuse"), {"open", "restricted"})
    reuse_value = 1 if reuse == "open" else 0 if reuse == "restricted" else -1
    rows = conn.execute("""WITH snap AS (
          SELECT source_id,count(*) snapshots,count(DISTINCT content_sha256) objects,
                 coalesce(sum(byte_size),0) bytes,max(fetched_at) last_fetched
          FROM source_snapshot GROUP BY source_id
        ), docs AS (
          SELECT source_id,count(*) documents,sum(fetch_status='FETCHED') fetched,
                 sum(relevance='district') district_documents
          FROM discovered_document GROUP BY source_id
        )
        SELECT s.*,coalesce(sn.snapshots,0) snapshots,coalesce(sn.objects,0) objects,
               coalesce(sn.bytes,0) bytes,sn.last_fetched,coalesce(d.documents,0) documents,
               coalesce(d.fetched,0) fetched,coalesce(d.district_documents,0) district_documents
        FROM source s LEFT JOIN snap sn ON sn.source_id=s.id LEFT JOIN docs d ON d.source_id=s.id
        WHERE (?='' OR s.name LIKE ? ESCAPE '!' OR s.slug LIKE ? ESCAPE '!')
          AND (?=-1 OR s.redistributable=?) ORDER BY snapshots DESC,s.name""",
        (q, _pattern(q), _pattern(q), reuse_value, reuse_value),
    ).fetchall()
    table_rows = []
    for row in rows:
        name = _link(row["url"], row["name"]) + f'<small>{_h(row["slug"])} · tier {_h(row["tier"])}</small>'
        licence = _h(row["licence"]) + (f'<small>{_h(row["known_gaps"])}</small>' if row["known_gaps"] else "")
        table_rows.append((name, _h(row["access_method"].replace("_", " ").title()), licence, _badge("open reuse" if row["redistributable"] else "restricted", "good" if row["redistributable"] else "warn"), f'<span class="number">{_number(row["snapshots"])}</span><small>{_bytes(row["bytes"])}</small>', f'<span class="number">{_number(row["fetched"])}/{_number(row["documents"])}</span><small>{_number(row["district_documents"])} district</small>'))
    form = _filters("/sources", q, (("reuse", "Reuse", reuse, (("", "All rights"), ("open", "Open reuse"), ("restricted", "Restricted"))),))
    return "Sources", "Where the information came from, how it was accessed, and whether it can be redistributed.", form + _table(("Source", "Access", "Licence", "Rights", "Snapshots", "Documents"), table_rows, "No sources match these filters.")


def _snapshots(conn: Any, params: Mapping[str, list[str]]) -> tuple[str, str, str]:
    q, page = _query_value(params, "q"), _page_number(params)
    source = _query_value(params, "source")
    where = "(?='' OR s.name LIKE ? ESCAPE '!' OR s.slug LIKE ? ESCAPE '!' OR ss.url LIKE ? ESCAPE '!') AND (?='' OR s.slug=?)"
    args = (q, _pattern(q), _pattern(q), _pattern(q), source, source)
    total = conn.execute(f"SELECT count(*) FROM source_snapshot ss JOIN source s ON s.id=ss.source_id WHERE {where}", args).fetchone()[0]
    rows = conn.execute(f"""SELECT ss.id,ss.url,ss.fetched_at,ss.http_status,ss.media_type,ss.byte_size,
        ss.content_sha256,s.slug,s.name FROM source_snapshot ss JOIN source s ON s.id=ss.source_id
        WHERE {where} ORDER BY ss.id DESC LIMIT ? OFFSET ?""", args + (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    sources = conn.execute("SELECT slug,name FROM source WHERE EXISTS (SELECT 1 FROM source_snapshot WHERE source_id=source.id) ORDER BY name").fetchall()
    form = _filters("/snapshots", q, (("source", "Source", source, (("", "All sources"), *((r["slug"], r["name"]) for r in sources))),))
    table_rows = [(_h(row["id"]), _h(row["name"]), _link(row["url"], row["url"], clip=True), _h(row["media_type"] or "unknown"), _badge(row["http_status"], "good" if row["http_status"] == 200 else "warn"), f'<span class="number">{_bytes(row["byte_size"])}</span>', _h((row["fetched_at"] or "—")[:16]), f'<code>{_h(row["content_sha256"][:10])}…</code>') for row in rows]
    content = form + _table(("ID", "Source", "Original URL", "Media", "HTTP", "Size", "Fetched", "SHA-256"), table_rows, "No snapshots match these filters.") + _pager("/snapshots", params, page, total)
    return "Snapshots", "Immutable evidence metadata. Stored raw files are intentionally not exposed by this browser.", content


def _documents(conn: Any, params: Mapping[str, list[str]]) -> tuple[str, str, str]:
    q, page = _query_value(params, "q"), _page_number(params)
    fetch = _choice(_query_value(params, "fetch"), {"PENDING", "FETCHED", "SKIPPED", "FAILED"})
    relevance = _choice(_query_value(params, "relevance"), {"district", "state", "unknown"})
    where = "(?='' OR coalesce(d.link_text,'') LIKE ? ESCAPE '!' OR d.url LIKE ? ESCAPE '!' OR d.host LIKE ? ESCAPE '!') AND (?='' OR d.fetch_status=?) AND (?='' OR coalesce(d.relevance,'unknown')=?)"
    args = (q, _pattern(q), _pattern(q), _pattern(q), fetch, fetch, relevance, relevance)
    total = conn.execute(f"SELECT count(*) FROM discovered_document d WHERE {where}", args).fetchone()[0]
    rows = conn.execute(f"""SELECT d.id,coalesce(nullif(trim(d.link_text),''),d.host) title,d.url,d.host,
        s.name source_name,d.media_hint,d.byte_size,d.fetch_status,d.extraction_status,
        coalesce(d.relevance,'unknown') relevance,d.discovered_at
        FROM discovered_document d LEFT JOIN source s ON s.id=d.source_id WHERE {where}
        ORDER BY d.id DESC LIMIT ? OFFSET ?""", args + (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    form = _filters("/documents", q, (
        ("fetch", "Fetch state", fetch, (("", "All states"), *((v, v.title()) for v in ("PENDING", "FETCHED", "SKIPPED", "FAILED")))),
        ("relevance", "Relevance", relevance, (("", "All relevance"), ("district", "District"), ("state", "State"), ("unknown", "Unknown"))),
    ))
    table_rows = [(_link(row["url"], row["title"], clip=True) + f'<small>{_h(row["host"])}</small>', _h(row["source_name"] or "Unassigned"), _badge(row["relevance"], _tone(row["relevance"])), _badge(row["fetch_status"], _tone(row["fetch_status"])), _h((row["extraction_status"] or "not attempted").replace("_", " ").title()), _h(row["media_hint"] or "—"), f'<span class="number">{_bytes(row["byte_size"])}</span>') for row in rows]
    return "Documents", "The discovery queue, including fetched evidence and material still awaiting review or acquisition.", form + _table(("Document", "Source", "Relevance", "Fetch", "Extraction", "Type", "Size"), table_rows, "No documents match these filters.") + _pager("/documents", params, page, total)


def _people(conn: Any, params: Mapping[str, list[str]]) -> tuple[str, str, str]:
    q, page = _query_value(params, "q"), _page_number(params)
    status = _choice(_query_value(params, "status"), {"PROBABLE", "VERIFIED", "DISPUTED"})
    where = "p.merged_into_id IS NULL AND (?='' OR p.status=?) AND (?='' OR p.canonical_name LIKE ? ESCAPE '!' OR EXISTS (SELECT 1 FROM person_alias pa JOIN v_person_canonical x ON x.person_id=pa.person_id WHERE x.canonical_id=p.id AND pa.alias LIKE ? ESCAPE '!'))"
    args = (status, status, q, _pattern(q), _pattern(q))
    total = conn.execute(f"SELECT count(*) FROM person p WHERE {where}", args).fetchone()[0]
    rows = conn.execute(f"""WITH fc AS (
          SELECT pc.canonical_id id,count(*) facts FROM fact f JOIN v_person_canonical pc ON pc.person_id=f.subject_id
          WHERE f.subject_type='person' AND f.is_current=1 AND f.status!='RETRACTED' AND f.is_redacted=0 GROUP BY pc.canonical_id
        ), cc AS (
          SELECT pc.canonical_id id,count(*) candidatures FROM candidature c JOIN v_person_canonical pc ON pc.person_id=c.person_id GROUP BY pc.canonical_id
        ), office AS (
          SELECT pc.canonical_id id,group_concat(DISTINCT pos.title || coalesce(' · '||pos.body,'')) current_offices
          FROM position_holding ph JOIN v_person_canonical pc ON pc.person_id=ph.person_id JOIN position pos ON pos.id=ph.position_id
          WHERE ph.end_date IS NULL AND ph.status!='RETRACTED' GROUP BY pc.canonical_id
        )
        SELECT p.id,p.canonical_name,p.gender,p.status,g.name home_geography,
               coalesce(cc.candidatures,0) candidatures,coalesce(fc.facts,0) facts,office.current_offices
        FROM person p LEFT JOIN geography g ON g.id=p.home_geography_id LEFT JOIN fc ON fc.id=p.id
        LEFT JOIN cc ON cc.id=p.id LEFT JOIN office ON office.id=p.id WHERE {where}
        ORDER BY candidatures DESC,facts DESC,p.canonical_name LIMIT ? OFFSET ?""", args + (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    form = _filters("/people", q, (("status", "Identity status", status, (("", "All statuses"), ("PROBABLE", "Probable"), ("VERIFIED", "Verified identity"), ("DISPUTED", "Disputed"))),))
    table_rows = [(f'<a href="/people/{row["id"]}">{_h(row["canonical_name"])}</a><small>{_h(row["gender"] or "Gender unknown")}{" · " + _h(row["home_geography"]) if row["home_geography"] else ""}</small>', _badge(row["status"], _tone(row["status"])), _h(row["current_offices"] or "—"), f'<span class="number">{_number(row["candidatures"])}</span>', f'<span class="number">{_number(row["facts"])}</span>') for row in rows]
    return "People", "Canonical identities with election, office, and sourced-fact coverage. Identity verification is distinct from fact verification.", form + _table(("Person", "Identity", "Current office", "Candidatures", "Facts"), table_rows, "No people match these filters.") + _pager("/people", params, page, total)


def _fact_value(row: Mapping[str, Any]) -> str:
    if row["value_text"] is not None:
        value = str(row["value_text"])
    elif row["value_num"] is not None:
        value = f'{row["value_num"]:,.2f}'.rstrip("0").rstrip(".")
    elif row["value_date"] is not None:
        value = str(row["value_date"])
    else:
        value = "Structured value withheld from list view"
    return _h(value) + (f' <small>{_h(row["unit"])}</small>' if row["unit"] else "")


def _person_detail(conn: Any, person_id: int) -> tuple[str, str, str] | None:
    person = conn.execute("""SELECT p.id,p.canonical_name,p.father_or_husband_name,
        p.gender,p.dob,p.status,g.name home_geography
        FROM person p LEFT JOIN geography g ON g.id=p.home_geography_id
        WHERE p.id=? AND p.merged_into_id IS NULL""", (person_id,)).fetchone()
    if not person:
        return None
    aliases = conn.execute("""SELECT DISTINCT pa.alias,pa.script
        FROM person_alias pa JOIN v_person_canonical pc ON pc.person_id=pa.person_id
        WHERE pc.canonical_id=? AND pa.alias!=?
        ORDER BY pa.script,pa.alias""", (person_id, person["canonical_name"])).fetchall()
    current_roles_raw = conn.execute("""SELECT o.*,
        (SELECT cs.slug FROM holding_verification hv
         LEFT JOIN source cs ON cs.id=hv.corroborating_source_id
         WHERE hv.holding_id=o.holding_id AND hv.outcome='CONFIRMED'
         ORDER BY hv.verified_at DESC,hv.id DESC LIMIT 1) corroborating_source,
        (SELECT css.url FROM holding_verification hv
         LEFT JOIN source_snapshot css ON css.id=hv.corroborating_snapshot_id
         WHERE hv.holding_id=o.holding_id AND hv.outcome='CONFIRMED'
         ORDER BY hv.verified_at DESC,hv.id DESC LIMIT 1) corroborating_url
        FROM v_current_officeholder o JOIN v_person_canonical pc ON pc.person_id=o.person_id
        WHERE pc.canonical_id=?
        ORDER BY CASE o.status WHEN 'VERIFIED' THEN 0 ELSE 1 END,
                 o.last_checked_at DESC,o.start_date DESC""", (person_id,)).fetchall()
    current_roles = []
    seen_positions: set[int] = set()
    for role in current_roles_raw:
        if role["position_id"] not in seen_positions:
            seen_positions.add(role["position_id"])
            current_roles.append(role)
    career_raw = conn.execute("""SELECT c.* FROM v_career c JOIN v_person_canonical pc ON pc.person_id=c.person_id
        WHERE pc.canonical_id=? ORDER BY c.start_date DESC""", (person_id,)).fetchall()
    career = []
    seen_career: set[tuple[Any, ...]] = set()
    for role in career_raw:
        key = tuple(role[name] for name in (
            "title", "body", "party", "start_date", "end_date", "term_no"
        ))
        if key not in seen_career:
            seen_career.add(key)
            career.append(role)
    elections = conn.execute("""SELECT e.kind,e.year,e.authority,coalesce(con.name,g.name) constituency,
        con.number,pt.abbr party,c.votes,c.vote_share,c.rank,c.result,c.margin,s.slug source_slug
        FROM candidature c JOIN v_person_canonical pc ON pc.person_id=c.person_id JOIN election e ON e.id=c.election_id
        LEFT JOIN constituency con ON con.id=e.constituency_id LEFT JOIN geography g ON g.id=e.geography_id
        LEFT JOIN party pt ON pt.id=c.party_id JOIN source s ON s.id=c.source_id
        WHERE pc.canonical_id=? ORDER BY e.year DESC,e.kind,c.rank""", (person_id,)).fetchall()
    facts = conn.execute("""SELECT f.id,f.predicate,f.value_text,f.value_num,f.value_date,f.unit,f.observed_at,
        f.confidence,f.status,a.accuracy_label,s.slug source_slug,
        coalesce(ss.url,s.url) source_url
        FROM fact f JOIN v_person_canonical pc ON pc.person_id=f.subject_id JOIN v_fact_accuracy a ON a.fact_id=f.id
        JOIN source s ON s.id=f.source_id LEFT JOIN source_snapshot ss ON ss.id=f.snapshot_id
        WHERE pc.canonical_id=? AND f.subject_type='person'
        AND f.is_current=1 AND f.status!='RETRACTED' AND f.is_redacted=0
        ORDER BY f.observed_at DESC,f.predicate,f.id DESC LIMIT 100""", (person_id,)).fetchall()
    profile = f'<section class="metrics" aria-label="Profile"><article class="metric"><strong>{_h(person["status"].title())}</strong><span>Identity status</span></article><article class="metric"><strong>{_number(len(current_roles))}</strong><span>Current roles</span></article><article class="metric"><strong>{_number(len(elections))}</strong><span>Candidatures</span></article><article class="metric"><strong>{_number(len(facts))}</strong><span>Current person facts shown</span></article></section>'
    role_rows = []
    for r in current_roles:
        evidence = (
            _link(r["evidence_url"], r["source_slug"])
            if r["evidence_url"] else
            f'No captured evidence<small>Source register: {_link(r["source_url"], r["source_slug"])}</small>'
        )
        if r["verification_count"]:
            evidence += f'<small>Confirmed by {_link(r["corroborating_url"], r["corroborating_source"] or "second source")}</small>'
        evidence_state = (
            "VERIFIED" if r["verification_count"] else
            r["status"] if r["status"] in {"DISPUTED", "RETRACTED"} else
            "UNVERIFIED"
        )
        state = _badge(evidence_state, _tone(evidence_state)) + " " + _badge(
            r["freshness"], _tone(r["freshness"])
        )
        role_rows.append((
            _h(r["title"]), _h(r["body"] or "—"), _h(r["party"] or "—"),
            _h(r["start_date"] or "Date not loaded"), state, evidence,
            _h(r["last_checked_at"] or "Not checked"),
        ))
    career_rows = [(_h(r["title"]), _h(r["body"] or "—"), _h(r["party"] or "—"), _h(r["start_date"] or "—"), _h(r["end_date"] or "Present"), _badge(r["status"], _tone(r["status"]))) for r in career]
    election_rows = [(_h(f'{r["kind"]} {r["year"]}'), _h(r["constituency"] or "—"), _h(r["party"] or "—"), _badge(r["result"] or "unknown", _tone(r["result"])), f'<span class="number">{_number(r["votes"])}</span>', _h(r["source_slug"])) for r in elections]
    fact_rows = [(_h(r["predicate"].replace("_", " ").title()), _fact_value(r), _badge(r["status"], _tone(r["status"])), _h(r["accuracy_label"] or "unassessed"), _link(r["source_url"], r["source_slug"]), _h(r["observed_at"]), f'<span class="number">{float(r["confidence"]):.0%}</span>') for r in facts]
    identity_notes = []
    if aliases:
        identity_notes.append("Also recorded as " + ", ".join(row["alias"] for row in aliases))
    if person["father_or_husband_name"]:
        identity_notes.append("Parent / spouse name reported by a source: " + person["father_or_husband_name"])
    identity_html = (
        '<p class="notice"><strong>Identity notes:</strong> ' + _h(". ".join(identity_notes)) + '.</p>'
        if identity_notes else ""
    )
    content = ('<a class="back" href="/people">← All people</a>' + profile + identity_html
        + '<p class="notice">Status describes the evidence in this database. A verified role has a recorded corroborating source; affidavit information remains self-declared.</p>'
        + '<section><header class="section-head"><h2>Current roles</h2><p>Freshness and provenance</p></header>' + _table(("Office", "Body", "Party", "Since", "Status", "Evidence", "Last checked"), role_rows, "No current role is loaded.") + "</section>"
        + '<section><header class="section-head"><h2>Career</h2></header>' + _table(("Position", "Body", "Party", "From", "To", "Status"), career_rows, "No position history loaded.") + "</section>"
        + '<section><header class="section-head"><h2>Election history</h2></header>' + _table(("Election", "Constituency", "Party", "Result", "Votes", "Source"), election_rows, "No candidature history loaded.") + "</section>"
        + '<section><header class="section-head"><h2>Current facts</h2><p>First 100 records</p></header>' + _table(("Fact", "Value", "Status", "Accuracy", "Source", "Observed", "Confidence"), fact_rows, "No current facts loaded.") + "</section>")
    gender = {"M": "Male", "F": "Female", "O": "Other"}.get(
        person["gender"], person["gender"]
    )
    intro = " · ".join(v for v in (gender, person["home_geography"], person["dob"]) if v) or "Canonical person record"
    return person["canonical_name"], intro, content


def _elections(conn: Any) -> tuple[str, str, str]:
    rows = conn.execute("""SELECT e.id,e.kind,e.year,e.authority,coalesce(c.name,g.name) constituency,
        c.number,c.reserved,e.poll_date,e.result_date,e.electors,e.votes_polled,e.turnout_pct,
        count(ca.id) candidates,group_concat(CASE WHEN ca.result='WON' THEN p.canonical_name END) winners,
        s.slug source_slug FROM election e LEFT JOIN constituency c ON c.id=e.constituency_id
        LEFT JOIN geography g ON g.id=e.geography_id LEFT JOIN candidature ca ON ca.election_id=e.id
        LEFT JOIN person p ON p.id=ca.person_id JOIN source s ON s.id=e.source_id
        GROUP BY e.id ORDER BY e.year DESC,e.kind,e.id""").fetchall()
    table_rows = [(_h(f'{r["kind"]} {r["year"]}'), _h((str(r["number"]) + " · " if r["number"] else "") + (r["constituency"] or "—")), _badge(r["authority"]), _h(r["winners"] or "No verified winner loaded"), f'<span class="number">{_number(r["candidates"])}</span>', f'<span class="number">{_number(r["votes_polled"])}</span>', _h(f'{r["turnout_pct"]:.1f}%' if r["turnout_pct"] is not None else "—"), _h(r["source_slug"])) for r in rows]
    content = '<p class="notice">Election rows reproduce loaded source data. Multiple recorded winners or missing totals should be treated as quality-review signals.</p>' + _table(("Election", "Constituency", "Authority", "Recorded winner", "Candidates", "Votes polled", "Turnout", "Source"), table_rows, "No elections loaded.")
    return "Elections", "Loaded parliamentary and assembly contests, candidate coverage, and source authority.", content


def _facts(conn: Any, params: Mapping[str, list[str]]) -> tuple[str, str, str]:
    q, page = _query_value(params, "q"), _page_number(params)
    status = _choice(_query_value(params, "status"), {"PROBABLE", "VERIFIED", "DISPUTED"})
    subject = _query_value(params, "subject")
    where = "f.is_current=1 AND f.status!='RETRACTED' AND f.is_redacted=0 AND (?='' OR f.status=?) AND (?='' OR f.subject_type=?) AND (?='' OR f.predicate LIKE ? ESCAPE '!' OR coalesce(f.value_text,'') LIKE ? ESCAPE '!' OR s.slug LIKE ? ESCAPE '!')"
    args = (status, status, subject, subject, q, _pattern(q), _pattern(q), _pattern(q))
    total = conn.execute(f"SELECT count(*) FROM fact f JOIN source s ON s.id=f.source_id WHERE {where}", args).fetchone()[0]
    rows = conn.execute(f"""SELECT f.id,f.subject_type,f.subject_id,f.predicate,f.value_text,f.value_num,f.value_date,
        f.unit,f.observed_at,f.confidence,f.status,a.accuracy_label,s.slug source_slug,s.url source_url,
        CASE f.subject_type WHEN 'person' THEN (SELECT canonical_name FROM person WHERE id=f.subject_id)
          WHEN 'geography' THEN (SELECT name FROM geography WHERE id=f.subject_id)
          WHEN 'position' THEN (SELECT title || coalesce(' · '||body,'') FROM position WHERE id=f.subject_id)
          WHEN 'election' THEN (SELECT kind || ' ' || year FROM election WHERE id=f.subject_id)
          ELSE f.subject_type || ' #' || f.subject_id END subject_label
        FROM fact f JOIN source s ON s.id=f.source_id JOIN v_fact_accuracy a ON a.fact_id=f.id
        WHERE {where} ORDER BY f.id DESC LIMIT ? OFFSET ?""", args + (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    types = [r[0] for r in conn.execute("SELECT DISTINCT subject_type FROM fact ORDER BY subject_type")]
    form = _filters("/facts", q, (
        ("status", "Fact status", status, (("", "All active states"), ("PROBABLE", "Probable"), ("VERIFIED", "Verified"), ("DISPUTED", "Disputed"))),
        ("subject", "Subject", subject, (("", "All subjects"), *((v, v.replace("_", " ").title()) for v in types))),
    ))
    table_rows = [(_h(r["id"]), f'<strong>{_h(r["subject_label"] or f"{r["subject_type"]} #{r["subject_id"]}")}</strong><small>{_h(r["subject_type"])}</small>', _h(r["predicate"].replace("_", " ").title()), _fact_value(r), _badge(r["status"], _tone(r["status"])), _h(r["accuracy_label"] or "unassessed"), _link(r["source_url"], r["source_slug"]), _h(r["observed_at"])) for r in rows]
    content = '<p class="notice">No fact has passed the publication gate yet. This page is an internal verification workspace.</p>' + form + _table(("ID", "Subject", "Predicate", "Value", "Status", "Accuracy", "Source", "Observed"), table_rows, "No facts match these filters.") + _pager("/facts", params, page, total)
    return "Facts", "Current, non-redacted research assertions with their provenance and quality state.", content


def _reviews(conn: Any, params: Mapping[str, list[str]]) -> tuple[str, str, str]:
    q, page = _query_value(params, "q"), _page_number(params)
    state = _choice(_query_value(params, "state", "OPEN"), {"OPEN", "CLAIMED", "DONE", "SKIPPED"})
    where = "(?='' OR rq.state=?) AND (?='' OR rq.reason LIKE ? ESCAPE '!' OR coalesce(f.predicate,'') LIKE ? ESCAPE '!')"
    args = (state, state, q, _pattern(q), _pattern(q))
    total = conn.execute(f"SELECT count(*) FROM review_queue rq LEFT JOIN fact f ON f.id=rq.fact_id WHERE {where}", args).fetchone()[0]
    rows = conn.execute(f"""SELECT rq.id,rq.priority,rq.state,rq.reason,rq.created_at,f.subject_type,f.subject_id,
        f.predicate,f.value_text,f.value_num,f.value_date,f.unit,s.slug source_slug FROM review_queue rq
        LEFT JOIN fact f ON f.id=rq.fact_id LEFT JOIN source s ON s.id=f.source_id WHERE {where}
        ORDER BY rq.priority,rq.id DESC LIMIT ? OFFSET ?""", args + (PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    form = _filters("/reviews", q, (("state", "Queue state", state, tuple((v, v.title()) for v in ("OPEN", "CLAIMED", "DONE", "SKIPPED"))),))
    table_rows = [(f'<strong>#{_h(r["id"])}</strong><small>P{_h(r["priority"])}</small>', _badge(r["state"], _tone(r["state"])), _h(r["reason"]), _h((r["predicate"] or "No linked fact").replace("_", " ").title()), _fact_value(r) if r["predicate"] else "—", _h(r["source_slug"] or "—"), _h((r["created_at"] or "—")[:10])) for r in rows]
    return "Review queue", "Items requiring human reconciliation, source checks, or verification.", form + _table(("Item", "State", "Reason", "Fact", "Value", "Source", "Created"), table_rows, "No review items match these filters.") + _pager("/reviews", params, page, total)


def render(path: str, params: Mapping[str, list[str]], db_path: Path | None = None) -> tuple[int, str]:
    with closing(connect(db_path, readonly=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        active = path.strip("/").split("/", 1)[0] or "structure"
        if path == "/":
            title, intro, content = _political_structure(conn)
        elif path == "/data":
            title, intro, content = _overview(conn)
        elif path == "/sources":
            title, intro, content = _sources(conn, params)
        elif path == "/snapshots":
            title, intro, content = _snapshots(conn, params)
        elif path == "/documents":
            title, intro, content = _documents(conn, params)
        elif path == "/people":
            title, intro, content = _people(conn, params)
        elif match := re.fullmatch(r"/people/(\d+)", path):
            active = "people"
            result = _person_detail(conn, int(match.group(1)))
            if result is None:
                return _layout("Person not found", active, "No canonical person has this identifier.", '<p class="empty"><a href="/people">Return to people</a></p>', status=404)
            title, intro, content = result
        elif path == "/elections":
            title, intro, content = _elections(conn)
        elif path == "/facts":
            title, intro, content = _facts(conn, params)
        elif path == "/reviews":
            title, intro, content = _reviews(conn, params)
        else:
            return _layout("Page not found", "", "The requested view does not exist.", '<p class="empty"><a href="/">Return to political structure</a></p>', status=404)
    return _layout(title, active, intro, content)


class BrowserHandler(BaseHTTPRequestHandler):
    server_version = "PolimarketBrowser/0.1"

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        parsed = urlsplit(self.path)
        try:
            status, page = render(parsed.path, parse_qs(parsed.query), self.server.db_path)
        except Exception as exc:
            status, page = _layout("Unable to load data", "", "The local database could not answer this request.", f'<p class="notice">{_h(type(exc).__name__)}: {_h(exc)}</p>', status=500)
        payload = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)


class BrowserServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], db_path: Path | None = None):
        self.db_path = Path(db_path or settings.db_path)
        super().__init__(address, BrowserHandler)


def make_server(host: str = "127.0.0.1", port: int = 8000, db_path: Path | None = None) -> BrowserServer:
    return BrowserServer((host, port), db_path)


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("the research browser is local-only; use 127.0.0.1 or localhost")
    server = make_server(host, port)
    print(f"Dwarka Data browser: http://{host}:{server.server_port}")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


__all__ = ["make_server", "render", "serve"]
