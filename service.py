"""Orchestration: fan out to connectors, deduplicate, score relevance, report gaps.

Two rules govern this file:
  1. Nothing here writes a metadata value. Fields are copied from upstream or null.
  2. Every source type the user asked for that we cannot actually serve produces an
     explicit evidence gap, never a silent empty list.
"""
import asyncio
import logging
import re
from typing import Any, Dict, List, Set, Tuple

from app.config import get_settings
from app.connectors import crossref, eurlex, hudoc, openalex, reliefweb
from app.connectors.base import ConnectorError
from app.models import (
    ConnectorStatus,
    MaterialClass,
    SearchRequest,
    SearchResponse,
    SearchResult,
    SourceType,
    VerificationStatus,
)

logger = logging.getLogger(__name__)

CONNECTORS = [openalex, crossref, reliefweb, eurlex, hudoc]

# Source types no free, lawful, machine-readable API currently covers well.
UNSERVED: Dict[SourceType, str] = {
    SourceType.procurement_record: (
        "No procurement connector is enabled. EU procurement notices (TED) require an "
        "API key; EU Trust Fund for Africa and Frontex contract data are published as "
        "PDF/HTML and must be collected by hand."
    ),
    SourceType.funding_record: (
        "No funding connector is enabled. EUTF for Africa, NDICI and Frontex budget "
        "lines are not exposed through an open API; use the EU Financial Transparency "
        "System and the EUTF project fiches manually."
    ),
    SourceType.treaty: (
        "Treaty coverage is partial: EUR-Lex returns EU agreements, but African Union "
        "treaties and their ratification tables (au.int) have no public API and must be "
        "checked manually against the AU treaty list."
    ),
}

_STOP = {
    "the", "and", "of", "in", "on", "for", "to", "a", "an", "with", "by", "how",
    "what", "does", "do", "is", "are", "that", "this", "from", "into", "at",
}


def _terms(query: str) -> Set[str]:
    return {w for w in re.findall(r"[a-zA-Z]{4,}", query.lower()) if w not in _STOP}


def _norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", t.lower())[:90]


def _score(rec: Dict[str, Any], terms: Set[str], countries: List[str]) -> Tuple[int, List[str]]:
    haystack = " ".join(
        str(x) for x in [rec.get("title"), rec.get("summary"), rec.get("publisher")] if x
    ).lower()
    matched = sorted(t for t in terms if t in haystack)
    score = len(matched) * 2
    for c in countries or []:
        if c.lower() in haystack:
            score += 3
            matched.append(c)
    if rec.get("doi"):
        score += 1
    if rec.get("materialClass") in (MaterialClass.primary_legal, MaterialClass.official):
        score += 2
    return score, matched


def _relevance_sentence(rec: Dict[str, Any], matched: List[str]) -> str:
    if not matched:
        return (
            "Returned by the upstream search for this query, but no query term appears "
            "in the retrievable metadata. Assess relevance from the full text."
        )
    return (
        f"Matched on: {', '.join(matched)}. Classified as {rec['materialClass'].value} "
        f"and retrieved from {rec['retrievedFrom']}. Relevance is a metadata match only, "
        "not a substantive assessment."
    )


async def _run(mod, req: SearchRequest, per_connector: int):
    name = getattr(mod, "NAME")
    try:
        records = await mod.search(req, per_connector)
        return name, records, ConnectorStatus(connector=name, status="ok", resultCount=len(records))
    except ConnectorError as exc:
        logger.warning("connector %s failed: %s", name, exc)
        return name, [], ConnectorStatus(connector=name, status="error", detail=str(exc)[:200])
    except Exception as exc:  # never let one connector take down the request
        logger.exception("connector %s crashed", name)
        return name, [], ConnectorStatus(connector=name, status="error", detail=type(exc).__name__)


async def run_search(req: SearchRequest) -> SearchResponse:
    settings = get_settings()
    wanted: Set[SourceType] = set(req.sourceTypes) if req.sourceTypes else set(SourceType)

    active = [m for m in CONNECTORS if getattr(m, "HANDLES") & wanted]
    skipped = [m for m in CONNECTORS if m not in active]

    per_connector = max(5, min(req.maximumResults, settings.max_results_cap))
    outcomes = await asyncio.gather(*[_run(m, req, per_connector) for m in active])

    statuses: List[ConnectorStatus] = [o[2] for o in outcomes]
    statuses += [
        ConnectorStatus(connector=getattr(m, "NAME"), status="skipped",
                        detail="Does not serve the requested source types.")
        for m in skipped
    ]

    # --- merge + dedupe (DOI first, then normalised title) ---
    by_key: Dict[str, Dict[str, Any]] = {}
    for _, records, _st in outcomes:
        for rec in records:
            if rec.get("sourceType") not in wanted:
                continue
            key = f"doi:{rec['doi'].lower()}" if rec.get("doi") else f"ttl:{_norm_title(rec['title'])}"
            existing = by_key.get(key)
            if existing is None:
                rec["corroboratedBy"] = {rec["retrievedFrom"]}
                by_key[key] = rec
            else:
                # Two independent registries agreeing is the strongest signal we have.
                existing["corroboratedBy"].add(rec["retrievedFrom"])
                for field in ("doi", "summary", "publisher", "publicationDate"):
                    if not existing.get(field) and rec.get(field):
                        existing[field] = rec[field]
                if len(existing["corroboratedBy"]) > 1:
                    existing["verificationStatus"] = VerificationStatus.verified

    terms = _terms(req.query)
    scored = []
    for rec in by_key.values():
        score, matched = _score(rec, terms, req.countries or [])
        rec["relevance"] = _relevance_sentence(rec, matched)
        rec["matchedTerms"] = matched
        rec["retrievedFrom"] = ", ".join(sorted(rec.pop("corroboratedBy")))
        scored.append((score, rec))

    scored.sort(key=lambda x: -x[0])
    results = [SearchResult(**rec) for _s, rec in scored[: req.maximumResults]]

    # --- evidence gaps ---
    gaps: List[str] = []
    for st in sorted(wanted, key=lambda s: s.value):
        if st in UNSERVED:
            gaps.append(f"{st.value}: {UNSERVED[st]}")
    for st_ in statuses:
        if st_.status == "error":
            gaps.append(
                f"{st_.connector}: upstream unavailable for this request "
                f"({st_.detail}). Absence of results from this source is not evidence of absence."
            )
    if not results:
        gaps.append(
            "No records matched. Broaden the query, drop the country filter, or widen "
            "the date range before concluding that no scholarship or authority exists."
        )
    gaps.append(
        "Paywalled scholarship (HeinOnline, Westlaw, Brill, OUP) is not searched by this "
        "service. Use OpenAlex/Crossref metadata here, then retrieve the full text through "
        "your university subscription."
    )

    return SearchResponse(
        query=req.query, results=results, evidenceGaps=gaps, connectorStatus=statuses
    )
