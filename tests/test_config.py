from app.config import Settings


def test_postgres_urls_get_the_psycopg_driver():
    for url in ("postgres://u:p@host:5432/db", "postgresql://u:p@host:5432/db"):
        settings = Settings(_env_file=None, database_url=url)
        assert settings.database_url == "postgresql+psycopg://u:p@host:5432/db"


def test_sqlite_url_is_left_alone():
    settings = Settings(_env_file=None, database_url="sqlite:///./splitsmart.db")
    assert settings.database_url == "sqlite:///./splitsmart.db"
