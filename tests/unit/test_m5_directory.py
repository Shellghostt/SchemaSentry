from __future__ import annotations

import json
from pathlib import Path

import pytest

from schemasentry.cli import main
from schemasentry.errors import ToolError
from schemasentry.migration_directory import load_migration_directory, workspace_path

CASE = Path(__file__).resolve().parents[1] / "corpus-m4/0065-index-concurrent-in-transaction"


def test_ordered_directory_keeps_transaction_context_and_cli_parity(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "03.sql").write_text("COMMIT;")
    (tmp_path / "02.sql").write_text(
        "CREATE INDEX CONCURRENTLY users_name_idx ON public.users(name);"
    )
    (tmp_path / "01.sql").write_text("BEGIN;")
    loaded = load_migration_directory(tmp_path)
    assert [path.name for path in loaded.paths] == ["01.sql", "02.sql", "03.sql"]
    assert loaded.migration.operations[0].transaction == "explicit"
    joined = tmp_path.parent / "joined.sql"
    joined.write_text(loaded.migration.legacy.text, newline="\n")
    args = [
        "compare",
        "--baseline",
        str(CASE / "before.json"),
        "--after",
        str(CASE / "after.json"),
        "--format",
        "json",
    ]
    one = main([*args, "--migration", str(joined)])
    one_text = capsys.readouterr().out
    many = main([*args, "--migrations-dir", str(tmp_path)])
    assert many == one == 2
    assert json.loads(capsys.readouterr().out) == json.loads(one_text)
    assert main([*args, "--migration", str(joined), "--migrations-dir", str(tmp_path)]) == 4
    capsys.readouterr()
    assert (
        main([*args, "--migrations-dir", str(tmp_path), "--output", str(tmp_path / "02.sql")]) == 3
    )
    assert "CREATE INDEX" in (tmp_path / "02.sql").read_text()


def test_directory_bounds_and_unsupported_sql_are_visible(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="no SQL"):
        load_migration_directory(tmp_path)
    source = tmp_path / "01.sql"
    source.write_text("DO $$ BEGIN RAISE NOTICE 'never execute'; END $$;")
    loaded = load_migration_directory(tmp_path)
    assert any(item.status != "supported" for item in loaded.migration.legacy.statements)
    source.write_bytes(b"x" * (256 * 1024))
    with pytest.raises(ToolError, match="256 KiB"):
        load_migration_directory(tmp_path)
    source.write_bytes(b"\xff")
    with pytest.raises(ToolError, match="UTF-8"):
        load_migration_directory(tmp_path)
    source.write_text("SELECT 1;" * 129)
    assert loaded.migration is not None
    assert load_migration_directory(tmp_path).migration.legacy.errors
    for n in range(32):
        (tmp_path / f"extra{n}.sql").write_text("SELECT 1;")
    with pytest.raises(ToolError, match="32 SQL"):
        load_migration_directory(tmp_path)


def test_workspace_scope_file_types_and_symlinks(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    file = root / "regular"
    file.write_text("data")
    assert workspace_path(root, "regular") == file
    for path in ("../regular", str(file), "some\\path"):
        with pytest.raises(ToolError):
            workspace_path(root, path)
    with pytest.raises(ToolError):
        workspace_path(root, ".")
    link = root / "linked.sql"
    try:
        link.symlink_to(file)
    except OSError:
        pytest.skip("host cannot create an unprivileged symlink")
    with pytest.raises(ToolError, match="linked"):
        workspace_path(root, "linked.sql")
    with pytest.raises(ToolError, match="linked"):
        load_migration_directory(root)
