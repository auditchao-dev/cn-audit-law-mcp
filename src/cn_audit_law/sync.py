"""National-only incremental sync from flk.npc.gov.cn and central policy discovery."""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .store import open_db
from .text_utils import norm_name, parse_articles, read_docx_bytes, strip_tag

BASE_FLK = "https://flk.npc.gov.cn"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

SXX_MAP = {1: "已废止", 2: "已修改", 3: "现行有效", 4: "尚未生效"}
SXX_VALID = 3
ALLOWED_FLK_KINDS = ("宪法", "法律", "行政法规", "监察法规", "司法解释")


def _direct_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get(base_url: str, path: str, params: Optional[Dict[str, Any]] = None, timeout: int = 30, retries: int = 3) -> bytes:
    url = base_url + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    opener = _direct_opener()
    last_err: Optional[Exception] = None
    for i in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "application/json, text/plain, */*",
                    "Referer": base_url + "/",
                },
            )
            with opener.open(req, timeout=timeout) as r:
                body = r.read()
            if body.lstrip().startswith((b"<!DOCTYPE", b"<html")):
                raise RuntimeError("Blocked by WAF challenge page")
            return body
        except Exception as exc:
            last_err = exc
            time.sleep(2 * (i + 1))
    assert last_err is not None
    raise last_err


