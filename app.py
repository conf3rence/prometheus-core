"""app.py — GUI Prometheus Core v5.3.0"""
import os, sys, json, base64, time, glob
import multiprocessing as mp
from io import BytesIO
os.environ.setdefault("QT_API", "pyside6")
import numpy as np
from PySide6 import QtCore, QtWidgets, QtGui
import matplotlib
matplotlib.use("QtAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as _MplNavToolbar


class _CornerAligner(QtCore.QObject):
    """Выравнивает угловой виджет QMenuBar по высоте строки меню.

    QMenuBar прижимает corner widget к верху, из-за чего компактная кнопка
    выглядит «съехавшей» относительно пунктов меню. Здесь высота обёртки
    синхронизируется с высотой строки меню, а сама кнопка центрируется
    внутри неё QHBoxLayout'ом.
    """

    def __init__(self, menubar, widget):
        super().__init__(menubar)
        self._mb = menubar
        self._w = widget
        menubar.installEventFilter(self)
        self._sync()

    def _sync(self):
        h = self._mb.height()
        if h > 0 and self._w.height() != h:
            self._w.setFixedHeight(h)

    def eventFilter(self, obj, event):
        if obj is self._mb and event.type() in (
            QtCore.QEvent.Type.Resize, QtCore.QEvent.Type.Show, QtCore.QEvent.Type.StyleChange
        ):
            self._sync()
        return super().eventFilter(obj, event)


class NavToolbar(_MplNavToolbar):
    """Панель навигации matplotlib, устойчивая к закрытию/удалению виджетов.

    При закрытии вкладок/всплывающих окон Qt может удалить C++-объект
    QLabel раньше, чем придёт отложенное событие движения мыши. Штатный
    matplotlib бросает RuntimeError («Internal C++ object already deleted»)
    в консоль на каждое движение. Здесь такие гонки безопасно гасятся.
    """

    def set_message(self, s):
        try:
            super().set_message(s)
        except RuntimeError:
            pass

    def mouse_move(self, event):
        try:
            super().mouse_move(event)
        except RuntimeError:
            pass

    def draw_rubberband(self, event, x0, y0, x1, y1):
        try:
            super().draw_rubberband(event, x0, y0, x1, y1)
        except RuntimeError:
            pass

    def remove_rubberband(self):
        try:
            super().remove_rubberband()
        except RuntimeError:
            pass

from matplotlib.colors import LogNorm
import physics as P
import validator
import checks
import reports
import journal
import reportlab
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import io
import requests
import psutil
import cProfile
import pstats
import platform
import zipfile
import sqlite3
import math
import importlib.util
import glob

APP_VERSION = "5.3.0"

# ==========================================
# ГЛОБАЛЬНЫЕ НАСТРОЙКИ СБОРКИ
# ==========================================
THEME_DARK = """
    QWidget { 
        background-color: #0d1117; 
        color: #c9d1d9; 
        font-family: "Segoe UI", "Arial", sans-serif; 
        font-size: 13px; 
    }
    
    /* КРАСИВЫЕ ВКЛАДКИ */
    QTabWidget::pane { 
        border: 1px solid #30363d; 
        border-radius: 6px; 
        background-color: #0d1117; 
        top: -1px; 
    }
    QTabBar::tab { 
        background-color: #161b22; 
        color: #8b949e; 
        padding: 8px 16px; 
        border: 1px solid #30363d; 
        border-bottom: none; 
        border-top-left-radius: 6px; 
        border-top-right-radius: 6px; 
        margin-right: 2px; 
        margin-top: 4px; 
    }
    QTabBar::tab:selected { 
        background-color: #0d1117; 
        color: #58a6ff; 
        border-top: 2px solid #f78166; 
        font-weight: bold; 
    }
    QTabBar::tab:hover:!selected { 
        background-color: #21262d; 
        color: #c9d1d9; 
    }
    
    /* КНОПКИ */
    QPushButton { 
        background-color: #21262d; 
        color: #c9d1d9; 
        border: 1px solid #30363d; 
        border-radius: 6px; 
        padding: 6px 12px; 
    }
    QPushButton:hover { 
        background-color: #30363d; 
        border: 1px solid #8b949e; 
    }
    QPushButton:pressed { 
        background-color: #161b22; 
    }
    QPushButton:disabled { 
        background-color: #161b22; 
        color: #484f58; 
        border: 1px solid #21262d; 
    }
    
    /* ПОЛЯ ВВОДА */
    QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox { 
        background-color: #0d1117; 
        color: #c9d1d9; 
        border: 1px solid #30363d; 
        border-radius: 6px; 
        padding: 6px 8px; 
    }
    QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover { 
        border: 1px solid #58a6ff; 
    }
    
    /* ПОЛНОСТЬЮ УБИРАЕМ КНОПКИ У ЧИСЛОВЫХ ПОЛЕЙ */
    QSpinBox::up-button, QDoubleSpinBox::up-button,
    QSpinBox::down-button, QDoubleSpinBox::down-button {
        width: 0px;
        height: 0px;
        border: none;
        background: transparent;
    }

    /* КРАСИВАЯ СТРЕЛОЧКА У СПИСКОВ (БЕЗ СЕРОГО КВАДРАТА) */
    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 24px;
        border-left: none; /* Убираем разделительную линию */
        background-color: transparent; /* Делаем фон прозрачным */
    }
    QComboBox::drop-down:hover {
        background-color: transparent; /* Убираем заливку при наведении */
    }
    QComboBox::down-arrow {
        image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10' viewBox='0 0 10 10'><path d='M5 7L1 3h8L5 7z' fill='%23c9d1d9'/></svg>");
        width: 10px;
        height: 10px;
    }
    QComboBox::drop-down:hover {
        background-color: #30363d;
    }
    QComboBox::down-arrow {
        image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 10 10'><path d='M5 8L1 2h8L5 8z' fill='%23ffffff'/></svg>");
        width: 12px;
        height: 12px;
    }
    QComboBox QAbstractItemView { 
        background-color: #161b22; 
        color: #c9d1d9; 
        selection-background-color: #1f6feb; 
        selection-color: #ffffff; 
        border: 1px solid #30363d; 
    }
    
    /* ТАБЛИЦЫ И ТЕКСТ */
    QTableWidget { 
        background-color: #0d1117; 
        color: #c9d1d9; 
        gridline-color: #30363d; 
        border: 1px solid #30363d; 
        border-radius: 6px; 
        selection-background-color: #1f6feb; 
    }
    QHeaderView::section { 
        background-color: #161b22; 
        color: #8b949e; 
        border: 1px solid #30363d; 
        padding: 4px; 
    }
    QTextEdit, QPlainTextEdit { 
        background-color: #010409; 
        color: #c9d1d9; 
        border: 1px solid #30363d; 
        border-radius: 6px; 
        font-family: Consolas, monospace; 
        selection-background-color: #1f6feb; 
    }
    
    /* СКРОЛЛБАРЫ И МЕНЮ */
    QScrollBar:vertical { 
        border: none; 
        background: #0d1117; 
        width: 10px; 
        margin: 0px; 
    }
    QScrollBar::handle:vertical { 
        background: #30363d; 
        min-height: 20px; 
        border-radius: 5px; 
    }
    QScrollBar::handle:vertical:hover { 
        background: #8b949e; 
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { 
        border: none; 
        background: none; 
    }
    QMenuBar { 
        background-color: #0d1117; 
        color: #c9d1d9; 
    }
    QMenuBar::item:selected { 
        background-color: #161b22; 
        color: #58a6ff; 
    }
    QMenu { 
        background-color: #161b22; 
        color: #c9d1d9; 
        border: 1px solid #30363d; 
    }
    QMenu::item:selected { 
        background-color: #1f6feb; 
        color: #ffffff; 
    }
    QStatusBar { 
        background-color: #161b22; 
        color: #8b949e; 
    }
    
    /* ПАНЕЛЬ ИНСТРУМЕНТОВ И ДОК-ПАНЕЛЬ */
    QToolBar { 
        background-color: #0d1117; 
        border: none; 
        spacing: 3px; 
    }
    QToolButton { 
        background-color: transparent; 
        border: none; 
        border-radius: 4px; 
        padding: 4px; 
    }
    QToolButton:hover { 
        background-color: #30363d; 
    }
    QDockWidget { 
        color: #58a6ff; 
        font-weight: bold; 
        border: 1px solid #30363d; 
    }
    QDockWidget::title { 
        background: #161b22; 
        text-align: left; 
        padding-left: 5px; 
    }
"""

THEME_LIGHT = """
    QWidget { 
        background-color: #ffffff; 
        color: #24292f; 
        font-family: "Segoe UI", "Arial", sans-serif; 
        font-size: 13px; 
    }
    QTabWidget::pane { 
        border: 1px solid #d0d7de; 
        border-radius: 6px; 
        background-color: #f6f8fa; 
        top: -1px; 
    }
    QTabBar::tab { 
        background-color: #ffffff; 
        color: #57606a; 
        padding: 8px 16px; 
        border: 1px solid #d0d7de; 
        border-bottom: none; 
        border-top-left-radius: 6px; 
        border-top-right-radius: 6px; 
        margin-right: 2px; 
        margin-top: 4px;
    }
    QTabBar::tab:selected { 
        background-color: #f6f8fa; 
        color: #0969da; 
        border-top: 2px solid #fd8c73; 
        font-weight: bold; 
    }
    QTabBar::tab:hover:!selected { 
        background-color: #f3f4f6; 
        color: #24292f; 
    }
    QPushButton { 
        background-color: #f6f8fa; 
        color: #24292f; 
        border: 1px solid #d0d7de; 
        border-radius: 6px; 
        padding: 6px 12px; 
    }
    QPushButton:hover { 
        background-color: #eaeef2; 
        border: 1px solid #8c959f; 
    }
    
    /* ПОЛЯ ВВОДА */
    QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit { 
        background-color: #ffffff; 
        color: #24292f; 
        border: 1px solid #d0d7de; 
        border-radius: 6px; 
        padding: 6px 8px; 
    }
    
    /* УБИРАЕМ КНОПКИ У СПИНБОКСОВ */
    QSpinBox::up-button, QDoubleSpinBox::up-button,
    QSpinBox::down-button, QDoubleSpinBox::down-button {
        width: 0px;
        height: 0px;
        border: none;
        background: transparent;
    }

    /* СВЕТЛАЯ ТЕМА: СТРЕЛОЧКА БЕЗ КВАДРАТА */
    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 24px;
        border-left: none;
        background-color: transparent;
    }
    QComboBox::down-arrow {
        image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10' viewBox='0 0 10 10'><path d='M5 7L1 3h8L5 7z' fill='%2324292f'/></svg>");
        width: 10px;
        height: 10px;
    }
    QComboBox::down-arrow {
        image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 10 10'><path d='M5 8L1 2h8L5 8z' fill='%2324292f'/></svg>");
        width: 12px;
        height: 12px;
    }
    
    QTableWidget { 
        background-color: #ffffff; 
        color: #24292f; 
        gridline-color: #d0d7de; 
        border: 1px solid #d0d7de; 
        selection-background-color: #0969da; 
    }
    QHeaderView::section { 
        background-color: #f6f8fa; 
        color: #57606a; 
        border: 1px solid #d0d7de; 
        padding: 4px; 
    }
    QMenuBar { background-color: #ffffff; color: #24292f; }
    QMenuBar::item:selected { background-color: #f6f8fa; color: #0969da; }
    QMenu { background-color: #ffffff; color: #24292f; border: 1px solid #d0d7de; }
    QMenu::item:selected { background-color: #0969da; color: #ffffff; }
    QStatusBar { background-color: #f6f8fa; color: #57606a; }
"""

def apply_dark_theme_to_axes(fig, axes_list):
    """Вспомогательная функция для перекраски графиков Matplotlib в темный стиль"""
    fig.patch.set_facecolor('#161b22')
    for ax in axes_list:
        ax.set_facecolor('#0d1117')
        ax.tick_params(colors='#8b949e', which='both')
        ax.xaxis.label.set_color('#c9d1d9')
        ax.yaxis.label.set_color('#c9d1d9')
        ax.title.set_color('#58a6ff')
        ax.grid(True, color='#30363d', linestyle='--', linewidth=0.5)
        for spine in ax.spines.values():
            spine.set_color('#30363d')

OUT = P.OUT_DIR

def get_config_path():
    """Путь к config.json не зависит от текущей рабочей директории."""
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "config.json")
    return os.path.join(P.BASE_DIR, "config.json")

CONFIG_PATH = get_config_path()

PARTICLES_DESC = {
    "протон": "Масса: 938.27 МэВ/c²\nЗаряд: +1e\n\nЯдро атома водорода. Основной механизм потерь энергии — ионизация и возбуждение атомов среды (формула Бете-Блоха). Обладает характерным пиком Брэгга в конце пробега. Широко используется в протонной терапии.",
    "альфа": "Масса: 3727.38 МэВ/c²\nЗаряд: +2e\n\nЯдро атома гелия (He²⁺). Обладает высокой линейной передачей энергии (ЛПЭ) и очень коротким пробегом. При внутреннем облучении представляет наибольшую радиационную опасность (коэффициент качества wR=20).",
    "дейтрон": "Масса: 1875.61 МэВ/c²\nЗаряд: +1e\n\nЯдро атома дейтерия (тяжелый водород). Используется в ускорителях для генерации нейтронов (реакции D-D или D-T). В веществе ведет себя аналогично протону, но имеет больший пробег при той же энергии.",
    "электрон": "Масса: 0.511 МэВ/c²\nЗаряд: -1e\n\nЛегкая элементарная частица. При энергиях выше 10 МэВ основным механизмом потерь становится тормозное излучение (bremsstrahlung). Обладает наибольшим страгглингом (разбросом пробега) среди всех частиц."
}

CP_MAT_DESC = {
    "вода": "Вода (H₂O). Основной компонент биологических тканей. Отличный замедлитель. Плотность 1.0 г/см³.",
    "воздух": "Воздух. Смесь газов (N, O, Ar). Очень низкая плотность. Плотность 0.0012 г/см³.",
    "ткань": "Ткань (мышцы). Мягкая биологическая ткань. Плотность 1.06 г/см³.",
    "кость": "Костная ткань. Содержит кальций и фосфор. Плотность 1.92 г/см³.",
    "алюминий": "Алюминий (Al). Легкий металл, конструкционный материал. Плотность 2.70 г/см³.",
    "железо": "Железо (Fe). Конструкционный материал. Плотность 7.87 г/см³.",
    "медь": "Медь (Cu). Хороший проводник и теплоотвод. Плотность 8.96 г/см³.",
    "вольфрам": "Вольфрам (W). Тугоплавкий металл, компактная защита. Плотность 19.3 г/см³.",
    "свинец": "Свинец (Pb). Классическая защита от гамма-излучения. Плотность 11.35 г/см³.",
    "уран": "Уран (U). Тяжелый металл, топливо для реакторов. Плотность 18.95 г/см³.",
    "полиэтилен": "Полиэтилен. Пластик с высоким содержанием водорода. Замедлитель нейтронов. Плотность 0.94 г/см³.",
    "графит": "Графит (C). Классический замедлитель нейтронов (РБМК). Плотность 1.7 г/см³.",
    "бетон": "Бетон. Строительный материал, содержит водород и тяжелые элементы. Плотность 2.3 г/см³.",
    "цирконий": "Циркониевый сплав (Zircaloy). Основа оболочек ТВЭЛов. Плотность 6.56 г/см³.",
    "сталь_304": "Нержавеющая сталь 304. Трубопроводы и корпуса. Плотность 8.0 г/см³.",
    "инконель": "Инконель. Жаропрочный сплав (Ni-Cr-Fe). Плотность 8.4 г/см³.",
    "титан": "Титановый сплав (Ti-6Al-4V). Аэрокосмическая и ядерная техника. Плотность 4.43 г/см³.",
    "бористая_сталь": "Бористая сталь. Для стержней аварийной защиты. Плотность 7.8 г/см³.",
    "кадмий": "Кадмий (Cd). Мощный поглотитель тепловых нейтронов. Плотность 8.65 г/см³.",
    "гадолиний": "Гадолиний (Gd). Выгорающий поглотитель в топливе. Плотность 7.9 г/см³.",
    "висмут": "Висмут (Bi). Нетоксичная альтернатива свинцу. Плотность 9.78 г/см³.",
    "жидкий_натрий": "Жидкий натрий. Теплоноситель для быстрых реакторов. Плотность 0.93 г/см³."
}

NEUTRON_MATS_DESC = {
    "water": "Вода (H₂O). Отличный замедлитель нейтронов благодаря легким ядрам водорода. Плотность 1.0 г/см³.",
    "polyethylene": "Полиэтилен ((C₂H₄)n). Пластик с высоким содержанием водорода, один из лучших материалов для защиты от нейтронов. Плотность 0.94 г/см³.",
    "concrete": "Бетон. Строительный материал, содержит водород и тяжелые элементы. Плотность 2.3 г/см³.",
    "iron": "Железо. Используется в конструкциях и защите. Не сильно замедляет нейтроны, но хорошо рассеивает их. Плотность 7.87 г/см³.",
    "lead": "Свинец. Тяжелый металл, слабо замедляет нейтроны, но хорошо защищает от вторичного гамма-излучения. Плотность 11.35 г/см³.",
    "graphite": "Графит (углерод). Классический замедлитель (реакторы РБМК). Плотность 1.7 г/см³.",
    "b4c": "Карбид бора (B₄C). Мощный поглотитель тепловых нейтронов (реакция B-10(n,α)). Плотность 2.52 г/см³.",
    "uranium": "Уран. Топливо для реакторов. Вызывает деление под действием нейтронов. Плотность 19.0 г/см³.",
    "zircaloy": "Циркониевый сплав (Zircaloy). Основа оболочек ТВЭЛов. Плотность 6.56 г/см³.",
    "heavy_water": "Тяжелая вода (D₂O). Отличный замедлитель, почти не поглощает нейтроны. Плотность 1.11 г/см³.",
    "borated_steel": "Бористая сталь. Используется для стержней аварийной защиты. Плотность 7.8 г/см³.",
    "concrete_magnetite": "Магнетитовый бетон. Тяжелый бетон на основе железной руды. Плотность 4.0 г/см³.",
    "cadmium": "Кадмий. Классический поглотитель тепловых нейтронов. Плотность 8.65 г/см³.",
    "borated_polyethylene": "Борированный полиэтилен. Замедлитель с добавкой бора-10 для поглощения тепловых нейтронов. Плотность 1.0 г/см³.",
    "lih": "Гидрид лития (LiH). Компактный водородсодержащий замедлитель. Плотность 0.78 г/см³.",
    "lif": "Фторид лития (LiF). Смешанный замедлитель/поглотитель, основа расплавленных солей. Плотность 2.64 г/см³.",
    "beo": "Оксид бериллия (BeO). Замедлитель с низким сечением поглощения. Плотность 3.01 г/см³.",
    "uo2": "Диоксид урана (UO₂). Реакторное топливо, 5% обогащение по U-235. Плотность 10.97 г/см³.",
    "wc": "Карбид вольфрама (WC). Тяжелый отражатель и защита. Плотность 15.6 г/см³."
}
os.makedirs(OUT, exist_ok=True)

CUSTOM_ISO_FILE = os.path.join(P.OUT_DIR, "custom_isotopes.json")
if os.path.exists(CUSTOM_ISO_FILE):
    try:
        with open(CUSTOM_ISO_FILE, "r", encoding="utf-8") as f:
            P.ISOTOPES.update(json.load(f))
    except Exception: pass
    
def send_discord_notification(webhook_url, title, message, fields=None):
    if not webhook_url or not webhook_url.startswith("https://discord.com"):
        return
    try:
        embed = {
            "title": f"⚛️ {title}",
            "description": message,
            "color": 3066993, # Зеленый
            "footer": {
                "text": f"Prometheus Core v{APP_VERSION} | Система мониторинга",
                "icon_url": "https://cdn-icons-png.flaticon.com/512/2933/2933245.png"
            },
            "timestamp": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        }
        
        # Если переданы дополнительные поля (таблица)
        if fields:
            embed["fields"] = fields
            
        data = {
            "username": "Prometheus Core",
            "avatar_url": "https://cdn-icons-png.flaticon.com/512/2933/2933245.png",
            "embeds": [embed]
        }
        requests.post(webhook_url, json=data, timeout=5)
    except Exception as e:
        print(f"Ошибка отправки в Discord: {e}")

def fig_to_png_bytes(fig, dpi=150):
    """Рендерит matplotlib-фигуру в PNG-байты для отчётов."""
    try:
        buf = BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
        return buf.getvalue()
    except Exception:
        return b""


def generate_pdf_report(parent, title, params_dict, img_buf, filename="report.pdf",
                        result=None, figures=None, notes=None):
    """Сохраняет расширенный отчёт в PDF, HTML или CSV-архив (.zip).

    Диалог предлагает все три формата; расширение определяет писатель.
    """
    path, selected_filter = QtWidgets.QFileDialog.getSaveFileName(
        parent, "Сохранить отчёт", filename,
        "PDF (*.pdf);;HTML (*.html);;CSV-архив (*.zip)")
    if not path:
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".pdf", ".html", ".htm", ".zip"):
        if "HTML" in (selected_filter or ""):
            path += ".html"
        elif "CSV" in (selected_filter or ""):
            path += ".zip"
        else:
            path += ".pdf"
    try:
        reports.write_report(
            path, title, params=params_dict, result=result, figures=figures,
            img_buf=img_buf, version=APP_VERSION, notes=notes)
        return path
    except Exception as e:
        QtWidgets.QMessageBox.critical(parent, "Ошибка отчёта", f"Не удалось создать отчёт: {e}")
        return None

DB_PATH = os.path.join(P.OUT_DIR, "prometheus.db")
LAST_VERIFICATION_PATH = os.path.join(P.OUT_DIR, "last_verification.json")
SESSION_PATH = os.path.join(P.OUT_DIR, "session.json")

def init_db():
    return journal.init_db(DB_PATH)

def log_calculation(module, params, result, status="success", **meta):
    meta.setdefault("app_version", APP_VERSION)
    entry_id = journal.log_calculation(
        DB_PATH, module, params, result, status=status, **meta)
    return entry_id

# Инициализируем БД при старте программы
init_db()
    
def log(msg): P.plog(msg)

def make_json_serializable(obj):
    if isinstance(obj, np.ndarray): return obj.tolist()
    elif isinstance(obj, (np.float64, np.float32, np.float16)): return float(obj)
    elif isinstance(obj, (np.int64, np.int32, np.int16, np.int8)): return int(obj)
    elif isinstance(obj, dict): return {k: make_json_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, list): return [make_json_serializable(v) for v in obj]
    return obj

def fig_to_base64(fig):
    buf = BytesIO(); fig.savefig(buf, format="png", dpi=120, bbox_inches='tight'); buf.seek(0)
    return base64.b64encode(buf.read()).decode('utf-8')

def make_app_icon():
    pixmap = QtGui.QPixmap(64, 64); pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap); painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setBrush(QtGui.QColor("#2e7d32")); painter.setPen(QtCore.Qt.PenStyle.NoPen); painter.drawEllipse(2, 2, 60, 60)
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush); painter.setPen(QtGui.QPen(QtGui.QColor("white"), 2))
    painter.drawEllipse(12, 28, 40, 8); painter.drawEllipse(28, 12, 8, 40); painter.drawEllipse(18, 18, 28, 28)
    painter.setBrush(QtGui.QColor("white")); painter.setPen(QtCore.Qt.PenStyle.NoPen); painter.drawEllipse(28, 28, 8, 8)
    painter.end()
    return QtGui.QIcon(pixmap)

def launch_3d_view(log_cb, mode="gamma", R=10.0, data=None, geom="Сфера",
                   only_interacted=False):
    try:
        import pyvista as pv
    except ImportError:
        return log_cb("[ОШИБКА] Установите: pip install pyvista")
        
    log_cb(f"[3D] Генерация 3D сцены: {mode} ({geom})...")
    plotter = pv.Plotter()
    plotter.set_background('#111820')
    
    if mode == "gamma":
        tracks = lengths = energies = events = None
        source_radius = 0.0
        layers_info = []
        if isinstance(data, dict):
            tracks = data.get("tracks")
            lengths = data.get("track_lengths")
            energies = data.get("track_energies")
            events = data.get("track_events")
            source_radius = float(data.get("source_radius", 0.0) or 0.0)
            layers_info = data.get("layers") or []
        elif data is not None:
            if len(data) == 3:
                tracks, lengths, energies = data
            else:
                tracks, lengths = data

        # --- Геометрия ---
        if geom == "Плоский слой":
            total_len = R
            if layers_info:
                cur = 0.0
                palette = ['#e6c07b', '#61afef', '#c678dd', '#98c379', '#d19a66']
                for idx, (lname, lthick) in enumerate(layers_info):
                    lthick = float(lthick)
                    end = cur + lthick
                    color = palette[idx % len(palette)]
                    box = pv.Box(bounds=(cur, end, -R, R, -R, R))
                    plotter.add_mesh(box, color=color, opacity=0.10, style='surface')
                    plotter.add_mesh(box, color=color, opacity=0.45, style='wireframe',
                                     line_width=1)
                    if idx > 0:
                        plane = pv.Plane(center=(cur, 0, 0), direction=(1, 0, 0),
                                         i_size=2 * R, j_size=2 * R)
                        plotter.add_mesh(plane, color='#8b949e', opacity=0.30)
                    plotter.add_point_labels(
                        np.array([[cur + lthick / 2.0, R * 0.95, R * 0.95]]),
                        [f"{lname}\n{lthick:g} см"], font_size=11,
                        text_color=color, shape=None, fill_shape=False,
                        show_points=False, always_visible=True
                    )
                    cur = end
                total_len = cur
            else:
                box = pv.Box(bounds=(0, R, -R, R, -R, R))
                plotter.add_mesh(box, color='#555555', opacity=0.25, style='wireframe')
            if source_radius > 0:
                disc = pv.Disc(center=(0, 0, 0), direction=(1, 0, 0),
                               inner=0.0, outer=source_radius)
                plotter.add_mesh(disc, color='red', opacity=0.35)
            plotter.add_mesh(pv.Sphere(radius=max(total_len * 0.02, 0.05),
                                       center=(0, 0, 0)), color='red')
        else:
            plotter.add_mesh(pv.Sphere(radius=R), color='#555555', opacity=0.22,
                             style='wireframe')
            if source_radius > 0:
                plotter.add_mesh(pv.Sphere(radius=source_radius), color='red',
                                 opacity=0.18)
            plotter.add_mesh(pv.Sphere(radius=max(R * 0.03, 0.05), center=(0, 0, 0)),
                             color='red')

        # --- Треки ---
        if tracks is not None:
            track_items = []
            e_min, e_max = float("inf"), float("-inf")
            for i in range(len(tracks)):
                length = int(lengths[i])
                if length < 2:
                    continue
                ev_slice = None
                if events is not None and i < len(events):
                    cand_ev = np.asarray(events[i, :length], dtype=int)
                    if len(cand_ev) == length:
                        ev_slice = cand_ev
                if only_interacted:
                    if ev_slice is None or not np.any((ev_slice == 1) | (ev_slice == 2) | (ev_slice == 3)):
                        continue
                points = np.asarray(tracks[i, :length], dtype=float)
                e_slice = None
                if energies is not None and i < len(energies):
                    cand = np.asarray(energies[i, :length], dtype=float)
                    if len(cand) == length:
                        e_slice = cand
                        e_min = min(e_min, float(np.min(cand)))
                        e_max = max(e_max, float(np.max(cand)))
                track_items.append((points, e_slice, ev_slice))

            if only_interacted and not track_items:
                log_cb("[3D] Среди первых 50 историй нет взаимодействовавших фотонов — "
                       "увеличьте число историй или отключите фильтр.")

            has_energy = False
            clim = None
            if track_items and np.isfinite(e_min) and np.isfinite(e_max):
                if e_max <= e_min:
                    pad = max(abs(e_min) * 0.02, 1e-6)
                    clim = (e_min - pad, e_max + pad)
                else:
                    clim = (e_min, e_max)

            for points, e_slice, ev_slice in track_items:
                if e_slice is not None:
                    line = pv.lines_from_points(points)
                    if len(e_slice) == line.n_points:
                        line["Energy"] = e_slice
                        plotter.add_mesh(line, scalars="Energy", cmap="plasma",
                                         line_width=3, clim=clim, show_scalar_bar=False)
                        has_energy = True
                        continue
                plotter.add_lines(points, color='#f5d547', width=2)

            # --- Точки взаимодействий ---
            photo_pts, compton_pts, pair_pts, exit_pts = [], [], [], []
            for points, _e, ev_slice in track_items:
                if ev_slice is None:
                    continue
                for j in range(len(points)):
                    code = int(ev_slice[j])
                    if code == 1:
                        photo_pts.append(points[j])
                    elif code == 2:
                        compton_pts.append(points[j])
                    elif code == 3:
                        pair_pts.append(points[j])
                    elif code == 4:
                        exit_pts.append(points[j])
            if photo_pts:
                plotter.add_mesh(pv.PolyData(np.asarray(photo_pts)), color='#ff5252',
                                 point_size=10, render_points_as_spheres=True,
                                 label=f'Фотоэффект ({len(photo_pts)})')
            if compton_pts:
                plotter.add_mesh(pv.PolyData(np.asarray(compton_pts)), color='#ffb74d',
                                 point_size=8, render_points_as_spheres=True,
                                 label=f'Комптон ({len(compton_pts)})')
            if pair_pts:
                plotter.add_mesh(pv.PolyData(np.asarray(pair_pts)), color='#e040fb',
                                 point_size=10, render_points_as_spheres=True,
                                 label=f'Рождение пары ({len(pair_pts)})')
            if exit_pts:
                plotter.add_mesh(pv.PolyData(np.asarray(exit_pts)), color='#4fc3f7',
                                 point_size=5, render_points_as_spheres=True,
                                 label=f'Вылет ({len(exit_pts)})')

            if has_energy:
                plotter.add_scalar_bar(title="Энергия фотона (МэВ)",
                                       title_font_size=14, label_font_size=12,
                                       color='white')
            if photo_pts or compton_pts or pair_pts or exit_pts:
                try:
                    plotter.add_legend(bcolor='#161b22', border=True,
                                       size=(0.23, 0.18))
                except Exception:
                    pass
            if not track_items and not only_interacted:
                log_cb("[3D] Нет треков для отображения (недостаточно историй).")
        else:
            # Если данных нет (расчет не проводился)
            for _ in range(200):
                theta, phi = np.random.uniform(0, np.pi), np.random.uniform(0, 2*np.pi)
                end = [R * np.sin(theta) * np.cos(phi), R * np.sin(theta) * np.sin(phi), R * np.cos(theta)]
                plotter.add_lines(np.array([[0,0,0], end]), color='yellow', width=1)

        # --- Экспорт PNG / HTML ---
        stamp = time.strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(P.OUT_DIR, f"gamma3d_{stamp}.png")
        html_path = os.path.join(P.OUT_DIR, f"gamma3d_{stamp}.html")

        def _save_png():
            try:
                plotter.screenshot(png_path)
                log_cb(f"[3D] PNG сохранён: {png_path}")
            except Exception as exc:
                log_cb(f"[3D] Ошибка сохранения PNG: {exc}")

        def _save_html():
            try:
                plotter.export_html(html_path)
                log_cb(f"[3D] HTML сохранён: {html_path}")
            except Exception as exc:
                log_cb(f"[3D] Ошибка сохранения HTML: {exc}")

        try:
            plotter.add_key_event("s", _save_png)
            plotter.add_key_event("h", _save_html)
        except Exception:
            pass
        log_cb("[3D] Экспорт: клавиша S — PNG, H — HTML, R — сброс камеры.")
        plotter.show(title=f"3D Треки фотонов ({geom}): R={R} см")
            
    elif mode == "charged":
        if data is not None and len(data[0]) > 1:
            dep, de = data; max_depth = np.max(dep)
            plotter.add_mesh(pv.Cylinder(center=(0, 0, max_depth/2), direction=(0,0,1), radius=1.5, height=max_depth), color='crimson', opacity=0.5)
            plotter.add_mesh(pv.Sphere(radius=3, center=(0,0,max_depth)), color='yellow')
        plotter.show(title="3D Модель Брэгговского пика")
        
    elif mode == "neutron":
        grid = pv.ImageData()
        grid.dimensions = (50, 50, 50)
        grid.spacing = (2 * R / 50, 2 * R / 50, 2 * R / 50)
        grid.origin = (-R, -R, -R)
        points = grid.points
        x, y, z = points[:, 0], points[:, 1], points[:, 2]
        dist = np.sqrt(x**2 + y**2 + z**2)
        flux = np.exp(-(dist**2) / (2 * (R/3)**2)) * 1e6 
        grid.point_data["flux"] = flux
        plotter.add_volume(grid, cmap="plasma", opacity="sigmoid", show_scalar_bar=True, scalar_bar_args={'title': 'Поток нейтронов', 'color': 'white', 'title_font_size': 15})
        plotter.add_mesh(pv.Sphere(radius=R*0.05, center=(0,0,0)), color='red')
        plotter.show(title=f"3D Облако тепловых нейтронов (R={R} см)")

# ==========================================
# ВКЛАДКА: ГЕНЕРАТОР ИЗОТОПОВ
# ==========================================
class GeneratorTab(QtWidgets.QWidget):
    def __init__(s, console, gtab):
        super().__init__(); s.console = console; s.gtab = gtab; s.current_lines = []
        layout = QtWidgets.QVBoxLayout(s); fl = QtWidgets.QFormLayout()
        s.sp_name = QtWidgets.QLineEdit("My-Iso")
        s.sp_E = QtWidgets.QDoubleSpinBox(); s.sp_E.setRange(0.001, 20); s.sp_E.setValue(1.0); s.sp_E.setDecimals(4)
        s.sp_yield = QtWidgets.QDoubleSpinBox(); s.sp_yield.setRange(0.001, 100); s.sp_yield.setValue(100.0)
        s.tbl_lines = QtWidgets.QTableWidget(0, 2); s.tbl_lines.setHorizontalHeaderLabels(["Энергия (МэВ)", "Выход (%)"])
        s.tbl_lines.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch); s.tbl_lines.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        btn_add = QtWidgets.QPushButton("➕ Добавить"); btn_add.clicked.connect(s.add_line)
        btn_save = QtWidgets.QPushButton("💾 Сохранить"); btn_save.setStyleSheet("background:#2e7d32;color:white;font-weight:bold;padding:6px;"); btn_save.clicked.connect(s.save_isotope)
        fl.addRow("Название:", s.sp_name); fl.addRow("Энергия:", s.sp_E); fl.addRow("Выход (%):", s.sp_yield); fl.addRow(btn_add)
        layout.addLayout(fl); layout.addWidget(s.tbl_lines); layout.addWidget(btn_save)
    def add_line(s):
        E, Y = s.sp_E.value(), s.sp_yield.value() / 100.0
        s.current_lines.append([E, Y]); row = s.tbl_lines.rowCount(); s.tbl_lines.insertRow(row)
        s.tbl_lines.setItem(row, 0, QtWidgets.QTableWidgetItem(f"{E:.4f}")); s.tbl_lines.setItem(row, 1, QtWidgets.QTableWidgetItem(f"{Y*100:.1f}"))
    def save_isotope(s):
        name = s.sp_name.text().strip()
        if not name or not s.current_lines: return s.console("[ГЕНЕРАТОР] Ошибка: нет данных!")
        data = {}
        if os.path.exists(CUSTOM_ISO_FILE):
            with open(CUSTOM_ISO_FILE, "r", encoding="utf-8") as f:
                try: data = json.load(f)
                except: pass
        data[name] = {"lines": s.current_lines, "half_life_s": 1e10}
        with open(CUSTOM_ISO_FILE, "w", encoding="utf-8") as f: json.dump(data, f, indent=2)
        P.ISOTOPES[name] = data[name]; s.console(f"[ГЕНЕРАТОР] {name} создан!"); s.current_lines = []; s.tbl_lines.setRowCount(0)

# ==========================================
# ВКЛАДКА: ПЕСОЧНИЦА
# ==========================================

