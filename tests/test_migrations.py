from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app import models  # noqa: F401
from app.database import Base

TABLES = {"users", "groups", "group_members", "expenses", "splits"}


def alembic_config(url):
    config = Config("alembic.ini")
    config.attributes["database_url"] = url
    return config


def test_migrations_build_the_full_schema(tmp_path):
    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    command.upgrade(alembic_config(url), "head")

    tables = set(inspect(create_engine(url)).get_table_names())
    assert TABLES <= tables
    assert "alembic_version" in tables


def test_migrations_match_the_models(tmp_path):
    """If someone changes models.py but forgets the migration, this test fails."""
    url = f"sqlite:///{tmp_path / 'drift.db'}"
    command.upgrade(alembic_config(url), "head")

    engine = create_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []


def test_upgrade_works_on_a_database_created_the_old_way(tmp_path):
    """The live database was made by create_all(); upgrade must not break it."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    Base.metadata.create_all(create_engine(url))

    command.upgrade(alembic_config(url), "head")

    assert "alembic_version" in inspect(create_engine(url)).get_table_names()
