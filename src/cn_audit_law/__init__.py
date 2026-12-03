"""Chinese National Audit Law verification engine, CLI, and MCP Server."""

from .engine import (
    check_text,
    check_upcoming_changes,
    diff_versions,
    export_obsidian_note,
    get_status,
    list_audit_domains,
    search_statutes,
    show_law,
    verify_item,
)
from .store import (
    compile_corpus,
    load_aliases,
    load_domains,
    load_patches,
    load_traps,
    open_db,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "check_text",
    "check_upcoming_changes",
    "compile_corpus",
    "diff_versions",
    "export_obsidian_note",
    "get_status",
    "list_audit_domains",
    "load_aliases",
    "load_domains",
    "load_patches",
    "load_traps",
    "open_db",
    "search_statutes",
    "show_law",
    "verify_item",
]
