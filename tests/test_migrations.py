from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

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
    """The first live database was made by create_all() and has no alembic_version table.

    We rebuild that situation: the old schema (revision 0001) with the version table removed.
    """
    url = f"sqlite:///{tmp_path / 'old.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0001")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE alembic_version"))

    command.upgrade(config, "head")

    inspector = inspect(engine)
    assert "alembic_version" in inspector.get_table_names()
    columns = {column["name"] for column in inspector.get_columns("expenses")}
    assert "currency" in columns


def test_existing_expenses_become_inr_after_the_currency_migration(tmp_path):
    """Upgrading a database that already holds expenses must keep them valid."""
    url = f"sqlite:///{tmp_path / 'data.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0001")  # the schema as it was before currency support

    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO users (id, name, email, hashed_password, created_at) "
            "VALUES (1, 'A', 'a@test.com', 'x', '2026-01-01')"))
        connection.execute(text(
            "INSERT INTO groups (id, name, created_by, created_at) "
            "VALUES (1, 'G', 1, '2026-01-01')"))
        connection.execute(text(
            "INSERT INTO expenses (id, group_id, paid_by, description, amount_paise, "
            "split_type, created_at) VALUES (1, 1, 1, 'Old dinner', 5000, 'equal', '2026-01-01')"))

    command.upgrade(config, "head")

    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT currency, original_amount_minor, exchange_rate FROM expenses")).one()
    assert tuple(row) == ("INR", None, None)
