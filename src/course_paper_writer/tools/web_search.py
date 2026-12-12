"""Optional web search tool supporting Tavily and Bocha APIs with honest fallback."""

from __future__ import annotations

from typing import Any

import httpx


async def search_web(
    *,
    query: str,
    provider: str,
    api_key: str,
    category: str = "general",
    max_results: int = 5,
) -> dict[str, Any]:
    if not provider or not api_key:
        return {
            "ok": False,
            "error": (
                "未配置联网搜索 API（WEB_SEARCH_PROVIDER / WEB_SEARCH_API_KEY）。"
                "请在 .env 中配置 tavily 或 bocha，或由用户直接提供相关标准/技术文档片段。"
            ),
        }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            if provider == "tavily":
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": api_key,
                        "query": query,
                        "max_results": max_results,
                        "search_depth": "basic",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                results = [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "snippet": (r.get("content") or "")[:600],
                    }
                    for r in (data.get("results") or [])[:max_results]
                ]
                return {"ok": True, "provider": "tavily", "category": category, "results": results}

            if provider == "bocha":
                resp = await client.post(
                    "https://api.bochaai.com/v1/web-search",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"query": query, "count": max_results, "summary": True},
                )
                resp.raise_for_status()
                pages = ((resp.json().get("data") or {}).get("webPages") or {}).get("value") or []
                results = [
                    {
                        "title": p.get("name", ""),
                        "url": p.get("url", ""),
                        "snippet": (p.get("summary") or p.get("snippet") or "")[:600],
                    }
                    for p in pages[:max_results]
                ]
                return {"ok": True, "provider": "bocha", "category": category, "results": results}

            return {"ok": False, "error": f"不支持的 WEB_SEARCH_PROVIDER: {provider}（仅支持 tavily 或 bocha）。"}
        except Exception as exc:
            return {"ok": False, "error": f"联网搜索调用失败：{exc}"}
