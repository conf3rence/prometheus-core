# -*- coding: utf-8 -*-
"""Pytest-обёртка над единым реестром проверок checks.py."""
import pytest

import checks


@pytest.mark.parametrize(
    "check",
    checks.CHECKS,
    ids=[c["id"] for c in checks.CHECKS],
)
def test_registry_check(check):
    res = checks.run_one(check)
    if res["status"] == "skip":
        assert check["id"] == "openmc_optional", (
            f"{check['title']}: неожиданный пропуск: {res['detail']}"
        )
        return
    assert res["status"] == "pass", (
        f"{check['title']}: {res['detail']}\n{res.get('traceback', '')}"
    )


def test_summary_and_report():
    results = [
        {"id": "a", "group": "system", "title": "A", "desc": "",
         "status": "pass", "detail": "ok", "elapsed": 0.1, "traceback": ""},
        {"id": "b", "group": "data", "title": "B", "desc": "",
         "status": "fail", "detail": "bad", "elapsed": 0.2, "traceback": "tb"},
        {"id": "c", "group": "neutron", "title": "C", "desc": "",
         "status": "skip", "detail": "нет Docker", "elapsed": 0.0, "traceback": ""},
    ]
    s = checks.summary(results)
    assert s["total"] == 3 and s["passed"] == 1 and s["failed"] == 1
    assert s["skipped"] == 1
    assert s["ok"] is False
    report = checks.format_report(results)
    assert "ОБНАРУЖЕНЫ ОШИБКИ" in report
    assert "PASS" in report and "FAIL" in report and "SKIP" in report
    skipped_only = [results[0], results[2]]
    s2 = checks.summary(skipped_only)
    assert s2["ok"] is True and s2["skipped"] == 1