class StatsTab(QtWidgets.QWidget):
    def __init__(s, console):
        super().__init__(); s.console = console
        layout = QtWidgets.QVBoxLayout(s)
        
        # --- Панель управления ---
        btn_layout = QtWidgets.QHBoxLayout()
        s.btn_refresh = QtWidgets.QPushButton("🔄 Обновить")
        s.btn_refresh.clicked.connect(s.refresh_stats)
        s.btn_export_csv = QtWidgets.QPushButton("📄 Экспорт в CSV")
        s.btn_export_csv.clicked.connect(s.export_csv)
        s.btn_export_json = QtWidgets.QPushButton("💾 Экспорт в JSON")
        s.btn_export_json.clicked.connect(s.export_json)
        s.btn_clear = QtWidgets.QPushButton("🗑 Очистить историю")
        s.btn_clear.setStyleSheet("color: #ef5350;")
        s.btn_clear.clicked.connect(s.clear_history)
        
        btn_layout.addWidget(s.btn_refresh)
        btn_layout.addWidget(s.btn_export_csv)
        btn_layout.addWidget(s.btn_export_json)
        btn_layout.addStretch()
        btn_layout.addWidget(s.btn_clear)
        layout.addLayout(btn_layout)
        
        # --- Сводные метрики ---
        metrics_layout = QtWidgets.QHBoxLayout()
        s.lbl_total = QtWidgets.QLabel("Всего расчётов: 0")
        s.lbl_gamma = QtWidgets.QLabel("Гамма: 0")
        s.lbl_charged = QtWidgets.QLabel("Заряженные: 0")
        s.lbl_neutron = QtWidgets.QLabel("Нейтроны: 0")
        s.lbl_avg_time = QtWidgets.QLabel("Среднее время: 0 сек")
        
        for lbl in [s.lbl_total, s.lbl_gamma, s.lbl_charged, s.lbl_neutron, s.lbl_avg_time]:
            lbl.setStyleSheet("font-weight: bold; font-size: 13px; padding: 8px; background: #2b2b2b; border-radius: 4px;")
            metrics_layout.addWidget(lbl)
        layout.addLayout(metrics_layout)
        
        # --- График + Таблица ---
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        
        # График распределения
        s.fig = Figure(figsize=(5, 4), tight_layout=True)
        s.fig.patch.set_facecolor('#2b2b2b')
        s.canvas = FigureCanvas(s.fig)
        splitter.addWidget(s.canvas)
        
        # Таблица последних расчётов
        s.table = QtWidgets.QTableWidget()
        s.table.setColumnCount(6)
        s.table.setHorizontalHeaderLabels(["Время", "Модуль", "Параметры", "Результат", "Время (сек)", "Статус"])
        s.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.table.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4;")
        splitter.addWidget(s.table)
        splitter.setSizes([400, 700])
        
        layout.addWidget(splitter)
        
        # Загружаем данные при старте
        s.refresh_stats()
        
    def load_history(s):
        try:
            return journal.search_entries(DB_PATH, limit=50, order_desc=True)
        except Exception:
            return []
    
    def refresh_stats(s):
        history = s.load_history()
        
        # Сводные метрики
        total = len(history)
        gamma = sum(1 for h in history if h.get("module") == "Гамма")
        charged = sum(1 for h in history if h.get("module") == "Заряженные")
        neutron = sum(1 for h in history if h.get("module") == "Нейтроны")
        
        times = [h.get("result", {}).get("time", 0) or h.get("elapsed", 0)
                 for h in history if (h.get("result", {}).get("time") or h.get("elapsed"))]
        avg_time = sum(times) / len(times) if times else 0
        
        s.lbl_total.setText(f"Всего расчётов: {total}")
        s.lbl_gamma.setText(f"Гамма: {gamma}")
        s.lbl_charged.setText(f"Заряженные: {charged}")
        s.lbl_neutron.setText(f"Нейтроны: {neutron}")
        s.lbl_avg_time.setText(f"Среднее время: {avg_time:.2f} сек")
        
        # Таблица (последние 50, в обратном порядке)
        recent = history[-50:][::-1]
        s.table.setRowCount(len(recent))
        for i, h in enumerate(recent):
            s.table.setItem(i, 0, QtWidgets.QTableWidgetItem(h.get("timestamp", "")))
            s.table.setItem(i, 1, QtWidgets.QTableWidgetItem(h.get("module", "")))
            
            # Компактно параметры
            params_str = ", ".join(f"{k}={v}" for k, v in h.get("params", {}).items())[:60]
            s.table.setItem(i, 2, QtWidgets.QTableWidgetItem(params_str))
            
            # Результат
            result = h.get("result", {})
            res_str = journal.summarize_entry(h)[:60]
            s.table.setItem(i, 3, QtWidgets.QTableWidgetItem(res_str))
            elapsed_val = result.get("time", result.get("elapsed", h.get("elapsed", 0))) or 0
            s.table.setItem(i, 4, QtWidgets.QTableWidgetItem(f"{elapsed_val:.2f}"))
            
            status_item = QtWidgets.QTableWidgetItem(h.get("status", "success"))
            if h.get("status") == "error":
                status_item.setForeground(QtGui.QColor("#ef5350"))
            else:
                status_item.setForeground(QtGui.QColor("#66bb6a"))
            s.table.setItem(i, 5, status_item)
        
        # График
        s.fig.clear()
        ax = s.fig.add_subplot(111)
        ax.set_facecolor('#1e1e1e')
        
        if total > 0:
            labels = ["Гамма", "Заряженные", "Нейтроны"]
            values = [gamma, charged, neutron]
            colors = ["#4CAF50", "#2196F3", "#9C27B0"]
            # Убираем нулевые значения для чистоты
            filtered = [(l, v, c) for l, v, c in zip(labels, values, colors) if v > 0]
            if filtered:
                ax.pie([f[1] for f in filtered], labels=[f[0] for f in filtered], 
                       colors=[f[2] for f in filtered], autopct='%1.0f%%',
                       textprops={'color': 'white', 'fontsize': 10})
        else:
            ax.text(0.5, 0.5, "Нет данных", ha='center', va='center', 
                   color='white', fontsize=14, transform=ax.transAxes)
            ax.axis('off')
        
        s.fig.patch.set_facecolor('#1e1e1e')
        s.canvas.draw()
    
    def export_csv(s):
        history = s.load_history()
        if not history: return s.console("[СТАТИСТИКА] История пуста.")
        
        path, _ = QtWidgets.QFileDialog.getSaveFileName(s, "Экспорт CSV", "history.csv", "CSV (*.csv)")
        if not path: return
        
        import csv
        try:
            # encoding="utf-8-sig" нужен, чтобы Excel правильно читал кириллицу
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                # Используем ; как разделитель для русской локали
                writer = csv.writer(f, delimiter=";") 
                writer.writerow(["Время", "Модуль", "Параметры", "Результат", "Время (сек)", "Статус"])
                
                for h in history:
                    # Меняем точку с запятой внутри параметров на запятую, чтобы не ломать CSV
                    params = ", ".join(f"{k}={v}" for k, v in h.get("params", {}).items())
                    result = h.get("result", {})
                    
                    writer.writerow([
                        h.get("timestamp", "").replace(" ", " в "),
                        h.get("module", ""),
                        params,
                        result.get("summary", ""),
                        result.get("time", 0),
                        h.get("status", "")
                    ])
            s.console(f"[СТАТИСТИКА] Экспорт в CSV: {path}")
        except Exception as e:
            s.console(f"[СТАТИСТИКА] Ошибка экспорта: {e}")
    
    def export_json(s):
        history = s.load_history()
        if not history: return s.console("[СТАТИСТИКА] История пуста.")
        
        path, _ = QtWidgets.QFileDialog.getSaveFileName(s, "Экспорт JSON", "history.json", "JSON (*.json)")
        if not path: return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(history, f, indent=2, ensure_ascii=False)
            s.console(f"[СТАТИСТИКА] Экспорт в JSON: {path}")
        except Exception as e:
            s.console(f"[СТАТИСТИКА] Ошибка экспорта: {e}")
    
    def clear_history(s):
        reply = QtWidgets.QMessageBox.question(s, "Очистка", 
            "Вы уверены, что хотите удалить всю историю расчётов?",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
        if reply == QtWidgets.QMessageBox.StandardButton.Yes:
            journal.clear_history(DB_PATH)
            s.refresh_stats()
            s.console("[СТАТИСТИКА] История в базе данных очищена.")
class JournalCompareDialog(QtWidgets.QDialog):
    """Side-by-side сравнение двух записей журнала расчётов."""

    def __init__(s, cmp_data, parent=None):
        super().__init__(parent)
        s.cmp_data = cmp_data
        s.setWindowTitle("Сравнение расчётов — Prometheus Core")
        s.resize(920, 640)
        root = QtWidgets.QVBoxLayout(s)
        entries = cmp_data.get("entries", [])
        if len(entries) < 2:
            root.addWidget(QtWidgets.QLabel("Выберите две записи для сравнения."))
            btn = QtWidgets.QPushButton("Закрыть")
            btn.clicked.connect(s.accept)
            root.addWidget(btn, 0, QtCore.Qt.AlignmentFlag.AlignRight)
            return
        a, b = entries[0], entries[1]
        title = QtWidgets.QLabel(
            f"<b>#{a['id']}</b> {a['module']} ({a['timestamp']}) &nbsp;⇄&nbsp; "
            f"<b>#{b['id']}</b> {b['module']} ({b['timestamp']})")
        title.setWordWrap(True)
        root.addWidget(title)
        s.table = QtWidgets.QTableWidget()
        s.table.setColumnCount(3)
        s.table.setHorizontalHeaderLabels([
            "Показатель",
            f"#{a['id']} · {a['module']} · seed={a.get('seed')}",
            f"#{b['id']} · {b['module']} · seed={b.get('seed')}",
        ])
        s.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        s.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        rows = []
        rows.append(("— ПАРАМЕТРЫ —", "", ""))
        for key, vals in cmp_data.get("params", []):
            rows.append((key, vals[0] if len(vals) > 0 else "", vals[1] if len(vals) > 1 else ""))
        rows.append(("— РЕЗУЛЬТАТЫ —", "", ""))
        for key, vals in cmp_data.get("results", []):
            rows.append((key, vals[0] if len(vals) > 0 else "", vals[1] if len(vals) > 1 else ""))
        s.table.setRowCount(len(rows))
        for i, (k, va, vb) in enumerate(rows):
            s.table.setItem(i, 0, QtWidgets.QTableWidgetItem(str(k)))
            s.table.setItem(i, 1, QtWidgets.QTableWidgetItem(str(va)))
            s.table.setItem(i, 2, QtWidgets.QTableWidgetItem(str(vb)))
            if str(k).startswith("—"):
                f = s.table.item(i, 0).font(); f.setBold(True)
                for j in range(3):
                    s.table.item(i, j).setFont(f)
                    s.table.item(i, j).setBackground(QtGui.QColor("#161b22"))
        root.addWidget(s.table, 1)
        btns = QtWidgets.QHBoxLayout()
        btn_copy = QtWidgets.QPushButton("📋 Копировать текст")
        btn_copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(
            journal.format_compare_text(cmp_data)))
        btn_close = QtWidgets.QPushButton("Закрыть")
        btn_close.clicked.connect(s.accept)
        btns.addWidget(btn_copy)
        btns.addStretch(1)
        btns.addWidget(btn_close)
        root.addLayout(btns)


class JournalDialog(QtWidgets.QDialog):
    """Журнал расчётов: поиск, фильтр, повторный запуск, side-by-side сравнение."""

    def __init__(s, parent=None, main_win=None):
        super().__init__(parent or main_win)
        s.main = main_win
        s.entries = []
        s.setWindowTitle("Журнал расчётов — Prometheus Core")
        s.resize(1120, 720)
        s.setMinimumSize(860, 540)
        root = QtWidgets.QVBoxLayout(s)
        title = QtWidgets.QLabel("🗂 Журнал расчётов (SQLite)")
        title.setStyleSheet("font-size:18px; font-weight:700; color:#e6edf3;")
        root.addWidget(title)
        hint = QtWidgets.QLabel(
            "Поиск по параметрам и результатам, фильтр по модулю/статусу, "
            "повторный запуск и сравнение двух записей side-by-side.")
        hint.setStyleSheet("color:#8b949e;")
        hint.setWordWrap(True)
        root.addWidget(hint)

        filt = QtWidgets.QHBoxLayout()
        s.ed_search = QtWidgets.QLineEdit()
        s.ed_search.setPlaceholderText("🔍 Поиск: материал, изотоп, seed, доза...")
        s.ed_search.textChanged.connect(s.refresh)
        s.table_selection_style = (
            "QTableWidget::item:selected { background:#1f6feb55; color:#e6edf3; }"
            "QListWidget::item:selected { background:#1f6feb55; color:#e6edf3; }"
        )
        s.setStyleSheet(s.table_selection_style)
        s.cb_module = QtWidgets.QComboBox()
        s.cb_module.addItems(["Все модули", "Гамма", "Заряженные", "Нейтроны", "Sweep"])
        s.cb_module.currentIndexChanged.connect(s.refresh)
        s.cb_status = QtWidgets.QComboBox()
        s.cb_status.addItems(["Все статусы", "success", "error"])
        s.cb_status.currentIndexChanged.connect(s.refresh)
        btn_refresh = QtWidgets.QPushButton("🔄 Обновить")
        btn_refresh.clicked.connect(s.refresh)
        filt.addWidget(s.ed_search, 1)
        filt.addWidget(QtWidgets.QLabel("Модуль:"))
        filt.addWidget(s.cb_module)
        filt.addWidget(QtWidgets.QLabel("Статус:"))
        filt.addWidget(s.cb_status)
        filt.addWidget(btn_refresh)
        root.addLayout(filt)

        s.table = QtWidgets.QTableWidget()
        s.table.setColumnCount(9)
        s.table.setHorizontalHeaderLabels([
            "ID", "Дата", "Модуль", "Seed", "N", "Время, с", "Статус",
            "Результат", "Параметры"])
        hh = s.table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        for col in (3, 4, 5, 6):
            hh.setSectionResizeMode(col, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(7, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(8, QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        s.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        s.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        s.table.setAlternatingRowColors(True)
        s.table.itemSelectionChanged.connect(s._on_selection)
        s.table.itemDoubleClicked.connect(lambda *_: s.compare_selected())
        root.addWidget(s.table, 1)

        s.details = QtWidgets.QTextBrowser()
        s.details.setMaximumHeight(125)
        s.details.setStyleSheet(
            "QTextBrowser { background:#0d1117; border:1px solid #30363d; "
            "border-radius:6px; padding:6px; font-family:Consolas; font-size:12px; }")
        root.addWidget(s.details)

        btns = QtWidgets.QHBoxLayout()
        s.btn_rerun = QtWidgets.QPushButton("▶ Повторить расчёт")
        s.btn_rerun.setToolTip("Подставить параметры выбранной записи в соответствующую вкладку и запустить расчёт")
        s.btn_rerun.clicked.connect(s.rerun_selected)
        s.btn_compare = QtWidgets.QPushButton("⇄ Сравнить выбранные (2)")
        s.btn_compare.clicked.connect(s.compare_selected)
        s.btn_delete = QtWidgets.QPushButton("🗑 Удалить выбранные")
        s.btn_delete.clicked.connect(s.delete_selected)
        s.btn_json = QtWidgets.QPushButton("💾 Экспорт JSON")
        s.btn_json.clicked.connect(s.export_json)
        s.btn_csv = QtWidgets.QPushButton("📄 Экспорт CSV")
        s.btn_csv.clicked.connect(s.export_csv)
        btn_close = QtWidgets.QPushButton("Закрыть")
        btn_close.clicked.connect(s.accept)
        for b in (s.btn_rerun, s.btn_compare, s.btn_delete, s.btn_json, s.btn_csv):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(btn_close)
        root.addLayout(btns)
        s.refresh()

    def _filters(s):
        mod = s.cb_module.currentText()
        st = s.cb_status.currentText()
        return (
            "" if mod == "Все модули" else mod,
            "" if st == "Все статусы" else st,
        )

    def refresh(s, *_):
        mod, st = s._filters()
        try:
            s.entries = journal.search_entries(
                DB_PATH, query=s.ed_search.text(), module=mod, status=st, limit=500)
        except Exception as exc:
            s.entries = []
            s.details.setText(f"Ошибка чтения журнала: {exc}")
        s.table.setRowCount(len(s.entries))
        for i, e in enumerate(s.entries):
            vals = [
                e.get("id", ""), e.get("timestamp", ""), e.get("module", ""),
                "" if e.get("seed") is None else e.get("seed"),
                "" if e.get("n_hist") is None else e.get("n_hist"),
                "" if e.get("elapsed") is None else f"{float(e['elapsed']):.3f}",
                e.get("status", ""),
                journal.summarize_entry(e),
                journal.params_summary(e),
            ]
            for j, v in enumerate(vals):
                item = QtWidgets.QTableWidgetItem(str(v))
                if j == 0:
                    item.setData(QtCore.Qt.ItemDataRole.UserRole, e)
                if j == 6:
                    item.setForeground(QtGui.QColor("#f85149" if v == "error" else "#3fb950"))
                s.table.setItem(i, j, item)
        s._on_selection()

    def _selected_entries(s):
        rows = sorted({idx.row() for idx in s.table.selectionModel().selectedRows()})
        out = []
        for r in rows:
            item = s.table.item(r, 0)
            if item is not None:
                e = item.data(QtCore.Qt.ItemDataRole.UserRole)
                if e:
                    out.append(e)
        return out

    def _on_selection(s):
        sel = s._selected_entries()
        s.btn_rerun.setEnabled(len(sel) == 1)
        s.btn_compare.setEnabled(len(sel) >= 2)
        s.btn_delete.setEnabled(bool(sel))
        if not sel:
            s.details.setHtml("<i style='color:#8b949e;'>Выберите запись для просмотра деталей.</i>")
        elif len(sel) == 1:
            e = sel[0]
            s.details.setPlainText(json.dumps({
                "id": e.get("id"), "timestamp": e.get("timestamp"),
                "module": e.get("module"), "status": e.get("status"),
                "seed": e.get("seed"), "n_hist": e.get("n_hist"),
                "params": e.get("params"), "result": e.get("result"),
            }, ensure_ascii=False, indent=2, default=str))
        else:
            s.details.setPlainText(f"Выбрано записей: {len(sel)}. "
                                   "Нажмите «Сравнить выбранные (2)» для side-by-side просмотра.")

    def compare_selected(s):
        sel = s._selected_entries()
        if len(sel) < 2:
            return
        ids = [e["id"] for e in sel[:2]]
        cmp_data = journal.compare_entries(DB_PATH, ids)
        JournalCompareDialog(cmp_data, s).exec()

    def rerun_selected(s):
        sel = s._selected_entries()
        if len(sel) != 1:
            return
        entry = sel[0]
        main_win = s.main
        s.accept()
        if main_win is not None:
            QtCore.QTimer.singleShot(0, lambda e=entry: main_win.rerun_from_journal(e))
        else:
            QtWidgets.QMessageBox.information(
                s, "Повторный запуск", "Главное окно недоступно для повторного запуска.")

    def delete_selected(s):
        sel = s._selected_entries()
        if not sel:
            return
        reply = QtWidgets.QMessageBox.question(
            s, "Удалить записи", f"Удалить выбранные записи ({len(sel)})?",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
        if reply != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        journal.delete_entries(DB_PATH, [e["id"] for e in sel])
        s.refresh()

    def export_json(s):
        if not s.entries:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Экспорт журнала", "journal.json", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(s.entries, f, ensure_ascii=False, indent=2, default=str)
            s.details.setPlainText(f"Экспортировано записей: {len(s.entries)} → {path}")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(s, "Ошибка экспорта", str(exc))

    def export_csv(s):
        if not s.entries:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Экспорт журнала", "journal.csv", "CSV (*.csv)")
        if not path:
            return
        import csv
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["ID", "Дата", "Модуль", "Seed", "N", "Время, с", "Статус",
                            "Результат", "Параметры", "params_json", "result_json"])
                for e in s.entries:
                    w.writerow([
                        e.get("id"), e.get("timestamp"), e.get("module"),
                        e.get("seed"), e.get("n_hist"), e.get("elapsed"),
                        e.get("status"), journal.summarize_entry(e),
                        journal.params_summary(e),
                        json.dumps(e.get("params", {}), ensure_ascii=False, default=str),
                        json.dumps(e.get("result", {}), ensure_ascii=False, default=str),
                    ])
            s.details.setPlainText(f"Экспортировано записей: {len(s.entries)} → {path}")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(s, "Ошибка экспорта", str(exc))


class SandboxTab(QtWidgets.QWidget):
    def __init__(s, console):
        super().__init__(); s.console = console
        layout = QtWidgets.QHBoxLayout(s); left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel("<h3>Твои изотопы</h3>"))
        s.list_iso = QtWidgets.QListWidget(); s.list_iso.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; font-family: Consolas;")
        left.addWidget(s.list_iso)
        btn_refresh = QtWidgets.QPushButton("🔄 Обновить"); btn_refresh.clicked.connect(s.refresh_list); left.addWidget(btn_refresh)
        left.addSpacing(20)
        btn_3d = QtWidgets.QPushButton("🚀 3D-сцена (PyVista)"); btn_3d.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 6px;")
        btn_3d.clicked.connect(lambda: launch_3d_view(s.console, mode="gamma", R=10.0)); left.addWidget(btn_3d)
        layout.addLayout(left, 1); s.refresh_list()
    def refresh_list(s):
        s.list_iso.clear()
        if os.path.exists(CUSTOM_ISO_FILE):
            try:
                with open(CUSTOM_ISO_FILE, "r", encoding="utf-8") as f:
                    for name in json.load(f).keys(): s.list_iso.addItem(f"✅ {name}")
            except Exception: pass
        if s.list_iso.count() == 0: s.list_iso.addItem("(Нет изотопов)")
class IdeTab(QtWidgets.QWidget):
    def __init__(s, console):
        super().__init__(); s.console = console
        layout = QtWidgets.QVBoxLayout(s)
        
        # Панель кнопок
        btn_layout = QtWidgets.QHBoxLayout()
        s.btn_open = QtWidgets.QPushButton("📂 Открыть файл")
        s.btn_open.clicked.connect(s.open_file)
        s.btn_run = QtWidgets.QPushButton("▶ Запустить скрипт")
        s.btn_run.setStyleSheet("background:#2e7d32;color:white;font-weight:bold;")
        s.btn_run.clicked.connect(s.run_script)
        s.btn_clear = QtWidgets.QPushButton("🗑 Очистить")
        s.btn_clear.clicked.connect(lambda: s.editor.clear())
        
        btn_layout.addWidget(s.btn_open); btn_layout.addWidget(s.btn_run); btn_layout.addWidget(s.btn_clear)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        # Редактор кода
        s.editor = QtWidgets.QPlainTextEdit()
        s.editor.setStyleSheet("""
            background-color: #1e1e1e; 
            color: #d4d4d4; 
            font-family: Consolas, monospace; 
            font-size: 14px; 
            border: 1px solid #333;
        """)
        s.editor.setPlaceholderText("Введите код на Python здесь...")
        layout.addWidget(s.editor)
        
        # Консоль вывода
        s.out_console = QtWidgets.QPlainTextEdit()
        s.out_console.setReadOnly(True)
        s.out_console.setMaximumHeight(150)
        s.out_console.setStyleSheet("background-color: #000000; color: #66bb6a; font-family: Consolas;")
        layout.addWidget(QtWidgets.QLabel("ВЫВОД СКРИПТА:"))
        layout.addWidget(s.out_console)

    def open_file(s):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(s, "Открыть Python-скрипт", "", "Python (*.py);;Все файлы (*.*)")
        if path:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    s.editor.setPlainText(f.read())
                s.console(f"[IDE] Открыт файл: {path}")
            except Exception as e:
                s.console(f"[IDE] Ошибка чтения: {e}")

    def run_script(s):
        code = s.editor.toPlainText()
        if not code.strip():
            return s.out_console.setPlainText("Нет кода для запуска.")
            
        s.out_console.clear()
        s.out_console.appendPlainText("Запуск...\n")
        
        import tempfile, subprocess, sys, os
        import physics as P 
        
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".py", mode="w", encoding="utf-8") as tmp:
                tmp.write(code)
                tmp_path = tmp.name
                
            base_dir = getattr(P, 'BASE_DIR', os.getcwd())
            
            env = os.environ.copy()
            env["PYTHONPATH"] = base_dir + os.pathsep + env.get("PYTHONPATH", "")
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"
            
            # Обратите внимание: мы убрали text=True. Теперь result.stdout — это байты.
            result = subprocess.run(
                [sys.executable, "-u", tmp_path], 
                capture_output=True, 
                timeout=20, 
                cwd=base_dir, 
                env=env
            )
            
            # Декодируем байты вручную, принудительно используя UTF-8
            stdout_text = result.stdout.decode("utf-8", errors="replace") if result.stdout else ""
            stderr_text = result.stderr.decode("utf-8", errors="replace") if result.stderr else ""
            
            if stdout_text:
                s.out_console.appendPlainText(stdout_text)
            if stderr_text:
                s.out_console.appendPlainText(f"\n--- STDERR ---\n{stderr_text}")
                
            s.out_console.appendPlainText(f"\n[Процесс завершен с кодом {result.returncode}]")
            s.console("[IDE] Скрипт выполнен.")
            
        except subprocess.TimeoutExpired:
            s.out_console.appendPlainText("ОШИБКА: Превышено время выполнения (20 сек).")
        except Exception as e:
            s.out_console.appendPlainText(f"ОШИБКА ЗАПУСКА: {e}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try: os.remove(tmp_path)
                except: pass

# ==========================================
# ВКЛАДКА: CLI
# ==========================================
class CliTab(QtWidgets.QWidget):
    def __init__(s, console):
        super().__init__(); s.console = console
        layout = QtWidgets.QVBoxLayout(s)
        layout.addWidget(QtWidgets.QLabel("<h2>Визуальный конструктор команд</h2>"))
        cmd_layout = QtWidgets.QHBoxLayout(); cmd_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft)
        lbl_style = "font-family: Consolas; font-size: 16px; color: #d4d4d4;"
        btn_style = "background-color: #1e1e1e; color: #4CAF50; border: 1px solid #4CAF50; padding: 4px 8px; border-radius: 4px; font-family: Consolas; font-weight: bold; font-size: 16px;"
        
        lbl1 = QtWidgets.QLabel("python app.py --cli --mat "); lbl1.setStyleSheet(lbl_style); cmd_layout.addWidget(lbl1)
        s.btn_mat = QtWidgets.QPushButton("lead"); s.btn_mat.setStyleSheet(btn_style); s.btn_mat.clicked.connect(s.select_mat); cmd_layout.addWidget(s.btn_mat)
        lbl2 = QtWidgets.QLabel(" --iso "); lbl2.setStyleSheet(lbl_style); cmd_layout.addWidget(lbl2)
        s.btn_iso = QtWidgets.QPushButton("Co-60"); s.btn_iso.setStyleSheet(btn_style); s.btn_iso.clicked.connect(s.select_iso); cmd_layout.addWidget(s.btn_iso)
        lbl3 = QtWidgets.QLabel(" --n "); lbl3.setStyleSheet(lbl_style); cmd_layout.addWidget(lbl3)
        s.btn_n = QtWidgets.QPushButton("1000000"); s.btn_n.setStyleSheet(btn_style); s.btn_n.clicked.connect(s.select_n); cmd_layout.addWidget(s.btn_n)
        lbl4 = QtWidgets.QLabel(" --out "); lbl4.setStyleSheet(lbl_style); cmd_layout.addWidget(lbl4)
        s.btn_out = QtWidgets.QPushButton("result.json"); s.btn_out.setStyleSheet(btn_style); s.btn_out.clicked.connect(s.select_out); cmd_layout.addWidget(s.btn_out)
        
        cmd_layout.addStretch(); layout.addLayout(cmd_layout); layout.addSpacing(30)
        layout.addWidget(QtWidgets.QLabel("<h3>Итоговая команда:</h3>"))
        s.txt_out = QtWidgets.QPlainTextEdit(); s.txt_out.setReadOnly(True); s.txt_out.setStyleSheet("font-family: Consolas; font-size: 16px; background: #1e1e1e; color: #2e7d32; padding: 10px;")
        layout.addWidget(s.txt_out)
        btn_copy = QtWidgets.QPushButton("📋 Скопировать"); btn_copy.clicked.connect(s.copy_cmd); layout.addWidget(btn_copy)
        s.mat_val = "lead"; s.iso_val = "Co-60"; s.n_val = 1000000; s.out_val = "result.json"; s.update_cmd()
    def update_cmd(s):
        s.txt_out.setPlainText(f"python app.py --cli --mat {s.mat_val} --iso {s.iso_val} --n {s.n_val} --out {s.out_val}")
    def select_mat(s):
        dlg = SelectorDialog("Материал", P.GAMMA_MATS, "material_gamma", s)
        if dlg.exec(): sel = dlg.list_widget.currentItem(); s.mat_val = sel.text(); s.btn_mat.setText(s.mat_val); s.update_cmd()
    def select_iso(s):
        dlg = SelectorDialog("Изотоп", P.ISOTOPES, "isotope", s)
        if dlg.exec(): sel = dlg.list_widget.currentItem(); s.iso_val = sel.text(); s.btn_iso.setText(s.iso_val); s.update_cmd()
    def select_n(s):
        val, ok = QtWidgets.QInputDialog.getInt(s, "N", "Число:", s.n_val, 1000, 10_000_000)
        if ok: s.n_val = val; s.btn_n.setText(str(val)); s.update_cmd()
    def select_out(s):
        val, ok = QtWidgets.QInputDialog.getText(s, "Файл", "Имя:", text=s.out_val)
        if ok: s.out_val = val; s.btn_out.setText(val); s.update_cmd()
    def copy_cmd(s): QtWidgets.QApplication.clipboard().setText(s.txt_out.toPlainText()); s.console("[CLI] Скопировано!")

# ==========================================
# ДИАЛОГИ
# ==========================================
class LateralPlotDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("2D Карта латерального рассеяния"); self.resize(800, 600)
        layout = QtWidgets.QVBoxLayout(self); self.fig = Figure(tight_layout=True); self.canvas = FigureCanvas(self.fig)
        layout.addWidget(self.canvas); layout.addWidget(QtWidgets.QLabel("Нажмите 'Рассчитать' в главном окне, чтобы обновить карту"))
    def update_plot(self, grid, x_bins, y_bins):
        self.fig.clear(); ax = self.fig.add_subplot(111)
        im = ax.imshow(grid, extent=[x_bins[0], x_bins[-1], y_bins[0], y_bins[-1]], origin="lower", cmap="inferno", aspect="auto")
        ax.set_xlabel("Глубина X (см)"); ax.set_ylabel("Поперечное смещение Y (см)")
        ax.set_title("Расплывание пучка (Латеральный страгглинг)")
        self.canvas.draw()

class SliceDialog(QtWidgets.QDialog):
    def __init__(self, g2, R, geom, parent=None):
        super().__init__(parent); self.setWindowTitle("1D Срез"); self.resize(800, 700)
        layout = QtWidgets.QVBoxLayout(self); self.fig = Figure(figsize=(8, 7), tight_layout=True); self.canvas = FigureCanvas(self.fig)
        self.ax_map = self.fig.add_subplot(211); self.ax_slice = self.fig.add_subplot(212)
        pos = g2[g2 > 0]; vmin = pos.min() if pos.size else 1e-12
        self.g2_disp = g2.copy(); self.g2_disp[self.g2_disp <= 0] = vmin
        extent = [0, R, -R, R] if geom == "slab" else [-R, R, -R, R]
        self.im = self.ax_map.imshow(self.g2_disp, origin="lower", extent=extent, cmap="inferno", norm=LogNorm(vmin=vmin), interpolation='nearest')
        self.ny, self.nx = g2.shape; self.y_center = self.ny // 2
        self.red_line = self.ax_map.axhline(y=extent[2] + (self.y_center / self.ny) * (extent[3] - extent[2]), color='red', lw=2)
        layout.addWidget(self.canvas)
        self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal); self.slider.setRange(0, self.ny - 1); self.slider.setValue(self.y_center)
        self.slider.valueChanged.connect(self.update_slice); layout.addWidget(self.slider); self.update_slice(self.y_center)
        
    def update_slice(self, val):
        y_pos = self.ax_map.get_ylim()[0] + (val / self.ny) * (self.ax_map.get_ylim()[1] - self.ax_map.get_ylim()[0])
        self.red_line.set_ydata([y_pos, y_pos]); self.ax_slice.clear()
        
        # ФИКС: Обрезаем последний бин, который создает визуальный обрыв на краю
        slice_data = self.g2_disp[val, :-1]
        
        x_axis = np.linspace(self.ax_map.get_xlim()[0], self.ax_map.get_xlim()[1], len(slice_data))
        self.ax_slice.plot(x_axis, slice_data, color="cyan", lw=2); self.ax_slice.set_yscale("log"); self.canvas.draw_idle()

class PopOutDialog(QtWidgets.QDialog):
    def __init__(self, fig, title="Визуализация", parent=None):
        super().__init__(parent); self.setWindowTitle(title); self.resize(1000, 800)
        if parent: self.setStyleSheet(parent.styleSheet())
        self.fig = fig; self.original_canvas = parent.canvas if parent and hasattr(parent, 'canvas') else None
        self.original_limits = [(ax.get_xlim(), ax.get_ylim()) for ax in self.fig.axes]
        layout = QtWidgets.QVBoxLayout(self); self.canvas = FigureCanvas(fig); self.toolbar = NavToolbar(self.canvas, self)
        layout.addWidget(self.toolbar); layout.addWidget(self.canvas)
        self.draw_timer = QtCore.QTimer(); self.draw_timer.setSingleShot(True); self.draw_timer.setInterval(50); self.draw_timer.timeout.connect(self.canvas.draw_idle)
        self.cid_scroll = self.canvas.mpl_connect('scroll_event', self.on_scroll)
        self.cid_press = self.canvas.mpl_connect('button_press_event', self.on_press)
        self.cid_motion = self.canvas.mpl_connect('motion_notify_event', self.on_motion)
        self.cid_release = self.canvas.mpl_connect('button_release_event', self.on_release)
        self.fig.set_size_inches(self.canvas.width() / self.fig.dpi, self.canvas.height() / self.fig.dpi); self.fig.tight_layout(); self.canvas.draw()
    def request_draw(self):
        if not self.draw_timer.isActive(): self.draw_timer.start()
    def on_scroll(self, event):
        ax = event.inaxes
        if ax is None: return
        base_scale = 1.2; cur_xlim = ax.get_xlim(); cur_ylim = ax.get_ylim()
        scale_factor = 1 / base_scale if event.button == 'up' else base_scale if event.button == 'down' else 1
        new_width = (cur_xlim[1] - cur_xlim[0]) * scale_factor; new_height = (cur_ylim[1] - cur_ylim[0]) * scale_factor
        relx = (cur_xlim[1] - event.xdata) / (cur_xlim[1] - cur_xlim[0]); rely = (cur_ylim[1] - event.ydata) / (cur_ylim[1] - cur_ylim[0])
        ax.set_xlim([event.xdata - new_width * (1 - relx), event.xdata + new_width * relx]); ax.set_ylim([event.ydata - new_height * (1 - rely), event.ydata + new_height * rely])
        self.request_draw()
    def on_press(self, event):
        if event.button == 1 and event.inaxes is not None:
            ax = event.inaxes; ax._pan_start = (event.xdata, event.ydata, ax.get_xlim(), ax.get_ylim())
            if ax.get_xscale() == 'log' and event.xdata > 0: ax._pan_start_logx = np.log10(event.xdata)
            if ax.get_yscale() == 'log' and event.ydata > 0: ax._pan_start_logy = np.log10(event.ydata)
            self.canvas.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
    def on_motion(self, event):
        if event.button == 1 and event.inaxes is not None and hasattr(event.inaxes, '_pan_start'):
            ax = event.inaxes; start_x, start_y, xlim, ylim = ax._pan_start
            if ax.get_xscale() == 'log' and event.xdata > 0 and hasattr(ax, '_pan_start_logx'):
                dx = np.log10(event.xdata) - ax._pan_start_logx; ax.set_xlim(10**(np.log10(xlim[0]) - dx), 10**(np.log10(xlim[1]) - dx))
            elif ax.get_xscale() != 'log':
                dx = event.xdata - start_x; ax.set_xlim(xlim[0] - dx, xlim[1] - dx)
            if ax.get_yscale() == 'log' and event.ydata > 0 and hasattr(ax, '_pan_start_logy'):
                dy = np.log10(event.ydata) - ax._pan_start_logy; ax.set_ylim(10**(np.log10(ylim[0]) - dy), 10**(np.log10(ylim[1]) - dy))
            elif ax.get_yscale() != 'log':
                dy = event.ydata - start_y; ax.set_ylim(ylim[0] - dy, ylim[1] - dy)
            self.request_draw()
    def on_release(self, event):
        if event.button == 1:
            if event.inaxes is not None and hasattr(event.inaxes, '_pan_start'): del event.inaxes._pan_start
            self.canvas.setCursor(QtCore.Qt.CursorShape.ArrowCursor); self.canvas.draw_idle()
    def closeEvent(self, event):
        try:
            self.draw_timer.stop(); self.canvas.mpl_disconnect(self.cid_scroll); self.canvas.mpl_disconnect(self.cid_press)
            self.canvas.mpl_disconnect(self.cid_motion); self.canvas.mpl_disconnect(self.cid_release)
            if self.original_canvas:
                self.fig.set_canvas(self.original_canvas)
                w = self.original_canvas.width(); h = self.original_canvas.height()
                if w > 0 and h > 0: self.fig.set_size_inches(w / self.fig.dpi, h / self.fig.dpi)
                self.fig.tight_layout()
                for ax, (xlim, ylim) in zip(self.fig.axes, self.original_limits): ax.set_xlim(xlim); ax.set_ylim(ylim)
                self.original_canvas.draw()
        except Exception: pass
        super().closeEvent(event)

