"""polimarket command line."""

from __future__ import annotations

import argparse
import json
import sys

from polimarket.config import settings
from polimarket.db import connect, init_db, schema_version, transaction


def cmd_initdb(args: argparse.Namespace) -> int:
    from polimarket.seed import dwarka
    from polimarket.sources import register_all

    conn = init_db()
    with transaction(conn):
        sources = register_all(conn)
    print(f"db      {settings.db_path}")
    print(f"schema  v{schema_version(conn)}")
    print(f"sources {len(sources)} registered")

    if not args.no_seed:
        with transaction(conn):
            structure = dwarka.load(conn)
            baseline = dwarka.load_baseline(conn)
        print(f"seed    {structure | baseline}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    conn = connect(readonly=True)
    print(f"db {settings.db_path}  schema v{schema_version(conn)}\n")

    counts = [
        (name, conn.execute(f"SELECT count(*) c FROM {name}").fetchone()["c"])
        for name in ("source", "source_snapshot", "geography", "constituency", "person",
                     "position_holding", "election", "candidature", "affidavit",
                     "fact", "verification", "review_queue", "redaction_log",
                     "ogd_resource")
    ]
    for name, count in counts:
        print(f"  {name:18} {count:>8}")

    geo = conn.execute(
        "SELECT level, count(*) c FROM geography GROUP BY level ORDER BY c DESC"
    ).fetchall()
    if geo:
        print("\ngeography by level")
        for row in geo:
            print(f"  {row['level']:16} {row['c']:>8}")

    fact_status = conn.execute(
        "SELECT status, count(*) c FROM fact WHERE is_current=1 GROUP BY status"
    ).fetchall()
    if fact_status:
        print("\ncurrent facts by status")
        for row in fact_status:
            print(f"  {row['status']:12} {row['c']:>8}")

    queue = conn.execute(
        "SELECT priority, count(*) c FROM review_queue WHERE state='OPEN' GROUP BY priority"
    ).fetchall()
    if queue:
        total = sum(r["c"] for r in queue)
        print(f"\nreview queue: {total} open  (~{total / 50:.0f} person-hours at 50 facts/hr)")
        for row in queue:
            print(f"  P{row['priority']} {row['c']:>8}")

    stale = conn.execute("SELECT count(*) c FROM v_stale_fact").fetchone()["c"]
    print(f"\nstale facts (past source refresh window): {stale}")

    unpublishable = conn.execute(
        "SELECT count(*) c FROM v_current_fact WHERE last_verified_at IS NULL"
    ).fetchone()["c"]
    print(f"facts failing the publication gate (no last_verified_at): {unpublishable}")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    conn = connect(readonly=True)
    rows = conn.execute(
        """SELECT q.id, q.priority, q.reason, f.subject_type, f.subject_id, f.predicate,
                  f.value_text, f.value_num, s.slug
           FROM review_queue q
           LEFT JOIN fact f ON f.id = q.fact_id
           LEFT JOIN source s ON s.id = f.source_id
           WHERE q.state='OPEN' ORDER BY q.priority, q.id LIMIT ?""",
        (args.limit,),
    ).fetchall()
    if not rows:
        print("queue empty")
        return 0
    for row in rows:
        value = row["value_text"] if row["value_text"] is not None else row["value_num"]
        print(f"[{row['id']}] P{row['priority']} {row['subject_type']}#{row['subject_id']} "
              f"{row['predicate']} = {value}  ({row['slug']})\n     {row['reason']}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    from polimarket.db import repo

    conn = connect()
    with transaction(conn):
        repo.verify_fact(conn, fact_id=args.fact_id, outcome=args.outcome,
                         method="HUMAN_REVIEW", verified_by=args.by, notes=args.notes)
    row = conn.execute("SELECT status, last_verified_at FROM fact WHERE id=?",
                       (args.fact_id,)).fetchone()
    print(f"fact {args.fact_id} -> {row['status']} at {row['last_verified_at']}")
    return 0


def cmd_ogd_sync(args: argparse.Namespace) -> int:
    from polimarket.collectors import ogd
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "ogd.sync_catalogue") as run_id:
        with Fetcher(conn, ingest_run_id=run_id) as fetcher:
            stats = ogd.sync_catalogue(conn, fetcher, page_size=args.page_size,
                                       max_pages=args.max_pages,
                                       start_offset=args.start_offset)
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_ogd_search(args: argparse.Namespace) -> int:
    from polimarket.collectors import ogd

    conn = connect(readonly=True)
    rows = ogd.search_catalogue(conn, args.query, limit=args.limit)
    if not rows:
        synced = conn.execute("SELECT count(*) c FROM ogd_resource").fetchone()["c"]
        total = conn.execute(
            "SELECT json_extract(stats,'$.catalogue_total') t FROM ingest_run "
            "WHERE collector='ogd.sync_catalogue' AND status='OK' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        print(f"no match. {synced} resources synced locally"
              + (f" of {total['t']} in the catalogue" if total and total["t"] else "")
              + ".\n(FTS terms are ANDed -- try a single word, or sync more pages.)")
        return 1
    for row in rows:
        print(f"  {row['index_name']}  {(row['title'] or '')[:64]}")
        if args.raw:
            print(f"{'':4}{row['raw']}")
    return 0


def cmd_collect_ogd_raw(args: argparse.Namespace) -> int:
    from polimarket.collectors import ogd_raw
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    if args.curated_priority:
        collector, collect = "ogd.raw.curated", ogd_raw.collect_curated_raw
    elif args.district_named:
        collector, collect = "ogd.raw.named", ogd_raw.collect_named_raw
    else:
        collector, collect = "ogd.raw", ogd_raw.collect_raw
    with repo.ingest_run(conn, collector) as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            stats = collect(
                conn,
                fetcher,
                max_resources=args.max_resources,
                max_records=args.max_records,
                page_size=args.page_size,
                cursor=args.cursor,
            )
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_collect_official_raw(args: argparse.Namespace) -> int:
    from polimarket.collectors import official_documents
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "official_documents.raw") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            stats = official_documents.collect(
                conn,
                fetcher,
                limit=args.limit,
                categories=tuple(args.category or ()),
            )
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_collect_local_finance_raw(args: argparse.Namespace) -> int:
    from polimarket.collectors import local_finance_raw
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "local_finance.raw") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            stats = local_finance_raw.collect(
                conn,
                fetcher,
                limit=args.limit,
                sources=tuple(args.source or ()),
                categories=tuple(args.category or ()),
                years=tuple(args.year or ()),
            )
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_collect_legislative_raw(args: argparse.Namespace) -> int:
    from polimarket.collectors import legislative_documents
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "legislative.raw") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            stats = legislative_documents.collect(conn, fetcher, limit=args.limit)
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_collect_works_raw(args: argparse.Namespace) -> int:
    from polimarket.collectors import works_procurement
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    selected = ("mplads", "mgnrega", "gem") if args.source == "all" else (args.source,)
    stats: dict[str, object] = {
        "selected": list(selected),
        "blocked_sources": works_procurement.blocked_sources(),
        "errors": [],
    }
    with repo.ingest_run(conn, "works_procurement.raw") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            for source in selected:
                try:
                    if source == "mplads":
                        result = works_procurement.collect_mplads(
                            conn, fetcher, max_reports=args.mplads_max_reports,
                        )
                    elif source == "mgnrega":
                        result = works_procurement.collect_mgnrega(
                            conn, fetcher, financial_year=args.financial_year,
                            max_reports=args.mgnrega_max_reports,
                        )
                    else:
                        result = works_procurement.collect_gem(
                            conn, fetcher, max_pages=args.gem_max_pages,
                        )
                    stats[source] = result
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                    stats[source] = {"error": error}
                    stats["errors"] = list(stats["errors"]) + [
                        {"source": source, "error": error}
                    ]
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2))
    return 0


