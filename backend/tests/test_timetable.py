"""Unit + API tests for the public NCHU timetable client and schedule placements."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["SEEDS_DIR"] = str(Path(__file__).resolve().parents[2] / "seeds")
os.environ["STATIC_DIR"] = ""

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

SAMPLE_HTML = """<html><body><table class="table1"><thead><tr>
<th>科目名稱</th><th>必選別</th><th>選課號碼</th><th>先修科目</th><th>全/半年</th>
<th>學分數</th><th>上課時數</th><th>實習時數</th><th>上課時間</th><th>實習時間</th>
<th>上課教室</th><th>實習教室</th><th>上課教師</th><th>實習教師</th><th>開課單位</th>
<th>開課人數</th><th>外系人數</th><th>可加選餘額</th><th>授課語言</th><th>備註</th>
</tr></thead><tbody>
<tr class="trall">
<td>微積分(一) G <a href=Syllabus_main?v_strm=1131&v_class_nbr=1596>1200</a></BR>Calculus(I)</td>
<td>必修</td><td>1200</td><td></td><td>全</td><td>4</td><td>4</td><td></td>
<td>156,356</td><td></td><td>U517</td><td></td><td>鄧君豪</td><td></td><td>應數系</td>
<td>80</td><td></td><td>5</td><td>中/英文</td><td>另訂實習</td>
</tr>
</tbody></table></body></html>"""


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


# ------------------------------------------------------------------ parser
def test_normalize_year_and_code():
    from app.services import nchu_timetable as nt

    assert nt.normalize_year("113-1") == "1131"
    assert nt.normalize_year(" 1152 ") == "1152"
    with pytest.raises(ValueError):
        nt.normalize_year("1133")
    assert nt.normalize_code("0909-1") == ("0909-1", "0909")
    assert nt.normalize_code("1200") == ("1200", None)


def test_parse_time_code_and_decode():
    from app.services import nchu_timetable as nt

    assert nt.parse_time_code("156,356") == [
        {"day": 1, "periods": ["5", "6"]},
        {"day": 3, "periods": ["5", "6"]},
    ]
    assert "週一 5-6節(13:10-15:00)" in nt.decode_time("156,356")
    assert "週三 5-6節(13:10-15:00)" in nt.decode_time("156,356")
    assert "A節(18:20-19:10)" in nt.decode_time("2AB")
    assert nt.decode_time("") == ""
    assert nt.decode_time("256256") == nt.decode_slots(nt.parse_time_code("256256"))


def test_parse_rows_and_fetch(monkeypatch):
    from app.services import nchu_timetable as nt

    rows = nt.parse_rows(SAMPLE_HTML)
    assert len(rows) == 1
    assert rows[0]["serial"] == "1200" and rows[0]["class_time_raw"] == "156,356"

    monkeypatch.setattr(nt, "_post_form", lambda url, form, timeout: SAMPLE_HTML)
    res = nt.fetch_class_time("113-1", "1200")
    assert res["found"] == 1
    row = res["rows"][0]
    assert row["lookup_code"] == "1200"
    assert row["slots"] == [{"day": 1, "periods": ["5", "6"]}, {"day": 3, "periods": ["5", "6"]}]
    assert row["course_name"] == "微積分(一) G Calculus(I)"
    assert "Syllabus_main" in row["syllabus_url"]


# ------------------------------------------------------------------ API
async def add_course(client: AsyncClient, **over):
    payload = {"name": "微積分(一)", "credits": 4, "category": "REQUIRED", "status": "PLANNED",
               "course_code": "1200", "semester": "115-1", **over}
    r = await client.post("/api/courses", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


async def test_sync_and_place_without_changing_status(client: AsyncClient, monkeypatch):
    from app.services import nchu_timetable as nt

    a = await add_course(client)
    b = await add_course(client, name="線性代數(一)", course_code="1134", credits=3)
    passed = await add_course(client, name="已通過", course_code="0312", status="PASSED")

    def fake_fetch(year, code, **kw):
        return {
            "year": year, "query_code": code, "found": 1,
            "rows": [{
                "year": year, "query_code": code, "lookup_code": code,
                "course_name": "測試課", "required_elective": "必修", "credits": "3",
                "class_time_raw": "156,356" if code == "1200" else "245",
                "class_time": "週一 5-6節；週三 5-6節" if code == "1200" else "週二 4-5節",
                "slots": ([{"day": 1, "periods": ["5", "6"]}, {"day": 3, "periods": ["5", "6"]}]
                          if code == "1200" else [{"day": 2, "periods": ["4", "5"]}]),
                "classroom": "U517" if code == "1200" else "U502",
                "teacher": "教師", "offered_dept": "應數系", "language": "中文",
                "notes": "", "syllabus_url": "",
            }],
        }

    monkeypatch.setattr(nt, "fetch_class_time", fake_fetch)
    r = await client.post("/api/timetable/sync", json={"year": "115-1"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["year"] == "1151" and data["scanned"] == 2 and len(data["synced"]) == 2
    assert passed["id"] not in {x["course_id"] for x in data["synced"]}

    view = (await client.get("/api/timetable", params={"year": "1151"})).json()
    assert {x["course"]["id"] for x in view["candidates"]} == {a["id"], b["id"]}
    assert view["conflicts"] == []
    cached = next(x["course"]["timetable_info"] for x in view["candidates"] if x["course"]["id"] == a["id"])
    assert cached["slots"][0]["day"] == 1

    put = await client.put("/api/timetable/placements", json={"year": "1152", "course_id": a["id"]})
    assert put.status_code == 200, put.text
    assert put.json()["course_status"] == "PLANNED"
    assert put.json()["source"] == "scraped" and put.json()["classroom"] == "U517"

    # Sidebar keeps placed courses alongside remaining Todo ones; status is untouched.
    view = (await client.get("/api/timetable", params={"year": "1152"})).json()
    assert {x["course"]["id"] for x in view["candidates"]} == {a["id"], b["id"]}
    assert len(view["placements"]) == 1
    assert (await client.get("/api/courses", params={"status": "IN_PROGRESS"})).json() == []

    # Manual placement creating an overlap -> conflict reported, still allowed.
    put2 = await client.put("/api/timetable/placements", json={
        "year": "1152", "course_id": b["id"], "source": "manual",
        "slots": [{"day": 1, "periods": ["5"]}],
    })
    assert put2.status_code == 200
    view = (await client.get("/api/timetable", params={"year": "1152"})).json()
    assert len(view["conflicts"]) == 1
    assert view["conflicts"][0]["course_ids"] == [a["id"], b["id"]]
    assert view["conflicts"][0]["day"] == 1 and view["conflicts"][0]["period"] == "5"

    r = await client.delete(f"/api/timetable/placements/{b['id']}", params={"year": "1152"})
    assert r.status_code == 204
    view = (await client.get("/api/timetable", params={"year": "1152"})).json()
    assert view["conflicts"] == [] and len(view["placements"]) == 1
    b_now = next(x["course"] for x in view["candidates"] if x["course"]["id"] == b["id"])
    assert b_now["status"] == "PLANNED"

    cleared = await client.delete("/api/timetable/placements", params={"year": "1152"})
    assert cleared.status_code == 200 and cleared.json() == {"deleted": 1}
    view = (await client.get("/api/timetable", params={"year": "1152"})).json()
    assert view["placements"] == []


async def test_placement_does_not_change_course_status(client: AsyncClient):
    c = await add_course(client)
    await client.put("/api/timetable/placements", json={
        "year": "1152", "course_id": c["id"], "slots": [{"day": 1, "periods": ["5"]}],
    })
    await client.patch(f"/api/courses/{c['id']}/status", params={"status": "PASSED"})
    r = await client.delete(f"/api/timetable/placements/{c['id']}", params={"year": "1152"})
    assert r.status_code == 204
    course = (await client.get("/api/courses", params={"q": "1200"})).json()[0]
    assert course["status"] == "PASSED"


async def test_placement_without_cache_returns_422(client: AsyncClient):
    c = await add_course(client)
    r = await client.put("/api/timetable/placements", json={"year": "1152", "course_id": c["id"]})
    assert r.status_code == 422
    assert "爬取" in r.json()["detail"]