class SelectorDialog(QtWidgets.QDialog):
    def __init__(s, title, data_dict, item_type, parent=None, descriptions=None):
        super().__init__(parent); s.setWindowTitle(title); s.resize(700, 550); s.data_dict = data_dict; s.item_type = item_type
        s.descriptions = descriptions
        
        layout = QtWidgets.QHBoxLayout(s); left = QtWidgets.QVBoxLayout()
        s.search = QtWidgets.QLineEdit()
        s.search.setPlaceholderText("🔍 Поиск: имя, Z, A, плотность, энергия линий, период...")
        s.search.setClearButtonEnabled(True)
        s.search.textChanged.connect(s.filter_list)
        s.search.returnPressed.connect(s._accept_first_visible)
        left.addWidget(s.search)
        s.list_widget = QtWidgets.QListWidget(); s.list_widget.itemDoubleClicked.connect(s.accept)
        for k in sorted(data_dict.keys()):
            if not k.startswith("_"): s.list_widget.addItem(k)
        s.list_widget.currentTextChanged.connect(s.update_details); left.addWidget(s.list_widget)
        s.lbl_count = QtWidgets.QLabel("")
        s.lbl_count.setStyleSheet("color:#8b949e; font-size:11px;")
        left.addWidget(s.lbl_count)
        s._hay_cache = {}
        
        right = QtWidgets.QVBoxLayout(); right.addWidget(QtWidgets.QLabel("<b>Информация:</b>"))
        s.details = QtWidgets.QTextBrowser(); s.details.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; font-family: Consolas; font-size: 13px; padding: 5px;")
        right.addWidget(s.details); layout.addLayout(left, 1); layout.addLayout(right, 1)
        
        btn_box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        btn_box.accepted.connect(s.accept); btn_box.rejected.connect(s.reject)
        main = QtWidgets.QVBoxLayout(); main.addLayout(layout); main.addWidget(btn_box); s.setLayout(main)
        if s.list_widget.count() > 0: s.list_widget.setCurrentRow(0)
        s.filter_list("")
        
    def _accept_first_visible(s):
        for i in range(s.list_widget.count()):
            item = s.list_widget.item(i)
            if not item.isHidden():
                s.list_widget.setCurrentItem(item)
                s.accept()
                return

    def _haystack(s, key):
        cached = s._hay_cache.get(key)
        if cached is not None:
            return cached
        parts = [key.lower()]
        rec = s.data_dict.get(key) or {}
        if isinstance(rec, dict):
            for field in ("Z", "A", "rho", "I", "note", "half_life_s"):
                if field in rec and not isinstance(rec[field], (dict, list)):
                    parts.append(str(rec[field]).lower())
            for line in rec.get("lines") or []:
                if isinstance(line, (list, tuple)) and line:
                    parts.append(f"{float(line[0]):.6g} {float(line[0])*1000:.4g}")
                    if len(line) > 1:
                        parts.append(f"{float(line[1])*100:.4g}")
        hay = " ".join(parts)
        s._hay_cache[key] = hay
        return hay

    def filter_list(s, text):
        # --- ПАСХАЛКА SCP-8926 ---
        if text.strip() == "8926":
            s.search.clear() # Очищаем поиск
            s.show_scp_warning() # Вызываем окно
            return
        # --------------------------
        tokens = [t for t in text.lower().replace(",", " ").split() if t]
        visible = 0
        first_visible = None
        for i in range(s.list_widget.count()):
            item = s.list_widget.item(i)
            name = item.text()
            hay = s._haystack(name)
            match = all(tok in hay for tok in tokens)
            item.setHidden(not match)
            if match:
                visible += 1
                if first_visible is None:
                    first_visible = item
        if tokens and first_visible is not None and (s.list_widget.currentItem() is None or s.list_widget.currentItem().isHidden()):
            s.list_widget.setCurrentItem(first_visible)
        total = s.list_widget.count()
        s.lbl_count.setText(f"Найдено: {visible} из {total}" if tokens else f"Всего: {total}")
    def show_scp_warning(s):
        msg = QtWidgets.QMessageBox(s)
        msg.setIcon(QtWidgets.QMessageBox.Icon.Critical)
        msg.setWindowTitle("SCP FOUNDATION SECURE TERMINAL")
        
        # Настраиваем текст в стиле SCP
        msg.setText("<b>ВНИМАНИЕ: ОБНАРУЖЕНА ПОПЫТКА ДОСТУПА К SCP-8926</b>")
        msg.setInformativeText(
            "Меметический Агент Умерщвления (МАУ) класса IX активирован.\n\n"
            "Ваш пульс синхронизирован с частотой 0.5 Гц.\n"
            "Если вы читаете это сообщение — вы уже мертвы.\n\n"
            "Пожалуйста, не падайте на клавиатуру. Это может вызвать короткое замыкание."
        )
        
        # Делаем окно темным и красным
        msg.setStyleSheet("""
            QMessageBox { background-color: #1e1e1e; }
            QLabel { color: #ef5350; font-family: Consolas; font-size: 13px; }
            QPushButton { background-color: #2b2b2b; color: #ffffff; border: 1px solid #ef5350; padding: 6px 12px; border-radius: 4px;}
            QPushButton:hover { background-color: #ef5350; }
        """)
        msg.exec()
        
    def update_details(s, name):
        if not name or name not in s.data_dict: return
        if s.descriptions and name in s.descriptions:
            s.details.setText(s.descriptions[name]); return
            
        d = s.data_dict[name]; text = ""
        if s.item_type == "isotope":
            text += f"Изотоп: {name}\n\nГамма-линии:\n"
            for line in d.get("lines", []): text += f"  - {line[0]:.4f} МэВ ({line[1]*100:.1f}%)\n"
        elif s.item_type.startswith("material"):
            text += f"Материал: {name}\n\nZ: {d.get('Z', 0):.2f}\nA: {d.get('A', 0):.2f}\nПлотность: {d.get('rho', 0)} г/см³\n"
            if "I" in d: text += f"Энергия ионизации: {d['I']} эВ\n"
        s.details.setText(text)
# ==========================================
# РАБОЧИЕ ПОТОКИ
# ==========================================
class GammaWorker(QtCore.QThread):
    done=QtCore.Signal(dict); fail=QtCore.Signal(str); prog=QtCore.Signal(float); status_msg=QtCore.Signal(str)
    def __init__(s,p): super().__init__(); s.p=p; s._stop=False
    def stop(s): s._stop=True
    def run(s):
        try:
            def progress_cb(f):
                s.prog.emit(f)
                s.status_msg.emit(f"Расчет... {int(f*100)}%")
                
            t_start = time.perf_counter()
            r = P.gamma_mc(**s.p, progress=progress_cb, should_stop=lambda:s._stop)
            t_end = time.perf_counter()
            if r is not None: 
                r["elapsed_time"] = t_end - t_start
                s.done.emit(r)
        except Exception as e: 
            s.fail.emit(f"{type(e).__name__}: {e}")
class AttenuationWorker(QtCore.QThread):
    done=QtCore.Signal(list); fail=QtCore.Signal(str)
    def __init__(s, mat, spec, n_hist, thick): super().__init__(); s.mat=mat; s.spec=spec; s.n_hist=n_hist; s.thick=thick
    def run(s):
        try: s.done.emit(P.attenuation_curve(s.mat, s.spec, s.n_hist, s.thick))
        except Exception as e: s.fail.emit(f"{type(e).__name__}: {e}")
class NeutronWorker(QtCore.QThread):
    done=QtCore.Signal(dict); fail=QtCore.Signal(str); msg=QtCore.Signal(str)
    def __init__(s,c): super().__init__(); s.c=c
    def run(s):
        try: s.done.emit(P.run_neutrons_wsl(s.c, lambda m:s.msg.emit(m)))
        except Exception as e: s.fail.emit(f"{type(e).__name__}: {e}")

class StragglingWorker(QtCore.QThread):
    done=QtCore.Signal(list); fail=QtCore.Signal(str)
    def __init__(s, part, T0, mat): super().__init__(); s.part=part; s.T0=T0; s.mat=mat
    def run(s):
        try:
            mean_R = P.csda(s.part, s.T0, s.mat, nstep=800)[0]
            sigma_R = P.straggling_sigma(s.part, s.T0, s.mat)
            
            # ОТЛАДОЧНЫЙ ВЫВОД (посмотри в консоль!)
            print(f"DEBUG: mean_R={mean_R:.3f} см, sigma_R={sigma_R:.4f} см")
            
            rng = np.random.default_rng()
            # Генерируем 50 значений вокруг среднего с учетом сигмы
            ranges = rng.normal(loc=mean_R, scale=max(sigma_R, 1e-6), size=50).tolist()
            s.done.emit(ranges)
        except Exception as e:
            s.fail.emit(f"{type(e).__name__}: {e}")

class LateralWorker(QtCore.QThread):
    done = QtCore.Signal(np.ndarray, np.ndarray, np.ndarray)
    fail = QtCore.Signal(str)
    
    # ВОТ ЭТА СТРОКА БЫЛА УДАЛЕНА (инициализация аргументов)
    def __init__(self, part, T0, mat): 
        super().__init__() 
        self.part = part
        self.T0 = T0
        self.mat = mat
        
    def run(self):
        try: 
            # Увеличили до 10000, чтобы трек был сплошным
            grid, xb, yb = P.lateral_straggling_2d(self.part, self.T0, self.mat, n_particles=10000)
            self.done.emit(grid, xb, yb)
        except Exception as e: 
            self.fail.emit(f"{type(e).__name__}: {e}")

# ==========================================
# ОСНОВНЫЕ МОДУЛИ
# ==========================================
class VizDialog(QtWidgets.QDialog):
    """Окно визуализации и сервисных инструментов гамма-расчёта.

    Собирает в одном месте все действия, которые раньше были россыпью
    маленьких кнопок в левой панели, и оформлено в стиле приложения.
    """

    BTN_STYLE = """
        QPushButton {
            background:#21262d; color:#e6edf3; border:1px solid #30363d;
            border-radius:7px; padding:9px 12px; text-align:left;
            font-size:13px; font-weight:600;
        }
        QPushButton:hover { background:#30363d; border-color:#58a6ff; color:#ffffff; }
        QPushButton:pressed { background:#161b22; }
    """

    def __init__(s, tab, parent=None):
        super().__init__(parent if parent is not None else tab)
        s.tab = tab
        s.setWindowTitle("Визуализация — Prometheus Core")
        s.setModal(True)
        s.resize(720, 500)
        s.setMinimumSize(600, 440)
        if parent is not None and hasattr(parent, "windowIcon") and not parent.windowIcon().isNull():
            s.setWindowIcon(parent.windowIcon())
        s.setStyleSheet(
            "QDialog { background:#0d1117; color:#c9d1d9; }"
            "QCheckBox { color:#c9d1d9; spacing:8px; font-size:12px; }"
            "QCheckBox::indicator { width:15px; height:15px; }"
        )
        root = QtWidgets.QVBoxLayout(s)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Баннер-заголовок
        banner = QtWidgets.QFrame()
        banner.setObjectName("vizBanner")
        banner.setStyleSheet(
            "QFrame#vizBanner { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            "stop:0 #0f2238, stop:0.55 #152238, stop:1 #161b22); "
            "border:1px solid #1f6feb; border-radius:11px; }"
        )
        bl = QtWidgets.QHBoxLayout(banner)
        bl.setContentsMargins(16, 12, 16, 12)
        bl.setSpacing(12)
        ic = QtWidgets.QLabel("🎨")
        ic.setStyleSheet("font-size:28px; background:transparent; border:none;")
        bl.addWidget(ic, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        tb = QtWidgets.QVBoxLayout()
        tb.setSpacing(2)
        t1 = QtWidgets.QLabel("Визуализация и анализ")
        t1.setStyleSheet("font-size:19px; font-weight:700; color:#e6edf3; background:transparent; border:none;")
        t2 = QtWidgets.QLabel("Спектры, кривые ослабления, 3D-треки, погрешность и автозащита — в одном окне.")
        t2.setStyleSheet("font-size:12px; color:#9fb0c3; background:transparent; border:none;")
        t2.setWordWrap(True)
        tb.addWidget(t1)
        tb.addWidget(t2)
        bl.addLayout(tb, 1)
        root.addWidget(banner)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid, 1)

        def make_card(title, color, buttons, extra=None):
            card = QtWidgets.QFrame()
            card.setObjectName("vizCard")
            card.setStyleSheet(
                f"QFrame#vizCard {{ background:#161b22; border:1px solid #30363d; "
                f"border-left:3px solid {color}; border-radius:10px; }}"
            )
            lay = QtWidgets.QVBoxLayout(card)
            lay.setContentsMargins(12, 10, 12, 12)
            lay.setSpacing(8)
            lbl = QtWidgets.QLabel(title)
            lbl.setStyleSheet(
                f"color:{color}; font-size:12px; font-weight:800; letter-spacing:0.4px; "
                "background:transparent; border:none;"
            )
            lay.addWidget(lbl)
            for text, tip, fn in buttons:
                btn = QtWidgets.QPushButton(text)
                btn.setStyleSheet(s.BTN_STYLE)
                btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                btn.setMinimumHeight(38)
                btn.setToolTip(tip)
                btn.clicked.connect(lambda checked=False, f=fn: s._run_action(f))
                lay.addWidget(btn)
            if extra is not None:
                lay.addWidget(extra)
            card.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Maximum)
            return card

        chk = QtWidgets.QCheckBox("Только взаимодействовавшие фотоны")
        chk.setToolTip("Показывать в 3D только фотоны, испытавшие хотя бы одно взаимодействие")
        chk.setChecked(bool(getattr(tab, "viz_only_3d", False)))
        chk.toggled.connect(lambda v: setattr(tab, "viz_only_3d", bool(v)))

        card_spec = make_card(
            "📈 СПЕКТРЫ И РАСПРЕДЕЛЕНИЯ", "#58a6ff",
            [
                ("📊  Гистограмма столкновений", "Число взаимодействий фотонов по глубине/энергии", tab.show_coll_hist),
                ("📐  Полярная диаграмма", "Угловое распределение вылетевших фотонов", tab.show_polar_hist),
            ],
        )
        card_curves = make_card(
            "📉 КРИВЫЕ И ПРОФИЛИ", "#d2a8ff",
            [
                ("📉  Кривая ослабления", "Ослабление пучка в материале по толщине", tab.run_attenuation),
                ("📏  1D-срез", "Профиль вдоль выбранной оси", tab.show_slice),
            ],
        )
        card_3d = make_card(
            "🚀 3D-ВИЗУАЛИЗАЦИЯ", "#3fb950",
            [
                ("🚀  Открыть 3D-сцену", "Пространственные треки фотонов; экспорт PNG (S) / HTML (H)", tab.open_3d_gamma),
                ("🔍  Развернуть активный график", "Открыть текущую вкладку с графиком в отдельном окне", tab.popout_current_tab),
            ],
            extra=chk,
        )
        card_tools = make_card(
            "🧮 ОЦЕНКА И ЗАЩИТА", "#d29922",
            [
                ("📊  Оценка погрешности МК", "Статистическая погрешность результатов Монте-Карло", tab.run_error_estimation),
                ("🏗️  Сгенерировать защиту", "Автоподбор слоёв защиты по кратности ослабления", tab.auto_generate_layers),
            ],
        )

        grid.addWidget(card_spec, 0, 0)
        grid.addWidget(card_curves, 0, 1)
        grid.addWidget(card_3d, 1, 0)
        grid.addWidget(card_tools, 1, 1)
        grid.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        root.addStretch(1)

        footer = QtWidgets.QHBoxLayout()
        footer.addStretch(1)
        btn_close = QtWidgets.QPushButton("Закрыть")
        btn_close.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton { background:#21262d; color:#c9d1d9; border:1px solid #30363d; "
            "border-radius:7px; padding:7px 22px; font-weight:600; }"
            "QPushButton:hover { background:#30363d; color:#ffffff; }"
        )
        btn_close.clicked.connect(s.reject)
        footer.addWidget(btn_close)
        root.addLayout(footer)

    def _run_action(s, fn):
        s.accept()
        QtCore.QTimer.singleShot(0, fn)


class LayerTableWidget(QtWidgets.QTableWidget):
    """Таблица слоёв с перетаскиванием строк (изменение порядка защиты)."""

    def __init__(s, rows, cols, parent=None):
        super().__init__(rows, cols, parent)
        s._reorder_cb = None
        s.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
        s.setDragDropOverwriteMode(False)
        s.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        s.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        s.setDragEnabled(True)
        s.setAcceptDrops(True)

    def dropEvent(s, event):
        if s._reorder_cb is None:
            super().dropEvent(event)
            return
        src = s.currentRow()
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        dst = s.indexAt(pos).row()
        if dst < 0:
            dst = s.rowCount() - 1
        if src >= 0 and dst >= 0 and src != dst:
            s._reorder_cb(src, dst)
        event.accept()


