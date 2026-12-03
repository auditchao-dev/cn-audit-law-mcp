"""Generic repository hygiene, pure-national scope, and secret/path-leak guard tests."""

from __future__ import annotations

import re
from pathlib import Path

from cn_audit_law.qa import NATIONAL_LEVELS, SUBNATIONAL_ORG_MARKERS
from cn_audit_law.store import open_db

REPO_ROOT = Path(__file__).resolve().parent.parent

PATH_LEAK_RE = re.compile(r"(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|[A-Z]:\\\\Users\\\\[A-Za-z0-9._-]+)")
SECRET_LEAK_RE = re.compile(r"(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,})")

SCAN_EXTS = {".py", ".md", ".yaml", ".yml", ".toml", ".txt", ".json"}


def test_no_local_paths_or_secrets_in_text_files():
    for file_path in REPO_ROOT.rglob("*"):
        if not file_path.is_file():
            continue
        if any(part in {".git", "__pycache__", ".pytest_cache"} for part in file_path.parts):
            continue
        if file_path.suffix.lower() not in SCAN_EXTS:
            continue
        # Exclude this guard file's regex literal definition itself
        if file_path.name == "test_privacy_guard.py":
            continue
        content = file_path.read_text(encoding="utf-8", errors="ignore")
        assert not PATH_LEAK_RE.search(content), f"Local path leak in {file_path}"
        assert not SECRET_LEAK_RE.search(content), f"Secret token leak in {file_path}"


def test_database_strictly_national_and_clean():
    con = open_db(readonly=True)
    try:
        levels = {r[0] for r in con.execute("SELECT DISTINCT level FROM laws").fetchall()}
        assert levels.issubset(NATIONAL_LEVELS), f"Unexpected levels: {levels - NATIONAL_LEVELS}"

        bad_docx = con.execute("SELECT COUNT(*) FROM laws WHERE docx_path IS NOT NULL AND docx_path != ''").fetchone()[0]
        assert bad_docx == 0

        bad_url = con.execute("SELECT COUNT(*) FROM laws WHERE detail_url IS NULL OR detail_url NOT LIKE 'http%'").fetchone()[0]
        assert bad_url == 0

        for r in con.execute("SELECT title, org, detail_url FROM laws"):
            org = r["org"] or ""
            assert not any(m in org for m in SUBNATIONAL_ORG_MARKERS), f"Sub-national org {org} in {r['title']}"
            assert not PATH_LEAK_RE.search(r["detail_url"] or ""), f"Path leak in detail_url: {r['detail_url']}"
    finally:
        con.close()