def http_post(base_url: str, path: str, payload: Dict[str, Any], timeout: int = 30, retries: int = 3) -> Dict[str, Any]:
    url = base_url + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    opener = _direct_opener()
    last_err: Optional[Exception] = None
    for i in range(retries):
        try:
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "User-Agent": UA,
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/plain, */*",
                    "Referer": base_url + "/",
                },
            )
            with opener.open(req, timeout=timeout) as r:
                body = r.read()
            if body.lstrip().startswith((b"<!DOCTYPE", b"<html")):
                raise RuntimeError("Blocked by WAF challenge page")
            return json.loads(body.decode("utf-8"))
        except Exception as exc:
            last_err = exc
            time.sleep(2 * (i + 1))
    assert last_err is not None
    raise last_err


def search_titles(keyword: str, size: int = 20) -> List[Dict[str, Any]]:
    payload = {
        "dataList": [{"fieldName": "title", "values": [keyword], "link": 0, "searchType": 1}],
        "pageNum": 1,
        "pageSize": size,
    }
    res = http_post(BASE_FLK, "/law-search/highSearch/highSearch", payload)
    rows: List[Dict[str, Any]] = []
    for row in res.get("rows", []):
        row["title"] = strip_tag(row.get("title", ""))
        rows.append(row)
    return rows


def list_search_all(
    flfg_codes: Optional[List[int]] = None,
    sxx: Optional[List[int]] = None,
    gbrq_range: Optional[List[str]] = None,
    search_content: str = "",
    max_pages: int = 20,
    page_size: int = 50,
    sleep: float = 1.0,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    total: Optional[int] = None
    for page in range(1, max_pages + 1):
        payload = {
            "searchRange": 1,
            "sxrq": [],
            "gbrq": gbrq_range or [],
            "searchType": 1,
            "sxx": sxx or [],
            "gbrqYear": [],
            "flfgCodeId": flfg_codes or [],
            "zdjgCodeId": [],
            "searchContent": search_content,
            "orderByParam": {"order": "-1", "sort": ""},
            "pageNum": page,
            "pageSize": page_size,
        }
        r = http_post(BASE_FLK, "/law-search/search/list", payload)
        if total is None:
            total = int(r.get("total") or 0)
        batch = r.get("rows") or []
        if not batch:
            break
        for x in batch:
            x["title"] = strip_tag(x.get("title", ""))
            rows.append(x)
        if len(rows) >= total:
            break
        time.sleep(sleep)
    return rows


def fetch_detail(bbbs: str) -> Dict[str, Any]:
    raw = http_get(BASE_FLK, "/law-search/search/flfgDetails", {"bbbs": bbbs})
    return json.loads(raw.decode("utf-8"))["data"]


def download_docx(bbbs: str, detail: Optional[Dict[str, Any]] = None) -> bytes:
    opener = _direct_opener()
    try:
        raw = http_get(BASE_FLK, "/law-search/download/pc", {"bbbs": bbbs, "format": "docx"}, retries=2)
        url = json.loads(raw.decode("utf-8"))["data"]["url"]
    except Exception:
        if not detail:
            raise
        path = (detail.get("ossFile") or {}).get("ossWordPath")
        if not path:
            raise
        url = "https://flkoss.obs-bj2.cucloud.cn/" + path.lstrip("/")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(req, timeout=90) as r:
        data = r.read()
    if not data.startswith(b"PK"):
        raise RuntimeError(f"Downloaded payload is not a valid .docx archive ({len(data)} bytes)")
    return data


def save_law_from_bytes(con: sqlite3.Connection, detail: Dict[str, Any], docx_bytes: bytes) -> Tuple[int, int]:
    """Parse docx in memory and upsert into SQLite without writing local file paths."""
    bbbs = detail["bbbs"]
    title = detail.get("title") or ""
    lines = read_docx_bytes(docx_bytes)
    _, arts = parse_articles(lines)
    sxx = detail.get("sxx")
    con.execute("DELETE FROM articles WHERE law_id IN (SELECT id FROM laws WHERE bbbs=?)", (bbbs,))
    con.execute("DELETE FROM laws WHERE bbbs=?", (bbbs,))
    cur = con.execute(
        "INSERT INTO laws(bbbs,title,title_norm,level,org,gbrq,sxrq,sxx,status,docno,docx_path,detail_url,fetched_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            bbbs,
            title,
            norm_name(title),
            detail.get("flxz"),
            detail.get("zdjgName"),
            detail.get("gbrq"),
            detail.get("sxrq"),
            sxx,
            SXX_MAP.get(sxx, str(sxx)),
            "",
            None,
            f"{BASE_FLK}/detail?id={bbbs}",
            datetime.now().strftime("%Y-%m-%d %H:%M"),
        ),
    )
    law_id = cur.lastrowid
    for i, a in enumerate(arts):
        con.execute(
            "INSERT INTO articles(law_id,num,num_int,num_suffix,chapter,text,ord) VALUES(?,?,?,?,?,?,?)",
            (law_id, a["num"], a["num_int"], a["suffix"], a["chapter"], a["text"], i),
        )
    con.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('updated',?)", (datetime.now().strftime("%Y-%m-%d %H:%M"),))
    con.commit()
    return int(law_id), len(arts)


def fetch_title(
    con: sqlite3.Connection,
    name: str,
    all_versions: bool = True,
    sleep: float = 1.2,
) -> Dict[str, Any]:
    rows = search_titles(name, size=20)
    target = norm_name(name)
    exact = [r for r in rows if norm_name(r.get("title", "")) == target]
    if not exact:
        return {"ok": False, "query": name, "candidates": [r.get("title") for r in rows[:10]]}
    cand = exact if all_versions else (
        [r for r in exact if r.get("sxx") == SXX_VALID][:1]
        or sorted(exact, key=lambda r: r.get("gbrq") or "")[-1:]
    )
    inserted, failed = [], []
    for r in cand:
        try:
            det = fetch_detail(r["bbbs"])
            if (det.get("flxz") or "") not in ALLOWED_FLK_KINDS:
                continue
            data = download_docx(r["bbbs"], det)
            _, n = save_law_from_bytes(con, det, data)
            inserted.append({"title": det.get("title"), "gbrq": det.get("gbrq"), "articles": n})
        except Exception as exc:
            failed.append({"title": r.get("title"), "bbbs": r.get("bbbs"), "error": str(exc)})
        time.sleep(sleep)
    return {"ok": len(failed) == 0, "inserted": inserted, "failed": failed}


def sync_national(
    con: sqlite3.Connection,
    scope: str = "updates",
    days: int = 14,
    seed_file: Optional[Path | str] = None,
    sleep: float = 1.2,
    limit: int = 0,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Run national-only incremental or seed-list sync from flk.npc.gov.cn."""
    done = {
        r[0]
        for r in con.execute(
            "SELECT l.bbbs FROM laws l JOIN articles a ON a.law_id=l.id GROUP BY l.bbbs HAVING COUNT(a.id) > 0"
        )
    }

    if scope == "seed" and seed_file:
        names = [
            ln.strip()
            for ln in Path(seed_file).read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        added, skipped, failed = [], [], []
        for nm in names:
            if con.execute("SELECT 1 FROM laws WHERE title_norm=? AND sxx=3", (norm_name(nm),)).fetchone():
                skipped.append(nm)
                continue
            if dry_run:
                added.append({"title": nm, "dry_run": True})
                continue
            r = fetch_title(con, nm, all_versions=True, sleep=sleep)
            if r.get("ok"):
                added.extend(r.get("inserted", []))
            else:
                failed.append({"title": nm, "error": r.get("failed") or "not found"})
        return {"scope": "seed", "added": added, "skipped": len(skipped), "failed": failed}

    if scope == "updates":
        today = date.today()
        since = (today - timedelta(days=days)).isoformat()
        rows = list_search_all(gbrq_range=[since, today.isoformat()], max_pages=15, sleep=sleep)
    elif scope == "national-laws":
        rows = list_search_all(flfg_codes=[100, 110, 120, 130, 140, 150, 160, 170, 220], sleep=sleep)
    elif scope == "national-admin":
        rows = list_search_all(flfg_codes=[210], sleep=sleep)
    elif scope == "national-judicial":
        rows = list_search_all(flfg_codes=[310, 320, 330], sleep=sleep)
    else:
        raise ValueError(f"Unsupported national sync scope: {scope}")

    filtered = [
        r for r in rows
        if any(k in (r.get("flxz") or "") for k in ALLOWED_FLK_KINDS)
    ]
    uniq, seen = [], set()
    for r in filtered:
        b = r.get("bbbs")
        if not b or b in seen:
            continue
        seen.add(b)
        if b not in done:
            uniq.append(r)

    if limit and limit > 0:
        uniq = uniq[:limit]

    if dry_run:
        return {
            "scope": scope,
            "dry_run": True,
            "pending_count": len(uniq),
            "pending": [{"title": r.get("title"), "gbrq": r.get("gbrq"), "bbbs": r.get("bbbs")} for r in uniq[:30]],
        }

    added, empty_non_art, failed = [], [], []
    for r in uniq:
        bbbs = r["bbbs"]
        try:
            det = fetch_detail(bbbs)
            data = download_docx(bbbs, det)
            _, n = save_law_from_bytes(con, det, data)
            if n == 0:
                empty_non_art.append(det.get("title"))
            else:
                added.append({"title": det.get("title"), "gbrq": det.get("gbrq"), "articles": n})
        except Exception as exc:
            failed.append({"bbbs": bbbs, "title": r.get("title"), "error": str(exc)})
            if "WAF" in str(exc) or "429" in str(exc):
                time.sleep(15)
        time.sleep(sleep)

    return {
        "scope": scope,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "pending_count": len(uniq),
        "added": added,
        "empty_non_article": empty_non_art,
        "failed": failed,
    }


def discover_central_policies(keyword: str, limit: int = 15) -> Dict[str, Any]:
    """Search central gov.cn public policy index for new State Council / ministry documents."""
    params = {
        "t": "zhengce_gw_bm",
        "q": keyword,
        "timetype": "timeqb",
        "mintime": "",
        "maxtime": "",
        "sort": "pubtime",
        "sortType": "1",
        "searchfield": "title",
        "p": "1",
        "n": str(max(1, min(limit, 30))),
    }
    url = "https://sousuo.www.gov.cn/search-gov/data?" + urllib.parse.urlencode(params)
    opener = _direct_opener()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with opener.open(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    search_vo = payload.get("searchVO") or {}
    lists = search_vo.get("listVO") or []
    items = []
    for it in lists[:limit]:
        items.append({
            "title": strip_tag(it.get("title", "")),
            "docno": it.get("fileno", "") or "",
            "pubtime": it.get("pubtimeStr", "") or "",
            "url": it.get("url", "") or "",
        })
    return {"keyword": keyword, "count": len(items), "items": items}
