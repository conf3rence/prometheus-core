"""reports.py — генерация отчётов Prometheus Core (PDF, HTML, CSV-архив).

Модуль не зависит от Qt: его можно тестировать и использовать отдельно от GUI.
Все писатели принимают единый набор данных:
    title, params (dict), result (dict или None), figures ([(caption, png_bytes)]),
    img_buf (устаревший одиночный PNG-поток/байты), version, notes.
"""
import base64
import csv
import datetime
import html
import io
import os
import zipfile

import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


# ---------------------------------------------------------------------------
# Общие вспомогательные функции
# ---------------------------------------------------------------------------
def _now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fmt(value):
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, float):
        if value == 0:
            return "0"
        if abs(value) >= 1e5 or abs(value) < 1e-3:
            return f"{value:.6g}"
        return f"{value:.6g}"
    if value is None:
        return "—"
    return str(value)


def flatten_items(obj, prefix=""):
    """Превращает вложенный словарь в список пар (ключ, строка) для отчётов."""
    items = []
    if obj is None:
        return items
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in ("tracks", "track_energies", "track_lengths", "track_events",
                       "grid", "tracks_x", "leak"):
                items.append((f"{prefix}{key}", f"[массив данных]"))
                continue
            name = f"{prefix}{key}" if not prefix else f"{prefix}.{key}"
            if isinstance(value, dict):
                items.extend(flatten_items(value, name))
            elif isinstance(value, (list, tuple)):
                if len(value) <= 6 and all(not isinstance(v, dict) for v in value):
                    items.append((name, ", ".join(_fmt(v) for v in value)))
                else:
                    items.append((name, f"[{len(value)} элем.]"))
            else:
                items.append((name, _fmt(value)))
    else:
        items.append((prefix or "значение", _fmt(obj)))
    return items


def _normalize_figures(figures=None, img_buf=None):
    out = []
    if img_buf is not None:
        try:
            if hasattr(img_buf, "getvalue"):
                data = img_buf.getvalue()
            elif isinstance(img_buf, (bytes, bytearray)):
                data = bytes(img_buf)
            else:
                pos = img_buf.tell() if hasattr(img_buf, "tell") else None
                data = img_buf.read()
                if pos is not None and hasattr(img_buf, "seek"):
                    img_buf.seek(pos)
            if data:
                out.append(("График", data))
        except Exception:
            pass
    for entry in figures or []:
        if isinstance(entry, (tuple, list)) and len(entry) >= 2:
            caption, data = entry[0], entry[1]
        else:
            caption, data = "График", entry
        if hasattr(data, "getvalue"):
            data = data.getvalue()
        elif hasattr(data, "read"):
            pos = data.tell() if hasattr(data, "tell") else None
            data = data.read()
            if pos is not None and hasattr(data, "seek"):
                data.seek(pos)
        if data:
            out.append((str(caption), bytes(data)))
    return out


def _register_fonts():
    font_name = "Helvetica"
    font_bold = "Helvetica-Bold"
    try:
        font_path = os.path.join(os.path.dirname(reportlab.__file__), "fonts", "DejaVuSans.ttf")
        if os.path.exists(font_path):
            pdfmetrics.registerFont(TTFont("CyrFont", font_path))
            font_name = "CyrFont"
            font_bold = "CyrFont"
            bold_candidates = [
                os.path.join(os.path.dirname(reportlab.__file__), "fonts", "DejaVuSans-Bold.ttf"),
                r"C:\Windows\Fonts\arialbd.ttf",
            ]
            for bp in bold_candidates:
                if os.path.exists(bp):
                    try:
                        pdfmetrics.registerFont(TTFont("CyrFontBold", bp))
                        font_bold = "CyrFontBold"
                        break
                    except Exception:
                        pass
    except Exception:
        pass
    if font_name == "Helvetica":
        arial = r"C:\Windows\Fonts\arial.ttf"
        arial_bd = r"C:\Windows\Fonts\arialbd.ttf"
        if os.path.exists(arial):
            pdfmetrics.registerFont(TTFont("CyrArial", arial))
            font_name = "CyrArial"
            font_bold = "CyrArial"
            if os.path.exists(arial_bd):
                try:
                    pdfmetrics.registerFont(TTFont("CyrArial-Bold", arial_bd))
                    font_bold = "CyrArial-Bold"
                except Exception:
                    pass
    return font_name, font_bold


