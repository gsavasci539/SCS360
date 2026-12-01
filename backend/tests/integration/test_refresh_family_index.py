import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, select

from test_parent_homework_outbox import portal_db  # noqa: F401
from app.infrastructure.models.models import RefreshToken


async def test_refresh_family_index_preserves_existing_sessions(portal_db):
    sessions, data = portal_db
    migration_path = Path(__file__).resolve().parents[2] / "alembic/versions/042_index_active_refresh_families.py"
    spec = importlib.util.spec_from_file_location("migration042", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    async with sessions() as db:
        db.add(RefreshToken(
            user_id=data["teacher"].id, token_hash="synthetic-refresh-hash",
            family_id=uuid4(), expires_at=datetime.now(UTC) + timedelta(days=1),
        ))
        await db.flush()

        def migrate(connection):
            table = RefreshToken.__table__
            original = connection.execute(select(table)).all()
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                migration.downgrade()
                assert migration.INDEX not in {index["name"] for index in inspect(connection).get_indexes(migration.TABLE)}
                migration.upgrade()
                migration.upgrade()
            indexes = {index["name"]: index for index in inspect(connection).get_indexes(migration.TABLE)}
            index = indexes[migration.INDEX]
            assert index["column_names"] == ["user_id", "family_id", "expires_at"]
            assert "revoked_at IS NULL" in str(index["dialect_options"][f"{connection.dialect.name}_where"])
            assert connection.execute(select(table)).all() == original

        await (await db.connection()).run_sync(migrate)
