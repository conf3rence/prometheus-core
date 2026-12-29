"""journal.py — SQLite-журнал расчётов и вспомогательные функции Prometheus Core.

Не зависит от Qt: используется GUI и тестами напрямую.
"""
import json
import os
import sqlite3
import time

SCHEMA_VERSION = 2

_EXTRA_COLUMNS = (
    ("seed", "INTEGER"),
    ("n_hist", "INTEGER"),
    ("elapsed", "REAL"),
    ("app_version", "TEXT"),
)


def _json_default(obj):
    try:
        import numpy as np
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
    except Exception:
        pass
    return str(obj)


def init_db(db_path):
    """Создаёт/мигрирует таблицу history. Возвращает путь к БД."""
    folder = os.path.dirname(os.path.abspath(db_path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        c = conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            module TEXT,
            params TEXT,
            result TEXT,
            status TEXT
        )""")
        cols = {row[1] for row in c.execute("PRAGMA table_info(history)")}
        for name, decl in _EXTRA_COLUMNS:
            if name not in cols:
                c.execute(f"ALTER TABLE history ADD COLUMN {name} {decl}")
        c.execute("CREATE INDEX IF NOT EXISTS idx_history_module ON history(module)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_history_status ON history(status)")
        conn.commit()
    finally:
        conn.close()
    return db_path


def _pick(params, result, explicit, keys):
    if explicit is not None:
        return explicit
    for src in (params, result):
        if isinstance(src, dict):
            for key in keys:
                if key in src and src[key] is not None:
                    try:
                        return src[key]
                    except Exception:
                        pass
    return None


def log_calculation(db_path, module, params, result, status="success",
                    seed=None, n_hist=None, elapsed=None, app_version=None):
    """Добавляет запись в журнал и возвращает её id (или None при ошибке)."""
    try:
        init_db(db_path)
        params = params if isinstance(params, dict) else {"value": params}
        result = result if isinstance(result, dict) else {"value": result}
        seed_val = _pick(params, result, seed, ("seed", "Seed"))
        try:
            seed_int = int(seed_val) if seed_val is not None else None
        except Exception:
            seed_int = None
        n_val = _pick(params, result, n_hist, ("n_hist", "n", "историй", "частиц"))
        try:
            n_int = int(n_val) if n_val is not None else None
        except Exception:
            n_int = None
        elapsed_val = _pick(params, result, elapsed, ("time", "elapsed", "elapsed_time"))
        try:
            elapsed_f = float(elapsed_val) if elapsed_val is not None else None
        except Exception:
            elapsed_f = None
        conn = sqlite3.connect(db_path)
        try:
            c = conn.cursor()
            c.execute(
                "INSERT INTO history (timestamp, module, params, result, status, "
                "seed, n_hist, elapsed, app_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    time.strftime("%Y-%m-%d %H:%M:%S"), str(module),
                    json.dumps(params, ensure_ascii=False, default=_json_default),
                    json.dumps(result, ensure_ascii=False, default=_json_default),
                    str(status), seed_int, n_int, elapsed_f,
                    str(app_version) if app_version is not None else None,
                ),
            )
            entry_id = c.lastrowid
            conn.commit()
            return entry_id
        finally:
            conn.close()
    except Exception as exc:
        print(f"ОШИБКА БАЗЫ ДАННЫХ: {exc}")
        return None


def _row_to_entry(row):
    keys = ("id", "timestamp", "module", "params", "result", "status",
            "seed", "n_hist", "elapsed", "app_version")
    raw = dict(zip(keys, row))
    for field, empty in (("params", {}), ("result", {})):
        try:
            raw[field] = json.loads(raw[field]) if raw[field] else empty
        except Exception:
            raw[field] = {"raw": str(raw[field])}
    return raw


def search_entries(db_path, query="", module=None, status=None, limit=200,
                   order_desc=True):
    """Ищет записи журнала. query — токены через пробел (AND, без учёта регистра)."""
    init_db(db_path)
    sql = ("SELECT id, timestamp, module, params, result, status, "
           "seed, n_hist, elapsed, app_version FROM history")
    where = []
    args = []
    if module and str(module).lower() not in ("all", "все", ""):
        where.append("module = ?")
        args.append(str(module))
    if status and str(status).lower() not in ("all", "все", ""):
        where.append("status = ?")
        args.append(str(status))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id " + ("DESC" if order_desc else "ASC")
    if limit:
        sql += " LIMIT ?"
        args.append(int(limit))
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    entries = [_row_to_entry(r) for r in rows]
    tokens = [t for t in str(query or "").lower().split() if t]
    if tokens:
        filtered = []
        for entry in entries:
            hay = " ".join([
                str(entry.get("module", "")),
                str(entry.get("status", "")),
                str(entry.get("timestamp", "")),
                json.dumps(entry.get("params", {}), ensure_ascii=False),
                json.dumps(entry.get("result", {}), ensure_ascii=False),
                str(entry.get("seed", "")),
                str(entry.get("n_hist", "")),
            ]).lower()
            if all(tok in hay for tok in tokens):
                filtered.append(entry)
        entries = filtered
    return entries


def get_entry(db_path, entry_id):
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT id, timestamp, module, params, result, status, "
            "seed, n_hist, elapsed, app_version FROM history WHERE id = ?",
            (int(entry_id),)).fetchone()
    finally:
        conn.close()
    return _row_to_entry(row) if row else None


def delete_entries(db_path, ids):
    ids = [int(i) for i in ids]
    if not ids:
        return 0
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        placeholders = ",".join("?" for _ in ids)
        cur = conn.execute(f"DELETE FROM history WHERE id IN ({placeholders})", ids)
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def clear_history(db_path):
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DELETE FROM history")
        conn.commit()
    finally:
        conn.close()


def count_entries(db_path):
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM history").fetchone()[0])
    finally:
        conn.close()


def latest_entry(db_path, status=None):
    entries = search_entries(db_path, status=status, limit=1)
    return entries[0] if entries else None


def summarize_entry(entry):
    result = entry.get("result") or {}
    for key in ("summary", "summary_text", "message"):
        if result.get(key):
            return str(result[key])
    # если summary нет — собираем первые скалярные результаты
    parts = []
    for key, val in result.items():
        if key in ("time", "elapsed", "elapsed_time"):
            continue
        if isinstance(val, (int, float, bool, str)):
            parts.append(f"{key}={val}")
        if len(parts) >= 3:
            break
    if parts:
        return "; ".join(parts)
    return entry.get("status", "")


def params_summary(entry):
    params = entry.get("params") or {}
    parts = []
    for key in ("материал", "mat", "изотоп", "iso", "частица", "particle",
                "спектр", "geom", "R", "энергия", "E"):
        if key in params and isinstance(params[key], (str, int, float, bool)):
            parts.append(f"{key}={params[key]}")
    return ", ".join(parts[:5]) if parts else json.dumps(params, ensure_ascii=False)[:120]


def compare_entries(db_path, ids):
    """Возвращает side-by-side сравнение до двух записей журнала."""
    entries = [get_entry(db_path, i) for i in ids[:2]]
    entries = [e for e in entries if e]
    if not entries:
        return {"entries": [], "params": [], "results": []}

    def flatten(data, prefix=""):
        out = []
        if isinstance(data, dict):
            for key, val in data.items():
                name = f"{prefix}.{key}" if prefix else str(key)
                if isinstance(val, dict):
                    out.extend(flatten(val, name))
                elif isinstance(val, (list, tuple)):
                    if len(val) <= 5 and all(not isinstance(v, (dict, list)) for v in val):
                        out.append((name, ", ".join(str(v) for v in val)))
                    else:
                        out.append((name, f"[{len(val)} элем.]"))
                else:
                    out.append((name, val))
        return out

    def merge(attr):
        per = [dict(flatten(e.get(attr) or {})) for e in entries]
        order = []
        for d in per:
            for k in d:
                if k not in order:
                    order.append(k)
        rows = []
        for key in order:
            vals = [d.get(key) for d in per]
            if any(v not in (None, "") for v in vals):
                rows.append((key, vals))
        return rows

    return {
        "entries": entries,
        "params": merge("params"),
        "results": merge("result"),
    }


def format_compare_text(cmp_data):
    entries = cmp_data.get("entries", [])
    if not entries:
        return "Нет записей для сравнения."
    lines = ["СРАВНЕНИЕ РАСЧЁТОВ (side-by-side)", "=" * 60]
    for e in entries:
        lines.append(f"#{e['id']} | {e['timestamp']} | {e['module']} | {e['status']} "
                     f"| seed={e.get('seed')} | N={e.get('n_hist')}")
    for title, rows in (("ПАРАМЕТРЫ", cmp_data.get("params", [])),
                        ("РЕЗУЛЬТАТЫ", cmp_data.get("results", []))):
        lines.append(f"\n[{title}]")
        for key, vals in rows:
            if len(vals) == 1:
                lines.append(f"  {key}: {vals[0]}")
            else:
                a = vals[0] if len(vals) > 0 else None
                b = vals[1] if len(vals) > 1 else None
                lines.append(f"  {key}: A={a} | B={b}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Статус последней верификации (для стартового дашборда)
# ---------------------------------------------------------------------------
def write_last_verification(path, summary, results=None, app_version=""):
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    payload = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "app_version": app_version,
        "summary": summary,
        "failed": [
            {"id": r.get("id"), "title": r.get("title"), "detail": r.get("detail")}
            for r in (results or []) if r.get("status") == "fail"
        ],
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return payload


def read_last_verification(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None
