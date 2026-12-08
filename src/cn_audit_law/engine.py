"""Core query, verification, diffing, domain taxonomy, and Obsidian export engine."""

from __future__ import annotations

import difflib
import os
import re
import sqlite3
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from . import paths
from .store import get_patch
from .text_utils import (
    GENERIC_NAMES,
    cn2int,
    extract_citations,
    norm_name,
    norm_text,
    quote_matches,
)

SXX_MAP = {1: "已废止", 2: "已修改", 3: "现行有效", 4: "尚未生效"}
SXX_ABOLISHED = 1
SXX_MODIFIED = 2
SXX_VALID = 3
SXX_PENDING = 4

LEVEL_WEIGHTS = {
    "宪法": 6.0,
    "法律": 5.0,
    "行政法规": 4.5,
    "监察法规": 4.2,
    "党内法规": 4.0,
    "部门规章": 3.8,
    "部门规范性文件": 3.5,
    "司法解释": 3.2,
    "法规性决定": 2.0,
    "修改、废止的决定": 1.0,
}


def effective_date_of(law: sqlite3.Row) -> str:
    return (law["sxrq"] or law["gbrq"] or "").strip()


def compute_dynamic_status(
    law: sqlite3.Row,
    all_versions: List[sqlite3.Row],
    check_date: Optional[str] = None,
) -> Tuple[int, str, Optional[Tuple[str, sqlite3.Row]]]:
    """Compute effective status dynamically against today or --asof date."""
    ref = check_date or date.today().isoformat()
    raw_sxx = law["sxx"]
    raw_status = law["status"] or SXX_MAP.get(raw_sxx, "")
    if raw_sxx == SXX_ABOLISHED or "废止" in raw_status:
        return SXX_ABOLISHED, "已废止", None

    upcoming: Optional[Tuple[str, sqlite3.Row]] = None
    for v in all_versions:
        if v["id"] == law["id"]:
            continue
        vsx = (v["sxrq"] or "").strip()
        if vsx and vsx > ref and v["sxx"] != SXX_ABOLISHED:
            if upcoming is None or vsx < upcoming[0]:
                upcoming = (vsx, v)

    lsx = (law["sxrq"] or "").strip()
    if raw_sxx == SXX_PENDING:
        if lsx and lsx <= ref:
            return SXX_VALID, "现行有效（已自动到期生效）", upcoming
        return SXX_PENDING, "尚未生效", upcoming

    my_dt = effective_date_of(law)
    for v in all_versions:
        if v["id"] == law["id"] or v["sxx"] == SXX_ABOLISHED:
            continue
        vdt = effective_date_of(v)
        if vdt and vdt <= ref and vdt > my_dt:
            return SXX_MODIFIED, "已修改（已被新版替代）", upcoming

    return raw_sxx, raw_status, upcoming


def upcoming_notice(
    upcoming: Optional[Tuple[str, sqlite3.Row]],
    check_date: Optional[str] = None,
) -> str:
    if not upcoming:
        return ""
    vsx, v = upcoming
    ref = date.fromisoformat((check_date or date.today().isoformat())[:10])
    try:
        dt = date.fromisoformat(vsx[:10])
        days = (dt - ref).days
        if 0 < days <= 90:
            return f"换版倒计时：新版本（公布 {v['gbrq']}）将于 {vsx} 施行（距今 {days} 天），届时条号与表述将切换"
    except Exception:
        pass
    return ""


def pick_version(rows: List[sqlite3.Row], asof: Optional[str] = None) -> Optional[sqlite3.Row]:
    if not rows:
        return None
    ref = asof or date.today().isoformat()
    if asof:
        elig = [r for r in rows if effective_date_of(r) and effective_date_of(r) <= ref]
        if elig:
            return sorted(elig, key=effective_date_of)[-1]
        return sorted(rows, key=effective_date_of)[0]

    valid_list = []
    for r in rows:
        sxx, _, _ = compute_dynamic_status(r, rows, ref)
        if sxx == SXX_VALID:
            valid_list.append(r)
    if valid_list:
        return sorted(valid_list, key=effective_date_of)[-1]
    for r in rows:
        if r["sxx"] == SXX_PENDING:
            return r
    return sorted(rows, key=effective_date_of)[-1]


def resolve_alias(con: sqlite3.Connection, aliases: Dict[str, str], name: str) -> str:
    raw = (name or "").strip().strip("《》")
    if raw in aliases:
        return aliases[raw]
    n = norm_name(raw)
    for k, v in aliases.items():
        if norm_name(k) == n:
            return v
    row = con.execute("SELECT title FROM laws WHERE docno=? ORDER BY gbrq DESC LIMIT 1", (raw,)).fetchone()
    if row:
        return row["title"]
    return raw


