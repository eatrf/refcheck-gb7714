"""Tests for zero-cost 3-tier async metadata verifier and SQLite caching."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from refcheck_core.models import VerificationStatus
from refcheck_core.parsers import parse_reference_line
from refcheck_core.verifier import LocalMetadataCache, MetadataVerifier


def _make_mock_transport(routes: dict[str, tuple[int, dict]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        for substr, (status_code, payload) in routes.items():
            if substr in url_str:
                return httpx.Response(status_code, json=payload)
        return httpx.Response(404, json={})

    return httpx.MockTransport(handler)


def test_verify_crossref_doi_exact_match_and_cache(tmp_path: Path) -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json={
                "message": {
                    "title": ["Deep learning"],
                    "DOI": "10.1038/nature14539",
                    "container-title": ["Nature"],
                    "volume": "521",
                    "issue": "7553",
                    "page": "436-444",
                    "published-print": {"date-parts": [[2015, 5, 28]]},
                }
            },
        )

    ref = parse_reference_line(
        "[1] LeCun Y, Bengio Y, Hinton G. Deep learning[J]. Nature, 2015, 521(7553): 436-444. DOI: 10.1038/nature14539.",
        index=1,
    )
    cache = LocalMetadataCache(tmp_path / "cache.sqlite")
    verifier = MetadataVerifier(cache=cache)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            r1 = await verifier.verify_batch([ref], client=client)
            r2 = await verifier.verify_batch([ref], client=client)
            return r1[1], r2[1]

    res1, res2 = asyncio.run(_run())
    assert res1.status == VerificationStatus.VERIFIED
    assert res1.provider == "CrossRef (DOI)"
    assert res2.status == VerificationStatus.VERIFIED
    assert call_count == 1  # Second run hit SQLite cache!


def test_verify_detects_ai_hallucination_doi_mismatch(tmp_path: Path) -> None:
    transport = _make_mock_transport(
        {
            "api.crossref.org/works/10.1038": (
                200,
                {
                    "message": {
                        "title": ["Completely Unrelated Marine Biology Paper"],
                        "DOI": "10.1038/nature99999",
                        "published-print": {"date-parts": [[2018]]},
                    }
                },
            )
        }
    )
    ref = parse_reference_line(
        "[1] Smith J. Quantum-accelerated stroke hand rehabilitation[J]. Nature, 2025, 620(1): 1-10. DOI: 10.1038/nature99999.",
        index=1,
    )
    verifier = MetadataVerifier(cache=LocalMetadataCache(tmp_path / "c2.sqlite"))

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            return (await verifier.verify_batch([ref], client=client))[1]

    res = asyncio.run(_run())
    assert res.status == VerificationStatus.SUSPECT_HALLUCINATION
    assert res.discrepancies


def test_verify_falls_back_to_free_openalex_single_doi_and_backfills_missing_fields(tmp_path: Path) -> None:
    transport = _make_mock_transport(
        {
            "api.crossref.org/works/": (404, {}),
            "api.openalex.org/works/https://doi.org/": (
                200,
                {
                    "display_name": "OpenSim: open-source software to create and analyze dynamic simulations of movement",
                    "doi": "https://doi.org/10.1109/tbme.2007.901024",
                    "publication_year": 2007,
                    "biblio": {"volume": "54", "issue": "11", "first_page": "1940", "last_page": "1950"},
                    "primary_location": {"source": {"display_name": "IEEE Transactions on Biomedical Engineering"}},
                },
            ),
        }
    )
    ref = parse_reference_line(
        "[1] Delp S L. OpenSim: open-source software to create and analyze dynamic simulations of movement[J]. IEEE TBME, 2007. DOI: 10.1109/tbme.2007.901024.",
        index=1,
    )
    verifier = MetadataVerifier(cache=LocalMetadataCache(tmp_path / "c3.sqlite"))

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            return (await verifier.verify_batch([ref], client=client))[1]

    res = asyncio.run(_run())
    assert res.status == VerificationStatus.VERIFIED
    assert res.provider == "OpenAlex (DOI)"
    assert res.missing_fields_found["volume"] == "54"
    assert res.missing_fields_found["issue"] == "11"
    assert res.missing_fields_found["pages"] == "1940-1950"


def test_verify_detects_year_and_page_mismatch(tmp_path: Path) -> None:
    transport = _make_mock_transport(
        {
            "api.crossref.org/works?": (
                200,
                {
                    "message": {
                        "items": [
                            {
                                "title": ["Deep learning"],
                                "DOI": "10.1038/nature14539",
                                "volume": "521",
                                "issue": "7553",
                                "page": "436-444",
                                "published-print": {"date-parts": [[2015]]},
                            }
                        ]
                    }
                },
            )
        }
    )
    ref = parse_reference_line(
        "[1] LeCun Y, Bengio Y, Hinton G. Deep learning[J]. Nature, 2016, 521(7553): 100-120.",
        index=1,
    )
    verifier = MetadataVerifier(cache=LocalMetadataCache(tmp_path / "c4.sqlite"))

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            return (await verifier.verify_batch([ref], client=client))[1]

    res = asyncio.run(_run())
    assert res.status == VerificationStatus.MISMATCH
    assert any("年份不一致" in d for d in res.discrepancies)
    assert any("页码不一致" in d for d in res.discrepancies)
    assert res.missing_fields_found["doi"] == "10.1038/nature14539"


def test_verify_does_not_call_openalex_search_without_byok_key(tmp_path: Path) -> None:
    called_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        return httpx.Response(200, json={"message": {"items": []}})

    ref = parse_reference_line(
        "[1] Fake A. Completely Fabricated Paper About Quantum Bananas[J]. Imaginary Journal, 2025, 1(1): 1-9.",
        index=1,
    )
    verifier = MetadataVerifier(openalex_api_key=None, cache=LocalMetadataCache(tmp_path / "c5.sqlite"))

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return (await verifier.verify_batch([ref], client=client))[1]

    res = asyncio.run(_run())
    assert res.status == VerificationStatus.SUSPECT_HALLUCINATION
    assert all("openalex.org" not in u for u in called_urls)
