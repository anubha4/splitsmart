from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import models  # noqa: F401  (registers tables on Base)
from app.database import Base, engine
from app.routers import auth, balances, currency, expenses, groups


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="SplitSmart",
    description="Expense splitting API with debt simplification.",
    version="0.1.0",
    lifespan=lifespan,
)


app.include_router(auth.router)
app.include_router(groups.router)
app.include_router(expenses.router)
app.include_router(balances.router)
app.include_router(currency.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
