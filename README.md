# cn-audit-law-mcp

**面向国家审计、财政合规、政府投资与招投标实务的权威法规库、防幻觉引用核验引擎 & 零依赖 MCP Server。**

[English Documentation](README_EN.md) · [Agent Skill](skills/cn-audit-law/SKILL.md) · [贡献指南](CONTRIBUTING.md) · [更新日志](CHANGELOG.md)

---

## 为什么做这个项目？

现有的开源中国法律 MCP（偏律师与民商事诉讼）解决不了国家审计与财税合规中的 **5 个致命痛点**：

| 维度 | 通用中国法律 MCP | **cn-audit-law-mcp** |
|---|---|---|
| **数据源覆盖** | 偏法律、司法解释 | **933 部 / 980 个版本 / 50,820 条**：宪法/法律/行政法规/监察法规 + **审计署、财政部、发改委、住建部规章与党内法规** |
| **历史时点回溯 (`--asof`)** | 仅查现行版 | **按审计事项发生日自动切回当时有效版本**（如 2025 年事项自动匹配 2010 版《审计法实施条例》，2026-12-01 起自动切换 2026 新版） |
| **局部修正链拦截 (`patches.yaml`)** | 无，极易误引已被修订但正文未改的旧条文 | **精准拦截过时引文**：如财政部 81 号令第 29 条质量保证金由 5% 经 90 号令改为 3%、`财建〔2004〕369号` 第 13 条被 `财建〔2022〕183号` 提高至 80% |
| **文号直查与错条反查** | 仅支持完整法名 | 支持 `81号令`、`87号令`、`724号令`、`财建〔2016〕504号` 等 **60+ 高频文号直查**；引错条号时自动滑窗反查真实出处 |
| **跨版本逐条对比 (`diff`)** | 少数支持 | 内置逐条 Diff（例如一键对比 2010 vs 2026《审计法实施条例》：**新增 6 条 / 修改 57 条 / 未变 1 条**） |
| **运行依赖与更新** | 通常需 Node/uv/向量库 | **100% Python 标准库零第三方依赖**（`sqlite3` + 原生 stdio JSON-RPC 2.0 MCP）；支持 GitHub Actions 每周自动巡检 `flk.npc.gov.cn` 并提 PR |

---

## 核心数据规模（纯国家级，零地方隐私边界）

- **总规模**：`933` 部法规 / `980` 个历史与现行版本 / `50,820` 条正文（单文件 SQLite `22.47 MB`，`journal_mode=DELETE` 防云同步损坏）
- **分类分布**：行政法规 601 部（613 版）、法律 290 部（324 版）、部门规章 15 部、部门规范性文件 13 部、宪法 7 部、党内法规 4 部、监察法规 2 部（3 版）、司法解释 1 部
- **国家审计八大业务域（`src/cn_audit_law/data/domains.yaml`）**：
  1. `audit_core` — 审计制度与执业规范（6/6 已入库）
  2. `fiscal_budget` — 财政预算与财务会计（11/11 已入库）
  3. `public_investment` — 政府投资与工程建设（14/14 已入库）
  4. `procurement_bidding` — 招标投标与政府采购（16/16 已入库）
  5. `state_assets_finance` — 国有资产、企业治理与金融（8/8 已入库）
  6. `livelihood_rural` — 民生保障、农民工权益与自然资源（14/14 已入库）
  7. `discipline_accountability` — 纪检监察、政务处分与责任追究（9/9 已入库）
  8. `admin_civil_procedure` — 行政程序与民事基础（9/9 已入库）

---

## 实战演示

### 1. 拦住“局部修改未改正文”的隐形大坑
```bash
cn-audit-law verify "基本建设财务规则" 第二十九条 \
  --quote "按照不超过工程价款结算总额的5%预留工程质量保证金"
# ✗ 失败 《基本建设财务规则》第二十九条 [官方主库+修正台账]
#   结论：引的是修正前过时原文！本条已于 2018-01-01 经财政部令第90号第五条修改（81号令原文为5%，90号令改为3%）
```

### 2. 2026《审计法实施条例》（已于 2026-12-01 施行）跨版本 Diff 与 `--asof` 历史回溯
```bash
# 查看 2010 版 vs 2026-12-01 新版条文变化
cn-audit-law diff "中华人民共和国审计法实施条例" --limit 5
# 旧版：2010-02-11（58 条） -> 新版：2026-09-19（施行 2026-12-01，64 条）
# 汇总：新增 6 / 删减 0 / 修改 57 / 未变 1

# 回溯 2025 年发生的审计事项（自动锁定 2010 版）
cn-audit-law show "中华人民共和国审计法实施条例" 第三十一条 --asof 2025-10-01

# 巡检即将生效法规（如 2027-01-01 施行的《中华人民共和国注册会计师法》等）
cn-audit-law updates --days 120
```

