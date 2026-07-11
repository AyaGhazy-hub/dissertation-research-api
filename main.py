"""FastAPI application entrypoint."""
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.connectors.base import close_client
from app.models import ErrorResponse, SearchRequest, SearchResponse
from app.security import require_api_key
from app.service import run_search

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("research-api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


app = FastAPI(
    title="Dissertation Research Search API",
    version="1.0.0",
    description=(
        "Research middleware for a dissertation on AI surveillance, asylum "
        "externalisation and human rights in West and North Africa. Returns only "
        "metadata supplied by upstream registries; it never generates sources."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
    max_age=600,
)


@app.middleware("http")
async def request_log(request: Request, call_next):
    rid = str(uuid.uuid4())[:8]
    start = time.perf_counter()
    response = await call_next(request)
    # Log the shape of the request, never the research content or the key.
    logger.info(
        "rid=%s %s %s -> %s in %.0fms",
        rid, request.method, request.url.path, response.status_code,
        (time.perf_counter() - start) * 1000,
    )
    response.headers["X-Request-ID"] = rid
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content=ErrorResponse(
            error="invalid_request",
            message="; ".join(f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in exc.errors())[:500],
        ).model_dump(),
    )


@app.exception_handler(StarletteHTTPException)
async def http_handler(request: Request, exc: StarletteHTTPException):
    codes = {401: "unauthorized", 404: "not_found", 429: "rate_limited"}
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error=codes.get(exc.status_code, "error"),
            message=str(exc.detail),
        ).model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    logger.exception("unhandled error")
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            error="internal_error",
            message="The research service failed. Do not treat this as an absence of sources.",
        ).model_dump(),
    )


@app.get("/health", tags=["ops"])
async def health():
    return {"status": "ok"}


@app.post(
    "/v1/search",
    response_model=SearchResponse,
    operation_id="searchDissertationSources",
    summary="Search academic, legal, official and human-rights sources",
    tags=["search"],
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def search(req: SearchRequest, _key: str = Depends(require_api_key)) -> SearchResponse:
    """Fan out to OpenAlex, Crossref, ReliefWeb, EUR-Lex and HUDOC.

    Returns deduplicated records with a verification status and explicit evidence
    gaps. Never fabricates a source.
    """
    return await run_search(req)
