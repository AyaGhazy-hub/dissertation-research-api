"""EUR-Lex via the EU Publications Office Cellar SPARQL endpoint.

No API key. Public endpoint. It is, however, slow and easy to time out, so this
connector is deliberately date-bounded and degrades to an evidence gap rather
than guessing. Returns CELEX-identified legal acts (legislation / official docs).
"""
import re
from typing import Any, Dict, List

from app.connectors.base import fetch_json
from app.models import MaterialClass, SourceType, VerificationStatus

BASE = "https://publications.europa.eu/webapi/rdf/sparql"
NAME = "eurlex"
HANDLES = {SourceType.legislation, SourceType.treaty, SourceType.official_document}

_SPARQL = """
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex ?title ?date WHERE {{
  ?work cdm:resource_legal_id_celex ?celex ;
        cdm:work_date_document ?date .
  ?exp cdm:expression_belongs_to_work ?work ;
       cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
       cdm:expression_title ?title .
  FILTER(?date >= "{date_from}"^^<http://www.w3.org/2001/XMLSchema#date>)
  FILTER(?date <= "{date_to}"^^<http://www.w3.org/2001/XMLSchema#date>)
  {filters}
}}
LIMIT {limit}
"""


def _keywords(query: str) -> List[str]:
    stop = {"the", "and", "of", "in", "on", "for", "to", "a", "an", "with", "by"}
    words = [w for w in re.findall(r"[a-zA-Z]{4,}", query.lower()) if w not in stop]
    return words[:3]


async def search(req, limit: int) -> List[Dict[str, Any]]:
    kws = _keywords(req.query)
    if not kws:
        return []

    filters = "\n  ".join(
        f'FILTER(CONTAINS(LCASE(STR(?title)), "{k}"))' for k in kws
    )
    sparql = _SPARQL.format(
        date_from=(req.dateFrom.isoformat() if req.dateFrom else "2010-01-01"),
        date_to=(req.dateTo.isoformat() if req.dateTo else "2030-12-31"),
        filters=filters,
        limit=min(limit, 15),
    )

    data = await fetch_json(
        BASE,
        params={"query": sparql, "format": "application/sparql-results+json"},
        retries=1,
    )

    out: List[Dict[str, Any]] = []
    for b in data.get("results", {}).get("bindings", []):
        celex = b.get("celex", {}).get("value")
        title = b.get("title", {}).get("value")
        if not (celex and title):
            continue
        out.append({
            "authors": [],
            "title": title,
            "publicationDate": b.get("date", {}).get("value"),
            "sourceType": SourceType.legislation,
            "publisher": "European Union (EUR-Lex)",
            "doi": None,
            "url": f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}",
            "summary": None,
            "verificationStatus": VerificationStatus.verified,  # CELEX is a persistent official identifier
            "materialClass": MaterialClass.primary_legal,
            "retrievedFrom": NAME,
            "accessNote": f"CELEX {celex}. Verify the consolidated version before citing.",
        })
    return out
