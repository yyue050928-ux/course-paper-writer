"""Multi-source online textbook & e-book search and session material importer.

Supports both Mainland China textbooks (Chinese publishers, ISBN 978-7-*, full chapter TOC,
online Chinese e-book readers) and international textbooks / Open-Access monographs:
- WeRead (微信读书正版中文电子书检索与在线阅读直链, Mainland China direct connection)
- Douban Books (豆瓣读书中国大陆权威出版社、ISBN、出版年份、内容简介与完整章节目录 TOC)
- OpenAlex Books & Monographs (Open Access PDF links, DOI, concepts, abstracts)
- CrossRef Books & Monographs (authoritative publisher, ISBN, DOI, publication year)
- Google Books Public API & Open Library / Internet Archive (international e-books & previews)
- Optional Web Search enhancement (Tavily / Bocha) when configured by the user.
"""

from __future__ import annotations

import asyncio
import html
import ipaddress
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

MAX_EBOOK_PDF_BYTES = 15 * 1024 * 1024  # 15 MB cap matching session upload limit

_CN_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

_ACADEMIC_API_HEADERS = {
    "User-Agent": (
        "CoursePaperWriter/0.4 (Academic Textbook E-Book Resolver; "
        "+https://github.com/yyue050928-ux/course-paper-writer)"
    )
}


