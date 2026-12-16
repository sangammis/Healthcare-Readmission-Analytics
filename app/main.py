"""FastAPI service with liveness/readiness probes and request logs."""
import logging
import time
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from app.config import get_settings
from app.db import check_database

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("healthcare_platform")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start environment=%s", settings.environment)
    yield
    logger.info("service_shutdown")

app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["x-request-id"] = request_id
    logger.info("http_request request_id=%s method=%s path=%s status=%s duration_ms=%s",
                request_id, request.method, request.url.path, response.status_code, elapsed_ms)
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
        return JSONResponse(status_code=503, content={"status": "not_ready", "database": "unavailable"})

@app.get("/api/v1/platform", tags=["platform"])
def platform_info():
    return {"name": settings.app_name, "environment": settings.environment,
            "model_provider": settings.model_provider, "cloud_storage_configured": bool(settings.s3_bucket)}
