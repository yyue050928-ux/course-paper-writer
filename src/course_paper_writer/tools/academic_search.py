"""Async academic literature retrieval & DOI verification (OpenAlex, CrossRef, arXiv, Semantic Scholar)."""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from typing import Any

import httpx

from course_paper_writer.state import CitationStyle


def _reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        for pos in positions:
            pairs.append((pos, word))
    pairs.sort(key=lambda x: x[0])
    return " ".join(w for _, w in pairs)[:700]


def format_citation(item: dict[str, Any], style: CitationStyle = "gbt7714") -> str:
    authors: list[str] = item.get("authors") or []
    title: str = (item.get("title") or "Untitled").strip().rstrip(".")
    year = item.get("year")
    venue: str = (item.get("venue") or "").strip()
    volume: str = str(item.get("volume") or "").strip()
    issue: str = str(item.get("issue") or "").strip()
    pages: str = str(item.get("pages") or "").strip()
    doi: str = (item.get("doi") or "").strip()
    doc_type: str = item.get("doc_type") or "J"

    if style == "apa":
        auth_str = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "") if authors else "Unknown Author"
        parts = [f"{auth_str} ({year or 'n.d.'}). {title}."]
        if venue:
            v_str = f"*{venue}*"
            if volume:
                v_str += f", {volume}" + (f"({issue})" if issue else "")
            if pages:
                v_str += f", {pages}"
            parts.append(v_str + ".")
        if doi:
            parts.append(f"https://doi.org/{doi}")
        return " ".join(parts)

    if style == "ieee":
        auth_str = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "") if authors else "Unknown Author"
        parts = [f'{auth_str}, "{title},"']
        if venue:
            parts.append(f"*{venue}*,")
        if volume:
            parts.append(f"vol. {volume},")
        if issue:
            parts.append(f"no. {issue},")
        if pages:
            parts.append(f"pp. {pages},")
        if year:
            parts.append(f"{year}.")
        if doi:
            parts.append(f"doi: {doi}.")
        return " ".join(parts)

    # Default: GB/T 7714-2015
    if not authors:
        auth_str = "佚名"
    elif len(authors) > 3:
        auth_str = ", ".join(authors[:3]) + ", 等"
    else:
        auth_str = ", ".join(authors)

    tail = f"{venue}, {year}" if venue and year else (venue or str(year or ""))
    if volume:
        tail += f", {volume}" + (f"({issue})" if issue else "")
    elif issue:
        tail += f"({issue})"
    if pages:
        tail += f": {pages}"
    citation = f"{auth_str}. {title}[{doc_type}]. {tail}." if tail else f"{auth_str}. {title}[{doc_type}]."
    if doi:
        citation += f" DOI: {doi}."
    return citation


async def _fetch_crossref_doi(client: httpx.AsyncClient, doi: str) -> dict[str, Any] | None:
    clean_doi = doi.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/").removeprefix("doi:").strip()
    resp = await client.get(f"https://api.crossref.org/works/{clean_doi}")
    if resp.status_code != 200:
        return None
    msg = resp.json().get("message") or {}
    return _normalize_crossref_item(msg)


def _normalize_crossref_item(msg: dict[str, Any]) -> dict[str, Any]:
    authors = [
        " ".join(p for p in [a.get("given", ""), a.get("family", "")] if p).strip()
        for a in (msg.get("author") or [])
    ]
    titles = msg.get("title") or []
    venues = msg.get("container-title") or []
    date_parts = (
        (msg.get("published-print") or {}).get("date-parts")
        or (msg.get("published-online") or {}).get("date-parts")
        or (msg.get("issued") or {}).get("date-parts")
        or [[None]]
    )
    year = date_parts[0][0] if date_parts and date_parts[0] else None
    item_type = msg.get("type", "")
    doc_type = "C" if "proceedings" in item_type else ("M" if "book" in item_type else "J")
    return {
        "title": titles[0] if titles else "",
        "authors": [a for a in authors if a],
        "year": year,
        "venue": venues[0] if venues else "",
        "volume": msg.get("volume", ""),
        "issue": msg.get("issue", ""),
        "pages": msg.get("page", ""),
        "doi": msg.get("DOI", ""),
        "doc_type": doc_type,
        "cited_by_count": msg.get("is-referenced-by-count"),
        "abstract": "",
        "provider": "crossref",
    }