def cmd_collect_district(args: argparse.Namespace) -> int:
    from polimarket.collectors import district
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "district_site") as run_id:
        with Fetcher(conn, ingest_run_id=run_id) as fetcher:
            stats: dict[str, object] = {}
            if args.what in ("all", "panchayats"):
                if args.from_dir:
                    stats["gram_panchayats"] = district.collect_gram_panchayats_from_dir(
                        conn, fetcher, args.from_dir)
                else:
                    stats["gram_panchayats"] = district.collect_gram_panchayats(conn, fetcher)
            if args.what in ("all", "constituencies"):
                stats["constituencies"] = district.collect_constituencies(conn, fetcher)
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2, default=str))
    return 0


def cmd_collect_lgd(args: argparse.Namespace) -> int:
    from polimarket.collectors import lgd
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "lgd") as run_id:
        with Fetcher(conn, ingest_run_id=run_id) as fetcher:
            stats = lgd.backfill_nagarpalika_codes(conn, fetcher)
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2, default=str))
    return 0


def cmd_collect_myneta(args: argparse.Namespace) -> int:
    if not args.adr_permission_record:
        print(
            "refusing automated MyNeta collection: ADR terms require written consent; "
            "pass --adr-permission-record with the approval/ticket reference",
            file=sys.stderr,
        )
        return 2
    from polimarket.collectors import myneta
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    refs = myneta.DEVBHUMI_DWARKA
    if args.year:
        refs = tuple(r for r in refs if r.year in args.year)
    if args.ac:
        refs = tuple(r for r in refs if r.con_number in args.ac)

    with repo.ingest_run(conn, "myneta") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            results = myneta.load_all(conn, fetcher, refs,
                                      with_detail=not args.no_detail)
        repo.set_run_stats(conn, run_id, results=results,
                           permission_record=args.adr_permission_record)
    print(json.dumps(results, indent=2, default=str))
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    from polimarket import resolve as resolver
    from polimarket.db import repo

    conn = connect()
    with repo.ingest_run(conn, "resolve") as run_id:
        stats = resolver.resolve(conn, apply=args.apply)
        repo.set_run_stats(conn, run_id, **{k: v for k, v in stats.items() if k != "examples"})
    print(json.dumps(stats, indent=2, default=str))
    if not args.apply:
        print("\n(dry run -- pass --apply to merge the strong pairs)")
    return 0


