import importlib
from io import StringIO
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration


async def test_google_migration_preserves_accounts_and_blocks_admin_google_identity(factory, monkeypatch):
    migration = importlib.import_module("migrations.versions.0006_google_signin")
    buffer = StringIO()
    monkeypatch.setattr(
        migration,
        "op",
        Operations(
            MigrationContext.configure(
                dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer}
            )
        ),
    )
    migration.upgrade()
    statements = [
        sql.strip()
        for sql in buffer.getvalue().replace("merrycircle.", "merrycircle_test.").split(";\n\n")
        if sql.strip()
    ]
    assert statements and all("merrycircle." not in sql for sql in statements)
    async with factory() as db:
        connection = await db.connection()

        def rehearse(conn):
            with conn.begin_nested() as transaction:
                # All changes, including fixture preparation, are rolled back.
                conn.exec_driver_sql("DROP TABLE merrycircle_test.google_identities")
                conn.exec_driver_sql(
                    "UPDATE merrycircle_test.users SET password_hash=COALESCE(password_hash,'synthetic-migration-hash')"
                )
                conn.exec_driver_sql(
                    "ALTER TABLE merrycircle_test.users DROP CONSTRAINT ck_users_admin_password_required"
                )
                conn.exec_driver_sql(
                    "ALTER TABLE merrycircle_test.users ALTER COLUMN password_hash SET NOT NULL"
                )
                conn.exec_driver_sql("ALTER TABLE merrycircle_test.users DROP COLUMN email_verified")
                for name in ("google_nonce_hash", "google_nonce_expires_at", "google_nonce_purpose"):
                    conn.exec_driver_sql(f"ALTER TABLE merrycircle_test.sessions DROP COLUMN {name}")
                before = conn.exec_driver_sql(
                    "SELECT id,email,password_hash,is_admin FROM merrycircle_test.users ORDER BY id"
                ).all()
                for statement in statements:
                    conn.exec_driver_sql(statement)
                assert (
                    conn.exec_driver_sql(
                        "SELECT id,email,password_hash,is_admin FROM merrycircle_test.users ORDER BY id"
                    ).all()
                    == before
                )
                assert (
                    conn.exec_driver_sql(
                        "SELECT count(*) FROM merrycircle_test.users WHERE email_verified"
                    ).scalar()
                    == 0
                )
                uid = uuid4()
                conn.exec_driver_sql(
                    "INSERT INTO merrycircle_test.users(id,email,display_name,password_hash,adult_attested,is_admin,suspended) VALUES (%s,%s,'Synthetic Google guest',NULL,true,false,false)",
                    (uid, f"{uid}@example.com"),
                )
                conn.exec_driver_sql(
                    "INSERT INTO merrycircle_test.google_identities(id,user_id,subject) VALUES (%s,%s,'synthetic-google-sub')",
                    (uuid4(), uid),
                )
                with pytest.raises(IntegrityError), conn.begin_nested():
                    conn.exec_driver_sql(
                        "INSERT INTO merrycircle_test.google_identities(id,user_id,subject) VALUES (%s,%s,'synthetic-google-sub')",
                        (uuid4(), uid),
                    )
                admin = conn.exec_driver_sql("SELECT id FROM merrycircle_test.users WHERE is_admin").scalar()
                if admin is None:
                    admin = uuid4()
                    conn.exec_driver_sql(
                        "INSERT INTO merrycircle_test.users(id,email,display_name,password_hash,adult_attested,is_admin,suspended) VALUES (%s,%s,'Synthetic migration admin','existing-hash',true,true,false)",
                        (admin, f"{admin}@example.com"),
                    )
                with pytest.raises(DBAPIError), conn.begin_nested():
                    conn.exec_driver_sql(
                        "INSERT INTO merrycircle_test.google_identities(id,user_id,subject) VALUES (%s,%s,'forbidden-admin-google')",
                        (uuid4(), admin),
                    )
                with pytest.raises(IntegrityError), conn.begin_nested():
                    conn.exec_driver_sql(
                        "UPDATE merrycircle_test.users SET password_hash=NULL WHERE id=%s", (admin,)
                    )
                transaction.rollback()

        await connection.run_sync(rehearse)
