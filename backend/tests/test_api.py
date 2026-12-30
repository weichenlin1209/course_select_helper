"""API tests run against in-memory SQLite (no Docker / PostgreSQL needed)."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["SEEDS_DIR"] = str(Path(__file__).resolve().parents[2] / "seeds")
os.environ["STATIC_DIR"] = ""

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402


@pytest.fixture
async def client():
    from app.db import SessionLocal, engine
    from app.main import app
    from app.models import Base
    from app.seed import seed_rulesets

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as session:
        await seed_rulesets(session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        yield c
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def add_course(client: AsyncClient, **over):
    payload = {"name": "課程", "credits": 3, "category": "ELECTIVE", "status": "PASSED", **over}
    r = await client.post("/api/courses", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def bucket(result: dict, bucket_id: str) -> dict:
    return next(b for b in result["buckets"] if b["bucket_id"] == bucket_id)


# ------------------------------------------------------------------ meta & seed
async def test_health(client: AsyncClient):
    r = await client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_seed_is_idempotent_and_active(client: AsyncClient):
    r = await client.get("/api/rulesets")
    assert r.status_code == 200
    rulesets = r.json()
    assert len(rulesets) == 1
    assert rulesets[0]["is_active"] and rulesets[0]["bucket_count"] == 19 and rulesets[0]["gate_count"] == 2

    from app.db import SessionLocal
    from app.seed import seed_rulesets

    async with SessionLocal() as session:
        assert await seed_rulesets(session) == []
    r = await client.get("/api/rulesets/active")
    full = r.json()
    assert full["total_min_credits"] == 128.0
    assert {b["bucket_id"] for b in full["buckets"]} >= {"REQUIRED", "CORE_ELECTIVE", "GEN_ED", "PE_REQUIRED", "FREE_ELECTIVE"}
    assert full["buckets"][0]["kind"] == "constraint"


# ------------------------------------------------------------------ courses
async def test_course_crud_and_filters(client: AsyncClient):
    a = await add_course(client, name="微積分(一)", credits=4, category="REQUIRED", status="PASSED", semester="113-1", course_code="MATH101")
    b = await add_course(client, name="體育", credits=1, category="PE", status="IN_PROGRESS", semester="113-2")
    assert a["id"] != b["id"]

    r = await client.get("/api/courses", params={"category": "PE"})
    assert [c["id"] for c in r.json()] == [b["id"]]
    r = await client.get("/api/courses", params={"status": "PASSED"})
    assert [c["id"] for c in r.json()] == [a["id"]]
    r = await client.get("/api/courses", params={"semester": "113-2"})
    assert [c["id"] for c in r.json()] == [b["id"]]
    r = await client.get("/api/courses", params={"q": "微積分"})
    assert [c["id"] for c in r.json()] == [a["id"]]

    r = await client.put(f"/api/courses/{a['id']}", json={**a, "credits": 3, "status": "FAILED"})
    assert r.status_code == 200 and r.json()["credits"] == 3.0 and r.json()["status"] == "FAILED"

    r = await client.patch(f"/api/courses/{a['id']}/status", params={"status": "WAIVED"})
    assert r.status_code == 200 and r.json()["status"] == "WAIVED"

    r = await client.delete(f"/api/courses/{b['id']}")
    assert r.status_code == 204
    r = await client.get("/api/courses")
    assert [c["id"] for c in r.json()] == [a["id"]]
    r = await client.delete("/api/courses/9999")
    assert r.status_code == 404


async def test_course_validation_rejects_blank_name(client: AsyncClient):
    r = await client.post("/api/courses", json={"name": "   ", "credits": 1})
    assert r.status_code == 422


# ------------------------------------------------------------------ audit
async def test_audit_and_include_statuses(client: AsyncClient):
    await add_course(client, name="微積分(一)", credits=4, category="REQUIRED")
    await add_course(client, name="程式設計", credits=3, category="REQUIRED", status="IN_PROGRESS")
    r = await client.get("/api/audit")
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["include_statuses"] == ["PASSED", "WAIVED"]
    assert result["total_valid_credits"] == 4.0
    assert bucket(result, "REQUIRED")["allocated_credits"] == 4.0
    assert bucket(result, "REQUIRED")["deficit_credits"] == 39.0
    assert "微積分(一)" not in bucket(result, "REQUIRED")["deficit_courses"]
    assert result["passed"] is False
    log = next(c for c in result["courses"] if c["name"] == "微積分(一)")["allocation_log"]
    assert log == "4 學分填入系專業必修（指定必修）"

    r = await client.get("/api/audit", params={"include_statuses": "PASSED,IN_PROGRESS"})
    assert bucket(r.json(), "REQUIRED")["allocated_credits"] == 7.0
    warnings = next(c for c in r.json()["courses"] if c["name"] == "程式設計")["warnings"]
    assert warnings == []


async def test_audit_reflects_gate_toggle_and_extra_flag(client: AsyncClient):
    r = await client.get("/api/audit")
    gates = {g["gate_id"]: g for g in r.json()["gates"]}
    assert gates["GATE_ENGLISH_PROFICIENCY"]["passed"] is False

    r = await client.patch("/api/gates/GATE_ENGLISH_PROFICIENCY", json={"passed": True})
    assert r.status_code == 200 and r.json()["passed"] is True
    r = await client.get("/api/gates")
    assert {g["gate_id"]: g["passed"] for g in r.json()}["GATE_ENGLISH_PROFICIENCY"] is True
    r = await client.get("/api/audit")
    eng = next(g for g in r.json()["gates"] if g["gate_id"] == "GATE_ENGLISH_PROFICIENCY")
    assert eng["passed"] and eng["satisfied_by"] == "manual"
    r = await client.patch("/api/gates/NOPE", json={"passed": True})
    assert r.status_code == 404

    r = await client.put("/api/settings", json={"active_flags": ["overseas_mid5_extra"]})
    assert r.status_code == 200
    r = await client.get("/api/audit")
    assert r.json()["effective_total_min_credits"] == 140.0
    r = await client.get("/api/settings")
    assert r.json() == {"active_flags": ["overseas_mid5_extra"]}


# ------------------------------------------------------------------ simulate
async def test_simulate_endpoint(client: AsyncClient):
    await add_course(client, name="機率論", credits=3, category="CORE_ELECTIVE")
    body = {"candidates": [{"name": "作業系統", "credits": 3, "category": "CORE_ELECTIVE"}, {"name": "資訊素養：程式設計與AI應用", "credits": 2, "category": "GEN_ED", "tags": ["通識-核心"]}]}
    r = await client.post("/api/simulate", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    labels = {a["candidate"]["name"]: a["label"] for a in out["analyses"]}
    assert labels == {"作業系統": "RECOMMENDED", "資訊素養：程式設計與AI應用": "WASTED"}
    assert out["base"]["total_valid_credits"] == 3.0
    assert out["combined"]["total_valid_credits"] == 6.0
    rec = next(a for a in out["analyses"] if a["candidate"]["name"] == "作業系統")
    assert rec["fills_buckets"][0]["bucket_id"] == "CORE_ELECTIVE"

    r = await client.post("/api/simulate", json={"candidates": []})
    assert r.status_code == 422


# ------------------------------------------------------------------ rulesets
async def test_ruleset_version_switch(client: AsyncClient):
    r = await client.get("/api/rulesets/active")
    active = r.json()
    new_payload = {k: active[k] for k in ("schema_version", "applicable_year", "name", "total_min_credits", "extra_credit_flags", "buckets", "gates")}
    new_payload["name"] = "自訂版本（總學分 100）"
    new_payload["total_min_credits"] = 100
    r = await client.post("/api/rulesets", json=new_payload)
    assert r.status_code == 201, r.text
    new_id = r.json()["id"]
    assert r.json()["is_active"] is False

    r = await client.get("/api/audit")
    assert r.json()["effective_total_min_credits"] == 128.0

    r = await client.post(f"/api/rulesets/{new_id}/activate")
    assert r.status_code == 200 and r.json()["is_active"] is True
    r = await client.get("/api/audit")
    assert r.json()["effective_total_min_credits"] == 100.0
    r = await client.get("/api/rulesets")
    assert [x["is_active"] for x in r.json()] == [True, False]

    r = await client.delete(f"/api/rulesets/{new_id}")
    assert r.status_code == 204
    r = await client.get("/api/rulesets")
    assert len(r.json()) == 1 and r.json()[0]["is_active"] is True
    r = await client.delete(f"/api/rulesets/{r.json()[0]['id']}")
    assert r.status_code == 400

    bad = {**new_payload, "buckets": [{**new_payload["buckets"][3], "overflow_target": "GHOST"}]}
    r = await client.post("/api/rulesets", json=bad)
    assert r.status_code == 422


# ------------------------------------------------------------------ backup
async def test_json_export_import_roundtrip(client: AsyncClient):
    await add_course(client, name="微積分(一)", credits=4, category="REQUIRED", course_code="MATH101", semester="113-1", tags=["必修"])
    await add_course(client, name="大二英文", credits=2, category="GEN_ED", tags=["通識-語文"])
    await client.patch("/api/gates/GATE_ENGLISH_PROFICIENCY", json={"passed": True})

    r = await client.get("/api/export", params={"format": "json"})
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    backup = r.json()
    assert backup["format"] == "course-helper/backup"
    assert len(backup["courses"]) == 2 and backup["gates"]["GATE_ENGLISH_PROFICIENCY"] is True
    assert backup["ruleset"]["total_min_credits"] == 128.0

    for c in backup["courses"]:
        assert (await client.delete(f"/api/courses/{c['id']}")).status_code == 204
    r = await client.get("/api/courses")
    assert r.json() == []

    r = await client.post("/api/import", json=backup)
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["courses_created"] == 2
    assert result["courses_updated"] == 0
    assert result["gates_updated"] == len(backup["gates"])
    assert result["ruleset_created"] is False
    assert result["ruleset_activated"] is False
    r = await client.get("/api/courses")
    assert {c["name"] for c in r.json()} == {"微積分(一)", "大二英文"}

    # importing again updates instead of duplicating
    backup["courses"][0]["credits"] = 3
    r = await client.post("/api/import", json=backup)
    assert r.json()["courses_created"] == 0 and r.json()["courses_updated"] == 2
    r = await client.get("/api/courses")
    assert len(r.json()) == 2

    r = await client.post("/api/import", json={"nope": True})
    assert r.status_code == 422


async def test_csv_export_import(client: AsyncClient):
    await add_course(client, name="圖論", credits=3, category="CORE_ELECTIVE", tags=["系任選", "應用數學組"], prerequisites=["線性代數(一)"], semester="114-1")
    r = await client.get("/api/export", params={"format": "csv"})
    assert r.status_code == 200 and r.text.startswith("\ufeffcourse_code,name,credits")
    csv_text = r.text

    assert (await client.delete("/api/courses/1")).status_code == 204
    assert (await client.get("/api/courses")).json() == []
    r = await client.post("/api/import/csv", json={"csv": csv_text})
    assert r.status_code == 200, r.text
    assert r.json()["courses_created"] == 1
    r = await client.get("/api/courses")
    c = r.json()[0]
    assert c["name"] == "圖論" and c["tags"] == ["系任選", "應用數學組"] and c["prerequisites"] == ["線性代數(一)"]

    r = await client.post("/api/import/csv", json={"csv": "bad,header\n1,2"})
    assert r.status_code == 422
