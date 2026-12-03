"""Pure-stdlib stdio JSON-RPC 2.0 MCP Server for cn-audit-law."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List

from . import __version__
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
    load_aliases,
    load_domains,
    load_patches,
    load_traps,
    open_db,
)

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_statutes",
        "description": "Search Chinese national audit, fiscal, procurement, investment, and accountability statutes by keywords, domain, or authority level.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keywords (space-separated for multi-term matching)."},
                "law": {"type": "string", "description": "Optional statute title or docno alias (e.g. '81号令', '中华人民共和国审计法')."},
                "level": {"type": "string", "description": "Optional authority level filter (e.g. '法律', '行政法规', '部门规章', '党内法规')."},
                "domain": {"type": "string", "description": "Optional audit domain key from list_audit_domains (e.g. 'public_investment')."},
                "include_historical": {"type": "boolean", "description": "Include abolished/modified historical versions (default false)."},
                "limit": {"type": "integer", "description": "Maximum results to return (default 10).", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_article",
        "description": "Retrieve exact official statute metadata, effective text (including patches.yaml amendments), and historical version info by --asof date.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Official statute title or docno alias (e.g. '81号令', '审计法实施条例')."},
                "article_num": {"type": "string", "description": "Optional article number (e.g. '第二十九条', '29'). Omit for statute overview."},
                "asof": {"type": "string", "description": "Optional audit event date (YYYY-MM-DD) for historical version rollback."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "verify_citation",
        "description": "Verify a single statute citation against official text, partial amendment ledger (patches.yaml), abolished traps, and reverse-locate misnumbered quotes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Statute title or alias."},
                "article_num": {"type": "string", "description": "Cited article number (e.g. '第二十九条').", "default": ""},
                "quote": {"type": "string", "description": "Optional quoted text from the draft to verify verbatim or by ellipsis.", "default": ""},
                "asof": {"type": "string", "description": "Optional audit event date (YYYY-MM-DD)."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "check_document_citations",
        "description": "Extract and verify all statute citations across an entire Chinese audit draft, working paper, or report text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Full text to scan for 《...》 citations and article numbers."},
                "asof": {"type": "string", "description": "Optional audit event date (YYYY-MM-DD)."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "diff_versions",
        "description": "Compare two versions of the same statute article-by-article (e.g., 2010 vs 2026 审计法实施条例).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Statute title or alias."},
                "old_version": {"type": "string", "description": "Optional old version date/year (e.g. '2010' or '2025-10-01')."},
                "new_version": {"type": "string", "description": "Optional new version date/year (e.g. '2026' or '2026-12-01')."},
                "only_changed": {"type": "boolean", "description": "Return only added/removed/modified articles (default true).", "default": True},
                "limit": {"type": "integer", "description": "Maximum changed articles to return (default 40).", "default": 40},
            },
            "required": ["name"],
        },
    },
    {
        "name": "list_audit_domains",
        "description": "Browse the 8 National Audit Domains taxonomy and inspect covered statutes in a specific domain.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain_key": {"type": "string", "description": "Optional domain key (e.g. 'audit_core', 'public_investment'). Omit to list all domains."},
            },
        },
    },
    {
        "name": "check_upcoming_changes",
        "description": "List national statutes taking effect soon or recently effective within a configurable day window.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Lookahead days (default 120).", "default": 120},
                "past_days": {"type": "integer", "description": "Lookback days (default 30).", "default": 30},
            },
        },
    },
    {
        "name": "export_obsidian_note",
        "description": "Render a clean Obsidian-ready Markdown note for a statute with YAML frontmatter and amendment callouts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Statute title or alias."},
                "asof": {"type": "string", "description": "Optional date (YYYY-MM-DD)."},
            },
            "required": ["name"],
        },
    },
]

RESOURCES: List[Dict[str, Any]] = [
    {"uri": "audit-law://status", "name": "Database Status", "description": "Current counts of national statutes, versions, articles, and patches.", "mimeType": "application/json"},
    {"uri": "audit-law://domains", "name": "Audit Domains Taxonomy", "description": "8 national audit legal domains and coverage summary.", "mimeType": "application/json"},
    {"uri": "audit-law://patches", "name": "Partial Amendment Ledger", "description": "Official partial amendments and supersession ledger (patches.yaml).", "mimeType": "application/json"},
    {"uri": "audit-law://upcoming", "name": "Upcoming Effective Statutes", "description": "Recently effective and upcoming national statutes within 120 days.", "mimeType": "application/json"},
]

PROMPTS: List[Dict[str, Any]] = [
    {
        "name": "audit_citation_check",
        "description": "Zero-hallucination audit legal citation review workflow.",
        "arguments": [
            {"name": "draft_text", "description": "Audit working paper or report text to verify.", "required": True},
            {"name": "event_date", "description": "Audit matter occurrence date (YYYY-MM-DD).", "required": False},
        ],
    },
    {
        "name": "audit_regulation_brief",
        "description": "Compare historical vs current regulatory requirements for an audit topic.",
        "arguments": [
            {"name": "topic", "description": "Audit topic (e.g. '工程质量保证金比例', '经济责任审计资料真实性').", "required": True},
        ],
    },
]


def _handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    con = open_db(readonly=True)
    try:
        patches = load_patches()
        aliases = load_aliases()
        traps = load_traps()
        domains = load_domains()

        if name == "search_statutes":
            res = search_statutes(
                con,
                args["query"],
                aliases=aliases,
                domains=domains,
                law=args.get("law"),
                level=args.get("level"),
                domain=args.get("domain"),
                include_historical=bool(args.get("include_historical", False)),
                limit=int(args.get("limit", 10)),
            )
        elif name == "get_article":
            res = show_law(con, patches, aliases, args["name"], args.get("article_num"), args.get("asof"))
        elif name == "verify_citation":
            res = verify_item(
                con, patches, aliases, traps,
                args["name"], args.get("article_num", ""), args.get("quote", ""), args.get("asof"),
            )
        elif name == "check_document_citations":
            res = check_text(con, patches, aliases, traps, args["text"], args.get("asof"))
        elif name == "diff_versions":
            res = diff_versions(
                con, aliases, args["name"],
                args.get("old_version"), args.get("new_version"),
                bool(args.get("only_changed", True)), int(args.get("limit", 40)),
            )
        elif name == "list_audit_domains":
            res = list_audit_domains(con, domains, args.get("domain_key"))
        elif name == "check_upcoming_changes":
            res = check_upcoming_changes(con, int(args.get("days", 120)), int(args.get("past_days", 30)))
        elif name == "export_obsidian_note":
            res = export_obsidian_note(con, patches, aliases, args["name"], args.get("asof"))
        else:
            return {"isError": True, "content": [{"type": "text", "text": f"Unknown tool: {name}"}]}

        return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]}
    except Exception as exc:
        return {"isError": True, "content": [{"type": "text", "text": f"Tool execution error: {exc}"}]}
    finally:
        con.close()


def _handle_resource_read(uri: str) -> Dict[str, Any]:
    con = open_db(readonly=True)
    try:
        patches = load_patches()
        domains = load_domains()
        if uri == "audit-law://status":
            data: Any = get_status(con, patches, domains)
        elif uri == "audit-law://domains":
            data = list_audit_domains(con, domains)
        elif uri == "audit-law://patches":
            data = patches
        elif uri == "audit-law://upcoming":
            data = check_upcoming_changes(con)
        else:
            raise ValueError(f"Unknown resource URI: {uri}")
        return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data, ensure_ascii=False, indent=2)}]}
    finally:
        con.close()


def _handle_prompt_get(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "audit_citation_check":
        draft = args.get("draft_text", "")
        event_date = args.get("event_date", "")
        date_hint = f"Use asof='{event_date}' for historical validity." if event_date else "Use current effective regulations."
        msg = (
            "Please verify all legal citations in the following audit draft strictly against official texts. "
            f"Call `check_document_citations` first ({date_hint}), then inspect any failed or pending items with "
            "`verify_citation` and `get_article`. Never rely on memory.\n\n"
            f"Draft:\n{draft}"
        )
        return {
            "description": "Audit legal citation check prompt",
            "messages": [{"role": "user", "content": {"type": "text", "text": msg}}],
        }
    if name == "audit_regulation_brief":
        topic = args.get("topic", "")
        msg = (
            f"Search national audit regulations for topic '{topic}' via `search_statutes`, inspect any amendment patches "
            "via `get_article`, and check if any relevant law has cross-version changes using `diff_versions`."
        )
        return {
            "description": "Audit regulation brief prompt",
            "messages": [{"role": "user", "content": {"type": "text", "text": msg}}],
        }
    raise ValueError(f"Unknown prompt: {name}")


def handle_request(req: Dict[str, Any]) -> Dict[str, Any] | None:
    """Process one JSON-RPC 2.0 message; return None for notifications."""
    method = req.get("method", "")
    req_id = req.get("id")
    params = req.get("params") or {}

    if req_id is None and method.startswith("notifications/"):
        return None

    def ok(result: Any) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def err(code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    try:
        if method == "initialize":
            req_proto = params.get("protocolVersion")
            proto = req_proto if req_proto in {"2024-11-05", "2025-03-26", "2025-06-18"} else "2024-11-05"
            return ok({
                "protocolVersion": proto,
                "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                "serverInfo": {"name": "cn-audit-law-mcp", "version": __version__},
            })
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": TOOLS})
        if method == "tools/call":
            t_name = params.get("name", "")
            t_args = params.get("arguments") or {}
            if not isinstance(t_args, dict):
                return ok({"isError": True, "content": [{"type": "text", "text": "arguments must be an object"}]})
            return ok(_handle_tool_call(t_name, t_args))
        if method == "resources/list":
            return ok({"resources": RESOURCES})
        if method == "resources/read":
            return ok(_handle_resource_read(params.get("uri", "")))
        if method == "prompts/list":
            return ok({"prompts": PROMPTS})
        if method == "prompts/get":
            return ok(_handle_prompt_get(params.get("name", ""), params.get("arguments") or {}))
        return err(-32601, f"Method not found: {method}")
    except Exception as exc:
        return err(-32603, str(exc))


def main() -> int:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