def _strip_book_brackets(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^[《〈「『\"'“‘\s]+|[》〉」』\"'”’\s]+$", "", cleaned)
    return cleaned.strip()


def _strip_edition_suffix(text: str) -> str:
    """Extract core book title without edition remarks, e.g. '计算机网络（第8版）' -> '计算机网络'."""
    cleaned = _strip_book_brackets(text)
    cleaned = re.sub(
        r"[（(\[\s]*(?:原书)?第\s*[0-9一二三四五六七八九十百]+\s*版[）)\]]*",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"[（(\[\s]*\d+(?:st|nd|rd|th)\s+ed(?:ition)?\.?[）)\]]*",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_match_key(text: str) -> str:
    cleaned = _strip_edition_suffix(text).lower()
    cleaned = re.sub(r"[（(][^）)]*(?:版|edition|ed\.|上下册|上册|下册)[^）)]*[）)]", "", cleaned)
    cleaned = re.sub(r"[\s\W_]+", "", cleaned, flags=re.UNICODE)
    return cleaned


def _clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", raw)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def _clean_author_name(raw: str) -> str:
    cleaned = _clean_html_text(raw)
    cleaned = re.sub(r"(?:编著|主编|著|编|译)\s*$", "", cleaned).strip()
    return cleaned or _clean_html_text(raw)


def _reconstruct_inverted_abstract(inv: dict[str, list[int]] | None) -> str:
    if not inv or not isinstance(inv, dict):
        return ""
    pairs: list[tuple[int, str]] = []
    for word, positions in inv.items():
        if isinstance(positions, list):
            for pos in positions:
                if isinstance(pos, int):
                    pairs.append((pos, word))
    if not pairs:
        return ""
    pairs.sort(key=lambda item: item[0])
    return " ".join(word for _, word in pairs).strip()


def format_book_citation(
    *,
    title: str,
    authors: list[str],
    publisher: str = "",
    year: int | None = None,
    isbn: str = "",
    style: str = "gbt7714",
) -> str:
    clean_title = _strip_book_brackets(title) or "未命名教材"
    clean_authors = [_clean_author_name(a) for a in authors if a and a.strip()]
    clean_authors = [a for a in clean_authors if a]
    clean_pub = (publisher or "").strip()
    yr = str(year) if year else "出版年不详"

    if style == "apa":
        author_part = ", ".join(clean_authors[:6]) if clean_authors else "Unknown Author"
        pub_part = f" {clean_pub}." if clean_pub else ""
        return f"{author_part} ({yr}). {clean_title}.{pub_part}".strip()

    if style == "ieee":
        author_part = ", ".join(clean_authors[:6]) if clean_authors else "Unknown Author"
        pub_part = f", {clean_pub}" if clean_pub else ""
        year_part = f", {year}" if year else ""
        return f"{author_part}, {clean_title}{pub_part}{year_part}.".strip()

    # Default GB/T 7714-2015 Monograph/Textbook [M]
    if clean_authors:
        author_part = ", ".join(clean_authors[:3])
        if len(clean_authors) > 3:
            author_part += ", 等"
    else:
        author_part = "佚名"

    pub_year_parts: list[str] = []
    if clean_pub:
        pub_year_parts.append(clean_pub)
    if year:
        pub_year_parts.append(str(year))
    tail = ", ".join(pub_year_parts)
    citation = f"{author_part}. {clean_title}[M]."
    if tail:
        citation = f"{citation} {tail}."
    if isbn:
        citation = f"{citation} ISBN {isbn}."
    return citation


def _sanitize_book_filename(text: str) -> str:
    cleaned = _strip_book_brackets(text)
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", cleaned)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._ ")
    return (cleaned[:60] or "textbook").strip("._ ")


def _is_safe_public_url(url: str) -> bool:
    """Reject local, loopback, private, link-local, or non-HTTP(S) URLs to prevent SSRF."""
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in {"http", "https"}:
            return False
        host = (parsed.hostname or "").strip().lower()
        if not host or host in {"localhost", "0.0.0.0"} or host.endswith(".local"):
            return False
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        if not infos:
            return False
        for info in infos:
            ip_str = info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                return False
        return True
    except Exception:
        return False


def _parse_douban_subject_html(sid: str, html_text: str, fallback_item: dict[str, Any]) -> dict[str, Any]:
    title = _clean_html_text(str(fallback_item.get("title") or ""))
    h1_m = re.search(r'<span[^>]+property="v:itemreviewed"[^>]*>(.*?)</span>', html_text, re.S)
    if h1_m:
        parsed_title = _clean_html_text(h1_m.group(1))
        if parsed_title:
            title = parsed_title

    authors: list[str] = []
    fallback_author = _clean_author_name(str(fallback_item.get("author_name") or ""))
    if fallback_author:
        authors = [a.strip() for a in re.split(r"[/、,，;；]", fallback_author) if a.strip()]

    publisher = ""
    year_int: int | None = None
    yr_fallback = str(fallback_item.get("year") or "").strip()
    if yr_fallback.isdigit() and len(yr_fallback) == 4:
        year_int = int(yr_fallback)
    isbn = ""
    series = ""

    m_info = re.search(r'<div[^>]+id="info"[^>]*>(.*?)</div>', html_text, re.S)
    if m_info:
        info_html = m_info.group(1)
        info_lines_raw = re.sub(r"<br\s*/?>", "\n", info_html, flags=re.I)
        for line in info_lines_raw.splitlines():
            plain = _clean_html_text(line)
            if not plain or (":" not in plain and "：" not in plain):
                continue
            key, _, val = plain.partition(":") if ":" in plain else plain.partition("：")
            key = key.strip()
            val = val.strip()
            if not val:
                continue
            if key in {"作者", "主编"} and not authors:
                authors = [_clean_author_name(x) for x in re.split(r"[/、]", val) if _clean_author_name(x)]
            elif key == "出版社":
                publisher = val
            elif key in {"出版年", "出版时间"}:
                ym = re.search(r"\b(19\d{2}|20\d{2})\b", val)
                if ym:
                    year_int = int(ym.group(1))
            elif key.upper() == "ISBN":
                isbn = re.sub(r"[^0-9Xx-]", "", val).upper()
            elif key == "丛书":
                series = val

        # Fallback regex extraction if <span class="pl"> layout had no <br> before ISBN/出版社
        if not publisher:
            pm = re.search(r"出版社:\s*</span>\s*(?:<a[^>]*>)?([^<\n]+)", info_html)
            if pm:
                publisher = _clean_html_text(pm.group(1))
        if not isbn:
            im = re.search(r"ISBN:\s*</span>\s*([0-9Xx-]{10,17})", info_html)
            if im:
                isbn = im.group(1).strip().upper()
        if not year_int:
            ym = re.search(r"出版(?:年|时间):\s*</span>\s*[^<\n]*?(19\d{2}|20\d{2})", info_html)
            if ym:
                year_int = int(ym.group(1))

    # Extract description (.intro)
    intro_blocks = re.findall(r'<div[^>]+class="intro"[^>]*>(.*?)</div>', html_text, re.S)
    description = ""
    for blk in intro_blocks:
        txt = _clean_html_text(blk)
        if txt and "(展开全部)" not in txt and len(txt) > len(description):
            description = txt
            break
    if not description and intro_blocks:
        description = _clean_html_text(intro_blocks[0])
    description = description[:750]

    # Extract textbook Table of Contents (#dir_{sid}_full or #dir_{sid}_short)
    toc_text = ""
    m_dir = re.search(rf'<div[^>]+id="dir_{re.escape(sid)}_full"[^>]*>(.*?)</div>', html_text, re.S)
    if not m_dir:
        m_dir = re.search(rf'<div[^>]+id="dir_{re.escape(sid)}_short"[^>]*>(.*?)</div>', html_text, re.S)
    if m_dir:
        raw_toc = re.sub(r"<br\s*/?>", "\n", m_dir.group(1), flags=re.I)
        raw_toc = re.sub(r"<[^>]+>", "", raw_toc)
        raw_toc = html.unescape(raw_toc)
        toc_lines = [
            ln.strip()
            for ln in raw_toc.splitlines()
            if ln.strip()
            and "· · ·" not in ln
            and "收起" not in ln
            and "更多" not in ln
        ]
        if toc_lines:
            toc_text = "\n".join(toc_lines[:260])[:9000]

    subjects = [series] if series else []
    detail_url = f"https://book.douban.com/subject/{sid}/"
    return {
        "title": title,
        "authors": authors[:6],
        "publisher": publisher,
        "year": year_int,
        "isbn": isbn,
        "doi": "",
        "pdf_url": "",
        "reader_url": detail_url,
        "ebook_status": "metadata_outline",
        "description": description,
        "toc": toc_text,
        "subjects": subjects,
        "source": "豆瓣读书",
    }


async def _search_douban_books(
    title: str,
    publisher: str,
    author: str,
    limit: int,
) -> list[dict[str, Any]]:
    """Search Mainland China textbooks via Douban Books suggest + concurrent subject detail parsing."""
    core_title = _strip_edition_suffix(title)
    queries: list[str] = [title]
    if core_title and core_title != title:
        queries.append(core_title)
    if author and core_title:
        queries.append(f"{core_title} {author}")

    async with httpx.AsyncClient(timeout=6.5, headers=_CN_BROWSER_HEADERS, follow_redirects=True) as client:
        suggest_tasks = [
            client.get("https://book.douban.com/j/subject_suggest", params={"q": q})
            for q in dict.fromkeys(queries)
        ]
        suggest_resps = await asyncio.gather(*suggest_tasks, return_exceptions=True)

        seen_ids: dict[str, dict[str, Any]] = {}
        for r in suggest_resps:
            if isinstance(r, httpx.Response) and r.status_code == 200:
                try:
                    arr = r.json()
                except Exception:
                    continue
                if isinstance(arr, list):
                    for it in arr:
                        sid = str(it.get("id") or "").strip()
                        if sid and it.get("type", "b") == "b" and sid not in seen_ids:
                            seen_ids[sid] = it
                        if len(seen_ids) >= max(5, min(limit, 7)):
                            break

        if not seen_ids:
            return []

        async def _fetch_detail(sid: str, item: dict[str, Any]) -> dict[str, Any]:
            try:
                resp = await client.get(f"https://book.douban.com/subject/{sid}/")
                if resp.status_code == 200 and resp.text:
                    return _parse_douban_subject_html(sid, resp.text, item)
            except Exception:
                pass
            yr = str(item.get("year") or "").strip()
            auth = _clean_author_name(str(item.get("author_name") or ""))
            return {
                "title": _clean_html_text(str(item.get("title") or title)),
                "authors": [auth] if auth else [],
                "publisher": "",
                "year": int(yr) if yr.isdigit() and len(yr) == 4 else None,
                "isbn": "",
                "doi": "",
                "pdf_url": "",
                "reader_url": f"https://book.douban.com/subject/{sid}/",
                "ebook_status": "metadata_outline",
                "description": "",
                "toc": "",
                "subjects": [],
                "source": "豆瓣读书",
            }

        detail_results = await asyncio.gather(
            *[_fetch_detail(sid, it) for sid, it in list(seen_ids.items())[:6]],
            return_exceptions=True,
        )

    out: list[dict[str, Any]] = []
    for res in detail_results:
        if isinstance(res, dict) and res.get("title"):
            out.append(res)
    return out


async def _search_weread_ebooks(
    title: str,
    publisher: str,
    author: str,
    limit: int,
) -> list[dict[str, Any]]:
    """Search Mainland China licensed Chinese e-books via WeRead (微信读书) global search."""
    core_title = _strip_edition_suffix(title)
    queries: list[str] = []
    if author and core_title:
        queries.append(f"{core_title} {author}")
    queries.append(title)
    if core_title and core_title != title:
        queries.append(core_title)

    norm_core = _normalize_match_key(core_title or title)
    out: list[dict[str, Any]] = []
    seen_book_ids: set[str] = set()

    async with httpx.AsyncClient(timeout=6.5, headers=_CN_BROWSER_HEADERS, follow_redirects=True) as client:
        tasks = [
            client.get(
                "https://weread.qq.com/web/search/global",
                params={"keyword": q, "maxIdx": 0, "count": min(max(limit + 3, 8), 15)},
            )
            for q in list(dict.fromkeys(queries))[:2]
        ]
        resps = await asyncio.gather(*tasks, return_exceptions=True)

    for resp in resps:
        if not isinstance(resp, httpx.Response) or resp.status_code != 200:
            continue
        try:
            books = resp.json().get("books") or []
        except Exception:
            continue

        for entry in books:
            bi = entry.get("bookInfo") or {}
            bid = str(bi.get("bookId") or "").strip()
            if not bid or bid in seen_book_ids:
                continue
            w_title = _clean_html_text(str(bi.get("title") or ""))
            if not w_title:
                continue

            # Filter completely unrelated keyword drift items
            norm_w = _normalize_match_key(w_title)
            if norm_core and len(norm_core) >= 2:
                char_hits = sum(1 for ch in set(norm_core) if ch in norm_w)
                if norm_core not in norm_w and norm_w not in norm_core and char_hits < max(2, len(set(norm_core)) // 2):
                    continue

            seen_book_ids.add(bid)
            raw_author = str(bi.get("author") or "").strip()
            authors = [_clean_author_name(x) for x in re.split(r"[/、,，\s]+", raw_author) if _clean_author_name(x)]
            pub = _clean_html_text(str(bi.get("publisher") or ""))
            pub_time = str(bi.get("publishTime") or "")
            ym = re.search(r"\b(19\d{2}|20\d{2})\b", pub_time)
            year_int = int(ym.group(1)) if ym else None
            isbn = str(bi.get("isbn") or "").strip()

            intro = _clean_html_text(str(bi.get("intro") or ""))
            if not isbn and intro:
                im = re.search(r"ISBN[：:\s]*([0-9Xx-]{10,17})", intro)
                if im:
                    isbn = im.group(1).strip().upper()
            if not year_int and intro:
                ym2 = re.search(r"出版时间[：:\s]*(19\d{2}|20\d{2})", intro)
                if ym2:
                    year_int = int(ym2.group(1))

            reader_url = str(bi.get("readerLink") or bi.get("deepLink") or "").strip()
            cat = _clean_html_text(str(bi.get("category") or ""))

            out.append(
                {
                    "title": w_title,
                    "authors": authors[:5],
                    "publisher": pub,
                    "year": year_int,
                    "isbn": isbn,
                    "doi": "",
                    "pdf_url": "",
                    "reader_url": reader_url,
                    "ebook_status": "online_reader" if reader_url else "metadata_outline",
                    "description": intro[:750],
                    "toc": "",
                    "subjects": [cat] if cat else [],
                    "source": "微信读书电子书",
                }
            )
    return out


async def _search_google_books(
    client: httpx.AsyncClient,
    title: str,
    publisher: str,
    author: str,
    limit: int,
) -> list[dict[str, Any]]:
    query_parts = [f"intitle:{title}"]
    if publisher:
        query_parts.append(f"inpublisher:{publisher}")
    if author:
        query_parts.append(f"inauthor:{author}")

    queries_to_try = [" ".join(query_parts)]
    if publisher:
        short_pub = publisher.replace("出版社", "").strip()
        queries_to_try.append(f"{title} {short_pub or publisher}")

    items_out: list[dict[str, Any]] = []
    for q in queries_to_try:
        try:
            resp = await client.get(
                "https://www.googleapis.com/books/v1/volumes",
                params={"q": q, "maxResults": min(max(limit, 5), 12), "printType": "books"},
            )
            if resp.status_code != 200:
                continue
            raw_items = resp.json().get("items") or []
            for entry in raw_items:
                vol = entry.get("volumeInfo") or {}
                acc = entry.get("accessInfo") or {}
                v_title = str(vol.get("title") or "").strip()
                if not v_title:
                    continue
                subtitle = str(vol.get("subtitle") or "").strip()
                full_title = f"{v_title}：{subtitle}" if subtitle and subtitle not in v_title else v_title
                authors = [str(a).strip() for a in (vol.get("authors") or []) if str(a).strip()]
                pub = str(vol.get("publisher") or "").strip()
                pub_date = str(vol.get("publishedDate") or "")
                year_match = re.search(r"\b(19\d{2}|20\d{2})\b", pub_date)
                year = int(year_match.group(1)) if year_match else None

                isbn = ""
                for ident in vol.get("industryIdentifiers") or []:
                    id_type = str(ident.get("type") or "")
                    id_val = str(ident.get("identifier") or "").strip()
                    if id_type == "ISBN_13" and id_val:
                        isbn = id_val
                        break
                    if id_val and not isbn:
                        isbn = id_val

                pdf_info = acc.get("pdf") or {}
                pdf_url = ""
                if pdf_info.get("isAvailable") and pdf_info.get("downloadLink"):
                    cand_pdf = str(pdf_info.get("downloadLink") or "").strip()
                    if cand_pdf.lower().endswith(".pdf") or "output=pdf" in cand_pdf.lower():
                        pdf_url = cand_pdf

                viewability = str(acc.get("viewability") or "")
                reader_url = str(
                    acc.get("webReaderLink") or vol.get("previewLink") or vol.get("infoLink") or ""
                ).strip()
                has_preview = viewability in {"ALL_PAGES", "PARTIAL"} and bool(reader_url)

                desc = _clean_html_text(str(vol.get("description") or ""))[:700]
                cats = [str(c).strip() for c in (vol.get("categories") or []) if str(c).strip()]

                items_out.append(
                    {
                        "title": full_title,
                        "authors": authors,
                        "publisher": pub,
                        "year": year,
                        "isbn": isbn,
                        "doi": "",
                        "pdf_url": pdf_url,
                        "reader_url": reader_url,
                        "ebook_status": (
                            "oa_pdf" if pdf_url else ("online_reader" if has_preview else "metadata_outline")
                        ),
                        "description": desc,
                        "toc": "",
                        "subjects": cats[:6],
                        "source": "Google Books",
                    }
                )
            if items_out:
                break
        except Exception:
            continue
    return items_out


async def _search_openalex_books(
    client: httpx.AsyncClient,
    title: str,
    publisher: str,
    author: str,
    limit: int,
    contact_email: str = "",
) -> list[dict[str, Any]]:
    search_terms = " ".join(part for part in (title, publisher, author) if part).strip()
    params: dict[str, Any] = {
        "search": search_terms,
        "filter": "type:book|monograph",
        "per-page": min(max(limit, 6), 12),
    }
    if contact_email:
        params["mailto"] = contact_email

    queries = [params]
    if publisher:
        fallback_params = dict(params)
        fallback_params["search"] = title
        queries.append(fallback_params)

    items_out: list[dict[str, Any]] = []
    for p in queries:
        try:
            resp = await client.get("https://api.openalex.org/works", params=p)
            if resp.status_code != 200:
                continue
            results = resp.json().get("results") or []
            for work in results:
                w_title = _clean_html_text(str(work.get("display_name") or work.get("title") or ""))
                if not w_title:
                    continue
                authors = []
                for auth in work.get("authorships") or []:
                    a_name = str((auth.get("author") or {}).get("display_name") or "").strip()
                    if a_name:
                        authors.append(a_name)

                prim = work.get("primary_location") or {}
                src = prim.get("source") or {}
                pub = str(src.get("host_organization_name") or src.get("display_name") or "").strip()
                year = work.get("publication_year")
                year_int = int(year) if isinstance(year, int) else None

                doi_raw = str(work.get("doi") or "").strip()
                doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi_raw, flags=re.IGNORECASE)

                oa = work.get("open_access") or {}
                pdf_url = str(prim.get("pdf_url") or "").strip()
                oa_url = str(oa.get("oa_url") or "").strip()
                if not pdf_url and oa_url and (oa_url.lower().endswith(".pdf") or "/pdf" in oa_url.lower()):
                    pdf_url = oa_url

                landing_url = str(
                    prim.get("landing_page_url")
                    or oa_url
                    or (f"https://doi.org/{doi}" if doi else "")
                    or work.get("id")
                    or ""
                ).strip()

                ids = work.get("ids") or {}
                isbn_raw = ids.get("isbn") or ""
                if isinstance(isbn_raw, list):
                    isbn = str(isbn_raw[0]) if isbn_raw else ""
                else:
                    isbn = str(isbn_raw)
                isbn = re.sub(r"^https?://[^/]+/", "", isbn).strip()

                abstract = _reconstruct_inverted_abstract(work.get("abstract_inverted_index"))[:700]
                concepts = [
                    str(c.get("display_name") or "").strip()
                    for c in (work.get("concepts") or [])[:6]
                    if str(c.get("display_name") or "").strip()
                ]
                is_oa = bool(oa.get("is_oa"))

                items_out.append(
                    {
                        "title": w_title,
                        "authors": authors,
                        "publisher": pub,
                        "year": year_int,
                        "isbn": isbn,
                        "doi": doi,
                        "pdf_url": pdf_url,
                        "reader_url": landing_url,
                        "ebook_status": (
                            "oa_pdf"
                            if pdf_url
                            else ("online_reader" if (is_oa and landing_url) else "metadata_outline")
                        ),
                        "description": abstract,
                        "toc": "",
                        "subjects": concepts,
                        "source": "OpenAlex OA Books" if (pdf_url or is_oa) else "OpenAlex Books",
                    }
                )
            if items_out:
                break
        except Exception:
            continue
    return items_out


async def _search_open_library(
    client: httpx.AsyncClient,
    title: str,
    publisher: str,
    author: str,
    limit: int,
) -> list[dict[str, Any]]:
    q_str = " ".join(part for part in (title, publisher, author) if part).strip()
    try:
        resp = await client.get(
            "https://openlibrary.org/search.json",
            params={
                "q": q_str,
                "limit": min(max(limit, 5), 10),
                "fields": "key,title,author_name,publisher,first_publish_year,isbn,subject,has_fulltext,ebook_access,ia",
            },
        )
        if resp.status_code != 200:
            return []
        docs = resp.json().get("docs") or []
    except Exception:
        return []

    items_out: list[dict[str, Any]] = []
    for doc in docs:
        d_title = str(doc.get("title") or "").strip()
        if not d_title:
            continue
        authors = [str(a).strip() for a in (doc.get("author_name") or []) if str(a).strip()]
        pubs = [str(p).strip() for p in (doc.get("publisher") or []) if str(p).strip()]
        chosen_pub = pubs[0] if pubs else ""
        if publisher:
            for p in pubs:
                if publisher.lower() in p.lower() or p.lower() in publisher.lower():
                    chosen_pub = p
                    break
        year = doc.get("first_publish_year")
        year_int = int(year) if isinstance(year, int) else None
        isbns = [str(i).strip() for i in (doc.get("isbn") or []) if str(i).strip()]
        isbn13 = next((i for i in isbns if len(i) == 13), isbns[0] if isbns else "")

        ebook_access = str(doc.get("ebook_access") or "")
        ia_list = [str(x).strip() for x in (doc.get("ia") or []) if str(x).strip()]
        ia_id = ia_list[0] if ia_list else ""
        key = str(doc.get("key") or "").strip()

        pdf_url = ""
        if ebook_access == "public" and ia_id:
            pdf_url = f"https://archive.org/download/{quote(ia_id)}/{quote(ia_id)}.pdf"
        reader_url = (
            f"https://archive.org/details/{quote(ia_id)}"
            if ia_id
            else (f"https://openlibrary.org{key}" if key else "")
        )
        has_reader = ebook_access in {"public", "borrowable", "printdisabled"} and bool(reader_url)
        subjects = [str(s).strip() for s in (doc.get("subject") or [])[:6] if str(s).strip()]

        items_out.append(
            {
                "title": d_title,
                "authors": authors,
                "publisher": chosen_pub,
                "year": year_int,
                "isbn": isbn13,
                "doi": "",
                "pdf_url": pdf_url,
                "reader_url": reader_url,
                "ebook_status": (
                    "oa_pdf" if pdf_url else ("online_reader" if has_reader else "metadata_outline")
                ),
                "description": f"主题领域：{'、'.join(subjects)}" if subjects else "",
                "toc": "",
                "subjects": subjects,
                "source": "Open Library / Archive.org",
            }
        )
    return items_out


async def _search_crossref_books(
    client: httpx.AsyncClient,
    title: str,
    publisher: str,
    author: str,
    limit: int,
) -> list[dict[str, Any]]:
    bib_query = " ".join(part for part in (title, publisher, author) if part).strip()
    try:
        resp = await client.get(
            "https://api.crossref.org/works",
            params={
                "query.bibliographic": bib_query,
                "filter": "type:book,type:monograph,type:edited-book,type:reference-book",
                "rows": min(max(limit, 5), 10),
            },
        )
        if resp.status_code != 200:
            return []
        items = (resp.json().get("message") or {}).get("items") or []
    except Exception:
        return []

    items_out: list[dict[str, Any]] = []
    for it in items:
        titles = it.get("title") or []
        c_title = _clean_html_text(str(titles[0] if titles else ""))
        if not c_title:
            continue
        subtitles = it.get("subtitle") or []
        sub = _clean_html_text(str(subtitles[0] if subtitles else ""))
        if sub and sub not in c_title:
            c_title = f"{c_title}: {sub}"

        authors: list[str] = []
        for a in (it.get("author") or it.get("editor") or [])[:6]:
            given = str(a.get("given") or "").strip()
            family = str(a.get("family") or a.get("name") or "").strip()
            full = f"{given} {family}".strip() if (given and family) else (family or given)
            if full:
                authors.append(full)

        pub = str(it.get("publisher") or "").strip()
        year_int: int | None = None
        for date_key in ("published-print", "published-online", "issued"):
            parts = ((it.get(date_key) or {}).get("date-parts") or [[]])[0]
            if parts and isinstance(parts[0], int):
                year_int = parts[0]
                break

        isbns = [str(i).strip() for i in (it.get("ISBN") or []) if str(i).strip()]
        isbn = re.sub(r"^https?://[^/]+/", "", isbns[0]).strip() if isbns else ""
        doi = str(it.get("DOI") or "").strip()

        pdf_url = ""
        for lnk in it.get("link") or []:
            ctype = str(lnk.get("content-type") or "").lower()
            lurl = str(lnk.get("URL") or "").strip()
            if lurl and ("pdf" in ctype or lurl.lower().endswith(".pdf")):
                pdf_url = lurl
                break

        reader_url = str(it.get("URL") or (f"https://doi.org/{doi}" if doi else "")).strip()
        abstract = _clean_html_text(str(it.get("abstract") or ""))[:700]
        subjects = [str(s).strip() for s in (it.get("subject") or [])[:6] if str(s).strip()]

        items_out.append(
            {
                "title": c_title,
                "authors": authors,
                "publisher": pub,
                "year": year_int,
                "isbn": isbn,
                "doi": doi,
                "pdf_url": pdf_url,
                "reader_url": reader_url,
                "ebook_status": "oa_pdf" if pdf_url else "metadata_outline",
                "description": abstract,
                "toc": "",
                "subjects": subjects,
                "source": "CrossRef Books",
            }
        )
    return items_out


async def _search_web_ebooks_optional(
    title: str,
    publisher: str,
    author: str,
    web_search_provider: str,
    web_search_api_key: str,
) -> list[dict[str, Any]]:
    if not web_search_provider or not web_search_api_key:
        return []
    from course_paper_writer.tools.web_search import search_web

    q = " ".join(part for part in (f"《{title}》", publisher, author, "电子书 教材 PDF 目录") if part)
    res = await search_web(
        query=q,
        provider=web_search_provider,
        api_key=web_search_api_key,
        category="tech_docs",
        max_results=5,
    )
    if not res.get("ok"):
        return []
    items_out: list[dict[str, Any]] = []
    for idx, row in enumerate(res.get("results") or []):
        url = str(row.get("url") or "").strip()
        r_title = str(row.get("title") or "").strip() or title
        snippet = str(row.get("snippet") or "").strip()
        if not url:
            continue
        is_pdf = bool(re.search(r"\.pdf(?:$|\?)", url, flags=re.IGNORECASE))
        items_out.append(
            {
                "title": r_title,
                "authors": [author] if author else [],
                "publisher": publisher,
                "year": None,
                "isbn": "",
                "doi": "",
                "pdf_url": url if is_pdf else "",
                "reader_url": url,
                "ebook_status": "oa_pdf" if is_pdf else "online_reader",
                "description": snippet[:600],
                "toc": "",
                "subjects": [],
                "source": f"Web E-Book ({web_search_provider})",
                "_web_rank": idx,
            }
        )
    return items_out


def _extract_edition_num(text: str) -> str:
    m = re.search(r"第\s*([0-9一二三四五六七八九十]+)\s*版", text)
    if m:
        cn_map = {"一": "1", "二": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9", "十": "10"}
        raw = m.group(1)
        return cn_map.get(raw, raw)
    m2 = re.search(r"\b(\d+)(?:st|nd|rd|th)\s+ed", text, flags=re.IGNORECASE)
    return m2.group(1) if m2 else ""


def _score_candidate(item: dict[str, Any], target_title: str, target_pub: str, target_author: str) -> float:
    score = 0.0
    cand_title = str(item.get("title") or "")
    norm_target = _normalize_match_key(target_title)
    norm_cand = _normalize_match_key(cand_title)
    if norm_target and norm_cand:
        if norm_target == norm_cand:
            score += 58.0
        elif norm_target in norm_cand or norm_cand in norm_target:
            # Penalize study guides / exercise books slightly so official textbooks rank first
            if any(kw in cand_title for kw in ("题库", "习题", "辅导", "真题", "精讲", "笔记")):
                score += 22.0
            else:
                score += 42.0
        else:
            overlap = sum(1 for ch in set(norm_target) if ch in norm_cand)
            score += min(24.0, overlap * 2.5)

    # Edition match bonus (e.g. 第8版)
    target_ed = _extract_edition_num(target_title)
    cand_ed = _extract_edition_num(cand_title)
    if target_ed and cand_ed and target_ed == cand_ed:
        score += 14.0

    if target_pub:
        norm_pub_target = _normalize_match_key(target_pub.replace("出版社", "").replace("有限公司", ""))
        norm_pub_cand = _normalize_match_key(
            (item.get("publisher") or "").replace("出版社", "").replace("有限公司", "")
        )
        norm_desc_cand = _normalize_match_key(item.get("description") or "")
        if norm_pub_target and norm_pub_cand and (
            norm_pub_target in norm_pub_cand or norm_pub_cand in norm_pub_target
        ):
            score += 36.0
        elif norm_pub_target and norm_pub_target in norm_desc_cand:
            score += 14.0

    if target_author:
        norm_auth = _normalize_match_key(target_author)
        joined_authors = _normalize_match_key(" ".join(item.get("authors") or []))
        if norm_auth and norm_auth in joined_authors:
            score += 22.0

    status = item.get("ebook_status")
    if status == "oa_pdf":
        score += 24.0
    elif status == "online_reader":
        score += 15.0

    if item.get("toc"):
        score += 12.0
    if item.get("isbn"):
        score += 8.0
    if str(item.get("isbn") or "").startswith("9787") and re.search(r"[\u4e00-\u9fff]", target_title):
        score += 10.0  # Mainland China official ISBN 978-7-* bonus for Chinese queries
    if item.get("description"):
        score += 5.0
    if item.get("publisher"):
        score += 4.0
    if item.get("authors"):
        score += 4.0
    return score


def _merge_two_records(existing: dict[str, Any], cand: dict[str, Any]) -> None:
    # Keep richer title (e.g. '计算机网络（第8版）' over '计算机网络')
    if len(str(cand.get("title") or "")) > len(str(existing.get("title") or "")) and "题库" not in str(
        cand.get("title") or ""
    ):
        if _normalize_match_key(str(cand.get("title") or "")) == _normalize_match_key(
            str(existing.get("title") or "")
        ):
            existing["title"] = cand["title"]

    for field in ("publisher", "year", "isbn", "doi", "pdf_url", "toc"):
        if not existing.get(field) and cand.get(field):
            existing[field] = cand[field]

    # Prefer direct online e-book reader link (e.g. WeRead / Archive.org) over catalog info page
    if cand.get("ebook_status") == "online_reader" and cand.get("reader_url"):
        if existing.get("ebook_status") == "metadata_outline" or not existing.get("reader_url"):
            existing["reader_url"] = cand["reader_url"]
            existing["ebook_status"] = "online_reader"
    elif not existing.get("reader_url") and cand.get("reader_url"):
        existing["reader_url"] = cand["reader_url"]

    if not existing.get("authors") and cand.get("authors"):
        existing["authors"] = cand["authors"]
    if len(str(cand.get("description") or "")) > len(str(existing.get("description") or "")):
        existing["description"] = cand["description"]
    if len(str(cand.get("toc") or "")) > len(str(existing.get("toc") or "")):
        existing["toc"] = cand["toc"]
    if cand.get("subjects"):
        seen_subj = list(dict.fromkeys([*(existing.get("subjects") or []), *cand["subjects"]]))
        existing["subjects"] = seen_subj[:8]
    if existing.get("pdf_url"):
        existing["ebook_status"] = "oa_pdf"
    if cand.get("source") and cand["source"] not in existing.get("source", ""):
        existing["source"] = f"{existing['source']} + {cand['source']}"


def _merge_duplicates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_tp: dict[str, dict[str, Any]] = {}
    isbn_to_tp: dict[str, str] = {}

    for cand in candidates:
        isbn_key = re.sub(r"[^0-9X]", "", str(cand.get("isbn") or "").upper())
        title_key = _normalize_match_key(str(cand.get("title") or ""))
        pub_norm = _normalize_match_key(
            str(cand.get("publisher") or "").replace("出版社", "").replace("有限公司", "")
        )[:12]
        ed_num = _extract_edition_num(str(cand.get("title") or ""))
        if not title_key and not isbn_key:
            continue

        tp_key = f"{title_key}:{pub_norm}:{ed_num}" if ed_num else f"{title_key}:{pub_norm}"
        fallback_tp_key = f"{title_key}:{pub_norm}"

        target_key: str | None = None
        if len(isbn_key) >= 10 and isbn_key in isbn_to_tp:
            target_key = isbn_to_tp[isbn_key]
        elif tp_key in by_tp:
            target_key = tp_key
        elif pub_norm and fallback_tp_key in by_tp:
            target_key = fallback_tp_key
        elif pub_norm:
            # Match versioned record with unversioned WeRead e-book record of same title + publisher
            for k in by_tp:
                if k.startswith(f"{title_key}:{pub_norm}:"):
                    target_key = k
                    break

        if target_key is None:
            record = dict(cand)
            by_tp[tp_key] = record
            if len(isbn_key) >= 10:
                isbn_to_tp[isbn_key] = tp_key
        else:
            _merge_two_records(by_tp[target_key], cand)
            if len(isbn_key) >= 10:
                isbn_to_tp[isbn_key] = target_key

    return list(by_tp.values())


async def search_online_textbooks(
    *,
    title: str,
    publisher: str = "",
    author: str = "",
    limit: int = 8,
    citation_style: str = "gbt7714",
    contact_email: str = "",
    web_search_provider: str = "",
    web_search_api_key: str = "",
) -> dict[str, Any]:
    """Search Mainland China & international online book / e-book repositories concurrently."""
    clean_title = _strip_book_brackets(title)
    clean_pub = (publisher or "").strip()
    clean_author = (author or "").strip()

    if not clean_title:
        return {"ok": False, "error": "请提供教材书名（title）。", "results": []}

    async with httpx.AsyncClient(timeout=6.0, headers=_ACADEMIC_API_HEADERS, follow_redirects=True) as client:
        tasks = [
            _search_douban_books(clean_title, clean_pub, clean_author, limit),
            _search_weread_ebooks(clean_title, clean_pub, clean_author, limit),
            _search_openalex_books(client, clean_title, clean_pub, clean_author, limit, contact_email),
            _search_crossref_books(client, clean_title, clean_pub, clean_author, limit),
            _search_google_books(client, clean_title, clean_pub, clean_author, limit),
            _search_open_library(client, clean_title, clean_pub, clean_author, limit),
            _search_web_ebooks_optional(
                clean_title, clean_pub, clean_author, web_search_provider, web_search_api_key
            ),
        ]
        gathered = await asyncio.gather(*tasks, return_exceptions=True)

    raw_candidates: list[dict[str, Any]] = []
    sources_queried = [
        "豆瓣读书",
        "微信读书电子书",
        "OpenAlex Books",
        "CrossRef Books",
        "Google Books",
        "Open Library / Archive.org",
    ]
    if web_search_provider and web_search_api_key:
        sources_queried.append(f"Web Search ({web_search_provider})")

    for batch in gathered:
        if isinstance(batch, list):
            raw_candidates.extend(batch)

    deduped = _merge_duplicates(raw_candidates)
    for item in deduped:
        item["_score"] = _score_candidate(item, clean_title, clean_pub, clean_author)

    deduped.sort(key=lambda x: float(x.get("_score") or 0.0), reverse=True)
    top_items = deduped[: max(1, min(limit, 15))]

    results: list[dict[str, Any]] = []
    for idx, item in enumerate(top_items, start=1):
        item.pop("_score", None)
        item.pop("_web_rank", None)
        citation = format_book_citation(
            title=str(item.get("title") or clean_title),
            authors=list(item.get("authors") or []),
            publisher=str(item.get("publisher") or clean_pub),
            year=item.get("year"),
            isbn=str(item.get("isbn") or ""),
            style=citation_style,
        )
        results.append(
            {
                "id": f"tb_{idx}",
                "title": str(item.get("title") or clean_title),
                "authors": list(item.get("authors") or []),
                "publisher": str(item.get("publisher") or ""),
                "year": item.get("year"),
                "isbn": str(item.get("isbn") or ""),
                "doi": str(item.get("doi") or ""),
                "ebook_status": str(item.get("ebook_status") or "metadata_outline"),
                "pdf_url": str(item.get("pdf_url") or ""),
                "reader_url": str(item.get("reader_url") or ""),
                "description": str(item.get("description") or ""),
                "toc": str(item.get("toc") or ""),
                "subjects": list(item.get("subjects") or []),
                "source": str(item.get("source") or ""),
                "formatted_citation": citation,
            }
        )

    return {
        "ok": True,
        "query": {"title": clean_title, "publisher": clean_pub, "author": clean_author},
        "sources_queried": sources_queried,
        "count": len(results),
        "results": results,
    }


async def _try_download_oa_pdf(pdf_url: str, dest_pdf_path: Path) -> tuple[bool, str]:
    """Safely download an open-access textbook PDF if publicly reachable and valid."""
    if not pdf_url or not _is_safe_public_url(pdf_url):
        return False, "链接非公开直链或未通过公网安全检查"

    headers = {
        "User-Agent": "CoursePaperWriter/0.4 (Open-Access Textbook Downloader)",
        "Accept": "application/pdf,application/octet-stream;q=0.9,*/*;q=0.5",
    }
    try:
        async with httpx.AsyncClient(timeout=18.0, headers=headers, follow_redirects=False) as client:
            current_url = pdf_url
            resp: httpx.Response | None = None
            for _ in range(4):
                if not _is_safe_public_url(current_url):
                    return False, "重定向目标非公开安全地址"
                r = await client.get(current_url)
                if r.status_code in {301, 302, 303, 307, 308}:
                    loc = r.headers.get("location") or ""
                    if not loc:
                        return False, "重定向缺少目标地址"
                    current_url = str(r.url.join(loc))
                    continue
                resp = r
                break

            if resp is None or resp.status_code != 200:
                code = resp.status_code if resp is not None else "redirect_loop"
                return False, f"远程服务器返回状态 {code}"

            raw = resp.content
            if len(raw) > MAX_EBOOK_PDF_BYTES:
                return False, "开放电子书 PDF 超过 15 MB 单文件上限，已保留在线直链与教材档案"
            if len(raw) < 512 or not raw.lstrip().startswith(b"%PDF-"):
                return False, "目标链接返回的是网页阅读页而非原始 PDF 二进制流，已保留在线阅读链接与教材档案"

            dest_pdf_path.parent.mkdir(parents=True, exist_ok=True)
            dest_pdf_path.write_bytes(raw)
            return True, f"已成功下载开放电子书全文 PDF（{len(raw) // 1024} KB）"
    except Exception as exc:
        return False, f"自动下载 PDF 未完成（{exc}），已生成结构化教材档案与在线阅读链接"


async def import_textbook_to_session(
    *,
    book: dict[str, Any],
    session_upload_dir: Path,
    citation_style: str = "gbt7714",
) -> dict[str, Any]:
    """Download open-access e-book PDF when available and write a structured textbook dossier into uploads."""
    session_upload_dir.mkdir(parents=True, exist_ok=True)

    title = _strip_book_brackets(str(book.get("title") or "未命名教材"))
    authors = [_clean_author_name(str(a)) for a in (book.get("authors") or []) if _clean_author_name(str(a))]
    publisher = str(book.get("publisher") or "").strip()
    year_val = book.get("year")
    year = int(year_val) if isinstance(year_val, int) else None
    isbn = str(book.get("isbn") or "").strip()
    doi = str(book.get("doi") or "").strip()
    pdf_url = str(book.get("pdf_url") or "").strip()
    reader_url = str(book.get("reader_url") or "").strip()
    description = str(book.get("description") or "").strip()
    toc = str(book.get("toc") or "").strip()
    subjects = [str(s).strip() for s in (book.get("subjects") or []) if str(s).strip()]
    source = str(book.get("source") or "Online Catalog").strip()

    formatted_citation = str(book.get("formatted_citation") or "").strip() or format_book_citation(
        title=title,
        authors=authors,
        publisher=publisher,
        year=year,
        isbn=isbn,
        style=citation_style,
    )

    safe_stem = _sanitize_book_filename(f"{title}_{publisher}" if publisher else title)
    saved_files: list[dict[str, Any]] = []
    pdf_downloaded = False
    pdf_note = "该教材为受版权保护的出版教材（无免授权 PDF 直链），已完整保存权威出版元数据、在线电子书阅读链接、内容提要与章节目录"

    if pdf_url:
        pdf_filename = f"电子教材_{safe_stem}.pdf"
        pdf_path = session_upload_dir / pdf_filename
        pdf_downloaded, pdf_note = await _try_download_oa_pdf(pdf_url, pdf_path)
        if pdf_downloaded and pdf_path.is_file():
            saved_files.append({"name": pdf_filename, "size": pdf_path.stat().st_size, "kind": "ebook_pdf"})

    dossier_filename = f"教材档案_{safe_stem}.md"
    dossier_path = session_upload_dir / dossier_filename
    dossier_lines = [
        f"# 课程参考教材档案：《{title}》",
        "",
        "## 1. 权威书目与电子书检索元数据",
        f"- **教材书名**：《{title}》",
        f"- **作者 / 编者**：{'、'.join(authors) if authors else '待补充'}",
        f"- **出版社**：{publisher or '待补充'}",
        f"- **出版年份**：{year if year else '待补充'}",
        f"- **ISBN**：{isbn or '未标注'}",
        f"- **DOI**：{doi or '无'}",
        f"- **检索数据源**：{source}",
        f"- **标准参考文献格式**：`{formatted_citation}`",
        "",
        "## 2. 在线电子书与全文获取状态",
        f"- **电子书入库状态**：{pdf_note}",
    ]
    if pdf_downloaded:
        dossier_lines.append(f"- **已入库本地电子书文件**：`电子教材_{safe_stem}.pdf`（可直接用 `file_parser` 按目录和页码精读）")
    if pdf_url:
        dossier_lines.append(f"- **开放电子书直链**：{pdf_url}")
    if reader_url:
        dossier_lines.append(f"- **在线电子书阅读 / 书目主页**：{reader_url}")

    dossier_lines.extend(
        [
            "",
            "## 3. 教材内容简介与学科主题范围",
            f"- **学科 / 丛书归属**：{'、'.join(subjects) if subjects else '课程核心教材'}",
            f"- **内容提要**：{description or '（公开书目库暂未收录详细文字简介，请结合下方章节目录或课程课件 PPT 对齐核心定义、公式符号与术语口径。）'}",
        ]
    )

    if toc:
        dossier_lines.extend(
            [
                "",
                "## 4. 教材完整章节目录（供写作对齐章节体系与核心术语）",
                "```text",
                toc[:9000],
                "```",
            ]
        )

    dossier_lines.append("")
    dossier_bytes = "\n".join(dossier_lines).encode("utf-8")
    dossier_path.write_bytes(dossier_bytes)
    saved_files.append({"name": dossier_filename, "size": len(dossier_bytes), "kind": "textbook_dossier"})

    return {
        "ok": True,
        "title": title,
        "authors": authors,
        "publisher": publisher,
        "year": year,
        "isbn": isbn,
        "doi": doi,
        "has_toc": bool(toc),
        "formatted_citation": formatted_citation,
        "pdf_downloaded": pdf_downloaded,
        "pdf_note": pdf_note,
        "saved_files": saved_files,
    }
