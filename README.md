# Dissertation Research Middleware API

Research backend for a Custom GPT supporting an LLM mini-dissertation on AI
surveillance, asylum externalisation and human rights in West and North Africa.

The single design commitment: **the service never generates a source.** Every
field is copied from an upstream registry or left null. Where a source type
cannot be reached, the response says so in `evidenceGaps` instead of guessing.

---

## Folder structure

```
research-api/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app, CORS, auth, error handlers, logging
│   ├── config.py            # env-var settings only; no secrets in code
│   ├── models.py            # request/response schemas
│   ├── security.py          # X-API-Key check (constant-time, fails closed)
│   ├── service.py           # fan-out, dedupe, relevance, evidence gaps
│   └── connectors/
│       ├── base.py          # shared HTTP client, timeouts, retries, 429 handling
│       ├── openalex.py      # academic_article, book        (no key)
│       ├── crossref.py      # academic_article, book        (no key)
│       ├── reliefweb.py     # human_rights_report, official (no key)
│       ├── eurlex.py        # legislation, treaty (EU)      (no key, SPARQL)
│       └── hudoc.py         # case_law (ECtHR)              (no key, undocumented)
├── tests/test_search.py     # 10 tests, fully offline (respx-mocked)
├── requirements.txt
├── .env.example
├── Dockerfile
├── render.yaml
└── openapi.yaml             # paste this into GPT Builder → Actions
```

---

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste into API_KEYS
# also set CONTACT_EMAIL to your real address (OpenAlex/Crossref require it)

uvicorn app.main:app --reload
```

Test it:

```bash
curl -X POST http://localhost:8000/v1/search \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_KEY" \
  -d '{
        "query": "biometric identification and non-refoulement in Niger",
        "countries": ["Niger"],
        "sourceTypes": ["academic_article", "human_rights_report"],
        "dateFrom": "2018-01-01",
        "maximumResults": 8
      }'
```

Run the suite:

```bash
pytest -q          # 10 passed
```

---

## Example response (abridged, real shape)

```json
{
  "query": "biometric identification and non-refoulement in Niger",
  "results": [
    {
      "authors": ["Petra Molnar"],
      "title": "Technological Testing Grounds: Migration Management Experiments",
      "publicationDate": "2020-11-01",
      "sourceType": "academic_article",
      "publisher": "European Digital Rights",
      "doi": "10.xxxx/xxxxx",
      "url": "https://doi.org/10.xxxx/xxxxx",
      "summary": "<abstract exactly as registered — not written by this service>",
      "relevance": "Matched on: biometric, Niger, refoulement. Classified as peer_reviewed and retrieved from crossref, openalex. Relevance is a metadata match only, not a substantive assessment.",
      "matchedTerms": ["biometric", "Niger", "refoulement"],
      "verificationStatus": "verified",
      "materialClass": "peer_reviewed",
      "retrievedFrom": "crossref, openalex",
      "accessNote": "Not open access; full text may require institutional access."
    }
  ],
  "evidenceGaps": [
    "procurement_record: No procurement connector is enabled. EU procurement notices (TED) require an API key…",
    "Paywalled scholarship (HeinOnline, Westlaw, Brill, OUP) is not searched by this service…"
  ],
  "connectorStatus": [
    {"connector": "openalex", "status": "ok", "resultCount": 8},
    {"connector": "hudoc", "status": "skipped", "detail": "Does not serve the requested source types."}
  ]
}
```

`verificationStatus` is earned, not asserted:

| Status | Means |
|---|---|
| `verified` | A persistent identifier resolved (DOI / CELEX / ECLI) **or** two independent registries returned the same record |
| `partly_verified` | Authoritative metadata, no persistent identifier |
| `unverified` | Incomplete metadata — check before citing |
| `unavailable` | The connector could not be reached |

---

## Deploy to Render (free tier, ~10 minutes)

1. Push this folder to a **private** GitHub repo. Confirm `.env` is **not** committed (only `.env.example`).
2. Render → **New → Web Service** → connect the repo. `render.yaml` is picked up automatically.
3. Environment → add:
   - `API_KEYS` = your generated key
   - `CONTACT_EMAIL` = your university email
4. Deploy. Note the URL, e.g. `https://dissertation-research-api.onrender.com`.
5. Check `https://<your-url>/health` returns `{"status":"ok"}`.

