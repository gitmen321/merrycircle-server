import json
from pathlib import Path

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


def nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


async def test_measured_index_and_keyset_work_in_isolated_cloud_schema(factory):
    async with factory() as db, db.begin():
        # Only the disposable test schema is modified. Data generation runs in PostgreSQL.
        await db.execute(
            text("""
            INSERT INTO merrycircle_test.users
                (id,email,display_name,password_hash,adult_attested,is_admin,suspended,created_at)
            SELECT gen_random_uuid(), 'plan-' || gen_random_uuid() || '@example.com', 'Plan sample',
                   'not-a-login-hash', true, false, false, now() - n * interval '1 second'
            FROM generate_series(1,6000) AS n
        """)
        )
        await db.execute(text("ANALYZE merrycircle_test.users"))
        await db.execute(text("DROP INDEX merrycircle_test.users_admin_order"))
        base = "SELECT id, created_at FROM merrycircle_test.users ORDER BY created_at DESC,id DESC LIMIT 20"

        async def explain(sql, parameters=None):
            result = await db.scalar(text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql), parameters or {})
            return result[0]

        before = await explain(base)
        await db.execute(text("CREATE INDEX users_admin_order ON merrycircle_test.users (created_at,id)"))
        after = await explain(base)
        anchor = (
            await db.execute(
                text(
                    "SELECT id,created_at FROM merrycircle_test.users ORDER BY created_at DESC,id DESC OFFSET 5000 LIMIT 1"
                )
            )
        ).one()
        offset = await explain(base + " OFFSET 5001")
        seek = await explain(
            "SELECT id,created_at FROM merrycircle_test.users WHERE (created_at,id) < (:at,:id) ORDER BY created_at DESC,id DESC LIMIT 20",
            {"at": anchor.created_at, "id": anchor.id},
        )

        def summary(result):
            return {
                "execution_ms": result["Execution Time"],
                "nodes": [node["Node Type"] for node in nodes(result["Plan"])],
                "max_rows_processed": max(
                    node["Actual Rows"] * node["Actual Loops"] for node in nodes(result["Plan"])
                ),
                "shared_hit_blocks": result["Plan"].get("Shared Hit Blocks", 0),
            }

        evidence = {
            "schema": "merrycircle_test",
            "synthetic_users": 6000,
            "before_index": summary(before),
            "after_index": summary(after),
            "deep_offset": summary(offset),
            "keyset": summary(seek),
        }
        assert "Sort" in evidence["before_index"]["nodes"]
        assert "Sort" not in evidence["after_index"]["nodes"]
        assert evidence["deep_offset"]["max_rows_processed"] >= 5000
        assert evidence["keyset"]["max_rows_processed"] <= 20
        directory = Path(".local")
        directory.mkdir(exist_ok=True)
        (directory / "part2-query-evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
