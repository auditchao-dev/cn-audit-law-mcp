"""Command-line interface for cn-audit-law."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from .engine import (
    check_text,
    check_upcoming_changes,
    diff_versions,
    export_obsidian_note,
    get_status,
    list_audit_domains,
    render_check_markdown,
    search_statutes,
    show_law,
    verify_item,
)
from . import paths
from .qa import run_qa
from .store import (
    compile_corpus,
    load_aliases,
    load_domains,
    load_patches,
    load_traps,
    open_db,
)
from .sync import discover_central_policies, fetch_title, sync_national
from .text_utils import read_document


def _print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_show(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = show_law(con, load_patches(), load_aliases(), args.name, args.num, args.asof)
    finally:
        con.close()
    if args.json:
        _print_json(res)
        return 0 if res.get("found") and res.get("article_found", True) else 1
    if not res.get("found"):
        print("✗", res.get("error", "未找到"))
        return 1
    print(f"《{res['title']}》")
    print(f"  效力位阶：{res['level'] or '-'}    制定机关：{res['org'] or '-'}" + (f"    文号：{res['docno']}" if res["docno"] else ""))
    print(f"  公布：{res['gbrq'] or '-'}    施行：{res['sxrq'] or '-'}    当前状态：{res['status']}")
    print(f"  官方来源：{res['source_url'] or '-'}")
    if res.get("upcoming_notice"):
        print(" ", res["upcoming_notice"])
    if res.get("other_versions"):
        others = "；".join(f"{v['gbrq'] or '-'}（施行 {v['sxrq'] or '-'}）{v['status']}" for v in res["other_versions"])
        print(f"  库内另有 {len(res['other_versions'])} 个版本：{others}")
    if res.get("whole_patch"):
        wp = res["whole_patch"]
        print(f"  ⚠ 整部效力提示：{wp.get('by', '')}（{wp.get('note', '')}）")
    if args.num:
        if not res.get("article_found"):
            print(f"\n  ✗ {res.get('error')}")
            return 1
        art = res["article"]
        print(f"\n{art['num']}（{art['chapter'] or '-'}）\n{art['original_text']}")
        if art.get("patch"):
            p = art["patch"]
            print(f"\n  ⚠ 【条文修正台账】本条已于 {p.get('effective', '-')} 经{p.get('by', '')}修改：")
            print(f"    现行文义：{p.get('text', '')}")
            if p.get("note"):
                print(f"    说明：{p['note']}")
        return 0
    print(f"\n  库内条文 {res['article_count']} 条。用法：cn-audit-law show \"{res['title']}\" 第X条")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        r = verify_item(con, load_patches(), load_aliases(), load_traps(), args.name, args.num, args.quote or "", args.asof)
    finally:
        con.close()
    if args.json:
        _print_json(r)
        return 0 if r["verdict"] == "pass" else (2 if r["verdict"] == "pending" else 1)
    mark = {"pass": "✓ 通过", "warn": "! 警示", "fail": "✗ 失败", "pending": "? 待核"}[r["verdict"]]
    print(f"{mark} 《{r['title']}》{r['num']}  [{r['layer']}]")
    if r.get("reason"):
        print("  结论：" + r["reason"])
    if r.get("text"):
        print("  原文：" + r["text"].replace("\n", "\n        "))
    if r.get("candidates"):
        print("  👉 建议/错位反查：" + " ； ".join(r["candidates"]))
    if r.get("url"):
        print("  来源：" + r["url"])
    return 0 if r["verdict"] == "pass" else (2 if r["verdict"] == "pending" else 1)


def cmd_check(args: argparse.Namespace) -> int:
    if not args.text and not args.file:
        print("请提供待检文件路径或 --text 参数", file=sys.stderr)
        return 2
    content = args.text if args.text else read_document(args.file)
    label = Path(args.file).name if args.file else "文本直核"
    con = open_db(readonly=True)
    try:
        report = check_text(con, load_patches(), load_aliases(), load_traps(), content, args.asof)
    finally:
        con.close()
    s = report["summary"]
    if args.json:
        _print_json(report)
        return 0 if s["fail"] == 0 and s["pending"] == 0 else 1
    md = render_check_markdown(report, label)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"报告已写入：{args.out}")
    mark = {"pass": "✓ 通过", "warn": "! 警示", "fail": "✗ 失败", "pending": "? 待核"}
    for i, r in enumerate(report["results"], 1):
        print(f"{i:2d}. {mark[r['verdict']]} 《{r['raw_name']}》{r['num']}  [{r['layer']}]")
        print(f"    {r.get('reason', '')}")
        if r.get("candidates"):
            print(f"    建议：{' / '.join(r['candidates'])}")
    print(f"\n抽出 {s['total']} 处引用：通过 {s['pass']}／警示 {s['warn']}／失败 {s['fail']}／待核 {s['pending']}")
    return 0 if s["fail"] == 0 and s["pending"] == 0 else 1


def cmd_search(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = search_statutes(
            con,
            args.kw,
            aliases=load_aliases(),
            domains=load_domains(),
            law=args.law,
            level=args.level,
            domain=args.domain,
            include_historical=args.history,
            limit=args.limit,
        )
    finally:
        con.close()
    if args.json:
        _print_json(res)
        return 0 if res["hits"] else 1
    if not res["hits"]:
        print(res.get("note") or "无命中。")
        return 1
    for h in res["hits"]:
        flag = "" if h["status"] == "现行有效" else f"［{h['status']}］"
        print(f"\n《{h['title']}》{h['num']}{flag}  [{h['level']}] (score={h['score']}, 施行 {h['sxrq'] or '-'})")
        print("  " + h["text"].replace("\n", "\n  ")[:360])
    print(f"\n共返回 {res['returned']} 条（候选 {res['total_candidates']} 条）")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = diff_versions(con, load_aliases(), args.name, args.old, args.new, not args.include_unchanged, args.limit)
    finally:
        con.close()
    if args.json:
        _print_json(res)
        return 0 if res.get("comparable") else 1
    if not res.get("found") or not res.get("comparable"):
        print("✗", res.get("error", "无法对比"))
        return 1
    s = res["summary"]
    ov, nv = res["old_version"], res["new_version"]
    print(f"《{res['title']}》跨版本条文对比")
    print(f"  旧版：{ov['gbrq']}（施行 {ov['sxrq'] or '-'}，{ov['articles']} 条）")
    print(f"  新版：{nv['gbrq']}（施行 {nv['sxrq'] or '-'}，{nv['articles']} 条）")
    print(f"  汇总：新增 {s['added']} / 删减 {s['removed']} / 修改 {s['modified']} / 未变 {s['unchanged']}")
    for ch in res["changes"]:
        if ch["kind"] == "added":
            print(f"\n[+ 新增] {ch['num']}\n  {ch['new_text'][:220]}")
        elif ch["kind"] == "removed":
            print(f"\n[- 删减] {ch['num']}\n  {ch['old_text'][:220]}")
        elif ch["kind"] == "modified":
            print(f"\n[~ 修改] {ch['num']} (相似度 {ch['similarity']*100:.0f}%)")
            print(f"  旧：{ch['old_text'][:180]}")
            print(f"  新：{ch['new_text'][:180]}")
    return 0


def cmd_domains(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = list_audit_domains(con, load_domains(), args.domain)
    finally:
        con.close()
    if args.json:
        _print_json(res)
        return 0 if res.get("found") else 1
    if not res.get("found"):
        print("✗", res.get("error"))
        return 1
    if args.domain:
        print(f"业务域 [{res['key']}] {res['name']}（{res['name_en']}）")
        print(f"  {res['description']}\n")
        for it in res["laws"]:
            if it["in_db"]:
                dn = f"（{it['docno']}）" if it["docno"] else ""
                print(f"  ✓ 《{it['title']}》{dn} [{it['level']}] {it['status']} | {it['articles']}条")
            else:
                print(f"  - 《{it['title']}》（待补录）")
    else:
        print("国家审计八大业务域分类图谱：")
        for d in res["domains"]:
            print(f"  - {d['key']:26s} | {d['name']} ({d['in_db_laws']}/{d['configured_laws']} 部已入库)")
    return 0


def cmd_updates(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = check_upcoming_changes(con, days=args.days, past_days=args.past)
    finally:
        con.close()
    if args.json:
        _print_json(res)
        return 0
    print(f"法规换版/生效窗口巡检（基准日 {res['ref_date']}，窗口 {res['window']['from']} ~ {res['window']['to']}）：")
    if not res["items"]:
        print("  窗口期内无待生效/新施行法规。")
        return 0
    for it in res["items"]:
        print(f"  - 《{it['title']}》（{it['level']}）公布 {it['gbrq']} → 施行 {it['sxrq']} 【{it['notice']}】")
    return 0


def cmd_obsidian(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = export_obsidian_note(con, load_patches(), load_aliases(), args.name, args.asof)
    finally:
        con.close()
    if not res.get("found"):
        print("✗", res.get("error"))
        return 1
    if args.out:
        out_path = Path(args.out)
        if out_path.is_dir():
            out_path = out_path / res["filename"]
        out_path.write_text(res["markdown"], encoding="utf-8")
        print(f"✓ 已导出 Obsidian 笔记：{out_path}（{res['articles']} 条）")
    else:
        print(res["markdown"])
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        res = get_status(con, load_patches(), load_domains())
    finally:
        con.close()
    if args.json:
        _print_json(res)
        return 0
    print("国家审计法规库（cn-audit-law）状态")
    print(f"  收录规模：{res['titles']} 部 / {res['versions']} 个版本 / {res['articles']} 条（{res['size_mb']} MB）")
    for lvl in res["by_level"]:
        print(f"    - {lvl['level']:12s}：{lvl['titles']:3d} 部 / {lvl['versions']:3d} 版")
    print(f"  修正台账：{res['patches']} 部法规已登记局部修正/替代链")
    print(f"  业务域数：{res['domains']} 大审计业务域")
    print(f"  最近更新：{res['updated'] or '-'}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    con = open_db(readonly=True)
    try:
        sql = (
            "SELECT l.title,l.level,l.docno,l.gbrq,l.sxrq,l.status,COUNT(a.id) AS n "
            "FROM laws l LEFT JOIN articles a ON a.law_id=l.id "
        )
        params: list[str] = []
        if args.level:
            sql += "WHERE l.level LIKE ? "
            params.append(f"%{args.level}%")
        sql += "GROUP BY l.id ORDER BY l.level, l.title, l.gbrq DESC"
        rows = con.execute(sql, params).fetchall()
    finally:
        con.close()
    for r in rows:
        dn = f"（{r['docno']}）" if r["docno"] else ""
        print(f"{r['level'] or '-':12s} {r['title'][:34]:34s} {r['gbrq'] or '-':10s} 施行:{r['sxrq'] or '-':10s} {r['status'] or '-':6s} {r['n']:4d}条 {dn}")
    print(f"\n共 {len(rows)} 个版本")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    con = open_db()
    try:
        res = fetch_title(con, args.name, all_versions=args.all_versions, sleep=args.sleep)
    finally:
        con.close()
    _print_json(res)
    return 0 if res.get("ok") else 1


def cmd_sync(args: argparse.Namespace) -> int:
    con = open_db()
    try:
        res = sync_national(
            con,
            scope=args.scope,
            days=args.days,
            seed_file=args.seed or paths.seed_path(),
            sleep=args.sleep,
            limit=args.limit,
            dry_run=args.dry_run,
        )
    finally:
        con.close()
    if args.report_out:
        Path(args.report_out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    _print_json(res)
    return 0 if not res.get("failed") else 1


def cmd_discover_policy(args: argparse.Namespace) -> int:
    res = discover_central_policies(args.kw, limit=args.limit)
    _print_json(res)
    return 0


def cmd_compile_corpus(args: argparse.Namespace) -> int:
    con = open_db()
    try:
        cnt = compile_corpus(con, args.dir)
    finally:
        con.close()
    print(f"✓ 已编译 {cnt} 部中央部委规章与党内法规入库")
    return 0


def cmd_qa(args: argparse.Namespace) -> int:
    ok, report = run_qa()
    if args.json:
        _print_json(report)
        return 0 if ok else 1
    print(f"SQLite journal_mode={report['journal_mode']} | integrity_check={report['integrity_check']}")
    print(f"空壳={report['empty_shells']} | 噪音={report['noisy_articles']} | 断号={report['continuity_gaps']}")
    print(f"黄金回归：{report['regression_passed']}/{report['regression_total']} 通过 | 跨版对比={'通过' if report['diff_check'] else '失败'}")
    for r in report["regressions"]:
        tag = "PASS" if r["passed"] else "FAIL"
        print(f"  [{tag}] {r['label']:28s} -> got={r['got']} expect={r['expect']}")
    if report["failures"]:
        print("\n失败项：")
        for f in report["failures"]:
            print("  ✗", f)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cn-audit-law", description="中国国家审计法律法规库与引文防幻觉核验工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("show", help="查询法规原文、元数据与修正台账")
    p.add_argument("name")
    p.add_argument("num", nargs="?")
    p.add_argument("--asof")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("verify", help="单条引用核验（含修正拦截与错位反查）")
    p.add_argument("name")
    p.add_argument("num")
    p.add_argument("--quote", default="")
    p.add_argument("--asof")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("check", help="文书或文本全量法规引用体检")
    p.add_argument("file", nargs="?")
    p.add_argument("--text")
    p.add_argument("--asof")
    p.add_argument("--out")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("search", help="多关键词加权全文检索")
    p.add_argument("kw")
    p.add_argument("--law")
    p.add_argument("--level")
    p.add_argument("--domain")
    p.add_argument("--history", action="store_true")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("diff", help="同法跨版本逐条差异对比")
    p.add_argument("name")
    p.add_argument("--old")
    p.add_argument("--new")
    p.add_argument("--include-unchanged", action="store_true")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_diff)

    p = sub.add_parser("domains", help="浏览国家审计八大业务域分类图谱")
    p.add_argument("domain", nargs="?")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_domains)

    p = sub.add_parser("updates", help="巡检近期生效或即将换版法规")
    p.add_argument("--days", type=int, default=120)
    p.add_argument("--past", type=int, default=30)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_updates)

    p = sub.add_parser("obsidian", help="导出 Obsidian 风格 Markdown 法规笔记")
    p.add_argument("name")
    p.add_argument("--asof")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_obsidian)

    p = sub.add_parser("status", help="查看法规库容量与健康状态")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("list", help="列出库内法规版本清单")
    p.add_argument("--level")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("fetch", help="从国家法律法规数据库直连抓取单部法规")
    p.add_argument("name")
    p.add_argument("--all-versions", action="store_true")
    p.add_argument("--sleep", type=float, default=1.2)
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("sync", help="国家级法规增量同步（适配定时 CI 自动 PR）")
    p.add_argument("--scope", default="updates", choices=["updates", "national-laws", "national-admin", "national-judicial", "seed"])
    p.add_argument("--days", type=int, default=14)
    p.add_argument("--seed")
    p.add_argument("--sleep", type=float, default=1.2)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--report-out")
    p.set_defaults(fn=cmd_sync)

    p = sub.add_parser("discover-policy", help="检索国务院/部委公开发布政策线索（仅发现）")
    p.add_argument("kw")
    p.add_argument("--limit", type=int, default=15)
    p.set_defaults(fn=cmd_discover_policy)

    p = sub.add_parser("compile-corpus", help="将 corpus/ministry_and_party/*.md 编译入 SQLite")
    p.add_argument("--dir")
    p.set_defaults(fn=cmd_compile_corpus)

    p = sub.add_parser("qa", help="运行 6 项质量门禁与回归测试")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_qa)

    return ap


def main(argv: Optional[list[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
