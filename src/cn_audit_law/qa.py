"""Automated 6-gate QA checks for database integrity, privacy boundary, and regression."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Tuple

from .engine import diff_versions, verify_item
from .store import load_aliases, load_patches, load_traps, open_db

NOISE_WORDS = (
    "主办单位：", "网站地图", "相关文章", "相关稿件", "打印此页",
    "关闭窗口", "人民铁道网", "-->", "审计署发布审计署规章",
)

NATIONAL_LEVELS = {
    "宪法", "法律", "行政法规", "监察法规",
    "部门规章", "部门规范性文件", "党内法规", "司法解释",
}

SUBNATIONAL_ORG_MARKERS = ("省人大", "省政府", "省人民政府", "自治州", "市人大", "市政府", "县人大", "县政府")
LOCAL_PATH_MARKERS = ("/Users/", "/home/", "C:\\Users\\", "D:\\Users\\")


def run_qa(con: sqlite3.Connection | None = None) -> Tuple[bool, Dict[str, Any]]:
    close_after = con is None
    if con is None:
        con = open_db(readonly=True)
    try:
        patches = load_patches()
        aliases = load_aliases()
        traps = load_traps()
        failures: List[str] = []

        # 1. SQLite integrity & DELETE mode
        jm = con.execute("PRAGMA journal_mode").fetchone()[0]
        ic = con.execute("PRAGMA integrity_check").fetchone()[0]
        if str(jm).lower() != "delete":
            failures.append(f"journal_mode must be delete, got {jm}")
        if ic != "ok":
            failures.append(f"integrity_check failed: {ic}")

        # 2. Zero-article empty shells
        zeros = con.execute(
            "SELECT l.id, l.title, l.level FROM laws l "
            "LEFT JOIN articles a ON a.law_id=l.id GROUP BY l.id HAVING COUNT(a.id)=0"
        ).fetchall()
        if zeros:
            failures.append(f"found {len(zeros)} zero-article laws: {[z['title'] for z in zeros[:5]]}")

        # 3. Scrape footer / HTML noise scan
        dirty = []
        for r in con.execute("SELECT l.title, a.num, a.text FROM articles a JOIN laws l ON l.id=a.law_id"):
            txt = r["text"] or ""
            for kw in NOISE_WORDS:
                if kw in txt:
                    dirty.append((r["title"], r["num"], kw))
                    break
        if dirty:
            failures.append(f"found {len(dirty)} noisy articles: {dirty[:5]}")

        # 4. Article number continuity on official-* ministry/party regulations
        gaps = []
        for lid, title in con.execute("SELECT id, title FROM laws WHERE bbbs LIKE 'official-%'"):
            nums = sorted({
                r[0] for r in con.execute(
                    "SELECT num_int FROM articles WHERE law_id=? AND num_int IS NOT NULL",
                    (lid,),
                )
            })
            if len(nums) >= 5:
                mx = max(nums)
                miss = sorted(set(range(1, mx + 1)) - set(nums))
                if miss:
                    gaps.append((title, mx, miss))
        if gaps:
            failures.append(f"found {len(gaps)} official regulations with missing article numbers: {gaps[:3]}")

        # 5. Pure-national & zero-local-path hygiene check
        bad_levels = con.execute(
            f"SELECT title, level FROM laws WHERE level NOT IN ({','.join('?' * len(NATIONAL_LEVELS))})",
            tuple(NATIONAL_LEVELS),
        ).fetchall()
        if bad_levels:
            failures.append(f"non-national levels found: {[(r['title'], r['level']) for r in bad_levels[:5]]}")

        bad_docx = con.execute("SELECT COUNT(*) FROM laws WHERE docx_path IS NOT NULL AND docx_path != ''").fetchone()[0]
        if bad_docx:
            failures.append(f"{bad_docx} rows contain non-empty docx_path")

        bad_urls = con.execute("SELECT COUNT(*) FROM laws WHERE detail_url IS NULL OR detail_url NOT LIKE 'http%'").fetchone()[0]
        if bad_urls:
            failures.append(f"{bad_urls} rows have non-HTTP detail_url")

        subnat_orgs = []
        for r in con.execute("SELECT title, org FROM laws WHERE org IS NOT NULL"):
            if any(m in r["org"] for m in SUBNATIONAL_ORG_MARKERS):
                subnat_orgs.append((r["title"], r["org"]))
        if subnat_orgs:
            failures.append(f"sub-national issuing organs found: {subnat_orgs[:5]}")

        path_leaks = 0
        for r in con.execute("SELECT detail_url, org, title FROM laws"):
            s = f"{r['detail_url'] or ''} {r['org'] or ''} {r['title'] or ''}"
            if any(m in s for m in LOCAL_PATH_MARKERS):
                path_leaks += 1
        if path_leaks:
            failures.append(f"found {path_leaks} local path leaks in laws table")

        # 6. 14+ Golden regression tests
        cases = [
            ("81号令35条错位反查", "基本建设财务规则", "第三十五条", "建设单位应当严格按照合同约定和工程价款结算程序支付工程款", None, "fail"),
            ("81号令29条旧5%拦截", "基本建设财务规则", "第二十九条", "按照不超过工程价款结算总额的5%预留工程质量保证金", None, "fail"),
            ("81号令29条新3%通过", "基本建设财务规则", "第二十九条", "按照不超过工程价款结算总额的3%预留工程质量保证金", None, "pass"),
            ("724号令27条错位反查", "保障农民工工资支付条例", "第二十七条", "施工总承包单位应当开设农民工工资专用账户", None, "fail"),
            ("724号令29条节引通过", "保障农民工工资支付条例", "第二十九条", "建设单位应当按照合同约定及时拨付工程款，并将人工费用及时足额拨付至农民工工资专用账户", None, "pass"),
            ("138号文第7条通过", "建设工程质量保证金管理办法", "第七条", "发包人应按照合同约定方式预留保证金，保证金总预留比例不得高于工程价款结算总额的3%", None, "pass"),
            ("错法名招投标实施条例拦截", "中华人民共和国招投标实施条例", "第六条", "", None, "fail"),
            ("已废止廉洁从政若干准则拦截", "中国共产党党员领导干部廉洁从政若干准则", "第七条", "", None, "fail"),
            ("审计法实施条例2026-12-01自动翻版", "中华人民共和国审计法实施条例", "第三十三条", "被审计单位负责人应当对本单位提供资料的及时性、真实性和完整性负责", "2026-12-01", "pass"),
            ("审计法实施条例2025-10-01历史回溯2010版", "中华人民共和国审计法实施条例", "第三十一条", "审计法第三十四条所称违反国家规定取得的资产", "2025-10-01", "pass"),
            ("经责审计规定第52条现行通过", "经济责任审计规定", "第五十二条", "本规定自2019年7月7日起施行", None, "pass"),
            ("纪律处分条例2023版第158条通过", "中国共产党纪律处分条例", "第一百五十八条", "本条例自2024年1月1日起施行", None, "pass"),
            ("2025厉行节约条例第63条通过", "党政机关厉行节约反对浪费条例", "第六十三条", "本条例自发布之日起施行", None, "pass"),
            ("行政单位财务规则113号令第66条通过", "113号令", "第六十六条", "本规则自2023年3月1日起施行", None, "pass"),
        ]

        regression_results = []
        reg_passed = 0
        for label, name, num, quote, asof, expect in cases:
            res = verify_item(con, patches, aliases, traps, name, num, quote, asof)
            ok = res["verdict"] == expect
            reg_passed += int(ok)
            regression_results.append({
                "label": label,
                "passed": ok,
                "got": res["verdict"],
                "expect": expect,
                "reason": res.get("reason", ""),
            })
            if not ok:
                failures.append(f"regression failed: {label} (got={res['verdict']}, expect={expect})")

        diff_res = diff_versions(con, aliases, "中华人民共和国审计法实施条例")
        diff_ok = bool(diff_res.get("comparable") and diff_res["summary"]["modified"] > 0)
        if not diff_ok:
            failures.append("diff_versions failed on 中华人民共和国审计法实施条例")

        report = {
            "passed": len(failures) == 0,
            "journal_mode": jm,
            "integrity_check": ic,
            "empty_shells": len(zeros),
            "noisy_articles": len(dirty),
            "continuity_gaps": len(gaps),
            "regression_passed": reg_passed,
            "regression_total": len(cases),
            "diff_check": diff_ok,
            "failures": failures,
            "regressions": regression_results,
        }
        return len(failures) == 0, report
    finally:
        if close_after:
            con.close()