def cmd_accuracy(args: argparse.Namespace) -> int:
    conn = connect(readonly=True)
    if args.reload:
        from polimarket import accuracy as acc
        from polimarket.db import transaction
        conn = connect()
        with transaction(conn):
            print(json.dumps(acc.load(conn)))

    print("accuracy label distribution (current facts)\n")
    for row in conn.execute("""
        SELECT accuracy_label, count(*) c FROM v_fact_accuracy
        WHERE is_current=1 GROUP BY accuracy_label ORDER BY c DESC"""):
        print(f"  {row['accuracy_label']:26} {row['c']:>7}")

    print("\nby source\n")
    for row in conn.execute("""
        SELECT source_slug, source_tier, self_attested, transcription_risk,
               source_measured_accuracy, count(*) c
        FROM v_fact_accuracy WHERE is_current=1
        GROUP BY source_slug ORDER BY c DESC"""):
        measured = ("%.2f" % row["source_measured_accuracy"]
                    if row["source_measured_accuracy"] is not None else "none published")
        print(f"  {row['source_slug']:22} {str(row['source_tier'] or '?'):20} "
              f"facts={row['c']:>6}  self_attested={row['self_attested']}  "
              f"transcription={row['transcription_risk'] or '?':6}  measured={measured}")

    if args.caveats:
        print("\ncaveats\n")
        for row in conn.execute("""
            SELECT s.slug, a.caveat FROM source_accuracy a JOIN source s ON s.id=a.source_id
            WHERE a.caveat IS NOT NULL ORDER BY s.slug"""):
            print(f"  {row['slug']}:\n     {row['caveat']}")
    return 0


