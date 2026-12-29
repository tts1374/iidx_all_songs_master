"""Release decisions against the latest published SQLite."""

from __future__ import annotations

import shutil
import sqlite3

import pytest

from src.build_validation import should_create_release, validate_inf_pack_id_stability

pytestmark = [pytest.mark.light, pytest.mark.full]


@pytest.fixture
def databases(tmp_path):
    published = tmp_path / "published.sqlite"
    generated = tmp_path / "generated.sqlite"
    with sqlite3.connect(published) as conn:
        conn.executescript(
            """
            CREATE TABLE music (
                music_id INTEGER PRIMARY KEY,
                textage_id TEXT UNIQUE,
                title TEXT,
                is_ac_active INTEGER,
                is_inf_active INTEGER,
                updated_at TEXT
            );
            CREATE TABLE chart (
                chart_id INTEGER PRIMARY KEY,
                music_id INTEGER,
                play_style TEXT,
                difficulty TEXT,
                is_ac_active INTEGER,
                is_inf_active INTEGER
            );
            CREATE TABLE music_title_alias (alias TEXT);
            INSERT INTO music VALUES (1, 'alpha', 'Old title', 1, 1, 'old');
            INSERT INTO chart VALUES (10, 1, 'SP', 'NORMAL', 1, 1);
            INSERT INTO music_title_alias VALUES ('old alias');
            """
        )
    shutil.copyfile(published, generated)
    return published, generated


def change(path, sql):
    with sqlite3.connect(path) as conn:
        conn.executescript(sql)


def test_music_addition_requires_release(databases):
    published, generated = databases
    change(generated, "INSERT INTO music VALUES (2, 'beta', 'New', 0, 0, 'new');")
    assert should_create_release(str(published), str(generated))


@pytest.mark.parametrize("column", ["is_ac_active", "is_inf_active"])
@pytest.mark.parametrize("old,new", [(0, 1), (1, 0)])
def test_music_activity_change_requires_release(databases, column, old, new):
    published, generated = databases
    change(published, f"UPDATE music SET {column} = {old};")
    change(generated, f"UPDATE music SET {column} = {new};")
    assert should_create_release(str(published), str(generated))


def test_chart_addition_requires_release(databases):
    published, generated = databases
    change(generated, "INSERT INTO chart VALUES (11, 1, 'DP', 'NORMAL', 0, 0);")
    assert should_create_release(str(published), str(generated))


@pytest.mark.parametrize("column", ["is_ac_active", "is_inf_active"])
@pytest.mark.parametrize("old,new", [(0, 1), (1, 0)])
def test_chart_activity_change_requires_release(databases, column, old, new):
    published, generated = databases
    change(published, f"UPDATE chart SET {column} = {old};")
    change(generated, f"UPDATE chart SET {column} = {new};")
    assert should_create_release(str(published), str(generated))


def test_title_only_change_does_not_require_release(databases):
    published, generated = databases
    change(generated, "UPDATE music SET title = 'Corrected title';")
    assert not should_create_release(str(published), str(generated))


def test_timestamp_and_alias_only_changes_do_not_require_release(databases):
    published, generated = databases
    change(
        generated,
        """
        UPDATE music SET updated_at = 'new';
        DELETE FROM music_title_alias;
        INSERT INTO music_title_alias VALUES ('regenerated alias');
        """,
    )
    assert not should_create_release(str(published), str(generated))


def test_internal_ids_are_not_release_keys(databases):
    published, generated = databases
    change(generated, "UPDATE music SET music_id = 7; UPDATE chart SET music_id = 7, chart_id = 20;")
    assert not should_create_release(str(published), str(generated))


def test_missing_music_is_an_error(databases):
    published, generated = databases
    change(generated, "DELETE FROM chart; DELETE FROM music;")
    with pytest.raises(RuntimeError, match="missing music rows"):
        should_create_release(str(published), str(generated))


def test_missing_chart_is_an_error_even_with_addition(databases):
    published, generated = databases
    change(
        generated,
        "DELETE FROM chart; INSERT INTO chart VALUES (11, 1, 'DP', 'NORMAL', 1, 1);",
    )
    with pytest.raises(RuntimeError, match="missing chart rows"):
        should_create_release(str(published), str(generated))


def test_no_comparable_published_sqlite_requires_release(databases):
    _, generated = databases
    assert should_create_release(None, str(generated))