class GammaTab(QtWidgets.QWidget):
    GEOM_MAP = {"Сфера": "sphere", "Плоский слой": "slab",
                "Сферические слои": "shells", "Цилиндр": "cylinder"}

    def __init__(s, console):
        super().__init__(); s.console=console; s.res=None; s.w=None; s.att_res=None; s.sel_mat = "air"; s.sel_iso = "Am-241"
        root = QtWidgets.QVBoxLayout(s)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        root.addWidget(splitter)
        
        # Оборачиваем левую панель в QScrollArea
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setMinimumWidth(380)
        scroll.setMaximumWidth(500)
        
        p = QtWidgets.QWidget()
        fl = QtWidgets.QFormLayout(p)
        s.form = fl
        scroll.setWidget(p)
        s.cb_geom = QtWidgets.QComboBox()
        s.cb_geom.addItems(["Сфера", "Плоский слой", "Сферические слои", "Цилиндр"])
        s.cb_geom.setToolTip("Геометрия защиты: сфера, плоский слой, сферические слои или цилиндр")
        s.lbl_R = QtWidgets.QLabel("Радиус,см")
        btn_style = "background-color: #2b2b2b; color: #ffffff; text-align: left; padding-left: 10px; border: 1px solid #555555; border-radius: 4px;"
        s.btn_mat = QtWidgets.QPushButton("air"); s.btn_mat.setStyleSheet(btn_style); s.btn_mat.clicked.connect(s.select_material)
        s.btn_iso = QtWidgets.QPushButton("Am-241"); s.btn_iso.setStyleSheet(btn_style); s.btn_iso.clicked.connect(s.select_isotope)
        s.tbl_layers = LayerTableWidget(3, 2); s.tbl_layers.setHorizontalHeaderLabels(["Материал", "Толщина,см"])
        s.tbl_layers.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.tbl_layers.verticalHeader().setDefaultSectionSize(40)
        s.tbl_layers.setMinimumHeight(175)
        s.tbl_layers.setToolTip("Перетаскивайте строки мышью, чтобы изменить порядок слоёв")
        s.tbl_layers._reorder_cb = s._move_layer
        for i in range(3):
            # Создаем кнопку вместо выпадающего списка
            btn_layer_mat = QtWidgets.QPushButton("lead" if i==0 else ("polyethylene" if i==1 else "concrete"))
            btn_layer_mat.setStyleSheet(btn_style)
            btn_layer_mat.setMinimumHeight(30) # <--- Задаем высоту кнопки
            # Привязываем клик к открытию красивого диалога
            btn_layer_mat.clicked.connect(lambda checked=False, b=btn_layer_mat: s.select_layer_material(b))
            s.tbl_layers.setCellWidget(i, 0, btn_layer_mat)
            
            sb = QtWidgets.QDoubleSpinBox(); sb.setRange(0, 1000); sb.setValue(2.0 if i==0 else (10.0 if i==1 else 0.0)); sb.valueChanged.connect(s._update_total_thickness); s.tbl_layers.setCellWidget(i, 1, sb)
        s.tbl_layers.setVisible(False)
        s.lbl_layers_hint = QtWidgets.QLabel("↕ Перетаскивайте строки для порядка слоёв")
        s.lbl_layers_hint.setStyleSheet("color:#8b949e; font-size:10px;")
        s.sp_R=QtWidgets.QDoubleSpinBox(); s.sp_R.setRange(0,300); s.sp_R.setValue(10)
        s.sp_H=QtWidgets.QDoubleSpinBox(); s.sp_H.setRange(0.1,2000); s.sp_H.setValue(20.0); s.sp_H.setDecimals(2); s.sp_H.setToolTip("Высота цилиндра, см")
        s.sp_n=QtWidgets.QSpinBox(); s.sp_n.setRange(1000,5_000_000); s.sp_n.setValue(100000); s.sp_n.setGroupSeparatorShown(True)
        s.cb_src_shape=QtWidgets.QComboBox()
        s.cb_src_shape.addItem("Точечный", "point")
        s.cb_src_shape.addItem("Сферический объём", "sphere")
        s.cb_src_shape.addItem("Капсула", "capsule")
        s.cb_src_shape.setToolTip("Форма источника: точка, равномерный шар или цилиндрическая капсула")
        s.sp_src_r=QtWidgets.QDoubleSpinBox(); s.sp_src_r.setRange(0,100); s.sp_src_r.setValue(0.0); s.sp_src_r.setDecimals(2); s.sp_src_r.setToolTip("Радиус области старта фотонов (0 — точечный источник в центре)")
        s.sp_src_len=QtWidgets.QDoubleSpinBox(); s.sp_src_len.setRange(0,1000); s.sp_src_len.setValue(0.0); s.sp_src_len.setDecimals(2); s.sp_src_len.setToolTip("Длина капсульного источника вдоль оси Z (0 — авто 2R)")
        s.sp_ox=QtWidgets.QDoubleSpinBox(); s.sp_oy=QtWidgets.QDoubleSpinBox(); s.sp_oz=QtWidgets.QDoubleSpinBox()
        for w in (s.sp_ox, s.sp_oy, s.sp_oz):
            w.setRange(-1000, 1000); w.setValue(0.0); w.setDecimals(2); w.setToolTip("Смещение источника от центра геометрии, см")
        s.offset_box = QtWidgets.QWidget(); obl = QtWidgets.QHBoxLayout(s.offset_box); obl.setContentsMargins(0,0,0,0); obl.setSpacing(4)
        for lbl, w in (("X", s.sp_ox), ("Y", s.sp_oy), ("Z", s.sp_oz)):
            obl.addWidget(QtWidgets.QLabel(lbl)); obl.addWidget(w, 1)
        s.sp_conv=QtWidgets.QDoubleSpinBox(); s.sp_conv.setRange(0, 50); s.sp_conv.setValue(0.0); s.sp_conv.setDecimals(1); s.sp_conv.setSingleStep(0.5)
        s.sp_conv.setSuffix(" %"); s.sp_conv.setToolTip("0 — выключено. Иначе автостоп батчей, когда σ_отн дозы ≤ допуска")
        s.sp_seed=QtWidgets.QSpinBox(); s.sp_seed.setRange(0,999999); s.sp_seed.setValue(42); s.chk_abs=QtWidgets.QCheckBox("Абс. доза")
        s.sp_act=QtWidgets.QDoubleSpinBox(); s.sp_act.setRange(0,1e18); s.sp_act.setValue(1.0); s.cb_au=QtWidgets.QComboBox(); s.cb_au.addItems(P.ACTIVITY_U.keys()); s.cb_au.setCurrentText("МБк")
        s.sp_t=QtWidgets.QDoubleSpinBox(); s.sp_t.setRange(0,1e12); s.sp_t.setValue(1.0); s.cb_tu=QtWidgets.QComboBox(); s.cb_tu.addItems(P.TIME_U.keys()); s.cb_tu.setCurrentText("ч")
        s.btn=QtWidgets.QPushButton("▶ Рассчитать"); s.btn.clicked.connect(s.run); s.btn.setStyleSheet("background:#2e7d32;color:white;font-weight:bold;padding:6px;")
        s.btn_export = QtWidgets.QPushButton("💾 Экспорт"); s.btn_export.clicked.connect(s.export_data)
        s.btn_pdf = QtWidgets.QPushButton("📄 Отчёт (PDF/HTML/CSV)"); s.btn_pdf.clicked.connect(s.export_pdf)
        s.sp_n.valueChanged.connect(s.validate); s.sp_R.valueChanged.connect(s.validate)
        s.sp_H.valueChanged.connect(s.validate)
        s.cb_geom.currentIndexChanged.connect(s._sync_geom_ui)
        s.cb_src_shape.currentIndexChanged.connect(s._sync_source_ui)
        fl.addRow("Геометрия", s.cb_geom); fl.addRow("Материал", s.btn_mat)
        fl.addRow(s.lbl_layers_hint); fl.addRow(s.tbl_layers)
        fl.addRow("Высота цилиндра,см", s.sp_H)
        fl.addRow("Изотоп", s.btn_iso); fl.addRow(s.lbl_R,s.sp_R)
        fl.addRow("Форма источника", s.cb_src_shape)
        fl.addRow("Радиус источника,см", s.sp_src_r)
        fl.addRow("Длина капсулы,см", s.sp_src_len)
        fl.addRow("Смещение источника,см", s.offset_box)
        fl.addRow("Допуск сходимости", s.sp_conv)
        fl.addRow("Историй",s.sp_n); fl.addRow("Seed",s.sp_seed); fl.addRow("",s.chk_abs); fl.addRow("Активность",s.sp_act); fl.addRow("Ед.акт",s.cb_au); fl.addRow("Время",s.sp_t); fl.addRow("Ед.вр",s.cb_tu); fl.addRow(s.btn); fl.addRow(s.btn_export); fl.addRow(s.btn_pdf)
        s.viz_only_3d = False
        s.btn_viz = QtWidgets.QPushButton("🎨 Визуализация")
        s.btn_viz.setToolTip(
            "Открыть окно визуализации: спектры, кривые ослабления, 3D-треки, "
            "оценка погрешности и автозащита"
        )
        s.btn_viz.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        s.btn_viz.setStyleSheet(
            "QPushButton { background:#1b2230; color:#e6edf3; border:1px solid #388bfd; "
            "border-radius:4px; padding:6px; font-weight:600; }"
            "QPushButton:hover { background:#1f6feb; color:#ffffff; }"
            "QPushButton:pressed { background:#1a5fcc; }"
        )
        s.btn_viz.clicked.connect(lambda: VizDialog(s).exec())

        def open_3d_gamma():
            data_payload = None
            if s.res and "tracks" in s.res:
                layers_info = []
                if s.cb_geom.currentText() in ("Плоский слой", "Сферические слои"):
                    for i in range(3):
                        thick = s.tbl_layers.cellWidget(i, 1).value()
                        if thick > 0:
                            layers_info.append((s.tbl_layers.cellWidget(i, 0).text(), thick))
                data_payload = {
                    "tracks": s.res["tracks"],
                    "track_lengths": s.res["track_lengths"],
                    "track_energies": s.res.get("track_energies"),
                    "track_events": s.res.get("track_events"),
                    "source_radius": s.res.get("source_radius", 0.0),
                    "layers": layers_info,
                }
            launch_3d_view(
                s.console,
                mode="gamma",
                R=s.sp_R.value(),
                data=data_payload,
                geom=s.cb_geom.currentText(),
                only_interacted=bool(getattr(s, "viz_only_3d", False))
            )
        s.open_3d_gamma = open_3d_gamma
        fl.addRow(s.btn_viz)
        s.pbar=QtWidgets.QProgressBar(); fl.addRow(s.pbar); splitter.addWidget(p)
        
        # =========================================================
        # НОВАЯ ПРАВАЯ ПАНЕЛЬ: ВКЛАДКИ С ГРАФИКАМИ + ТАБЛИЦА ДАННЫХ
        # =========================================================
        right_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        s.plot_tabs = QtWidgets.QTabWidget()
        
        # Создаем 5 отдельные фигуры для вкладок
        s.fig1 = Figure(tight_layout=True); s.a1 = s.fig1.add_subplot(111); s.canvas1 = FigureCanvas(s.fig1)
        tab1 = QtWidgets.QWidget(); l1 = QtWidgets.QVBoxLayout(tab1); l1.setContentsMargins(0,0,0,0)
        l1.addWidget(NavToolbar(s.canvas1, tab1)); l1.addWidget(s.canvas1); s.plot_tabs.addTab(tab1, "📈 Спектр источника")
        
        s.fig2 = Figure(tight_layout=True); s.a2 = s.fig2.add_subplot(111); s.canvas2 = FigureCanvas(s.fig2)
        tab2 = QtWidgets.QWidget(); l2 = QtWidgets.QVBoxLayout(tab2); l2.setContentsMargins(0,0,0,0)
        l2.addWidget(NavToolbar(s.canvas2, tab2)); l2.addWidget(s.canvas2); s.plot_tabs.addTab(tab2, "📉 Спектр утечки")
        
        s.fig3 = Figure(tight_layout=True); s.a3 = s.fig3.add_subplot(111); s.canvas3 = FigureCanvas(s.fig3)
        tab3 = QtWidgets.QWidget(); l3 = QtWidgets.QVBoxLayout(tab3); l3.setContentsMargins(0,0,0,0)
        l3.addWidget(NavToolbar(s.canvas3, tab3)); l3.addWidget(s.canvas3); s.plot_tabs.addTab(tab3, "🗺 2D Карта")
        
        s.fig4 = Figure(tight_layout=True); s.a4 = s.fig4.add_subplot(111); s.canvas4 = FigureCanvas(s.fig4)
        tab4 = QtWidgets.QWidget(); l4 = QtWidgets.QVBoxLayout(tab4); l4.setContentsMargins(0,0,0,0)
        l4.addWidget(NavToolbar(s.canvas4, tab4)); l4.addWidget(s.canvas4); s.plot_tabs.addTab(tab4, "📏 Профиль дозы")

        s.fig5 = Figure(tight_layout=True); s.a5 = s.fig5.add_subplot(111); s.canvas5 = FigureCanvas(s.fig5)
        tab5 = QtWidgets.QWidget(); l5 = QtWidgets.QVBoxLayout(tab5); l5.setContentsMargins(0,0,0,0)
        l5.addWidget(NavToolbar(s.canvas5, tab5)); l5.addWidget(s.canvas5); s.plot_tabs.addTab(tab5, "📊 Сходимость")
        
        right_splitter.addWidget(s.plot_tabs)
        
        # Добавляем таблицу (используем ваш класс ResultTableWidget)
        s.result_table = ResultTableWidget(["Глубина/Энергия", "Значение", "Примечание"])
        right_splitter.addWidget(s.result_table)
        
        right_splitter.setSizes([700, 250]) # 70% на графики, 30% на таблицу
        
        splitter.addWidget(right_splitter)
        splitter.setSizes([420, 800])
        s._sync_geom_ui()
        s._sync_source_ui()
        s.validate()

    # ---------- геометрия, источник, слои ----------
    def _set_form_row_visible(s, widget, visible):
        label = None
        try:
            label = s.form.labelForField(widget)
        except Exception:
            label = None
        if label is not None:
            label.setVisible(bool(visible))
        try:
            s.form.setRowVisible(widget, bool(visible))
        except Exception:
            widget.setVisible(bool(visible))

    def _sync_geom_ui(s):
        geom = s.cb_geom.currentText()
        layered = geom in ("Плоский слой", "Сферические слои")
        s.tbl_layers.setVisible(layered)
        s.lbl_layers_hint.setVisible(layered)
        s.btn_mat.setVisible(not layered)
        s.sp_R.setReadOnly(layered)
        s._set_form_row_visible(s.sp_H, geom == "Цилиндр")
        labels = {"Сфера": "Радиус,см", "Плоский слой": "Общая толщина,см",
                  "Сферические слои": "Внешний радиус,см", "Цилиндр": "Радиус цилиндра,см"}
        s.lbl_R.setText(labels.get(geom, "Радиус,см"))
        if layered:
            s._update_total_thickness()
        elif geom == "Цилиндр" and s.sp_R.value() <= 0:
            s.sp_R.setValue(10.0)
        elif geom == "Сфера" and s.sp_R.value() <= 0:
            s.sp_R.setValue(10.0)
        s.validate()

    def _sync_source_ui(s):
        shape = s.cb_src_shape.currentData()
        s._set_form_row_visible(s.sp_src_len, shape == "capsule")
        s.sp_src_r.setEnabled(shape in ("sphere", "capsule"))

    def _update_total_thickness(s):
        if not hasattr(s, "sp_R"):
            return
        total = sum(s.tbl_layers.cellWidget(i, 1).value() for i in range(3))
        s.sp_R.setValue(total)
        s.validate()

    def _move_layer(s, src, dst):
        rows = []
        for i in range(3):
            rows.append([s.tbl_layers.cellWidget(i, 0).text(),
                         s.tbl_layers.cellWidget(i, 1).value()])
        row = rows.pop(src)
        rows.insert(dst, row)
        for i, (mat, thick) in enumerate(rows):
            s.tbl_layers.cellWidget(i, 0).setText(mat)
            s.tbl_layers.cellWidget(i, 1).setValue(thick)
        s._update_total_thickness()
        s.console("[ГАММА] Порядок слоёв изменён: " +
                  " → ".join(f"{m} {t:g}см" for m, t in rows if t > 0))
        
    def select_material(s):
        dlg = SelectorDialog("Материал", P.GAMMA_MATS, "material_gamma", s)
        if dlg.exec(): s.sel_mat = dlg.list_widget.currentItem().text(); s.btn_mat.setText(s.sel_mat)
        
    def select_layer_material(s, btn):
        dlg = SelectorDialog("Материал слоя", P.GAMMA_MATS, "material_gamma", s)
        if dlg.exec(): 
            sel = dlg.list_widget.currentItem()
            if sel: btn.setText(sel.text())
            
    def select_isotope(s):
        dlg = SelectorDialog("Изотоп", P.ISOTOPES, "isotope", s)
        if dlg.exec(): s.sel_iso = dlg.list_widget.currentItem().text(); s.btn_iso.setText(s.sel_iso)
        
    def validate(s):
        ok = True
        geom = s.cb_geom.currentText()
        if s.sp_n.value() < 1000:
            ok = False
        if geom in ("Плоский слой", "Сферические слои"):
            if sum(s.tbl_layers.cellWidget(i, 1).value() for i in range(3)) <= 0:
                ok = False
        elif s.sp_R.value() <= 0:
            ok = False
        if geom == "Цилиндр" and s.sp_H.value() <= 0:
            ok = False
        s.btn.setEnabled(ok)
        
    def auto_generate_layers(s):
        if s.cb_geom.currentText() not in ("Плоский слой", "Сферические слои"):
            return s.console("[ГАММА] Переключитесь в режим 'Плоский слой' или 'Сферические слои'.")
        total = s.sp_R.value() or 12.0
        n = 3
        mats = ["lead", "polyethylene", "concrete"]
        thick = total / n
        for i in range(n):
            s.tbl_layers.cellWidget(i, 0).setText(mats[i % len(mats)])
            s.tbl_layers.cellWidget(i, 1).setValue(thick)
        s.console(f"[ГАММА] Защита: {n} слоев по {thick:.2f} см (свинец/полиэтилен/бетон).")
        
    def run(s):
        if s.w and s.w.isRunning(): return s.console("[ГАММА] Уже идёт расчёт.")
        geom_label = s.cb_geom.currentText()
        geom = s.GEOM_MAP.get(geom_label, "sphere")
        layers = []
        layer_specs = []
        if geom in ("slab", "shells"):
            for i in range(3):
                thick = s.tbl_layers.cellWidget(i, 1).value()
                if thick > 0:
                    lname = s.tbl_layers.cellWidget(i, 0).text()
                    layers.append((P.make_gamma_mat(lname), thick))
                    layer_specs.append({"mat": lname, "thick": float(thick)})
            if not layers:
                return s.console("[ГАММА] ОШИБКА: Все слои нулевой толщины!")
            mat = layers[0][0]
            R = sum(l[1] for l in layers)
        else:
            mat = P.make_gamma_mat(s.sel_mat)
            R = s.sp_R.value()
            layer_specs = [{"mat": s.sel_mat, "thick": float(R)}]
        spec = P.ISOTOPES[s.sel_iso]["lines"]
        shape = s.cb_src_shape.currentData()
        src_r = 0.0 if shape == "point" else s.sp_src_r.value()
        src_len = s.sp_src_len.value() if shape == "capsule" else 0.0
        offset = (s.sp_ox.value(), s.sp_oy.value(), s.sp_oz.value())
        params = {
            "mat": mat, "R": R, "spec_lines": spec,
            "n_hist": s.sp_n.value(), "seed": s.sp_seed.value(),
            "geom": geom, "layers": layers if layers else [(mat, R)],
            "source_radius": src_r, "source_shape": shape,
            "source_length": src_len, "source_offset": offset,
        }
        if geom == "cylinder":
            params["height"] = s.sp_H.value()
        tol = s.sp_conv.value()
        if tol > 0:
            params["conv_tol"] = tol / 100.0
            params["batch_hist"] = max(500, s.sp_n.value() // 10)
            params["min_batches"] = 3
            params["max_batches"] = 20
        s.p = params
        s._run_params = {
            "материал": s.sel_mat, "изотоп": s.sel_iso, "геометрия": geom,
            "R_см": R, "H_см": (s.sp_H.value() if geom == "cylinder" else None),
            "историй": s.sp_n.value(), "seed": s.sp_seed.value(),
            "форма_источника": shape, "радиус_источника": src_r,
            "длина_источника": src_len, "смещение": list(offset),
            "допуск_сходимости": (tol / 100.0 if tol > 0 else None),
            "слоёв": len(layers) if layers else 1,
            "слои": layer_specs,
            "автостоп": bool(tol > 0),
        }
        s.btn.setEnabled(False); s.pbar.setValue(0)
        s.console(f"[ГАММА] старт: N={s.sp_n.value()}, геометрия={geom}" +
                  (f", автостоп {tol:.1f}%" if tol > 0 else ""))
        s.w=GammaWorker(s.p); s.w.prog.connect(lambda f:s.pbar.setValue(int(f*100))); s.w.done.connect(s.ok); s.w.fail.connect(s.err); s.w.start()
        
    def err(s,m): 
        s.btn.setEnabled(True); s.validate(); s.console("[ГАММА] ОШИБКА: "+m)
        
        # Отправка ошибки в Discord (System Alerts)
        parent_main = s.window()
        if hasattr(parent_main, 'sys_webhook') and parent_main.sys_webhook:
            send_discord_notification(parent_main.sys_webhook, "⚠️ Ошибка расчета", f"Модуль: Гамма\nОшибка: `{m}`")
        log_calculation(
            "Гамма",
            dict(getattr(s, "_run_params", {}) or
                 {"материал": s.sel_mat, "изотоп": s.sel_iso}),
            {"summary": m[:200], "error": m, "app_version": APP_VERSION},
            status="error", app_version=APP_VERSION,
        )
        
    def ok(s,r):
        s.res=r; s.btn.setEnabled(True); s.validate(); s.pbar.setValue(100)
        
        # Считаем Бугер и обратное рассеяние
        theor_escape = r.get("theor_escape", np.exp(-r["mu"] * r["R"]))
        sim_escape = r["nlk_uncoll"] / r["n"] if r["n"] > 0 else 0.0
        backscatter_pct = (r.get("backscatter_count", 0) / r["n"]) * 100 if r["n"] > 0 else 0.0
        
        # Выводим в лог
        s.console(f"[ГАММА] готово: доза(ср)={r['dose_avg']:.3e} | доза(детектор)={r['dose_detector']:.3e} Гр/ч-ца | фото/комптон/пары={r['nph']}/{r['nco']}/{r['npa']}")
        s.console(f"  Бугер: теория={theor_escape:.4f}, модель={sim_escape:.4f}")
        if backscatter_pct > 0: s.console(f"  Обратное рассеяние: {backscatter_pct:.2f}%")
        
        if "elapsed_time" in r: s.console(f"  [ВРЕМЯ] {r['elapsed_time']:.3f} сек")
        if s.chk_abs.isChecked():
            abs_res = P.absolute_dose(r, s.sp_act.value(), s.cb_au.currentText(), s.sp_t.value(), s.cb_tu.currentText(), True, s.sel_iso)
            s.console(f"  Абс. доза: {abs_res['dose_abs']:.3e} Зв"); r.update(abs_res)
            
        # Очистка и отрисовка 5 независимых графиков
        s.a1.clear(); s.a2.clear(); s.a3.clear(); s.a4.clear(); s.a5.clear()
        
        if len(r["src"]): s.a1.hist(r["src"],bins=40,color="seagreen"); s.a1.set_title("Спектр источника")
        if len(r["leak"]): s.a2.hist(r["leak"],bins=50,color="steelblue"); s.a2.set_title("Спектр утечки")
        
        g2=r["grid"].copy(); pos=g2[g2>0]; vmin=pos.min() if pos.size else 1e-12; g2[g2<=0]=vmin
        extent = [0,r["R"],-r["R"],r["R"]] if r["geom"] == "slab" else [-r["R"],r["R"],-r["R"],r["R"]]
        s.a3.imshow(g2,origin="lower",extent=extent,cmap="inferno",norm=LogNorm(vmin=vmin,vmax=g2.max()), interpolation='nearest'); s.a3.set_title("2D карта")
        
        s.a4.plot(r["r"],r["rad_dose"],"o-",color="darkorange"); s.a4.set_title("Профиль дозы")
        if np.any(r["rad_dose"]>0): s.a4.set_yscale("log")
        
        # График сходимости (батчи автостопа)
        conv = r.get("convergence") or []
        if conv:
            ns = [h["n"] for h in conv]
            rel_pct = [h["rel"] * 100.0 for h in conv]
            s.a5.plot(ns, rel_pct, "o-", color="#58a6ff", lw=1.8, label="σ_отн дозы, %")
            tol = r.get("conv_tol")
            if tol:
                s.a5.axhline(tol * 100.0, ls="--", color="#f85149",
                             label=f"допуск {tol * 100:.1f}%")
            s.a5.set_xlabel("Накопленное N историй")
            s.a5.set_ylabel("Относительная погрешность, %")
            status = "достигнута" if r.get("converged") else "не достигнута"
            s.a5.set_title(f"Сходимость МК: {len(conv)} батч., {status}")
            s.a5.grid(alpha=0.3)
            s.a5.legend(fontsize=8)
            s.console(f"  Сходимость: батчей={len(conv)}, N={ns[-1]}, "
                      f"σ_отн={rel_pct[-1]:.2f}%, цель {tol*100 if tol else 0:.1f}% — {status}")
        else:
            s.a5.text(0.5, 0.5, "Автостоп выключен\nзадайте «Допуск сходимости» > 0 %",
                      ha="center", va="center", color="#8b949e",
                      transform=s.a5.transAxes, fontsize=11)
            s.a5.set_title("Сходимость МК")
        s.canvas1.draw(); s.canvas2.draw(); s.canvas3.draw(); s.canvas4.draw(); s.canvas5.draw()
        
        # --- ЗАПОЛНЕНИЕ ТАБЛИЦЫ ДАННЫХ ---
        table_data = []
        # Берем каждую N-ю точку для таблицы, чтобы не перегружать
        step = max(1, len(r["r"]) // 20)
        for i in range(0, len(r["r"]), step):
            table_data.append([f"{r['r'][i]:.2f}", f"{r['rad_dose'][i]:.3e} Гр", "Профиль"])
        
        # Добавляем общую инфу в начало
        table_data.insert(0, ["ИТОГ:", f"Доза: {r['dose_detector']:.3e}", "Гр/ч"])
        table_data.insert(1, ["БУГЕР:", f"{sim_escape:.4f}", f"Теория: {theor_escape:.4f}"])
        table_data.insert(2, ["ГЕОМЕТРИЯ:", str(r.get("geom", "")),
                              f"H={r.get('H', 0):.2f} см, источник={r.get('source_shape', 'point')}"])
        if conv:
            rows = [f"N={h['n']}: σ={h['rel']*100:.2f}% (батч {h['batch']})" for h in conv]
            for i, txt in enumerate(rows[:10]):
                table_data.insert(3 + i, ["СХОДИМОСТЬ:", txt,
                                          "цель достигнута" if r.get("converged") else "цель не достигнута"])
        s.result_table.set_data(table_data)
        
        # --- ОТПРАВКА В DISCORD (Красивая таблица) ---
        parent_main = s.window()
        if hasattr(parent_main, 'rad_webhook') and parent_main.rad_webhook:
            fields = [
                {"name": "☢️ Изотоп", "value": f"`{s.sel_iso}`", "inline": True},
                {"name": "⏱️ Время", "value": f"`{r.get('elapsed_time', 0):.2f} сек`", "inline": True},
                {"name": "📊 Доза (детектор)", "value": f"`{r['dose_detector']:.3e} Гр/ч`", "inline": False},
                {"name": "🌫️ Фото/Комптон/Пары", "value": f"{r['nph']} / {r['nco']} / {r['npa']}", "inline": True},
                {"name": "🛡️ Бугер (модель/теория)", "value": f"{r['nlk_uncoll']/r['n']:.4f} / {r['theor_escape']:.4f}", "inline": True}
            ]
            send_discord_notification(parent_main.rad_webhook, "Гамма-расчет завершен", f"Расчет в материале `{s.sel_mat}` успешно завершен.", fields=fields)
        
        # --- ЛОГИРОВАНИЕ В СТАТИСТИКУ ---
        elapsed_total = r.get("elapsed_time", r.get("elapsed_mc", 0.0))
        params_log = dict(getattr(s, "_run_params", {}) or {
            "материал": s.sel_mat, "изотоп": s.sel_iso,
            "историй": r.get("n", s.sp_n.value()), "seed": s.sp_seed.value(),
            "геометрия": r.get("geom", ""),
        })
        result_log = {
            "time": elapsed_total,
            "summary": f"Доза: {r['dose_detector']:.3e} Гр/ч; пропускание {sim_escape:.4f}",
            "dose_detector": float(r["dose_detector"]),
            "dose_avg": float(r["dose_avg"]),
            "rel": float(r.get("rel", 0.0)),
            "transmission": float(sim_escape),
            "theor_escape": float(theor_escape),
            "geom": r.get("geom"),
            "R": float(r.get("R", 0.0)),
            "H": float(r.get("H", 0.0)),
            "source_shape": r.get("source_shape"),
            "source_radius": float(r.get("source_radius", 0.0)),
            "converged": r.get("converged"),
            "conv_tol": r.get("conv_tol"),
            "n_batches": r.get("n_batches"),
            "convergence": conv,
            "nph": int(r.get("nph", 0)), "nco": int(r.get("nco", 0)),
            "npa": int(r.get("npa", 0)),
            "app_version": APP_VERSION,
        }
        log_calculation("Гамма", params_log, result_log,
                        seed=int(s.sp_seed.value()), n_hist=int(r.get("n", s.sp_n.value())),
                        elapsed=float(elapsed_total or 0.0))

    # Метод для разворота текущей активной вкладки
    def popout_current_tab(s):
        idx = s.plot_tabs.currentIndex()
        figs = [s.fig1, s.fig2, s.fig3, s.fig4]
        titles = ["Спектр источника", "Спектр утечки", "2D Карта", "Профиль дозы"]
        PopOutDialog(figs[idx], titles[idx], s).exec()

    def show_coll_hist(s):
        if not s.res: return
        fig = Figure(figsize=(8, 6), tight_layout=True); ax = fig.add_subplot(111)
        ax.bar(np.arange(len(s.res["coll_hist"])), s.res["coll_hist"], color="teal"); ax.set_title("Гистограмма столкновений")
        win = QtWidgets.QDialog(s); win.setWindowTitle("Гистограмма столкновений"); win.resize(800, 600)
        canvas = FigureCanvas(fig); layout = QtWidgets.QVBoxLayout(win); layout.addWidget(canvas); canvas.draw(); win.exec()
        
    def show_polar_hist(s):
        if not s.res: return
        fig = Figure(figsize=(8, 8), tight_layout=True); ax = fig.add_subplot(111, projection='polar')
        ax.set_rlabel_position(225) 
        hist = s.res["theta_hist"]; angles = np.arccos((np.arange(90) + 0.5) / 45 - 1); ax.bar(angles, hist, width=np.pi/90, color="darkred")
        win = QtWidgets.QDialog(s); win.setWindowTitle("Полярная диаграмма рассеяния"); win.resize(800, 800)
        canvas = FigureCanvas(fig); layout = QtWidgets.QVBoxLayout(win); layout.addWidget(canvas); canvas.draw(); win.exec()
        
    def run_attenuation(s):
        s.att_res = None; mat = P.make_gamma_mat(s.sel_mat); spec = P.ISOTOPES[s.sel_iso]["lines"]; thick = np.linspace(0, 20, 11)
        s.w_att = AttenuationWorker(mat, spec, 10000, thick); s.w_att.done.connect(s.show_attenuation_plot); s.w_att.start()
        
    def show_attenuation_plot(s, results):
        s.att_res = results
        fig = Figure(figsize=(8, 6), tight_layout=True); ax = fig.add_subplot(111)
        x = [r[0] for r in results]; ax.plot(x, [r[1] for r in results], 'o-', label='Модель'); ax.plot(x, [r[2] for r in results], '--', color='red', label='Теория')
        ax.set_yscale("log"); ax.legend(); ax.grid(alpha=0.3); ax.set_xlabel("Толщина слоя, см"); ax.set_ylabel("Относительная интенсивность $I/I_0$")
        win = QtWidgets.QDialog(s); win.setWindowTitle("Закон Бугера"); win.resize(800, 600)
        canvas = FigureCanvas(fig); layout = QtWidgets.QVBoxLayout(win); layout.addWidget(canvas); canvas.draw(); win.exec()
        
    def show_slice(s):
        if not s.res: return s.console("[ВИЗУАЛИЗАЦИЯ] Сначала выполните расчет!")
        dlg = SliceDialog(s.res["grid"], s.res["R"], s.res["geom"], s); dlg.exec()
        
    def export_data(s):
        if not s.res: return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(s, "Сохранить", "report", "HTML (*.html);;JSON (*.json);;CSV (*.csv);;NumPy (*.npy)")
        if not path: return
        try:
            if path.endswith('.csv'): np.savetxt(path, np.column_stack((s.res["r"], s.res["rad_dose"])), delimiter=";", header="r;dose")
            elif path.endswith('.npy'): np.save(path, s.res["grid"]); s.console("[ЭКСПОРТ] Матрица сохранена в .npy")
            elif path.endswith('.json'):
                with open(path, "w", encoding="utf-8") as f: json.dump(make_json_serializable(s.res), f)
            elif path.endswith('.html'):
                # Для HTML используем первый график (или можно собрать все 4)
                img_main = fig_to_base64(s.fig4) # Профиль дозы самый показательный
                html = f"<html><body><h1>Отчет</h1><img src='data:image/png;base64,{img_main}'></body></html>"
                with open(path, "w", encoding="utf-8") as f: f.write(html)
            s.console(f"[ЭКСПОРТ] Сохранено в {path}")
        except Exception as e: s.console(f"[ЭКСПОРТ] ОШИБКА: {e}")       
        
    def export_pdf(s):
        if not s.res: return s.console("[PDF] Сначала выполните расчет!")
        try:
            r = s.res
            conv = r.get("convergence") or []
            figures = [
                ("Спектр источника", fig_to_png_bytes(s.fig1)),
                ("Спектр утечки", fig_to_png_bytes(s.fig2)),
                ("2D карта поглощённой энергии", fig_to_png_bytes(s.fig3)),
                ("Профиль дозы", fig_to_png_bytes(s.fig4)),
            ]
            if conv:
                figures.append(("Сходимость МК", fig_to_png_bytes(s.fig5)))
            params = dict(getattr(s, "_run_params", {}) or {})
            if not params:
                params = {
                    "Материал": s.sel_mat, "Изотоп": s.sel_iso,
                    "Геометрия": r.get("geom"),
                    "Историй": r.get("n", s.sp_n.value()),
                    "Seed": s.sp_seed.value(),
                }
            params["Версия"] = APP_VERSION
            result = {
                "Доза (детектор)": f"{r['dose_detector']:.6e} Гр/ч-ца",
                "Средняя доза": f"{r['dose_avg']:.6e} Гр/ч-ца",
                "Относительная погрешность σ": f"{r.get('rel', 0.0) * 100:.2f}%",
                "Пропускание МК": f"{r['nlk_uncoll'] / max(r['n'], 1):.4f}",
                "Теория Бугера": f"{r.get('theor_escape', 0.0):.4f}",
                "Фото/Комптон/пары": f"{r.get('nph', 0)} / {r.get('nco', 0)} / {r.get('npa', 0)}",
                "Размер сетки": list(np.asarray(r.get("grid")).shape),
                "Макро μ, см⁻¹": float(r.get("mu", 0.0)),
                "HVL, см": float(r.get("hvl", 0.0)),
                "Сходимость": ("да, батчей " + str(r.get("n_batches"))) if r.get("converged")
                               else ("нет" if r.get("converged") is False else "автостоп выключен"),
                "Время, с": float(r.get("elapsed_time", r.get("elapsed_mc", 0.0))),
                "convergence": conv,
            }
            notes = ("Расчёт выполнен методом Монте-Карло (Prometheus Core). "
                     "Эталоны: NIST XCOM, NIST PSTAR/ESTAR, ICRP-107.")
            path = generate_pdf_report(parent=s, title="Гамма-модуль", params_dict=params,
                                       img_buf=None, filename="gamma_report.pdf",
                                       result=result, figures=figures, notes=notes)
            if path: s.console(f"[ОТЧЁТ] Сохранён: {path}")
        except Exception as e:
            s.console(f"[PDF] ОШИБКА: {e}")

    def run_error_estimation(s):
        if not s.res: return s.console("[ПОГРЕШНОСТЬ] Сначала выполните базовый расчет!")
        s.console("[ПОГРЕШНОСТЬ] Запуск серии из 5 расчетов с разными Seed...")
        
        class ErrorWorker(QtCore.QThread):
            done = QtCore.Signal(list)
            def run(self):
                import physics as P
                doses = []
                for i in range(5):
                    p = s.p.copy()
                    p["seed"] = s.sp_seed.value() + i * 100
                    p["n_hist"] = 10000
                    res = P.gamma_mc(**p)
                    if res: doses.append(res["dose_detector"])
                self.done.emit(doses)
                
        s.err_worker = ErrorWorker()
        
        def show_plot(doses):
            import numpy as np
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
            
            fig = Figure(figsize=(8, 6), tight_layout=True)
            ax = fig.add_subplot(111)
            ax.plot(range(1, 6), doses, 'o-', color='crimson', label='Доза (детектор)')
            
            mean_dose = np.mean(doses)
            std_dose = np.std(doses)
            rel_err = (std_dose / mean_dose) * 100 if mean_dose > 0 else 0
            
            ax.axhline(mean_dose, color='black', linestyle='--', label=f'Среднее: {mean_dose:.3e}')
            ax.fill_between(range(1, 6), mean_dose - std_dose, mean_dose + std_dose, color='gray', alpha=0.3, label=f'±σ (σ={rel_err:.1f}%)')
            
            ax.set_title("Оценка статистической погрешности Монте-Карло")
            ax.set_xlabel("Номер прогона (разные Seed)")
            ax.set_ylabel("Доза, Гр/ч-ца")
            ax.legend()
            ax.grid(alpha=0.3)
            
            win = QtWidgets.QDialog(s); win.setWindowTitle("Статистическая погрешность Монте-Карло"); win.resize(800, 600)
            canvas = FigureCanvas(fig); layout = QtWidgets.QVBoxLayout(win)
            layout.addWidget(canvas); canvas.draw(); win.exec()
            s.console(f"[ПОГРЕШНОСТЬ] Результаты: Среднее={mean_dose:.3e}, Отклонение={rel_err:.2f}%")
            
        s.err_worker.done.connect(show_plot)
        s.err_worker.start()



class ChargedTab(QtWidgets.QWidget):
    def __init__(s, console):
        super().__init__(); s.console=console; s.res=None; s.sel_mat = "вода"; s.lat_dlg = None
        root=QtWidgets.QVBoxLayout(s); splitter=QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal); root.addWidget(splitter)
        p=QtWidgets.QWidget(); fl=QtWidgets.QFormLayout(p)
        s.cb_p=QtWidgets.QComboBox(); s.cb_p.addItems(P.PARTICLES.keys()); s.cb_mode = QtWidgets.QComboBox(); s.cb_mode.addItems(["База данных", "Ручной ввод"]); s.cb_mode.currentIndexChanged.connect(s.toggle_mode)
        btn_style = "background-color: #2b2b2b; color: #ffffff; text-align: left; padding-left: 10px; border: 1px solid #555555; border-radius: 4px;"
        s.btn_mat = QtWidgets.QPushButton("вода"); s.btn_mat.setStyleSheet(btn_style); s.btn_mat.clicked.connect(s.select_material)
        s.lbl_mat_info = QtWidgets.QLabel("Z: -, A: -, rho: -"); s.lbl_mat_info.setStyleSheet("color: #888888; font-size: 11px; font-style: italic;")
        s.lbl_Z = QtWidgets.QLabel("Z"); s.lbl_A = QtWidgets.QLabel("A"); s.lbl_rho = QtWidgets.QLabel("rho"); s.lbl_I = QtWidgets.QLabel("I")
        s.sp_Z = QtWidgets.QDoubleSpinBox(); s.sp_Z.setRange(1, 100); s.sp_Z.setValue(7.42)
        s.sp_A = QtWidgets.QDoubleSpinBox(); s.sp_A.setRange(1, 300); s.sp_A.setValue(18.015)
        s.sp_rho = QtWidgets.QDoubleSpinBox(); s.sp_rho.setRange(0.001, 30); s.sp_rho.setValue(1.0); s.sp_rho.setDecimals(3)
        s.sp_I = QtWidgets.QDoubleSpinBox(); s.sp_I.setRange(1, 1000); s.sp_I.setValue(75.0)
        s.sp_E=QtWidgets.QDoubleSpinBox(); s.sp_E.setRange(0.01,1000); s.sp_E.setValue(100.0); s.sp_E.setDecimals(3)
        b=QtWidgets.QPushButton("▶ Рассчитать"); b.clicked.connect(s.run); b.setStyleSheet("background:#1565c0;color:white;padding:6px;")
        s.chk_overlay = QtWidgets.QCheckBox("Наложение"); s.btn_clear = QtWidgets.QPushButton("Очистить"); s.btn_clear.clicked.connect(s.clear_plots)
        fl.addRow("Частица",s.cb_p); fl.addRow("Режим", s.cb_mode); fl.addRow("Материал",s.btn_mat); fl.addRow("", s.lbl_mat_info); fl.addRow(s.lbl_Z, s.sp_Z); fl.addRow(s.lbl_A, s.sp_A); fl.addRow(s.lbl_rho, s.sp_rho); fl.addRow(s.lbl_I, s.sp_I); fl.addRow("Энергия",s.sp_E); fl.addRow(b); fl.addRow(s.chk_overlay); fl.addRow(s.btn_clear)
        
        # --- СЕТКА КНОПОК (2 колонки) ---
        btn_layout = QtWidgets.QGridLayout()
        
        btn_3d = QtWidgets.QPushButton("🚀 3D"); btn_3d.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_3d.clicked.connect(lambda: launch_3d_view(s.console, mode="charged", data=(s.a1.lines[0].get_xdata(), s.a1.lines[0].get_ydata()) if s.a1.lines else None))
        
        btn_sobp = QtWidgets.QPushButton("📈 SOBP"); btn_sobp.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_sobp.clicked.connect(s.run_sobp)

        btn_comp = QtWidgets.QPushButton("📊 Сравнить ЛПЭ"); btn_comp.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_comp.clicked.connect(s.run_comparison)
        
        btn_lat = QtWidgets.QPushButton("🌊 2D Пучок"); btn_lat.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_lat.clicked.connect(s.show_lateral)
        
        btn_pop = QtWidgets.QPushButton("🔍 Развернуть"); btn_pop.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_pop.clicked.connect(lambda: PopOutDialog(s.fig, "Заряженные частицы", s).exec())
        
        btn_pdf = QtWidgets.QPushButton("📄 PDF-отчет"); btn_pdf.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_pdf.clicked.connect(s.export_pdf)
        
        # Располагаем в сетку 3x2
        btn_layout.addWidget(btn_sobp, 0, 0)
        btn_layout.addWidget(btn_comp, 0, 1)
        
        btn_layout.addWidget(btn_lat, 1, 0)
        btn_layout.addWidget(btn_3d, 1, 1)
        
        btn_layout.addWidget(btn_pop, 2, 0)
        btn_layout.addWidget(btn_pdf, 2, 1)
        
        fl.addRow(btn_layout)
        splitter.addWidget(p)
        s.fig=Figure(figsize=(10,8),tight_layout=True); s.a1=s.fig.add_subplot(221); s.a2=s.fig.add_subplot(222); s.a3=s.fig.add_subplot(223); s.a4=s.fig.add_subplot(224)
        s.canvas=FigureCanvas(s.fig); g=QtWidgets.QWidget(); gl=QtWidgets.QVBoxLayout(g); s.toolbar_g = NavToolbar(s.canvas,s); gl.addWidget(s.toolbar_g); gl.addWidget(s.canvas); splitter.addWidget(g)
        splitter.setSizes([450, 800])
        s.toggle_mode(); s.update_mat_info()
    def toggle_mode(s):
        is_manual = (s.cb_mode.currentIndex() == 1); s.btn_mat.setVisible(not is_manual); s.lbl_mat_info.setVisible(not is_manual)
        for w in [s.lbl_Z, s.sp_Z, s.lbl_A, s.sp_A, s.lbl_rho, s.sp_rho, s.lbl_I, s.sp_I]: w.setVisible(is_manual)
    def select_material(s):
        dlg = SelectorDialog("Материал", P.CP_MAT, "material_charged", s)
        if dlg.exec(): s.sel_mat = dlg.list_widget.currentItem().text(); s.btn_mat.setText(s.sel_mat); s.update_mat_info()
    def update_mat_info(s):
        if s.sel_mat in P.CP_MAT:
            m = P.CP_MAT[s.sel_mat]; info = f"Z={m['Z']}, A={m['A']}, rho={m['rho']}"; 
            if "I" in m: info += f"\nI={m['I']} эВ"
            s.lbl_mat_info.setText(info)

    def run(s):
        pt=s.cb_p.currentText()
        mat = {"Z": s.sp_Z.value(), "A": s.sp_A.value(), "rho": s.sp_rho.value(), "I": s.sp_I.value(), "ZA": s.sp_Z.value()/s.sp_A.value()} if s.cb_mode.currentIndex() == 1 else P.CP_MAT[s.sel_mat]
        mat_name = "Ручной ввод" if s.cb_mode.currentIndex() == 1 else s.sel_mat
        
        T0=s.sp_E.value()
        import time as _t
        _t_start = _t.perf_counter()
        R, dep, de = P.csda(pt, T0, mat)
        _elapsed = _t.perf_counter() - _t_start
        
        wr = {"протон": 2.0, "альфа": 20.0, "дейтрон": 2.0, "электрон": 1.0}.get(pt, 1.0)
        try:
            _sp = P.sp_elec(T0, mat)[0] if pt == "электрон" else P.sp_heavy(T0, P.PARTICLES[pt][0], P.PARTICLES[pt][1], mat)
        except Exception:
            _sp = 0.0
        try:
            _sig = float(P.straggling_sigma(pt, T0, mat))
        except Exception:
            _sig = 0.0
        s._last = {
            "particle": pt, "mat_name": mat_name, "E": float(T0), "R": float(R),
            "dedx_MeV_cm": float(_sp), "sigma_cm": _sig,
            "wR": float(wr), "elapsed": float(_elapsed),
            "Z": mat.get("Z"), "A": mat.get("A"), "rho": mat.get("rho"),
            "I": mat.get("I"),
        }
        s.console(f"[ЗАРЯЖ] {pt} {T0} МэВ в {mat_name}: полный пробег={R:.3g} см, wR={wr:.0f}")
        
        if not s.chk_overlay.isChecked(): s.a1.clear(); s.a2.clear(); s.a3.clear(); s.a4.clear()
        color = {"протон": "crimson", "альфа": "darkgreen", "электрон": "blue", "дейтрон": "purple"}.get(pt, "black")
        s.a1.plot(dep,de,color=color); s.a1.set_title("dE/dx"); s.a2.plot(*P.range_vs_energy(pt,mat),color=color); s.a2.set_title("Пробег")
        s.a3.plot(dep, de, color=color); s.a3.fill_between(dep, de, color=color, alpha=0.3); s.a3.set_title("Кривая Брэгга")
        
        s.a4.set_title("Страгглинг (расчет...)"); s.a4.set_xlabel("Пробег, см"); s.a4.set_ylabel("Частота")
        s.canvas.draw()
        
        s.w_str = StragglingWorker(pt, T0, mat); s.w_str.done.connect(lambda ranges: s.draw_straggling(ranges, color)); s.w_str.start()
        # --- ОТПРАВКА В DISCORD ---
        parent_main = s.window()
        if hasattr(parent_main, 'rad_webhook') and parent_main.rad_webhook:
            fields = [
                {"name": "⚛️ Частица", "value": f"`{pt}`", "inline": True},
                {"name": "🛡️ Материал", "value": f"`{mat_name}`", "inline": True},
                {"name": "⚡ Энергия", "value": f"`{T0} МэВ`", "inline": True},
                {"name": "📏 Пробег", "value": f"`{R:.3g} см`", "inline": False}
            ]
            send_discord_notification(
                parent_main.rad_webhook, 
                "Расчет заряженных частиц", 
                f"Успешно рассчитан пробег.", 
                fields=fields
            )
        # --- ЛОГИРОВАНИЕ В СТАТИСТИКУ ---
        log_calculation(
            "Заряженные",
            {"частица": pt, "материал": mat_name, "энергия_МэВ": T0,
             "режим": s.cb_mode.currentText(), "Z": mat.get("Z"),
             "A": mat.get("A"), "rho": mat.get("rho"), "I": mat.get("I")},
            {"time": _elapsed, "summary": f"Пробег: {R:.3g} см",
             "range_cm": float(R), "dedx_MeV_cm": float(_sp),
             "straggling_sigma_cm": float(_sig), "wR": float(wr),
             "E_MeV": float(T0), "particle": pt, "material": mat_name,
             "app_version": APP_VERSION},
            elapsed=float(_elapsed), app_version=APP_VERSION,
        )
        
    def draw_straggling(s, ranges, color):
        s.a4.clear(); s.a4.hist(ranges, bins=15, color=color); s.a4.set_title("Страгглинг (разброс пробегов)")
        s.a4.set_xlabel("Пробег, см"); s.a4.set_ylabel("Частота")
        s.canvas.draw()
        s.console(f"[ЗАРЯЖ] Гистограмма страгглинга построена (50 прогонов МК).")

    def clear_plots(s): s.a1.clear(); s.a2.clear(); s.a3.clear(); s.a4.clear(); s.canvas.draw()

    def show_lateral(s):
        pt=s.cb_p.currentText()
        mat = {"Z": s.sp_Z.value(), "A": s.sp_A.value(), "rho": s.sp_rho.value(), "I": s.sp_I.value()} if s.cb_mode.currentIndex() == 1 else P.CP_MAT[s.sel_mat]
        T0=s.sp_E.value()
        s.console(f"[2D] Запуск симуляции латерального рассеяния для {pt} ({T0} МэВ)...")
        if s.lat_dlg is None: s.lat_dlg = LateralPlotDialog(s)
        s.w_lat = LateralWorker(pt, T0, mat); s.w_lat.done.connect(s.lat_dlg.update_plot); s.w_lat.start()
        s.lat_dlg.show()
    def export_pdf(s):
        last = getattr(s, "_last", None)
        if not last:
            return s.console("[ОТЧЁТ] Сначала выполните расчёт!")
        params = {
            "Частица": last["particle"],
            "Материал": last["mat_name"],
            "Энергия, МэВ": last["E"],
            "Z / A / ρ": f"{last['Z']} / {last['A']} / {last['rho']}",
            "I, эВ": last.get("I"),
            "Версия": APP_VERSION,
        }
        result = {
            "Полный пробег (CSDA)": f"{last['R']:.6g} см",
            "dE/dx при E₀": f"{last['dedx_MeV_cm']:.4g} МэВ/см",
            "Страгглинг σ_R (Бор)": f"{last['sigma_cm']:.4g} см",
            "wR (ICRU)": last["wR"],
            "Время расчёта": f"{last['elapsed']:.3f} с",
        }
        figures = [("Заряженные частицы: потери, пробег, Брэгг, страгглинг",
                    fig_to_png_bytes(s.fig))]
        notes = ("Эталоны: NIST PSTAR/ESTAR (тормозная способность и CSDA-пробеги), "
                 "формула Бора (страгглинг).")
        path = generate_pdf_report(s, "Заряженные частицы", params, None,
                                   "charged_report.pdf", result=result,
                                   figures=figures, notes=notes)
        if path: s.console(f"[ОТЧЁТ] Сохранён: {path}")

    def run_sobp(s):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        try:
            from scipy.ndimage import gaussian_filter1d
            from scipy.optimize import nnls
        except ImportError:
            return s.console("[ОШИБКА] Установите scipy: pip install scipy")

        if s.cb_mode.currentIndex() == 1:
            mat = {"Z": s.sp_Z.value(), "A": s.sp_A.value(), "rho": s.sp_rho.value(), "I": s.sp_I.value()}
        else:
            mat = P.CP_MAT[s.sel_mat]

        E_ref = max(s.sp_E.value(), 10.0)
        R_ref, _, _ = P.csda("протон", E_ref, mat)
        
        # Границы плато
        R_min = 0.50 * R_ref
        R_max = 0.90 * R_ref  # Чуть уменьшили, чтобы оставить место для спада

        E_grid = np.linspace(10, E_ref * 1.2, 100)
        R_grid = np.array([P.csda("протон", E, mat)[0] for E in E_grid])
        
        idx_min = np.argmin(np.abs(R_grid - R_min))
        
        # ФИКС: Ищем самый высокий пучок ЗА границей плато (на 5% дальше)
        R_high_target = R_max + 0.05 * R_ref
        idx_max = np.argmin(np.abs(R_grid - R_high_target))
        
        E_low = E_grid[idx_min]
        E_high = E_grid[idx_max]
        
        # 60 пучков
        energies = np.linspace(E_low, E_high, 60) 
        R_max_actual, _, _ = P.csda("протон", max(energies), mat)
        x_common = np.linspace(0, R_max_actual * 1.05, 1000)

        P_matrix = []
        for E in energies:
            R, dep, de = P.csda("протон", E, mat)
            
            if dep[0] > dep[-1]:
                dep = dep[::-1]
                de = de[::-1]

            de = np.abs(de)
            p99 = np.percentile(de, 99) if de.size else 0
            de_clipped = np.clip(de, 0, p99) if p99 > 0 else de

            dose_interp = np.interp(x_common, dep, de_clipped, left=0, right=0)
            dose_smooth = gaussian_filter1d(dose_interp, sigma=20) 
            
            if np.max(dose_smooth) > 0:
                dose_smooth = dose_smooth / np.max(dose_smooth)
            P_matrix.append(dose_smooth)

        P_matrix = np.array(P_matrix).T
        
        target = np.zeros_like(x_common)
        target[(x_common >= R_min) & (x_common <= R_max)] = 1.0

        # Отрезаем только зону плато для NNLS
        mask = (x_common >= R_min) & (x_common <= R_max)
        P_masked = P_matrix[mask]
        target_masked = target[mask]

        weights, _ = nnls(P_masked, target_masked)
        total_dose = P_matrix @ weights
        
        # ФИКС: Нормируем не по глобальному пику, а по среднему значению на плато
        # Это гарантирует, что полка ляжет ровно на 1.0
        plateau_mean = np.mean(total_dose[mask])
        if plateau_mean > 0:
            total_dose = total_dose / plateau_mean
        else:
            return s.console("[SOBP] Ошибка: NNLS вернул нули.")

        # Отрисовка
        fig = Figure(figsize=(9, 6), tight_layout=True)
        ax = fig.add_subplot(111)

        ax.plot(x_common, target, 'k--', alpha=0.5, label='Целевое плато')
        ax.axvspan(R_min, R_max, alpha=0.1, color='green')

        # Отрисовываем несколько пучков для наглядности
        for idx in [0, len(energies)//2, len(energies)-1]:
            if weights[idx] > 1e-4:
                ax.plot(x_common, P_matrix[:, idx] * weights[idx] / plateau_mean, 
                        '--', alpha=0.6, label=f'{energies[idx]:.0f} МэВ')

        ax.plot(x_common, total_dose, 'r-', lw=3, label='Итоговый SOBP')
        
        ax.set_title("Spread-Out Bragg Peak (Протонная терапия)")
        ax.set_xlabel("Глубина в воде, см")
        ax.set_ylabel("Относительная доза")
        ax.legend(loc='upper left')
        ax.grid(alpha=0.3)
        ax.set_ylim(0, 1.2)
        ax.set_xlim(0, R_max_actual * 1.05)

        win = QtWidgets.QDialog(s); win.setWindowTitle("SOBP"); win.resize(900, 600)
        canvas = FigureCanvas(fig)
        QtWidgets.QVBoxLayout(win).addWidget(canvas)
        canvas.draw()
        win.exec()

    def run_comparison(s):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        
        s.console("[ЗАРЯЖ] Сравнение тормозных способностей (протон vs электрон)...")
        mat = {"Z": s.sp_Z.value(), "A": s.sp_A.value(), "rho": s.sp_rho.value(), "I": s.sp_I.value()} if s.cb_mode.currentIndex() == 1 else P.CP_MAT[s.sel_mat]
        
        E_arr = np.logspace(0, 2.3, 100) # От 1 до 200 МэВ
        proton_dedx = [P.sp_heavy(E, P.MP, 1, mat) for E in E_arr]
        elec_dedx = [P.sp_elec(E, mat)[0] for E in E_arr]
        
        fig = Figure(figsize=(8, 6), tight_layout=True)
        ax = fig.add_subplot(111)
        
        ax.plot(E_arr, proton_dedx, color='crimson', lw=2, label='Протон (Бете-Блох)')
        ax.plot(E_arr, elec_dedx, color='blue', lw=2, label='Электрон (Berger-Seltzer)')
        
        ax.set_title(f"Сравнение тормозных способностей (материал: {s.sel_mat})")
        ax.set_xlabel("Энергия, МэВ")
        ax.set_ylabel("dE/dx, МэВ/см")
        ax.set_xscale("log"); ax.set_yscale("log")
        ax.legend(); ax.grid(alpha=0.3, which="both")
        
        win = QtWidgets.QDialog(s); win.setWindowTitle("Сравнение ЛПЭ"); win.resize(800, 600)
        canvas = FigureCanvas(fig); layout = QtWidgets.QVBoxLayout(win)
        layout.addWidget(canvas); canvas.draw(); win.exec()

class ResultTableWidget(QtWidgets.QTableWidget):
    def __init__(self, headers):
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(headers)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setStyleSheet("""
            QTableWidget {
                background-color: #0d1117;
                color: #c9d1d9;
                gridline-color: #30363d;
                border: 1px solid #30363d;
                font-family: Consolas;
            }
            QHeaderView::section {
                background-color: #161b22;
                color: #8b949e;
                border: 1px solid #30363d;
                font-weight: bold;
            }
        """)

    def set_data(self, data_list):
        self.setRowCount(0)
        for row_idx, row_data in enumerate(data_list):
            self.insertRow(row_idx)
            for col_idx, val in enumerate(row_data):
                item = QtWidgets.QTableWidgetItem(str(val))
                item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                self.setItem(row_idx, col_idx, item)
class ModeratorWorker(QtCore.QThread):
    done = QtCore.Signal(list)
    msg = QtCore.Signal(str)

    def __init__(s, base_cfg, materials, colors, labels):
        super().__init__()
        s.base_cfg = base_cfg
        s.materials = materials
        s.colors = colors
        s.labels = labels

    def run(s):
        results = []
        for mat, color, label in zip(s.materials, s.colors, s.labels):
            s.msg.emit(f"[НЕЙТРОНЫ] Расчет для материала: {mat}...")
            cfg = s.base_cfg.copy()
            cfg["material"] = mat
            try:
                # Если Docker выбран, используем его, иначе WSL
                if s.engine == "docker":
                    res = P.run_neutrons_docker(cfg, s.msg.emit)
                else:
                    res = P.run_neutrons_wsl(cfg, s.msg.emit)
                    
                st = res["stats"]
                E = st.get("spectrum_E", [])
                flux = st.get("spectrum_flux", [])
                if E and flux:
                    results.append((E, flux, color, label))
            except Exception as e:
                s.msg.emit(f"[НЕЙТРОНЫ] Ошибка для {mat}: {e}")
        s.done.emit(results)

class SweepWorker(QtCore.QThread):
    done = QtCore.Signal(list, dict)
    fail = QtCore.Signal(str)
    prog = QtCore.Signal(int, float) # (номер итерации, прогресс)

    def __init__(s, mat_name, iso_name, t_start, t_end, t_step, n_hist):
        super().__init__()
        s.mat_name = mat_name; s.iso_name = iso_name
        s.t_start = t_start; s.t_end = t_end; s.t_step = t_step
        s.n_hist = n_hist

    def run(s):
        try:
            mat = P.make_gamma_mat(s.mat_name)
            spec = P.ISOTOPES[s.iso_name]["lines"]
            weights = [line[1] for line in spec]
            w_sum = sum(weights)
            if w_sum > 0:
                mean_E = sum(line[0] * line[1] for line in spec) / w_sum
            else:
                mean_E = float(np.mean([line[0] for line in spec]))
            mu_macro = mat.macro(max(mean_E, mat.Emin))

            thicknesses = np.arange(s.t_start, s.t_end + s.t_step / 2, s.t_step)
            if len(thicknesses) > 200:
                thicknesses = thicknesses[:200]
            results = []
            total = max(len(thicknesses), 1)
            for i, thick in enumerate(thicknesses):
                s.prog.emit(i, i / total)
                res = P.gamma_mc(mat=mat, R=float(thick), spec_lines=spec,
                                 n_hist=s.n_hist, geom="slab",
                                 layers=[(mat, float(thick))])
                if res:
                    n = int(res.get("n", 0))
                    k = int(res.get("nlk_uncoll", 0))
                    t_mc = (k / n) if n > 0 else 0.0
                    # Биномиальная стандартная погрешность оценки пропускания
                    sigma = math.sqrt(max(t_mc * (1.0 - t_mc), 0.0) / n) if n > 0 else 0.0
                    t_th = float(np.exp(-mu_macro * float(thick)))
                    results.append({
                        "thick": float(thick),
                        "mc": float(t_mc),
                        "sigma": float(sigma),
                        "theory": t_th,
                        "mu": float(mu_macro),
                        "dose": float(res.get("dose_detector", 0.0) or 0.0),
                    })
            s.done.emit(results, {"mat": s.mat_name, "iso": s.iso_name,
                                  "n_hist": s.n_hist})
        except Exception as e:
            s.fail.emit(f"{type(e).__name__}: {e}")


class SweepTab(QtWidgets.QWidget):
    COLORS = ["#f85149", "#58a6ff", "#3fb950", "#d2a8ff", "#ffa657", "#79c0ff", "#56d364"]

    def __init__(s, console):
        super().__init__(); s.console = console; s.w = None
        s.curves = {}          # mat -> {"results": [...], "iso": ..., "n_hist": ...}
        s.compare_mode = False
        s._pending_compare = False
        root = QtWidgets.QVBoxLayout(s)
        
        main_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        root.addWidget(main_splitter)

        # --- Левая панель (Настройки) ---
        p = QtWidgets.QWidget(); fl = QtWidgets.QFormLayout(p)
        
        s.btn_mat = QtWidgets.QPushButton("lead"); s.btn_mat.clicked.connect(s.select_mat)
        s.btn_iso = QtWidgets.QPushButton("Cs-137"); s.btn_iso.clicked.connect(s.select_iso)
        
        s.sp_start = QtWidgets.QDoubleSpinBox(); s.sp_start.setRange(0.1, 100); s.sp_start.setValue(1.0)
        s.sp_end = QtWidgets.QDoubleSpinBox(); s.sp_end.setRange(0.2, 100); s.sp_end.setValue(10.0)
        s.sp_step = QtWidgets.QDoubleSpinBox(); s.sp_step.setRange(0.1, 10); s.sp_step.setValue(1.0)
        s.sp_n = QtWidgets.QSpinBox(); s.sp_n.setRange(1000, 1_000_000); s.sp_n.setValue(50000)
        s.sp_n.setGroupSeparatorShown(True)

        s.chk_err = QtWidgets.QCheckBox("Показывать погрешность 1σ")
        s.chk_err.setChecked(True)
        s.chk_err.toggled.connect(lambda *_: s.redraw())

        s.btn_run = QtWidgets.QPushButton("▶ Запустить Sweep")
        s.btn_run.setStyleSheet("background:#1565c0;color:white;font-weight:bold;padding:6px;")
        s.btn_run.clicked.connect(s.run)

        s.btn_add = QtWidgets.QPushButton("➕ Добавить материал в сравнение")
        s.btn_add.setStyleSheet("padding:6px;")
        s.btn_add.setToolTip("Запустить расчёт для выбранного материала и наложить кривую на текущий график")
        s.btn_add.clicked.connect(s.run_compare)

        s.btn_clear = QtWidgets.QPushButton("🗑 Очистить сравнение")
        s.btn_clear.setStyleSheet("padding:6px;")
        s.btn_clear.clicked.connect(s.clear_curves)

        s.btn_csv = QtWidgets.QPushButton("💾 Экспорт CSV")
        s.btn_csv.setStyleSheet("padding:6px;")
        s.btn_csv.clicked.connect(s.export_csv)

        s.btn_png = QtWidgets.QPushButton("🖼 Экспорт PNG")
        s.btn_png.setStyleSheet("padding:6px;")
        s.btn_png.clicked.connect(s.export_png)

        s.btn_report = QtWidgets.QPushButton("📄 Отчёт (PDF/HTML/CSV)")
        s.btn_report.setStyleSheet("padding:6px;")
        s.btn_report.clicked.connect(s.export_report)
        
        s.pbar = QtWidgets.QProgressBar(); s.pbar.setValue(0)
        s.lbl_stats = QtWidgets.QLabel("Ожидание расчета...")
        s.lbl_stats.setStyleSheet("font-weight: bold; color: #58a6ff; font-size: 14px; padding: 10px; background: #161b22; border-radius: 6px;")
        s.lbl_stats.setWordWrap(True)
        
        fl.addRow("Материал:", s.btn_mat)
        fl.addRow("Изотоп:", s.btn_iso)
        fl.addRow("Толщина от (см):", s.sp_start)
        fl.addRow("Толщина до (см):", s.sp_end)
        fl.addRow("Шаг (см):", s.sp_step)
        fl.addRow("Историй на шаг:", s.sp_n)
        fl.addRow(s.chk_err)
        fl.addRow(s.btn_run)
        fl.addRow(s.btn_add)
        fl.addRow(s.btn_clear)
        fl.addRow(s.btn_csv)
        fl.addRow(s.btn_png)
        fl.addRow(s.btn_report)
        fl.addRow(s.pbar)
        fl.addRow(s.lbl_stats)
        
        # --- Правая панель (График + Таблица) ---
        right_widget = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right_widget)
        
        s.fig = Figure(figsize=(8, 6), tight_layout=True)
        s.canvas = FigureCanvas(s.fig)
        
        s.table = QtWidgets.QTableWidget()
        s.table.setColumnCount(6)
        s.table.setHorizontalHeaderLabels([
            "Толщина (см)", "Материал", "Пропускание МК (%)",
            "σ (1σ), %", "Теория (%)", "Отклонение (%)"
        ])
        s.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        
        right_layout.addWidget(s.canvas)
        right_layout.addWidget(s.table)
        
        main_splitter.addWidget(p)
        main_splitter.addWidget(right_widget)
        main_splitter.setSizes([350, 800])
        
        s.sel_mat = "lead"; s.sel_iso = "Cs-137"

    def select_mat(s):
        dlg = SelectorDialog("Материал", P.GAMMA_MATS, "material_gamma", s)
        if dlg.exec():
            sel = dlg.list_widget.currentItem()
            if sel: s.sel_mat = sel.text(); s.btn_mat.setText(s.sel_mat)

    def select_iso(s):
        dlg = SelectorDialog("Изотоп", P.ISOTOPES, "isotope", s)
        if dlg.exec():
            sel = dlg.list_widget.currentItem()
            if sel: s.sel_iso = sel.text(); s.btn_iso.setText(s.sel_iso)

    def _set_busy(s, busy):
        for b in (s.btn_run, s.btn_add, s.btn_clear, s.btn_csv, s.btn_png,
                  getattr(s, "btn_report", None)):
            if b is not None:
                b.setEnabled(not busy)

    def run(s):
        s._pending_compare = False
        s._launch()

    def run_compare(s):
        s._pending_compare = True
        s._launch()

    def _launch(s):
        if s.w and s.w.isRunning(): return
        if s.sp_end.value() < s.sp_start.value():
            s.lbl_stats.setText("Ошибка: толщина «до» меньше толщины «от».")
            return
        s._set_busy(True); s.pbar.setValue(0)
        mode = "сравнение" if s._pending_compare else "серия"
        import time as _t
        s._t0 = _t.perf_counter()
        s._launch_info = {
            "материал": s.sel_mat, "изотоп": s.sel_iso,
            "толщина_от_см": float(s.sp_start.value()),
            "толщина_до_см": float(s.sp_end.value()),
            "шаг_см": float(s.sp_step.value()),
            "историй_на_шаг": int(s.sp_n.value()),
            "режим": mode,
        }
        s.lbl_stats.setText(f"Идёт расчет ({mode}): {s.sel_mat} / {s.sel_iso}...")
        s.console(f"[SWEEP] Запуск серии расчетов для {s.sel_mat} ({s.sel_iso})...")
        s.w = SweepWorker(s.sel_mat, s.sel_iso, s.sp_start.value(), s.sp_end.value(),
                          s.sp_step.value(), s.sp_n.value())
        s.w.prog.connect(lambda i, p: s.pbar.setValue(int(p * 100)))
        s.w.done.connect(s.on_done)
        s.w.fail.connect(s.on_fail)
        s.w.start()

    def on_fail(s, err):
        s._set_busy(False); s.pbar.setValue(0)
        s.lbl_stats.setText(f"Ошибка расчёта: {err}")
        s.console(f"[SWEEP] ОШИБКА: {err}")
        elapsed = 0.0
        if hasattr(s, "_t0"):
            import time as _t
            elapsed = _t.perf_counter() - s._t0
        try:
            log_calculation(
                "Sweep", dict(getattr(s, "_launch_info", {}) or
                              {"материал": s.sel_mat, "изотоп": s.sel_iso}),
                {"time": elapsed, "summary": f"Ошибка: {err[:200]}",
                 "error": err, "app_version": APP_VERSION},
                status="error", elapsed=elapsed, app_version=APP_VERSION,
            )
        except Exception:
            pass

    def on_done(s, results, meta):
        s._set_busy(False); s.pbar.setValue(100)
        if not results:
            s.lbl_stats.setText("Расчёт не дал результатов.")
            return
        import time as _t
        elapsed = _t.perf_counter() - s._t0 if hasattr(s, "_t0") else 0.0
        mat = meta["mat"]
        if not s._pending_compare:
            s.curves = {}
        s.curves[mat] = {
            "results": results,
            "iso": meta.get("iso", s.sel_iso),
            "n_hist": meta.get("n_hist", s.sp_n.value()),
        }
        s._pending_compare = False
        s._last_elapsed = elapsed
        s._last_meta = dict(meta)
        s.console(f"[SWEEP] Расчет завершен: {mat} ({len(results)} точек) за {elapsed:.2f} с.")
        s.redraw()
        # --- ЛОГИРОВАНИЕ В ЖУРНАЛ ---
        try:
            ref = results[-1]
            dev = max(abs(r["mc"] - r["theory"]) / r["theory"] * 100.0
                      for r in results if r["theory"] > 0)
            rows_log = [
                {"thick": r["thick"], "mc": r["mc"], "sigma": r["sigma"],
                 "theory": r["theory"], "mu": r["mu"], "dose": r.get("dose")}
                for r in results
            ]
            params_log = dict(getattr(s, "_launch_info", {}) or
                              {"материал": mat, "изотоп": meta.get("iso")})
            result_log = {
                "time": elapsed,
                "summary": (f"{mat}/{meta.get('iso')}: {len(results)} точек, "
                            f"макс. откл. {dev:.2f}%"),
                "material": mat, "isotope": meta.get("iso"),
                "points": rows_log, "thicknesses": [r["thick"] for r in results],
                "mu": results[0]["mu"],
                "hvl_cm": math.log(2) / results[0]["mu"] if results[0]["mu"] > 0 else 0.0,
                "tvl_cm": math.log(10) / results[0]["mu"] if results[0]["mu"] > 0 else 0.0,
                "max_deviation_pct": dev,
                "app_version": APP_VERSION,
            }
            log_calculation("Sweep", params_log, result_log,
                            elapsed=elapsed, app_version=APP_VERSION)
        except Exception as exc:
            s.console(f"[SWEEP] Не удалось записать в журнал: {exc}")

    def export_report(s):
        if not s.curves:
            return s.console("[SWEEP] Нет данных для отчёта.")
        params = {"Версия": APP_VERSION}
        result = {}
        for mat_name, curve in s.curves.items():
            iso = curve.get("iso", "")
            res = curve.get("results", [])
            if not res:
                continue
            mu = res[0].get("mu", 0.0)
            devs = [abs(r["mc"] - r["theory"]) / r["theory"] * 100.0
                    for r in res if r["theory"] > 0]
            params[f"{mat_name} ({iso})"] = f"{len(res)} точек, N={curve.get('n_hist')}"
            result[f"{mat_name}: μ / HVL / TVL"] = (
                f"{mu:.4f} см⁻¹ / {math.log(2)/mu if mu > 0 else 0:.2f} см / "
                f"{math.log(10)/mu if mu > 0 else 0:.2f} см"
            )
            result[f"{mat_name}: макс. откл. от Бугера"] = (
                f"{max(devs):.2f}%" if devs else "—"
            )
            result[f"{mat_name}: точки"] = [
                {"x_cm": r["thick"], "mc_pct": round(r["mc"] * 100, 4),
                 "sigma_pct": round(r["sigma"] * 100, 4),
                 "theory_pct": round(r["theory"] * 100, 4)}
                for r in res
            ]
        figures = [("Параметрический анализ ослабления", fig_to_png_bytes(s.fig))]
        notes = ("Сравнение Монте-Карло с законом Бугера I=I₀·exp(-μx); "
                 "эталон — NIST XCOM.")
        path = generate_pdf_report(
            s, "Параметрический анализ (Sweep)", params, None,
            "sweep_report.pdf", result=result, figures=figures, notes=notes)
        if path:
            s.console(f"[ОТЧЁТ] Сохранён: {path}")

    def clear_curves(s):
        s.curves = {}
        s.table.setRowCount(0)
        s.fig.clear()
        s.canvas.draw()
        s.lbl_stats.setText("Ожидание расчета...")
        s.pbar.setValue(0)

    def redraw(s):
        s.fig.clear()
        if not s.curves:
            s.canvas.draw()
            return
        ax1 = s.fig.add_subplot(121)
        ax2 = s.fig.add_subplot(122)
        show_err = s.chk_err.isChecked()

        all_rows = []
        summary_parts = []
        for idx, (mat_name, curve) in enumerate(s.curves.items()):
            res = curve["results"]
            color = s.COLORS[idx % len(s.COLORS)]
            x = np.array([r["thick"] for r in res])
            y_mc = np.array([r["mc"] for r in res]) * 100.0
            y_th = np.array([r["theory"] for r in res]) * 100.0
            sig = np.array([r["sigma"] for r in res]) * 100.0
            mu = res[0]["mu"]
            iso = curve.get("iso", "")

            label = f"{mat_name} ({iso})"
            # Точки МК + погрешность 1σ
            if show_err and np.any(sig > 0):
                yerr_low = np.minimum(sig, np.maximum(y_mc * 0.95, 0.0))
                ax1.errorbar(x, np.maximum(y_mc, 1e-4), yerr=[yerr_low, sig],
                             fmt='o-', color=color, capsize=3, label=label,
                             linewidth=1.6, markersize=4)
            else:
                ax1.plot(x, np.maximum(y_mc, 1e-4), 'o-', color=color, label=label)
            ax1.plot(x, np.maximum(y_th, 1e-4), '--', color=color, alpha=0.65,
                     label=f"{mat_name}: exp(-μR), μ={mu:.3f} см⁻¹")

            # ln(I/I0)
            ln_mc = np.log(np.maximum(y_mc / 100.0, 1e-12))
            ln_th = np.log(np.maximum(y_th / 100.0, 1e-12))
            ax2.plot(x, ln_mc, 'o-', color=color, label=f"{mat_name}: МК")
            ax2.plot(x, ln_th, '--', color=color, alpha=0.65,
                     label=f"{mat_name}: теория")
            if show_err and np.any(sig > 0):
                rel = sig / np.maximum(y_mc, 1e-12)
                rel = np.clip(rel, 0.0, 0.5)
                ax2.fill_between(x, ln_mc - rel, ln_mc + rel, color=color, alpha=0.12)

            # Линейная аппроксимация ln(I) по МК -> эффективное μ
            good = y_mc > 0
            mu_fit = None
            if good.sum() >= 2 and np.ptp(x[good]) > 0:
                slope = np.polyfit(x[good], ln_mc[good], 1)[0]
                mu_fit = -float(slope)
            hvl = math.log(2) / mu if mu > 0 else 0.0
            tvl = math.log(10) / mu if mu > 0 else 0.0
            part = f"{mat_name}: μ={mu:.4f} см⁻¹, HVL={hvl:.2f} см, TVL={tvl:.2f} см"
            if mu_fit is not None:
                part += f", μ_МК={mu_fit:.4f} см⁻¹"
            summary_parts.append(part)

            for r in res:
                dev = ((r["mc"] - r["theory"]) / r["theory"] * 100.0
                       if r["theory"] > 0 else 0.0)
                all_rows.append((
                    f"{r['thick']:.2f}", mat_name,
                    f"{r['mc'] * 100:.3f}", f"{r['sigma'] * 100:.3f}",
                    f"{r['theory'] * 100:.3f}", f"{dev:+.2f}",
                ))

        ax1.set_yscale('log')
        ax1.set_xlabel("Толщина защиты, см")
        ax1.set_ylabel("Пропускание, % (лог. шкала)")
        ax1.set_title("Кривая ослабления")
        ax1.legend(fontsize=8)
        ax1.grid(alpha=0.3, which="both")

        ax2.set_xlabel("Толщина защиты, см")
        ax2.set_ylabel("ln(I/I₀)")
        ax2.set_title("Линейная аппроксимация (экспонента)")
        ax2.legend(fontsize=8)
        ax2.grid(alpha=0.3)

        s.fig.tight_layout()
        s.canvas.draw()
        s.lbl_stats.setText("\n".join(summary_parts))

        s.table.setRowCount(len(all_rows))
        for i, row in enumerate(all_rows):
            for j, val in enumerate(row):
                s.table.setItem(i, j, QtWidgets.QTableWidgetItem(val))

    def export_csv(s):
        if not s.curves:
            return s.console("[SWEEP] Нет данных для экспорта.")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Сохранить CSV", "sweep_results.csv", "CSV (*.csv)")
        if not path: return
        try:
            import csv
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["material", "isotope", "thickness_cm",
                            "transmission_mc_pct", "sigma_1s_pct",
                            "transmission_theory_pct", "deviation_pct",
                            "mu_cm-1", "dose_detector"])
                for mat_name, curve in s.curves.items():
                    for r in curve["results"]:
                        dev = ((r["mc"] - r["theory"]) / r["theory"] * 100.0
                               if r["theory"] > 0 else 0.0)
                        w.writerow([mat_name, curve.get("iso", ""),
                                    f"{r['thick']:.3f}",
                                    f"{r['mc'] * 100:.5f}",
                                    f"{r['sigma'] * 100:.5f}",
                                    f"{r['theory'] * 100:.5f}",
                                    f"{dev:.4f}", f"{r['mu']:.6f}",
                                    f"{r.get('dose', 0.0):.6e}"])
            s.console(f"[SWEEP] CSV сохранён: {path}")
        except Exception as e:
            s.console(f"[SWEEP] Ошибка экспорта CSV: {e}")

    def export_png(s):
        if not s.curves:
            return s.console("[SWEEP] Нет данных для экспорта.")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Сохранить график", "sweep_results.png", "PNG (*.png)")
        if not path: return
        try:
            s.fig.savefig(path, dpi=180, bbox_inches="tight")
            s.console(f"[SWEEP] PNG сохранён: {path}")
        except Exception as e:
            s.console(f"[SWEEP] Ошибка экспорта PNG: {e}")


