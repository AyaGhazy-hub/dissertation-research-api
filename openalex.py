"""OpenAlex: open scholarly metadata. No API key. Polite pool via mailto."""
from typing import Any, Dict, List

from app.config import get_settings
from app.connectors.base import fetch_json
from app.models import MaterialClass, SourceType, VerificationStatus

BASE = "https://api.openalex.org/works"
NAME = "openalex"
HANDLES = {SourceType.academic_article, SourceType.book}


def _reconstruct_abstract(inv: Dict[str, List[int]] | None) -> str | None:
    """OpenAlex ships an inverted index, not prose. Rebuild it verbatim."""
    if not inv:
        return None
    positions: Dict[int, str] = {}
    for word, idxs in inv.items():
        for i in idxs:
            positions[i] = word
    if not positions:
        return None
    text = " ".join(positions[i] for i in sorted(positions))
    return text[:1200]


async def search(req, limit: int) -> List[Dict[str, Any]]:
    s = get_settings()
    filters = []
    if req.dateFrom:
        filters.append(f"from_publication_date:{req.dateFrom.isoformat()}")
    if req.dateTo:
        filters.append(f"to_publication_date:{req.dateTo.isoformat()}")

    params = {
        "search": req.query,
        "per-page": min(limit, 25),
        "mailto": s.contact_email,
    }
    if filters:
        params["filter"] = ",".join(filters)

    data = await fetch_json(BASE, params=params)
    out: List[Dict[str, Any]] = []

    for w in data.get("results", []):
        doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
        wtype = w.get("type") or ""
        stype = SourceType.book if wtype in {"book", "book-chapter", "monograph"} else SourceType.academic_article

        loc = (w.get("primary_location") or {})
        source = (loc.get("source") or {})
        url = loc.get("landing_page_url") or (f"https://doi.org/{doi}" if doi else w.get("id"))
        if not url:
            continue

        peer = bool(source.get("is_in_doaj")) or (source.get("type") in {"journal", "book series"})
        out.append({
            "authors": [
                a["author"]["display_name"]
                for a in w.get("authorships", [])
                if a.get("author", {}).get("display_name")
            ],
            "title": w.get("display_name") or "",
            "publicationDate": w.get("publication_date"),
            "sourceType": stype,
            "publisher": source.get("host_organization_name") or source.get("display_name"),
            "doi": doi,
            "url": url,
            "summary": _reconstruct_abstract(w.get("abstract_inverted_index")),
            "verificationStatus": VerificationStatus.verified if doi else VerificationStatus.partly_verified,
            "materialClass": MaterialClass.peer_reviewed if peer else MaterialClass.grey_literature,
            "retrievedFrom": NAME,
            "accessNote": None if w.get("open_access", {}).get("is_oa") else "Not open access; full text may require institutional access.",
        })

    return [r for r in out if r["title"]]