### 3. 审计文书出稿前一键全文体检
```bash
cn-audit-law check 审计工作底稿.docx --out 法规体检报告.md
```

---

## 快速安装与 MCP 接入

### 方式一：本地零依赖直接运行（Python ≥ 3.9，无需 `pip install`）
```bash
git clone https://github.com/auditchao-dev/cn-audit-law-mcp.git
cd cn-audit-law-mcp

# 直接运行 CLI
PYTHONPATH=src python3 -m cn_audit_law.cli status
PYTHONPATH=src python3 -m cn_audit_law.cli qa
```

### 方式二：安装为命令行工具（或 `uvx` 零克隆直跑）
```bash
pip install -e .
cn-audit-law status

# 或使用 uvx 直接从 GitHub 启动 MCP Server
uvx --from git+https://github.com/auditchao-dev/cn-audit-law-mcp.git cn-audit-law-mcp
```

### 接入 Claude Desktop / Claude Code / Cursor / VS Code

在你的 MCP 客户端配置文件（如 `claude_desktop_config.json` 或 `.cursor/mcp.json`）中添加：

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

若已通过 `pip install -e .` 安装，可直接简化为：
```json
{
  "mcpServers": {
    "cn-audit-law": {
      "command": "cn-audit-law-mcp"
    }
  }
}
```

---

## MCP 能力清单（8 Tools · 4 Resources · 2 Prompts）

| 工具名 | 用途说明 |
|---|---|
| `search_statutes` | 多关键词加权检索，支持按 `domain`（业务域）、`level`（效力位阶）、`law`（指定法规/文号）过滤 |
| `get_article` | 查询指定条文原文、效力状态、局部修正台账，支持 `--asof` 按历史日期回溯 |
| `verify_citation` | 单条引用核验（逐字/节引比对 + 局部修正拦截 + 错法名陷阱 + 条号错位滑窗反查） |
| `check_document_citations` | 自动抽取整段文本中的所有《法规》第X条引用并批量核验 |
| `diff_versions` | 同法跨版本逐条对比（新增/删减/修改/相似度） |
| `list_audit_domains` | 浏览国家审计八大业务域及各域收录法规清单 |
| `check_upcoming_changes` | 巡检未来 120 天即将施行或近期新施行的法规（换版预警） |
| `export_obsidian_note` | 导出带 YAML Frontmatter 与修正 Callout 的 Obsidian 风格 Markdown 笔记 |

**Resources**：`audit-law://status` · `audit-law://domains` · `audit-law://patches` · `audit-law://upcoming`  
**Prompts**：`audit_citation_check` · `audit_regulation_brief`

---

## 自动保鲜与持续更新架构

```mermaid
flowchart LR
  A["flk.npc.gov.cn 官方接口"] -->|"每周定时 / 手动触发"| B["cn-audit-law sync --scope updates"]
  C["corpus/ministry_and_party/*.md<br/>部委规章 & 党内法规"] -->|"PR 贡献 / 校对"| D["cn-audit-law compile-corpus"]
  B --> E["src/cn_audit_law/data/audit_laws.db"]
  D --> E
  E --> F["cn-audit-law qa & pytest"]
  F -->|"全绿通过"| G["自动生成更新 PR"]
```

- 国家法律、行政法规、监察法规、司法解释：通过 `cn-audit-law sync --scope updates` 每周自动从 `flk.npc.gov.cn` 官方接口增量拉取 `.docx` 原件并内存解析入库。
- 中央部委规章、财政规范性文件与党内法规：以人类可读的 Markdown 维护在 [`corpus/ministry_and_party/`](corpus/ministry_and_party/)，配合 [`src/cn_audit_law/data/patches.yaml`](src/cn_audit_law/data/patches.yaml) 记录局部修改与替代链，执行 `cn-audit-law compile-corpus` 一键编译入库。

---

## 合规与免责声明

1. **数据源权威性与版权说明**：依据《中华人民共和国著作权法》第五条，立法、行政、司法性质的法律法规及官方译本不适用著作权保护。本库所含全部法规文本均采集自全国人大国家法律法规数据库（`flk.npc.gov.cn`）、中国政府网（`gov.cn`）及各部委官网公开页面。
2. **仅收录国家级公开法规**：本开源仓库严格限定为国家级公开法规与通用规则，不包含任何地方内部文件、个案事实或个人信息。
3. **实务使用提示**：正式出具审计文书或法律意见前，请以发文机关最新官方公报原件为准。

## License

代码与工程脚本采用 [MIT License](LICENSE)。