async def _search_openalex(
    client: httpx.AsyncClient,
    query: str,
    year_from: int | None,
    year_to: int | None,
    limit: int,
    email: str,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"search": query, "per-page": limit}
    filters: list[str] = []
    if year_from:
        filters.append(f"from_publication_date:{year_from}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{year_to}-12-31")
    if filters:
        params["filter"] = ",".join(filters)
    if email:
        params["mailto"] = email

    resp = await client.get("https://api.openalex.org/works", params=params)
    resp.raise_for_status()
    results = []
    for w in resp.json().get("results") or []:
        authors = [
            (a.get("author") or {}).get("display_name", "")
            for a in (w.get("authorships") or [])
        ]
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        biblio = w.get("biblio") or {}
        pages = ""
        if biblio.get("first_page"):
            pages = f"{biblio['first_page']}-{biblio['last_page']}" if biblio.get("last_page") else str(biblio["first_page"])
        doi_raw = w.get("doi") or ""
        doi = doi_raw.removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        wtype = w.get("type", "")
        doc_type = "C" if "proceedings" in wtype else ("M" if "book" in wtype else "J")
        results.append(
            {
                "title": w.get("display_name") or w.get("title") or "",
                "authors": [a for a in authors if a],
                "year": w.get("publication_year"),
                "venue": src.get("display_name") or "",
                "volume": biblio.get("volume") or "",
                "issue": biblio.get("issue") or "",
                "pages": pages,
                "doi": doi,
                "doc_type": doc_type,
                "cited_by_count": w.get("cited_by_count"),
                "abstract": _reconstruct_openalex_abstract(w.get("abstract_inverted_index")),
                "provider": "openalex",
            }
        )
    return results


async def _search_crossref(
    client: httpx.AsyncClient,
    query: str,
    year_from: int | None,
    year_to: int | None,
    limit: int,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"query": query, "rows": limit}
    filters: list[str] = []
    if year_from:
        filters.append(f"from-pub-date:{year_from}")
    if year_to:
        filters.append(f"until-pub-date:{year_to}")
    if filters:
        params["filter"] = ",".join(filters)
    resp = await client.get("https://api.crossref.org/works", params=params)
    resp.raise_for_status()
    items = (resp.json().get("message") or {}).get("items") or []
    return [_normalize_crossref_item(m) for m in items]


async def _search_arxiv(client: httpx.AsyncClient, query: str, limit: int) -> list[dict[str, Any]]:
    params = {"search_query": f"all:{query}", "start": 0, "max_results": limit}
    resp = await client.get("https://export.arxiv.org/api/query", params=params)
    resp.raise_for_status()
    root = ET.fromstring(resp.text)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    results: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").replace("\n", " ").strip()
        summary = (entry.findtext("a:summary", default="", namespaces=ns) or "").replace("\n", " ").strip()[:600]
        published = entry.findtext("a:published", default="", namespaces=ns) or ""
        year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
        authors = [a.findtext("a:name", default="", namespaces=ns) or "" for a in entry.findall("a:author", ns)]
        entry_id = entry.findtext("a:id", default="", namespaces=ns) or ""
        arxiv_id = entry_id.rsplit("/", 1)[-1]
        results.append(
            {
                "title": title,
                "authors": [a for a in authors if a],
                "year": year,
                "venue": f"arXiv preprint arXiv:{arxiv_id}" if arxiv_id else "arXiv",
                "volume": "",
                "issue": "",
                "pages": "",
                "doi": f"10.48550/arXiv.{arxiv_id.split('v')[0]}" if arxiv_id else "",
                "doc_type": "EB/OL",
                "cited_by_count": None,
                "abstract": summary,
                "provider": "arxiv",
            }
        )
    return results