def find_laws(con: sqlite3.Connection, aliases: Dict[str, str], name: str) -> List[sqlite3.Row]:
    real = resolve_alias(con, aliases, name)
    n = norm_name(real)
    rows = con.execute(
        "SELECT * FROM laws WHERE title_norm=? ORDER BY "
        "CASE sxx WHEN 3 THEN 0 WHEN 4 THEN 1 WHEN 2 THEN 2 ELSE 3 END, gbrq DESC",
        (n,),
    ).fetchall()
    if rows:
        return rows
    alt = norm_name("中华人民共和国" + real) if not n.startswith("中华人民共和国") else re.sub(r"^中华人民共和国", "", n)
    return con.execute(
        "SELECT * FROM laws WHERE title_norm=? ORDER BY "
        "CASE sxx WHEN 3 THEN 0 WHEN 4 THEN 1 WHEN 2 THEN 2 ELSE 3 END, gbrq DESC",
        (alt,),
    ).fetchall()


def find_laws_fuzzy(con: sqlite3.Connection, aliases: Dict[str, str], name: str) -> List[sqlite3.Row]:
    n = norm_name(name)
    if n in GENERIC_NAMES or len(n) < 2:
        return []
    rows = find_laws(con, aliases, name)
    if rows:
        return rows
    if len(n) < 6:
        return []
    return con.execute(
        "SELECT * FROM laws WHERE title_norm LIKE ? OR title_norm LIKE ? "
        "ORDER BY CASE sxx WHEN 3 THEN 0 WHEN 4 THEN 1 WHEN 2 THEN 2 ELSE 3 END, gbrq DESC",
        ("%" + n, n + "%"),
    ).fetchall()


def get_article_row(con: sqlite3.Connection, law_id: int, num: str) -> Optional[sqlite3.Row]:
    m = re.match(
        r"^第?([一二三四五六七八九十百千万零〇两\d]+)[条款项]?(之[一二三四五六七八九十]+)?$",
        str(num).strip(),
    )
    if not m:
        return None
    ni, suf = cn2int(m.group(1)), m.group(2) or ""
    return con.execute(
        "SELECT * FROM articles WHERE law_id=? AND num_int=? AND num_suffix=?",
        (law_id, ni, suf),
    ).fetchone()


def locate_quote_in_articles(
    articles_rows: List[sqlite3.Row],
    quote: str,
    exclude_num_int: Optional[int] = None,
) -> List[Tuple[str, str, float]]:
    qn = norm_text(quote)
    if len(qn) < 10:
        return []
    probe = qn[:48]
    hits: List[Tuple[str, str, float]] = []
    for a in articles_rows:
        ni = a["num_int"]
        if exclude_num_int is not None and ni == exclude_num_int:
            continue
        tn = norm_text(a["text"])
        if not tn:
            continue
        if probe[:16] in tn or qn in tn:
            hits.append((a["num"], a["text"][:80].replace("\n", " "), 1.0))
            continue
        matched = 0
        steps = 0
        for i in range(0, max(1, len(probe) - 9), 5):
            frag = probe[i:i + 10]
            if len(frag) >= 8:
                steps += 1
                if frag in tn:
                    matched += 1
        if matched > 0 and steps > 0:
            score = matched / steps
            if score >= 0.25:
                hits.append((a["num"], a["text"][:80].replace("\n", " "), score))
    hits.sort(key=lambda x: -x[2])
    return hits[:3]


def suggest_title(con: sqlite3.Connection, name: str) -> Optional[str]:
    n = norm_name(name)
    cands = [r[0] for r in con.execute("SELECT DISTINCT title FROM laws")]
    best, ratio = None, 0.0
    for t in cands:
        tn = norm_name(t)
        r = max(
            difflib.SequenceMatcher(None, n, tn).ratio(),
            difflib.SequenceMatcher(None, n, re.sub(r"^中华人民共和国", "", tn)).ratio(),
        )
        if r > ratio:
            best, ratio = t, r
    return best if ratio >= 0.72 else None