class NeutronTab(QtWidgets.QWidget):
    def __init__(s, console):
        super().__init__(); s.console=console; s.w=None; s.sel_mat = "water"
        root=QtWidgets.QVBoxLayout(s); splitter=QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal); root.addWidget(splitter)
        p=QtWidgets.QWidget(); fl=QtWidgets.QFormLayout(p)
        
        s.btn_m = QtWidgets.QPushButton("water")
        s.btn_m.setStyleSheet("background-color: #2b2b2b; color: #ffffff; text-align: left; padding-left: 10px; border: 1px solid #555555; border-radius: 4px;")
        s.btn_m.clicked.connect(s.select_material)
        
        s.cb_engine = QtWidgets.QComboBox()
        s.cb_engine.addItems(["Docker (Рекомендуется)", "WSL (Устаревший)"])
        fl.addRow("Движок", s.cb_engine)
        s.cb_spec = QtWidgets.QComboBox()
        s.cb_spec.addItems(["Моноэнергетический", "Спектр U-235", "Спектр Cf-252"])
        s.sp_R=QtWidgets.QDoubleSpinBox(); s.sp_R.setRange(1,200); s.sp_R.setValue(30)
        s.sp_E=QtWidgets.QDoubleSpinBox(); s.sp_E.setRange(0.001, 20); s.sp_E.setValue(2.0)
        s.sp_n=QtWidgets.QSpinBox(); s.sp_n.setRange(1000,2_000_000); s.sp_n.setValue(10000)
        s.sp_b=QtWidgets.QSpinBox(); s.sp_b.setRange(1,200); s.sp_b.setValue(20)
        s.sp_mesh=QtWidgets.QSpinBox(); s.sp_mesh.setRange(20,200); s.sp_mesh.setValue(80)
        
        s.btn=QtWidgets.QPushButton("▶ Запустить OpenMC")
        s.btn.clicked.connect(s.run)
        s.btn.setStyleSheet("background:#00695c;color:white;padding:6px;")
        
        fl.addRow("Материал", s.btn_m)
        fl.addRow("Спектр источника", s.cb_spec) 
        fl.addRow("Радиус", s.sp_R)
        fl.addRow("Энергия", s.sp_E)
        fl.addRow("Частиц/батч", s.sp_n)
        fl.addRow("Батчей", s.sp_b)
        fl.addRow("Разрешение сетки", s.sp_mesh) 
        fl.addRow(s.btn)
        
        # Сетка кнопок
        btn_layout = QtWidgets.QGridLayout()
        
        s.btn_mod = QtWidgets.QPushButton("📉 Сравнить замедлители"); s.btn_mod.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        s.btn_mod.clicked.connect(s.run_moderator_comparison)
        
        btn_3d = QtWidgets.QPushButton("🚀 3D"); btn_3d.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_3d.clicked.connect(lambda: launch_3d_view(s.console, mode="neutron", R=s.sp_R.value()))
        
        btn_pop = QtWidgets.QPushButton("🔍 Развернуть"); btn_pop.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_pop.clicked.connect(lambda: PopOutDialog(s.fig, "Нейтроны", s).exec())
        
        btn_pdf = QtWidgets.QPushButton("📄 PDF-отчет"); btn_pdf.setStyleSheet("background-color: #2b2b2b; color: white; border: 1px solid #555555; padding: 4px;")
        btn_pdf.clicked.connect(s.export_pdf)
        
        btn_layout.addWidget(s.btn_mod, 0, 0, 1, 2) 
        btn_layout.addWidget(btn_3d, 1, 0)
        btn_layout.addWidget(btn_pop, 1, 1)
        btn_layout.addWidget(btn_pdf, 2, 0, 1, 2)
        
        fl.addRow(btn_layout)
        splitter.addWidget(p)
        s.fig=Figure(figsize=(10,8),tight_layout=True); s.a1=s.fig.add_subplot(211); s.a2=s.fig.add_subplot(212)
        s.canvas=FigureCanvas(s.fig); g=QtWidgets.QWidget(); gl=QtWidgets.QVBoxLayout(g); s.toolbar_g = NavToolbar(s.canvas,s); gl.addWidget(s.toolbar_g); gl.addWidget(s.canvas); splitter.addWidget(g)
        splitter.setSizes([400, 800])
    
    def select_material(s):
        mats = {k: {} for k in [
            "water", "heavy_water", "polyethylene", "borated_polyethylene", 
            "concrete", "concrete_magnetite", "iron", "steel_304", "lead", 
            "tungsten", "graphite", "beryllium", "uranium", "b4c", "cadmium", 
            "gadolinium", "hafnium", "zircaloy", "borated_steel",
            "lih", "lif", "beo", "uo2", "wc"
        ]}
        dlg = SelectorDialog("Выбор материала (Нейтроны)", mats, "material_neutron", s, descriptions=NEUTRON_MATS_DESC)
        if dlg.exec():
            sel = dlg.list_widget.currentItem()
            if sel: s.sel_mat = sel.text(); s.btn_m.setText(s.sel_mat)

    def run(s):
        if s.w and s.w.isRunning(): return
        spec = "mono"
        if s.cb_spec.currentText() == "Спектр U-235": spec = "u235"
        elif s.cb_spec.currentText() == "Спектр Cf-252": spec = "cf252"
        cfg={
            "material": s.sel_mat, 
            "radius": s.sp_R.value(), 
            "energy_MeV": s.sp_E.value(), 
            "particles": s.sp_n.value(), 
            "batches": s.sp_b.value(), 
            "mesh_n": s.sp_mesh.value(), 
            "spectrum": spec
        }
        s.btn.setEnabled(False); s.console("[НЕЙТРОНЫ] запуск...")
        
        engine = "docker" if "Docker" in s.cb_engine.currentText() else "wsl"
        import time as _t
        s._t0 = _t.perf_counter()
        s._run_cfg = dict(cfg)
        s._run_engine = engine
        s._run_params = {
            "материал": s.sel_mat, "спектр": s.cb_spec.currentText(),
            "радиус_см": s.sp_R.value(), "энергия_МэВ": s.sp_E.value(),
            "частиц_батч": s.sp_n.value(), "батчей": s.sp_b.value(),
            "сетка": s.sp_mesh.value(), "движок": engine,
        }
        
        class EngineWorker(QtCore.QThread):
            done = QtCore.Signal(dict)
            fail = QtCore.Signal(str)
            msg = QtCore.Signal(str)
            def run(self):
                try:
                    if engine == "docker":
                        res = P.run_neutrons_docker(cfg, lambda m: self.msg.emit(m))
                    else:
                        res = P.run_neutrons_wsl(cfg, lambda m: self.msg.emit(m))
                    self.done.emit(res)
                except Exception as e:
                    self.fail.emit(f"{type(e).__name__}: {e}")
                    
        s.w = EngineWorker()
        s.w.msg.connect(s.console)
        s.w.done.connect(s.ok)
        s.w.fail.connect(s.fail)
        s.w.start()

    def fail(s, m):
        s.btn.setEnabled(True)
        s.console("[ОШИБКА] " + m)
        elapsed = 0.0
        if hasattr(s, "_t0"):
            import time as _t
            elapsed = _t.perf_counter() - s._t0
        try:
            log_calculation(
                "Нейтроны", dict(getattr(s, "_run_params", {}) or
                                 {"материал": s.sel_mat}),
                {"time": elapsed, "summary": f"Ошибка: {m[:200]}",
                 "error": m, "app_version": APP_VERSION},
                status="error", elapsed=elapsed, app_version=APP_VERSION,
            )
        except Exception:
            pass

    def ok(s,r):
        import time as _t
        elapsed = _t.perf_counter() - s._t0 if hasattr(s, "_t0") else 0.0
        s.last_res = r
        s._last_elapsed = elapsed
        s.btn.setEnabled(True); st=r["stats"]; s.console(f"[НЕЙТРОНЫ] доза: {st.get('dose', 0):.4e} Зв")
        s.console(f"[НЕЙТРОНЫ] готово за {elapsed:.2f} с: поглощение={st.get('absorption', 0):.4g}, "
                  f"рассеяние={st.get('scatter', 0):.4g}, (n,γ)={st.get('ngamma', 0):.4g}, "
                  f"деление={st.get('fission', 0):.4g}")
        
        # --- ОТПРАВКА В DISCORD ---
        parent_main = s.window()
        if hasattr(parent_main, 'rad_webhook') and parent_main.rad_webhook:
            fields = [
                {"name": "🛡️ Материал", "value": f"`{s.sel_mat}`", "inline": True},
                {"name": "🎯 Спектр", "value": f"`{s.cb_spec.currentText()}`", "inline": True},
                {"name": "📏 Радиус", "value": f"`{s.sp_R.value()} см`", "inline": True},
                {"name": "☢️ Доза (ICRP-74)", "value": f"`{st.get('dose', 0):.4e} Зв`", "inline": False}
            ]
            send_discord_notification(
                parent_main.rad_webhook, 
                "Нейтронный расчет завершен", 
                f"Моделирование в материале `{s.sel_mat}` успешно завершено.", 
                fields=fields
            )

        import matplotlib.image as mpimg; s.a1.clear(); s.a2.clear(); s.a1.imshow(mpimg.imread(r["spec_img"])); s.a1.axis("off"); s.a2.imshow(mpimg.imread(r["map_img"])); s.a2.axis("off"); s.canvas.draw()
        
        # --- ЛОГИРОВАНИЕ В СТАТИСТИКУ ---
        params_log = dict(getattr(s, "_run_params", {}) or
                          {"материал": s.sel_mat, "спектр": s.cb_spec.currentText(),
                           "радиус_см": s.sp_R.value()})
        result_log = {
            "time": elapsed, "summary": f"Доза: {st.get('dose', 0):.4e} Зв",
            "dose": float(st.get("dose", 0.0)),
            "absorption": float(st.get("absorption", 0.0)),
            "scatter": float(st.get("scatter", 0.0)),
            "ngamma": float(st.get("ngamma", 0.0)),
            "fission": float(st.get("fission", 0.0)),
            "groups": st.get("groups"),
            "engines": getattr(s, "_run_engine", ""),
            "app_version": APP_VERSION,
        }
        n_total = int(s.sp_n.value()) * int(s.sp_b.value())
        log_calculation("Нейтроны", params_log, result_log,
                        n_hist=n_total, elapsed=elapsed, app_version=APP_VERSION)

    def export_pdf(s):
        if not hasattr(s, 'last_res') or not s.last_res:
            return s.console("[ОТЧЁТ] Сначала выполните расчет нейтронов!")
        r = s.last_res
        st = r.get("stats", {})
        params = dict(getattr(s, "_run_params", {}) or {})
        if not params:
            params = {"материал": s.sel_mat, "радиус_см": s.sp_R.value(),
                      "спектр": s.cb_spec.currentText()}
        params["Версия"] = APP_VERSION
        result = {
            "Доза (ICRP-74, AP)": f"{st.get('dose', 0.0):.4e} Зв/ист.",
            "Поглощение": f"{st.get('absorption', 0.0):.5g}",
            "Рассеяние": f"{st.get('scatter', 0.0):.5g}",
            "(n,γ)": f"{st.get('ngamma', 0.0):.5g}",
            "Деление": f"{st.get('fission', 0.0):.5g}",
            "Время, с": float(getattr(s, "_last_elapsed", 0.0)),
            "Групповые потоки": st.get("groups"),
        }
        figures = [("Нейтронный модуль: спектр и 2D-карта потока",
                    fig_to_png_bytes(s.fig))]
        notes = ("Доза рассчитана по коэффициентам ICRP-74 (AP) через OpenMC. "
                 "Эталоны: ENDF/B, ICRP-74.")
        path = generate_pdf_report(s, "Нейтронный модуль", params, None,
                                   "neutron_report.pdf", result=result,
                                   figures=figures, notes=notes)
        if path: s.console(f"[ОТЧЁТ] Сохранён: {path}")

    def run_moderator_comparison(s):
        s.btn_mod.setEnabled(False)
        s.console("[НЕЙТРОНЫ] Запуск сравнения 3 замедлителей...")
        s.console("[НЕЙТРОНЫ] Это займет несколько минут. Пожалуйста, подождите.")
        
        materials = ["water", "graphite", "heavy_water"]
        colors = ["blue", "black", "red"]
        labels = ["Вода (H2O)", "Графит (C)", "Тяжелая вода (D2O)"]
        
        base_cfg = {
            "radius": s.sp_R.value(), 
            "energy_MeV": s.sp_E.value(), 
            "particles": 5000, 
            "batches": 10, 
            "mesh_n": 40, 
            "spectrum": "mono" if s.cb_spec.currentText() == "Моноэнергетический" else "u235"
        }
        
        engine = "docker" if "Docker" in s.cb_engine.currentText() else "wsl"
        s.mod_worker = ModeratorWorker(base_cfg, materials, colors, labels)
        s.mod_worker.engine = engine
        s.mod_worker.msg.connect(s.console)
        
        def on_done(results):
            s.btn_mod.setEnabled(True)
            if not results:
                return s.console("[НЕЙТРОНЫ] Не удалось получить данные для сравнения.")
                
            fig = Figure(figsize=(10, 6), tight_layout=True)
            ax = fig.add_subplot(111)
            for E, flux, color, label in results:
                ax.plot(E, flux, color=color, lw=2, label=label)
                
            ax.set_title("Спектры нейтронов в разных замедлителях")
            ax.set_xlabel("Энергия нейтронов, эВ")
            ax.set_ylabel("Поток")
            ax.set_xscale("log"); ax.set_yscale("log")
            ax.legend(); ax.grid(alpha=0.3, which="both")
            
            win = QtWidgets.QDialog(s); win.setWindowTitle("Сравнение замедлителей"); win.resize(900, 600)
            canvas = FigureCanvas(fig); layout = QtWidgets.QVBoxLayout(win)
            layout.addWidget(canvas); canvas.draw(); win.exec()
            s.console("[НЕЙТРОНЫ] Сравнение завершено!")
            
        s.mod_worker.done.connect(on_done)
        s.mod_worker.start()

class Gta6Tab(QtWidgets.QWidget):
    def __init__(s):
        super().__init__()
        
        s.setStyleSheet("""
            QWidget {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0f0c29, stop:0.5 #302b63, stop:1 #24243e);
                color: #ffffff;
            }
            QLabel#title { 
                color: #ff007f; 
                font-family: 'Impact', 'Arial Black', sans-serif; 
                font-size: 54px; 
                font-weight: bold;
                letter-spacing: 3px;
            }
            QLabel#subtitle {
                color: #00ffff;
                font-family: Consolas, monospace;
                font-size: 18px;
                letter-spacing: 1px;
            }
            QFrame#regionFrame {
                background-color: rgba(0, 0, 0, 0.6);
                border: 2px solid #ff007f;
                border-radius: 8px;
                padding: 10px;
            }
            QLabel#regionName { 
                color: #ffffff; 
                font-weight: bold; 
                font-size: 18px; 
                font-family: "Segoe UI", sans-serif;
            }
            QLabel#regionCode {
                color: #ff007f;
                font-family: Consolas;
                font-weight: bold;
                font-size: 16px;
                background-color: rgba(255, 0, 127, 0.2);
                padding: 2px 6px;
                border-radius: 4px;
            }
            QLabel#timer { 
                color: #00ffff; 
                font-family: Consolas; 
                font-size: 22px; 
                font-weight: bold;
            }
        """)
        
        layout = QtWidgets.QVBoxLayout(s)
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(20)
        
        title = QtWidgets.QLabel("GRAND THEFT AUTO VI")
        title.setObjectName("title")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        
        subtitle = QtWidgets.QLabel("COUNTDOWN TO RELEASE: 19.11.2026")
        subtitle.setObjectName("subtitle")
        subtitle.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(20)
        
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(15)
        
        # Добавили коды стран (RU, US и т.д.) отдельно от названия
        s.regions = [
            ("RU", "Москва", 3),
            ("US", "Нью-Йорк", -5),
            ("GB", "Лондон", 0),
            ("JP", "Токио", 9),
            ("AU", "Сидней", 11),
            ("US", "Лос-Анджелес", -8)
        ]
        
        s.timers = {}
        for i, (code, name, offset) in enumerate(s.regions):
            frame = QtWidgets.QFrame()
            frame.setObjectName("regionFrame")
            flayout = QtWidgets.QHBoxLayout(frame)
            flayout.setSpacing(10)
            
            lbl_code = QtWidgets.QLabel(code)
            lbl_code.setObjectName("regionCode")
            
            lbl_name = QtWidgets.QLabel(name)
            lbl_name.setObjectName("regionName")
            
            lbl_time = QtWidgets.QLabel("00 д. 00:00:00")
            lbl_time.setObjectName("timer")
            lbl_time.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
            
            flayout.addWidget(lbl_code)
            flayout.addWidget(lbl_name)
            flayout.addStretch()
            flayout.addWidget(lbl_time)
            
            grid.addWidget(frame, i // 2, i % 2)
            s.timers[offset] = lbl_time
            
        layout.addLayout(grid)
        layout.addSpacing(20)
        
        quote = QtWidgets.QLabel('"Maybe we can just... go to the beach."')
        quote.setStyleSheet("color: #8888aa; font-style: italic; font-size: 16px;")
        quote.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(quote)
        
        s.timer = QtCore.QTimer(s)
        s.timer.timeout.connect(s.update_timers)
        s.timer.start(1000)
        s.update_timers()
        
    def update_timers(s):
        from datetime import datetime, timezone, timedelta
        
        now_utc = datetime.now(timezone.utc)
        
        for offset, lbl in s.timers.items():
            try:
                tz = timezone(timedelta(hours=offset))
                local_release = datetime(2026, 11, 19, 0, 0, tzinfo=tz)
                local_now = now_utc.astimezone(tz)
                
                if local_now >= local_release:
                    lbl.setText("GTA 6 IS OUT! GO PLAY!")
                    lbl.setStyleSheet("color: #66bb6a; font-weight: bold;")
                    continue
                    
                local_diff = local_release - local_now
                
                days = local_diff.days
                seconds = local_diff.seconds
                hours = seconds // 3600
                minutes = (seconds % 3600) // 60
                secs = seconds % 60
                
                lbl.setText(f"{days} д. {hours:02d}:{minutes:02d}:{secs:02d}")
            except Exception:
                lbl.setText("N/A")
class HotkeysDialog(QtWidgets.QDialog):
    def __init__(s, parent=None):
        super().__init__(parent); s.setWindowTitle("Горячие клавиши"); s.resize(500, 400)
        layout = QtWidgets.QVBoxLayout(s); table = QtWidgets.QTableWidget(); table.setColumnCount(2); table.setHorizontalHeaderLabels(["Клавиша", "Действие"]); table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch); table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        hotkeys = [("Ctrl+R", "Рассчитать"), ("Ctrl+E", "Экспорт"), ("Ctrl+S", "Сохранить сценарий"), ("Ctrl+O", "Загрузить сценарий"), ("Ctrl+T", "Сменить тему"), ("Ctrl+K", "Командная палитра"), ("Ctrl+J", "Журнал расчётов"), ("Ctrl+D", "Дашборд / обзор"), ("F1", "Справка"), ("F2", "Центр верификации и тестов"), ("F3", "Быстрый запуск автопроверки")]
        table.setRowCount(len(hotkeys))
        for i, (key, desc) in enumerate(hotkeys): table.setItem(i, 0, QtWidgets.QTableWidgetItem(key)); table.setItem(i, 1, QtWidgets.QTableWidgetItem(desc))
        layout.addWidget(table); btn = QtWidgets.QPushButton("Закрыть"); btn.clicked.connect(s.close); layout.addWidget(btn)

