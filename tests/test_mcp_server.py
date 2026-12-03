"""End-to-end stdio JSON-RPC 2.0 tests for the MCP server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _rpc_session(messages: list[dict]) -> list[dict]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    proc = subprocess.Popen(
        [sys.executable, "-m", "cn_audit_law.mcp_server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(REPO_ROOT),
        env=env,
    )
    payload = "\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n"
    out, err = proc.communicate(payload, timeout=30)
    assert proc.returncode == 0, f"MCP server exited {proc.returncode}: {err}"
    assert err == "", f"Unexpected stderr output: {err}"
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def test_mcp_protocol_lifecycle_and_all_8_tools():
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "search_statutes", "arguments": {"query": "经济责任", "domain": "audit_core", "limit": 3}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "get_article", "arguments": {"name": "81号令", "article_num": "第二十九条"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "verify_citation", "arguments": {"name": "基本建设财务规则", "article_num": "第二十九条", "quote": "按照不超过工程价款结算总额的5%预留工程质量保证金"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "check_document_citations", "arguments": {"text": "依据《中华人民共和国审计法》第一条。"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "diff_versions", "arguments": {"name": "中华人民共和国审计法实施条例", "limit": 3}}},
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "list_audit_domains", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "check_upcoming_changes", "arguments": {"days": 120}}},
        {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "export_obsidian_note", "arguments": {"name": "必须招标的工程项目规定"}}},
        {"jsonrpc": "2.0", "id": 12, "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 13, "method": "resources/read", "params": {"uri": "audit-law://status"}},
        {"jsonrpc": "2.0", "id": 14, "method": "prompts/list"},
        {"jsonrpc": "2.0", "id": 15, "method": "prompts/get", "params": {"name": "audit_citation_check", "arguments": {"draft_text": "《中华人民共和国审计法》第一条"}}},
        {"jsonrpc": "2.0", "id": 16, "method": "unknown/method"},
        {"jsonrpc": "2.0", "id": 17, "method": "tools/call", "params": {"name": "nonexistent_tool", "arguments": {}}},
    ]

    resps = _rpc_session(msgs)
    # notifications/initialized must produce NO response -> 17 responses for 17 requests with id
    assert len(resps) == 17
    by_id = {r["id"]: r for r in resps}

    assert by_id[1]["result"]["protocolVersion"] == "2024-11-05"
    assert by_id[1]["result"]["serverInfo"]["name"] == "cn-audit-law-mcp"

    # Also verify newer MCP protocol negotiation (2025-03-26)
    proto_resps = _rpc_session([
        {"jsonrpc": "2.0", "id": 100, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
    ])
    assert proto_resps[0]["result"]["protocolVersion"] == "2025-03-26"
    assert by_id[2]["result"] == {}
    tool_names = [t["name"] for t in by_id[3]["result"]["tools"]]
    assert len(tool_names) == 8

    for tid in range(4, 12):
        r = by_id[tid]["result"]
        assert not r.get("isError"), f"Tool call id={tid} failed: {r}"
        payload = json.loads(r["content"][0]["text"])
        assert isinstance(payload, dict)

    assert json.loads(by_id[6]["result"]["content"][0]["text"])["verdict"] == "fail"
    assert json.loads(by_id[7]["result"]["content"][0]["text"])["summary"]["pass"] == 1
    assert json.loads(by_id[8]["result"]["content"][0]["text"])["comparable"] is True
    assert len(by_id[9]["result"]["content"][0]["text"]) > 20
    assert len(by_id[12]["result"]["resources"]) == 4
    assert "titles" in json.loads(by_id[13]["result"]["contents"][0]["text"])
    assert len(by_id[14]["result"]["prompts"]) == 2
    assert "messages" in by_id[15]["result"]
    assert by_id[16]["error"]["code"] == -32601
    assert by_id[17]["result"]["isError"] is True
