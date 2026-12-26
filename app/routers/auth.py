import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.database import get_db
from app.models import User
from app.rate_limit import client_ip, limiter
from app.schemas import Token, UserCreate, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("splitsmart.auth")

# (max requests, window in seconds)
REGISTER_LIMIT = (5, 60)         # per IP address
LOGIN_IP_LIMIT = (20, 60)        # per IP address
LOGIN_ACCOUNT_LIMIT = (5, 60)    # per account, so guessing one password from many IPs is also slowed


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: UserCreate, request: Request, db: Session = Depends(get_db)):
    limiter.check(f"register:{client_ip(request)}", *REGISTER_LIMIT)
    email = data.email.lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(name=data.name, email=email, hashed_password=hash_password(data.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info("user registered", extra={"fields": {"user_id": user.id}})
    return user


@router.post("/login", response_model=Token)
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    limiter.check(f"login-ip:{client_ip(request)}", *LOGIN_IP_LIMIT)
    limiter.check(f"login-account:{form.username.lower()}", *LOGIN_ACCOUNT_LIMIT)
    # OAuth2 form calls the email field "username"
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    if not user or not verify_password(form.password, user.hashed_password):
        logger.warning("failed login", extra={"fields": {"ip": client_ip(request)}})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user
