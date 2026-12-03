"""Path resolution utilities for cn_audit_law."""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
SRC_DIR = PACKAGE_DIR.parent
REPO_ROOT = SRC_DIR.parent if SRC_DIR.name == "src" else PACKAGE_DIR


def data_dir() -> Path:
    """Resolve the active data directory (env var -> package data -> repo data)."""
    env_dir = os.environ.get("CN_AUDIT_LAW_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    pkg_data = PACKAGE_DIR / "data"
    if pkg_data.is_dir():
        return pkg_data
    repo_data = REPO_ROOT / "data"
    if repo_data.is_dir():
        return repo_data
    return pkg_data


def db_path() -> Path:
    env_db = os.environ.get("CN_AUDIT_LAW_DB_PATH", "").strip()
    if env_db:
        return Path(env_db).expanduser().resolve()
    return data_dir() / "audit_laws.db"


def patches_path() -> Path:
    return data_dir() / "patches.yaml"


def aliases_path() -> Path:
    return data_dir() / "aliases.yaml"


def traps_path() -> Path:
    return data_dir() / "traps.yaml"


def domains_path() -> Path:
    return data_dir() / "domains.yaml"


def seed_path() -> Path:
    return data_dir() / "seed_national.txt"


def corpus_dir() -> Path:
    env_corpus = os.environ.get("CN_AUDIT_LAW_CORPUS_DIR", "").strip()
    if env_corpus:
        return Path(env_corpus).expanduser().resolve()
    return REPO_ROOT / "corpus" / "ministry_and_party"