def cmd_collect_expenses(args: argparse.Namespace) -> int:
    if not args.adr_permission_record:
        print(
            "refusing automated MyNeta collection: ADR terms require written consent; "
            "pass --adr-permission-record with the approval/ticket reference",
            file=sys.stderr,
        )
        return 2
    from polimarket.collectors import myneta
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    # Constituency names as ADR spells them on the expense page.
    NAMES = {"Gujarat2022": ("KHAMBHALIA", "DWARKA"),
             "Gujarat2017": ("KHAMBHALIA", "DWARKA"),
             "Gujarat2012": ("KHAMBHALIA", "DWARKA"),
             "LokSabha2024": ("JAMNAGAR",), "LokSabha2019": ("JAMNAGAR",),
             "ls2014": ("JAMNAGAR",)}

    conn = connect()
    results = []
    seen: set[str] = set()
    with repo.ingest_run(conn, "myneta.expenses") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            for ref in myneta.DEVBHUMI_DWARKA:
                if ref.slug in seen or ref.slug not in NAMES:
                    continue
                seen.add(ref.slug)
                try:
                    results.append(myneta.load_winner_expenses(
                        conn, fetcher, ref, NAMES[ref.slug]))
                except Exception as exc:
                    results.append({"slug": ref.slug, "error": f"{type(exc).__name__}: {exc}"})
        repo.set_run_stats(conn, run_id, results=results,
                           permission_record=args.adr_permission_record)
    print(json.dumps(results, indent=2, default=str))
    return 0


def cmd_collect_officers(args: argparse.Namespace) -> int:
    from polimarket.collectors import district_officers
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "district_officers") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            stats = district_officers.collect(conn, fetcher)
        repo.set_run_stats(conn, run_id, **{k: v for k, v in stats.items() if k != "anomalies"})
    print(json.dumps(stats, indent=2, default=str))
    return 0


def cmd_collect_party_organization(args: argparse.Namespace) -> int:
    """Load a small, curated district party-office evidence set."""
    from polimarket.collectors import party_organization
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    conn = connect()
    with repo.ingest_run(conn, "party_organization") as run_id:
        with Fetcher(conn, ingest_run_id=run_id, delay=args.delay) as fetcher:
            stats = party_organization.collect(conn, fetcher)
        repo.set_run_stats(conn, run_id, **stats)
    print(json.dumps(stats, indent=2, default=str))
    return 1 if stats["errors"] else 0


def cmd_discover(args: argparse.Namespace) -> int:
    from polimarket import discover
    from polimarket.db import repo

    conn = connect()
    with repo.ingest_run(conn, "discover") as run_id:
        results = discover.run(conn, tuple(args.host) if args.host else None,
                              verbose=not args.quiet)
        repo.set_run_stats(conn, run_id, results=results)
    print("\n" + json.dumps(results, indent=2, default=str))

    print("\ndocument inventory\n")
    for row in conn.execute("""
        SELECT host, media_hint, count(*) n,
               sum(CASE WHEN relevance='district' THEN 1 ELSE 0 END) district
        FROM discovered_document GROUP BY host, media_hint ORDER BY n DESC"""):
        print(f"  {row['host']:34} {row['media_hint'] or '?':5} total={row['n']:>5}  "
              f"district-relevant={row['district']}")
    total = conn.execute("SELECT count(*) c FROM discovered_document").fetchone()["c"]
    dist = conn.execute(
        "SELECT count(*) c FROM discovered_document WHERE relevance='district'").fetchone()["c"]
    print(f"\n  TOTAL {total} documents, {dist} district-relevant")
    return 0