def show_law(
    con: sqlite3.Connection,
    patches: Dict[str, Dict[str, Dict[str, str]]],
    aliases: Dict[str, str],
    name: str,
    num: Optional[str] = None,
    asof: Optional[str] = None,
) -> Dict[str, Any]:
    rows = find_laws(con, aliases, name)
    if not rows:
        sugg = suggest_title(con, name)
        return {
            "found": False,
            "query": name,
            "suggestion": sugg,
            "error": f"库内未收录《{name}》" + (f"（疑似应为《{sugg}》）" if sugg else ""),
        }

    law = pick_version(rows, asof)
    assert law is not None
    _, dyn_status, upcoming = compute_dynamic_status(law, rows, asof)
    up_msg = upcoming_notice(upcoming, asof)
    other_versions = [
        {
            "gbrq": r["gbrq"] or "",
            "sxrq": r["sxrq"] or "",
            "status": compute_dynamic_status(r, rows, asof)[1],
        }
        for r in rows
        if r["id"] != law["id"]
    ]
    whole_patch = get_patch(patches, law["title"], None)
    cnt = con.execute("SELECT COUNT(*) FROM articles WHERE law_id=?", (law["id"],)).fetchone()[0]

    res: Dict[str, Any] = {
        "found": True,
        "title": law["title"],
        "level": law["level"] or "",
        "org": law["org"] or "",
        "docno": law["docno"] or "",
        "gbrq": law["gbrq"] or "",
        "sxrq": law["sxrq"] or "",
        "status": dyn_status,
        "source_url": law["detail_url"] or "",
        "upcoming_notice": up_msg,
        "other_versions": other_versions,
        "whole_patch": whole_patch,
        "article_count": cnt,
        "asof": asof,
    }

    if num:
        a = get_article_row(con, law["id"], num)
        if not a:
            res["article_found"] = False
            res["requested_num"] = num
            res["error"] = f"该版本共 {cnt} 条，不存在 {num}"
            return res
        p = get_patch(patches, law["title"], a["num_int"])
        ref_date = asof or date.today().isoformat()
        patch_active = bool(p and (not p.get("effective") or p["effective"] <= ref_date))
        res["article_found"] = True
        res["article"] = {
            "num": a["num"],
            "num_int": a["num_int"],
            "chapter": a["chapter"] or "",
            "original_text": a["text"],
            "effective_text": p["text"] if (patch_active and p.get("text")) else a["text"],
            "patch": p if p else None,
            "patch_active": patch_active,
        }
    return res