class AboutDialog(QtWidgets.QDialog):
    def __init__(s, parent=None):
        super().__init__(parent); s.setWindowTitle("О программе"); s.setFixedSize(500, 350)
        layout = QtWidgets.QVBoxLayout(s)
        
        title = QtWidgets.QLabel("Prometheus Core")
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #2e7d32;")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        
        version = QtWidgets.QLabel(f"Версия {APP_VERSION}")
        version.setStyleSheet("font-size: 14px; color: #888888;")
        version.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        
        desc = QtWidgets.QLabel(
            "Инженерный симулятор переноса излучения.\n"
            "Монте-Карло (гамма), Бете-Блох (заряженные частицы),\n"
            "OpenMC (нейтроны).\n\n"
            "Технологии: Python 3.13, PySide6, Numba, PyVista.\n"
            "Верификация: NIST XCOM, PSTAR, SRIM.\n\n"
            "Автор: [Твое Имя и Фамилия]\n"
            "GitHub: github.com/conf3rence/prometheus-core"
        )
        desc.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        desc.setStyleSheet("font-size: 13px; line-height: 1.5;")
        
        btn = QtWidgets.QPushButton("Закрыть"); btn.clicked.connect(s.accept)
        
        layout.addWidget(title); layout.addWidget(version); layout.addSpacing(20)
        layout.addWidget(desc); layout.addStretch(); layout.addWidget(btn)

class CommandPalette(QtWidgets.QDialog):
    """Командная палитра (Ctrl+K): быстрый переход, расчёты, материалы, изотопы."""

    def __init__(s, main_win):
        super().__init__(main_win)
        s.main = main_win
        s.setWindowTitle("Командная палитра (Ctrl+K)")
        s.setModal(True)
        s.resize(660, 460)
        root = QtWidgets.QVBoxLayout(s)
        s.edit = QtWidgets.QLineEdit()
        s.edit.setPlaceholderText(
            "Команда, вкладка, материал (гамма), изотоп...  Enter — выполнить, Esc — закрыть")
        s.edit.setClearButtonEnabled(True)
        s.edit.setStyleSheet("padding:8px; font-size:14px;")
        s.edit.textChanged.connect(s._filter)
        s.edit.returnPressed.connect(s._run_current)
        root.addWidget(s.edit)
        s.list_w = QtWidgets.QListWidget()
        s.list_w.setStyleSheet("font-size:13px;")
        s.list_w.itemDoubleClicked.connect(lambda *_: s._run_current())
        root.addWidget(s.list_w, 1)
        hint = QtWidgets.QLabel("↑↓ — выбор, Enter — выполнить, Esc — закрыть")
        hint.setStyleSheet("color:#8b949e; font-size:11px;")
        root.addWidget(hint)
        s._all = []
        s._build()
        s._filter("")
        s.edit.setFocus()

    def _add(s, title, section, action, keywords=""):
        s._all.append({"title": title, "section": section,
                       "action": action, "keywords": keywords.lower()})

    def _build(s):
        m = s.main
        tab_list = [
            ("☢ Гамма", m.gtab), ("⚡ Заряженные", m.ctab),
            ("⚛ Нейтроны", m.ntab), ("◫ Парам. анализ", m.sweep_tab),
            ("⌕ Инспектор данных", m.jsontab), ("⚙ Генератор", m.gentab),
            ("❖ Песочница", m.sandbox), ("⌨ CLI-Конструктор", m.clitab),
            ("▤ Таблица материалов", None), ("✎ Мини-IDE", m.idetab),
            ("▅ Статистика", m.statstab), ("❯_ Dev-Консоль", m.repltab),
            ("✔ NIST Валидация", m.nist_tab),
        ]
        for i, (label, widget) in enumerate(tab_list):
            def go(idx=i):
                if 0 <= idx < m.tabs.count():
                    m.tabs.setCurrentIndex(idx)
            s._add(f"Перейти: {label}", "Навигация", go, f"вкладка {label}")
        s._add("▶ Рассчитать активную вкладку", "Действия", m.run_active_tab, "run запуск ctrl+r")
        s._add("💾 Экспорт активной вкладки", "Действия", m.export_active_tab, "export ctrl+e")
        s._add("🛡 Открыть центр верификации", "Сервис",
               lambda: m.open_test_center(False), "проверка тесты f2 верификация")
        s._add("▶ Запустить все проверки", "Сервис",
               lambda: m.open_test_center(True), "проверка тесты f3 автопроверка")
        s._add("🗂 Журнал расчётов", "Сервис", m.open_journal, "история sqlite журнал")
        s._add("🏠 Дашборд (обзор)", "Сервис", m.open_dashboard, "старт обзор дашборд")
        s._add("🎬 Библиотека сценариев", "Сервис", m.open_scenario_library, "сценарии пресеты")
        s._add("💾 Сохранить сценарий", "Файл", m.save_session, "save ctrl+s")
        s._add("📂 Загрузить сценарий", "Файл", m.load_session, "load ctrl+o")
        s._add("✔ NIST Валидация", "Сервис", m.open_nist_tab, "nist эталоны")
        s._add("🌓 Сменить тему", "Вид", m.toggle_theme, "тема dark light ctrl+t")
        s._add("⌨ Горячие клавиши", "Справка", m.show_hotkeys, "клавиши f1")
        s._add("ℹ О программе", "Справка",
               lambda: AboutDialog(m).exec(), "about версия")
        for name in sorted(P.GAMMA_MATS.keys()):
            def pick(mat=name):
                m.gtab.sel_mat = mat
                m.gtab.btn_mat.setText(mat)
                m.tabs.setCurrentWidget(m.gtab)
                m._mark_dirty()
            s._add(f"Материал (гамма): {name}", "Материалы", pick,
                   f"material {name} плотность")
        for name in sorted(P.ISOTOPES.keys()):
            def pick_iso(iso=name):
                m.gtab.sel_iso = iso
                m.gtab.btn_iso.setText(iso)
                m.tabs.setCurrentWidget(m.gtab)
                m._mark_dirty()
            s._add(f"Изотоп: {name}", "Изотопы", pick_iso, f"isotope {name}")

    def _filter(s, text):
        tokens = [t for t in text.lower().split() if t]
        rows = []
        for rec in s._all:
            hay = rec["title"].lower() + " " + rec["keywords"] + " " + rec["section"].lower()
            if all(t in hay for t in tokens):
                rows.append(rec)
        # точные совпадения и начала слов — выше
        if tokens:
            q = " ".join(tokens)
            rows.sort(key=lambda r: (0 if r["title"].lower().startswith(q) else
                                     1 if q in r["title"].lower() else 2))
        s.list_w.clear()
        for rec in rows[:120]:
            item = QtWidgets.QListWidgetItem(
                f"{rec['title']}    · {rec['section']}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, rec)
            s.list_w.addItem(item)
        if s.list_w.count():
            s.list_w.setCurrentRow(0)

    def _run_current(s):
        item = s.list_w.currentItem()
        if item is None and s.list_w.count():
            item = s.list_w.item(0)
        if item is None:
            return
        rec = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not rec:
            return
        s.accept()
        QtCore.QTimer.singleShot(0, rec["action"])


class DashboardDialog(QtWidgets.QDialog):
    """Стартовый дашборд: последний расчёт, статус верификации, сценарии."""

    def __init__(s, main_win):
        super().__init__(main_win)
        s.main = main_win
        s.setWindowTitle("Обзор — Prometheus Core")
        s.resize(840, 600)
        s.setMinimumSize(700, 500)
        s.setStyleSheet(
            "QListWidget::item:selected { background:#1f6feb55; color:#e6edf3; }")
        root = QtWidgets.QVBoxLayout(s)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(f"Prometheus Core v{APP_VERSION}")
        title.setStyleSheet("font-size:22px; font-weight:800; color:#58a6ff;")
        head.addWidget(title)
        head.addStretch(1)
        sub = QtWidgets.QLabel("Инженерный симулятор переноса излучения")
        sub.setStyleSheet("color:#8b949e;")
        head.addWidget(sub)
        root.addLayout(head)

        cards = QtWidgets.QHBoxLayout()
        cards.setSpacing(10)
        s.card_verify = s._make_card("Верификация", "—", "—", "#3fb950")
        s.card_last = s._make_card("Последний расчёт", "—", "—", "#58a6ff")
        s.card_scen = s._make_card("Сценарии", "—", "—", "#d2a8ff")
        for c in (s.card_verify, s.card_last, s.card_scen):
            cards.addWidget(c["frame"], 1)
        root.addLayout(cards)

        quick = QtWidgets.QHBoxLayout()
        quick.setSpacing(8)
        for label, widget in (("☢ Гамма", s.main.gtab),
                              ("⚡ Заряженные", s.main.ctab),
                              ("⚛ Нейтроны", s.main.ntab),
                              ("◫ Парам. анализ", s.main.sweep_tab)):
            b = QtWidgets.QPushButton(label)
            b.setStyleSheet("padding:8px 12px; border-radius:6px;")
            b.clicked.connect(lambda checked=False, w=widget: s._go(w))
            quick.addWidget(b)
        quick.addStretch(1)
        root.addLayout(quick)

        services = QtWidgets.QHBoxLayout()
        services.setSpacing(8)
        for label, fn in (("📂 Сценарии", s.main.open_scenario_library),
                          ("🗂 Журнал расчётов", s.main.open_journal),
                          ("🛡 Центр верификации", lambda: s._call(s.main.open_test_center, False))):
            b = QtWidgets.QPushButton(label)
            b.setStyleSheet("padding:8px 12px; border-radius:6px;")
            b.clicked.connect(lambda checked=False, f=fn: f())
            services.addWidget(b)
        services.addStretch(1)
        root.addLayout(services)

        lbl = QtWidgets.QLabel("Быстрый старт из сценариев (двойной клик — применить)")
        lbl.setStyleSheet("font-weight:700; color:#c9d1d9; margin-top:4px;")
        root.addWidget(lbl)
        s.list_scen = QtWidgets.QListWidget()
        s.list_scen.setAlternatingRowColors(True)
        s.list_scen.itemDoubleClicked.connect(lambda *_: s._apply_selected())
        root.addWidget(s.list_scen, 1)

        bottom = QtWidgets.QHBoxLayout()
        s.lbl_info = QtWidgets.QLabel("")
        s.lbl_info.setStyleSheet("color:#8b949e; font-size:11px;")
        bottom.addWidget(s.lbl_info, 1)
        btn_apply = QtWidgets.QPushButton("▶ Применить выбранный")
        btn_apply.clicked.connect(s._apply_selected)
        btn_close = QtWidgets.QPushButton("Закрыть")
        btn_close.clicked.connect(s.accept)
        bottom.addWidget(btn_apply)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)
        s.refresh()

    def _make_card(s, title, value, detail, color):
        frame = QtWidgets.QFrame()
        frame.setStyleSheet(
            f"QFrame {{ background:#161b22; border:1px solid #30363d; "
            f"border-left:4px solid {color}; border-radius:8px; }}")
        lay = QtWidgets.QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(3)
        t = QtWidgets.QLabel(title)
        t.setStyleSheet("color:#8b949e; font-size:11px; border:none; background:transparent;")
        v = QtWidgets.QLabel(value)
        v.setStyleSheet(f"color:{color}; font-size:20px; font-weight:800; border:none; background:transparent;")
        d = QtWidgets.QLabel(detail)
        d.setStyleSheet("color:#c9d1d9; font-size:11px; border:none; background:transparent;")
        d.setWordWrap(True)
        lay.addWidget(t); lay.addWidget(v); lay.addWidget(d)
        return {"frame": frame, "value": v, "detail": d}

    def refresh(s):
        ver = journal.read_last_verification(LAST_VERIFICATION_PATH)
        if isinstance(ver, dict):
            sm = ver.get("summary") or {}
            total = sm.get("total", 0)
            passed = sm.get("passed", 0)
            failed = sm.get("failed", 0)
            skipped = sm.get("skipped", 0)
            s.card_verify["value"].setText(f"{passed}/{total}")
            s.card_verify["detail"].setText(
                f"ошибок {failed}, пропущено {skipped}\n{ver.get('timestamp', '')}")
        else:
            s.card_verify["value"].setText("нет данных")
            s.card_verify["detail"].setText("Запустите проверку: F2 / F3")
        try:
            last = journal.latest_entry(DB_PATH)
        except Exception:
            last = None
        if last:
            s.card_last["value"].setText(str(last.get("module", "—")))
            s.card_last["detail"].setText(
                f"{journal.summarize_entry(last)}\n{last.get('timestamp', '')}")
        else:
            s.card_last["value"].setText("—")
            s.card_last["detail"].setText("Журнал расчётов пуст")

        s.list_scen.clear()
        presets = SCENARIO_PRESETS
        for name, rec in presets.items():
            item = QtWidgets.QListWidgetItem(f"★  {name}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, {
                "kind": "preset", "name": name,
                "description": rec.get("description", ""),
                "data": rec["data"],
            })
            s.list_scen.addItem(item)
        user_count = 0
        try:
            for path in sorted(glob.glob(os.path.join(scenario_dir(), "*.json"))):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    continue
                name = data.get("name") or os.path.splitext(os.path.basename(path))[0]
                item = QtWidgets.QListWidgetItem(f"💾  {name}")
                item.setData(QtCore.Qt.ItemDataRole.UserRole, {
                    "kind": "user", "name": name, "path": path,
                    "description": data.get("description", ""),
                    "data": data.get("scenario", data),
                })
                s.list_scen.addItem(item)
                user_count += 1
        except Exception:
            pass
        s.card_scen["value"].setText(f"{len(presets)} + {user_count}")
        s.card_scen["detail"].setText(
            f"пресетов: {len(presets)}, пользовательских: {user_count}")

    def _apply_selected(s):
        item = s.list_scen.currentItem()
        if item is None:
            return
        rec = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not rec:
            return
        try:
            s.main.apply_scenario({"scenario": rec["data"]})
            s.main._mark_dirty()
            s.main.con.append(f"[СЦЕНАРИЙ] Применён: {rec['name']}")
            s.accept()
        except Exception as exc:
            s.lbl_info.setText(f"Ошибка применения: {exc}")

    def _go(s, widget):
        s.main.tabs.setCurrentWidget(widget)
        s.accept()

    def _call(s, fn, *args):
        s.accept()
        QtCore.QTimer.singleShot(0, lambda: fn(*args))


# ==========================================
# ЦЕНТР ВЕРИФИКАЦИИ И АВТОПРОВЕРОК
# ==========================================
class TestWorker(QtCore.QThread):
    result = QtCore.Signal(dict)
    progress = QtCore.Signal(int, int, str)
    finished_all = QtCore.Signal(list)

    def __init__(s, check_ids=None):
        super().__init__()
        s.check_ids = check_ids

    def run(s):
        try:
            checks_list = checks.CHECKS
            if s.check_ids:
                ids = set(s.check_ids)
                checks_list = [c for c in checks.CHECKS if c["id"] in ids]
            results = []
            total = len(checks_list)
            for i, check in enumerate(checks_list):
                s.progress.emit(i, total, check["id"])
                res = checks.run_one(check)
                results.append(res)
                s.result.emit(res)
            s.finished_all.emit(results)
        except Exception as e:
            s.finished_all.emit([{
                "id": "_fatal", "group": "system", "title": "Критическая ошибка",
                "desc": "", "status": "fail",
                "detail": f"{type(e).__name__}: {e}", "elapsed": 0.0,
                "traceback": "",
            }])


class TestSuiteDialog(QtWidgets.QDialog):
    STATUS_STYLE = {
        "pending": ("⏳ ожидание", "#8b949e"),
        "running": ("🔄 выполняется", "#d29922"),
        "pass": ("✅ OK", "#3fb950"),
        "fail": ("❌ ОШИБКА", "#f85149"),
        "skip": ("⏭ ПРОПУЩЕНО", "#58a6ff"),
    }
    STATUS_PILL = {
        "idle": "background:#161b22; color:#9fb0c3; border:1px solid #30363d;",
        "running": "background:#2d2412; color:#e3b341; border:1px solid #9e6a03;",
        "ok": "background:#12261e; color:#3fb950; border:1px solid #238636;",
        "fail": "background:#2d1215; color:#ff7b72; border:1px solid #da3633;",
    }

    def __init__(s, parent=None, auto_run=False):
        super().__init__(parent)
        s.setWindowTitle("Центр верификации Prometheus Core")
        s.resize(1160, 800)
        s.setMinimumSize(900, 600)
        if parent is not None and hasattr(parent, "windowIcon"):
            icon = parent.windowIcon()
            if not icon.isNull():
                s.setWindowIcon(icon)
        s.results = {}
        s.items = {}
        s.group_items = {}
        s.worker = None
        s._build_ui()
        s._reset_ui()
        if auto_run:
            QtCore.QTimer.singleShot(200, s.run_tests)

    def _set_status_pill(s, text, kind="idle"):
        s.lbl_status.setText(text)
        style = s.STATUS_PILL.get(kind, s.STATUS_PILL["idle"])
        s.lbl_status.setStyleSheet(
            style + " border-radius:16px; padding:9px 18px; font-weight:800; "
            "font-size:12px; letter-spacing:0.5px;"
        )

    # ---------- построение интерфейса ----------
    def _build_ui(s):
        root = QtWidgets.QVBoxLayout(s)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        # Баннер-заголовок
        banner = QtWidgets.QFrame()
        banner.setObjectName("verifyBanner")
        banner.setStyleSheet("""
            QFrame#verifyBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #10261f, stop:0.55 #0f1b2d, stop:1 #161b22);
                border: 1px solid #238636;
                border-radius: 12px;
            }
        """)
        banner_lay = QtWidgets.QHBoxLayout(banner)
        banner_lay.setContentsMargins(18, 14, 16, 14)
        banner_lay.setSpacing(14)
        icon_lbl = QtWidgets.QLabel("🛡️")
        icon_lbl.setStyleSheet("font-size: 34px; background: transparent; border: none;")
        banner_lay.addWidget(icon_lbl, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        title_box = QtWidgets.QVBoxLayout()
        title_box.setSpacing(3)
        title = QtWidgets.QLabel("Центр верификации и автопроверок")
        title.setStyleSheet(
            "font-size: 22px; font-weight: 700; color: #e6edf3; "
            "background: transparent; border: none;"
        )
        subtitle = QtWidgets.QLabel(
            "Единая диагностика Prometheus Core: зависимости, база материалов, "
            "эталоны NIST, гамма-МК, заряженные частицы и нейтронный модуль."
        )
        subtitle.setStyleSheet(
            "color: #9fb0c3; font-size: 12px; background: transparent; border: none;"
        )
        subtitle.setWordWrap(True)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        banner_lay.addLayout(title_box, 1)
        s.lbl_status = QtWidgets.QLabel("ГОТОВ К ПРОВЕРКЕ")
        s.lbl_status.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        s.lbl_status.setMinimumWidth(210)
        banner_lay.addWidget(s.lbl_status, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(banner)

        # Карточки сводки
        cards = QtWidgets.QHBoxLayout()
        cards.setSpacing(10)
        s.card_total = s._make_card("Всего проверок", "0", "#58a6ff")
        s.card_pass = s._make_card("Пройдено", "0", "#3fb950")
        s.card_fail = s._make_card("Ошибок", "0", "#f85149")
        s.card_skip = s._make_card("Пропущено", "0", "#d29922")
        s.card_time = s._make_card("Время", "0.00 с", "#d2a8ff")
        for card in (s.card_total, s.card_pass, s.card_fail, s.card_skip, s.card_time):
            cards.addWidget(card["frame"], 1)
        root.addLayout(cards)

        # Панель управления
        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(8)
        s.btn_run = QtWidgets.QPushButton("▶  Запустить все проверки")
        s.btn_run.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        s.btn_run.setStyleSheet("""
            QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1f7a3a, stop:1 #2ea043);
                color: #ffffff; font-weight: 700; padding: 10px 20px;
                border: 1px solid #3fb950; border-radius: 8px; }
            QPushButton:hover { background: #2ea043; border-color: #56d364; }
            QPushButton:pressed { background: #1a7f37; }
            QPushButton:disabled { background: #21262d; color: #6e7681; border-color: #30363d; }
        """)
        s.btn_run.clicked.connect(s.run_tests)

        s.btn_selected = QtWidgets.QPushButton("▶  Проверить выбранное")
        s.btn_selected.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        s.btn_selected.setToolTip("Запустить только выбранную проверку или группу (двойной клик по строке)")
        s.btn_selected.setStyleSheet("""
            QPushButton { background:#1f6feb; color:#ffffff; font-weight:600;
                padding:10px 14px; border:1px solid #388bfd; border-radius:8px; }
            QPushButton:hover { background:#388bfd; }
            QPushButton:disabled { background:#21262d; color:#6e7681; border-color:#30363d; }
        """)
        s.btn_selected.clicked.connect(s.run_selected)

        s.btn_reset = QtWidgets.QPushButton("↺  Сброс")
        s.btn_reset.setStyleSheet("padding:10px 14px; border-radius:8px;")
        s.btn_reset.clicked.connect(s._reset_ui)

        s.cb_group = QtWidgets.QComboBox()
        s.cb_group.addItem("Все группы", "all")
        for gid, gtitle, icon in checks.GROUPS:
            s.cb_group.addItem(f"{icon} {gtitle}", gid)
        s.cb_group.currentIndexChanged.connect(s._apply_filter)
        s.cb_group.setMinimumWidth(225)

        s.btn_export = QtWidgets.QPushButton("💾  Экспорт отчёта")
        s.btn_export.setStyleSheet("padding:10px 14px; border-radius:8px;")
        s.btn_export.clicked.connect(s.export_report)

        s.btn_copy = QtWidgets.QPushButton("📋  Копировать")
        s.btn_copy.setStyleSheet("padding:10px 14px; border-radius:8px;")
        s.btn_copy.clicked.connect(s.copy_report)

        controls.addWidget(s.btn_run)
        controls.addWidget(s.btn_selected)
        controls.addWidget(s.btn_reset)
        controls.addSpacing(8)
        controls.addWidget(QtWidgets.QLabel("Группа:"))
        controls.addWidget(s.cb_group)
        controls.addStretch(1)
        controls.addWidget(s.btn_copy)
        controls.addWidget(s.btn_export)
        root.addLayout(controls)

        # Прогресс
        prog_row = QtWidgets.QHBoxLayout()
        prog_row.setSpacing(10)
        s.pbar = QtWidgets.QProgressBar()
        s.pbar.setRange(0, max(1, len(checks.CHECKS)))
        s.pbar.setValue(0)
        s.pbar.setTextVisible(True)
        s.pbar.setFormat("%v / %m проверок")
        s.pbar.setFixedHeight(22)
        s.pbar.setStyleSheet("""
            QProgressBar {
                background:#0d1117; border:1px solid #30363d; border-radius:8px;
                text-align:center; color:#e6edf3; font-weight:700; font-size:11px;
            }
            QProgressBar::chunk {
                border-radius:7px;
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #238636, stop:0.6 #2ea043, stop:1 #56d364);
            }
        """)
        s.lbl_current = QtWidgets.QLabel("Нажмите «Запустить все проверки»")
        s.lbl_current.setStyleSheet("color:#9fb0c3; font-size:12px;")
        prog_row.addWidget(s.pbar, 1)
        prog_row.addWidget(s.lbl_current)
        root.addLayout(prog_row)

        # Дерево проверок + детали
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        s.tree = QtWidgets.QTreeWidget()
        s.tree.setColumnCount(4)
        s.tree.setHeaderLabels(["Проверка", "Статус", "Время", "Краткий результат"])
        s.tree.setAlternatingRowColors(True)
        s.tree.setUniformRowHeights(True)
        s.tree.setRootIsDecorated(True)
        s.tree.setIndentation(18)
        s.tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        s.tree.header().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.tree.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        s.tree.header().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        s.tree.header().setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.Stretch)
        s.tree.setStyleSheet("""
            QTreeWidget {
                background:#0d1117; alternate-background-color:#111820;
                border:1px solid #30363d; border-radius:10px;
                font-size:13px; outline:0;
            }
            QTreeWidget::item { padding:6px 5px; }
            QTreeWidget::item:selected { background:#1f6feb55; color:#e6edf3; }
            QTreeWidget::item:hover:!selected { background:#161b22; }
            QHeaderView::section {
                background:#161b22; color:#8b949e; border:none;
                border-bottom:1px solid #30363d; padding:8px 8px; font-weight:700;
            }
        """)
        s.tree.currentItemChanged.connect(s._on_selection)
        s.tree.itemDoubleClicked.connect(lambda *_: s.run_selected())

        for gid, gtitle, icon in checks.GROUPS:
            group_item = QtWidgets.QTreeWidgetItem([f"{icon}  {gtitle}", "", "", ""])
            font = group_item.font(0)
            font.setBold(True)
            font.setPointSize(10)
            group_item.setFont(0, font)
            for col in range(4):
                group_item.setBackground(col, QtGui.QBrush(QtGui.QColor("#161b22")))
                group_item.setForeground(col, QtGui.QColor("#58a6ff") if col == 0 else QtGui.QColor("#9fb0c3"))
            group_item.setData(0, QtCore.Qt.ItemDataRole.UserRole, None)
            group_item.setData(0, QtCore.Qt.ItemDataRole.UserRole + 1, gid)
            group_item.setExpanded(True)
            s.tree.addTopLevelItem(group_item)
            s.group_items[gid] = group_item
            for check in [c for c in checks.CHECKS if c["group"] == gid]:
                item = QtWidgets.QTreeWidgetItem([
                    check["title"], s.STATUS_STYLE["pending"][0], "—", check.get("desc", "")
                ])
                item.setData(0, QtCore.Qt.ItemDataRole.UserRole, check["id"])
                item.setData(0, QtCore.Qt.ItemDataRole.UserRole + 1, gid)
                item.setToolTip(0, check.get("desc", ""))
                item.setToolTip(3, check.get("desc", ""))
                group_item.addChild(item)
                s.items[check["id"]] = item
            group_item.setFirstColumnSpanned(True)
        s.tree.expandAll()

        s.details = QtWidgets.QTextBrowser()
        s.details.setOpenExternalLinks(False)
        s.details.setStyleSheet("""
            QTextBrowser {
                background:#0d1117; color:#c9d1d9;
                border:1px solid #30363d; border-radius:10px;
                padding:10px; font-size:13px;
            }
        """)
        s.details.setMinimumHeight(170)
        splitter.addWidget(s.tree)
        splitter.addWidget(s.details)
        splitter.setSizes([490, 200])
        root.addWidget(splitter, 1)

    def _make_card(s, label, value, color):
        frame = QtWidgets.QFrame()
        frame.setObjectName("summaryCard")
        frame.setStyleSheet(
            f"QFrame#summaryCard {{ background:#161b22; border:1px solid #30363d; "
            f"border-left: 4px solid {color}; border-radius:10px; }}"
        )
        lay = QtWidgets.QVBoxLayout(frame)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        lbl = QtWidgets.QLabel(label)
        lbl.setStyleSheet("color:#8b949e; font-size:11px; border:none; background:transparent;")
        val = QtWidgets.QLabel(value)
        val.setStyleSheet(
            f"color:{color}; font-size:25px; font-weight:800; "
            "border:none; background:transparent;"
        )
        lay.addWidget(lbl)
        lay.addWidget(val)
        return {"frame": frame, "label": lbl, "value": val, "color": color}

    # ---------- управление состоянием ----------
    def _reset_ui(s):
        if s.worker and s.worker.isRunning():
            return
        s.results = {}
        for cid, item in s.items.items():
            item.setText(1, s.STATUS_STYLE["pending"][0])
            item.setText(2, "—")
            check = checks.CHECKS_BY_ID[cid]
            item.setText(3, check.get("desc", ""))
            for col in range(4):
                item.setForeground(col, QtGui.QColor("#8b949e"))
            item.setForeground(1, QtGui.QColor(s.STATUS_STYLE["pending"][1]))
        for gid, gitem in s.group_items.items():
            total = len([c for c in checks.CHECKS if c["group"] == gid])
            gitem.setText(1, f"0 / {total}")
            gitem.setForeground(1, QtGui.QColor("#8b949e"))
        s.card_total["value"].setText(str(len(checks.CHECKS)))
        s.card_pass["value"].setText("0")
        s.card_fail["value"].setText("0")
        s.card_skip["value"].setText("0")
        s.card_time["value"].setText("0.00 с")
        s.pbar.setRange(0, max(1, len(checks.CHECKS)))
        s.pbar.setValue(0)
        s.lbl_current.setText("Нажмите «Запустить все проверки»")
        s._set_status_pill("ГОТОВ К ПРОВЕРКЕ", "idle")
        s.btn_run.setEnabled(True)
        s.btn_selected.setEnabled(True)
        s.details.setHtml(
            "<h3 style='color:#58a6ff; margin:4px 0;'>Добро пожаловать в центр верификации</h3>"
            "<p>Выберите проверку в списке слева, чтобы увидеть её описание и результат.</p>"
            "<p style='color:#8b949e;'>Проверки охватывают: зависимости Python, целостность базы "
            "материалов, эталоны NIST XCOM/PSTAR/ESTAR, гамма-Монте-Карло (закон Бугера, баланс "
            "энергии, 3D-треки, абсолютная доза), тормозную способность, CSDA, страгглинг, "
            "латеральное рассеяние и синтаксис <code>NEUTRON_SCRIPT</code>.</p>"
        )
        s._apply_filter()

    def _apply_filter(s):
        gid = s.cb_group.currentData()
        for g, gitem in s.group_items.items():
            visible = (gid == "all" or g == gid)
            gitem.setHidden(not visible)
            if visible:
                gitem.setExpanded(True)

    def _selected_check_ids(s):
        item = s.tree.currentItem()
        if item is None:
            return None
        cid = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if cid:
            return [cid]
        gid = item.data(0, QtCore.Qt.ItemDataRole.UserRole + 1)
        if gid:
            return [c["id"] for c in checks.CHECKS if c["group"] == gid]
        return None

    # ---------- запуск ----------
    def run_tests(s):
        s._start_worker(None)

    def run_selected(s):
        ids = s._selected_check_ids()
        if not ids:
            return
        s._start_worker(ids)

    def _start_worker(s, check_ids):
        if s.worker and s.worker.isRunning():
            return
        if check_ids is None:
            s._reset_ui()
            target_ids = [c["id"] for c in checks.CHECKS]
        else:
            target_ids = check_ids
            for cid in target_ids:
                item = s.items.get(cid)
                if item is None:
                    continue
                item.setText(1, s.STATUS_STYLE["pending"][0])
                item.setText(2, "—")
                item.setForeground(1, QtGui.QColor(s.STATUS_STYLE["pending"][1]))
                s.results.pop(cid, None)
            s._update_summary()
        s.btn_run.setEnabled(False)
        s.btn_selected.setEnabled(False)
        s._set_status_pill("ВЫПОЛНЯЕТСЯ...", "running")
        s.pbar.setRange(0, max(1, len(target_ids)))
        s.pbar.setValue(0)
        s._run_ids = list(target_ids)
        s._run_done = 0
        s.worker = TestWorker(target_ids)
        s.worker.progress.connect(s.on_progress)
        s.worker.result.connect(s.on_result)
        s.worker.finished_all.connect(s.on_finished)
        s.worker.start()

    def on_progress(s, index, total, check_id):
        s.pbar.setRange(0, max(1, total))
        s.pbar.setValue(index)
        check = checks.CHECKS_BY_ID.get(check_id)
        if check:
            s.lbl_current.setText(f"Выполняется: {check['title']} ({index + 1}/{total})")
        item = s.items.get(check_id)
        if item:
            item.setText(1, s.STATUS_STYLE["running"][0])
            item.setForeground(1, QtGui.QColor(s.STATUS_STYLE["running"][1]))
            s.tree.scrollToItem(item)
            s.tree.setCurrentItem(item)

    def on_result(s, res):
        cid = res["id"]
        if cid == "_fatal":
            s.lbl_current.setText(res["detail"])
            return
        s.results[cid] = res
        s._run_done = getattr(s, "_run_done", 0) + 1
        item = s.items.get(cid)
        style = s.STATUS_STYLE.get(res["status"], s.STATUS_STYLE["fail"])
        if item:
            item.setText(1, style[0])
            item.setText(2, f"{res['elapsed']:.2f} с")
            item.setText(3, res["detail"])
            item.setToolTip(3, res["detail"])
            item.setForeground(0, QtGui.QColor("#c9d1d9"))
            item.setForeground(1, QtGui.QColor(style[1]))
            item.setForeground(2, QtGui.QColor("#8b949e"))
            item.setForeground(3, QtGui.QColor("#c9d1d9"))
        # статус группы
        gid = res["group"]
        gitem = s.group_items.get(gid)
        if gitem:
            group_results = [r for r in s.results.values() if r["group"] == gid]
            total = len([c for c in checks.CHECKS if c["group"] == gid])
            passed = sum(1 for r in group_results if r["status"] == "pass")
            failed = sum(1 for r in group_results if r["status"] == "fail")
            skipped = sum(1 for r in group_results if r["status"] == "skip")
            txt = f"{len(group_results)} / {total}  (✅ {passed}, ❌ {failed}"
            if skipped:
                txt += f", ⏭ {skipped}"
            gitem.setText(1, txt + ")")
            if failed:
                gitem.setForeground(1, QtGui.QColor("#f85149"))
            elif len(group_results) == total and total > 0:
                gitem.setForeground(1, QtGui.QColor("#3fb950"))
            else:
                gitem.setForeground(1, QtGui.QColor("#d29922"))
        s.pbar.setValue(s._run_done)
        s._update_summary()
        current = s.tree.currentItem()
        if current is not None and current.data(0, QtCore.Qt.ItemDataRole.UserRole) == cid:
            s._show_detail(cid)

    def _update_summary(s):
        vals = list(s.results.values())
        passed = sum(1 for r in vals if r["status"] == "pass")
        failed = sum(1 for r in vals if r["status"] == "fail")
        skipped = sum(1 for r in vals if r["status"] == "skip")
        elapsed = sum(r["elapsed"] for r in vals)
        s.card_total["value"].setText(str(len(checks.CHECKS)))
        s.card_pass["value"].setText(str(passed))
        s.card_fail["value"].setText(str(failed))
        s.card_skip["value"].setText(str(skipped))
        s.card_time["value"].setText(f"{elapsed:.2f} с")
        s.card_fail["value"].setStyleSheet(
            f"color:{'#f85149' if failed else '#3fb950'}; font-size:25px; font-weight:800; "
            "border:none; background:transparent;"
        )

    def on_finished(s, results):
        s.btn_run.setEnabled(True)
        s.btn_selected.setEnabled(True)
        s.pbar.setValue(s.pbar.maximum())
        fatal = [r for r in results if r.get("id") == "_fatal"]
        all_summary = checks.summary(list(s.results.values()))
        run_ids = getattr(s, "_run_ids", [c["id"] for c in checks.CHECKS])
        run_results = [s.results[i] for i in run_ids if i in s.results]
        run_summary = checks.summary(run_results)
        is_full_run = len(run_ids) == len(checks.CHECKS)
        if fatal:
            s.lbl_current.setText("Критическая ошибка: " + fatal[0]["detail"])
            ok = False
        else:
            ok = run_summary["ok"] and run_summary["total"] == len(run_ids)
        if ok:
            s._set_status_pill("ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ" if is_full_run
                               else "ВЫБРАННЫЕ ПРОВЕРКИ ПРОЙДЕНЫ", "ok")
            s.lbl_current.setText(
                f"Готово: {run_summary['passed']}/{run_summary['total']} проверок"
                + (f", пропущено {run_summary['skipped']}" if run_summary.get('skipped') else "")
                + f", время {run_summary['elapsed']:.2f} с"
            )
        else:
            s._set_status_pill(f"ОБНАРУЖЕНО ОШИБОК: {run_summary['failed']}", "fail")
            s.lbl_current.setText(
                f"Пройдено {run_summary['passed']}/{run_summary['total']}, "
                f"ошибок {run_summary['failed']}, время {run_summary['elapsed']:.2f} с"
            )
        try:
            journal.write_last_verification(
                LAST_VERIFICATION_PATH, run_summary, run_results, app_version=APP_VERSION)
        except Exception:
            pass
        # выбираем первую ошибку, иначе первую проверку
        failed_ids = [r["id"] for r in run_results if r.get("status") == "fail" and r["id"] in s.items]
        target = s.items.get(failed_ids[0]) if failed_ids else next(iter(s.items.values()), None)
        if target is not None:
            s.tree.setCurrentItem(target)
            s.tree.scrollToItem(target)

        # Discord System Alerts
        parent_main = s.window()
        if hasattr(parent_main, "sys_webhook") and parent_main.sys_webhook:
            if ok:
                send_discord_notification(
                    parent_main.sys_webhook, "✅ Автопроверка",
                    f"Пройдено {run_summary['passed']}/{run_summary['total']} проверок. Система готова к работе.")
            else:
                send_discord_notification(
                    parent_main.sys_webhook, "❌ Автопроверка",
                    f"Обнаружено ошибок: {run_summary['failed']} из {run_summary['total']}. Требуется внимание.")

    # ---------- детали и экспорт ----------
    def _on_selection(s, current, previous=None):
        if current is None:
            return
        cid = current.data(0, QtCore.Qt.ItemDataRole.UserRole)
        if cid:
            s._show_detail(cid)

    def _show_detail(s, cid):
        import html as _html
        check = checks.CHECKS_BY_ID.get(cid)
        if not check:
            return
        res = s.results.get(cid)
        group_title = next((g[1] for g in checks.GROUPS if g[0] == check["group"]), "")
        parts = [
            f"<h3 style='color:#58a6ff; margin:2px 0 4px 0;'>{_html.escape(check['title'])}</h3>",
            f"<div style='color:#8b949e; margin-bottom:6px;'>Группа: {_html.escape(group_title)}"
            f" &nbsp;|&nbsp; ID: <code>{_html.escape(check['id'])}</code></div>",
            f"<p style='margin:4px 0;'>{_html.escape(check.get('desc', ''))}</p>",
        ]
        if res is None:
            parts.append("<p style='color:#d29922;'>Проверка ещё не выполнялась.</p>")
        else:
            if res["status"] == "pass":
                badge = "<span style='color:#3fb950; font-weight:700;'>✅ ПРОЙДЕНО</span>"
            elif res["status"] == "skip":
                badge = "<span style='color:#58a6ff; font-weight:700;'>⏭ ПРОПУЩЕНО</span>"
            else:
                badge = "<span style='color:#f85149; font-weight:700;'>❌ ОШИБКА</span>"
            parts.append(
                f"<p style='margin:6px 0;'>{badge} &nbsp; "
                f"<span style='color:#8b949e;'>время: {res['elapsed']:.3f} с</span></p>"
            )
            parts.append(
                "<div style='background:#161b22; border:1px solid #30363d; "
                "border-radius:6px; padding:8px; font-family:Consolas, monospace;'>"
                f"{_html.escape(res['detail'])}</div>"
            )
            if res["status"] == "fail" and res.get("traceback"):
                parts.append(
                    "<pre style='color:#f85149; background:#1a1012; border:1px solid #5a1e22; "
                    "padding:8px; border-radius:6px; white-space:pre-wrap;'>"
                    f"{_html.escape(res['traceback'])}</pre>"
                )
        s.details.setHtml("".join(parts))

    def _ordered_results(s):
        return [s.results[c["id"]] for c in checks.CHECKS if c["id"] in s.results]

    def copy_report(s):
        results = s._ordered_results()
        if not results:
            return
        QtWidgets.QApplication.clipboard().setText(checks.format_report(results))
        s.lbl_current.setText("Отчёт скопирован в буфер обмена")

    def export_report(s):
        results = s._ordered_results()
        if not results:
            QtWidgets.QMessageBox.information(
                s, "Экспорт отчёта", "Сначала выполните хотя бы одну проверку.")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Сохранить отчёт о верификации", "verification_report.txt",
            "Текстовый отчёт (*.txt);;JSON (*.json)"
        )
        if not path:
            return
        try:
            if path.lower().endswith(".json"):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({
                        "summary": checks.summary(results),
                        "results": results,
                    }, f, ensure_ascii=False, indent=2)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(checks.format_report(results))
            s.lbl_current.setText(f"Отчёт сохранён: {path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(s, "Ошибка экспорта", f"{type(e).__name__}: {e}")
class ReplTab(QtWidgets.QWidget):
    def __init__(s, main_window):
        super().__init__()
        s.main_win = main_window
        layout = QtWidgets.QVBoxLayout(s)
        
        layout.addWidget(QtWidgets.QLabel("<b>Интерактивная консоль Python</b> (доступны переменные <code>P</code> и <code>main</code>)"))
        
        s.editor = QtWidgets.QPlainTextEdit()
        s.editor.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; font-family: Consolas; font-size: 14px;")
        s.editor.setPlaceholderText("Введите код (например: print(P.CP_MAT['вода'])) и нажмите Ctrl+Enter...")
        layout.addWidget(s.editor)
        
        btn_run = QtWidgets.QPushButton("▶ Выполнить код")
        btn_run.setStyleSheet("background: #2e7d32; color: white; font-weight: bold; padding: 5px;")
        btn_run.clicked.connect(s.execute_code)
        layout.addWidget(btn_run)
        
        layout.addWidget(QtWidgets.QLabel("<b>Вывод:</b>"))
        s.out = QtWidgets.QPlainTextEdit()
        s.out.setReadOnly(True)
        s.out.setStyleSheet("background-color: #000000; color: #00ffcc; font-family: Consolas; font-size: 13px;")
        layout.addWidget(s.out)
        
        # Горячая клавиша Ctrl+Enter для запуска
        shortcut = QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Return"), s.editor)
        shortcut.activated.connect(s.execute_code)

    def execute_code(s):
        code = s.editor.toPlainText()
        if not code.strip(): return
        
        import io, contextlib
        import physics as P
        
        # Создаем окружение, где доступны физика и главное окно
        env = {"P": P, "main": s.main_win, "s": s}
        
        # Перехватываем print()
        f = io.StringIO()
        try:
            with contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
                exec(code, env)
            result = f.getvalue()
            if result: s.out.appendPlainText(result)
        except Exception as e:
            s.out.appendPlainText(f"❌ Ошибка:\n{type(e).__name__}: {e}")
class NistValidationTab(QtWidgets.QWidget):
    def __init__(s):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(s)
        
        top = QtWidgets.QHBoxLayout()
        s.cb_type = QtWidgets.QComboBox()
        s.cb_type.addItems(["Заряженные частицы (NIST PSTAR)", "Гамма-кванты (NIST XCOM)"])
        s.cb_type.currentIndexChanged.connect(s.update_ui)
        
        s.btn_calc = QtWidgets.QPushButton("▶ Сравнить с NIST")
        s.btn_calc.setStyleSheet("background:#1565c0; color:white; font-weight:bold; padding: 4px;")
        s.btn_calc.clicked.connect(s.run_validation)
        
        top.addWidget(QtWidgets.QLabel("Тип валидации:"))
        top.addWidget(s.cb_type)
        top.addWidget(s.btn_calc)
        top.addStretch()
        layout.addLayout(top)
        
        s.fig = Figure(figsize=(8, 6), tight_layout=True)
        s.canvas = FigureCanvas(s.fig)
        layout.addWidget(s.canvas)
        
        s.info = QtWidgets.QLabel("Выберите тип и нажмите 'Сравнить'.")
        s.info.setStyleSheet("color: #8888aa; font-style: italic;")
        layout.addWidget(s.info)
        
    def update_ui(s):
        s.fig.clear()
        s.canvas.draw()
        
    def run_validation(s):
        import traceback
        s.fig.clear()
        try:
            ax1 = s.fig.add_subplot(121)
            ax2 = s.fig.add_subplot(122)

            if s.cb_type.currentIndex() == 0:
                # ==================== ПРОТОНЫ (PSTAR) ====================
                try:
                    from scipy.interpolate import PchipInterpolator
                except ImportError:
                    raise ImportError("Установите scipy: pip install scipy")

                mat = P.CP_MAT["вода"]
                nist_E  = np.array([10, 20, 50, 100, 200, 500], dtype=float)
                # NIST PSTAR, Water, Liquid — electronic stopping power (MeV cm²/g)
                nist_SP = np.array([45.64, 26.05, 12.44, 7.286, 4.491, 2.743])
                my_E = np.linspace(10, 500, 100)
                rho = mat["rho"] if isinstance(mat, dict) else getattr(mat, "density", 1.0)

                my_SP = [P.sp_heavy(E, P.MP, 1, mat) / rho for E in my_E]
                my_SP = np.array(my_SP, dtype=float)

                good = np.isfinite(my_SP) & (my_SP > 0)
                if good.sum() == 0: raise RuntimeError("sp_heavy вернул нули/NaN")

                ax1.plot(my_E[good], my_SP[good], 'b-', lw=2, label='Prometheus Core')
                ax1.plot(nist_E, nist_SP, 'ro', ms=6, label='NIST PSTAR')
                ax1.set_xscale('log'); ax1.set_yscale('log')
                ax1.set_title("Тормозная способность протонов (вода)")
                ax1.set_xlabel("Энергия, МэВ"); ax1.set_ylabel("dE/dx, МэВ·см²/г")
                ax1.legend(); ax1.grid(alpha=0.3, which="both")

                log_nist_E = np.log10(nist_E)
                log_nist_SP = np.log10(nist_SP)
                log_my_E = np.log10(my_E[good])
                
                spline = PchipInterpolator(log_nist_E, log_nist_SP)
                interp_nist = 10 ** spline(log_my_E)
                
                rel_err = np.abs((my_SP[good] - interp_nist) / interp_nist) * 100
                ax2.plot(my_E[good], rel_err, 'g-', lw=2)
                ax2.axhline(1.0, color='orange', ls='--', lw=0.8, label='1 %')
                ax2.set_title("Отклонение от NIST PSTAR")
                ax2.set_xlabel("Энергия, МэВ"); ax2.set_ylabel("Погрешность, %")
                ax2.legend(); ax2.grid(alpha=0.3)

                s.info.setText(f"Средняя погрешность: {np.mean(rel_err):.2f}% | Макс: {np.max(rel_err):.2f}%")
                s.info.setStyleSheet("color: #66bb6a; font-weight: bold;")

            else:
                # ==================== ГАММА (XCOM) ====================
                # Сравниваем собственную таблицу Prometheus (свинец) с эталонными
                # значениями NIST XCOM. Не используем xraylib в рантайме: в его
                # таблицах сплайнов данные выше ~0.8 МэВ недоступны.
                import validator

                mat = P.make_gamma_mat("lead")
                ref_pts = validator.NIST_REF["lead"]
                ref_E = np.array(sorted(ref_pts), dtype=float)
                ref_mu = np.array([ref_pts[e] for e in ref_E], dtype=float)
                my_mu = np.array([mat.mu_rho(e) for e in ref_E], dtype=float)

                if len(ref_E) == 0 or np.any(my_mu <= 0):
                    raise RuntimeError("Не удалось получить данные для XCOM-валидации")

                smooth_E = np.logspace(np.log10(max(mat.Emin, 1e-2)), np.log10(mat.Emax), 200)
                smooth_mu = np.array([mat.mu_rho(e) for e in smooth_E], dtype=float)

                ax1.plot(smooth_E, smooth_mu, 'b-', lw=2, label='Prometheus Core')
                ax1.plot(ref_E, ref_mu, 'ro', ms=5, label='NIST XCOM')
                ax1.set_xscale('log'); ax1.set_yscale('log')
                ax1.set_title("Массовое ослабление (свинец)")
                ax1.set_xlabel("Энергия, МэВ"); ax1.set_ylabel("μ/ρ, см²/г")
                ax1.legend(); ax1.grid(alpha=0.3, which="both")

                rel_err = np.abs((my_mu - ref_mu) / ref_mu) * 100

                ax2.plot(ref_E, rel_err, 'go-', lw=1.5, ms=5)
                ax2.axhline(1.0, color='orange', ls='--', lw=0.8, label='1 %')
                ax2.set_yscale('log')
                ax2.set_title("Отклонение от NIST XCOM")
                ax2.set_xlabel("Энергия, МэВ"); ax2.set_ylabel("Погрешность, %")
                ax2.legend(); ax2.grid(alpha=0.3, which="both")

                mean_err = float(np.mean(rel_err))
                max_err = float(np.max(rel_err))
                if max_err <= 1.0:
                    s.info.setText(f"✅ XCOM: средняя погрешность {mean_err:.2f}% | макс {max_err:.2f}%")
                    s.info.setStyleSheet("color: #66bb6a; font-weight: bold;")
                else:
                    s.info.setText(
                        f"⚠️ XCOM: средняя {mean_err:.2f}% | макс {max_err:.2f}% "
                        f"(расхождение > 1%)"
                    )
                    s.info.setStyleSheet("color: #ffa726; font-weight: bold;")

            s.fig.tight_layout()
            s.canvas.draw()

        except Exception as e:
            # ВОТ ЭТОТ БЛОК EXCEPT ЗАКРЫВАЕТ ФУНКЦИЮ (БЕЗ НЕГО БЫЛА ОШИБКА)
            s.fig.clear()
            ax = s.fig.add_subplot(111)
            ax.axis('off')
            ax.text(0.5, 0.55, "Ошибка валидации:", ha='center', va='center', fontsize=16, color='crimson', weight='bold')
            ax.text(0.5, 0.45, f"{type(e).__name__}: {e}", ha='center', va='center', fontsize=11, color='black', wrap=True)
            s.canvas.draw()
            s.info.setText(f"❌ {type(e).__name__}: {e}")
            s.info.setStyleSheet("color: #ef5350; font-weight: bold;")
            traceback.print_exc()

class JsonInspectorTab(QtWidgets.QWidget):
    def __init__(s):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(s)
        
        top = QtWidgets.QHBoxLayout()
        s.cb_files = QtWidgets.QComboBox()
        s.cb_files.addItems(["materials.json", "isotopes.json", "custom_isotopes.json", "history.json"])
        s.cb_files.currentTextChanged.connect(s.load_json)
        
        btn_reload = QtWidgets.QPushButton("🔄 Обновить")
        btn_reload.clicked.connect(lambda: s.load_json(s.cb_files.currentText()))
        
        top.addWidget(QtWidgets.QLabel("Файл базы данных:"))
        top.addWidget(s.cb_files)
        top.addWidget(btn_reload)
        top.addStretch()
        layout.addLayout(top)
        
        s.txt = QtWidgets.QPlainTextEdit()
        s.txt.setReadOnly(True)
        s.txt.setStyleSheet("background-color: #1e1e1e; color: #00ffcc; font-family: Consolas; font-size: 13px;")
        layout.addWidget(s.txt)
        
        s.load_json("materials.json")
        
    def load_json(s, filename):
        path_data = os.path.join(P.DATA_DIR, filename)
        path_out = os.path.join(P.OUT_DIR, filename)
        path = path_data if os.path.exists(path_data) else path_out
        
        if not os.path.exists(path):
            s.txt.setPlainText(f"Файл не найден: {path}")
            return
            
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            s.txt.setPlainText(json.dumps(data, indent=4, ensure_ascii=False))
        except Exception as e:
            s.txt.setPlainText(f"Ошибка чтения JSON: {e}")
            
def load_plugins(app_instance):
    plugin_dir = os.path.join(os.path.dirname(__file__), "plugins")
    if not os.path.exists(plugin_dir): return
    sys.path.insert(0, plugin_dir)
    for file in glob.glob(os.path.join(plugin_dir, "*.py")):
        if os.path.basename(file) == "__init__.py": continue
        try:
            mod_name = os.path.basename(file)[:-3]
            spec = importlib.util.spec_from_file_location(mod_name, file)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "register"):
                mod.register(app_instance)
                print(f"[PLUGIN] Загружен: {mod_name}")
        except Exception as e:
            print(f"[PLUGIN] Ошибка загрузки {file}: {e}")
