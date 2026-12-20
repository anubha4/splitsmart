from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.routers import auth, balances, currency, expenses, groups


app = FastAPI(
    title="SplitSmart",
    description="Expense splitting API with debt simplification.",
    version="0.1.0",
)


app.include_router(auth.router)
app.include_router(groups.router)
app.include_router(expenses.router)
app.include_router(balances.router)
app.include_router(currency.router)


@app.get("/", include_in_schema=False)
def root():
    """Anyone who opens the bare link lands on the interactive API docs."""
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
