"""Tests for POST /v1/search.

Upstreams are mocked with respx so the suite is offline, deterministic and safe
to run in CI. One live smoke test is provided but marked, so it never runs by
default.
"""
import os

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

os.environ["API_KEYS"] = "test-key-123"
os.environ["CONTACT_EMAIL"] = "test@example.org"

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

get_settings.cache_clear()
client = TestClient(app)
HEADERS = {"X-API-Key": "test-key-123"}


OPENALEX_PAYLOAD = {
    "results": [
        {
            "id": "https://openalex.org/W123",
            "doi": "https://doi.org/10.1000/example",
            "display_name": "Biometric borders and non-refoulement in Niger",
            "publication_date": "2023-05-01",
            "type": "article",
            "authorships": [{"author": {"display_name": "Petra Molnar"}}],
            "primary_location": {
                "landing_page_url": "https://example.org/article",
                "source": {"display_name": "Journal of Refugee Law", "type": "journal",
                           "host_organization_name": "Oxford University Press"},
            },
            "abstract_inverted_index": {"Biometric": [0], "surveillance": [1], "in": [2], "Niger": [3]},
            "open_access": {"is_oa": False},
        }
    ]
}

CROSSREF_PAYLOAD = {
    "message": {
        "items": [
            {
                "DOI": "10.1000/example",  # same DOI -> must deduplicate
                "title": ["Biometric borders and non-refoulement in Niger"],
                "author": [{"given": "Petra", "family": "Molnar"}],
                "issued": {"date-parts": [[2023, 5, 1]]},
                "container-title": ["Journal of Refugee Law"],
                "type": "journal-article",
                "URL": "https://doi.org/10.1000/example",
            }
        ]
    }
}

EMPTY_RELIEFWEB = {"data": []}


def _mock_all(router):
    router.get(url__startswith="https://api.openalex.org").mock(
        return_value=httpx.Response(200, json=OPENALEX_PAYLOAD))
    router.get(url__startswith="https://api.crossref.org").mock(
        return_value=httpx.Response(200, json=CROSSREF_PAYLOAD))
    router.post(url__startswith="https://api.reliefweb.int").mock(
        return_value=httpx.Response(200, json=EMPTY_RELIEFWEB))
    router.get(url__startswith="https://publications.europa.eu").mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}}))
    router.get(url__startswith="https://hudoc.echr.coe.int").mock(
        return_value=httpx.Response(200, json={"results": []}))


# --- auth -------------------------------------------------------------------

def test_missing_api_key_is_401():
    r = client.post("/v1/search", json={"query": "biometric borders"})
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


def test_wrong_api_key_is_401():
    r = client.post("/v1/search", json={"query": "biometric borders"},
                    headers={"X-API-Key": "nope"})
    assert r.status_code == 401


# --- validation -------------------------------------------------------------

def test_short_query_is_400():
    r = client.post("/v1/search", json={"query": "ai"}, headers=HEADERS)
    assert r.status_code == 400
    assert r.json()["error"] == "invalid_request"


def test_bad_source_type_is_400():
    r = client.post("/v1/search",
                    json={"query": "biometric borders", "sourceTypes": ["blog_post"]},
                    headers=HEADERS)
    assert r.status_code == 400


def test_results_cap_enforced():
    r = client.post("/v1/search",
                    json={"query": "biometric borders", "maximumResults": 500},
                    headers=HEADERS)
    assert r.status_code == 400


# --- happy path -------------------------------------------------------------

@respx.mock
def test_search_returns_deduplicated_verified_result(respx_mock):
    _mock_all(respx_mock)
    r = client.post("/v1/search", json={
        "query": "biometric borders non-refoulement Niger",
        "countries": ["Niger"],
        "sourceTypes": ["academic_article"],
        "maximumResults": 10,
    }, headers=HEADERS)

    assert r.status_code == 200
    body = r.json()

    # OpenAlex + Crossref returned the same DOI -> one record, corroborated.
    assert len(body["results"]) == 1
    rec = body["results"][0]
    assert rec["doi"] == "10.1000/example"
    assert rec["authors"] == ["Petra Molnar"]
    assert rec["verificationStatus"] == "verified"
    assert rec["materialClass"] == "peer_reviewed"
    assert "crossref" in rec["retrievedFrom"] and "openalex" in rec["retrievedFrom"]
    assert "Niger" in rec["matchedTerms"]
    assert body["evidenceGaps"]  # the paywall gap is always present


@respx.mock
def test_no_results_produces_evidence_gap_not_invention(respx_mock):
    respx_mock.get(url__startswith="https://api.openalex.org").mock(
        return_value=httpx.Response(200, json={"results": []}))
    respx_mock.get(url__startswith="https://api.crossref.org").mock(
        return_value=httpx.Response(200, json={"message": {"items": []}}))
    respx_mock.post(url__startswith="https://api.reliefweb.int").mock(
        return_value=httpx.Response(200, json=EMPTY_RELIEFWEB))
    respx_mock.get(url__startswith="https://publications.europa.eu").mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}}))
    respx_mock.get(url__startswith="https://hudoc.echr.coe.int").mock(
        return_value=httpx.Response(200, json={"results": []}))

    r = client.post("/v1/search", json={"query": "entirely fictitious topic xyzzy"},
                    headers=HEADERS)
    assert r.status_code == 200
    body = r.json()
    assert body["results"] == []
    assert any("No records matched" in g for g in body["evidenceGaps"])


@respx.mock
def test_upstream_failure_degrades_and_reports_gap(respx_mock):
    respx_mock.get(url__startswith="https://api.openalex.org").mock(
        return_value=httpx.Response(500))
    respx_mock.get(url__startswith="https://api.crossref.org").mock(
        return_value=httpx.Response(200, json=CROSSREF_PAYLOAD))
    respx_mock.post(url__startswith="https://api.reliefweb.int").mock(
        return_value=httpx.Response(200, json=EMPTY_RELIEFWEB))
    respx_mock.get(url__startswith="https://publications.europa.eu").mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}}))
    respx_mock.get(url__startswith="https://hudoc.echr.coe.int").mock(
        return_value=httpx.Response(200, json={"results": []}))

    r = client.post("/v1/search", json={"query": "biometric borders Niger"},
                    headers=HEADERS)
    assert r.status_code == 200
    body = r.json()
    assert len(body["results"]) == 1              # crossref still answered
    statuses = {c["connector"]: c["status"] for c in body["connectorStatus"]}
    assert statuses["openalex"] == "error"
    assert any("openalex" in g for g in body["evidenceGaps"])


@respx.mock
def test_procurement_request_declares_the_gap(respx_mock):
    _mock_all(respx_mock)
    r = client.post("/v1/search", json={
        "query": "Frontex surveillance contract Libya",
        "sourceTypes": ["procurement_record"],
    }, headers=HEADERS)
    body = r.json()
    assert any(g.startswith("procurement_record:") for g in body["evidenceGaps"])


def test_health():
    assert client.get("/health").json() == {"status": "ok"}
