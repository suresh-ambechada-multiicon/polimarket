from __future__ import annotations

from dataclasses import replace

import pytest

from polimarket.db import init_db, transaction
from polimarket.seed import dwarka
from polimarket.sources import register_all


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """Isolated db + blob root. Settings is frozen and imported by value, so
    every module that holds a reference gets the test copy."""
    import polimarket.config as config
    import polimarket.db as db
    import polimarket.db.repo as repo
    import polimarket.collectors.ogd as ogd
    import polimarket.fetch as fetch

    test_settings = replace(config.settings, data_root=tmp_path,
                            db_path=tmp_path / "test.db",
                            open_data_api_key="test-key", request_delay=0.0)
    for module in (config, db, repo, fetch, ogd):
        monkeypatch.setattr(module, "settings", test_settings, raising=False)

    connection = init_db(tmp_path / "test.db")
    with transaction(connection):
        register_all(connection)
    yield connection
    connection.close()


@pytest.fixture
def seeded(conn):
    with transaction(conn):
        dwarka.load(conn)
        dwarka.load_baseline(conn)
    return conn
