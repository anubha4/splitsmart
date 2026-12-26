from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.models import User
from app.schemas import ConversionOut
from app.services.currency import (
    RateServiceUnavailable,
    UnsupportedCurrency,
    convert_to_paise,
)

router = APIRouter(prefix="/currency", tags=["currency"])


@router.get("/convert", response_model=ConversionOut)
def convert(
    amount: Decimal = Query(gt=0, max_digits=12, decimal_places=2, description="e.g. 10.50"),
    from_currency: str = Query(pattern="^[A-Za-z]{3}$", description="3-letter code, e.g. USD"),
    current_user: User = Depends(get_current_user),
):
    """Convert a foreign amount to INR paise, so it can be used in an expense."""
    try:
        rate, paise = convert_to_paise(amount, from_currency)
    except UnsupportedCurrency as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except RateServiceUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    return ConversionOut(
        amount=amount,
        from_currency=from_currency.upper(),
        to_currency="INR",
        rate=rate,
        amount_paise=paise,
    )