async def _search_semantic_scholar(
    client: httpx.AsyncClient,
    query: str,
    year_from: int | None,
    year_to: int | None,
    limit: int,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "query": query,
        "limit": limit,
        "fields": "title,authors,year,venue,externalIds,citationCount,abstract",
    }
    if year_from or year_to:
        params["year"] = f"{year_from or ''}-{year_to or ''}"
    resp = await client.get("https://api.semanticscholar.org/graph/v1/paper/search", params=params)
    resp.raise_for_status()
    out: list[dict[str, Any]] = []
    for p in resp.json().get("data") or []:
        ext = p.get("externalIds") or {}
        out.append(
            {
                "title": p.get("title") or "",
                "authors": [a.get("name", "") for a in (p.get("authors") or []) if a.get("name")],
                "year": p.get("year"),
                "venue": p.get("venue") or "",
                "volume": "",
                "issue": "",
                "pages": "",
                "doi": ext.get("DOI") or "",
                "doc_type": "J",
                "cited_by_count": p.get("citationCount"),
                "abstract": (p.get("abstract") or "")[:600],
                "provider": "semantic_scholar",
            }
        )
    return out


async def search_academic_literature(
    *,
    query: str,
    sources: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 8,
    verify_doi: str | None = None,
    citation_style: CitationStyle = "gbt7714",
    contact_email: str = "",
) -> dict[str, Any]:
    """Query free academic APIs, deduplicate, and return citation-formatted results."""
    selected = sources or ["openalex", "crossref"]
    headers = {
        "User-Agent": (
            f"course-paper-writer/0.1 (mailto:{contact_email})"
            if contact_email
            else "course-paper-writer/0.1"
        )
    }

    notices: list[str] = []
    async with httpx.AsyncClient(timeout=15.0, headers=headers, follow_redirects=True) as client:
        if verify_doi:
            try:
                verified = await _fetch_crossref_doi(client, verify_doi)
                if verified is None:
                    return {"ok": False, "error": f"CrossRef 未检索到 DOI: {verify_doi}，请核对 DOI 是否存在。"}
                verified["formatted_citation"] = format_citation(verified, citation_style)
                return {"ok": True, "mode": "verify_doi", "results": [verified], "notices": notices}
            except Exception as exc:
                return {"ok": False, "error": f"DOI 核验请求失败：{exc}"}

        tasks: list[tuple[str, Any]] = []
        per_source = max(3, min(limit, 10))
        for src in selected:
            if src == "openalex":
                tasks.append((src, _search_openalex(client, query, year_from, year_to, per_source, contact_email)))
            elif src == "crossref":
                tasks.append((src, _search_crossref(client, query, year_from, year_to, per_source)))
            elif src == "arxiv":
                tasks.append((src, _search_arxiv(client, query, per_source)))
            elif src == "semantic_scholar":
                tasks.append((src, _search_semantic_scholar(client, query, year_from, year_to, per_source)))
            elif src == "cnki":
                notices.append("CNKI（知网）无免费公开检索 API；已自动跳过，如需精准引用中文知网文献请上传导出的 PDF 或 BibTeX，或参考 OpenAlex 收录的中文期刊记录。")

        gathered = await asyncio.gather(*(coro for _, coro in tasks), return_exceptions=True)

    merged: list[dict[str, Any]] = []
    seen_doi: set[str] = set()
    seen_title: set[str] = set()

    for (src_name, _), outcome in zip(tasks, gathered, strict=False):
        if isinstance(outcome, Exception):
            notices.append(f"{src_name} 检索暂时不可用：{outcome}")
            continue
        for item in outcome:
            title = (item.get("title") or "").strip()
            if not title:
                continue
            yr = item.get("year")
            if year_from and yr and yr < year_from:
                continue
            if year_to and yr and yr > year_to:
                continue
            doi_key = (item.get("doi") or "").strip().lower()
            title_key = title.lower()
            if (doi_key and doi_key in seen_doi) or title_key in seen_title:
                continue
            if doi_key:
                seen_doi.add(doi_key)
            seen_title.add(title_key)
            item["formatted_citation"] = format_citation(item, citation_style)
            merged.append(item)

    merged.sort(key=lambda x: (x.get("cited_by_count") or 0, x.get("year") or 0), reverse=True)
    final = merged[:limit]
    return {
        "ok": True,
        "query": query,
        "count": len(final),
        "results": final,
        "notices": notices,
    }