def verify_item(
    con: sqlite3.Connection,
    patches: Dict[str, Dict[str, Dict[str, str]]],
    aliases: Dict[str, str],
    traps: Dict[str, str],
    name: str,
    num_str: str = "",
    quote: str = "",
    asof: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify a single citation with anti-hallucination, patch, and historical rollback checks."""
    nrm = norm_name(name)
    for trap_k, trap_msg in traps.items():
        if norm_name(trap_k) == nrm:
            if "已废止" in trap_msg and asof:
                break
            return {
                "verdict": "fail",
                "layer": "规则拦截",
                "title": name,
                "num": num_str,
                "reason": trap_msg,
                "text": "",
                "candidates": [],
            }

    resolved = resolve_alias(con, aliases, name)
    if norm_name(resolved) in GENERIC_NAMES or len(norm_name(resolved)) < 3:
        return {
            "verdict": "fail",
            "layer": "规范检查",
            "title": name,
            "num": num_str,
            "reason": f"不规范简称：只写《{name}》未标明法规全称",
            "text": "",
            "candidates": [],
        }

    rows = find_laws_fuzzy(con, aliases, name)
    if rows:
        law = pick_version(rows, asof)
        assert law is not None
        dyn_sxx, dyn_status, upcoming = compute_dynamic_status(law, rows, asof)
        up_msg = upcoming_notice(upcoming, asof)
        all_arts = con.execute(
            "SELECT num, num_int, text FROM articles WHERE law_id=? ORDER BY ord",
            (law["id"],),
        ).fetchall()
        whole_patch = get_patch(patches, law["title"], None)

        if not num_str:
            verdict = (
                "fail" if dyn_sxx == SXX_ABOLISHED and not asof
                else ("warn" if dyn_sxx != SXX_VALID and not asof else "pass")
            )
            note = f"{dyn_status}（公布 {law['gbrq'] or '-'}，施行 {law['sxrq'] or '-'}）"
            if up_msg:
                note += "；" + up_msg
            return {
                "verdict": verdict,
                "layer": "官方主库",
                "title": law["title"],
                "num": "",
                "status": dyn_status,
                "gbrq": law["gbrq"],
                "sxrq": law["sxrq"],
                "url": law["detail_url"],
                "reason": note,
                "text": "",
                "candidates": [],
            }

        a = get_article_row(con, law["id"], num_str)
        if not a:
            cands = locate_quote_in_articles(all_arts, quote) if quote else []
            return {
                "verdict": "fail",
                "layer": "官方主库",
                "title": law["title"],
                "num": num_str,
                "status": dyn_status,
                "url": law["detail_url"],
                "reason": f"条号不存在：该版共 {len(all_arts)} 条，无{num_str}",
                "text": "",
                "candidates": [f"{c[0]}（{c[1]}）" for c in cands],
            }

        patch = get_patch(patches, law["title"], a["num_int"])
        eff_text = a["text"]
        ref_date = asof or date.today().isoformat()
        patch_active = bool(patch and (not patch.get("effective") or patch["effective"] <= ref_date))
        if patch_active and patch.get("text"):
            eff_text = patch["text"]

        if dyn_sxx == SXX_ABOLISHED and not asof:
            msg = "该法规已废止，不得作为现行依据"
            if whole_patch:
                msg += f"；替代依据：{whole_patch.get('by', '')}（{whole_patch.get('note', '')}）"
            return {
                "verdict": "fail",
                "layer": "官方主库",
                "title": law["title"],
                "num": a["num"],
                "status": dyn_status,
                "url": law["detail_url"],
                "reason": msg,
                "text": a["text"],
                "candidates": [],
            }

        if quote:
            ok_eff, kind_eff = quote_matches(quote, eff_text)
            if ok_eff:
                verdict = "warn" if (dyn_sxx != SXX_VALID and not asof) else "pass"
                reason = f"{dyn_status}（{law['gbrq'] or '-'}），引文{kind_eff}"
                if patch_active and patch:
                    reason += f"；已匹配修正后现行文义（经{patch['by']}修改）"
                if up_msg:
                    reason += "；" + up_msg
                return {
                    "verdict": verdict,
                    "layer": "官方主库",
                    "title": law["title"],
                    "num": a["num"],
                    "status": dyn_status,
                    "url": law["detail_url"],
                    "reason": reason,
                    "text": eff_text,
                    "patch": patch if patch_active else None,
                    "candidates": [],
                }

            if patch_active and patch and quote_matches(quote, a["text"])[0]:
                return {
                    "verdict": "fail",
                    "layer": "官方主库+修正台账",
                    "title": law["title"],
                    "num": a["num"],
                    "status": dyn_status,
                    "url": law["detail_url"],
                    "reason": (
                        f"引的是修正前过时原文！本条已于 {patch['effective']} 经{patch['by']}修改"
                        f"（{patch.get('note', '')}）"
                    ),
                    "text": eff_text,
                    "patch": patch,
                    "candidates": [],
                }

            ratio = difflib.SequenceMatcher(None, norm_text(quote), norm_text(eff_text)).ratio()
            cands = locate_quote_in_articles(all_arts, quote, exclude_num_int=a["num_int"])
            reason = f"引文与原文不符（相似度 {ratio * 100:.0f}%）"
            if cands:
                reason += f"；条号疑似错位，原文实出自 {cands[0][0]}"
            return {
                "verdict": "fail",
                "layer": "官方主库",
                "title": law["title"],
                "num": a["num"],
                "status": dyn_status,
                "url": law["detail_url"],
                "reason": reason,
                "text": eff_text,
                "candidates": [f"{c[0]}（{c[1]}）" for c in cands],
            }

        if patch_active and patch:
            return {
                "verdict": "warn",
                "layer": "官方主库+修正台账",
                "title": law["title"],
                "num": a["num"],
                "status": dyn_status,
                "url": law["detail_url"],
                "reason": (
                    f"本条已于 {patch['effective']} 经{patch['by']}修改，引用时须按现行文义"
                    f"（{patch.get('note', '')}）"
                ),
                "text": eff_text,
                "patch": patch,
                "candidates": [],
            }

        if dyn_sxx != SXX_VALID and not asof:
            return {
                "verdict": "warn",
                "layer": "官方主库",
                "title": law["title"],
                "num": a["num"],
                "status": dyn_status,
                "url": law["detail_url"],
                "reason": f"条号存在，但当前状态为「{dyn_status}」",
                "text": eff_text,
                "candidates": [],
            }

        reason = f"{dyn_status}（公布 {law['gbrq'] or '-'}，施行 {law['sxrq'] or '-'}）"
        if up_msg:
            reason += "；" + up_msg
        return {
            "verdict": "pass",
            "layer": "官方主库",
            "title": law["title"],
            "num": a["num"],
            "status": dyn_status,
            "url": law["detail_url"],
            "reason": reason,
            "text": eff_text,
            "candidates": [],
        }

    sugg = suggest_title(con, name)
    cands = [f"疑似应为《{sugg}》"] if sugg else []
    return {
        "verdict": "pending",
        "layer": "库外待核",
        "title": name,
        "num": num_str,
        "reason": "当前库未收录（可能为错法名、未入库部门规范性文件或地方文件），须调官方原件核对",
        "text": "",
        "candidates": cands,
    }


def check_text(
    con: sqlite3.Connection,
    patches: Dict[str, Dict[str, Dict[str, str]]],
    aliases: Dict[str, str],
    traps: Dict[str, str],
    text: str,
    asof: Optional[str] = None,
) -> Dict[str, Any]:
    items = extract_citations(text)
    results: List[Dict[str, Any]] = []
    for it in items:
        r = verify_item(con, patches, aliases, traps, it["name"], it["num"], it["quote"], asof)
        r["raw_name"] = it["name"]
        r["quote"] = it["quote"]
        results.append(r)

    summary = {
        "pass": sum(1 for r in results if r["verdict"] == "pass"),
        "warn": sum(1 for r in results if r["verdict"] == "warn"),
        "fail": sum(1 for r in results if r["verdict"] == "fail"),
        "pending": sum(1 for r in results if r["verdict"] == "pending"),
        "total": len(results),
    }
    return {"asof": asof, "summary": summary, "results": results}


def render_check_markdown(report: Dict[str, Any], target_label: str = "文本直核") -> str:
    mark = {"pass": "通过", "warn": "警示", "fail": "失败", "pending": "待核"}
    s = report["summary"]
    lines = [
        "# 国家审计法规引用体检报告",
        "",
        f"- 核验对象：`{target_label}`",
        f"- 适用时点：{report.get('asof') or date.today().isoformat() + '（现行）'}",
        "",
        "| # | 引用 | 判定 | 层级 | 说明 |",
        "|---|---|---|---|---|",
    ]
    for i, r in enumerate(report["results"], 1):
        ref = f"《{r['raw_name']}》{r['num']}"
        detail = r.get("reason", "")
        if r.get("candidates"):
            detail += " ｜ 建议：" + " / ".join(r["candidates"])
        ref_esc = ref.replace("|", "\\|")
        detail_esc = detail.replace("|", "\\|")
        lines.append(
            f"| {i} | {ref_esc} | {mark[r['verdict']]} | {r['layer']} | {detail_esc} |"
        )
    lines += [
        "",
        f"**共抽出 {s['total']} 处引用：通过 {s['pass']}／警示 {s['warn']}／失败 {s['fail']}／待核 {s['pending']}**",
    ]
    return "\n".join(lines)


def search_statutes(
    con: sqlite3.Connection,
    query: str,
    aliases: Optional[Dict[str, str]] = None,
    domains: Optional[Dict[str, Dict[str, Any]]] = None,
    law: Optional[str] = None,
    level: Optional[str] = None,
    domain: Optional[str] = None,
    include_historical: bool = False,
    limit: int = 20,
) -> Dict[str, Any]:
    """Search statute articles with multi-keyword scoring and domain/level filtering."""
    q_clean = (query or "").strip()
    if not q_clean:
        return {"query": query, "total_hits": 0, "hits": []}

    terms = [t.strip() for t in re.split(r"[\s,，、;；]+", q_clean) if len(t.strip()) >= 1]
    if not terms:
        terms = [q_clean]

    where_clauses: List[str] = []
    params: List[Any] = []

    if law:
        rows = find_laws(con, aliases or {}, law)
        if not rows:
            return {"query": query, "total_hits": 0, "hits": [], "note": f"未找到法规《{law}》"}
        ids = [r["id"] for r in rows]
        where_clauses.append(f"a.law_id IN ({','.join('?' * len(ids))})")
        params.extend(ids)

    if level:
        where_clauses.append("l.level LIKE ?")
        params.append(f"%{level}%")

    if domain and domains:
        d_info = domains.get(domain)
        if not d_info:
            return {"query": query, "total_hits": 0, "hits": [], "note": f"未知业务域：{domain}"}
        tnorms = [norm_name(t) for t in d_info.get("laws", [])]
        if tnorms:
            where_clauses.append(f"l.title_norm IN ({','.join('?' * len(tnorms))})")
            params.extend(tnorms)

    if not include_historical:
        where_clauses.append("l.sxx IN (3, 4)")

    # Candidate filter: require at least one term in text or title
    term_conds = []
    for t in terms:
        term_conds.append("(a.text LIKE ? OR l.title LIKE ?)")
        params.extend([f"%{t}%", f"%{t}%"])
    where_clauses.append("(" + " OR ".join(term_conds) + ")")

    sql = (
        "SELECT a.num, a.num_int, a.chapter, a.text, l.id AS law_id, l.title, l.title_norm, l.level, "
        "l.org, l.docno, l.gbrq, l.sxrq, l.sxx, l.status, l.detail_url "
        "FROM articles a JOIN laws l ON l.id = a.law_id "
        "WHERE " + " AND ".join(where_clauses) + " LIMIT 400"
    )
    cand_rows = con.execute(sql, params).fetchall()

    # Compute dynamic status per law_id so newly effective statutes supersede old ones
    dyn_cache: Dict[int, Tuple[int, str]] = {}
    if cand_rows:
        tnorms = list({r["title_norm"] for r in cand_rows})
        ver_rows = con.execute(
            f"SELECT id, title_norm, gbrq, sxrq, sxx, status FROM laws WHERE title_norm IN ({','.join('?' * len(tnorms))})",
            tnorms,
        ).fetchall()
        by_norm: Dict[str, List[sqlite3.Row]] = {}
        for vr in ver_rows:
            by_norm.setdefault(vr["title_norm"], []).append(vr)
        for vr_list in by_norm.values():
            for vr in vr_list:
                dsxx, dst, _ = compute_dynamic_status(vr, vr_list)
                dyn_cache[vr["id"]] = (dsxx, dst)

    scored: List[Tuple[float, str, int, sqlite3.Row]] = []
    for r in cand_rows:
        dsxx, dst = dyn_cache.get(r["law_id"], (r["sxx"], r["status"] or ""))
        if not include_historical and dsxx in (SXX_ABOLISHED, SXX_MODIFIED):
            continue
        txt = r["text"] or ""
        title = r["title"] or ""
        score = 0.0
        matched_terms = 0
        for t in terms:
            if t in txt:
                matched_terms += 1
                score += 4.0 + min(3, txt.count(t)) * 0.5
            if t in title:
                score += 5.0
        if len(terms) > 1 and matched_terms == len(terms):
            score += 8.0
        if q_clean in txt:
            score += 6.0
        score += LEVEL_WEIGHTS.get(r["level"] or "", 1.5)
        if dsxx == SXX_VALID:
            score += 4.0
        elif dsxx == SXX_PENDING:
            score += 2.0
        scored.append((score, dst, dsxx, r))

    scored.sort(key=lambda x: (-x[0], -(x[2] == SXX_VALID), x[3]["title"], x[3]["num_int"] or 0))
    top = scored[:max(1, limit)]

    hits = []
    for sc, dst, _, r in top:
        hits.append({
            "score": round(sc, 2),
            "title": r["title"],
            "level": r["level"] or "",
            "docno": r["docno"] or "",
            "status": dst,
            "gbrq": r["gbrq"] or "",
            "sxrq": r["sxrq"] or "",
            "chapter": r["chapter"] or "",
            "num": r["num"],
            "text": r["text"],
            "source_url": r["detail_url"] or "",
        })
    return {"query": query, "total_candidates": len(cand_rows), "returned": len(hits), "hits": hits}


def _pick_diff_pair(
    rows: List[sqlite3.Row],
    old_ref: Optional[str],
    new_ref: Optional[str],
) -> Tuple[Optional[sqlite3.Row], Optional[sqlite3.Row]]:
    ordered = sorted(rows, key=effective_date_of)
    if len(ordered) < 2:
        return None, None

    def match_ver(ref: str) -> Optional[sqlite3.Row]:
        r_clean = ref.strip()
        for row in ordered:
            if (row["gbrq"] or "").startswith(r_clean) or (row["sxrq"] or "").startswith(r_clean):
                return row
        if re.match(r"^\d{4}-\d{2}-\d{2}$", r_clean):
            return pick_version(ordered, asof=r_clean)
        return None

    old_row = match_ver(old_ref) if old_ref else ordered[-2]
    new_row = match_ver(new_ref) if new_ref else ordered[-1]
    return old_row, new_row


def diff_versions(
    con: sqlite3.Connection,
    aliases: Dict[str, str],
    name: str,
    old_ref: Optional[str] = None,
    new_ref: Optional[str] = None,
    only_changed: bool = True,
    limit: int = 50,
) -> Dict[str, Any]:
    """Compare two historical/new versions of the same statute article by article."""
    rows = find_laws(con, aliases, name)
    if not rows:
        return {"found": False, "error": f"库内未收录《{name}》"}
    if len(rows) < 2:
        return {
            "found": True,
            "comparable": False,
            "title": rows[0]["title"],
            "version_count": len(rows),
            "error": f"《{rows[0]['title']}》当前库内仅收录 {len(rows)} 个版本，无法做跨版本对比",
        }

    old_row, new_row = _pick_diff_pair(rows, old_ref, new_ref)
    if not old_row or not new_row or old_row["id"] == new_row["id"]:
        return {
            "found": True,
            "comparable": False,
            "title": rows[0]["title"],
            "available_versions": [
                {"gbrq": r["gbrq"], "sxrq": r["sxrq"], "status": r["status"]}
                for r in sorted(rows, key=effective_date_of)
            ],
            "error": "未能匹配到两个不同的版本，请检查版本号或日期参数",
        }

    old_arts = con.execute(
        "SELECT num, num_int, num_suffix, chapter, text FROM articles WHERE law_id=? ORDER BY ord",
        (old_row["id"],),
    ).fetchall()
    new_arts = con.execute(
        "SELECT num, num_int, num_suffix, chapter, text FROM articles WHERE law_id=? ORDER BY ord",
        (new_row["id"],),
    ).fetchall()

    def key_of(a: sqlite3.Row) -> Tuple[Any, str]:
        return (a["num_int"] if a["num_int"] is not None else a["num"], a["num_suffix"] or "")

    old_map = {key_of(a): a for a in old_arts}
    new_map = {key_of(a): a for a in new_arts}

    all_keys = sorted(
        set(old_map.keys()) | set(new_map.keys()),
        key=lambda k: (0, k[0], k[1]) if isinstance(k[0], int) else (1, 0, str(k[0])),
    )

    counts = {"added": 0, "removed": 0, "modified": 0, "unchanged": 0}
    changes: List[Dict[str, Any]] = []

    for k in all_keys:
        oa = old_map.get(k)
        na = new_map.get(k)
        if oa is None and na is not None:
            counts["added"] += 1
            changes.append({
                "kind": "added",
                "num": na["num"],
                "old_text": "",
                "new_text": na["text"],
            })
        elif oa is not None and na is None:
            counts["removed"] += 1
            changes.append({
                "kind": "removed",
                "num": oa["num"],
                "old_text": oa["text"],
                "new_text": "",
            })
        elif oa is not None and na is not None:
            if norm_text(oa["text"]) == norm_text(na["text"]):
                counts["unchanged"] += 1
                if not only_changed:
                    changes.append({
                        "kind": "unchanged",
                        "num": na["num"],
                        "old_text": oa["text"],
                        "new_text": na["text"],
                    })
            else:
                counts["modified"] += 1
                ratio = difflib.SequenceMatcher(None, norm_text(oa["text"]), norm_text(na["text"])).ratio()
                changes.append({
                    "kind": "modified",
                    "num": na["num"],
                    "similarity": round(ratio, 3),
                    "old_text": oa["text"],
                    "new_text": na["text"],
                })

    return {
        "found": True,
        "comparable": True,
        "title": new_row["title"],
        "old_version": {
            "gbrq": old_row["gbrq"] or "",
            "sxrq": old_row["sxrq"] or "",
            "status": old_row["status"] or "",
            "articles": len(old_arts),
        },
        "new_version": {
            "gbrq": new_row["gbrq"] or "",
            "sxrq": new_row["sxrq"] or "",
            "status": new_row["status"] or "",
            "articles": len(new_arts),
        },
        "summary": counts,
        "returned_items": min(len(changes), limit),
        "total_items": len(changes),
        "changes": changes[:max(1, limit)],
    }


def list_audit_domains(
    con: sqlite3.Connection,
    domains: Dict[str, Dict[str, Any]],
    domain_key: Optional[str] = None,
) -> Dict[str, Any]:
    if domain_key:
        info = domains.get(domain_key)
        if not info:
            return {"found": False, "error": f"未知业务域：{domain_key}", "available_keys": list(domains.keys())}
        items = []
        for t in info.get("laws", []):
            rows = con.execute(
                "SELECT id, title, level, docno, gbrq, sxrq, sxx, status, "
                "(SELECT COUNT(*) FROM articles a WHERE a.law_id=laws.id) AS art_cnt "
                "FROM laws WHERE title_norm=? ORDER BY CASE sxx WHEN 3 THEN 0 WHEN 4 THEN 1 ELSE 2 END, gbrq DESC",
                (norm_name(t),),
            ).fetchall()
            if rows:
                law = pick_version(rows)
                assert law is not None
                _, dyn_st, _ = compute_dynamic_status(law, rows)
                items.append({
                    "title": law["title"],
                    "in_db": True,
                    "level": law["level"] or "",
                    "docno": law["docno"] or "",
                    "gbrq": law["gbrq"] or "",
                    "sxrq": law["sxrq"] or "",
                    "status": dyn_st,
                    "articles": law["art_cnt"],
                    "versions": len(rows),
                })
            else:
                items.append({"title": t, "in_db": False})
        return {
            "found": True,
            "key": domain_key,
            "name": info.get("name", domain_key),
            "name_en": info.get("name_en", ""),
            "description": info.get("description", ""),
            "laws": items,
        }

    summary = []
    for k, info in domains.items():
        law_titles = info.get("laws", [])
        in_db = 0
        for t in law_titles:
            if con.execute("SELECT 1 FROM laws WHERE title_norm=? LIMIT 1", (norm_name(t),)).fetchone():
                in_db += 1
        summary.append({
            "key": k,
            "name": info.get("name", k),
            "name_en": info.get("name_en", ""),
            "description": info.get("description", ""),
            "configured_laws": len(law_titles),
            "in_db_laws": in_db,
        })
    return {"found": True, "domains": summary}


def check_upcoming_changes(
    con: sqlite3.Connection,
    days: int = 120,
    past_days: int = 30,
    ref_date: Optional[str] = None,
) -> Dict[str, Any]:
    today = date.fromisoformat(ref_date[:10]) if ref_date else date.today()
    lo = (today - timedelta(days=past_days)).isoformat()
    hi = (today + timedelta(days=days)).isoformat()
    rows = con.execute(
        "SELECT title, level, docno, gbrq, sxrq, status, detail_url FROM laws "
        "WHERE sxrq IS NOT NULL AND sxrq >= ? AND sxrq <= ? ORDER BY sxrq",
        (lo, hi),
    ).fetchall()
    items = []
    for r in rows:
        d = (date.fromisoformat(r["sxrq"][:10]) - today).days
        tag = f"距生效还有 {d} 天" if d > 0 else ("今日生效" if d == 0 else f"已生效 {-d} 天")
        items.append({
            "title": r["title"],
            "level": r["level"] or "",
            "docno": r["docno"] or "",
            "gbrq": r["gbrq"] or "",
            "sxrq": r["sxrq"] or "",
            "status": r["status"] or "",
            "days_offset": d,
            "notice": tag,
            "source_url": r["detail_url"] or "",
        })
    return {
        "ref_date": today.isoformat(),
        "window": {"from": lo, "to": hi},
        "count": len(items),
        "items": items,
    }


def export_obsidian_note(
    con: sqlite3.Connection,
    patches: Dict[str, Dict[str, Dict[str, str]]],
    aliases: Dict[str, str],
    name: str,
    asof: Optional[str] = None,
) -> Dict[str, Any]:
    rows = find_laws(con, aliases, name)
    if not rows:
        return {"found": False, "error": f"库内未收录《{name}》"}
    law = pick_version(rows, asof)
    assert law is not None
    _, dyn_status, _ = compute_dynamic_status(law, rows, asof)
    arts = con.execute(
        "SELECT num, num_int, chapter, text FROM articles WHERE law_id=? ORDER BY ord",
        (law["id"],),
    ).fetchall()
    whole_patch = get_patch(patches, law["title"], None)

    lines = [
        "---",
        f"title: \"{law['title']}\"",
        f"level: \"{law['level'] or ''}\"",
        f"org: \"{law['org'] or ''}\"",
        f"docno: \"{law['docno'] or ''}\"",
        f"publish_date: \"{law['gbrq'] or ''}\"",
        f"effective_date: \"{law['sxrq'] or ''}\"",
        f"status: \"{dyn_status}\"",
        f"source_url: \"{law['detail_url'] or ''}\"",
        "tags: [audit-law, national-statute]",
        "---",
        "",
        f"# 《{law['title']}》",
        "",
        f"> 效力位阶：{law['level'] or '-'} ｜ 制定机关：{law['org'] or '-'} ｜ 公布：{law['gbrq'] or '-'} ｜ 施行：{law['sxrq'] or '-'} ｜ 状态：{dyn_status}",
        "",
    ]
    if whole_patch:
        lines += [
            "> [!warning] 整部效力提示",
            f"> 替代/废止依据：{whole_patch.get('by', '')}",
            f"> 说明：{whole_patch.get('note', '')}",
            "",
        ]

    prev_chap = None
    for a in arts:
        chap = (a["chapter"] or "").strip()
        if chap and chap != prev_chap:
            lines += [f"## {chap}", ""]
            prev_chap = chap
        lines += [f"#### {a['num']}", ""]
        p = get_patch(patches, law["title"], a["num_int"])
        if p and "__ALL__" not in (patches.get(norm_name(law["title"])) or {}):
            lines += [
                "> [!warning] 本条已有官方修正",
                f"> 修正依据：{p.get('by', '')}（{p.get('effective', '')} 施行）",
                f"> 现行文义：{p.get('text', '')}",
            ]
            if p.get("note"):
                lines.append(f"> 说明：{p['note']}")
            lines.append("")
        lines += [a["text"] or "", ""]

    return {
        "found": True,
        "title": law["title"],
        "filename": re.sub(r'[\\/:*?"<>|]', "_", law["title"]) + ".md",
        "articles": len(arts),
        "markdown": "\n".join(lines),
    }


def get_status(
    con: sqlite3.Connection,
    patches: Dict[str, Dict[str, Dict[str, str]]],
    domains: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    n_titles = con.execute("SELECT COUNT(DISTINCT title_norm) FROM laws").fetchone()[0]
    n_vers = con.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
    n_arts = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    by_level = [
        {"level": r[0] or "未分类", "titles": r[1], "versions": r[2]}
        for r in con.execute(
            "SELECT level, COUNT(DISTINCT title_norm), COUNT(*) FROM laws GROUP BY level ORDER BY COUNT(*) DESC"
        ).fetchall()
    ]
    upd_row = con.execute("SELECT v FROM meta WHERE k='updated'").fetchone()
    db_file = paths.db_path()
    size_mb = round(os.path.getsize(db_file) / 1024 / 1024, 2) if db_file.exists() else 0.0
    return {
        "titles": n_titles,
        "versions": n_vers,
        "articles": n_arts,
        "patches": len(patches),
        "domains": len(domains),
        "size_mb": size_mb,
        "updated": upd_row[0] if upd_row else "",
        "by_level": by_level,
    }
