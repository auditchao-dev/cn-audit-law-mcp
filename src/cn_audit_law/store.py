"""SQLite storage, pure-stdlib YAML loader, and ministry corpus compiler."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import paths
from .text_utils import cn2int, norm_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS laws (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bbbs TEXT UNIQUE,
    title TEXT,
    title_norm TEXT,
    level TEXT,
    org TEXT,
    gbrq TEXT,
    sxrq TEXT,
    sxx INTEGER,
    status TEXT,
    docno TEXT,
    docx_path TEXT,
    detail_url TEXT,
    fetched_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_laws_norm ON laws(title_norm);
CREATE INDEX IF NOT EXISTS idx_laws_level ON laws(level);
CREATE INDEX IF NOT EXISTS idx_laws_docno ON laws(docno);
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    law_id INTEGER,
    num TEXT,
    num_int INTEGER,
    num_suffix TEXT,
    chapter TEXT,
    text TEXT,
    ord INTEGER,
    FOREIGN KEY(law_id) REFERENCES laws(id)
);
CREATE INDEX IF NOT EXISTS idx_art_law ON articles(law_id);
CREATE INDEX IF NOT EXISTS idx_art_law_num ON articles(law_id, num_int);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

STATUS_TO_SXX = {"已废止": 1, "已修改": 2, "现行有效": 3, "尚未生效": 4}
SXX_VALID = 3


def open_db(path: Optional[Path | str] = None, readonly: bool = False) -> sqlite3.Connection:
    """Open audit_laws.db in DELETE journal mode for cross-platform safety."""
    target = Path(path) if path else paths.db_path()
    if readonly:
        if not target.exists():
            raise FileNotFoundError(f"Database not found: {target}")
        con = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        return con
    target.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(target), timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=DELETE")
    con.execute("PRAGMA busy_timeout=15000")
    con.executescript(SCHEMA)
    return con


def _strip_inline_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _unquote(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        return inner.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("''", "'")
    return s


def _split_kv(text: str) -> Tuple[str, str]:
    """Split 'key: value' respecting quoted keys."""
    in_single = False
    in_double = False
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1].isspace():
                return _unquote(text[:idx]), text[idx + 1:].strip()
    raise ValueError(f"Invalid YAML mapping line: {text}")


def _parse_yaml_stdlib(raw_text: str) -> Dict[str, Any]:
    """Pure-stdlib YAML subset parser supporting nested dicts and string lists."""
    tokens: List[Tuple[int, str]] = []
    for raw_ln in raw_text.splitlines():
        cleaned = _strip_inline_comment(raw_ln.rstrip("\r\n"))
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, cleaned.strip()))

    def parse_block(idx: int, min_indent: int) -> Tuple[Any, int]:
        if idx >= len(tokens):
            return {}, idx
        if tokens[idx][1].startswith("- "):
            arr: List[Any] = []
            list_indent = tokens[idx][0]
            while idx < len(tokens) and tokens[idx][0] == list_indent and tokens[idx][1].startswith("- "):
                item_val = tokens[idx][1][2:].strip()
                arr.append(_unquote(item_val))
                idx += 1
            return arr, idx

        mapping: Dict[str, Any] = {}
        map_indent = tokens[idx][0]
        while idx < len(tokens):
            ind, content = tokens[idx]
            if ind < min_indent or ind < map_indent:
                break
            if ind > map_indent:
                break
            if content.startswith("- "):
                break
            k, v = _split_kv(content)
            idx += 1
            if v == "":
                if idx < len(tokens) and tokens[idx][0] > map_indent:
                    child, idx = parse_block(idx, tokens[idx][0])
                    mapping[k] = child
                else:
                    mapping[k] = {}
            else:
                mapping[k] = _unquote(v)
        return mapping, idx

    parsed, _ = parse_block(0, 0)
    return parsed if isinstance(parsed, dict) else {}


def load_yaml_dict(path: Path | str) -> Dict[str, Any]:
    """Load a YAML mapping file using PyYAML if available, else pure stdlib parser."""
    p = Path(path)
    if not p.exists():
        return {}
    raw_text = p.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(raw_text)
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return _parse_yaml_stdlib(raw_text)


def load_patches(path: Optional[Path | str] = None) -> Dict[str, Dict[str, Dict[str, str]]]:
    raw = load_yaml_dict(path or paths.patches_path())
    out: Dict[str, Dict[str, Dict[str, str]]] = {}
    for k, v in raw.items():
        if isinstance(v, dict):
            out[norm_name(str(k))] = {
                str(ak): {str(pk): str(pv) for pk, pv in av.items()}
                for ak, av in v.items()
                if isinstance(av, dict)
            }
    return out


def load_aliases(path: Optional[Path | str] = None) -> Dict[str, str]:
    raw = load_yaml_dict(path or paths.aliases_path())
    return {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}


def load_traps(path: Optional[Path | str] = None) -> Dict[str, str]:
    raw = load_yaml_dict(path or paths.traps_path())
    return {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}


def load_domains(path: Optional[Path | str] = None) -> Dict[str, Dict[str, Any]]:
    raw = load_yaml_dict(path or paths.domains_path())
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def get_patch(
    patches: Dict[str, Dict[str, Dict[str, str]]],
    title: str,
    num_int: Optional[int],
) -> Optional[Dict[str, str]]:
    n = norm_name(title)
    law_p = patches.get(n)
    if not law_p:
        short = re.sub(r"^中华人民共和国", "", n)
        law_p = patches.get(short)
    if not law_p:
        return None
    if "__ALL__" in law_p:
        return law_p["__ALL__"]
    if num_int is not None and str(num_int) in law_p:
        return law_p[str(num_int)]
    return None


def _parse_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text
    meta_lines = "\n".join(lines[1:end_idx])
    meta_raw = _parse_yaml_stdlib(meta_lines)
    meta = {str(k): str(v) for k, v in meta_raw.items()}
    body = "\n".join(lines[end_idx + 1:])
    return meta, body


def _parse_corpus_markdown(md_text: str) -> Tuple[Dict[str, str], List[Dict[str, Any]]]:
    meta, body = _parse_frontmatter(md_text)
    chapter = ""
    articles: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None

    for line in body.splitlines():
        s = line.strip()
        if s.startswith("# ") and not s.startswith("## "):
            continue
        if s.startswith("### "):
            chapter = s[4:].strip()
            continue
        if s.startswith("## "):
            if cur is not None:
                cur["text"] = cur["text"].strip()
                articles.append(cur)
            num_str = s[3:].strip()
            m_art = re.match(r"^第([一二三四五六七八九十百千万零〇两\d]+)[条款项]?(之[一二三四五六七八九十]+)?$", num_str)
            if m_art:
                ni = cn2int(m_art.group(1))
                suf = m_art.group(2) or ""
            else:
                ni, suf = None, ""
            cur = {
                "num": num_str,
                "num_int": ni,
                "suffix": suf,
                "chapter": chapter,
                "text": "",
            }
            continue
        if cur is not None:
            cur["text"] = (cur["text"] + "\n" + line) if cur["text"] else line

    if cur is not None:
        cur["text"] = cur["text"].strip()
        articles.append(cur)
    return meta, articles


def compile_corpus(con: sqlite3.Connection, corpus_path: Optional[Path | str] = None) -> int:
    """Compile curated Markdown regulations in corpus/ministry_and_party/ into SQLite."""
    cdir = Path(corpus_path) if corpus_path else paths.corpus_dir()
    if not cdir.is_dir():
        return 0
    compiled = 0
    for md_file in sorted(cdir.glob("*.md")):
        meta, arts = _parse_corpus_markdown(md_file.read_text(encoding="utf-8"))
        title = meta.get("title") or md_file.stem
        if not arts:
            continue
        docno = meta.get("docno", "")
        gbrq = meta.get("gbrq", "")
        sxrq = meta.get("sxrq", "")
        status = meta.get("status", "现行有效") or "现行有效"
        sxx = STATUS_TO_SXX.get(status, SXX_VALID)
        bbbs = meta.get("bbbs") or (
            "official-" + hashlib.sha1((norm_name(title) + "|" + docno + "|" + gbrq).encode("utf-8")).hexdigest()[:16]
        )
        con.execute("DELETE FROM articles WHERE law_id IN (SELECT id FROM laws WHERE bbbs=?)", (bbbs,))
        con.execute("DELETE FROM laws WHERE bbbs=?", (bbbs,))
        cur = con.execute(
            "INSERT INTO laws(bbbs,title,title_norm,level,org,gbrq,sxrq,sxx,status,docno,docx_path,detail_url,fetched_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                bbbs,
                title,
                norm_name(title),
                meta.get("level", "部门规章") or "部门规章",
                meta.get("org", ""),
                gbrq or None,
                sxrq or None,
                sxx,
                status,
                docno,
                None,
                meta.get("source_url", ""),
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        lid = cur.lastrowid
        for idx, a in enumerate(arts):
            con.execute(
                "INSERT INTO articles(law_id,num,num_int,num_suffix,chapter,text,ord) VALUES(?,?,?,?,?,?,?)",
                (lid, a["num"], a["num_int"], a["suffix"], a["chapter"], a["text"], idx),
            )
        compiled += 1
    con.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('updated',?)", (datetime.now().strftime("%Y-%m-%d %H:%M"),))
    con.commit()
    return compiled
