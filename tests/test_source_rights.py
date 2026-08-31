"""The public export boundary must follow verified source reuse terms."""


def test_permission_and_research_only_sources_are_not_redistributable(conn):
    restricted = {
        "eci_affidavit", "eci_results", "sansad", "neva_gujarat",
        "egramswaraj", "auditonline", "mplads", "cppp", "nprocure", "gem", "myneta",
    }
    rows = conn.execute(
        "SELECT slug, redistributable FROM source WHERE slug IN (%s)"
        % ",".join("?" for _ in restricted),
        tuple(sorted(restricted)),
    ).fetchall()
    assert {row["slug"] for row in rows} == restricted
    assert all(row["redistributable"] == 0 for row in rows)


def test_affirmatively_open_sources_remain_redistributable(conn):
    open_sources = {"ogd_api", "cag", "prs", "lgd"}
    rows = conn.execute(
        "SELECT slug, redistributable FROM source WHERE slug IN (%s)"
        % ",".join("?" for _ in open_sources),
        tuple(sorted(open_sources)),
    ).fetchall()
    assert {row["slug"] for row in rows} == open_sources
    assert all(row["redistributable"] == 1 for row in rows)


def test_myneta_automation_requires_a_permission_record(capsys):
    from polimarket.cli import main

    assert main(["collect-myneta"]) == 2
    assert "written consent" in capsys.readouterr().err