# ==========================================
# СЦЕНАРИИ, ПРЕСЕТЫ И БИБЛИОТЕКА СЦЕНАРИЕВ
# ==========================================
SCENARIO_VERSION = 1


def scenario_dir():
    path = os.path.join(P.OUT_DIR, "scenarios")
    os.makedirs(path, exist_ok=True)
    return path


def _gamma_preset(mat, iso, R=10.0, geom="Сфера", n=100000, seed=42,
                  src_radius=0.0, layers=None):
    return {
        "gamma": {
            "mat": mat, "iso": iso, "geom": geom, "R": float(R),
            "n": int(n), "seed": int(seed), "source_radius": float(src_radius),
            "abs": False, "act": 1.0, "au": "МБк", "t": 1.0, "tu": "ч",
            "layers": layers or [
                {"mat": "lead", "thick": 2.0},
                {"mat": "polyethylene", "thick": 10.0},
                {"mat": "concrete", "thick": 0.0},
            ],
        }
    }


SCENARIO_PRESETS = {
    "Am-241 · воздух, сфера 10 см": {
        "description": "Калибровочный источник Am-241 (59.5 кэВ) в воздушной сфере R=10 см.",
        "data": _gamma_preset("air", "Am-241", 10.0, "Сфера", 100000),
    },
    "Cs-137 · свинцовая сфера 5 см": {
        "description": "Cs-137 (661.7 кэВ) в свинцовой сфере R=5 см — классическая защита.",
        "data": _gamma_preset("lead", "Cs-137", 5.0, "Сфера", 100000),
    },
    "Co-60 · слои Pb + полиэтилен + бетон": {
        "description": "Плоская многослойная защита: свинец 2 см, полиэтилен 10 см, бетон 10 см; Co-60 (1.17/1.33 МэВ).",
        "data": _gamma_preset("lead", "Co-60", 22.0, "Плоский слой", 100000,
                              layers=[
                                  {"mat": "lead", "thick": 2.0},
                                  {"mat": "polyethylene", "thick": 10.0},
                                  {"mat": "concrete", "thick": 10.0},
                              ]),
    },
    "Cs-137 · вода 20 см (ослабление)": {
        "description": "Cs-137 в водяной сфере R=20 см — проверка закона Бугера и рассеяния.",
        "data": _gamma_preset("water", "Cs-137", 20.0, "Сфера", 100000),
    },
    "Протоны 100 МэВ в воде": {
        "description": "Пробег, кривая Брэгга и страгглинг протонов 100 МэВ в воде.",
        "data": {
            "charged": {
                "particle": "протон", "mode": "База данных", "mat": "вода",
                "Z": 7.42, "A": 18.015, "rho": 1.0, "I": 75.0, "E": 100.0,
            }
        },
    },
    "Альфа 5 МэВ в воде": {
        "description": "Альфа-частицы 5 МэВ в воде: короткий пробег и высокая ЛПЭ.",
        "data": {
            "charged": {
                "particle": "альфа", "mode": "База данных", "mat": "вода",
                "Z": 7.42, "A": 18.015, "rho": 1.0, "I": 75.0, "E": 5.0,
            }
        },
    },
    "Электроны 1 МэВ в воде": {
        "description": "CSDA-пробег и тормозная способность электронов 1 МэВ в воде.",
        "data": {
            "charged": {
                "particle": "электрон", "mode": "База данных", "mat": "вода",
                "Z": 7.42, "A": 18.015, "rho": 1.0, "I": 75.0, "E": 1.0,
            }
        },
    },
    "Нейтроны Cf-252 · вода 30 см": {
        "description": "Спектр деления Cf-252 в водяной сфере R=30 см (OpenMC через Docker/WSL).",
        "data": {
            "neutron": {
                "mat": "water", "engine": "Docker (Рекомендуется)",
                "spec": "Спектр Cf-252", "R": 30.0, "E": 2.0,
                "n": 10000, "b": 20, "mesh": 80,
            }
        },
    },
    "Sweep · Cs-137 в свинце 1–10 см": {
        "description": "Параметрический анализ ослабления Cs-137 в свинце от 1 до 10 см с шагом 1 см.",
        "data": {
            "sweep": {
                "mat": "lead", "iso": "Cs-137", "start": 1.0, "end": 10.0,
                "step": 1.0, "n": 50000,
            }
        },
    },
}


