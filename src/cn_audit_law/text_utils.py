"""Chinese legal text normalization, article parsing, and citation extraction."""

from __future__ import annotations

import io
import os
import re
import subprocess
import zipfile
from typing import Dict, List, Optional, Tuple

CN_NUM = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
CN_UNIT = {"十": 10, "百": 100, "千": 1000, "万": 10000}

GENERIC_NAMES = {
    "规定", "办法", "条例", "通知", "意见", "决定", "准则", "细则",
    "规定(试行)", "办法(试行)", "条例(草案)",
}

LAW_WORDS = (
    "法", "条例", "办法", "规定", "规则", "细则", "决定", "通知",
    "意见", "解释", "批复", "准则", "纲要", "法典",
)

NOT_LAW = (
    "取证单", "底稿", "记录", "合同", "协议", "函件", "报告", "清单",
    "台账", "凭证", "发票", "方案", "纪要", "承诺书", "证明", "批复文件",
    "中标通知书", "施工图", "预算书", "结算书", "招标文件", "投标文件",
)

STOP_FOOTER_PATTERN = re.compile(
    r"^(相关链接|相关文章|相关解读|相关稿件|相关网站|扫一扫|版权所有|打印本页|字号|分享到|网站地图|关闭窗口|责任编辑"
    r"|【\s*大\s*中\s*小|主办单位|链接：|中国政府网\s*\||全国人民代表大会|国务院部门网站|中国铁路客户服务中心"
    r"|联系我们\s*\||对口支援|中央国家机关|发布日期[:：]|附件\s*[:：]?\s*[1１一]?[\.、]?)"
)


def cn2int(s: Optional[str]) -> Optional[int]:
    """Convert Chinese or Arabic numeral string to integer."""
    s = (s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s.startswith("十"):
        s = "一" + s
    total, section, num = 0, 0, 0
    for ch in s:
        if ch in CN_NUM:
            num = CN_NUM[ch]
        elif ch in CN_UNIT:
            unit = CN_UNIT[ch]
            if num == 0:
                num = 1
            section += num * unit
            num = 0
        else:
            return None
    return total + section + num


def norm_name(s: Optional[str]) -> str:
    """Normalize a Chinese statute title or alias for matching."""
    if not s:
        return ""
    s = s.strip()
    for a, b in (
        ("《", ""), ("》", ""), ("〈", ""), ("〉", ""),
        ("（", "("), ("）", ")"), ("　", ""), (" ", ""),
        ("\t", ""), ("\n", ""), ("\u3000", ""), ("――", "——"),
    ):
        s = s.replace(a, b)
    return s


def norm_text(s: Optional[str]) -> str:
    """Strip punctuation and whitespace for exact/excerpt quote verification."""
    if not s:
        return ""
    drop = set(" \t\r\n\u3000，,。.；;：:、（）()《》〈〉“”\"'‘’「」—－-…·")
    return "".join(ch for ch in s if ch not in drop)


def strip_tag(s: Optional[str]) -> str:
    return re.sub(r"<[^>]+>", "", s or "")


def read_docx_bytes(data: bytes) -> List[str]:
    """Extract non-empty paragraphs from docx bytes using stdlib zipfile."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return [ln.strip() for ln in xml.splitlines() if ln.strip()]


def read_docx_file(path: str) -> List[str]:
    with open(path, "rb") as fp:
        return read_docx_bytes(fp.read())


def extract_lines(path: str) -> List[str]:
    """Read lines from .docx, .txt, .md, and optionally .doc/.wps/.pdf."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return read_docx_file(path)
    if ext in (".txt", ".md"):
        with open(path, encoding="utf-8", errors="ignore") as fp:
            return fp.read().splitlines()
    if ext in (".doc", ".wps"):
        try:
            r = subprocess.run(["textutil", "-convert", "txt", "-stdout", path], capture_output=True, text=True)
            if r.returncode == 0:
                return r.stdout.splitlines()
        except FileNotFoundError:
            pass
        raise RuntimeError(f"Cannot parse {ext} on this platform without textutil")
    if ext == ".pdf":
        try:
            r = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True)
            if r.returncode == 0:
                return r.stdout.splitlines()
        except FileNotFoundError:
            pass
        raise RuntimeError("Cannot parse .pdf without pdftotext")
    raise ValueError(f"Unsupported document extension: {ext}")


def read_document(path: str) -> str:
    return "\n".join(extract_lines(path))


