"""ReliefWeb (OCHA): documented public API. Humanitarian + human-rights reporting.

Covers a lot of UNHCR / IOM / NGO reporting on the Sahel and North Africa,
which is exactly the grey-literature layer this dissertation needs.
"""
from typing import Any, Dict, List

from app.config import get_settings
from app.connectors.base import fetch_json
from app.models import MaterialClass, SourceType, VerificationStatus

BASE = "https://api.reliefweb.int/v1/reports"
NAME = "reliefweb"
HANDLES = {SourceType.human_rights_report, SourceType.official_document}

_OFFICIAL_HINTS = ("UN ", "UNHCR", "OHCHR", "IOM", "European Commission", "Frontex", "African Union")


async def search(req, limit: int) -> List[Dict[str, Any]]:
    s = get_settings()
    conditions: List[Dict[str, Any]] = [
        {"field": "title", "value": req.query, "operator": "OR"},
    ]
    if req.countries:
        conditions.append({"field": "country.name", "value": req.countries, "operator": "OR"})

    date_filter = {}
    if req.dateFrom:
        date_filter["from"] = f"{req.dateFrom.isoformat()}T00:00:00+00:00"
    if req.dateTo:
        date_filter["to"] = f"{req.dateTo.isoformat()}T00:00:00+00:00"

    filters = {"operator": "AND", "conditions": conditions}
    if date_filter:
        filters["conditions"].append({"field": "date.original", "value": date_filter})

    body = {
        "appname": s.user_agent,
        "query": {"value": req.query, "operator": "AND"},
        "filter": filters,
        "limit": min(limit, 25),
        "fields": {
            "include": ["title", "url", "date.original", "source.name", "body", "format.name"]
        },
    }

    data = await fetch_json(BASE, method="POST", json_body=body, params={"appname": s.user_agent})
    out: List[Dict[str, Any]] = []

    for item in data.get("data", []):
        f = item.get("fields", {})
        title = f.get("title")
        url = f.get("url")
        if not (title and url):
            continue
        sources = [x.get("name") for x in (f.get("source") or []) if x.get("name")]
        publisher = "; ".join(sources) if sources else None
        official = any(h.lower() in (publisher or "").lower() for h in _OFFICIAL_HINTS)
        body_text = (f.get("body") or "")[:800] or None

        out.append({
            "authors": [],  # ReliefWeb reports are institutional, not personally authored
            "title": title,
            "publicationDate": (f.get("date") or {}).get("original", "")[:10] or None,
            "sourceType": SourceType.official_document if official else SourceType.human_rights_report,
            "publisher": publisher,
            "doi": None,
            "url": url,
            "summary": body_text,
            "verificationStatus": VerificationStatus.partly_verified,
            "materialClass": MaterialClass.official if official else MaterialClass.grey_literature,
            "retrievedFrom": NAME,
            "accessNote": "ReliefWeb mirrors the publisher's document; cite the original publisher, not ReliefWeb.",
        })

    return out
