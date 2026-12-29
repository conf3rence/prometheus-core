# -*- coding: utf-8 -*-
"""Тесты SQLite-журнала расчётов и генератора отчётов (без Qt)."""
import io
import os
import zipfile

import pytest

import journal
import reports


def _png_bytes():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    fig = Figure(figsize=(3, 2))
    ax = fig.add_subplot(111)
    ax.plot([0, 1, 2], [0, 1, 4])
    ax.set_title("test")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=72)
    return buf.getvalue()


def test_journal_roundtrip_and_filters(tmp_path):
    db = str(tmp_path / "journal.sqlite")
    id1 = journal.log_calculation(
        db, "Гамма", {"материал": "lead", "изотоп": "Cs-137"},
        {"summary": "Доза: 1.0", "dose": 1e-3}, seed=42, n_hist=1000,
        elapsed=0.5, app_version="5.3.0")
    id2 = journal.log_calculation(
        db, "Заряженные", {"материал": "вода", "частица": "протон"},
        {"summary": "Пробег: 7.7 см"}, elapsed=0.01, app_version="5.3.0")
    id3 = journal.log_calculation(
        db, "Гамма", {"материал": "water"}, {"summary": "Ошибка: тест"},
        status="error", app_version="5.3.0")
    assert id1 and id2 and id3
    assert journal.count_entries(db) == 3

    e = journal.get_entry(db, id1)
    assert e["module"] == "Гамма" and e["seed"] == 42
    assert e["n_hist"] == 1000
    assert e["elapsed"] == pytest.approx(0.5)
    assert e["app_version"] == "5.3.0"
    assert e["params"]["материал"] == "lead"
    assert e["result"]["dose"] == pytest.approx(1e-3)

    assert len(journal.search_entries(db, query="lead")) == 1
    assert len(journal.search_entries(db, module="Гамма")) == 2
    assert len(journal.search_entries(db, status="error")) == 1
    assert journal.latest_entry(db)["id"] == id3
    assert journal.latest_entry(db, status="success")["id"] == id2
    assert "lead" in journal.params_summary(e)
    assert "Доза" in journal.summarize_entry(e)

    cmp_data = journal.compare_entries(db, [id1, id2])
    text = journal.format_compare_text(cmp_data)
    assert "Гамма" in text and "Заряженные" in text

    assert journal.delete_entries(db, [id3]) == 1
    assert journal.count_entries(db) == 2
    journal.clear_history(db)
    assert journal.count_entries(db) == 0
    assert journal.get_entry(db, id1) is None


def test_journal_migrates_old_schema(tmp_path):
    import sqlite3
    db = str(tmp_path / "old.sqlite")
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE history (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "timestamp TEXT, module TEXT, params TEXT, result TEXT, status TEXT)")
    conn.execute(
        "INSERT INTO history (timestamp, module, params, result, status) "
        "VALUES ('2026-01-01', 'Гамма', '{}', '{}', 'success')")
    conn.commit()
    conn.close()
    journal.init_db(db)
    conn = sqlite3.connect(db)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(history)")}
    conn.close()
    assert {"seed", "n_hist", "elapsed", "app_version"} <= cols
    assert journal.count_entries(db) == 1


def test_last_verification_roundtrip(tmp_path):
    path = str(tmp_path / "last_verification.json")
    assert journal.read_last_verification(path) is None
    summary = {"total": 3, "passed": 2, "failed": 1, "skipped": 0,
               "elapsed": 1.5, "ok": False}
    results = [
        {"id": "a", "title": "A", "status": "pass", "detail": "ok"},
        {"id": "b", "title": "B", "status": "fail", "detail": "bad"},
    ]
    journal.write_last_verification(path, summary, results, app_version="5.3.0")
    data = journal.read_last_verification(path)
    assert data["summary"]["failed"] == 1
    assert data["app_version"] == "5.3.0"
    assert data["failed"][0]["id"] == "b"


def test_reports_all_formats(tmp_path):
    params = {"Материал": "lead", "Историй": 1000, "Смещение": [1.0, 0.5, 0.0]}
    result = {"Доза": "1.2e-3 Гр/ч", "Пропускание": 0.123,
              "convergence": [{"n": 1000, "rel": 0.05}, {"n": 2000, "rel": 0.03}]}
    figures = [("График", _png_bytes())]
    png = _png_bytes()

    html_path = str(tmp_path / "report.html")
    reports.write_report(html_path, "Тест", params, result,
                         figures=figures, img_buf=png, version="5.3.0",
                         notes="Эталон NIST")
    html = open(html_path, encoding="utf-8").read()
    assert "Тест" in html and "lead" in html and "5.3.0" in html
    assert "data:image/png;base64," in html

    pdf_path = str(tmp_path / "report.pdf")
    reports.write_report(pdf_path, "Тест", params, result,
                         figures=figures, version="5.3.0")
    with open(pdf_path, "rb") as f:
        assert f.read(5) == b"%PDF-"
    assert os.path.getsize(pdf_path) > 1000

    zip_path = str(tmp_path / "report.zip")
    reports.write_report(zip_path, "Тест", params, result,
                         figures=figures, img_buf=png, version="5.3.0")
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        assert "README.txt" in names
        assert "params.csv" in names and "result.csv" in names
        assert any(n.startswith("figures/") and n.endswith(".png") for n in names)

    with pytest.raises(ValueError):
        reports.write_report(str(tmp_path / "report.xyz"), "Тест")


def test_flatten_items_handles_nested_and_arrays():
    items = reports.flatten_items({
        "a": 1, "nested": {"b": "x"}, "arr": [1, 2, 3],
        "big": list(range(100)), "tracks": [[1, 2, 3]],
    })
    d = dict(items)
    assert d["a"] == "1"
    assert d["nested.b"] == "x"
    assert d["arr"] == "1, 2, 3"
    assert "100" in d["big"]
    assert d["tracks"] == "[массив данных]"
