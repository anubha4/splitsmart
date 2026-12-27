from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.observability import configure_logging, request_logging_middleware
from app.routers import auth, balances, currency, expenses, groups, payments, stats

configure_logging(settings.log_level)

app = FastAPI(
    title="SplitSmart",
    description="Expense splitting API with debt simplification.",
    version="0.1.0",
)
app.middleware("http")(request_logging_middleware)

STATIC_DIR = Path(__file__).parent / "static"


@app.middleware("http")
async def frontend_security_headers(request: Request, call_next):
    """The web page may only load scripts and styles from our own server.

    Applied to the frontend only: the Swagger page (/docs) loads its files from a CDN.
    """
    response = await call_next(request)
    if request.url.path.startswith("/app"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


app.include_router(auth.router)
app.include_router(groups.router)
app.include_router(expenses.router)
app.include_router(balances.router)
app.include_router(currency.router)
app.include_router(payments.router)
app.include_router(stats.router)


@app.get("/", include_in_schema=False)
def root():
    """Anyone who opens the bare link lands on the web app."""
    return RedirectResponse(url="/app/")


@app.get("/health", tags=["meta"])
def health():
    """Liveness: the process is up. Cheap, so hosting platforms can ping it often."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["meta"])
def ready(db: Session = Depends(get_db)):
    """Readiness: the app can also reach its database."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ready", "database": "ok"}


# The web app (plain HTML, CSS and JavaScript) is served by the API itself.
app.mount("/app", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