def cmd_fetch_docs(args: argparse.Namespace) -> int:
    from polimarket import discover
    from polimarket.db import repo

    conn = connect()
    with repo.ingest_run(conn, "fetch_documents") as run_id:
        stats = discover.fetch_documents(
            conn, relevance=None if args.all else args.relevance,
            limit=args.limit, delay=args.delay, ingest_run_id=run_id)
        extraction = discover.classify_extraction(conn)
        # Relevance from CONTENT, not just the URL -- state-level reports name
        # the district in their body, never in their filename.
        reclass = discover.reclassify_by_content(conn)
        repo.set_run_stats(conn, run_id, fetch=stats, extraction=extraction,
                           reclassified=reclass)
    print(json.dumps({"fetch": stats, "extraction": extraction,
                      "content_relevance": reclass}, indent=2, default=str))

    print("\ninventory\n")
    for row in conn.execute("""
        SELECT fetch_status, extraction_status, count(*) n
        FROM discovered_document GROUP BY fetch_status, extraction_status
        ORDER BY n DESC"""):
        print(f"  {row['fetch_status']:9} {row['extraction_status']:16} {row['n']:>6}")
    return 0


def cmd_load_rosters(args: argparse.Namespace) -> int:
    from polimarket.collectors import rosters
    from polimarket.db import repo, transaction

    conn = connect()
    with repo.ingest_run(conn, "rosters") as run_id:
        with transaction(conn):
            stats = rosters.load_all(conn)
        repo.set_run_stats(conn, run_id, rows_loaded=stats["rows_loaded"],
                           documents=stats["documents"])
    print(json.dumps(stats, indent=2, default=str))
    return 0


def cmd_collect_local(args: argparse.Namespace) -> int:
    from polimarket.collectors import egramswaraj
    from polimarket.db import repo, transaction

    conn = connect()
    with repo.ingest_run(conn, "egramswaraj") as run_id:
        with Fetcher_ctx(conn, run_id, args.delay) as fetcher:
            with transaction(conn):
                stats = egramswaraj.collect(conn, fetcher)
        repo.set_run_stats(conn, run_id, **{k: v for k, v in stats.items() if k != "notes"})
    print(json.dumps(stats, indent=2, default=str))
    return 0


def Fetcher_ctx(conn, run_id, delay):
    from polimarket.fetch import Fetcher
    return Fetcher(conn, ingest_run_id=run_id, delay=delay)


def cmd_load_form20(args: argparse.Namespace) -> int:
    from polimarket.collectors import form20
    from polimarket.db import repo, transaction

    # (url fragment, election kind, year, constituency kind, number)
    TARGETS = [
        ("%Form20_2012/AC081%", "VS", 2012, "AC", 81),
        ("%Form20_2012/AC082%", "VS", 2012, "AC", 82),
        ("%Form20_2017/AC081%", "VS", 2017, "AC", 81),
        ("%Form20_2017/AC082%", "VS", 2017, "AC", 82),
        ("%Form20_2014/AC081%", "LS", 2014, "PC", 12),
        ("%Form20_2014/AC082%", "LS", 2014, "PC", 12),
        ("%Form20_2019/AC081%", "LS", 2019, "PC", 12),
        ("%Form20_2019/AC082%", "LS", 2019, "PC", 12),
    ]
    conn = connect()
    results = []
    with repo.ingest_run(conn, "form20") as run_id:
        with transaction(conn):
            for pattern, kind, year, ck, cn in TARGETS:
                try:
                    results.append(form20.load(conn, url_like=pattern, kind=kind,
                                               year=year, con_kind=ck, con_number=cn))
                except Exception as exc:
                    results.append({"url_like": pattern,
                                    "error": f"{type(exc).__name__}: {exc}"})
        repo.set_run_stats(conn, run_id, files=len(results))
    for r in results:
        tag = r.get("url", r.get("url_like", "?")).rsplit("/", 1)[-1]
        print(f"  {tag:16} booths={r.get('booths', 0):>4} matched={r.get('matched', 0):>3} "
              f"valid={r.get('total_valid_votes', 0):>8,} {r.get('error') or ''}")
        for a in (r.get("anomalies") or [])[:1]:
            print(f"       ! {a}")
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    from polimarket import profile

    conn = connect(readonly=True)
    found = profile.find_person(conn, args.name)
    if found is None:
        print(f"no person matching {args.name!r}")
        return 1
    person_id, _ = found
    print(profile.render(profile.build(conn, person_id)))
    return 0


