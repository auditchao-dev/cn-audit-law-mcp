# 贡献指南 (Contributing)

感谢关注并参与 `cn-audit-law-mcp`！为了保证法规库的高权威性与零隐私风险，请遵循以下规范：

## 1. 收录范围红线
- **仅收录国家级公开法规**：全国人大法律、国务院行政法规、国家监委监察法规、国务院各部委规章与规范性文件、中央党内法规、最高法/最高检司法解释。
- **严禁提交**：任何地方性法规、地方内部通知、个人案例、脱敏不彻底的工作文书、本地路径或账号凭证。

## 2. 如何补充部委规章 / 党内法规
1. 仅从国务院公报（`gov.cn/gongbao`）、国家法律法规数据库（`flk.npc.gov.cn`）或部委官网下载/核对原文。
2. 在 `corpus/ministry_and_party/` 下按既有 Markdown 格式新增或修订文件，务必填写准确的 `source_url`、`docno`、`gbrq`、`sxrq`。
3. 如涉及旧文件被局部修正或废止替代，请在 `src/cn_audit_law/data/patches.yaml` 同步登记修正条目与 `source_url`。
4. 运行编译与全套门禁测试：
   ```bash
   PYTHONPATH=src python3 -m cn_audit_law.cli compile-corpus
   PYTHONPATH=src python3 -m cn_audit_law.cli qa
   PYTHONPATH=src pytest -v
   ```

## 3. 提交 PR 前自检
- 确认 `cn-audit-law qa` 退出码为 `0`（0 空壳、0 噪音、0 断号、全部回归用例通过）。
- 确认 `pytest -v` 全部通过（包括隐私与卫生守卫测试）。