> Render's free tier sleeps after inactivity, so the first GPT call may take
> ~30 seconds and can time out. If that becomes annoying, the cheapest paid
> instance or Fly.io's always-on free allowance fixes it.

Fly.io alternative: `fly launch` (it will detect the Dockerfile), then
`fly secrets set API_KEYS=… CONTACT_EMAIL=…`, then `fly deploy`.

---

## GPT Builder checklist — exactly what to paste where

| # | Where in GPT Builder | What to paste |
|---|---|---|
| 1 | **Configure → Instructions** | The contents of `GPT_INSTRUCTIONS.md` |
| 2 | **Configure → Actions → Schema** | The contents of `openapi.yaml`, **with `servers[0].url` changed to your real Render URL** (no trailing slash, no `/v1` — the path already includes it) |
| 3 | **Actions → Authentication** | Type: **API Key** · Auth Type: **Custom** · Custom Header Name: `X-API-Key` · API Key: the value of `API_KEYS` |
| 4 | **Actions → Privacy policy** | Any URL you control; GPT Builder requires one before publishing |
| 5 | **Test** (right-hand preview) | Ask: *"Find peer-reviewed scholarship on biometric border surveillance in Niger since 2018."* Confirm the Action fires and returns real DOIs |

Test checklist after wiring up:

- [ ] `/health` responds
- [ ] Action appears as `searchDissertationSources` in the builder
- [ ] A search with a nonsense query returns `results: []` **and the GPT says so** rather than inventing sources
- [ ] Removing the API key from Builder produces a 401, not a silent fallback to the GPT's memory
- [ ] Asking for `procurement_record` produces the evidence-gap sentence
- [ ] Asking for an ECtHR case (e.g. *Hirsi Jamaa*) returns a HUDOC URL you can open

---

## What needs a key, and what needs permission

| Source | Status |
|---|---|
| OpenAlex, Crossref | **Works now.** No key. Just supply `CONTACT_EMAIL` for the polite pool |
| ReliefWeb (OCHA) | **Works now.** No key. Documented public API |
| EUR-Lex (Cellar SPARQL) | **Works now.** No key. Slow; fails soft |
| HUDOC (ECtHR) | **Works now.** No key, no login. But it is the front end's own JSON endpoint, not a supported public API — it may change without notice |
| TED (EU procurement) | Needs a free API key from the EU. Not wired in |
| CORE (OA full text) | Needs a free API key |
| African Union treaties / ECOWAS | **No API exists.** Manual work |
| Refworld | **No public API.** Manual |
| African Court / African Commission | **No API.** Use the AfricanLII / court websites by hand |
| HeinOnline, Westlaw, Lexis, Brill | See below — **do not attempt** |

---

## Limitations, stated up front

- **Metadata, not full text.** For paywalled work you get the record and the DOI; you read the article through the university subscription. That is the correct division of labour anyway.
- **African legal material is badly served by APIs.** AU treaties, African Commission communications, ECOWAS Court judgments, and national legislation in the eight focal states have no machine-readable interface. The GPT will systematically under-return African primary law relative to European law — which is, ironically, a small instance of the asymmetry the dissertation is about. Say so in the methodology; don't let the tool's bias become the argument's bias.
- **Procurement and funding records** — the empirical spine of the EUTF/Frontex argument — are PDFs. They must be collected by hand.
- **HUDOC coverage is ECtHR only.** No CJEU. (Add EUR-Lex CELEX `6…` queries or a CURIA connector in phase 2.)
- **Relevance scoring is a keyword match**, deliberately. Substantive relevance is your judgement, not the middleware's.
- Render free tier cold-starts; long EUR-Lex SPARQL queries can time out and will be reported as a gap.
