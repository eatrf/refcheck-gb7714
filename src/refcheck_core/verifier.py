"""Zero-cost 3-tier async metadata authenticity verifier (CrossRef Polite Pool + OpenAlex DOI + BYOK)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from refcheck_core.models import ReferenceItem, VerificationResult, VerificationStatus

CROSSREF_WORKS_URL = "https://api.crossref.org/works"
OPENALEX_WORKS_URL = "https://api.openalex.org/works"


def normalize_title(title: str) -> str:
    """Normalize a paper title for fuzzy similarity comparison."""
    cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", title.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def title_similarity(a: str, b: str) -> float:
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


class LocalMetadataCache:
    """Lightweight SQLite cache to avoid redundant network requests and rate limits."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        if db_path is None:
            db_path = Path.home() / ".refcheck_cache" / "metadata_cache.sqlite"
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    @staticmethod
    def make_key(namespace: str, query: str) -> str:
        digest = hashlib.sha256(f"{namespace}:{query.strip().lower()}".encode()).hexdigest()
        return f"{namespace}:{digest}"

    def get(self, key: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT payload FROM cache WHERE cache_key = ?", (key,)).fetchone()
            if row:
                return json.loads(row[0])
        return None

    def set(self, key: str, payload: dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache (cache_key, payload) VALUES (?, ?)",
                (key, json.dumps(payload, ensure_ascii=False)),
            )


def _extract_crossref_fields(work: dict[str, Any]) -> dict[str, str]:
    titles = work.get("title") or []
    title = titles[0] if titles else ""
    doi = str(work.get("DOI") or "")
    journal_list = work.get("container-title") or []
    journal = journal_list[0] if journal_list else ""
    volume = str(work.get("volume") or "")
    issue = str(work.get("issue") or "")
    pages = str(work.get("page") or "")

    year = ""
    for date_key in ("published-print", "published-online", "issued", "created"):
        parts = (work.get(date_key) or {}).get("date-parts")
        if parts and parts[0] and parts[0][0]:
            year = str(parts[0][0])
            break

    return {
        "title": title,
        "doi": doi,
        "journal": journal,
        "year": year,
        "volume": volume,
        "issue": issue,
        "pages": pages,
    }


def _extract_openalex_fields(work: dict[str, Any]) -> dict[str, str]:
    title = str(work.get("display_name") or work.get("title") or "")
    doi_raw = str(work.get("doi") or "")
    doi = re.sub(r"^https?://doi\.org/", "", doi_raw, flags=re.IGNORECASE)
    year = str(work.get("publication_year") or "")
    biblio = work.get("biblio") or {}
    volume = str(biblio.get("volume") or "")
    issue = str(biblio.get("issue") or "")
    fp = str(biblio.get("first_page") or "")
    lp = str(biblio.get("last_page") or "")
    pages = f"{fp}-{lp}" if (fp and lp and fp != lp) else fp
    primary = (work.get("primary_location") or {}).get("source") or {}
    journal = str(primary.get("display_name") or "")
    return {
        "title": title,
        "doi": doi,
        "journal": journal,
        "year": year,
        "volume": volume,
        "issue": issue,
        "pages": pages,
    }


def _compare_metadata(ref: ReferenceItem, meta: dict[str, str], provider: str) -> VerificationResult:
    sim = title_similarity(ref.title, meta["title"])
    discrepancies: list[str] = []
    missing_found: dict[str, str] = {}

    if sim < 0.45:
        status = VerificationStatus.SUSPECT_HALLUCINATION
        discrepancies.append(
            f"题名与官方记录严重不符（相似度 {sim:.0%}），疑似 DOI 错配或 AI 虚构引文"
        )
    else:
        if ref.year and meta["year"] and ref.year != meta["year"]:
            discrepancies.append(f"年份不一致：文稿为 {ref.year}，官方元数据为 {meta['year']}")
        if ref.volume and meta["volume"] and ref.volume != meta["volume"]:
            discrepancies.append(f"卷号不一致：文稿为 {ref.volume}，官方元数据为 {meta['volume']}")
        if ref.pages and meta["pages"]:
            norm_ref_p = re.sub(r"[–—~]", "-", ref.pages)
            norm_meta_p = re.sub(r"[–—~]", "-", meta["pages"])
            if norm_ref_p != norm_meta_p:
                discrepancies.append(f"页码不一致：文稿为 {ref.pages}，官方元数据为 {meta['pages']}")

        if not ref.volume and meta["volume"]:
            missing_found["volume"] = meta["volume"]
        if not ref.issue and meta["issue"]:
            missing_found["issue"] = meta["issue"]
        if not ref.pages and meta["pages"]:
            missing_found["pages"] = meta["pages"]
        if not ref.doi and meta["doi"]:
            missing_found["doi"] = meta["doi"]

        if sim < 0.72:
            status = VerificationStatus.MISMATCH
            discrepancies.insert(0, f"题名仅部分匹配（相似度 {sim:.0%}），请人工复核是否为同一文献")
        elif discrepancies:
            status = VerificationStatus.MISMATCH
        else:
            status = VerificationStatus.VERIFIED

    return VerificationResult(
        ref_index=ref.index,
        status=status,
        provider=provider,
        matched_title=meta["title"],
        matched_doi=meta["doi"],
        matched_year=meta["year"],
        matched_volume=meta["volume"],
        matched_issue=meta["issue"],
        matched_pages=meta["pages"],
        matched_journal=meta["journal"],
        title_similarity=round(sim, 4),
        discrepancies=discrepancies,
        missing_fields_found=missing_found,
    )


class MetadataVerifier:
    """3-tier zero-developer-cost async verifier with SQLite caching and polite rate limits."""

    def __init__(
        self,
        mailto: str = "refcheck-user@example.com",
        openalex_api_key: str | None = None,
        cache: LocalMetadataCache | None = None,
        timeout_s: float = 12.0,
        max_concurrency: int = 4,
    ) -> None:
        self.mailto = mailto
        self.openalex_api_key = (openalex_api_key or "").strip() or None
        self.cache = cache or LocalMetadataCache()
        self.timeout_s = timeout_s
        self.max_concurrency = max_concurrency

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": f"RefCheck-GB7714/0.1 (mailto:{self.mailto})",
            "Accept": "application/json",
        }

    async def _query_crossref_doi(self, client: httpx.AsyncClient, doi: str) -> dict[str, str] | None:
        key = LocalMetadataCache.make_key("crossref_doi", doi)
        cached = self.cache.get(key)
        if cached is not None:
            return cached or None
        url = f"{CROSSREF_WORKS_URL}/{quote(doi, safe='')}"
        resp = await client.get(url, headers=self._headers())
        if resp.status_code == 200:
            fields = _extract_crossref_fields(resp.json().get("message", {}))
            self.cache.set(key, fields)
            return fields
        if resp.status_code == 404:
            self.cache.set(key, {})
        return None

    async def _query_openalex_doi(self, client: httpx.AsyncClient, doi: str) -> dict[str, str] | None:
        """Tier 2: Single-DOI entity lookup on OpenAlex (permanent free $0 endpoint)."""
        key = LocalMetadataCache.make_key("openalex_doi", doi)
        cached = self.cache.get(key)
        if cached is not None:
            return cached or None
        url = f"{OPENALEX_WORKS_URL}/https://doi.org/{quote(doi, safe='')}"
        params: dict[str, str] = {}
        if self.openalex_api_key:
            params["api_key"] = self.openalex_api_key
        resp = await client.get(url, params=params, headers=self._headers())
        if resp.status_code == 200:
            fields = _extract_openalex_fields(resp.json())
            self.cache.set(key, fields)
            return fields
        if resp.status_code == 404:
            self.cache.set(key, {})
        return None

    async def _query_crossref_search(
        self, client: httpx.AsyncClient, ref: ReferenceItem
    ) -> dict[str, str] | None:
        query_str = f"{ref.title} {ref.authors_raw.split(',')[0] if ref.authors_raw else ''} {ref.year or ''}".strip()
        if len(query_str) < 6:
            return None
        key = LocalMetadataCache.make_key("crossref_search", query_str)
        cached = self.cache.get(key)
        if cached is not None:
            return cached or None
        resp = await client.get(
            CROSSREF_WORKS_URL,
            params={"query.bibliographic": query_str, "rows": "3", "mailto": self.mailto},
            headers=self._headers(),
        )
        if resp.status_code == 200:
            items = resp.json().get("message", {}).get("items", [])
            best: dict[str, str] | None = None
            best_sim = -1.0
            for work in items:
                fields = _extract_crossref_fields(work)
                sim = title_similarity(ref.title, fields["title"])
                if sim > best_sim:
                    best_sim = sim
                    best = fields
            self.cache.set(key, best or {})
            return best
        return None

    async def _query_openalex_byok_search(
        self, client: httpx.AsyncClient, ref: ReferenceItem
    ) -> dict[str, str] | None:
        """Tier 3: Optional BYOK OpenAlex title search (ONLY called when user supplies own key)."""
        if not self.openalex_api_key or len(ref.title) < 6:
            return None
        key = LocalMetadataCache.make_key("openalex_search", ref.title)
        cached = self.cache.get(key)
        if cached is not None:
            return cached or None
        resp = await client.get(
            OPENALEX_WORKS_URL,
            params={"search": ref.title, "per-page": "3", "api_key": self.openalex_api_key},
            headers=self._headers(),
        )
        if resp.status_code == 200:
            results = resp.json().get("results", [])
            best: dict[str, str] | None = None
            best_sim = -1.0
            for work in results:
                fields = _extract_openalex_fields(work)
                sim = title_similarity(ref.title, fields["title"])
                if sim > best_sim:
                    best_sim = sim
                    best = fields
            self.cache.set(key, best or {})
            return best
        return None

    async def verify_one(
        self,
        ref: ReferenceItem,
        client: httpx.AsyncClient,
    ) -> VerificationResult:
        try:
            # Tier 1/2: Exact DOI lookup first
            if ref.doi:
                cr = await self._query_crossref_doi(client, ref.doi)
                if cr:
                    return _compare_metadata(ref, cr, provider="CrossRef (DOI)")
                oa = await self._query_openalex_doi(client, ref.doi)
                if oa:
                    return _compare_metadata(ref, oa, provider="OpenAlex (DOI)")
                return VerificationResult(
                    ref_index=ref.index,
                    status=VerificationStatus.SUSPECT_HALLUCINATION,
                    provider="CrossRef+OpenAlex",
                    discrepancies=[f"DOI ({ref.doi}) 在 CrossRef 与 OpenAlex 均返回 404，疑似无效或虚构 DOI"],
                )

            # Tier 1b: CrossRef polite bibliographic search
            cr_search = await self._query_crossref_search(client, ref)
            if cr_search and title_similarity(ref.title, cr_search["title"]) >= 0.55:
                return _compare_metadata(ref, cr_search, provider="CrossRef (Search)")

            # Tier 3: Optional user BYOK OpenAlex search
            oa_search = await self._query_openalex_byok_search(client, ref)
            if oa_search and title_similarity(ref.title, oa_search["title"]) >= 0.55:
                return _compare_metadata(ref, oa_search, provider="OpenAlex (BYOK)")

            if ref.language == "zh":
                return VerificationResult(
                    ref_index=ref.index,
                    status=VerificationStatus.NOT_FOUND,
                    provider="CrossRef",
                    raw_note="中文文献可能未注册 CrossRef DOI，建议在知网/万方人工复核。",
                )
            return VerificationResult(
                ref_index=ref.index,
                status=VerificationStatus.SUSPECT_HALLUCINATION,
                provider="CrossRef",
                discrepancies=["未在国际公开学术库检索到匹配题名，疑似 AI 虚构引文或题名拼写严重错误"],
            )
        except httpx.HTTPStatusError as exc:
            status = (
                VerificationStatus.RATE_LIMITED
                if exc.response.status_code == 429
                else VerificationStatus.ERROR
            )
            return VerificationResult(ref_index=ref.index, status=status, raw_note=str(exc))
        except Exception as exc:
            return VerificationResult(
                ref_index=ref.index, status=VerificationStatus.ERROR, raw_note=str(exc)
            )

    async def verify_batch(
        self,
        references: list[ReferenceItem],
        client: httpx.AsyncClient | None = None,
    ) -> dict[int, VerificationResult]:
        sem = asyncio.Semaphore(self.max_concurrency)

        async def _worker(ref: ReferenceItem, c: httpx.AsyncClient) -> tuple[int, VerificationResult]:
            async with sem:
                return ref.index, await self.verify_one(ref, c)

        if client is not None:
            pairs = await asyncio.gather(*(_worker(r, client) for r in references))
            return dict(pairs)

        async with httpx.AsyncClient(timeout=self.timeout_s, follow_redirects=True) as own_client:
            pairs = await asyncio.gather(*(_worker(r, own_client) for r in references))
            return dict(pairs)
