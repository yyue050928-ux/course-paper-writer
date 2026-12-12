"""Multi-source field-level reference cross-verifier (inspired by nature-ref-verifier)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from course_paper_writer.state import CitationStyle, VerificationStatus
from course_paper_writer.tools.academic_search import (
    _fetch_crossref_doi,
    _search_crossref,
    _search_openalex,
    format_citation,
)

_DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
_YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_PAGES_RE = re.compile(r"(?:pp?\.\s*|:\s*)(\d{1,6}\s*[-–—]\s*\d{1,6})")
_VOL_ISSUE_RE = re.compile(r"\b(\d{1,4})\s*\((\d{1,4})\)")
_STOPWORDS = frozenset({"the", "of", "and", "in", "on", "for", "to", "a", "an", "with", "by", "from", "using", "based"})


def _clean_doi(raw: str) -> str:
    m = _DOI_RE.search(raw or "")
    if not m:
        return ""
    return m.group(0).rstrip(".,;)]}")


def _title_tokens(title: str) -> set[str]:
    words = re.findall(r"[a-z0-9\u4e00-\u9fa5]{2,}", (title or "").lower())
    return {w for w in words if w not in _STOPWORDS}


def _title_similarity(a: str, b: str) -> float:
    ta = _title_tokens(a)
    tb = _title_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def _surname(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z\u4e00-\u9fa5\s-]", " ", (name or "").strip())
    parts = [p for p in cleaned.split() if p]
    if not parts:
        return ""
    # Handle "Zhang, San" or "Zhang S" vs "San Zhang"
    if "," in (name or ""):
        return parts[0].lower()
    if any("\u4e00" <= ch <= "\u9fa5" for ch in parts[0]):
        return parts[0].lower()
    if len(parts) >= 2 and len(parts[-1]) == 1:
        return parts[0].lower()
    return parts[-1].lower()


def _parse_page_span(pages: str) -> tuple[int, int] | None:
    if not pages:
        return None
    m = re.search(r"(\d+)\s*[-–—]\s*(\d+)", str(pages))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def parse_raw_citation(raw: str) -> dict[str, Any]:
    """Best-effort field extraction from a raw GB/T 7714 / APA / IEEE citation string."""
    text = (raw or "").strip()
    doi = _clean_doi(text)
    years = [int(y) for y in _YEAR_RE.findall(text)]
    year = years[-1] if years else None
    pages_m = _PAGES_RE.search(text)
    pages = re.sub(r"\s+", "", pages_m.group(1)).replace("–", "-").replace("—", "-") if pages_m else ""
    vol_m = _VOL_ISSUE_RE.search(text)
    volume = vol_m.group(1) if vol_m else ""
    issue = vol_m.group(2) if vol_m else ""

    # Strip leading [1] index
    body = re.sub(r"^\s*\[\d+\]\s*", "", text)
    authors: list[str] = []
    title = ""

    # Quoted title (IEEE style)
    quoted = re.search(r'["“]([^"”]{6,})["”]', body)
    if quoted:
        title = quoted.group(1).strip(" .,")
        prefix = body[: quoted.start()].strip(" ,.")
        if prefix:
            authors = [a.strip() for a in re.split(r",| and ", prefix) if a.strip()]
    else:
        # GB/T 7714 or dot-separated: Authors. Title[J]. Venue...
        segs = [s.strip() for s in re.split(r"\.\s+|\.\[", body) if s.strip()]
        if len(segs) >= 2:
            authors_raw = re.sub(r"\(\d{4}\)", "", segs[0]).strip(" ,")
            authors = [
                a.strip()
                for a in re.split(r",|，|、| and |&", authors_raw)
                if a.strip() and a.strip().lower() not in {"et al", "等"}
            ]
            title = re.sub(r"\[[A-Z/]+\]\s*$", "", segs[1]).strip(" .")
        elif segs:
            title = segs[0]

    return {
        "title": title,
        "authors": authors,
        "year": year,
        "doi": doi,
        "volume": volume,
        "issue": issue,
        "pages": pages,
    }


def compare_reference_fields(
    claimed: dict[str, Any],
    authoritative: dict[str, Any] | None,
    *,
    doi_not_found: bool = False,
    match_source: str = "",
) -> dict[str, Any]:
    """Compare claimed citation metadata against an authoritative record (CrossRef/OpenAlex)."""
    critical_issues: list[dict[str, str]] = []
    warning_issues: list[dict[str, str]] = []

    if doi_not_found and authoritative is None:
        critical_issues.append(
            {
                "field": "doi",
                "severity": "critical",
                "message": "提供的 DOI 在 CrossRef 返回 404，高度疑似错号或虚构 DOI。",
                "claimed": str(claimed.get("doi") or ""),
                "authoritative": "",
            }
        )
        return {
            "status": "needs_fix",
            "critical_issues": critical_issues,
            "warning_issues": warning_issues,
            "match_source": match_source or "crossref_doi",
        }

    if authoritative is None:
        return {
            "status": "unverifiable",
            "critical_issues": [],
            "warning_issues": [
                {
                    "field": "record",
                    "severity": "warning",
                    "message": "CrossRef 与 OpenAlex 均未检索到匹配记录（可能为中文知网/专著/内部讲义，请人工核对原文）。",
                    "claimed": str(claimed.get("title") or claimed.get("raw_citation") or ""),
                    "authoritative": "",
                }
            ],
            "match_source": "",
        }

    # 1. Title check
    c_title = str(claimed.get("title") or "").strip()
    a_title = str(authoritative.get("title") or "").strip()
    sim = _title_similarity(c_title, a_title) if (c_title and a_title) else 1.0
    if c_title and a_title and sim < 0.45:
        msg = (
            "DOI 张冠李戴：提供的 DOI 解析到了完全不同的论文标题。"
            if match_source == "crossref_doi"
            else "标题核心词与权威库记录显著不符。"
        )
        critical_issues.append(
            {
                "field": "title",
                "severity": "critical",
                "message": msg,
                "claimed": c_title,
                "authoritative": a_title,
            }
        )
    elif c_title and a_title and sim < 0.72:
        warning_issues.append(
            {
                "field": "title",
                "severity": "warning",
                "message": f"标题存在局部差异（词项重合度 {sim:.2f}），建议核对原文。",
                "claimed": c_title,
                "authoritative": a_title,
            }
        )

    # 2. DOI mismatch when matched by title
    c_doi = _clean_doi(str(claimed.get("doi") or "")).lower()
    a_doi = _clean_doi(str(authoritative.get("doi") or "")).lower()
    if c_doi and a_doi and c_doi != a_doi:
        critical_issues.append(
            {
                "field": "doi",
                "severity": "critical",
                "message": "DOI 与权威库记录不一致。",
                "claimed": c_doi,
                "authoritative": a_doi,
            }
        )
    elif doi_not_found and c_doi:
        critical_issues.append(
            {
                "field": "doi",
                "severity": "critical",
                "message": "原 DOI 无法解析（404），按标题匹配到权威记录，请核对并替换 DOI。",
                "claimed": c_doi,
                "authoritative": a_doi,
            }
        )

    # 3. First author & author order / missing authors
    c_authors = [str(a).strip() for a in (claimed.get("authors") or []) if str(a).strip()]
    a_authors = [str(a).strip() for a in (authoritative.get("authors") or []) if str(a).strip()]
    if c_authors and a_authors:
        c_first = _surname(c_authors[0])
        a_first = _surname(a_authors[0])
        a_surnames = {_surname(a) for a in a_authors}
        if c_first and a_first and c_first != a_first:
            if c_first in a_surnames:
                critical_issues.append(
                    {
                        "field": "authors",
                        "severity": "critical",
                        "message": "第一作者顺序颠倒（所写第一作者在权威记录中并非第一作者）。",
                        "claimed": ", ".join(c_authors[:4]),
                        "authoritative": ", ".join(a_authors[:4]),
                    }
                )
            else:
                critical_issues.append(
                    {
                        "field": "authors",
                        "severity": "critical",
                        "message": "第一作者姓名与权威库记录不匹配。",
                        "claimed": ", ".join(c_authors[:4]),
                        "authoritative": ", ".join(a_authors[:4]),
                    }
                )
        elif len(a_authors) >= 4 and len(c_authors) <= 2 and "et al" not in str(claimed.get("raw_citation") or "").lower() and "等" not in str(claimed.get("raw_citation") or ""):
            warning_issues.append(
                {
                    "field": "authors",
                    "severity": "warning",
                    "message": f"作者列表可能漏录（原稿 {len(c_authors)} 人，权威记录 {len(a_authors)} 人；GB/T 7714 超过 3 人需写前 3 人加“等”）。",
                    "claimed": ", ".join(c_authors),
                    "authoritative": ", ".join(a_authors[:5]),
                }
            )

    # 4. Publication year drift (volume year vs online/DOI year)
    c_year = claimed.get("year")
    a_year = authoritative.get("year")
    if c_year and a_year and int(c_year) != int(a_year):
        diff = abs(int(c_year) - int(a_year))
        if diff >= 3:
            critical_issues.append(
                {
                    "field": "year",
                    "severity": "critical",
                    "message": f"出版年份偏差较大（差 {diff} 年），请核对是否为不同论文或错录年份。",
                    "claimed": str(c_year),
                    "authoritative": str(a_year),
                }
            )
        else:
            warning_issues.append(
                {
                    "field": "year",
                    "severity": "warning",
                    "message": "年份存在 1–2 年漂移（常见于 Early Access 上线年与正式卷期年不一致，建议以正式卷期年为准）。",
                    "claimed": str(c_year),
                    "authoritative": str(a_year),
                }
            )

    # 5. Volume / issue / pages comparison
    c_vol = str(claimed.get("volume") or "").strip()
    a_vol = str(authoritative.get("volume") or "").strip()
    c_issue = str(claimed.get("issue") or "").strip()
    a_issue = str(authoritative.get("issue") or "").strip()
    if c_vol and a_vol and c_vol != a_vol:
        warning_issues.append(
            {
                "field": "volume",
                "severity": "warning",
                "message": "卷号与权威库不一致。",
                "claimed": c_vol,
                "authoritative": a_vol,
            }
        )
    if c_vol and not c_issue and a_issue:
        warning_issues.append(
            {
                "field": "issue",
                "severity": "warning",
                "message": "有卷无期，权威库包含期号。",
                "claimed": f"{c_vol} (缺期号)",
                "authoritative": f"{a_vol or c_vol}({a_issue})",
            }
        )

    c_pages = str(claimed.get("pages") or "").strip()
    a_pages = str(authoritative.get("pages") or "").strip()
    if c_pages and a_pages and c_pages != a_pages:
        cp = _parse_page_span(c_pages)
        ap = _parse_page_span(a_pages)
        if cp and ap:
            delta = max(abs(cp[0] - ap[0]), abs(cp[1] - ap[1]))
            if delta >= 5:
                critical_issues.append(
                    {
                        "field": "pages",
                        "severity": "critical",
                        "message": f"起止页码偏差较大（偏差 {delta} 页）。",
                        "claimed": c_pages,
                        "authoritative": a_pages,
                    }
                )
            else:
                warning_issues.append(
                    {
                        "field": "pages",
                        "severity": "warning",
                        "message": f"起止页码存在细微偏差（偏差 {delta} 页）。",
                        "claimed": c_pages,
                        "authoritative": a_pages,
                    }
                )
        elif c_pages.lower() != a_pages.lower():
            critical_issues.append(
                {
                    "field": "pages",
                    "severity": "critical",
                    "message": "页码或文章号与权威记录不符（注意检查字母与形近数字如 T/7、O/0）。",
                    "claimed": c_pages,
                    "authoritative": a_pages,
                }
            )

    status: VerificationStatus = (
        "needs_fix" if critical_issues else ("check_suggested" if warning_issues else "verified")
    )
    return {
        "status": status,
        "critical_issues": critical_issues,
        "warning_issues": warning_issues,
        "match_source": match_source,
    }


async def _verify_single_reference(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    entry: dict[str, Any],
    idx: int,
    citation_style: CitationStyle,
    contact_email: str,
) -> dict[str, Any]:
    raw_text = str(entry.get("raw_citation") or "").strip()
    parsed = parse_raw_citation(raw_text) if raw_text else {}
    claimed = {
        "ref_index": entry.get("ref_index") or idx,
        "raw_citation": raw_text,
        "title": str(entry.get("title") or parsed.get("title") or "").strip(),
        "authors": entry.get("authors") or parsed.get("authors") or [],
        "year": entry.get("year") or parsed.get("year"),
        "doi": _clean_doi(str(entry.get("doi") or parsed.get("doi") or "")),
        "volume": str(entry.get("volume") or parsed.get("volume") or "").strip(),
        "issue": str(entry.get("issue") or parsed.get("issue") or "").strip(),
        "pages": str(entry.get("pages") or parsed.get("pages") or "").strip(),
    }

    authoritative: dict[str, Any] | None = None
    match_source = ""
    doi_not_found = False

    async with sem:
        # Step 1: Cheapest & highest-precision check — direct CrossRef DOI resolution
        if claimed["doi"]:
            try:
                rec = await _fetch_crossref_doi(client, claimed["doi"])
                if rec is not None:
                    authoritative = rec
                    match_source = "crossref_doi"
                else:
                    doi_not_found = True
            except Exception:
                doi_not_found = True

        # Step 2: Fallback / title lookup across CrossRef + OpenAlex
        if authoritative is None and claimed["title"]:
            query_text = claimed["title"]
            try:
                cr_hits = await _search_crossref(client, query_text, None, None, 3)
            except Exception:
                cr_hits = []
            try:
                oa_hits = await _search_openalex(client, query_text, None, None, 3, contact_email)
            except Exception:
                oa_hits = []

            best_score = 0.0
            best_hit: dict[str, Any] | None = None
            best_src = ""
            for src_name, hits in (("crossref_search", cr_hits), ("openalex_search", oa_hits)):
                for h in hits:
                    sc = _title_similarity(claimed["title"], str(h.get("title") or ""))
                    if sc > best_score:
                        best_score = sc
                        best_hit = h
                        best_src = src_name
            if best_hit is not None and best_score >= 0.48:
                authoritative = best_hit
                match_source = best_src

    comparison = compare_reference_fields(
        claimed,
        authoritative,
        doi_not_found=doi_not_found,
        match_source=match_source,
    )

    corrected = (
        format_citation(authoritative, citation_style)
        if authoritative is not None
        else (raw_text or claimed["title"])
    )
    return {
        "ref_index": claimed["ref_index"],
        "status": comparison["status"],
        "match_source": comparison["match_source"],
        "claimed": claimed,
        "authoritative": authoritative,
        "critical_issues": comparison["critical_issues"],
        "warning_issues": comparison["warning_issues"],
        "corrected_citation": corrected,
    }


async def verify_references_batch(
    *,
    references: list[dict[str, Any]],
    citation_style: CitationStyle = "gbt7714",
    contact_email: str = "",
) -> dict[str, Any]:
    """Verify a batch of citations in parallel against CrossRef and OpenAlex."""
    if not references:
        return {"ok": False, "error": "请提供至少 1 条待核验的参考文献。"}

    headers = {
        "User-Agent": (
            f"course-paper-writer/0.2 (mailto:{contact_email})"
            if contact_email
            else "course-paper-writer/0.2"
        )
    }
    sem = asyncio.Semaphore(5)
    async with httpx.AsyncClient(timeout=15.0, headers=headers, follow_redirects=True) as client:
        tasks = [
            _verify_single_reference(client, sem, item, i, citation_style, contact_email)
            for i, item in enumerate(references[:30], 1)
        ]
        results = await asyncio.gather(*tasks)

    counts = {
        "verified": sum(1 for r in results if r["status"] == "verified"),
        "check_suggested": sum(1 for r in results if r["status"] == "check_suggested"),
        "needs_fix": sum(1 for r in results if r["status"] == "needs_fix"),
        "unverifiable": sum(1 for r in results if r["status"] == "unverifiable"),
    }
    return {
        "ok": True,
        "total": len(results),
        "summary": counts,
        "results": results,
    }
