"""Structured (JSON) logging, a request-logging middleware and request IDs."""
import json
import logging
import re
import time
import uuid

from fastapi import Request

request_logger = logging.getLogger("splitsmart.request")
VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class JsonFormatter(logging.Formatter):
    """One JSON object per log line, easy for log tools to search and filter."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    app_logger = logging.getLogger("splitsmart")
    app_logger.handlers = [handler]
    app_logger.setLevel(level.upper())


async def request_logging_middleware(request: Request, call_next):
    # Reuse the caller's request id if it looks safe, otherwise make a new one.
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex[:12]
    started = time.perf_counter()

    fields = {"request_id": request_id, "method": request.method, "path": request.url.path}
    try:
        response = await call_next(request)
    except Exception:
        request_logger.exception("unhandled error", extra={"fields": fields})
        raise

    fields["status"] = response.status_code
    fields["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
    # Render pings /health every few seconds; keep that noise out of normal logs.
    level = logging.DEBUG if request.url.path == "/health" else logging.INFO
    request_logger.log(level, "request", extra={"fields": fields})

    response.headers["X-Request-ID"] = request_id
    return response
