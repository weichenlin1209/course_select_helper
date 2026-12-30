"""Unit tests for the pure audit engine, driven by the real 113 seed rules."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.audit.engine import (
    LABEL_FREE_ONLY,
    LABEL_PARTIAL,
    LABEL_RECOMMENDED,
    LABEL_WASTED,
    Auditor,
    check_prerequisites,
    dedupe,
    simulate,
)
from app.audit.types import (
    PASSING_STATUSES,
    Category,
    Course,
    RuleSet,
    Status,
    ZERO,
    D,
    fmt_credits,
    normalize_name,
)

SEED = Path(__file__).resolve().parents[2] / "seeds" / "rules_113.json"


# ----------------------------------------------------------------------------
# Fixtures & helpers
# ----------------------------------------------------------------------------
@pytest.fixture(scope="session")
def ruleset() -> RuleSet:
    return RuleSet.from_dict(json.loads(SEED.read_text(encoding="utf-8")))


def course(name: str, credits: float, category: str = "ELECTIVE", tags=(), status: str = "PASSED", code: str = "", **kw) -> Course:
    return Course(
        course_code=code or name,
        name=name,
        credits=D(credits),
        category=Category(category),
        tags=list(tags),
        status=Status(status),
        **kw,
    )


REQUIRED = [
    ("微積分(一)", 4), ("微積分(二)", 4), ("普通物理學", 6), ("微積分Python實作", 1),
    ("程式設計", 3), ("資料結構", 3), ("線性代數(一)", 3), ("線性代數(二)", 3),
    ("統計學", 3), ("分析導論(一)", 4), ("常微分方程", 3), ("數值分析(一)", 3),
    ("數據科學導論", 3), ("工業與應用數學專題", 0),
]
CORE = [("機率論", 3), ("離散數學", 3), ("演算法", 3), ("圖論", 3), ("作業系統", 3)]
GEN_ED_FULL = [
    ("大學國文", 4, ["通識-語文"]), ("大一英文", 4, ["通識-語文"]),
    ("核心A", 3, ["通識-核心"]), ("核心B", 3, ["通識-核心"]),
    ("人文A", 2, ["通識-人文"]), ("人文B", 2, ["通識-人文"]),
    ("社會A", 2, ["通識-社會"]), ("社會B", 2, ["通識-社會"]),
    ("自然A", 2, ["通識-自然"]),
    ("統合A", 2, ["通識-統合"]), ("統合B", 2, ["通識-統合"]),
]  # 4+4+3+3+2+2+2+2+2+2+2 = 28
ELECTIVES = [(f"系選修{i}", 3) for i in range(6)] + [("系選修X", 4)]  # 22


def required_courses(**kw) -> list[Course]:
    return [course(n, c, "REQUIRED", ["必修"], **kw) for n, c in REQUIRED]


def core_courses() -> list[Course]:
    return [course(n, c, "CORE_ELECTIVE", ["系任選"]) for n, c in CORE]


def gen_ed_full() -> list[Course]:
    return [course(n, c, "GEN_ED", tags) for n, c, tags in GEN_ED_FULL]


def elective_courses() -> list[Course]:
    return [course(n, c, "ELECTIVE") for n, c in ELECTIVES]


def complete_transcript() -> list[Course]:
    """108 credits of pool minimums + 20 free credits + 2 PE = graduates."""
    free = [course(f"外系{i}", 4) for i in range(5)]
    pe = [course("大一體育", 1, "PE", ["體育"]), course("大二體育", 1, "PE", ["體育"])]
    return required_courses() + core_courses() + gen_ed_full() + elective_courses() + free + pe


def audit_of(result, name: str):
    return next(a for a in result.courses if a.course.name == name)


GATES_OK = {"GATE_ENGLISH_PROFICIENCY": True}


# ----------------------------------------------------------------------------
# 1. Blacklist
# ----------------------------------------------------------------------------
def test_blacklist_info_literacy_is_voided(ruleset):
    c = course("資訊素養：程式設計與AI應用", 2, "GEN_ED", ["通識-核心"])
    res = Auditor(ruleset).run([c])
    a = audit_of(res, c.name)
    assert a.counted_credits == ZERO
    assert a.wasted_credits == D(2)
    assert a.voided
    assert "黑名單" in "，".join(a.log_parts)
    assert res.bucket_result("GEN_ED").allocated_credits == ZERO
    cap = res.bucket_result("BLACKLIST_INFO_LITERACY")
    assert cap.matched == 1 and cap.voided == [c.name]


def test_blacklist_matches_via_tag_and_fullwidth_colon(ruleset):
    c = course("資訊素養:程式設計與AI應用", 2, "GEN_ED", ["通識-核心", "資訊素養-免修"])
    res = Auditor(ruleset).run([c])
    assert audit_of(res, c.name).voided


# ----------------------------------------------------------------------------
# 2. National defense / math-stat group: second course voided
# ----------------------------------------------------------------------------
def test_second_national_defense_course_is_voided(ruleset):
    first = course("全民國防教育(一)", 2, "GEN_ED", ["通識-社會", "國防教育"])
    second = course("全民國防教育(二)", 2, "GEN_ED", ["通識-社會", "國防教育"])
    res = Auditor(ruleset).run([first, second])
    a1, a2 = audit_of(res, first.name), audit_of(res, second.name)
    assert a1.counted_credits == D(2)
    assert a2.voided and a2.wasted_credits == D(2)
    assert "已達國防教育 1 門上限且 overflow_target=NONE，不計入學分" in "，".join(a2.log_parts)
    cap = res.bucket_result("CAP_NATIONAL_DEFENSE")
    assert cap.matched == 2 and cap.kept == [first.name] and cap.voided == [second.name]
    # the surviving course still lands in its domain bucket
    assert res.bucket_result("GEN_SOCIAL").allocated_courses_count == 1


def test_second_math_stat_group_course_is_voided(ruleset):
    first = course("數學世界", 2, "GEN_ED", ["通識-自然", "數學統計學群"])
    second = course("統計與生活", 2, "GEN_ED", ["通識-自然", "數學統計學群"])
    res = Auditor(ruleset).run([second, first])  # equal status: earlier record wins
    cap = res.bucket_result("CAP_MATH_STAT_GROUP")
    assert cap.kept == [second.name] and cap.voided == [first.name]
    a = audit_of(res, first.name)
    assert a.voided and "已達數學統計學群 1 門上限且 overflow_target=NONE，不計入學分" in a.log_parts
    assert audit_of(res, second.name).allocations[0].bucket_id == "GEN_NATURAL"


# ----------------------------------------------------------------------------
# 3. Gen-Ed overflow cap
# ----------------------------------------------------------------------------
def test_gen_ed_overflow_caps_at_four_then_voids(ruleset):
    extra = [course(f"人文加選{i}", 2, "GEN_ED", ["通識-人文"]) for i in range(8)]  # +16 -> 44 total
    res = Auditor(ruleset).run(gen_ed_full() + extra)
    gen = res.bucket_result("GEN_ED")
    over = res.bucket_result("GEN_ED_OVERFLOW")
    assert gen.allocated_credits == D(28) and gen.passed
    assert over.allocated_credits == D(4)
    total_wasted = sum((a.wasted_credits for a in res.courses), ZERO)
    assert total_wasted == D(12)  # 44 - 32
    assert res.total_valid_credits == D(32)
    # the whole 28 sits inside GEN_ED's subtree (direct + descendants), never double counted
    subtree = sum(r.direct_credits for r in res.buckets if _is_within(res, r.bucket.bucket_id, "GEN_ED"))
    assert subtree == D(28)
    # sub-pools keep their own caps; the surplus was absorbed by GEN_ED directly
    assert res.bucket_result("GEN_CORE").allocated_credits == D(3)
    assert res.bucket_result("GEN_DOMAIN").allocated_credits == D(10)
    assert res.bucket_result("GEN_HUMANITIES").allocated_courses_count == 1


def _is_within(res, bucket_id: str, ancestor: str) -> bool:
    cur = res.ruleset.bucket(bucket_id)
    while True:
        if cur.bucket_id == ancestor:
            return True
        if not cur.parent_id:
            return False
        cur = res.ruleset.bucket(cur.parent_id)


# ----------------------------------------------------------------------------
# 4. PE overflow cap
# ----------------------------------------------------------------------------
def test_pe_required_not_counted_and_overflow_capped(ruleset):
    pe = [course("大一體育", 1, "PE"), course("大二體育", 1, "PE"),
          course("大三體育", 1, "PE"), course("大四體育", 1, "PE"),
          course("進階體育", 1, "PE"), course("體育競技", 1, "PE")]
    res = Auditor(ruleset).run(pe)
    req, over = res.bucket_result("PE_REQUIRED"), res.bucket_result("PE_OVERFLOW")
    assert req.allocated_credits == D(2) and req.passed
    assert over.allocated_credits == D(2)
    assert sum((a.wasted_credits for a in res.courses), ZERO) == D(2)
    assert res.total_valid_credits == D(2)  # PE_REQUIRED excluded, PE_OVERFLOW included
    assert res.bucket_result("FREE_ELECTIVE").allocated_credits == D(2)  # rolled up from overflow child
    assert "不計入學分" in audit_of(res, "體育競技").log_parts[0]


# ----------------------------------------------------------------------------
# 5. Split allocation (core elective 3 credits -> 2 + 1)
# ----------------------------------------------------------------------------
def test_core_elective_split_allocation(ruleset):
    taken = [course("機率論", 3, "CORE_ELECTIVE"), course("離散數學", 3, "CORE_ELECTIVE"),
             course("演算法", 3, "CORE_ELECTIVE"), course("靜力學", 2, "CORE_ELECTIVE"),
             course("動力學", 2, "CORE_ELECTIVE")]  # 13
    os_course = course("作業系統", 3, "CORE_ELECTIVE")
    arch = course("計算機結構", 3, "CORE_ELECTIVE")
    res = Auditor(ruleset).run(taken + [os_course, arch])
    core, dept = res.bucket_result("CORE_ELECTIVE"), res.bucket_result("DEPT_ELECTIVE")
    assert core.allocated_credits == D(15) and core.passed
    assert dept.allocated_credits == D(4)
    a = audit_of(res, "作業系統")
    assert a.split
    assert [(x.bucket_id, x.credits) for x in a.allocations] == [("CORE_ELECTIVE", D(2)), ("DEPT_ELECTIVE", D(1))]
    assert "，".join(a.log_parts) == "2 學分填入必選修（指定必修），1 學分溢位至系專業選修"
    b = audit_of(res, "計算機結構")
    assert [(x.bucket_id, x.credits) for x in b.allocations] == [("DEPT_ELECTIVE", D(3))]
    counted = sum((x.counted_credits for x in res.courses), ZERO)
    assert counted == D(19) == core.allocated_credits + dept.allocated_credits == res.total_valid_credits


def test_elective_overflow_goes_to_free(ruleset):
    extra = [course("系選修加", 3, "ELECTIVE")]
    res = Auditor(ruleset).run(elective_courses() + extra)
    assert res.bucket_result("DEPT_ELECTIVE").allocated_credits == D(22)
    assert res.bucket_result("FREE_ELECTIVE").direct_credits == D(3)
    assert "溢位至自由／外系學分" in audit_of(res, "系選修加").log_parts[0]


def test_applied_math_group_tag_counts_as_dept_elective(ruleset):
    c = course("應數專題選修", 3, "REQUIRED", ["應用數學組"])
    res = Auditor(ruleset).run([c])
    assert res.bucket_result("DEPT_ELECTIVE").allocated_credits == D(3)


# ----------------------------------------------------------------------------
# 6. Retake dedup
# ----------------------------------------------------------------------------
def test_retake_failed_then_passed_counts_once(ruleset):
    failed = course("微積分(一)", 4, "REQUIRED", status="FAILED", code="MATH101")
    passed = course("微積分(一)", 4, "REQUIRED", status="PASSED", code="MATH101")
    res = Auditor(ruleset).run([failed, passed])
    assert res.bucket_result("REQUIRED").allocated_credits == D(4)
    assert len([a for a in res.courses if a.course.course_code == "MATH101"]) == 1
    assert audit_of(res, "微積分(一)").course is passed


def test_failed_only_course_is_excluded_and_in_progress_can_be_included(ruleset):
    failed_only = course("普通物理學", 6, "REQUIRED", status="FAILED")
    in_prog = course("程式設計", 3, "REQUIRED", status="IN_PROGRESS")
    res = Auditor(ruleset).run([failed_only, in_prog])
    assert [a.course.name for a in res.courses] == []
    res2 = Auditor(ruleset).run([failed_only, in_prog], include_statuses=[Status.PASSED, Status.IN_PROGRESS])
    assert res2.bucket_result("REQUIRED").allocated_credits == D(3)
    assert audit_of(res2, "程式設計").course.status == Status.IN_PROGRESS


def test_waived_counts_like_passed(ruleset):
    c = course("微積分(二)", 4, "REQUIRED", status="WAIVED")
    res = Auditor(ruleset).run([c])
    assert res.bucket_result("REQUIRED").allocated_credits == D(4)
    assert {s for s in PASSING_STATUSES} == {Status.PASSED, Status.WAIVED}


# ----------------------------------------------------------------------------
# 7. Total threshold, free-credit hint, extra flag
# ----------------------------------------------------------------------------
PE_REQUIRED_COURSES = [course("大一體育", 1, "PE", ["體育"]), course("大二體育", 1, "PE", ["體育"])]


def test_pools_full_but_total_short_yields_free_hint(ruleset):
    res = Auditor(ruleset).run(
        required_courses() + core_courses() + gen_ed_full() + elective_courses() + PE_REQUIRED_COURSES,
        gate_states=GATES_OK,
    )
    assert all(r.passed for r in res.buckets if not r.bucket.is_constraint and r.bucket.bucket_id != "FREE_ELECTIVE")
    assert res.total_valid_credits == D(108)
    assert res.total_deficit_credits == D(20)
    assert res.free_credit_hint == D(20)
    assert not res.passed


def test_complete_transcript_graduates(ruleset):
    res = Auditor(ruleset).run(complete_transcript(), gate_states=GATES_OK)
    assert res.total_valid_credits == D(128), res.total_valid_credits
    assert res.total_deficit_credits == ZERO
    assert res.free_credit_hint is None
    assert res.passed
    assert all(r.passed for r in res.buckets if not r.bucket.is_constraint)


def test_extra_credit_flag_raises_threshold(ruleset):
    res = Auditor(ruleset).run(complete_transcript(), gate_states=GATES_OK, active_flags=["overseas_mid5_extra"])
    assert res.effective_total_min_credits == D(140)
    assert res.total_deficit_credits == D(12)
    assert not res.passed
    assert res.free_credit_hint == D(12)


# ----------------------------------------------------------------------------
# 8. Boolean gates
# ----------------------------------------------------------------------------
def test_senior_project_gate_satisfied_by_course(ruleset):
    without = [c for c in required_courses() if c.name != "工業與應用數學專題"]
    res = Auditor(ruleset).run(without + core_courses() + gen_ed_full() + elective_courses() + [course("外系", 4) for _ in range(5)], gate_states=GATES_OK)
    gate = next(g for g in res.gates if g.gate.gate_id == "GATE_SENIOR_PROJECT")
    assert not gate.passed and gate.satisfied_by is None
    assert not res.passed
    assert "工業與應用數學專題" in res.bucket_result("REQUIRED").deficit_courses


def test_senior_project_zero_credit_course_is_placed_and_opens_gate(ruleset):
    res = Auditor(ruleset).run(required_courses(), gate_states=GATES_OK)
    gate = next(g for g in res.gates if g.gate.gate_id == "GATE_SENIOR_PROJECT")
    assert gate.passed and gate.satisfied_by == "course"
    a = audit_of(res, "工業與應用數學專題")
    assert a.counted_credits == ZERO and not a.voided
    assert a.log_parts == ["0 學分課程，歸入系專業必修（Boolean Gate 另行檢核）"]
    req = res.bucket_result("REQUIRED")
    assert any(x["name"] == "工業與應用數學專題" and x["credits"] == 0 for x in req.allocated_courses)
    assert req.allocated_credits == D(43)


def test_english_gate_manual_toggle(ruleset):
    base = complete_transcript()
    off = Auditor(ruleset).run(base)
    eng = next(g for g in off.gates if g.gate.gate_id == "GATE_ENGLISH_PROFICIENCY")
    assert not eng.passed and not off.passed
    on = Auditor(ruleset).run(base, gate_states=GATES_OK)
    eng = next(g for g in on.gates if g.gate.gate_id == "GATE_ENGLISH_PROFICIENCY")
    assert eng.passed and eng.satisfied_by == "manual" and on.passed


# ----------------------------------------------------------------------------
# 9. Prerequisites
# ----------------------------------------------------------------------------
def test_prerequisite_warning_for_planned_course(ruleset):
    planned = course("數值分析(二)", 3, "CORE_ELECTIVE", status="PLANNED", prerequisites=["數值分析(一)"])
    res = Auditor(ruleset).run([planned], include_statuses=[Status.PLANNED])
    assert audit_of(res, "數值分析(二)").warnings == ["先修課程未通過：數值分析(一)（擋修警告）"]
    passed_prereq = course("數值分析(一)", 3, "REQUIRED")
    res2 = Auditor(ruleset).run([planned, passed_prereq], include_statuses=[Status.PASSED, Status.PLANNED])
    assert audit_of(res2, "數值分析(二)").warnings == []
    assert check_prerequisites(planned, []) == ["先修課程未通過：數值分析(一)（擋修警告）"]


# ----------------------------------------------------------------------------
# 10. What-If simulation
# ----------------------------------------------------------------------------
def test_simulate_labels(ruleset):
    gen_ed_without_social = [c for c in gen_ed_full() if not c.name.startswith("社會")]
    base = required_courses() + core_courses()[:4] + gen_ed_without_social + elective_courses() + PE_REQUIRED_COURSES  # core 12/15
    candidates = [
        course("作業系統", 3, "CORE_ELECTIVE"),                                   # fills core -> RECOMMENDED
        course("資訊素養：程式設計與AI應用", 2, "GEN_ED", ["通識-核心"]),            # blacklist -> WASTED
        course("大三體育", 3, "PE"),                                              # 2 overflow + 1 void -> PARTIAL
        course("全民國防教育(一)", 2, "GEN_ED", ["通識-社會", "國防教育"]),
        course("全民國防教育(二)", 2, "GEN_ED", ["通識-社會", "國防教育"]),
    ]
    out = simulate(ruleset, base, candidates, gate_states=GATES_OK)
    by_name = {a["candidate"]["name"]: a for a in out["analyses"]}
    rec = by_name["作業系統"]
    assert rec["label"] == LABEL_RECOMMENDED
    assert rec["fills_buckets"][0]["bucket_id"] == "CORE_ELECTIVE"
    assert rec["fills_buckets"][0]["deficit_before"] == 3 and rec["fills_buckets"][0]["deficit_after"] == 0
    assert rec["total_delta"] == 3 and rec["leverage"] == 1.0
    assert by_name["資訊素養：程式設計與AI應用"]["label"] == LABEL_WASTED
    assert by_name["資訊素養：程式設計與AI應用"]["counted_credits"] == 0
    pe = by_name["大三體育"]
    assert pe["label"] == LABEL_PARTIAL and pe["counted_credits"] == 2 and pe["wasted_credits"] == 1
    # each national-defense course is useful on its own; together only one may count
    assert by_name["全民國防教育(一)"]["label"] == LABEL_RECOMMENDED
    assert by_name["全民國防教育(二)"]["label"] == LABEL_RECOMMENDED
    voided_in_combined = [c["name"] for c in out["combined"]["courses"] if c["voided"]]
    assert "全民國防教育(二)" in voided_in_combined or "全民國防教育(一)" in voided_in_combined
    assert out["base"]["total_valid_credits"] < out["combined"]["total_valid_credits"]


def test_simulate_free_only_when_specific_pools_full(ruleset):
    base = complete_transcript()
    out = simulate(ruleset, base, [course("隨便外系課", 3)], gate_states=GATES_OK)
    a = out["analyses"][0]
    assert a["label"] == LABEL_FREE_ONLY
    assert a["total_delta"] == 3 and a["fills_buckets"] == []
    assert a["allocations"][0]["bucket_id"] == "FREE_ELECTIVE"


def test_simulate_overflow_only_course_is_free_only(ruleset):
    # 通識 already full -> an extra gen-ed course can only land in the 4-credit overflow pool
    base = [c for c in complete_transcript() if not c.name.startswith("外系")]  # drop free credits so overflow has room
    # a gen-ed course without a sub-domain tag skips the leaves and meets GEN_ED only after the feeders settled
    out = simulate(ruleset, base, [course("通識加選", 2, "GEN_ED")], gate_states=GATES_OK)
    a = out["analyses"][0]
    assert a["label"] == LABEL_FREE_ONLY
    assert a["allocations"][0]["bucket_id"] == "GEN_ED_OVERFLOW"
    assert out["combined"]["total_valid_credits"] == out["base"]["total_valid_credits"] + 2


def test_simulate_duplicate_of_passed_course_has_no_effect(ruleset):
    base = complete_transcript()
    out = simulate(ruleset, base, [course("微積分(一)", 4, "REQUIRED")], gate_states=GATES_OK)
    a = out["analyses"][0]
    assert a["label"] == LABEL_WASTED and a["note"] is not None and a["total_delta"] == 0


def test_simulate_reports_prerequisite_warning(ruleset):
    base = required_courses()
    out = simulate(ruleset, base, [course("數值分析(二)", 3, "CORE_ELECTIVE", prerequisites=["不存在課"])])
    assert out["analyses"][0]["warnings"] == ["先修課程未通過：不存在課（擋修警告）"]


# ----------------------------------------------------------------------------
# 11. Hierarchy, sub-minima, explainability
# ----------------------------------------------------------------------------
def test_parent_rollup_and_sub_domain_min_courses(ruleset):
    res = Auditor(ruleset).run([course("大學國文", 4, "GEN_ED", ["通識-語文"]), course("大一英文", 4, "GEN_ED", ["通識-語文"]), course("核心A", 3, "GEN_ED", ["通識-核心"])])
    assert res.bucket_result("GEN_LANGUAGE").allocated_credits == D(8) and res.bucket_result("GEN_LANGUAGE").passed
    assert res.bucket_result("GEN_CORE").allocated_credits == D(3)
    assert res.bucket_result("GEN_DOMAIN").allocated_credits == ZERO and res.bucket_result("GEN_DOMAIN").deficit_credits == D(10)
    for bid in ("GEN_HUMANITIES", "GEN_SOCIAL", "GEN_NATURAL"):
        r = res.bucket_result(bid)
        assert r.allocated_courses_count == 0 and r.deficit_courses_count == 1 and not r.passed
    assert res.bucket_result("GEN_ED").allocated_credits == D(11) and res.bucket_result("GEN_ED").deficit_credits == D(17)
    assert res.bucket_result("GEN_LANGUAGE").deficit_courses == []
    assert res.bucket_result("GEN_INTEGRATED").deficit_credits == D(4)


def test_sibling_overflow_reserves_room_for_pending_sibling(ruleset):
    # 核心B/人文B/社會B overflow their sub-pools; none of it may crowd 統合 (4) or 三領域 (6) out of 領域素養.
    res = Auditor(ruleset).run(gen_ed_full())
    assert res.bucket_result("GEN_DOMAIN").allocated_credits == D(10)
    assert res.bucket_result("GEN_DOMAIN_3").allocated_credits == D(6)
    assert res.bucket_result("GEN_INTEGRATED").allocated_credits == D(4)
    assert res.bucket_result("GEN_ED").direct_credits == D(7)
    assert res.bucket_result("GEN_ED").allocated_credits == D(28) and res.bucket_result("GEN_ED").passed
    assert audit_of(res, "人文B").allocations[0].bucket_id == "GEN_ED"
    assert audit_of(res, "社會B").allocations[0].bucket_id == "GEN_ED"


def test_deficit_courses_lists_missing_required_names(ruleset):
    res = Auditor(ruleset).run([course("微積分(一)", 4, "REQUIRED")])
    req = res.bucket_result("REQUIRED")
    assert "微積分(二)" in req.deficit_courses and "微積分(一)" not in req.deficit_courses
    assert req.deficit_credits == D(39)


def test_name_normalization_matches_fullwidth_parens_and_spaces(ruleset):
    c = course("微積分 （一）", 4, "REQUIRED")
    assert normalize_name("微積分 （一）") == normalize_name("微積分(一)")
    res = Auditor(ruleset).run([c, course("微積分 Python 實作", 1, "REQUIRED")])
    assert res.bucket_result("REQUIRED").allocated_credits == D(5)
    assert audit_of(res, "微積分 （一）").log_parts == ["4 學分填入系專業必修（指定必修）"]


def test_fmt_credits():
    assert fmt_credits(D("3")) == "3"
    assert fmt_credits(D("1.50")) == "1.5"
    assert fmt_credits(2) == "2"
    assert fmt_credits(0) == "0"


def test_dedupe_prefers_passed_over_in_progress():
    a = course("X", 3, status="IN_PROGRESS", code="X1")
    b = course("X", 3, status="PASSED", code="X1")
    c = course("X", 3, status="WAIVED", code="X1")
    assert dedupe([a, b, c], {Status.PASSED, Status.IN_PROGRESS, Status.WAIVED}) == [b]
    assert dedupe([a], {Status.PASSED}) == []


def test_to_dict_is_json_serializable(ruleset):
    res = Auditor(ruleset).run(complete_transcript(), gate_states=GATES_OK)
    data = res.to_dict()
    text = json.dumps(data, ensure_ascii=False)
    assert '"total_valid_credits": 128.0' in text
    assert isinstance(data["buckets"], list) and isinstance(data["courses"], list)


def test_ruleset_validation_rejects_bad_references(ruleset):
    raw = json.loads(SEED.read_text(encoding="utf-8"))
    raw["buckets"][3]["overflow_target"] = "DOES_NOT_EXIST"
    with pytest.raises(ValueError):
        RuleSet.from_dict(raw)
    raw = json.loads(SEED.read_text(encoding="utf-8"))
    raw["buckets"].append({**raw["buckets"][3]})
    with pytest.raises(ValueError):
        RuleSet.from_dict(raw)
    with pytest.raises(ValueError):
        RuleSet.from_dict({**raw, "buckets": [{**raw["buckets"][3], "kind": "weird"}]})
