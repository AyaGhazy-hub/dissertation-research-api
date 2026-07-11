# HeinOnline & university databases — what is actually possible

## Short answer

No. You cannot connect your Custom GPT to HeinOnline through your university
access, and you should not try.

## Why, concretely

HeinOnline's supported authentication methods are, per its own knowledge base:
IP whitelisting, an institutional username/password held by the account
administrator, EZProxy, and federated single sign-on (OpenAthens Keystone,
Shibboleth, SAML). Every one of these authenticates **an institution or a person
in a browser session**. None of them is an API credential, and none of them can
be handed to a server-to-server integration without breaking the licence.

Walk through your list:

| Route | Verdict |
|---|---|
| Official public HeinOnline search API | Does not exist as a self-serve product. Hein does make text-and-data-mining arrangements with institutions (some university libraries list HeinOnline among their TDM-permitted resources), but that is a negotiated licence, not a signup page |
| Institutional API access | Only via your library, negotiated with Hein. Realistic timeline: months. Realistic outcome for one LLM mini-dissertation: they will say no |
| Library proxy (EZProxy) | Designed for a human browser. Putting your proxy session into a backend is credential sharing |
| SSO / SAML | Authenticates a person interactively. A GPT Action cannot complete a SAML flow, and forcing it would mean storing your credentials |
| IP-based access | Would require your backend to sit on the university's whitelisted IP range. Render/Fly do not |
| Browser-based access by the GPT | Custom GPTs cannot drive an authenticated browser session on your behalf |
| Export / citation tools | **Yes — this is the compliant route** |
| Document upload | **Yes — this is the compliant route** |
| University-approved integration | Theoretically. Ask your librarian; do not build first and ask later |

And the things you correctly listed as off-limits — storing credentials in the
GPT, bypassing SSO, scraping against terms, sharing institutional logins,
exposing cookies or tokens — are off-limits. Beyond the licence breach, the
university would treat credential sharing as a disciplinary matter, and Hein
routinely cuts off institutional access when it detects automated harvesting.
That risk lands on the whole faculty, not just you.

## What to do instead — the workflow that actually works

The division of labour is: **the middleware finds and verifies the record; you
retrieve the full text; the GPT reads what you lawfully give it.**

1. **Discovery via metadata.** OpenAlex and Crossref index the same law journals
   HeinOnline hosts. You get the author, full title, journal, year, volume and
   DOI — which is everything a PULP footnote needs except the pinpoint page.
2. **Retrieval by you.** Take the DOI or title into HeinOnline through normal
   browser access and download the PDF, as you are licensed to do.
3. **Analysis by upload.** Attach the lawfully obtained PDF to the GPT (or use
   Knowledge files). Reading a document you legitimately possess is fine; having
   a bot harvest a subscription database is not.
4. **Zotero as the spine.** Export from HeinOnline into Zotero, keep the PDFs
   there, and let Zotero generate the PULP-adjacent metadata. You already have
   Zotero in this project.

This is not a consolation prize. It is faster than an API would be, because the
bottleneck in doctrinal work is reading, not fetching.

## One honest caveat

I have not verified current HeinOnline TDM licensing terms against their contract
documentation — those terms are not public. Before relying on anything above,
send one email to the UP law librarian: *"Does our HeinOnline licence permit
programmatic or API access for research, and if so under what conditions?"* That
email costs you five minutes and settles it definitively.

---

# Phase 2 — proposed endpoints

Build these only once phase 1 is deployed and the GPT is reliably calling it.
Ordered by ratio of dissertation value to engineering cost.

### 1. `POST /v1/citations/pulp` — highest value, lowest cost
Input: a DOI, or a record from `/v1/search`. Output: a PULP-formatted footnote
built **only** from registry fields, with `[VERIFY: page range]` markers where
data is missing. No LLM in the loop, so it cannot hallucinate a volume number.
This directly serves the two flagged citation problems in your bibliography
(Beduschi's volume/pages; Rinaldi & Teo and Ibsais publication details).

### 2. `POST /v1/claims/verify`
Input: a proposition plus a proposed citation. Output: does the cited work exist
(DOI resolves? ECLI resolves?), do its title/abstract/keywords support the
proposition, and a `supported / unsupported / cannot_determine` verdict. Deliberately
conservative — it verifies *existence and plausibility*, never *truth*. It is the
single best defence against hallucinated authority in the final draft.

### 3. `POST /v1/authorities/search`
Doctrinal-only search: HUDOC, EUR-Lex CELEX, CJEU (CURIA), plus UN treaty-body
jurisprudence where machine-readable. Returns case name, ECLI, date, and finality
status. The AU/African Commission gap stays a gap — flag it, don't fake it.

### 4. `POST /v1/sources/inspect`
Given a URL or DOI: resolve it, report whether it is live, whether it is open
access, the publisher's actual identity, and whether the landing page matches the
claimed metadata. Catches dead links and predatory-journal masquerades before
they reach the examiner.

### 5. `POST /v1/evidence/matrix`
Given a research sub-question and a set of records, return a matrix of
state × mechanism (your seven mechanisms) × evidentiary status (documented /
reported / analytical / gap). This operationalises the evidentiary ladder you
already committed to. It is the most useful endpoint for Chapter 3 and the most
work to build — the classification must be rule-based, not model-generated, or it
reintroduces exactly the fabrication risk the whole system exists to prevent.

### 6. `POST /v1/projects/investigate`
Given a named project (MIDAS in Niger, PISCES in Nigeria, the Senegal biometric
ID rollout), aggregate everything found across connectors plus a manually curated
seed file of EUTF project fiches. Because the procurement and funding layer has no
API, this endpoint is **mostly a curated dataset with a search interface over it**.
Be honest about that in the methodology: it is your hand-built evidence base,
not an automated one.
