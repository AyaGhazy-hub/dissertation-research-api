"""Crossref: authoritative DOI registration metadata. No API key."""
from typing import Any, Dict, List

from app.config import get_settings
from app.connectors.base import fetch_json
from app.models import MaterialClass, SourceType, VerificationStatus

BASE = "https://api.crossref.org/works"
NAME = "crossref"
HANDLES = {SourceType.academic_article, SourceType.book}

_BOOKISH = {"book", "book-chapter", "monograph", "edited-book", "reference-book"}


def _date(item: Dict[str, Any]) -> str | None:
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    p = parts[0]
    if not p or p[0] is None:
        return None
    return "-".join(f"{v:02d}" if i else str(v) for i, v in enumerate(p))


async def search(req, limit: int) -> List[Dict[str, Any]]:
    s = get_settings()
    params: Dict[str, Any] = {
        "query.bibliographic": req.query,
        "rows": min(limit, 25),
        "mailto": s.contact_email,
        "select": "DOI,title,author,issued,container-title,publisher,type,URL,abstract",
    }
    filt = []
    if req.dateFrom:
        filt.append(f"from-pub-date:{req.dateFrom.isoformat()}")
    if req.dateTo:
        filt.append(f"until-pub-date:{req.dateTo.isoformat()}")
    if filt:
        params["filter"] = ",".join(filt)

    data = await fetch_json(BASE, params=params)
    out: List[Dict[str, Any]] = []

    for item in data.get("message", {}).get("items", []):
        titles = item.get("title") or []
        if not titles:
            continue
        doi = item.get("DOI")
        ctype = item.get("type", "")
        stype = SourceType.book if ctype in _BOOKISH else SourceType.academic_article

        authors = []
        for a in item.get("author", []) or []:
            name = " ".join(x for x in [a.get("given"), a.get("family")] if x) or a.get("name")
            if name:
                authors.append(name)

        container = (item.get("container-title") or [None])[0]
        out.append({
            "authors": authors,
            "title": titles[0],
            "publicationDate": _date(item),
            "sourceType": stype,
            "publisher": container or item.get("publisher"),
            "doi": doi,
            "url": item.get("URL") or (f"https://doi.org/{doi}" if doi else None),
            "summary": item.get("abstract"),
            "verificationStatus": VerificationStatus.verified if doi else VerificationStatus.partly_verified,
            "materialClass": MaterialClass.peer_reviewed if ctype == "journal-article" else MaterialClass.unknown,
            "retrievedFrom": NAME,
            "accessNote": "Crossref supplies registration metadata only; full text access depends on the publisher.",
        })

    return [r for r in out if r["url"]]
