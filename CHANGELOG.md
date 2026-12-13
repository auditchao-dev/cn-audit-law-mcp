# Changelog

## [0.1.1] - 2026-12-13

### Added
- 新增《跨境赌博防治条例》入库。
- 新增独立 `NOTICE` 文件承载法规正文无著作权声明。

### Changed
- `LICENSE` 精简为纯标准 MIT 协议以便 GitHub/SPDX 准确识别。
- CI 矩阵覆盖 Python 3.10–3.13、Actions 升级至 Node 24、每周法规巡检窗口扩至 45 天。

### Fixed
- 修复 Python 3.9–3.11 下 f-string 内反斜杠语法兼容性问题。

## [0.1.0] - 2026-11-28

### Added
- Pure-national SQLite database (`src/cn_audit_law/data/audit_laws.db`, 933 statutes / 980 versions / 50,820 articles, `journal_mode=DELETE`).
- Curated Markdown corpus for 32 central ministry regulations, normative documents, and Party discipline regulations (`corpus/ministry_and_party/`).
- Partial amendment & supersession ledger (`src/cn_audit_law/data/patches.yaml`), 60+ docno aliases (`src/cn_audit_law/data/aliases.yaml`), wrong-name traps (`src/cn_audit_law/data/traps.yaml`), and 8-domain National Audit Taxonomy (`src/cn_audit_law/data/domains.yaml`).
- Zero-dependency Python 3.9+ core engine (`show`, `verify`, `check`, `search`, `diff`, `domains`, `updates`, `obsidian`, `sync`, `compile-corpus`, `qa`).
- Pure-stdlib stdio JSON-RPC 2.0 MCP Server exposing 8 tools, 4 resources, and 2 prompts.
- Portable Agent Skill (`skills/cn-audit-law/SKILL.md`), GitHub Actions CI, and weekly automated sync workflow.
