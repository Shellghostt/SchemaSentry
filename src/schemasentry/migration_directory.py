"""Bounded ordered secondary evidence; no migration framework is executed."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from schemasentry.errors import ToolError
from schemasentry.m4_migration import AssessmentMigration, parse_assessment_migration
from schemasentry.migration import MAX_SQL_BYTES


def reject_links(path: Path) -> None:
    for item in (path.absolute(), *path.absolute().parents):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ToolError("linked evidence paths are unsupported")


def workspace_path(root: Path, value: str, *, directory: bool = False) -> Path:
    relative = Path(value)
    if not value or relative.is_absolute() or ".." in relative.parts or "\\" in value:
        raise ToolError("evidence must be a relative workspace path")
    path = root / relative
    reject_links(path)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ToolError("evidence is outside the workspace")
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ToolError("evidence has an unsupported file type")
    return path


@dataclass(frozen=True)
class MigrationDirectory:
    migration: AssessmentMigration
    paths: tuple[Path, ...]


def load_migration_directory(path: Path) -> MigrationDirectory:
    try:
        reject_links(path)
        paths: list[Path] = []
        with os.scandir(path) as entries:
            for count, entry in enumerate(entries, 1):
                if count > 1024:
                    raise ToolError("migration directory exceeds 1,024 entries")
                if not entry.name.endswith(".sql"):
                    continue
                item = Path(entry.path)
                reject_links(item)
                if not entry.is_file(follow_symlinks=False):
                    raise ToolError("migration evidence must be regular SQL files")
                paths.append(item)
                if len(paths) > 32:
                    raise ToolError("migration directory exceeds 32 SQL files")
        if not paths:
            raise ToolError("migration directory contains no SQL files")
        parts: list[bytes] = []
        size = 0
        for item in sorted(paths, key=lambda item: item.name):
            with item.open("rb") as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise ToolError("migration evidence must be regular SQL files")
                data = handle.read(MAX_SQL_BYTES - size + 1)
            size += len(data) + 3
            if size > MAX_SQL_BYTES:
                raise ToolError("combined migration evidence exceeds 256 KiB")
            parts.extend((data, b"\n;\n"))
        text = b"".join(parts).decode("utf-8")
        return MigrationDirectory(
            parse_assessment_migration(text), tuple(sorted(paths, key=lambda item: item.name))
        )
    except (OSError, UnicodeError):
        raise ToolError("cannot read migration directory as bounded UTF-8 evidence") from None
