"""Rehearse the actual migration SQL inside a rolled-back test-schema transaction."""

import importlib
from io import StringIO
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration


async def test_auth_migration_preserves_admin_and_invalidates_legacy_access(factory, monkeypatch):
    migration = importlib.import_module("migrations.versions.0005_admin_isolation")
    buffer = StringIO()
    operations = Operations(
        MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer})
    )
    monkeypatch.setattr(migration, "op", operations)
    migration.upgrade()
    statements = [
        sql.strip()
        for sql in buffer.getvalue().replace("merrycircle.", "merrycircle_test.").split(";\n\n")
        if sql.strip()
    ]
    # An explicit test-schema assertion guards every emitted statement.
    assert statements and all("merrycircle." not in sql for sql in statements)
    async with factory() as db:
        connection = await db.connection()

        def rehearse(conn):
            # Roll back even when the test succeeds. Production is never addressed.
            with conn.begin_nested() as transaction:
                conn.exec_driver_sql(
                    "UPDATE merrycircle_test.users SET email='migration-' || id::text || '@example.com'"
                )
                admin = conn.exec_driver_sql(
                    "SELECT id,email,password_hash FROM merrycircle_test.users WHERE is_admin"
                ).first()
                if admin is None:
                    uid = uuid4()
                    conn.exec_driver_sql(
                        "INSERT INTO merrycircle_test.users(id,email,display_name,password_hash,adult_attested,is_admin,suspended) VALUES (%s,'migration-admin@example.com','Migration admin','existing-hash',true,true,false)",
                        (uid,),
                    )
                    admin = conn.exec_driver_sql(
                        "SELECT id,email,password_hash FROM merrycircle_test.users WHERE is_admin"
                    ).one()
                sid = uuid4()
                conn.exec_driver_sql(
                    "INSERT INTO merrycircle_test.sessions(id,token_hash,csrf_token,kind,user_id,expires_at,revoked) VALUES (%s,%s,'csrf','web',%s,now()+interval '1 hour',false)",
                    (sid, uuid4().hex, admin.id),
                )
                rid = uuid4()
                conn.exec_driver_sql(
                    "INSERT INTO merrycircle_test.recovery_tokens(id,user_id,token_hash,expires_at,used) VALUES (%s,%s,%s,now()+interval '1 hour',false)",
                    (rid, admin.id, uuid4().hex),
                )
                conn.exec_driver_sql("DROP TABLE merrycircle_test.admin_recovery_codes")
                conn.exec_driver_sql("DROP INDEX merrycircle_test.users_realm_email")
                conn.exec_driver_sql("DROP INDEX merrycircle_test.one_administrator")
                conn.exec_driver_sql(
                    "ALTER TABLE merrycircle_test.users ADD CONSTRAINT uq_users_email UNIQUE(email)"
                )
                for field in (
                    "admin_mfa_secret",
                    "admin_mfa_pending_secret",
                    "admin_mfa_last_step",
                    "admin_mfa_version",
                ):
                    conn.exec_driver_sql(f"ALTER TABLE merrycircle_test.users DROP COLUMN {field}")
                conn.exec_driver_sql("ALTER TABLE merrycircle_test.sessions DROP COLUMN mfa_version")
                for sql in statements:
                    conn.exec_driver_sql(sql)
                current = conn.exec_driver_sql(
                    "SELECT id,email,password_hash FROM merrycircle_test.users WHERE is_admin"
                ).one()
                assert tuple(current) == tuple(admin)
                assert (
                    conn.exec_driver_sql(
                        "SELECT revoked FROM merrycircle_test.sessions WHERE id=%s", (sid,)
                    ).scalar()
                    is True
                )
                assert (
                    conn.exec_driver_sql(
                        "SELECT used FROM merrycircle_test.recovery_tokens WHERE id=%s", (rid,)
                    ).scalar()
                    is True
                )
                from sqlalchemy.exc import DBAPIError

                with pytest.raises(DBAPIError), conn.begin_nested():
                    conn.exec_driver_sql(
                        "INSERT INTO merrycircle_test.sessions(id,token_hash,csrf_token,kind,user_id,expires_at,revoked) VALUES (%s,%s,'csrf','admin',%s,now()+interval '1 hour',false)",
                        (uuid4(), uuid4().hex, admin.id),
                    )
                conn.exec_driver_sql(
                    "INSERT INTO merrycircle_test.users(id,email,display_name,password_hash,adult_attested,is_admin,suspended) VALUES (%s,%s,'Independent user','different-hash',true,false,false)",
                    (uuid4(), admin.email),
                )
                with pytest.raises(IntegrityError), conn.begin_nested():
                    conn.exec_driver_sql(
                        "INSERT INTO merrycircle_test.users(id,email,display_name,password_hash,adult_attested,is_admin,suspended) VALUES (%s,'second-admin@example.com','Forbidden admin','hash',true,true,false)",
                        (uuid4(),),
                    )
                transaction.rollback()

        await connection.run_sync(rehearse)