def parse_articles(paragraphs: List[str], allow_sections: bool = False) -> Tuple[str, List[Dict]]:
    """Parse paragraphs into structured statute articles or numbered notice items."""
    paras = [p.strip() for p in paragraphs if p and p.strip()]
    paras = [p for p in paras if not p.startswith("SOURCE_URL:")]

    pat = re.compile(
        r"^第([一二三四五六七八九十百千万零〇两\d]+)条(之[一二三四五六七八九十]+)?"
        r"(?:[\s\u3000\u2002\u2003：:、]+|(?![及、和至所称规定的与或，。；]))(.*)$"
    )
    start = None
    for i, p in enumerate(paras):
        if pat.match(p):
            if i > 0 and "目录" in "".join(paras[max(0, i - 5):i]) and len(p) < 16:
                continue
            start = i
            break

    if start is not None:
        chapter = ""
        for j in range(start - 1, -1, -1):
            if re.match(r"^第[一二三四五六七八九十]+章", paras[j]):
                chapter = paras[j]
                break
        arts: List[Dict] = []
        cur: Optional[Dict] = None
        for p in paras[start:]:
            if STOP_FOOTER_PATTERN.match(p):
                break
            mch = re.match(r"^(第[一二三四五六七八九十]+[章编节][\s\u3000]*\S.*)$", p)
            if mch and len(p) < 42:
                chapter = p
                continue
            m = pat.match(p)
            if m:
                ni = cn2int(m.group(1))
                if cur is not None and ni == 1 and len(arts) >= 5:
                    break
                if cur:
                    arts.append(cur)
                num, suffix, rest = m.group(1), m.group(2) or "", m.group(3).strip()
                cur = {
                    "num": f"第{num}条{suffix}",
                    "num_int": ni,
                    "suffix": suffix,
                    "chapter": chapter,
                    "text": rest,
                }
            elif cur is not None:
                cur["text"] = (cur["text"] + "\n" + p) if cur["text"] else p
        if cur:
            arts.append(cur)
        if arts:
            return "", arts

    if not allow_sections:
        return "", []

    sec_pat = re.compile(r"^([一二三四五六七八九十]+)、[\s\u3000]*(.+)$")
    arts = []
    cur = None
    for p in paras:
        if re.match(r"^(相关链接|扫一扫|版权所有|打印本页|字号|分享到|网站地图|关闭窗口|责任编辑)", p):
            break
        m = sec_pat.match(p)
        if m:
            if cur:
                arts.append(cur)
            cn = m.group(1)
            cur = {
                "num": f"第{cn}项",
                "num_int": cn2int(cn),
                "suffix": "",
                "chapter": "正文",
                "text": p,
            }
        elif cur is not None:
            cur["text"] = cur["text"] + "\n" + p
    if cur:
        arts.append(cur)
    return "", arts


def quote_matches(quote: str, text: str) -> Tuple[bool, str]:
    """Check whether quote matches official article text verbatim or by ellipsis segments."""
    q, t = norm_text(quote), norm_text(text)
    if not q:
        return False, "空引文"
    if q in t:
        return True, "逐字一致"
    frags = [norm_text(f) for f in re.split(r"[…]+|\.{3,}", quote)]
    frags = [f for f in frags if len(f) >= 4]
    if len(frags) >= 2:
        pos, ok = 0, True
        for f in frags:
            idx = t.find(f, pos)
            if idx < 0:
                ok = False
                break
            pos = idx + len(f)
        if ok:
            return True, "节引一致"
    return False, "不符"


def is_law_like(name: str) -> bool:
    if any(k in name for k in NOT_LAW):
        return False
    return any(name.endswith(k) or (k in name and len(name) < 42) for k in LAW_WORDS)


def extract_citations(text: str) -> List[Dict]:
    """Extract statute citations (name, article number, optional quote) from Chinese text."""
    out: List[Dict] = []
    ms = list(re.finditer(r"《([^》]{2,60})》", text))
    num_pat = r"[一二三四五六七八九十百千万零〇两\d]+"
    for i, m in enumerate(ms):
        name = m.group(1).strip()
        if not is_law_like(name):
            continue
        seg_end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        region = text[m.end():min(seg_end, m.end() + 450)]
        first_nl = region.find("\n")
        if first_nl > 0 and "第" not in region[:first_nl]:
            region = region[:first_nl]
        art_matches = list(re.finditer(r"第(" + num_pat + r")条(之[一二三四五六七八九十]+)?", region))
        if not art_matches:
            out.append({"name": name, "num": "", "num_int": None, "quote": ""})
            continue
        for idx, am in enumerate(art_matches):
            if idx > 0:
                between = region[art_matches[idx - 1].end():am.start()]
                if "。" in between and len(between) > 120:
                    break
            num_str = f"第{am.group(1)}条{am.group(2) or ''}"
            ni = cn2int(am.group(1))
            before = region[:am.start()]
            nxt_pos = art_matches[idx + 1].start() if idx + 1 < len(art_matches) else len(region)
            after = region[am.end():nxt_pos]
            quote = ""
            if re.search(r"[「“\"][^」”\"]*$", before):
                cm = re.match(r"[\s\u3000，,、：:]*([^」”\"]{6,320})", after)
                if cm:
                    quote = cm.group(1).strip().rstrip("。，；")
            else:
                qm = re.search(r"^[^。；\n]{0,30}?[「“\"]([^」”\"]{6,320})[」”\"]", after)
                if qm:
                    quote = qm.group(1).strip().rstrip("。，；")
            out.append({"name": name, "num": num_str, "num_int": ni, "quote": quote})

    seen = set()
    uniq: List[Dict] = []
    for x in out:
        k = (norm_name(x["name"]), x["num"], norm_text(x["quote"]))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    return uniq
