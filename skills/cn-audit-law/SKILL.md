---
name: cn-audit-law
description: 中国国家审计法律法规查询、历史版本回溯（--asof）、局部修正台账核验、跨版本条文对比与文书防幻觉体检技能。在起草或复核审计取证单、工作底稿、审计报告、财政财务合规意见或工程招投标合规分析时使用。
---

# 国家审计法规核验技能（cn-audit-law）

## 核心原则

1. **先查原文，再落笔**：写任何“根据《X》第Y条……”前，必须先通过 MCP 工具或 CLI 核对条文原文、施行日期与局部修正状态，严禁凭记忆写条号或引文。
2. **锁定行为时点（`asof`）**：审计事项发生在过去（例如 2021 年前的建设工程或 2026-12-01 前的审计程序）时，必须传入事项发生日 `asof: "YYYY-MM-DD"`，确保适用当时有效版本。
3. **穿透局部修正台账**：部分法规（如《基本建设财务规则》第 29 条、`财建〔2004〕369号` 第 13 条）已被后续规章/通知局部修改但主库原文未同步改写，务必关注 `patch_active` 提示。
4. **未收录一律标“待核”**：对于地方规范性文件或尚未入库的部门文件，不猜条号、不自造引文，提示人工调取发文机关原件。

## 常用工作流

### 1. 起草前检索与查条
- 按主题检索：`search_statutes(query="质量保证金 比例", domain="public_investment")`
- 按文号/简称直查：`get_article(name="81号令", article_num="第二十九条")`
- 按历史时点查：`get_article(name="中华人民共和国审计法实施条例", article_num="第三十一条", asof="2025-10-01")`

### 2. 出稿前全文防幻觉体检
- 整段/全文体检：`check_document_citations(text=..., asof="YYYY-MM-DD")`
- 单条复核：`verify_citation(name=..., article_num=..., quote=..., asof=...)`
- CLI 文件体检：`cn-audit-law check 审计文书.docx --out 体检报告.md`

### 3. 法规换版与差异比对
- 查看近期生效/换版预警：`check_upcoming_changes(days=120)`
- 逐条对比新旧版本：`diff_versions(name="中华人民共和国审计法实施条例")`

### 4. 导出 Obsidian 知识卡片
- `export_obsidian_note(name="基本建设财务规则")` 或 `cn-audit-law obsidian "基本建设财务规则" --out ./vault/`
