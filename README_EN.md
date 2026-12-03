# cn-audit-law-mcp

**An authoritative Chinese National Audit Law database, zero-hallucination citation verifier, version-diff CLI, and zero-dependency MCP Server.**

[中文文档](README.md) · [Agent Skill](skills/cn-audit-law/SKILL.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

---

## Why `cn-audit-law-mcp`?

Generic Chinese law MCP servers focus on civil/criminal litigation and current statutes only. Public-sector auditing, fiscal compliance, public investment, and government procurement require capabilities that generic tools lack:

| Capability | Generic Chinese Law MCPs | **cn-audit-law-mcp** |
|---|---|---|
| **Domain Coverage** | General statutes & judicial interpretations | **933 statutes / 980 versions / 50,820 articles**, including Ministry of Finance, National Audit Office, NDRC, MOHURD regulations & Party discipline rules |
| **Historical Rollback (`--asof`)** | Current version only | **Time-travel lookup by audit event date** (e.g., 2025 events resolve to the 2010 Audit Law Implementation Regulation; >= `2026-12-01` auto-switches to the 2026 revision, and tracks upcoming `2027-01-01` statutes like the CPA Law) |
| **Partial Amendment Ledger (`patches.yaml`)** | None | **Intercepts outdated verbatim clauses** amended by later decrees (e.g., MOF Order No. 81 Art. 29 retention rate changed from 5% to 3% by Order No. 90) |
| **Doc-Number Aliases & Reverse Lookup** | Full statutory title required | Supports **60+ docno shorthands** (`81号令`, `87号令`, `724号令`, `财建〔2016〕504号`) and sliding-window reverse lookup when an article number is mis-cited |
| **Article-by-Article Diff (`diff`)** | Rare | Compares historical vs. newly promulgated revisions (e.g., 2010 vs. 2026 Audit Law Implementation Regulation: **+6 added, 57 modified, 1 unchanged**) |
| **Zero-Dependency Runtime** | Node / uv / vector DB | **100% Python 3.9+ standard library** (`sqlite3` + stdio JSON-RPC 2.0 MCP), with weekly GitHub Actions auto-sync PRs from `flk.npc.gov.cn` |

---

## Quick Start

### 1. Run with Python Standard Library (no `pip install` needed)
```bash
git clone https://github.com/auditchao-dev/cn-audit-law-mcp.git
cd cn-audit-law-mcp

PYTHONPATH=src python3 -m cn_audit_law.cli status
PYTHONPATH=src python3 -m cn_audit_law.cli qa
```

### 2. Install as a CLI & MCP Package (or run directly via `uvx`)
```bash
pip install -e .
cn-audit-law status

# Or run the MCP server directly via uvx
uvx --from git+https://github.com/auditchao-dev/cn-audit-law-mcp.git cn-audit-law-mcp
```

### 3. Configure MCP Client (Claude Desktop / Claude Code / Cursor / VS Code)
```json
{
  "mcpServers": {
    "cn-audit-law": {
      "command": "python3",
      "args": ["-m", "cn_audit_law.mcp_server"],
      "cwd": "/path/to/cn-audit-law-mcp",
      "env": {
        "PYTHONPATH": "/path/to/cn-audit-law-mcp/src"
      }
    }
  }
}
```

---

## MCP Surface (8 Tools · 4 Resources · 2 Prompts)

- **Tools**: `search_statutes`, `get_article`, `verify_citation`, `check_document_citations`, `diff_versions`, `list_audit_domains`, `check_upcoming_changes`, `export_obsidian_note`
- **Resources**: `audit-law://status`, `audit-law://domains`, `audit-law://patches`, `audit-law://upcoming`
- **Prompts**: `audit_citation_check`, `audit_regulation_brief`

---

## Disclaimer & License

All statutory texts are public-domain legislative and administrative documents under Article 5 of the PRC Copyright Law, sourced strictly from official portals (`flk.npc.gov.cn`, `gov.cn`, and central ministries). Code is licensed under [MIT](LICENSE).
