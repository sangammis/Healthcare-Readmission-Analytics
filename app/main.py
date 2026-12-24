"""FastAPI service with readiness probes, authentication and analytics endpoints."""
import logging
import time
import uuid
import re
import requests
import psycopg
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from app.security import BodyLimitMiddleware, LoginLimiter, inference_slot
from pydantic import BaseModel, Field

from app.agent.nl2sql import run_nl2sql
from app.auth import authenticate_user, create_access_token, current_user, require_roles
from app.config import get_settings
from app.db import check_database
from app.analytics import dashboard_data
from app.ollama import OllamaError

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("healthcare_platform")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start environment=%s", settings.environment)
    yield
    logger.info("service_shutdown")


app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(BodyLimitMiddleware)
login_limiter = LoginLimiter()


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # Pydantic error details can contain submitted passwords or patient records.
    return JSONResponse(status_code=422, content={"detail": "Invalid request"})


@app.exception_handler(psycopg.Error)
@app.exception_handler(RuntimeError)
async def database_unavailable(request, exc):
    logger.warning("service_unavailable error_type=%s", type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Service unavailable"})


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("x-request-id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request_id):
        request_id = str(uuid.uuid4())
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.error("request_failed error_type=%s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Request could not be completed"})
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["x-request-id"] = request_id
    route = request.scope.get("route")
    logger.info(
        "http_request request_id=%s method=%s path=%s status=%s duration_ms=%s",
        request_id, request.method, getattr(route, "path", "<unmatched>"), response.status_code, elapsed_ms,
    )
    return response


@app.get("/health/live", tags=["health"])
def liveness():
    return {"status": "ok", "service": "api"}


@app.get("/health/ready", tags=["health"])
def readiness():
    try:
        check_database()
        return {"status": "ready", "database": "available"}
    except Exception as exc:
        logger.warning("readiness_check_failed error_type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unavailable"},
        )


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1500)


class BatchPredictionRequest(BaseModel):
    records: list[dict] = Field(min_length=1, max_length=500)
    explain_row: int | None = Field(default=None, ge=0, le=499)


@app.post("/api/v1/auth/login", tags=["authentication"])
def login(payload: LoginRequest, request: Request):
    client = request.client.host if request.client else "unknown"
    if not login_limiter.allow(client):
        raise HTTPException(status_code=429, detail="Too many login attempts", headers={"Retry-After": "60"})
    try:
        settings.signing_key()
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Authentication is not configured") from None
    user = authenticate_user(payload.username, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    return {
        "access_token": create_access_token(user["username"], user["role"]),
        "token_type": "bearer",
        "expires_in_minutes": settings.auth_token_minutes,
    }


@app.get("/api/v1/auth/me", tags=["authentication"])
def who_am_i(user: dict = Depends(current_user)):
    return user


@app.get("/api/v1/dashboard", tags=["analytics"])
def aggregate_dashboard(user: dict = Depends(current_user)):
    try:
        return dashboard_data()
    except (psycopg.Error, RuntimeError) as exc:
        logger.warning("dashboard_unavailable error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="The aggregate dashboard is unavailable. Verify the dbt marts are ready.",
        ) from exc


@app.get("/api/v1/platform", tags=["platform"])
def platform_info(user: dict = Depends(current_user)):
    return {
        "name": settings.app_name,
        "environment": settings.environment,
        "model_provider": settings.model_provider,
        "cloud_storage_configured": bool(settings.s3_bucket),
        "authenticated_user": user["username"],
        "role": user["role"],
        "nl2sql_enabled": settings.enable_nl2sql,
        "rag_enabled": settings.enable_rag,
        "reranker_enabled": settings.enable_reranker,
        "prediction_enabled": settings.prediction_enabled,
        "nl2sql_schema": settings.nl2sql_schema,
        "nl2sql_allowed_tables": sorted(
            name.strip() for name in settings.nl2sql_allowed_tables.split(",")
            if name.strip()
        ),
    }


@app.post("/api/v1/query", tags=["agent"])
def query_analytics(
    payload: QuestionRequest,
    user: dict = Depends(require_roles("admin", "analyst")),
):
    if not settings.enable_nl2sql:
        raise HTTPException(
            status_code=503,
            detail="NL-to-SQL is disabled. Enable it after dbt models are built.",
        )
    try:
        with inference_slot():
            result = run_nl2sql(payload.question)
    except OllamaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    except psycopg.errors.QueryCanceled:
        raise HTTPException(status_code=504, detail="Analytics query timed out") from None
    except psycopg.Error as exc:
        logger.warning("analytics_query_unavailable error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Analytics query unavailable") from None
    except requests.RequestException:
        raise HTTPException(
            status_code=503,
            detail="The configured local model is unavailable",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid analytics request") from None
    if result.get("error"):
        raise HTTPException(status_code=422, detail="The generated query could not be validated")
    metrics = result.get("llm_metrics", {})
    logger.info(
        "nl2sql_completed username=%s row_count=%s prompt_version=%s "
        "prompt_tokens=%s completion_tokens=%s model_duration_ms=%s",
        user["username"],
        len(result.get("rows", [])),
        metrics.get("prompt_version"),
        metrics.get("prompt_tokens"),
        metrics.get("completion_tokens"),
        metrics.get("total_duration_ms"),
    )
    return result


@app.post("/api/v1/knowledge/ask", tags=["knowledge"])
def ask_knowledge(
    payload: QuestionRequest,
    user: dict = Depends(current_user),
):
    if not settings.enable_rag:
        raise HTTPException(
            status_code=503,
            detail="RAG is disabled. Enable it after installing optional AI dependencies.",
        )
    try:
        from app.rag.service import ask_knowledge as run_rag
        with inference_slot():
            result = run_rag(payload.question)
    except OllamaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="Optional RAG dependencies are not installed",
        )
    except requests.RequestException:
        raise HTTPException(
            status_code=503,
            detail="The configured local model is unavailable",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid knowledge request") from None
    metrics = result.get("llm_metrics", {})
    logger.info(
        "rag_completed username=%s citation_count=%s prompt_version=%s "
        "prompt_tokens=%s completion_tokens=%s model_duration_ms=%s",
        user["username"],
        len(result.get("citations", [])),
        metrics.get("prompt_version"),
        metrics.get("prompt_tokens"),
        metrics.get("completion_tokens"),
        metrics.get("total_duration_ms"),
    )
    return result



@app.post("/api/v1/predict/batch", tags=["prediction"])
def predict_readmission_batch(
    payload: BatchPredictionRequest,
    user: dict = Depends(require_roles("admin", "analyst")),
):
    if not settings.prediction_enabled:
        raise HTTPException(
            status_code=503,
            detail="Prediction serving is disabled. Train and mount the approved model artifact first.",
        )
    try:
        from app.prediction import PredictionInputError, explain_prediction, predict_batch
        if payload.explain_row is not None and payload.explain_row >= len(payload.records):
            raise PredictionInputError("explain_row must identify a submitted record")
        result = predict_batch(payload.records)
        if payload.explain_row is not None:
            result["explanation"] = explain_prediction(payload.records[payload.explain_row])
            result["explanation"]["row_index"] = payload.explain_row
    except (FileNotFoundError, RuntimeError, ImportError) as exc:
        logger.warning("prediction_unavailable error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Prediction model is unavailable.")
    except PredictionInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.error("prediction_failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Prediction could not be completed.") from exc
    logger.info(
        "prediction_batch_completed username=%s row_count=%s model=%s",
        user["username"], len(result.get("predictions", [])), result.get("model_name"),
    )
    return result