class ScenarioLibraryDialog(QtWidgets.QDialog):
    """Библиотека пресетов и пользовательских сценариев расчётов."""

    def __init__(s, main_win, parent=None):
        super().__init__(parent or main_win)
        s.main = main_win
        s.setWindowTitle("Библиотека сценариев")
        s.resize(900, 600)
        s.setMinimumSize(720, 480)

        root = QtWidgets.QVBoxLayout(s)
        title = QtWidgets.QLabel("📚 Библиотека сценариев расчётов")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #e6edf3;")
        root.addWidget(title)
        hint = QtWidgets.QLabel(
            "Готовые пресеты и ваши сохранённые сценарии. Выберите сценарий и нажмите «Применить».")
        hint.setStyleSheet("color: #8b949e;")
        root.addWidget(hint)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        s.list_w = QtWidgets.QListWidget()
        s.list_w.setStyleSheet(
            "QListWidget { background:#0d1117; border:1px solid #30363d; "
            "border-radius:8px; padding:4px; }"
            "QListWidget::item { padding:7px 6px; border-radius:4px; }"
            "QListWidget::item:selected { background:#1f6feb55; color:#e6edf3; }")
        s.list_w.currentItemChanged.connect(s._on_select)
        s.list_w.itemDoubleClicked.connect(lambda *_: s.apply_selected())

        s.details = QtWidgets.QTextBrowser()
        s.details.setStyleSheet(
            "QTextBrowser { background:#0d1117; border:1px solid #30363d; "
            "border-radius:8px; padding:8px; }")
        splitter.addWidget(s.list_w)
        splitter.addWidget(s.details)
        splitter.setSizes([330, 520])
        root.addWidget(splitter, 1)

        btns = QtWidgets.QHBoxLayout()
        s.btn_apply = QtWidgets.QPushButton("▶ Применить")
        s.btn_apply.setStyleSheet(
            "background:#238636; color:white; font-weight:700; padding:8px 16px; "
            "border:1px solid #2ea043; border-radius:6px;")
        s.btn_apply.clicked.connect(s.apply_selected)

        s.btn_save = QtWidgets.QPushButton("💾 Сохранить текущий...")
        s.btn_save.clicked.connect(s.save_current)

        s.btn_import = QtWidgets.QPushButton("📥 Импорт...")
        s.btn_import.clicked.connect(s.import_scenario)

        s.btn_export = QtWidgets.QPushButton("📤 Экспорт...")
        s.btn_export.clicked.connect(s.export_selected)

        s.btn_delete = QtWidgets.QPushButton("🗑 Удалить")
        s.btn_delete.clicked.connect(s.delete_selected)

        btn_close = QtWidgets.QPushButton("Закрыть")
        btn_close.clicked.connect(s.accept)

        btns.addWidget(s.btn_apply)
        btns.addWidget(s.btn_save)
        btns.addWidget(s.btn_import)
        btns.addWidget(s.btn_export)
        btns.addWidget(s.btn_delete)
        btns.addStretch(1)
        btns.addWidget(btn_close)
        root.addLayout(btns)

        s.refresh()

    def refresh(s, select_key=None):
        s.list_w.clear()
        for name, rec in SCENARIO_PRESETS.items():
            item = QtWidgets.QListWidgetItem(f"★  {name}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, {
                "kind": "preset", "name": name,
                "description": rec.get("description", ""),
                "data": rec["data"],
            })
            s.list_w.addItem(item)
            if select_key == ("preset", name):
                s.list_w.setCurrentItem(item)
        folder = scenario_dir()
        files = sorted(glob.glob(os.path.join(folder, "*.json")))
        for path in files:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                continue
            name = data.get("name") or os.path.splitext(os.path.basename(path))[0]
            item = QtWidgets.QListWidgetItem(f"💾  {name}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, {
                "kind": "user", "name": name, "path": path,
                "description": data.get("description", ""),
                "data": data.get("scenario", data),
            })
            s.list_w.addItem(item)
            if select_key == ("user", name):
                s.list_w.setCurrentItem(item)
        if s.list_w.count() and s.list_w.currentItem() is None:
            s.list_w.setCurrentRow(0)
        if s.list_w.count() == 0:
            s.details.setHtml("<p style='color:#8b949e;'>Список сценариев пуст.</p>")
        s._update_buttons()

    def _update_buttons(s):
        rec = s._selected_record()
        is_user = bool(rec and rec["kind"] == "user")
        s.btn_apply.setEnabled(rec is not None)
        s.btn_export.setEnabled(rec is not None)
        s.btn_delete.setEnabled(is_user)

    def _selected_record(s):
        item = s.list_w.currentItem()
        if item is None:
            return None
        return item.data(QtCore.Qt.ItemDataRole.UserRole)

    def _on_select(s, current, previous=None):
        s._update_buttons()
        rec = s._selected_record()
        if rec is None:
            s.details.setHtml("")
            return
        import html as _html
        data = rec["data"]
        parts = [f"<h3 style='color:#58a6ff; margin:2px 0;'>{_html.escape(rec['name'])}</h3>"]
        if rec.get("description"):
            parts.append(f"<p style='color:#c9d1d9;'>{_html.escape(rec['description'])}</p>")
        parts.append(
            "<p style='color:#8b949e;'>Тип: "
            + ("готовый пресет" if rec["kind"] == "preset" else "пользовательский сценарий")
            + "</p>")
        if rec["kind"] == "user" and rec.get("path"):
            parts.append(
                f"<p style='color:#8b949e;'>Файл: <code>{_html.escape(rec['path'])}</code></p>")

        def section(title, payload):
            if not isinstance(payload, dict) or not payload:
                return ""
            rows = "".join(
                f"<tr><td style='color:#8b949e; padding:2px 10px 2px 0;'>{_html.escape(str(k))}</td>"
                f"<td style='color:#e6edf3; padding:2px 0;'>{_html.escape(str(v))}</td></tr>"
                for k, v in payload.items() if not isinstance(v, (dict, list))
            )
            if not rows:
                return ""
            return (f"<h4 style='color:#d2a8ff; margin:10px 0 4px 0;'>{title}</h4>"
                    f"<table style='font-size:12px;'>{rows}</table>")

        if "gamma" in data:
            g = data["gamma"]
            parts.append(section("☢ Гамма-расчёт", {
                "Материал": g.get("mat"), "Изотоп": g.get("iso"),
                "Геометрия": g.get("geom"), "Размер, см": g.get("R"),
                "Историй": g.get("n"), "Seed": g.get("seed"),
                "Радиус источника": g.get("source_radius", 0.0),
                "Абс. доза": g.get("abs"),
            }))
            layers = g.get("layers") or []
            if g.get("geom") == "Плоский слой" and layers:
                rows = "".join(
                    f"<tr><td style='color:#8b949e; padding:2px 10px 2px 0;'>Слой {i+1}</td>"
                    f"<td>{_html.escape(str(l.get('mat')))} — {l.get('thick')} см</td></tr>"
                    for i, l in enumerate(layers))
                parts.append(f"<table style='font-size:12px;'>{rows}</table>")
        if "charged" in data:
            parts.append(section("⚡ Заряженные частицы", data["charged"]))
        if "neutron" in data:
            parts.append(section("⚛ Нейтроны", data["neutron"]))
        if "sweep" in data:
            parts.append(section("◫ Параметрический анализ", data["sweep"]))
        s.details.setHtml("".join(parts))

    def apply_selected(s):
        rec = s._selected_record()
        if rec is None:
            return
        try:
            s.main.apply_scenario(rec["data"])
            s.main._mark_dirty()
            s.main.con.append(f"[СЦЕНАРИЙ] Применён: {rec['name']}")
            s.accept()
        except Exception as e:
            QtWidgets.QMessageBox.critical(
                s, "Ошибка сценария", f"Не удалось применить сценарий:\n{e}")

    def save_current(s):
        name, ok = QtWidgets.QInputDialog.getText(
            s, "Сохранить сценарий", "Название сценария:")
        if not ok or not name.strip():
            return
        name = name.strip()
        desc, _ = QtWidgets.QInputDialog.getText(
            s, "Описание", "Краткое описание (необязательно):")
        scenario = s.main.collect_scenario(name=name, description=desc.strip())
        safe = "".join(ch if ch.isalnum() or ch in " -_()" else "_" for ch in name).strip() or "scenario"
        path = os.path.join(scenario_dir(), safe + ".json")
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({
                    "name": name, "description": desc.strip(),
                    "app_version": APP_VERSION, "version": SCENARIO_VERSION,
                    "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "scenario": scenario,
                }, f, ensure_ascii=False, indent=2)
            s.main.con.append(f"[СЦЕНАРИЙ] Сохранён: {path}")
            s.refresh(select_key=("user", name))
        except Exception as e:
            QtWidgets.QMessageBox.critical(s, "Ошибка сохранения", str(e))

    def delete_selected(s):
        rec = s._selected_record()
        if rec is None or rec["kind"] != "user":
            return
        ans = QtWidgets.QMessageBox.question(
            s, "Удалить сценарий", f"Удалить «{rec['name']}»?",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
        if ans != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            os.remove(rec["path"])
            s.main.con.append(f"[СЦЕНАРИЙ] Удалён: {rec['name']}")
            s.refresh()
        except Exception as e:
            QtWidgets.QMessageBox.critical(s, "Ошибка удаления", str(e))

    def import_scenario(s):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            s, "Импорт сценария", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if "scenario" in raw and isinstance(raw["scenario"], dict):
                name = raw.get("name") or os.path.splitext(os.path.basename(path))[0]
                desc = raw.get("description", "")
                data = raw["scenario"]
            else:
                name = raw.get("name") or os.path.splitext(os.path.basename(path))[0]
                desc = raw.get("description", "")
                data = raw
            target_name = name
            base = "".join(ch if ch.isalnum() or ch in " -_()" else "_" for ch in name).strip() or "scenario"
            target = os.path.join(scenario_dir(), base + ".json")
            n = 2
            while os.path.exists(target):
                target_name = f"{name} ({n})"
                target = os.path.join(scenario_dir(), base + f"_{n}.json")
                n += 1
            with open(target, "w", encoding="utf-8") as f:
                json.dump({
                    "name": target_name, "description": desc,
                    "app_version": APP_VERSION, "version": SCENARIO_VERSION,
                    "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "scenario": data,
                }, f, ensure_ascii=False, indent=2)
            s.main.con.append(f"[СЦЕНАРИЙ] Импортирован: {target}")
            s.refresh(select_key=("user", target_name))
        except Exception as e:
            QtWidgets.QMessageBox.critical(s, "Ошибка импорта", str(e))

    def export_selected(s):
        rec = s._selected_record()
        if rec is None:
            return
        default = "".join(ch if ch.isalnum() or ch in " -_()" else "_" for ch in rec["name"]).strip() or "scenario"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Экспорт сценария", default + ".json", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({
                    "name": rec["name"], "description": rec.get("description", ""),
                    "app_version": APP_VERSION, "version": SCENARIO_VERSION,
                    "scenario": rec["data"],
                }, f, ensure_ascii=False, indent=2)
            s.main.con.append(f"[СЦЕНАРИЙ] Экспортирован: {path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(s, "Ошибка экспорта", str(e))


class Main(QtWidgets.QMainWindow):
    def __init__(s):
        super().__init__()
        s.setWindowTitle(f"Prometheus Core v{APP_VERSION}")
        s.setWindowIcon(make_app_icon())
        s.dark_mode = True
        
        # ==========================================
        # 1. СОЗДАЕМ КОНСОЛЬ И ЛОГГЕР (СНАЧАЛА)
        # ==========================================
        s.con = QtWidgets.QTextEdit()
        s.con.setReadOnly(True)
        s.con.setStyleSheet("font-family: Consolas; font-size: 12px; background: #010409; color: #c9d1d9; border: none;")
        s.con.setMinimumHeight(150) 
        
        P.attach_log_widget(s.con); P.setup_log_file(OUT)
        
        # Создаем функцию-обертку для передачи в вкладки
        def console(msg): P.plog(msg)

        # ==========================================
        # 2. СОЗДАЕМ ВСЕ ВКЛАДКИ
        # ==========================================
        s.gtab = GammaTab(console)
        s.ctab = ChargedTab(console)
        s.ntab = NeutronTab(console)
        s.sweep_tab = SweepTab(console) # Вкладка Парам. анализ
        s.jsontab = JsonInspectorTab()
        s.gentab = GeneratorTab(console, s.gtab)
        s.sandbox = SandboxTab(console)
        s.clitab = CliTab(console)
        s.idetab = IdeTab(console)
        s.statstab = StatsTab(console)
        s.repltab = ReplTab(s)
        s.nist_tab = NistValidationTab()
        
        # ==========================================
        # 3. СОБИРАЕМ ВКЛАДКИ В ЦЕНТРАЛЬНЫЙ ВИДЖЕТ
        # ==========================================
        s.tabs = QtWidgets.QTabWidget()
        s.tabs.addTab(s.gtab, "\u2622 Гамма")              # ☢
        s.tabs.addTab(s.ctab, "\u26A1 Заряженные")          # ⚡
        s.tabs.addTab(s.ntab, "\u269B Нейтроны")            # ⚛
        s.tabs.addTab(s.sweep_tab, "\u25EB Парам. анализ")  # ◫
        s.tabs.addTab(s.jsontab, "\u2315 Инспектор данных") # ⌕
        s.tabs.addTab(s.gentab, "\u2699 Генератор")         # ⚙
        s.tabs.addTab(s.sandbox, "\u2756 Песочница")        # ❖
        s.tabs.addTab(s.clitab, "\u2328 CLI-Конструктор")   # ⌨
        
        tabl = s._mat_table()
        s.tabs.addTab(tabl, "\u25A4 Таблица материалов")    # ▤
        
        s.tabs.addTab(s.idetab, "\u270E Мини-IDE")          # ✎
        s.tabs.addTab(s.statstab, "\u2585 Статистика")      # ▅
        s.tabs.addTab(s.repltab, "\u276F_ Dev-Консоль")     # ❯_
        s.tabs.addTab(s.nist_tab, "\u2714 NIST Валидация")  # ✔
        
        # КРИТИЧЕСКИ ВАЖНО: Устанавливаем вкладки в центр окна
        s.setCentralWidget(s.tabs)

        # ==========================================
        # 4. ДОБАВЛЯЕМ ДОК-ПАНЕЛЬ (КОНСОЛЬ)
        # ==========================================

        s.dock_console = QtWidgets.QDockWidget("Системный лог", s)
        s.dock_console.setObjectName("ConsoleDock")
        s.dock_console.setWidget(s.con)
        s.dock_console.setFeatures(QtWidgets.QDockWidget.DockWidgetClosable | QtWidgets.QDockWidget.DockWidgetFloatable | QtWidgets.QDockWidget.DockWidgetMovable)
        
        s.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, s.dock_console)
        s.resizeDocks([s.dock_console], [200], QtCore.Qt.Orientation.Vertical)
        
        # Кастомный заголовок для консоли с кнопкой "Очистить"
        btn_clear_main_log = QtWidgets.QPushButton("Очистить")
        btn_clear_main_log.setStyleSheet("background: #21262d; color: #c9d1d9; border: 1px solid #30363d; padding: 2px 8px; font-size: 11px;")
        btn_clear_main_log.clicked.connect(s.con.clear)
        
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        
        title_bar_widget = QtWidgets.QWidget()
        title_bar_layout = QtWidgets.QHBoxLayout(title_bar_widget)
        title_bar_layout.setContentsMargins(0, 0, 0, 0)
        title_bar_layout.addWidget(QtWidgets.QLabel("СИСТЕМНЫЙ ЛОГ"))
        title_bar_layout.addWidget(spacer)
        title_bar_layout.addWidget(btn_clear_main_log)
        s.dock_console.setTitleBarWidget(title_bar_widget)

        # ==========================================
        # 5. МЕНЮ
        # ==========================================
        menubar = s.menuBar()
        # Фиксированная высота строки меню — кнопка проверки всегда ровно по центру
        s.MENUBAR_H = 33
        menubar.setFixedHeight(s.MENUBAR_H)
        
        # Файл
        file_menu = menubar.addMenu("Файл")
        act_save = QtGui.QAction("Сохранить (Ctrl+S)", s); act_save.triggered.connect(s.save_session); file_menu.addAction(act_save)
        act_load = QtGui.QAction("Загрузить (Ctrl+O)", s); act_load.triggered.connect(s.load_session); file_menu.addAction(act_load)
        act_lib = QtGui.QAction("Библиотека сценариев...", s); act_lib.triggered.connect(s.open_scenario_library); file_menu.addAction(act_lib)
        file_menu.addSeparator()
        act_journal = QtGui.QAction("Журнал расчётов (Ctrl+J)", s); act_journal.triggered.connect(s.open_journal); file_menu.addAction(act_journal)
        file_menu.addSeparator(); act_exit = QtGui.QAction("Выход", s); act_exit.triggered.connect(s.close); file_menu.addAction(act_exit)
        
        # Вид
        view_menu = menubar.addMenu("Вид")
        act_theme = QtGui.QAction("Сменить тему (Ctrl+T)", s); act_theme.triggered.connect(s.toggle_theme); view_menu.addAction(act_theme)
        act_dash = QtGui.QAction("Дашборд / обзор (Ctrl+D)", s); act_dash.triggered.connect(s.open_dashboard); view_menu.addAction(act_dash)
        act_pal = QtGui.QAction("Командная палитра (Ctrl+K)", s); act_pal.triggered.connect(s.open_command_palette); view_menu.addAction(act_pal)
        view_menu.addSeparator()
        act_toggle_con = s.dock_console.toggleViewAction()
        act_toggle_con.setText("Показать/Скрыть консоль")
        view_menu.addAction(act_toggle_con)
        
        # Единая компактная кнопка проверки в строке меню (справа) с выпадающим меню
        s.verify_corner = QtWidgets.QWidget(s)
        s.verify_corner.setObjectName("verifyCorner")
        s.verify_corner.setStyleSheet("QWidget#verifyCorner { background: transparent; }")
        s.verify_corner.setFixedHeight(s.MENUBAR_H)
        corner_lay = QtWidgets.QHBoxLayout(s.verify_corner)
        corner_lay.setContentsMargins(4, 4, 10, 4)
        corner_lay.setSpacing(0)
        s.btn_menu_verify = QtWidgets.QToolButton(s.verify_corner)
        s.btn_menu_verify.setText("🛡 Проверка")
        s.btn_menu_verify.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        s.btn_menu_verify.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        s.btn_menu_verify.setFixedHeight(25)
        s.btn_menu_verify.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        s.btn_menu_verify.setToolTip(
            "Центр верификации и автопроверок.\n"
            "Клик — открыть и сразу запустить все проверки (F3).\n"
            "Стрелка — открыть центр (F2) / NIST-валидация."
        )
        s.btn_menu_verify.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        s.btn_menu_verify.setStyleSheet(
            "QToolButton { background:#173a2a; color:#56d364; border:1px solid #2ea043; "
            "border-radius:6px; padding:0px 9px; font-weight:700; font-size:12px; }"
            "QToolButton:hover { background:#1f5138; color:#7ee787; border-color:#3fb950; }"
            "QToolButton:pressed { background:#12301f; }"
            "QToolButton::menu-button { border:none; width:14px; }"
        )
        verify_popup = QtWidgets.QMenu(s.btn_menu_verify)
        act_p_center = verify_popup.addAction("🛡  Открыть центр верификации  (F2)")
        act_p_center.triggered.connect(lambda: s.open_test_center(False))
        act_p_run = verify_popup.addAction("▶  Запустить все проверки  (F3)")
        act_p_run.triggered.connect(lambda: s.open_test_center(True))
        verify_popup.addSeparator()
        act_p_nist = verify_popup.addAction("✔  NIST Валидация (вкладка)")
        act_p_nist.triggered.connect(s.open_nist_tab)
        s.btn_menu_verify.setMenu(verify_popup)
        s.btn_menu_verify.clicked.connect(lambda: s.open_test_center(True))
        corner_lay.addWidget(s.btn_menu_verify, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        menubar.setCornerWidget(s.verify_corner, QtCore.Qt.Corner.TopRightCorner)
        s.verify_corner_aligner = _CornerAligner(menubar, s.verify_corner)

        # Справка
        help_menu = menubar.addMenu("Справка")
        s.rad_webhook = ""
        s.sys_webhook = ""
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    s.rad_webhook = cfg.get("discord_webhook_radiation", "")
                    s.sys_webhook = cfg.get("discord_webhook_system", "")
            except Exception as e: 
                print(f"Ошибка чтения конфига: {e}")

        act_discord = QtGui.QAction("Настройки Discord...", s); act_discord.triggered.connect(s.setup_discord); help_menu.addAction(act_discord)
        act_hotkeys = QtGui.QAction("Горячие клавиши (F1)", s); act_hotkeys.triggered.connect(s.show_hotkeys); help_menu.addAction(act_hotkeys)
        help_menu.addSeparator()
        
        act_prof = QtGui.QAction("Профайлер Монте-Карло", s); act_prof.triggered.connect(s.run_profiler); help_menu.addAction(act_prof)
        act_bug = QtGui.QAction("Сформировать Баг-репорт (ZIP)", s); act_bug.triggered.connect(s.generate_bug_report); help_menu.addAction(act_bug)
        help_menu.addSeparator()
        act_about = QtGui.QAction("О программе", s); act_about.triggered.connect(lambda: AboutDialog(s).exec()); help_menu.addAction(act_about)

        # ==========================================
        # 6. СТАТУС БАР, ТАЙМЕРЫ И ГОРЯЧИЕ КЛАВИШИ
        # ==========================================
        s.status = s.statusBar()
        s.status.showMessage(f"Готово | Материалов: {len(P.GAMMA_MATS)} | Изотопов: {len(P.ISOTOPES)} | Центр верификации: F2 / F3")
        
        s.lbl_cpu = QtWidgets.QLabel("CPU: 0% | RAM: 0%")
        s.lbl_cpu.setStyleSheet("color: #58a6ff; font-weight: bold; margin-right: 15px; font-family: Consolas;")
        s.status.addPermanentWidget(s.lbl_cpu)
        
        s.sys_timer = QtCore.QTimer(s)
        s.sys_timer.timeout.connect(s.update_sys_monitor)
        s.sys_timer.start(1000)
        
        # Шорткаты
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+R"), s, activated=s.run_active_tab)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+E"), s, activated=s.export_active_tab)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+S"), s, activated=s.save_session)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+O"), s, activated=s.load_session)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+T"), s, activated=s.toggle_theme)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+K"), s, activated=s.open_command_palette)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+J"), s, activated=s.open_journal)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+D"), s, activated=s.open_dashboard)
        QtGui.QShortcut(QtGui.QKeySequence("F1"), s, activated=s.show_hotkeys)
        QtGui.QShortcut(QtGui.QKeySequence("F2"), s, activated=lambda: s.open_test_center(False))
        QtGui.QShortcut(QtGui.QKeySequence("F3"), s, activated=lambda: s.open_test_center(True))
        
        # Обновление статистики при переходе на вкладку
        s.tabs.currentChanged.connect(s._on_tab_changed)

        # Применяем тему по умолчанию
        app = QtWidgets.QApplication.instance()
        app.setStyleSheet(THEME_DARK)

        # Загружаем плагины (если они есть)
        if 'load_plugins' in globals():
            load_plugins(s)

        # --- UX: отслеживание изменений, автосохранение сессии, дашборд ---
        s._base_title = f"Prometheus Core v{APP_VERSION}"
        s._dirty = False
        s._loading = False
        s._dash = None
        s._install_dirty_hooks()
        s._restore_autosave()
        s._autosave_timer = QtCore.QTimer(s)
        s._autosave_timer.timeout.connect(s._periodic_autosave)
        s._autosave_timer.start(60000)
        s._dirty = False
        s._update_title()
        QtCore.QTimer.singleShot(150, s._show_startup_dashboard)

    # ==========================================
    # МЕТОДЫ КЛАССА MAIN
    # ==========================================
    def open_nist_tab(s):
        # Переключаем вкладку на NIST Валидацию
        s.tabs.setCurrentWidget(s.nist_tab)

    def open_test_center(s, auto_run=False):
        """Открывает центр верификации; при auto_run сразу запускает все проверки."""
        dlg = TestSuiteDialog(s, auto_run=auto_run)
        dlg.exec()

    # ==========================================
    # ЖУРНАЛ, ДАШБОРД, ПАЛИТРА И СЕССИЯ
    # ==========================================
    def open_journal(s):
        dlg = JournalDialog(s, main_win=s)
        dlg.exec()
        try:
            s.statstab.refresh_stats()
        except Exception:
            pass

    def open_dashboard(s):
        DashboardDialog(s).exec()

    def open_command_palette(s):
        CommandPalette(s).exec()

    def _show_startup_dashboard(s):
        try:
            if s._dash is not None:
                s._dash.raise_()
                s._dash.activateWindow()
                return
            dlg = DashboardDialog(s)
            dlg.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
            s._dash = dlg
            dlg.destroyed.connect(lambda *_: setattr(s, "_dash", None))
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
        except Exception:
            s._dash = None

    def _on_tab_changed(s, idx):
        try:
            if s.tabs.widget(idx) == s.statstab:
                s.statstab.refresh_stats()
        except Exception:
            pass
        s._update_title()

    def _update_title(s):
        try:
            tab = s.tabs.tabText(s.tabs.currentIndex()) if hasattr(s, "tabs") else ""
        except Exception:
            tab = ""
        mark = " *" if getattr(s, "_dirty", False) else ""
        title = f"{getattr(s, '_base_title', 'Prometheus Core')} — {tab}{mark}" if tab else getattr(s, "_base_title", "Prometheus Core")
        s.setWindowTitle(title)

    def _install_dirty_hooks(s):
        s._loading = True
        try:
            for w in s.tabs.findChildren(QtWidgets.QComboBox):
                w.currentIndexChanged.connect(s._mark_dirty)
            for w in s.tabs.findChildren(QtWidgets.QAbstractSpinBox):
                w.valueChanged.connect(s._mark_dirty)
            for w in s.tabs.findChildren(QtWidgets.QCheckBox):
                w.toggled.connect(s._mark_dirty)
            for w in s.tabs.findChildren(QtWidgets.QLineEdit):
                w.textEdited.connect(s._mark_dirty)
        except Exception:
            pass
        finally:
            s._loading = False

    def _mark_dirty(s, *_):
        if getattr(s, "_loading", False):
            return
        if not getattr(s, "_dirty", False):
            s._dirty = True
            s._update_title()

    def _autosave_path(s):
        try:
            os.makedirs(P.OUT_DIR, exist_ok=True)
        except Exception:
            pass
        return os.path.join(P.OUT_DIR, "session.json")

    def _collect_autosave(s):
        return {
            "app_version": APP_VERSION,
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "theme": "dark" if s.dark_mode else "light",
            "tab": int(s.tabs.currentIndex()),
            "window": [int(s.width()), int(s.height())],
            "console_visible": bool(s.dock_console.isVisible()),
            "scenario": s.collect_scenario(name="autosave"),
        }

    def save_autosave(s, quiet=True):
        try:
            payload = s._collect_autosave()
            path = s._autosave_path()
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
            s._dirty = False
            s._update_title()
            if not quiet:
                s.con.append(f"[СЕССИЯ] Автосохранение: {path}")
            return path
        except Exception as exc:
            if not quiet:
                s.con.append(f"[СЕССИЯ] Ошибка автосохранения: {exc}")
            return None

    def _periodic_autosave(s):
        if getattr(s, "_dirty", False):
            s.save_autosave(quiet=True)

    def _restore_autosave(s):
        path = s._autosave_path()
        if not os.path.exists(path):
            return False
        prev_loading = getattr(s, "_loading", False)
        s._loading = True
        restored = False
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                return False
            scenario = payload.get("scenario")
            if isinstance(scenario, dict):
                s.apply_scenario(scenario)
                restored = True
            if payload.get("theme") == "light" and s.dark_mode:
                s.toggle_theme()
            win = payload.get("window")
            if isinstance(win, (list, tuple)) and len(win) == 2:
                try:
                    s.resize(max(900, int(win[0])), max(600, int(win[1])))
                except Exception:
                    pass
            if payload.get("console_visible") is False:
                s.dock_console.setVisible(False)
            tab = payload.get("tab")
            if isinstance(tab, int) and 0 <= tab < s.tabs.count():
                s.tabs.setCurrentIndex(tab)
            s.con.append(f"[СЕССИЯ] Восстановлена из {path}")
        except Exception as exc:
            try:
                s.con.append(f"[СЕССИЯ] Не удалось восстановить сессию: {exc}")
            except Exception:
                pass
        finally:
            s._loading = prev_loading
            s._dirty = False
            s._update_title()
        return restored

    def rerun_from_journal(s, entry):
        """Подставляет параметры записи журнала и запускает расчёт заново."""
        if not isinstance(entry, dict):
            return
        module = str(entry.get("module", ""))
        p = entry.get("params") if isinstance(entry.get("params"), dict) else {}
        r = entry.get("result") if isinstance(entry.get("result"), dict) else {}
        prev_loading = s._loading
        s._loading = True
        try:
            if module == "Гамма":
                gt = s.gtab
                mat = p.get("материал") or p.get("mat")
                if mat in P.GAMMA_MATS:
                    gt.sel_mat = mat
                    gt.btn_mat.setText(mat)
                iso = p.get("изотоп") or p.get("iso")
                if iso in P.ISOTOPES:
                    gt.sel_iso = iso
                    gt.btn_iso.setText(iso)
                geom_code = p.get("геометрия") or p.get("geom") or "sphere"
                geom_label = next((lbl for lbl, code in gt.GEOM_MAP.items()
                                   if code == geom_code), None)
                if geom_label:
                    gt.cb_geom.setCurrentText(geom_label)
                layers = p.get("слои") or p.get("layers") or []
                if isinstance(layers, list) and any(isinstance(x, dict) for x in layers):
                    for i in range(3):
                        layer = layers[i] if i < len(layers) and isinstance(layers[i], dict) else {}
                        btn = gt.tbl_layers.cellWidget(i, 0)
                        spin = gt.tbl_layers.cellWidget(i, 1)
                        if btn is not None and layer.get("mat") in P.GAMMA_MATS:
                            btn.setText(layer["mat"])
                        if spin is not None:
                            try:
                                spin.setValue(float(layer.get("thick", 0.0)))
                            except Exception:
                                pass
                R = p.get("R_см", p.get("R"))
                if R is not None:
                    try:
                        gt.sp_R.setValue(float(R))
                    except Exception:
                        pass
                H = p.get("H_см", p.get("H"))
                if H is not None:
                    try:
                        gt.sp_H.setValue(float(H))
                    except Exception:
                        pass
                n = p.get("историй", p.get("n_hist", p.get("n")))
                if n is not None:
                    try:
                        gt.sp_n.setValue(int(n))
                    except Exception:
                        pass
                seed = entry.get("seed") if entry.get("seed") is not None else p.get("seed")
                if seed is not None:
                    try:
                        gt.sp_seed.setValue(int(seed))
                    except Exception:
                        pass
                shape = p.get("форма_источника") or p.get("source_shape")
                if shape:
                    idx = gt.cb_src_shape.findData(str(shape))
                    if idx >= 0:
                        gt.cb_src_shape.setCurrentIndex(idx)
                src_r = p.get("радиус_источника", p.get("source_radius"))
                if src_r is not None:
                    try:
                        gt.sp_src_r.setValue(float(src_r))
                    except Exception:
                        pass
                src_len = p.get("длина_источника", p.get("source_length"))
                if src_len is not None:
                    try:
                        gt.sp_src_len.setValue(float(src_len))
                    except Exception:
                        pass
                off = p.get("смещение") or p.get("source_offset")
                if isinstance(off, (list, tuple)) and len(off) >= 3:
                    for widget, val in zip((gt.sp_ox, gt.sp_oy, gt.sp_oz), off[:3]):
                        try:
                            widget.setValue(float(val))
                        except Exception:
                            pass
                tol = p.get("допуск_сходимости")
                try:
                    gt.sp_conv.setValue(float(tol) * 100.0 if tol else 0.0)
                except Exception:
                    pass
                gt.validate()
                s.tabs.setCurrentWidget(gt)
                s._loading = prev_loading
                s.con.append(f"[ЖУРНАЛ] Повтор расчёта Гамма (ID {entry.get('id')})")
                gt.run()
                return
            if module == "Заряженные":
                ct = s.ctab
                particle = p.get("частица") or p.get("particle")
                if particle in P.PARTICLES:
                    ct.cb_p.setCurrentText(particle)
                mode = p.get("режим")
                if mode in ("База данных", "Ручной ввод"):
                    ct.cb_mode.setCurrentText(mode)
                mat = p.get("материал") or p.get("mat")
                if ct.cb_mode.currentText() == "База данных" and mat in P.CP_MAT:
                    ct.sel_mat = mat
                    ct.btn_mat.setText(mat)
                    ct.update_mat_info()
                for key, widget in (("Z", ct.sp_Z), ("A", ct.sp_A),
                                    ("rho", ct.sp_rho), ("I", ct.sp_I)):
                    if p.get(key) is not None:
                        try:
                            widget.setValue(float(p[key]))
                        except Exception:
                            pass
                E = p.get("энергия_МэВ", p.get("E", p.get("energy")))
                if E is not None:
                    try:
                        ct.sp_E.setValue(float(E))
                    except Exception:
                        pass
                s.tabs.setCurrentWidget(ct)
                s._loading = prev_loading
                s.con.append(f"[ЖУРНАЛ] Повтор расчёта Заряженные (ID {entry.get('id')})")
                ct.run()
                return
            if module == "Нейтроны":
                nt = s.ntab
                mat = p.get("материал")
                if mat:
                    nt.sel_mat = str(mat)
                    nt.btn_m.setText(str(mat))
                spec = p.get("спектр")
                if spec and nt.cb_spec.findText(str(spec)) >= 0:
                    nt.cb_spec.setCurrentText(str(spec))
                for key, widget in (("радиус_см", nt.sp_R), ("энергия_МэВ", nt.sp_E)):
                    if p.get(key) is not None:
                        try:
                            widget.setValue(float(p[key]))
                        except Exception:
                            pass
                for key, widget in (("частиц_батч", nt.sp_n), ("батчей", nt.sp_b),
                                    ("сетка", nt.sp_mesh)):
                    if p.get(key) is not None:
                        try:
                            widget.setValue(int(p[key]))
                        except Exception:
                            pass
                s.tabs.setCurrentWidget(nt)
                s._loading = prev_loading
                s.con.append(f"[ЖУРНАЛ] Повтор расчёта Нейтроны (ID {entry.get('id')})")
                nt.run()
                return
            if module == "Sweep":
                st = s.sweep_tab
                if p.get("материал") in P.GAMMA_MATS:
                    st.sel_mat = p["материал"]
                    st.btn_mat.setText(st.sel_mat)
                if p.get("изотоп") in P.ISOTOPES:
                    st.sel_iso = p["изотоп"]
                    st.btn_iso.setText(st.sel_iso)
                for key, widget in (("толщина_от_см", st.sp_start),
                                    ("толщина_до_см", st.sp_end),
                                    ("шаг_см", st.sp_step)):
                    if p.get(key) is not None:
                        try:
                            widget.setValue(float(p[key]))
                        except Exception:
                            pass
                if p.get("историй_на_шаг") is not None:
                    try:
                        st.sp_n.setValue(int(p["историй_на_шаг"]))
                    except Exception:
                        pass
                s.tabs.setCurrentWidget(st)
                s._loading = prev_loading
                s.con.append(f"[ЖУРНАЛ] Повтор расчёта Sweep (ID {entry.get('id')})")
                st.run()
                return
            s.con.append(f"[ЖУРНАЛ] Повтор для модуля «{module}» не поддерживается")
        except Exception as exc:
            s.con.append(f"[ЖУРНАЛ] Ошибка повторного запуска: {exc}")
        finally:
            if s._loading != prev_loading:
                s._loading = prev_loading

    def update_sys_monitor(s):
        try:
            cpu = psutil.cpu_percent()
            ram = psutil.virtual_memory().percent
            s.lbl_cpu.setText(f"CPU: {cpu:02.0f}% | RAM: {ram:02.0f}%")
        except: pass

    def collect_scenario(s, name="", description=""):
        g = s.gtab
        layers = []
        for i in range(3):
            btn = g.tbl_layers.cellWidget(i, 0)
            spin = g.tbl_layers.cellWidget(i, 1)
            if btn is not None and spin is not None:
                layers.append({"mat": btn.text(), "thick": float(spin.value())})
        gamma = {
            "mat": g.sel_mat, "iso": g.sel_iso,
            "geom": g.cb_geom.currentText(), "R": float(g.sp_R.value()),
            "H": float(g.sp_H.value()),
            "n": int(g.sp_n.value()), "seed": int(g.sp_seed.value()),
            "source_radius": float(g.sp_src_r.value()),
            "source_shape": g.cb_src_shape.currentData(),
            "source_length": float(g.sp_src_len.value()),
            "offset": [float(g.sp_ox.value()), float(g.sp_oy.value()),
                       float(g.sp_oz.value())],
            "conv_tol": (float(g.sp_conv.value()) if g.sp_conv.value() > 0 else None),
            "abs": bool(g.chk_abs.isChecked()),
            "act": float(g.sp_act.value()), "au": g.cb_au.currentText(),
            "t": float(g.sp_t.value()), "tu": g.cb_tu.currentText(),
            "layers": layers,
        }
        c = s.ctab
        charged = {
            "particle": c.cb_p.currentText(), "mode": c.cb_mode.currentText(),
            "mat": c.sel_mat, "Z": float(c.sp_Z.value()), "A": float(c.sp_A.value()),
            "rho": float(c.sp_rho.value()), "I": float(c.sp_I.value()),
            "E": float(c.sp_E.value()),
        }
        nt = s.ntab
        neutron = {
            "mat": nt.sel_mat, "engine": nt.cb_engine.currentText(),
            "spec": nt.cb_spec.currentText(), "R": float(nt.sp_R.value()),
            "E": float(nt.sp_E.value()), "n": int(nt.sp_n.value()),
            "b": int(nt.sp_b.value()), "mesh": int(nt.sp_mesh.value()),
        }
        sw = s.sweep_tab
        sweep = {
            "mat": sw.sel_mat, "iso": sw.sel_iso,
            "start": float(sw.sp_start.value()), "end": float(sw.sp_end.value()),
            "step": float(sw.sp_step.value()), "n": int(sw.sp_n.value()),
        }
        return {
            "version": SCENARIO_VERSION, "name": name,
            "description": description, "gamma": gamma,
            "charged": charged, "neutron": neutron, "sweep": sweep,
        }

    def apply_scenario(s, state):
        if not isinstance(state, dict):
            raise ValueError("Сценарий должен быть JSON-объектом")
        if "scenario" in state and isinstance(state["scenario"], dict):
            state = state["scenario"]
        g = state.get("gamma")
        if isinstance(g, dict):
            gt = s.gtab
            if g.get("mat") in P.GAMMA_MATS:
                gt.sel_mat = g["mat"]; gt.btn_mat.setText(g["mat"])
            if g.get("iso") in P.ISOTOPES:
                gt.sel_iso = g["iso"]; gt.btn_iso.setText(g["iso"])
            geom = g.get("geom")
            if geom in ("Сфера", "Плоский слой", "Сферические слои", "Цилиндр"):
                gt.cb_geom.setCurrentText(geom)
            layers = g.get("layers") or []
            for i in range(min(3, len(layers))):
                layer = layers[i] if isinstance(layers[i], dict) else {}
                btn = gt.tbl_layers.cellWidget(i, 0)
                spin = gt.tbl_layers.cellWidget(i, 1)
                if btn is not None and layer.get("mat") in P.GAMMA_MATS:
                    btn.setText(layer["mat"])
                if spin is not None and "thick" in layer:
                    try:
                        spin.setValue(float(layer["thick"]))
                    except Exception:
                        pass
            if "R" in g:
                try:
                    gt.sp_R.setValue(float(g["R"]))
                except Exception:
                    pass
            if "H" in g:
                try:
                    gt.sp_H.setValue(float(g["H"]))
                except Exception:
                    pass
            for key, widget in (("n", gt.sp_n), ("seed", gt.sp_seed)):
                if key in g:
                    try:
                        widget.setValue(int(g[key]))
                    except Exception:
                        pass
            if "source_radius" in g:
                try:
                    gt.sp_src_r.setValue(float(g["source_radius"]))
                except Exception:
                    pass
            if "source_shape" in g:
                idx = gt.cb_src_shape.findData(str(g.get("source_shape")))
                if idx >= 0:
                    gt.cb_src_shape.setCurrentIndex(idx)
            if "source_length" in g:
                try:
                    gt.sp_src_len.setValue(float(g["source_length"]))
                except Exception:
                    pass
            off = g.get("offset")
            if isinstance(off, (list, tuple)) and len(off) >= 3:
                for widget, val in zip((gt.sp_ox, gt.sp_oy, gt.sp_oz), off[:3]):
                    try:
                        widget.setValue(float(val))
                    except Exception:
                        pass
            if "conv_tol" in g:
                try:
                    # В сценарии conv_tol хранится в процентах (как в поле UI)
                    tol = g["conv_tol"]
                    gt.sp_conv.setValue(float(tol) if tol else 0.0)
                except Exception:
                    pass
            if "abs" in g:
                gt.chk_abs.setChecked(bool(g["abs"]))
            if "act" in g:
                try:
                    gt.sp_act.setValue(float(g["act"]))
                except Exception:
                    pass
            if g.get("au") in P.ACTIVITY_U:
                gt.cb_au.setCurrentText(g["au"])
            if "t" in g:
                try:
                    gt.sp_t.setValue(float(g["t"]))
                except Exception:
                    pass
            if g.get("tu") in P.TIME_U:
                gt.cb_tu.setCurrentText(g["tu"])
            gt.validate()
        c = state.get("charged")
        if isinstance(c, dict):
            ct = s.ctab
            if c.get("particle") in P.PARTICLES:
                ct.cb_p.setCurrentText(c["particle"])
            if c.get("mode") in ("База данных", "Ручной ввод"):
                ct.cb_mode.setCurrentText(c["mode"])
            if c.get("mat") in P.CP_MAT:
                ct.sel_mat = c["mat"]; ct.btn_mat.setText(c["mat"])
                ct.update_mat_info()
            for key, widget in (("Z", ct.sp_Z), ("A", ct.sp_A),
                                ("rho", ct.sp_rho), ("I", ct.sp_I),
                                ("E", ct.sp_E)):
                if key in c:
                    try:
                        widget.setValue(float(c[key]))
                    except Exception:
                        pass
        n = state.get("neutron")
        if isinstance(n, dict):
            nt = s.ntab
            if "mat" in n:
                nt.sel_mat = str(n["mat"]); nt.btn_m.setText(str(n["mat"]))
            if "engine" in n and nt.cb_engine.findText(n["engine"]) >= 0:
                nt.cb_engine.setCurrentText(n["engine"])
            if "spec" in n and nt.cb_spec.findText(n["spec"]) >= 0:
                nt.cb_spec.setCurrentText(n["spec"])
            for key, widget in (("R", nt.sp_R), ("E", nt.sp_E),
                                ("n", nt.sp_n), ("b", nt.sp_b),
                                ("mesh", nt.sp_mesh)):
                if key in n:
                    try:
                        val = float(n[key]) if key in ("R", "E") else int(n[key])
                        widget.setValue(val)
                    except Exception:
                        pass
        sw = state.get("sweep")
        if isinstance(sw, dict):
            st = s.sweep_tab
            if sw.get("mat") in P.GAMMA_MATS:
                st.sel_mat = sw["mat"]; st.btn_mat.setText(sw["mat"])
            if sw.get("iso") in P.ISOTOPES:
                st.sel_iso = sw["iso"]; st.btn_iso.setText(sw["iso"])
            for key, widget in (("start", st.sp_start), ("end", st.sp_end),
                                ("step", st.sp_step)):
                if key in sw:
                    try:
                        widget.setValue(float(sw[key]))
                    except Exception:
                        pass
            if "n" in sw:
                try:
                    st.sp_n.setValue(int(sw["n"]))
                except Exception:
                    pass

    def save_session(s):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            s, "Сохранить сценарий", "scenario.json", "JSON (*.json)")
        if not path:
            return
        try:
            name = os.path.splitext(os.path.basename(path))[0]
            state = s.collect_scenario(name=name)
            payload = {
                "name": name, "description": "", "app_version": APP_VERSION,
                "version": SCENARIO_VERSION,
                "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                "scenario": state,
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            s._dirty = False
            s._update_title()
            s.con.append(f"[СИСТЕМА] Сценарий сохранён в {path}")
        except Exception as e:
            s.con.append(f"[ОШИБКА] Не удалось сохранить сценарий: {e}")

    def load_session(s):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            s, "Загрузить сценарий", "", "JSON (*.json)")
        if not path:
            return
        prev_loading = s._loading
        s._loading = True
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
            s.apply_scenario(state)
            s._loading = prev_loading
            s._dirty = False
            s._update_title()
            s.con.append(f"[СИСТЕМА] Сценарий загружен из {path}")
        except Exception as e:
            s.con.append(f"[ОШИБКА] Не удалось загрузить сценарий: {e}")
        finally:
            s._loading = prev_loading

    def open_scenario_library(s):
        ScenarioLibraryDialog(s).exec()

    def toggle_theme(s):
        s.dark_mode = not s.dark_mode
        app = QtWidgets.QApplication.instance()
        
        if s.dark_mode:
            app.setStyleSheet(THEME_DARK)
            s.con.append("[СИСТЕМА] Включена темная тема (GitHub Dark)")
            bg_color = '#161b22'
            ax_color = '#0d1117'
            text_color = '#c9d1d9'
        else:
            app.setStyleSheet(THEME_LIGHT)
            s.con.append("[СИСТЕМА] Включена светлая тема")
            bg_color = '#ffffff'
            ax_color = '#f6f8fa'
            text_color = '#24292f'
            
        # Перекрашиваем все открытые графики
        for tab in [s.gtab, s.ctab, s.ntab, s.sweep_tab, s.statstab]:
            if hasattr(tab, 'fig'):
                tab.fig.patch.set_facecolor(bg_color)
                for ax in tab.fig.axes:
                    ax.set_facecolor(ax_color)
                    ax.tick_params(colors=text_color)
                    ax.xaxis.label.set_color(text_color)
                    ax.yaxis.label.set_color(text_color)
                    ax.title.set_color(text_color)
                    for spine in ax.spines.values():
                        spine.set_color(text_color)
                if hasattr(tab, 'canvas'):
                    tab.canvas.draw_idle()
                    
        app.processEvents()
        if hasattr(s, "_mark_dirty"):
            s._mark_dirty()

    def _mat_table(s):
        tbl = QtWidgets.QTableWidget()
        tbl.setColumnCount(5)
        tbl.setHorizontalHeaderLabels(["Материал", "Z", "A", "Плотность (г/см³)", "I (эВ)"])
        tbl.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        tbl.setRowCount(len(P.CP_MAT))
        for i, (name, data) in enumerate(P.CP_MAT.items()):
            tbl.setItem(i, 0, QtWidgets.QTableWidgetItem(name))
            tbl.setItem(i, 1, QtWidgets.QTableWidgetItem(str(data.get("Z", "-"))))
            tbl.setItem(i, 2, QtWidgets.QTableWidgetItem(str(data.get("A", "-"))))
            tbl.setItem(i, 3, QtWidgets.QTableWidgetItem(str(data.get("rho", "-"))))
            tbl.setItem(i, 4, QtWidgets.QTableWidgetItem(str(data.get("I", "-"))))
        return tbl

    def run_active_tab(s):
        idx = s.tabs.currentIndex()
        widget = s.tabs.widget(idx)
        if hasattr(widget, 'run'): widget.run()
        elif hasattr(widget, 'run_validation'): widget.run_validation()
        
    def export_active_tab(s):
        widget = s.tabs.currentWidget()
        if hasattr(widget, 'export_data'): widget.export_data()

    def show_hotkeys(s): 
        HotkeysDialog(s).exec()

    def setup_discord(s):
        url_rad, ok1 = QtWidgets.QInputDialog.getText(s, "Discord: Radiation Logs", "Вставьте URL вебхука для канала #radiation-logs:", text=s.rad_webhook)
        if not ok1: return
        url_sys, ok2 = QtWidgets.QInputDialog.getText(s, "Discord: System Alerts", "Вставьте URL вебхука для канала #system-alerts:", text=s.sys_webhook)
        if not ok2: return
        s.rad_webhook = url_rad; s.sys_webhook = url_sys
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"discord_webhook_radiation": url_rad, "discord_webhook_system": url_sys}, f)
        s.con.append("[СИСТЕМА] Настройки Discord успешно сохранены.")

    def run_validation(s):
        report = validator.run_validation(log_cb=lambda msg, level="info": P.plog(msg, level))
        dlg = QtWidgets.QDialog(s); dlg.setWindowTitle("Верификация NIST"); dlg.resize(800, 500)
        layout = QtWidgets.QVBoxLayout(dlg); text = QtWidgets.QPlainTextEdit(); text.setPlainText(report); text.setReadOnly(True); layout.addWidget(text)
        btn = QtWidgets.QPushButton("Закрыть"); btn.clicked.connect(dlg.accept); layout.addWidget(btn); dlg.exec()
        
    def run_profiler(s):
        s.con.append("[ПРОФАЙЛЕР] Запуск тестового расчета (10 000 историй)...")
        
        def dummy_calc():
            mat = P.make_gamma_mat("lead")
            spec = P.ISOTOPES["Cs-137"]["lines"]
            P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=10000, geom="sphere")
            
        pr = cProfile.Profile()
        pr.enable()
        dummy_calc()
        pr.disable()
        
        stats = pstats.Stats(pr)
        items = []
        for func, stat in stats.stats.items():
            cc, nc, tt, ct, callers = stat
            filename, lineno, funcname = func
            items.append((funcname, filename, nc, tt, ct))
            
        items.sort(key=lambda x: x[4], reverse=True)
        top_items = items[:15]
        
        dlg = QtWidgets.QDialog(s); dlg.setWindowTitle("Профайлер Монте-Карло (Топ-15 функций)"); dlg.resize(900, 500)
        layout = QtWidgets.QVBoxLayout(dlg)
        
        table = QtWidgets.QTableWidget()
        table.setColumnCount(5)
        table.setHorizontalHeaderLabels(["Функция", "Файл", "Вызовов", "Свое время (с)", "Суммарное (с)"])
        table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        table.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4;")
        table.setRowCount(len(top_items))
        
        for i, (funcname, filename, nc, tt, ct) in enumerate(top_items):
            short_file = os.path.basename(filename)
            table.setItem(i, 0, QtWidgets.QTableWidgetItem(funcname))
            table.setItem(i, 1, QtWidgets.QTableWidgetItem(short_file))
            table.setItem(i, 2, QtWidgets.QTableWidgetItem(str(nc)))
            table.setItem(i, 3, QtWidgets.QTableWidgetItem(f"{tt:.4f}"))
            time_item = QtWidgets.QTableWidgetItem(f"{ct:.4f}")
            if i == 0: time_item.setForeground(QtGui.QColor("#ef5350"))
            table.setItem(i, 4, time_item)
            
        layout.addWidget(table)
        btn_close = QtWidgets.QPushButton("Закрыть"); btn_close.clicked.connect(dlg.accept); layout.addWidget(btn_close)
        dlg.exec()

    def generate_bug_report(s):
        import zipfile, platform, datetime, glob
        reply = QtWidgets.QMessageBox.question(s, "Баг-репорт", "Собрать ZIP-архив с логами и конфигом?", 
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
        if reply != QtWidgets.QMessageBox.StandardButton.Yes: return
        
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_path = os.path.join(P.OUT_DIR, f"bug_report_{ts}.zip")
        try:
            with zipfile.ZipFile(zip_path, 'w') as z:
                sys_info = f"OS: {platform.system()} {platform.release()}\nPython: {sys.version}\n"
                z.writestr("system_info.txt", sys_info)
                if os.path.exists(CONFIG_PATH):
                    try:
                        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                            cfg = json.load(f)
                        for key in ("discord_webhook_radiation", "discord_webhook_system"):
                            if cfg.get(key):
                                cfg[key] = "<redacted>"
                        z.writestr("config_redacted.json", json.dumps(cfg, indent=2, ensure_ascii=False))
                    except Exception:
                        pass
                logs = sorted(glob.glob(os.path.join(P.OUT_DIR, "prom_log_*.txt")))
                if logs: z.write(logs[-1], "last_log.txt")
            s.con.append(f"[СИСТЕМА] Баг-репорт сохранен: {zip_path}")
            QtWidgets.QMessageBox.information(s, "Успех", f"Отчет сохранен:\n{zip_path}")
        except Exception as e:
            s.con.append(f"[ОШИБКА] Не удалось собрать отчет: {e}")

    def closeEvent(s, event):
        try:
            if hasattr(s, "_autosave_timer"):
                s._autosave_timer.stop()
            if hasattr(s, "_collect_autosave"):
                s.save_autosave(quiet=True)
        except Exception:
            pass
        for w in [getattr(s.gtab, "w", None), getattr(s.gtab, "w_att", None), getattr(s.ntab, "w", None), getattr(s.ctab, "w_str", None), getattr(s.ctab, "w_lat", None), getattr(s.sweep_tab, "w", None)]:
            if w and hasattr(w, 'isRunning') and w.isRunning():
                if hasattr(w, 'stop'): w.stop()
                w.wait(2000)
        event.accept()
def main():
    import traceback
    try:
        app = QtWidgets.QApplication(sys.argv)
        app.setStyle("Fusion")
        app.setStyleSheet(THEME_DARK)
        
        # ==========================================
        # СОЗДАНИЕ СТИЛИЗОВАННОЙ ЗАСТАВКИ (800x450)
        # ==========================================
        W, H = 800, 450
        pixmap = QtGui.QPixmap(W, H)
        pixmap.fill(QtGui.QColor("#0a0a0c")) 
        
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        
        # 1. Радиальный градиент
        gradient = QtGui.QRadialGradient(W/2, H/2, W/2)
        gradient.setColorAt(0.0, QtGui.QColor("#102b2b")) 
        gradient.setColorAt(1.0, QtGui.QColor("#0a0a0c")) 
        painter.fillRect(0, 0, W, H, gradient)
        
        # 2. Декоративная сетка
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 10), 1))
        for i in range(0, W, 40): painter.drawLine(i, 0, i, H)
        for i in range(0, H, 40): painter.drawLine(0, i, W, i)
        
        # 3. Атом
        center_x, center_y = W // 2, H // 2 - 20
        for r, alpha in [(30, 20), (20, 50), (10, 255)]:
            painter.setBrush(QtGui.QColor(0, 255, 204, alpha))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.drawEllipse(center_x - r, center_y - r, r*2, r*2)
            
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        for angle in [0, 60, 120]:
            painter.save()
            painter.translate(center_x, center_y)
            painter.rotate(angle)
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 255, 204, 120), 2))
            painter.drawEllipse(-160, -50, 320, 100)
            painter.restore()
            
        # 4. Текст
        font_title = QtGui.QFont("Segoe UI", 42, QtGui.QFont.Weight.Bold)
        painter.setFont(font_title)
        painter.setPen(QtGui.QColor(0, 255, 204, 40))
        painter.drawText(pixmap.rect().adjusted(0, -120, 0, 0), QtCore.Qt.AlignmentFlag.AlignCenter, "PROMETHEUS CORE")
        painter.setPen(QtGui.QColor(0, 255, 204, 80))
        painter.drawText(pixmap.rect().adjusted(0, -120, 0, 0), QtCore.Qt.AlignmentFlag.AlignCenter, "PROMETHEUS CORE")
        painter.setPen(QtGui.QColor("#ffffff"))
        painter.drawText(pixmap.rect().adjusted(0, -120, 0, 0), QtCore.Qt.AlignmentFlag.AlignCenter, "PROMETHEUS CORE")
        
        # 5. Подзаголовок
        font_sub = QtGui.QFont("Consolas", 14)
        painter.setFont(font_sub)
        painter.setPen(QtGui.QColor("#4CAF50"))
        painter.drawText(pixmap.rect().adjusted(0, -40, 0, 0), QtCore.Qt.AlignmentFlag.AlignCenter, "NUCLEAR & RADIATION SIMULATION ENGINE")
        
        painter.setPen(QtGui.QPen(QtGui.QColor("#4CAF50"), 1))
        painter.drawLine(W//2 - 250, H//2 + 25, W//2 - 150, H//2 + 25)
        painter.drawLine(W//2 + 150, H//2 + 25, W//2 + 250, H//2 + 25)
        
        # 7. Статус
        font_status = QtGui.QFont("Consolas", 10)
        painter.setFont(font_status)
        painter.setPen(QtGui.QColor("#888888"))
        painter.drawText(pixmap.rect().adjusted(0, 120, 0, 0), QtCore.Qt.AlignmentFlag.AlignCenter, f"Версия {APP_VERSION}")
        
        painter.setPen(QtGui.QPen(QtGui.QColor("#2e7d32"), 2))
        painter.setBrush(QtGui.QColor("#1e1e1e"))
        painter.drawRect(W//2 - 150, H//2 + 140, 300, 6)
        
        painter.setPen(QtGui.QColor("#4CAF50"))
        painter.drawText(pixmap.rect().adjusted(0, 180, 0, 0), QtCore.Qt.AlignmentFlag.AlignCenter, "Инициализация физического ядра...")
        painter.end()
        
        splash = QtWidgets.QSplashScreen(pixmap, QtCore.Qt.WindowStaysOnTopHint)
        splash.show()
        
        progress = QtWidgets.QProgressBar(splash)
        progress.setGeometry(QtCore.QRect(W//2 - 148, H//2 + 141, 296, 4))
        progress.setStyleSheet("""
            QProgressBar { border: none; background-color: transparent; }
            QProgressBar::chunk { background-color: #00ffcc; }
        """)
        progress.setValue(0)
        progress.show()
        
        app.processEvents()
        
        # Создаем окно
        global w
        w = Main()
        
        def update_progress():
            val = progress.value()
            if val >= 100:
                timer.stop()
                w.showMaximized()  # Разворачиваем
                splash.finish(w)
            else:
                progress.setValue(val + 2) 
                
        timer = QtCore.QTimer()
        timer.timeout.connect(update_progress)
        timer.start(40)
        
        sys.exit(app.exec())
        
    except Exception:
        # Если что-то пошло не так — печатаем ошибку и не закрываем консоль
        print("\n" + "="*60)
        print("КРИТИЧЕСКАЯ ОШИБКА ПРИ ЗАПУСКЕ ПРОГРАММЫ:")
        print("="*60)
        traceback.print_exc()
        print("="*60)
        input("Нажмите Enter, чтобы закрыть это окно...")

if __name__ == "__main__":
    mp.freeze_support()
    main()