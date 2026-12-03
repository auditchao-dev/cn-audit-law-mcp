# Changelog

## [0.1.0] - 2026-11-28

### Added
- Pure-national SQLite database (`src/cn_audit_law/data/audit_laws.db`, 933 statutes / 980 versions / 50,820 articles, `journal_mode=DELETE`).
- Curated Markdown corpus for 32 central ministry regulations, normative documents, and Party discipline regulations (`corpus/ministry_and_party/`).
- Partial amendment & supersession ledger (`src/cn_audit_law/data/patches.yaml`), 60+ docno aliases (`src/cn_audit_law/data/aliases.yaml`), wrong-name traps (`src/cn_audit_law/data/traps.yaml`), and 8-domain National Audit Taxonomy (`src/cn_audit_law/data/domains.yaml`).
- Zero-dependency Python 3.9+ core engine (`show`, `verify`, `check`, `search`, `diff`, `domains`, `updates`, `obsidian`, `sync`, `compile-corpus`, `qa`).
- Pure-stdlib stdio JSON-RPC 2.0 MCP Server exposing 8 tools, 4 resources, and 2 prompts.
- Portable Agent Skill (`skills/cn-audit-law/SKILL.md`), GitHub Actions CI, and weekly automated sync workflow.