def _wrap_text(text, font, size, max_width):
    lines = []
    for paragraph in str(text).splitlines() or [""]:
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else current + " " + word
            if pdfmetrics.stringWidth(candidate, font, size) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                while pdfmetrics.stringWidth(word, font, size) > max_width and len(word) > 1:
                    cut = len(word)
                    while cut > 1 and pdfmetrics.stringWidth(word[:cut], font, size) > max_width:
                        cut -= 1
                    lines.append(word[:cut])
                    word = word[cut:]
                current = word
        lines.append(current)
    return lines or [""]


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def write_pdf(path, title, params=None, result=None, figures=None,
              img_buf=None, version="", notes=None):
    path = str(path)
    font_name, font_bold = _register_fonts()
    c = canvas.Canvas(path, pagesize=A4)
    width, height = A4
    margin_x = 42
    usable_w = width - 2 * margin_x
    y = height - 48

    def new_page():
        nonlocal y
        c.showPage()
        y = height - 48

    def ensure_space(need):
        nonlocal y
        if y - need < 55:
            new_page()

    # Заголовок
    c.setFont(font_bold, 18)
    c.drawString(margin_x, y, str(title)[:90])
    y -= 20
    c.setFont(font_name, 9)
    c.setFillColorRGB(0.42, 0.45, 0.50)
    ver_part = f" | Prometheus Core v{version}" if version else ""
    c.drawString(margin_x, y, f"Дата генерации: {_now_str()}{ver_part}")
    y -= 8
    c.setStrokeColorRGB(0.75, 0.78, 0.82)
    c.line(margin_x, y, width - margin_x, y)
    c.setFillColorRGB(0.1, 0.1, 0.1)
    y -= 18

    def draw_section(heading):
        nonlocal y
        ensure_space(34)
        c.setFont(font_bold, 12)
        c.setFillColorRGB(0.08, 0.25, 0.48)
        c.drawString(margin_x, y, heading)
        y -= 6
        c.setStrokeColorRGB(0.80, 0.83, 0.87)
        c.line(margin_x, y, width - margin_x, y)
        c.setFillColorRGB(0.1, 0.1, 0.1)
        y -= 13

    def draw_kv_pairs(pairs):
        nonlocal y
        key_w = 165
        val_w = usable_w - key_w - 8
        c.setFont(font_name, 9)
        for key, value in pairs:
            key_lines = _wrap_text(key, font_name, 9, key_w - 6)
            val_lines = _wrap_text(value, font_name, 9, val_w)
            rows = max(len(key_lines), len(val_lines))
            ensure_space(rows * 11 + 4)
            c.setFillColorRGB(0.32, 0.35, 0.40)
            c.setFont(font_name, 9)
            for i, line in enumerate(key_lines):
                c.drawString(margin_x, y - i * 11, line)
            c.setFillColorRGB(0.08, 0.08, 0.08)
            for i, line in enumerate(val_lines):
                c.drawString(margin_x + key_w, y - i * 11, line)
            y -= rows * 11 + 4
        y -= 4

    param_pairs = flatten_items(params or {})
    if param_pairs:
        draw_section("Параметры расчёта")
        draw_kv_pairs(param_pairs)

    result_pairs = flatten_items(result) if result else []
    if result_pairs:
        draw_section("Результаты и погрешность")
        draw_kv_pairs(result_pairs)

    figs = _normalize_figures(figures, img_buf)
    if figs:
        draw_section("Графики")
        for caption, data in figs:
            try:
                img_reader = ImageReader(io.BytesIO(data))
                iw, ih = img_reader.getSize()
                target_w = min(usable_w, iw * 0.72)
                scale = target_w / iw if iw else 1.0
                target_h = ih * scale
                max_h = 360
                if target_h > max_h:
                    target_h = max_h
                    target_w = iw * (max_h / ih)
                ensure_space(target_h + 28)
                if caption:
                    c.setFont(font_bold, 10)
                    c.setFillColorRGB(0.15, 0.20, 0.28)
                    c.drawString(margin_x, y, str(caption)[:110])
                    y -= 8
                x_img = margin_x + max(0, (usable_w - target_w) / 2)
                c.drawImage(img_reader, x_img, y - target_h, width=target_w,
                            height=target_h, preserveAspectRatio=True, mask="auto")
                y -= target_h + 18
            except Exception as exc:
                ensure_space(16)
                c.setFont(font_name, 9)
                c.setFillColorRGB(0.7, 0.15, 0.15)
                c.drawString(margin_x, y, f"[Не удалось вставить график {caption}: {exc}]")
                y -= 14

    if notes:
        draw_section("Примечания")
        c.setFont(font_name, 9)
        for line in _wrap_text(notes, font_name, 9, usable_w):
            ensure_space(13)
            c.drawString(margin_x, y, line)
            y -= 12

    # Футер на каждой странице
    footer = (
        "Проект верифицирован по NIST XCOM, NIST PSTAR/ESTAR, ICRP-107 и аналитическим эталонам. "
        f"Prometheus Core v{version}."
    )
    page_num = c.getPageNumber()
    c.setFont(font_name, 8)
    c.setFillColorRGB(0.45, 0.48, 0.52)
    c.drawString(margin_x, 28, footer[:125])
    c.drawRightString(width - margin_x, 28, f"стр. {page_num}")
    c.save()
    return path


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
_HTML_CSS = """
body { font-family: 'Segoe UI', Arial, sans-serif; background:#f6f8fa; color:#1f2328;
       margin:0; padding:24px; }
.wrap { max-width: 1000px; margin: 0 auto; background:#ffffff; border:1px solid #d0d7de;
        border-radius:10px; padding:24px 28px; box-shadow:0 1px 4px rgba(0,0,0,.06); }
h1 { font-size: 24px; margin: 0 0 4px 0; color:#0b3d6e; }
.meta { color:#57606a; font-size:13px; margin-bottom:18px; }
h2 { font-size: 17px; color:#0b3d6e; border-bottom:1px solid #d0d7de;
     padding-bottom:4px; margin-top:24px; }
table { border-collapse: collapse; width:100%; font-size:13px; margin-top:8px; }
td { border-bottom:1px solid #eaeef2; padding:6px 8px; vertical-align:top; }
td.k { width:34%; color:#57606a; font-weight:600; }
code { background:#f6f8fa; padding:1px 4px; border-radius:4px; }
figure { margin:16px 0; }
figure img { max-width:100%; border:1px solid #d0d7de; border-radius:6px; }
figcaption { color:#57606a; font-size:12px; margin-top:4px; }
footer { margin-top:26px; padding-top:10px; border-top:1px solid #d0d7de;
         color:#57606a; font-size:12px; }
"""


