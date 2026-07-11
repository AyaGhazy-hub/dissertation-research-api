"""HUDOC (European Court of Human Rights case law).

Caveat, stated plainly: HUDOC exposes a JSON query endpoint used by its own web
front end. The Council of Europe does not publish it as a supported public API.
It works, it is not scraping HTML, and it is not behind any access control - but
it can change without notice. The connector therefore fails soft and reports an
evidence gap rather than substituting invented case law.
"""
from typing import Any, Dict, List

from app.connectors.base import fetch_json
from app.models import MaterialClass, SourceType, VerificationStatus

BASE = "https://hudoc.echr.coe.int/app/query/results"
NAME = "hudoc"
HANDLES = {SourceType.case_law}

_SELECT = "itemid,docname,appno,ecli,judgementdate,importance,originatingbody"


async def search(req, limit: int) -> List[Dict[str, Any]]:
    clauses = ['contentsitename:ECHR', f'(fulltext:"{req.query}")']
    if req.dateFrom:
        clauses.append(f'kpdate>="{req.dateFrom.isoformat()}"')
    if req.dateTo:
        clauses.append(f'kpdate<="{req.dateTo.isoformat()}"')

    params = {
        "query": " AND ".join(clauses),
        "select": _SELECT,
        "sort": "",
        "start": 0,
        "length": min(limit, 20),
    }

    data = await fetch_json(BASE, params=params, retries=1)
    out: List[Dict[str, Any]] = []

    for r in data.get("results", []):
        c = r.get("columns", {})
        itemid = c.get("itemid")
        docname = c.get("docname")
        if not (itemid and docname):
            continue
        ecli = c.get("ecli")
        out.append({
            "authors": [],
            "title": docname,
            "publicationDate": (c.get("judgementdate") or "")[:10] or None,
            "sourceType": SourceType.case_law,
            "publisher": "European Court of Human Rights",
            "doi": None,
            "url": f"https://hudoc.echr.coe.int/eng?i={itemid}",
            "summary": None,
            "verificationStatus": VerificationStatus.verified if ecli else VerificationStatus.partly_verified,
            "materialClass": MaterialClass.primary_legal,
            "retrievedFrom": NAME,
            "accessNote": (
                f"Application no {c.get('appno')}. ECLI: {ecli}. "
                "Confirm the judgment is final and check the operative paragraphs before citing."
                if ecli else "Confirm the judgment is final before citing."
            ),
        })
    return out