def cmd_verify_cross(args: argparse.Namespace) -> int:
    from polimarket import verify as verifier
    from polimarket.db import repo, transaction

    conn = connect()
    with repo.ingest_run(conn, "cross_verify") as run_id:
        with transaction(conn):
            stats = verifier.run(conn)
        repo.set_run_stats(conn, run_id, **{k: str(v) for k, v in stats.items()})
    print(json.dumps(stats, indent=2, default=str))

    print("\ngate status")
    for label, sql in (
        ("VERIFIED facts", "SELECT count(*) c FROM fact WHERE status='VERIFIED'"),
        ("verification rows", "SELECT count(*) c FROM verification"),
        ("PUBLISHABLE facts", "SELECT count(*) c FROM v_publishable_fact"),
    ):
        print(f"  {label:20} {conn.execute(sql).fetchone()['c']:>6}")
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    conn = connect(readonly=True)
    rows = conn.execute(
        """SELECT slug, name, licence, redistributable, attribution_required,
                  stale_after_days, last_checked_at, known_gaps
           FROM source ORDER BY tier, slug"""
    ).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=2))
        return 0
    for row in rows:
        flags = "".join(("R" if row["redistributable"] else "-",
                         "A" if row["attribution_required"] else "-"))
        print(f"  {row['slug']:20} [{flags}] {row['licence'][:38]:40} "
              f"checked={row['last_checked_at'] or 'never'}")
        if row["known_gaps"]:
            print(f"{'':24} ! {row['known_gaps']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from polimarket.web import serve

    serve(host=args.host, port=args.port)
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    import json
    from polimarket.query import get_platform_summary, search_domain, search_person

    if args.summary:
        summary = get_platform_summary()
        print("=== DEVBHUMI DWARKA PLATFORM METRICS ===")
        for k, v in summary.items():
            print(f"  {k:22}: {v:>8,}")
        return 0

    if args.entity:
        results = search_person(args.entity, limit=args.limit)
        print(f"Found {len(results)} matches for entity: '{args.entity}'\n")
        print(json.dumps(results, indent=2))
        return 0

    if args.domain:
        results = search_domain(args.domain)
        print(f"Found {results['total_matches']} document matches for domain: '{args.domain}'\n")
        print(json.dumps(results, indent=2))
        return 0

    if args.catalog:
        catalog_path = "/home/suresh/dev/polimarket/data/catalog/thematic_domain_index.json"
        with open(catalog_path, "r") as f:
            cat = json.load(f)
        print(json.dumps(cat, indent=2))
        return 0

    print("Please specify a query flag: --entity <name>, --domain <keyword>, --summary, or --catalog")
    return 1



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="polimarket")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init-db", help="create schema, register sources, seed baseline")
    p.add_argument("--no-seed", action="store_true")
    p.set_defaults(func=cmd_initdb)

    p = sub.add_parser("status", help="row counts, queue depth, staleness")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("review", help="list open review queue items")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("verify", help="record a human verification on a fact")
    p.add_argument("fact_id", type=int)
    p.add_argument("outcome", choices=["CONFIRMED", "CORRECTED", "REJECTED", "UNRESOLVED"])
    p.add_argument("--by", default="cli")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("ogd-sync", help="sync the data.gov.in resource catalogue locally")
    p.add_argument("--page-size", type=int, default=500)
    p.add_argument("--max-pages", type=int, default=None)
    p.add_argument("--start-offset", type=int, default=0,
                   help="resume a partial sync (see the last run's stats.offset)")
    p.set_defaults(func=cmd_ogd_sync)

    p = sub.add_parser("ogd-search", help="full-text search the synced catalogue")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--raw", action="store_true", help="print the full stored JSON record")
    p.set_defaults(func=cmd_ogd_search)

    p = sub.add_parser(
        "collect-ogd-raw",
        help="snapshot bounded raw OGD pages relevant to Devbhumi Dwarka",
    )
    p.add_argument("--max-resources", type=int, default=25)
    p.add_argument("--max-records", type=int, default=10_000)
    p.add_argument("--page-size", type=int, default=100)
    p.add_argument("--cursor", help="next_cursor from a previous run")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument(
        "--curated-priority", action="store_true",
        help="fetch the six fixed LGD/Census/sanitation resources before catalogue scans",
    )
    modes.add_argument(
        "--district-named", action="store_true",
        help="fetch APIs whose metadata explicitly names this district/localities",
    )
    p.add_argument("--delay", type=float, default=1.0)
    p.set_defaults(func=cmd_collect_ogd_raw)

    p = sub.add_parser(
        "collect-official-raw",
        help="snapshot allowlisted Devbhumi Dwarka, Gujarat SEC, and CAG PDFs",
    )
    p.add_argument("--limit", type=int, default=10)
    p.add_argument(
        "--category", action="append",
        help="limit to a manifest category; repeat for more than one",
    )
    p.add_argument("--delay", type=float, default=1.0)
    p.set_defaults(func=cmd_collect_official_raw)

    p = sub.add_parser(
        "collect-local-finance-raw",
        help="snapshot bounded public eGramSwaraj/AuditOnline district aggregates",
    )
    p.add_argument("--limit", type=int, default=20)
    p.add_argument(
        "--source", action="append", choices=["egramswaraj", "auditonline"],
        help="limit to one portal; repeat to select both",
    )
    p.add_argument("--category", action="append", help="limit to a manifest category")
    p.add_argument("--year", action="append", help="limit to a financial year (YYYY-YYYY)")
    p.add_argument("--delay", type=float, default=1.0)
    p.set_defaults(func=cmd_collect_local_finance_raw)

    p = sub.add_parser(
        "collect-legislative-raw",
        help="snapshot PRS CC-BY pages and register Sansad/NeVA research references",
    )
    p.add_argument("--limit", type=int, default=6)
    p.add_argument("--delay", type=float, default=1.0)
    p.set_defaults(func=cmd_collect_legislative_raw)

    p = sub.add_parser(
        "collect-works-raw",
        help="collect bounded MPLADS, MGNREGA, and internal-only GeM raw reports",
    )
    p.add_argument("--source", choices=["all", "mplads", "mgnrega", "gem"],
                   default="all")
    p.add_argument("--mplads-max-reports", type=int, default=4)
    p.add_argument("--mgnrega-max-reports", type=int, default=5)
    p.add_argument("--gem-max-pages", type=int, default=3)
    p.add_argument("--financial-year", help="MGNREGA financial year (YYYY-YYYY)")
    p.add_argument("--delay", type=float, default=1.0)
    p.set_defaults(func=cmd_collect_works_raw)

    p = sub.add_parser("collect-district",
                       help="scrape devbhumidwarka.nic.in (GP lists, sitting members)")
    p.add_argument("--what", choices=["all", "panchayats", "constituencies"], default="all")
    p.add_argument("--from-dir", metavar="DIR",
                   help="ingest manually downloaded GP PDFs instead of fetching them "
                        "(cdn.s3waas.gov.in robots.txt disallows all crawlers)")
    p.set_defaults(func=cmd_collect_district)

    p = sub.add_parser("collect-lgd", help="backfill LGD codes from the OGD LGD resources")
    p.set_defaults(func=cmd_collect_lgd)

    p = sub.add_parser("collect-myneta",
                       help="load ADR/MyNeta affidavit data for AC 81/82 across elections")
    p.add_argument("--year", type=int, nargs="*", help="limit to these election years")
    p.add_argument("--ac", type=int, nargs="*", help="limit to these AC numbers")
    p.add_argument("--no-detail", action="store_true",
                   help="candidate lists only, skip per-candidate affidavit pages")
    p.add_argument("--delay", type=float, default=1.5, help="seconds between requests")
    p.add_argument("--adr-permission-record",
                   help="written ADR automation approval or internal ticket reference")
    p.set_defaults(func=cmd_collect_myneta)

    p = sub.add_parser("resolve",
                       help="find people duplicated across elections by name variant")
    p.add_argument("--apply", action="store_true", help="merge the strong pairs")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("accuracy",
                       help="accuracy labels and per-source assessment basis")
    p.add_argument("--reload", action="store_true", help="re-apply the assessments")
    p.add_argument("--caveats", action="store_true", help="print each source's caveat")
    p.set_defaults(func=cmd_accuracy)

    p = sub.add_parser("collect-expenses",
                       help="load winners' declared election expenses from ADR")
    p.add_argument("--delay", type=float, default=6.0)
    p.add_argument("--adr-permission-record",
                   help="written ADR automation approval or internal ticket reference")
    p.set_defaults(func=cmd_collect_expenses)

    p = sub.add_parser("collect-officers",
                       help="load the 2026 district officer directory (Gujarati PDF)")
    p.add_argument("--delay", type=float, default=2.0)
    p.set_defaults(func=cmd_collect_officers)

    p = sub.add_parser(
        "collect-party-organization",
        help="load curated, corroborated Devbhumi Dwarka party officeholders",
    )
    p.add_argument("--delay", type=float, default=1.0)
    p.set_defaults(func=cmd_collect_party_organization)

    p = sub.add_parser("discover",
                       help="crawl the permitted portals and catalogue every document found")
    p.add_argument("--host", nargs="*", help="limit to these hosts")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("fetch-docs", help="download discovered documents into snapshots")
    p.add_argument("--relevance", default="district", help="district | state | unknown")
    p.add_argument("--all", action="store_true", help="ignore relevance filter")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--delay", type=float, default=2.0)
    p.set_defaults(func=cmd_fetch_docs)

    p = sub.add_parser("load-rosters",
                       help="load fetched Gujarati staff-roster PDFs into position rows")
    p.set_defaults(func=cmd_load_rosters)

    p = sub.add_parser("collect-local",
                       help="load gram panchayat members from eGramSwaraj JSON endpoints")
    p.add_argument("--delay", type=float, default=0.8)
    p.set_defaults(func=cmd_collect_local)

    p = sub.add_parser("load-form20",
                       help="parse Form 20 booth-level results into vote counts")
    p.set_defaults(func=cmd_load_form20)

    p = sub.add_parser("profile", help="assemble a readable profile for one person")
    p.add_argument("name")
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("cross-verify",
                       help="confirm CEO Form 20 facts against independent sources")
    p.set_defaults(func=cmd_verify_cross)

    p = sub.add_parser("sources", help="show the source register")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sources)

    p = sub.add_parser("serve", help="open the read-only local data browser")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("query", help="structured querying across political figures, domains, and catalogs")
    p.add_argument("--entity", help="search person name or alias")
    p.add_argument("--domain", help="search domain keyword or document")
    p.add_argument("--summary", action="store_true", help="print high-level intelligence platform metrics")
    p.add_argument("--catalog", action="store_true", help="print full thematic domain catalog")
    p.add_argument("--limit", type=int, default=10, help="max matches to return")
    p.set_defaults(func=cmd_query)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
