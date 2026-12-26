from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "dev-secret-change-me-use-a-long-random-string-in-production"


class Settings(BaseSettings):
    """All configuration comes from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # set to "production" when deployed
    secret_key: str = DEFAULT_SECRET_KEY
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    database_url: str = "sqlite:///./splitsmart.db"
    rate_limit_enabled: bool = True
    log_level: str = "INFO"

    @model_validator(mode="after")
    def use_psycopg_driver_for_postgres(self):
        # Hosting platforms hand out "postgres://..." or "postgresql://..." URLs.
        # SQLAlchemy needs to be told which driver to use, so we add it here.
        for prefix in ("postgres://", "postgresql://"):
            if self.database_url.startswith(prefix):
                self.database_url = "postgresql+psycopg://" + self.database_url[len(prefix):]
        return self

    @model_validator(mode="after")
    def refuse_default_secret_in_production(self):
        # Fail fast: a public app must never run with the well-known development key.
        if self.environment == "production" and self.secret_key == DEFAULT_SECRET_KEY:
            raise ValueError("SECRET_KEY must be set to a private value in production")
        return self


settings = Settings()