def write_html(path, title, params=None, result=None, figures=None,
               img_buf=None, version="", notes=None):
    def esc(v):
        return html.escape(str(v))

    def table_html(pairs):
        if not pairs:
            return "<p style='color:#57606a;'>Нет данных.</p>"
        rows = "".join(
            f"<tr><td class='k'>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in pairs)
        return f"<table>{rows}</table>"

    parts = [
        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'>",
        f"<title>{esc(title)} — Prometheus Core</title>",
        f"<style>{_HTML_CSS}</style></head><body><div class='wrap'>",
        f"<h1>{esc(title)}</h1>",
        "<div class='meta'>Дата генерации: " + esc(_now_str()) +
        (f" &nbsp;|&nbsp; Prometheus Core v{esc(version)}" if version else "") + "</div>",
    ]
    params = params or {}
    if params:
        parts.append("<h2>Параметры расчёта</h2>")
        parts.append(table_html(flatten_items(params)))
    if result:
        parts.append("<h2>Результаты и погрешность</h2>")
        parts.append(table_html(flatten_items(result)))
    figs = _normalize_figures(figures, img_buf)
    if figs:
        parts.append("<h2>Графики</h2>")
        for caption, data in figs:
            b64 = base64.b64encode(data).decode("ascii")
            parts.append("<figure>")
            parts.append(f"<img alt='{esc(caption)}' src='data:image/png;base64,{b64}'>")
            if caption:
                parts.append(f"<figcaption>{esc(caption)}</figcaption>")
            parts.append("</figure>")
    if notes:
        parts.append("<h2>Примечания</h2>")
        parts.append("<p>" + esc(notes).replace("\n", "<br>") + "</p>")
    parts.append(
        "<footer>Проект верифицирован по NIST XCOM, NIST PSTAR/ESTAR, ICRP-107 и "
        "аналитическим эталонам. Prometheus Core"
        + (f" v{esc(version)}" if version else "") + ".</footer>")
    parts.append("</div></body></html>")
    path = str(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return path


# ---------------------------------------------------------------------------
# CSV-архив (ZIP)
# ---------------------------------------------------------------------------
def _write_csv(zf, arcname, header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(header)
    writer.writerows(rows)
    zf.writestr(arcname, "\ufeff" + buf.getvalue())


def write_csv_archive(path, title, params=None, result=None, figures=None,
                      img_buf=None, version="", notes=None):
    path = str(path)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "README.txt",
            f"{title}\nСгенерировано: {_now_str()}\n"
            f"Prometheus Core v{version}\n"
            "Состав архива: params.csv, result.csv, figures/*.png\n"
            + (f"\nПримечания: {notes}\n" if notes else ""))
        _write_csv(zf, "params.csv", ["Параметр", "Значение"], flatten_items(params or {}))
        _write_csv(zf, "result.csv", ["Показатель", "Значение"], flatten_items(result or {}))

        result = result or {}
        if isinstance(result.get("convergence"), list) and result["convergence"]:
            conv = result["convergence"]
            keys = list(conv[0].keys())
            _write_csv(zf, "convergence.csv", keys,
                       [[row.get(k, "") for k in keys] for row in conv])
        if isinstance(result.get("sweep"), list) and result["sweep"]:
            rows = result["sweep"]
            keys = list(rows[0].keys())
            _write_csv(zf, "sweep.csv", keys,
                       [[row.get(k, "") for k in keys] for row in rows])
        if isinstance(result.get("profile"), list) and result["profile"]:
            rows = result["profile"]
            keys = list(rows[0].keys())
            _write_csv(zf, "profile.csv", keys,
                       [[row.get(k, "") for k in keys] for row in rows])

        for idx, (caption, data) in enumerate(_normalize_figures(figures, img_buf), start=1):
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(caption))
            safe = safe[:40].strip("_") or f"figure_{idx}"
            zf.writestr(f"figures/{idx:02d}_{safe}.png", data)
    return path


def write_report(path, title, params=None, result=None, figures=None,
                 img_buf=None, version="", notes=None):
    """Пишет отчёт по расширению пути: .pdf, .html/.htm или .zip (CSV-архив)."""
    ext = os.path.splitext(str(path))[1].lower()
    if not ext:
        path = str(path) + ".pdf"
        ext = ".pdf"
    if ext == ".pdf":
        return write_pdf(path, title, params, result, figures, img_buf, version, notes)
    if ext in (".html", ".htm"):
        return write_html(path, title, params, result, figures, img_buf, version, notes)
    if ext == ".zip":
        return write_csv_archive(path, title, params, result, figures, img_buf, version, notes)
    raise ValueError(f"Неподдерживаемый формат отчёта: {ext}")