def test_skipped_changes_accumulate_until_release_worthy_change(databases):
    published, generated = databases
    change(generated, "UPDATE music SET title = 'Corrected title';")
    assert not should_create_release(str(published), str(generated))

    change(generated, "UPDATE music SET updated_at = 'new';")
    assert not should_create_release(str(published), str(generated))

    change(generated, "INSERT INTO chart VALUES (11, 1, 'DP', 'NORMAL', 0, 0);")
    assert should_create_release(str(published), str(generated))
    with sqlite3.connect(generated) as conn:
        assert conn.execute("SELECT title, updated_at FROM music").fetchone() == (
            "Corrected title", "new"
        )


@pytest.fixture
def databases_with_inf_unlock(tmp_path):
    published = tmp_path / "published_inf.sqlite"
    generated = tmp_path / "generated_inf.sqlite"
    with sqlite3.connect(published) as conn:
        conn.executescript(
            """
            CREATE TABLE inf_pack (
                inf_pack_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pack_code TEXT NOT NULL UNIQUE,
                pack_name TEXT NOT NULL,
                display_order INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE music (
                music_id INTEGER PRIMARY KEY,
                textage_id TEXT UNIQUE,
                title TEXT,
                is_ac_active INTEGER,
                is_inf_active INTEGER,
                inf_unlock_type TEXT,
                inf_pack_id INTEGER,
                updated_at TEXT
            );
            CREATE TABLE chart (
                chart_id INTEGER PRIMARY KEY,
                music_id INTEGER,
                play_style TEXT,
                difficulty TEXT,
                is_ac_active INTEGER,
                is_inf_active INTEGER
            );
            INSERT INTO inf_pack VALUES (1, 'inf_pack_vol_29', 'Pack 29', 42, 'old', 'old');
            INSERT INTO music VALUES (1, 'alpha', 'Song', 1, 1, NULL, NULL, 'old');
            INSERT INTO chart VALUES (10, 1, 'SP', 'NORMAL', 1, 1);
            """
        )
    shutil.copyfile(published, generated)
    return published, generated


def test_inf_pack_addition_requires_release(databases_with_inf_unlock):
    published, generated = databases_with_inf_unlock
    change(
        generated,
        "INSERT INTO inf_pack VALUES (43, 'inf_pack_vol_30', 'Pack 30', 43, 'new', 'new');",
    )
    assert should_create_release(str(published), str(generated))


def test_inf_pack_metadata_change_requires_release(databases_with_inf_unlock):
    published, generated = databases_with_inf_unlock
    change(generated, "UPDATE inf_pack SET display_order = 99 WHERE pack_code = 'inf_pack_vol_29';")
    assert should_create_release(str(published), str(generated))


def test_inf_unlock_change_requires_release(databases_with_inf_unlock):
    published, generated = databases_with_inf_unlock
    change(
        generated,
        "UPDATE music SET inf_unlock_type = 'pack', inf_pack_id = 1 WHERE textage_id = 'alpha';",
    )
    assert should_create_release(str(published), str(generated))


def test_inf_pack_timestamp_only_change_does_not_require_release(databases_with_inf_unlock):
    published, generated = databases_with_inf_unlock
    change(generated, "UPDATE inf_pack SET updated_at = 'new'; UPDATE music SET updated_at = 'new';")
    assert not should_create_release(str(published), str(generated))


def test_validate_inf_pack_id_stability_allows_additions_and_rejects_shifts(
    databases_with_inf_unlock,
):
    published, generated = databases_with_inf_unlock
    change(
        generated,
        "INSERT INTO inf_pack VALUES (43, 'inf_pack_vol_30', 'Pack 30', 43, 'new', 'new');",
    )
    summary = validate_inf_pack_id_stability(str(published), str(generated))
    assert summary == {
        "old_total": 1,
        "new_total": 2,
        "shared_total": 1,
        "new_only_total": 1,
    }

    change(generated, "UPDATE inf_pack SET inf_pack_id = 2 WHERE pack_code = 'inf_pack_vol_29';")
    with pytest.raises(RuntimeError, match="inf_pack_id mismatches detected"):
        validate_inf_pack_id_stability(str(published), str(generated))


def test_validate_inf_pack_id_stability_rejects_missing_pack_code(databases_with_inf_unlock):
    published, generated = databases_with_inf_unlock
    change(generated, "DELETE FROM inf_pack WHERE pack_code = 'inf_pack_vol_29';")
    with pytest.raises(RuntimeError, match="missing inf_pack rows"):
        validate_inf_pack_id_stability(str(published), str(generated))


def test_validate_inf_pack_id_stability_handles_bootstrap_without_inf_pack_table(
    databases, databases_with_inf_unlock
):
    published_no_pack, _ = databases
    _, generated_with_pack = databases_with_inf_unlock
    summary = validate_inf_pack_id_stability(str(published_no_pack), str(generated_with_pack))
    assert summary["old_total"] == 0
    assert summary["new_total"] == 1
