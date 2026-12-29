"""
physics.py — физическое ядро Prometheus Core v5
Многослойность, Поляризация, Backscatter + мост в wsl/openmc + docker.
"""
import multiprocessing as mp
from functools import lru_cache
import os
import sys
import math
import time
import json
import subprocess
import tempfile
import datetime
import logging
import shutil
import glob
import numpy as np
try:
    from numba import njit
    HAS_NUMBA = True
except ImportError:
    HAS_NUMBA = False

    def njit(*args, **kwargs):
        if len(args) == 1 and callable(args[0]) and not kwargs:
            return args[0]

        def decorator(f): return f
        return decorator

if getattr(sys, 'frozen', False):
    if hasattr(sys, '_MEIPASS'): BASE_DIR = sys._MEIPASS
    else: BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.path.join(BASE_DIR, "data")
if getattr(sys, 'frozen', False): OUT_DIR = os.path.join(
    os.path.dirname(sys.executable), "output")
else: OUT_DIR = os.path.join(BASE_DIR, "output")

MEC2 = 0.510998950; RE = 2.8179403262e-13; MEV_TO_J = 1.602176634e-13
ME = 0.510998950; MP = 938.272089; MALPHA = 3727.379; K_BB = 0.307075
_Y = 365.25*24*3600; _D = 86400; _H = 3600


def _load(fname):
    p = os.path.join(DATA_DIR, fname)
    if not os.path.isfile(p): raise FileNotFoundError(f"Не найден файл: {p}")
    with open(p, encoding="utf-8") as f: return json.load(f)


_MAT_RAW = _load("materials.json")
_ISO_RAW = _load("isotopes.json")
GAMMA_MATS = {k: v for k, v in _MAT_RAW.items() if not k.startswith("_")}
ISOTOPES = {k: v for k, v in _ISO_RAW.items() if not k.startswith("_")}

ACTIVITY_U = {
    # СИ (Беккерель)
    "мкБк": 1e-6, "мБк": 1e-3, "Бк": 1.0, "кБк": 1e3, "МБк": 1e6,
    "ГБк": 1e9, "ТБк": 1e12, "ПБк": 1e15, "ЭБк": 1e18,
    # Внесистемные (Кюри)
    "нКи": 37.0, "мкКи": 3.7e4, "мКи": 3.7e7, "Ки": 3.7e10,
    "кКи": 3.7e13, "МКи": 3.7e16, "ГКи": 3.7e19
}

TIME_U = {"с": 1.0, "мин": 60.0, "ч": 3600.0, "сут": 86400.0, "год": _Y}

CP_MAT = {
    # ZA — электронная плотность Z/A (с учётом состава для соединений)
    "вода": {"Z": 7.42, "A": 18.015, "rho": 1.0, "I": 75.0, "ZA": 0.5551},
    "воздух": {"Z": 7.64, "A": 14.4, "rho": 0.001205, "I": 85.7, "ZA": 0.4991},
    "ткань": {"Z": 7.5, "A": 18.0, "rho": 1.06, "I": 74.9, "ZA": 0.5494},
    "кость": {"Z": 13.8, "A": 28.0, "rho": 1.92, "I": 91.9, "ZA": 0.5147},
    "алюминий": {"Z": 13, "A": 26.98, "rho": 2.70, "I": 166.0, "ZA": 0.4820},
    "железо": {"Z": 26, "A": 55.845, "rho": 7.874, "I": 286.0, "ZA": 0.4655},
    "медь": {"Z": 29, "A": 63.55, "rho": 8.96, "I": 322.0, "ZA": 0.4564},
    "вольфрам": {"Z": 74, "A": 183.84, "rho": 19.30, "I": 727.0, "ZA": 0.4023},
    "свинец": {"Z": 82, "A": 207.2, "rho": 11.35, "I": 823.0, "ZA": 0.3957},
    "уран": {"Z": 92, "A": 238.03, "rho": 18.95, "I": 890.0, "ZA": 0.3864},
    "полиэтилен": {"Z": 5.53, "A": 13.0, "rho": 0.94, "I": 57.4, "ZA": 0.5697},
    "графит": {"Z": 6, "A": 12.011, "rho": 1.70, "I": 78.0, "ZA": 0.4996},
    "бетон": {"Z": 11.0, "A": 22.0, "rho": 2.30, "I": 135.0, "ZA": 0.5029},
    "цирконий": {"Z": 40, "A": 91.22, "rho": 6.56, "I": 393.0, "ZA": 0.4383},
    "сталь_304": {"Z": 25.7, "A": 55.0, "rho": 8.0, "I": 282.0, "ZA": 0.4658},
    "инконель": {"Z": 27.5, "A": 58.0, "rho": 8.4, "I": 300.0, "ZA": 0.4708},
    "титан": {"Z": 22, "A": 47.87, "rho": 4.43, "I": 233.0, "ZA": 0.4603},
    "бористая_сталь": {"Z": 25.5, "A": 54.0, "rho": 7.8, "I": 280.0, "ZA": 0.4655},
    "кадмий": {"Z": 48, "A": 112.41, "rho": 8.65, "I": 469.0, "ZA": 0.4270},
    "гадолиний": {"Z": 64, "A": 157.25, "rho": 7.9, "I": 591.0, "ZA": 0.4070},
    "висмут": {"Z": 83, "A": 208.98, "rho": 9.78, "I": 823.0, "ZA": 0.3971},
    "жидкий_натрий": {"Z": 11, "A": 22.99, "rho": 0.93, "I": 149.0, "ZA": 0.4783},
}
PARTICLES = {"протон": (MP, 1), "альфа": (MALPHA, 2),
                        "дейтрон": (2*MP, 1), "электрон": (ME, 1)}

# Атомные веса и заряды элементов, используемых в составах материалов
_ATOMIC_WEIGHTS = {
    "H": 1.008, "Li": 6.94, "Be": 9.0122, "B": 10.81, "C": 12.011,
    "N": 14.007, "O": 15.999, "F": 18.998, "Na": 22.990, "Mg": 24.305,
    "Al": 26.982, "Si": 28.085, "P": 30.974, "S": 32.06, "Cl": 35.45,
    "Ar": 39.948, "K": 39.098, "Ca": 40.078, "Ti": 47.867, "V": 50.942,
    "Cr": 51.996, "Mn": 54.938, "Fe": 55.845, "Co": 58.933, "Ni": 58.693,
    "Cu": 63.546, "Zn": 65.38, "Ga": 69.723, "Ge": 72.630,
    "Zr": 91.224, "Nb": 92.906, "Mo": 95.95,
    "Ag": 107.868,
    "Cd": 112.414, "In": 114.818, "Sn": 118.710, "Sb": 121.760,
    "I": 126.904, "W": 183.84, "Au": 196.967, "Hg": 200.592,
    "Pb": 207.2, "Bi": 208.980, "Th": 232.038, "U": 238.029,
}
_ELEMENT_Z = {
    "H": 1, "Li": 3, "Be": 4, "B": 5, "C": 6, "N": 7, "O": 8, "F": 9,
    "Na": 11, "Mg": 12, "Al": 13, "Si": 14, "P": 15, "S": 16, "Cl": 17,
    "Ar": 18, "K": 19, "Ca": 20, "Ti": 22, "V": 23, "Cr": 24, "Mn": 25,
    "Fe": 26, "Co": 27, "Ni": 28, "Cu": 29, "Zn": 30, "Ga": 31, "Ge": 32,
    "Zr": 40, "Nb": 41, "Mo": 42,
    "Ag": 47, "Cd": 48, "In": 49, "Sn": 50, "Sb": 51, "I": 53, "W": 74,
    "Au": 79, "Hg": 80, "Pb": 82, "Bi": 83, "Th": 90, "U": 92,
}


def _comp_props(comp):
    """Возвращает (Z_avg, A_avg, Z/A) по весовым долям элементов."""
    total = sum(w for w in comp.values() if w > 0)
    if total <= 0:
        raise ValueError("Пустой состав материала")
    inv_a = sum(w / _ATOMIC_WEIGHTS[sym] for sym, w in comp.items())
    z_avg = sum((w / _ATOMIC_WEIGHTS[sym]) * _ELEMENT_Z[sym]
                for sym, w in comp.items()) / inv_a
    a_avg = total / inv_a
    za = sum(w * _ELEMENT_Z[sym] / _ATOMIC_WEIGHTS[sym]
             for sym, w in comp.items()) / total
    return z_avg, a_avg, za


def _cp_entry(comp, rho, I):
    z_avg, a_avg, za = _comp_props(comp)
    return {"Z": round(z_avg, 3), "A": round(a_avg, 3), "rho": rho,
            "I": I, "ZA": round(za, 4)}


_CP_EXTRA = {
    "бериллий": ({"Be": 1.0}, 1.85, 63.7),
    "бор": ({"B": 1.0}, 2.34, 76.0),
    "углерод": ({"C": 1.0}, 2.26, 78.0),
    "магний": ({"Mg": 1.0}, 1.738, 156.0),
    "кремний": ({"Si": 1.0}, 2.33, 173.0),
    "сера": ({"S": 1.0}, 2.07, 180.0),
    "кальций": ({"Ca": 1.0}, 1.55, 191.0),
    "хром": ({"Cr": 1.0}, 7.19, 257.0),
    "никель": ({"Ni": 1.0}, 8.9, 311.0),
    "ниобий": ({"Nb": 1.0}, 8.57, 417.0),
    "молибден": ({"Mo": 1.0}, 10.28, 424.0),
    "серебро": ({"Ag": 1.0}, 10.49, 470.0),
    "олово": ({"Sn": 1.0}, 7.31, 488.0),
    "золото": ({"Au": 1.0}, 19.32, 790.0),
    "ванадий": ({"V": 1.0}, 6.11, 245.0),
    "бетон_магнетитовый": ({"Fe": 0.600, "O": 0.250, "Si": 0.050,
                             "Ca": 0.050, "Al": 0.045, "H": 0.005}, 4.0, 150.0),
    "стекло_боросиликатное": ({"Si": 0.38, "O": 0.53, "B": 0.04,
                               "Na": 0.03, "Al": 0.01, "K": 0.01}, 2.23, 130.0),
    "стекло_свинцовое": ({"O": 0.112, "Si": 0.256, "Pb": 0.632}, 4.5, 350.0),
    "полипропилен": ({"C": 0.857, "H": 0.143}, 0.90, 56.7),
    "полистирол": ({"C": 0.923, "H": 0.077}, 1.05, 68.7),
    "пвх": ({"C": 0.384, "H": 0.048, "Cl": 0.568}, 1.40, 108.0),
    "нейлон": ({"C": 0.637, "H": 0.097, "N": 0.124, "O": 0.142}, 1.14, 63.7),
    "резина": ({"C": 0.882, "H": 0.118}, 1.10, 62.0),
    "поликарбонат": ({"C": 0.756, "H": 0.055, "O": 0.189}, 1.20, 73.0),
    "каптон": ({"C": 0.691, "H": 0.026, "N": 0.073, "O": 0.210}, 1.42, 80.0),
    "майлар": ({"C": 0.625, "H": 0.042, "O": 0.333}, 1.40, 78.0),
    "эпоксидная_смола": ({"C": 0.75, "H": 0.07, "O": 0.18}, 1.20, 65.0),
    "силикон": ({"C": 0.324, "H": 0.081, "O": 0.216, "Si": 0.378}, 0.97, 65.0),
    "бумага": ({"C": 0.444, "H": 0.062, "O": 0.494}, 0.80, 68.0),
    "дерево": ({"C": 0.50, "H": 0.06, "O": 0.44}, 0.60, 65.0),
    "кирпич": ({"O": 0.50, "Si": 0.30, "Al": 0.10, "Fe": 0.05, "Ca": 0.05}, 1.80, 140.0),
    "гранит": ({"O": 0.48, "Si": 0.34, "Al": 0.08, "K": 0.04,
                "Na": 0.03, "Fe": 0.03}, 2.70, 150.0),
    "известняк": ({"Ca": 0.400, "C": 0.120, "O": 0.480}, 2.71, 140.0),
    "асфальт": ({"C": 0.85, "H": 0.10, "S": 0.05}, 2.30, 70.0),
    "снег": ({"H": 0.112, "O": 0.888}, 0.30, 75.0),
    "лёд": ({"H": 0.112, "O": 0.888}, 0.917, 75.0),
    "кровь": ({"H": 0.102, "C": 0.110, "N": 0.033, "O": 0.745,
               "Na": 0.001, "P": 0.001, "S": 0.002, "Cl": 0.003,
               "K": 0.002, "Ca": 0.001}, 1.06, 75.2),
    "мозг": ({"H": 0.107, "C": 0.145, "N": 0.022, "O": 0.712,
              "Na": 0.002, "P": 0.002, "S": 0.002, "Cl": 0.003,
              "K": 0.004, "Ca": 0.001}, 1.04, 73.9),
    "печень": ({"H": 0.102, "C": 0.139, "N": 0.030, "O": 0.716,
                "Na": 0.002, "P": 0.003, "S": 0.003, "Cl": 0.002,
                "K": 0.003}, 1.06, 75.0),
    "жир": ({"H": 0.120, "C": 0.768, "N": 0.003, "O": 0.109}, 0.95, 63.2),
    "лёгкое": ({"H": 0.103, "C": 0.105, "N": 0.031, "O": 0.749,
                "Na": 0.002, "P": 0.002, "S": 0.003, "K": 0.002,
                "Ca": 0.001}, 0.26, 74.0),
    "вода_морская": ({"H": 0.108, "O": 0.857, "Na": 0.0108, "Cl": 0.0194,
                      "Mg": 0.0013, "S": 0.0009, "Ca": 0.0004, "K": 0.0004}, 1.025, 75.0),
    "вода_тяжёлая": ({"H": 0.111, "O": 0.889}, 1.11, 75.0),
    "оксид_бериллия": ({"Be": 0.360, "O": 0.640}, 3.01, 63.7),
    "карбид_бора": ({"B": 0.783, "C": 0.217}, 2.52, 84.0),
    "фторид_лития": ({"Li": 0.268, "F": 0.732}, 2.64, 94.0),
    "гидрид_лития": ({"Li": 0.874, "H": 0.126}, 0.78, 37.0),
    "диоксид_кремния": ({"Si": 0.467, "O": 0.533}, 2.20, 139.0),
    "оксид_алюминия": ({"Al": 0.529, "O": 0.471}, 3.95, 145.0),
    "карбонат_кальция": ({"Ca": 0.400, "C": 0.120, "O": 0.480}, 2.71, 140.0),
    "хлорид_натрия": ({"Na": 0.393, "Cl": 0.607}, 2.16, 150.0),
    "иодид_калия": ({"K": 0.236, "I": 0.764}, 3.13, 300.0),
    "фторид_кальция": ({"Ca": 0.513, "F": 0.487}, 3.18, 166.0),
    "оксид_магния": ({"Mg": 0.603, "O": 0.397}, 3.58, 143.0),
    "карбид_кремния": ({"Si": 0.700, "C": 0.300}, 3.21, 135.0),
    "нитрид_алюминия": ({"Al": 0.660, "N": 0.340}, 3.26, 145.0),
    "оксид_свинца": ({"Pb": 0.928, "O": 0.072}, 9.53, 560.0),
    "оксид_висмута": ({"Bi": 0.897, "O": 0.103}, 8.90, 560.0),
    "оксид_урана": ({"U": 0.881, "O": 0.119}, 10.97, 800.0),
    "карбид_вольфрама": ({"W": 0.939, "C": 0.061}, 15.6, 600.0),
    "диоксид_тория": ({"Th": 0.878, "O": 0.122}, 10.0, 750.0),
    "гидрид_циркония": ({"Zr": 0.978, "H": 0.022}, 5.60, 380.0),
    "гидрид_титана": ({"Ti": 0.960, "H": 0.040}, 3.91, 230.0),
    "латунь": ({"Cu": 0.65, "Zn": 0.35}, 8.50, 250.0),
    "бронза": ({"Cu": 0.88, "Sn": 0.12}, 8.80, 270.0),
    "нихром": ({"Ni": 0.80, "Cr": 0.20}, 8.40, 300.0),
    "ковар": ({"Fe": 0.54, "Ni": 0.29, "Co": 0.17}, 8.36, 290.0),
    "припой": ({"Sn": 0.63, "Pb": 0.37}, 8.40, 500.0),
    "сталь_321": ({"Fe": 0.70, "Cr": 0.18, "Ni": 0.10, "Ti": 0.02}, 8.0, 282.0),
    "сталь_430": ({"Fe": 0.82, "Cr": 0.18}, 7.75, 280.0),
    "хастеллой": ({"Ni": 0.57, "Cr": 0.16, "Mo": 0.16, "Fe": 0.06,
                   "W": 0.04, "Co": 0.01}, 8.89, 300.0),
    "монель": ({"Ni": 0.67, "Cu": 0.30, "Fe": 0.03}, 8.80, 300.0),
    "феррит": ({"Fe": 0.724, "O": 0.276}, 5.20, 300.0),
    "гематит": ({"Fe": 0.699, "O": 0.301}, 5.25, 300.0),
    "неопрен": ({"C": 0.543, "H": 0.057, "Cl": 0.400}, 1.23, 90.0),
    "бакелит": ({"C": 0.75, "H": 0.06, "O": 0.19}, 1.40, 65.0),
}
for _name, (_comp, _rho, _I) in _CP_EXTRA.items():
    CP_MAT[_name] = _cp_entry(_comp, _rho, _I)
del _name, _comp, _rho, _I


class GammaMaterial:
    NT = 20000
    _MIN_RHO = {
        "lead": 10.0, "iron": 7.0, "aluminum": 2.0, "copper": 8.0,
        "tungsten": 17.0, "uranium": 17.0, "concrete": 1.8,
    }

    def __init__(self, name, d):
        self.name = name
        self.Z = float(d["Z"])
        self.A = float(d["A"])
        self.density = float(d["rho"])
        
        # Проверка плотности (защита от бага)
        if name in self._MIN_RHO and self.density < self._MIN_RHO[name]:
            raise ValueError(
                f"[{name}] Плотность {self.density} г/см³ подозрительно мала "
                f"(ожидается ≥ {self._MIN_RHO[name]}). Похоже, materials.json "
                f"собран без учёта плотности — перегенерируйте его через update_materials.py."
            )

        E = np.asarray(d["E"], float)
        mu = np.asarray(d["mu"], float)
        mu_pe = np.asarray(d.get("mu_pe", np.zeros_like(mu)), float)
        mu_comp = np.asarray(d.get("mu_comp", np.zeros_like(mu)), float)
        mu_pair = np.asarray(d.get("mu_pair", np.zeros_like(mu)), float)
        mu_coh = np.asarray(d.get("mu_coh", np.zeros_like(mu)), float)

        self._lE = np.log(np.maximum(E, 1e-10))
        self._lMu = np.log(np.maximum(mu, 1e-15))
        self._lMu_pe = np.log(np.maximum(mu_pe, 1e-15))
        self._lMu_comp = np.log(np.maximum(mu_comp, 1e-15))
        self._lMu_pair = np.log(np.maximum(mu_pair, 1e-15))
        self._lMu_coh = np.log(np.maximum(mu_coh, 1e-15))
        self.Emin, self.Emax = float(E[0]), float(E[-1])
        self._build()

    def _build(self):
        lo, hi = math.log(self.Emin), math.log(self.Emax)
        lE = np.linspace(lo, hi, self.NT)
        mu_total = np.exp(np.interp(lE, self._lE, self._lMu))
        mu_pe = np.exp(np.interp(lE, self._lE, self._lMu_pe))
        mu_comp = np.exp(np.interp(lE, self._lE, self._lMu_comp))
        mu_coh = np.exp(np.interp(lE, self._lE, self._lMu_coh))

        self._tm = mu_total * self.density
        safe_mu = np.where(mu_total > 0, mu_total, 1e-30)
        self._c1 = mu_pe / safe_mu
        self._c2 = np.minimum((mu_pe + mu_comp + mu_coh) / safe_mu, 1.0)
        self._t0, self._sc = lo, (self.NT - 1) / (hi - lo)

    def xs(self, E):
        x = (math.log(E) - self._t0) * self._sc
        if x <= 0: return self._tm[0], self._c1[0], self._c2[0]
        n = self.NT - 1
        if x >= n: return self._tm[n], self._c1[n], self._c2[n]
        i = int(x); f = x - i
        m, a, b = self._tm, self._c1, self._c2
        return (m[i]+(m[i+1]-m[i])*f, a[i]+(a[i+1]-a[i])*f, b[i]+(b[i+1]-b[i])*f)

    def mu_rho(self, E): return float(
        np.exp(np.interp(math.log(E), self._lE, self._lMu)))

    def macro(self, E): return self.mu_rho(E) * self.density


@lru_cache(maxsize=128)
def make_gamma_mat(name): return GammaMaterial(name, GAMMA_MATS[name])


# ==========================================
# ПОЛЬЗОВАТЕЛЬСКИЕ МАТЕРИАЛЫ
# ==========================================
CUSTOM_MAT_FILE = os.path.join(OUT_DIR, "custom_materials.json")
XCOM_ELEMENTS_PATH = os.path.join(DATA_DIR, "xcom_elements.json")
_XCOM_ELEMENTS_CACHE = None


def _get_xcom_elements():
    global _XCOM_ELEMENTS_CACHE
    if _XCOM_ELEMENTS_CACHE is None:
        with open(XCOM_ELEMENTS_PATH, encoding="utf-8") as f:
            _XCOM_ELEMENTS_CACHE = json.load(f)
    return _XCOM_ELEMENTS_CACHE


def register_custom_material(name, composition, rho, I=None, save=False,
                             description=""):
    """Регистрирует пользовательский материал по составу (весовые доли).

    composition: {"H": 0.1119, "O": 0.8881} или {"Fe": 1.0}
    Материал добавляется и в GAMMA_MATS (NIST XCOM по аддитивности Брэгга),
    и в CP_MAT (для заряженных частиц).
    """
    name = str(name).strip()
    if not name:
        raise ValueError("Не задано имя материала")
    if not composition:
        raise ValueError("Не задан состав материала")
    clean = {}
    for sym, w in composition.items():
        sym = str(sym).strip()
        try:
            w = float(w)
        except (TypeError, ValueError):
            raise ValueError(f"Некорректная весовая доля для {sym}: {w!r}")
        if sym not in _ATOMIC_WEIGHTS or sym not in _ELEMENT_Z:
            raise ValueError(f"Неизвестный элемент: {sym}")
        if w <= 0:
            raise ValueError(f"Весовая доля {sym} должна быть > 0")
        clean[sym] = clean.get(sym, 0.0) + w
    rho = float(rho)
    if not math.isfinite(rho) or rho <= 0:
        raise ValueError("Плотность должна быть положительной")
    if I is None:
        z_avg, _, _ = _comp_props(clean)
        I = max(10.0, 10.0 * z_avg)
    I = float(I)
    if not math.isfinite(I) or I <= 0:
        raise ValueError("Энергия ионизации I должна быть положительной")

    if name in GAMMA_MATS and not GAMMA_MATS[name].get("custom"):
        raise ValueError(f"Материал '{name}' уже существует (встроенный)")

    xcom = _get_xcom_elements()
    total_w = sum(clean.values())
    first = next(iter(xcom.values()))
    energies = first["E"]
    n_e = len(energies)
    mu = [0.0] * n_e
    mu_pe = [0.0] * n_e
    mu_comp = [0.0] * n_e
    mu_coh = [0.0] * n_e
    mu_pair = [0.0] * n_e
    for sym, w in clean.items():
        if sym not in xcom:
            raise ValueError(f"Нет данных NIST XCOM для элемента {sym}")
        wf = w / total_w
        rec = xcom[sym]
        if len(rec["E"]) != n_e:
            raise ValueError(f"Сетка энергий XCOM для {sym} не совпадает")
        for j in range(n_e):
            pe = rec["photo"][j]
            co = rec["incoh"][j]
            ch = rec["coh"][j]
            pr = rec["pair_nuc"][j] + rec["pair_ele"][j]
            mu_pe[j] += wf * pe
            mu_comp[j] += wf * co
            mu_coh[j] += wf * ch
            mu_pair[j] += wf * pr
            mu[j] += wf * (pe + co + ch + pr)
    if any(not math.isfinite(v) or v <= 0 for v in mu):
        raise ValueError("XCOM вернул некорректные значения μ")

    z_avg, a_avg, za = _comp_props(clean)
    entry = {
        "E": list(energies), "mu": mu, "mu_pe": mu_pe, "mu_comp": mu_comp,
        "mu_coh": mu_coh, "mu_pair": mu_pair, "v": True,
        "Z": round(z_avg, 3), "A": round(a_avg, 3), "rho": rho,
        "ZA": round(za, 4), "I": I, "custom": True,
        "description": description,
    }
    GAMMA_MATS[name] = entry
    CP_MAT[name] = {"Z": round(z_avg, 3), "A": round(a_avg, 3),
                    "rho": rho, "I": I, "ZA": round(za, 4)}
    make_gamma_mat.cache_clear()

    if save:
        store = _read_custom_store()
        store[name] = {
            "composition": clean, "rho": rho, "I": I,
            "description": description,
        }
        _write_custom_store(store)
    return entry


def _read_custom_store():
    if not os.path.exists(CUSTOM_MAT_FILE):
        return {}
    try:
        with open(CUSTOM_MAT_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_custom_store(store):
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(CUSTOM_MAT_FILE, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2, ensure_ascii=False)


def unregister_custom_material(name):
    if not GAMMA_MATS.get(name, {}).get("custom"):
        return False
    GAMMA_MATS.pop(name, None)
    CP_MAT.pop(name, None)
    make_gamma_mat.cache_clear()
    store = _read_custom_store()
    if name in store:
        store.pop(name, None)
        _write_custom_store(store)
    return True


def list_custom_materials():
    return sorted(k for k, v in GAMMA_MATS.items() if v.get("custom"))


def load_custom_materials():
    store = _read_custom_store()
    loaded = 0
    for name, rec in store.items():
        try:
            register_custom_material(
                name, rec.get("composition", {}), rec.get("rho", 1.0),
                rec.get("I"), save=False,
                description=rec.get("description", ""))
            loaded += 1
        except Exception as exc:
            _logger.warning("Не удалось загрузить пользовательский материал %s: %s", name, exc)
    return loaded


class RandBuf:
    def __init__(self, rng, size=1 << 16):
        self.rng = rng; self.size = size; self.buf = rng.random(
            size); self.i = 0

    def __call__(self):
        if self.i >= self.size: self.buf = self.rng.random(
            self.size); self.i = 0
        v = self.buf[self.i]; self.i += 1
        return v


def _rotate(d, mu, phi):
    st = math.sqrt(max(0.0, 1 - mu*mu))
    dx, dy, dz = d
    perp = math.sqrt(max(1e-12, 1 - dz*dz))
    cp, sp = math.cos(phi), math.sin(phi)
    nx = dx*mu + st*(dx*dz*cp - dy*sp)/perp; ny = dy * \
                     mu + st*(dy*dz*cp + dx*sp)/perp
    nz = dz*mu - st*perp*cp; n = math.sqrt(nx*nx + ny*ny + nz*nz)
    return np.array([nx/n, ny/n, nz/n])


@njit(cache=False)
def _interp_log_nb(E, t0, sc, tm, c1, c2):
    x = (np.log(E) - t0) * sc
    n = len(tm) - 1
    if x <= 0: return tm[0], c1[0], c2[0]
    if x >= n: return tm[n], c1[n], c2[n]
    i = int(x); f = x - i
    return (tm[i] + (tm[i+1] - tm[i]) * f,
            c1[i] + (c1[i+1] - c1[i]) * f,
            c2[i] + (c2[i+1] - c2[i]) * f)


@njit(cache=False)
def _mc_core_numba(n_hist, seed, geom_mode, R, H,
                   tm_sph, c1_sph, c2_sph, t0_sph, sc_sph,
                   n_layers, tm_L, c1_L, c2_L, t0_L, sc_L,
                   layer_starts, layer_ends, total_thick,
                   Es, cdf, ngrid, gsc, rad_n, dr, e_cut,
                   source_radius, source_length, source_capsule,
                   src_ox, src_oy, src_oz):
    """Универсальное ядро гамма-Монте-Карло.

    geom_mode: 0 — однородная сфера, 1 — плоский многослойный слой,
    2 — концентрические сферические слои, 3 — однородный цилиндр.
    """
    np.random.seed(seed)
    MEC2 = 0.510998950
    is_slab = (geom_mode == 1)
    is_shell = (geom_mode == 2)
    is_cyl = (geom_mode == 3)

    coll_hist = np.zeros(30)
    theta_hist = np.zeros(90)  # cos(theta) от -1 до 1 (90 бинов)
    g2 = np.zeros((ngrid, ngrid))
    rad_dep = np.zeros(rad_n)
    leak = np.zeros(n_hist)
    # Массивы для треков (первые 50 частиц, до 500 шагов)
    max_tracks = 50
    max_steps = 500
    tracks = np.zeros((max_tracks, max_steps, 3))
    track_energies = np.zeros((max_tracks, max_steps))
    track_lengths = np.zeros(max_tracks, dtype=np.int32)
    # Тип события в точке: 0 — старт/шаг, 1 — фотоэффект, 2 — Комптон,
    # 3 — рождение пары, 4 — вылет за границу
    track_events = np.zeros((max_tracks, max_steps), dtype=np.int32)
    leak_count = 0
    edep = edepsq = 0.0
    nph = nco = npa = nlk = nlk_uncoll = n_colls = backscatter_count = 0

    if source_radius > 0.0 and source_capsule:
        v_cyl = np.pi * source_radius * source_radius * source_length
        v_cap = 4.0 / 3.0 * np.pi * source_radius ** 3
        p_cyl = v_cyl / (v_cyl + v_cap) if (v_cyl + v_cap) > 0 else 1.0
    else:
        p_cyl = 1.0

    for h in range(n_hist):
        r = np.random.random()
        idx = 0
        for j in range(len(cdf)):
            if r <= cdf[j]: idx = j; break
        E0 = Es[idx]
        if source_radius > 0.0:
            if is_slab:
                rr = source_radius * np.sqrt(np.random.random())
                ph = 2.0 * np.pi * np.random.random()
                px, py, pz = 0.0, rr * np.cos(ph), rr * np.sin(ph)
            elif source_capsule:
                if np.random.random() < p_cyl:
                    # равномерно в объёме цилиндра (ось z)
                    rr = source_radius * np.sqrt(np.random.random())
                    ph = 2.0 * np.pi * np.random.random()
                    px = rr * np.cos(ph)
                    py = rr * np.sin(ph)
                    pz = (np.random.random() - 0.5) * source_length
                else:
                    # равномерно в двух полусферах на торцах капсулы
                    u = np.cbrt(np.random.random()) * source_radius
                    ct0 = 2.0 * np.random.random() - 1.0
                    st0 = np.sqrt(max(0.0, 1.0 - ct0 * ct0))
                    ph0 = 2.0 * np.pi * np.random.random()
                    px = u * st0 * np.cos(ph0)
                    py = u * st0 * np.sin(ph0)
                    zz = u * ct0
                    pz = zz + (0.5 * source_length if zz >= 0.0 else -0.5 * source_length)
            else:
                rr = source_radius * np.cbrt(np.random.random())
                ct0 = 2.0 * np.random.random() - 1.0
                st0 = np.sqrt(max(0.0, 1.0 - ct0*ct0))
                ph0 = 2.0 * np.pi * np.random.random()
                px = rr * st0 * np.cos(ph0)
                py = rr * st0 * np.sin(ph0)
                pz = rr * ct0
        else:
            px, py, pz = 0.0, 0.0, 0.0
        px += src_ox; py += src_oy; pz += src_oz

        if is_slab: dx, dy, dz = 1.0, 0.0, 0.0
        else:
            ct = 2.0 * np.random.random() - 1.0
            st = np.sqrt(max(0.0, 1.0 - ct*ct))
            phi = 2.0 * np.pi * np.random.random()
            dx = st * np.cos(phi); dy = st * np.sin(phi); dz = ct

        E = E0; eh = 0.0; is_uncollided = True; local_colls = 0
        step_idx = 0
        if h < max_tracks:
            tracks[h, 0] = [px, py, pz]
            track_energies[h, 0] = E
            track_events[h, 0] = 0
            step_idx = 1

        while True:
            if is_slab:
                li = 0
                for l in range(n_layers):
                    if px >= layer_starts[l] and px < layer_ends[l]: li = l; break
                else: li = n_layers - 1
                mac, c1, c2 = _interp_log_nb(
                    E, t0_L[li], sc_L[li], tm_L[li], c1_L[li], c2_L[li])
            elif is_shell:
                r_cur = np.sqrt(px*px + py*py + pz*pz)
                li = 0
                for l in range(n_layers):
                    if r_cur >= layer_starts[l] and r_cur < layer_ends[l]: li = l; break
                else: li = n_layers - 1
                mac, c1, c2 = _interp_log_nb(
                    E, t0_L[li], sc_L[li], tm_L[li], c1_L[li], c2_L[li])
            else:
                mac, c1, c2 = _interp_log_nb(
                    E, t0_sph, sc_sph, tm_sph, c1_sph, c2_sph)

            if E < 2.0 * MEC2: c2 = 1.0
            fp = -np.log(np.random.random()) / mac

            if is_slab:
                if dx > 1e-9:
                    db = (layer_ends[li] - px) / dx
                elif dx < -1e-9:
                    db = (layer_starts[li] - px) / dx
                else:
                    db = 1e12
            elif is_shell:
                db = 1e12
                for k in range(n_layers):
                    rb = layer_ends[k]
                    b = px*dx + py*dy + pz*dz
                    c = px*px + py*py + pz*pz - rb*rb
                    disc = b*b - c
                    if disc >= 0.0:
                        t_b = -b + np.sqrt(disc)
                        if t_b > 1e-7 and t_b < db:
                            db = t_b
            elif is_cyl:
                db = 1e12
                a2 = dx*dx + dy*dy
                if a2 > 1e-12:
                    b = px*dx + py*dy
                    c = px*px + py*py - R*R
                    disc = b*b - a2*c
                    if disc >= 0.0:
                        t_b = (-b + np.sqrt(disc)) / a2
                        if t_b > 1e-7 and t_b < db:
                            db = t_b
                if abs(dz) > 1e-12:
                    t_cap = ((H * 0.5) if dz > 0.0 else (-H * 0.5)) - pz
                    t_cap = t_cap / dz
                    if t_cap > 1e-7 and t_cap < db:
                        db = t_cap
            else:
                b = px*dx + py*dy + pz*dz
                c = px*px + py*py + pz*pz - R*R
                disc = b*b - c
                db = -b + np.sqrt(disc) if disc >= 0 else 1e12

            if fp >= db:
                px += db * dx; py += db * dy; pz += db * dz
                leak_now = False
                if is_slab:
                    if px >= total_thick - 1e-9 or px <= 1e-9:
                        if px <= 1e-9 and dx < 0: backscatter_count += 1
                        leak_now = True
                    else:
                        px += 1e-10 * dx; continue
                elif is_shell:
                    r_new = np.sqrt(px*px + py*py + pz*pz)
                    if r_new >= R - 1e-7:
                        leak_now = True
                    else:
                        px += 1e-10 * dx; py += 1e-10 * dy; pz += 1e-10 * dz
                        continue
                else:
                    leak_now = True
                if leak_now:
                    leak[leak_count] = E; leak_count += 1; nlk += 1
                    if is_uncollided: nlk_uncoll += 1
                    if h < max_tracks and step_idx < max_steps:
                        tracks[h, step_idx] = [px, py, pz]
                        track_energies[h, step_idx] = E
                        track_events[h, step_idx] = 4
                        step_idx += 1
                    break

            px += fp * dx; py += fp * dy; pz += fp * dz
            coll_idx = -1
            if h < max_tracks and step_idx < max_steps:
                tracks[h, step_idx] = [px, py, pz]
                track_energies[h, step_idx] = E
                track_events[h, step_idx] = 0
                coll_idx = step_idx
                step_idx += 1
            n_colls += 1; is_uncollided = False; local_colls += 1
            r = np.random.random()

            if r < c1:
                dep = E; eh += dep; nph += 1; final = True
                if coll_idx >= 0:
                    track_events[h, coll_idx] = 1
            elif r < c2:
                if coll_idx >= 0:
                    track_events[h, coll_idx] = 2
                a = E / MEC2
                while True:
                    r1 = np.random.random()
                    if r1 < (1.0 + 2.0*a) / (9.0 + 2.0*a): eps = 1.0 + \
                             2.0*a*np.random.random()
                    else: eps = (1.0 + 2.0*a) / (1.0 + 2.0*a*np.random.random())

                    mu_c = 1.0 - (eps - 1.0) / a
                    # Защита от выхода косинуса за пределы [-1, 1]
                    mu_c = max(-1.0, min(1.0, mu_c))

                    if np.random.random() < 1.0 - eps*(1.0 - mu_c*mu_c)/(1.0 + eps*eps): break

                theta_idx = int((mu_c + 1.0) * 45.0)
                if theta_idx < 0: theta_idx = 0
                elif theta_idx > 89: theta_idx = 89
                theta_hist[theta_idx] += 1

                En = E / eps; dep = E - En; eh += dep; nco += 1
                st = np.sqrt(max(0.0, 1.0 - mu_c*mu_c))
                perp = np.sqrt(max(1e-12, 1.0 - dz*dz))
                phi_c = 2.0 * np.pi * np.random.random()
                cp = np.cos(phi_c); sp = np.sin(phi_c)
                nx = dx*mu_c + st*(dx*dz*cp - dy*sp)/perp
                ny = dy*mu_c + st*(dy*dz*cp + dx*sp)/perp
                nz = dz*mu_c - st*perp*cp
                nn = np.sqrt(nx*nx + ny*ny + nz*nz)
                dx = nx/nn; dy = ny/nn; dz = nz/nn
                E = En
                final = E < e_cut
                if final: eh += E; dep += E
            else:
                dep = E - 2.0 * MEC2; eh += dep; npa += 1; final = True
                if coll_idx >= 0:
                    track_events[h, coll_idx] = 3

            if is_slab:
                ix = int(px * gsc); iz = int((pz + total_thick) * gsc / 2.0)
                ri = min(int(px / dr), rad_n - 1)
            elif is_cyl:
                ix = int((px + R) / (2.0 * R) * (ngrid - 1))
                iz = int((pz + H * 0.5) / H * (ngrid - 1))
                ri = min(int(np.sqrt(px*px + py*py) / dr), rad_n - 1)
            else:
                ix = int((px + R) * gsc); iz = int((pz + R) * gsc)
                r_pos = np.sqrt(px*px + py*py + pz*pz)
                ri = min(int(r_pos / dr), rad_n - 1)

            ix = min(max(ix, 0), ngrid - 1)
            iz = min(max(iz, 0), ngrid - 1)
            ri = min(max(ri, 0), rad_n - 1)

            if 0 <= ix < ngrid and 0 <= iz < ngrid: g2[iz, ix] += dep
            rad_dep[ri] += dep
            if final: break

        edep += eh; edepsq += eh * eh
        if h < max_tracks:
            track_lengths[h] = step_idx
        if local_colls < 30: coll_hist[local_colls] += 1

    return (edep, edepsq, nph, nco, npa, nlk, nlk_uncoll, n_colls, g2, rad_dep,
            leak[:leak_count], coll_hist, theta_hist, backscatter_count,
            tracks, track_energies, track_lengths, track_events)


def _mc_worker(args):
    (n_hist, seed, geom_mode, R, H,
     tm_sph, c1_sph, c2_sph, t0_sph, sc_sph,
     n_layers, tm_L, c1_L, c2_L, t0_L, sc_L,
     layer_starts, layer_ends, total_thick,
     Es, cdf, ngrid, gsc, rad_n, dr, e_cut,
     source_radius, source_length, source_capsule,
     src_ox, src_oy, src_oz) = args
    return _mc_core_numba(
        n_hist, seed, geom_mode, R, H,
        tm_sph, c1_sph, c2_sph, t0_sph, sc_sph,
        n_layers, tm_L, c1_L, c2_L, t0_L, sc_L,
        layer_starts, layer_ends, total_thick,
        Es, cdf, ngrid, gsc, rad_n, dr, e_cut,
        source_radius, source_length, source_capsule,
        src_ox, src_oy, src_oz
    )


def _norm_geom(geom):
    g = str(geom or "sphere").strip().lower()
    if g in ("slab", "плоский слой", "layer", "plane"):
        return "slab"
    if g in ("shells", "sphere_layers", "spherical_layers", "сферические слои",
             "слои сферы", "сферический слой"):
        return "shells"
    if g in ("cylinder", "цилиндр", "сосуд", "vessel"):
        return "cylinder"
    return "sphere"


def _combine_chunks(results):
    """Суммирует результаты батчей в один кортеж."""
    first = results[0]
    leak_parts = [r[10] for r in results if len(r[10])]
    leak_arr = np.concatenate(leak_parts) if leak_parts else np.zeros(0)
    return (
        sum(r[0] for r in results), sum(r[1] for r in results),
        sum(r[2] for r in results), sum(r[3] for r in results),
        sum(r[4] for r in results), sum(r[5] for r in results),
        sum(r[6] for r in results), sum(r[7] for r in results),
        sum(r[8] for r in results), sum(r[9] for r in results),
        leak_arr,
        sum(r[11] for r in results), sum(r[12] for r in results),
        sum(r[13] for r in results),
        first[14], first[15], first[16], first[17],
    )


def gamma_mc(mat, R, spec_lines, n_hist, seed=42, ngrid=64, e_cut=0.001,
             n_tracks=50, progress=None, should_stop=None, geom="sphere", layers=None,
             source_radius=0.0, height=None, source_shape=None, source_length=0.0,
             source_offset=(0.0, 0.0, 0.0), conv_tol=None, batch_hist=None,
             min_batches=3, max_batches=20):
    """Монте-Карло переноса гамма-квантов.

    Поддерживаются геометрии: сфера, плоский слой, сферические слои, цилиндр;
    точечный/объёмный сферический/капсульный источник со смещением.
    При заданном conv_tol включается контроль сходимости с автостопом:
    батчи генерируются независимыми потоками через np.random.SeedSequence.
    """
    gmode = _norm_geom(geom)
    if source_radius < 0:
        raise ValueError("Радиус источника не может быть отрицательным")
    if source_length < 0:
        raise ValueError("Длина источника не может быть отрицательной")
    src_shape = (source_shape or ("sphere" if source_radius > 0 else "point")).lower()
    if src_shape in ("капсула", "capsule"):
        src_shape = "capsule"
    elif src_shape in ("сфера", "sphere", "volume"):
        src_shape = "sphere"
    else:
        src_shape = "point"
    if src_shape == "point":
        source_radius = 0.0
    use_capsule = 1 if (src_shape == "capsule" and source_radius > 0 and gmode != "slab") else 0
    if src_shape == "capsule" and source_length <= 0:
        source_length = 2.0 * source_radius
    try:
        ox, oy, oz = (float(v) for v in source_offset)
    except Exception:
        raise ValueError("source_offset должен быть кортежем из трёх чисел (x, y, z)")

    if layers is None:
        layers = [(mat, R)]
    layers = [(l[0], float(l[1])) for l in layers if float(l[1]) > 0]
    if not layers:
        raise ValueError("Не задано ни одного слоя ненулевой толщины")

    if gmode == "slab":
        total_thick = sum(l[1] for l in layers)
        if total_thick <= 0:
            raise ValueError("Общая толщина слоёв должна быть положительной")
        R = total_thick
        H = total_thick
        if ox < 0 or ox > total_thick:
            raise ValueError("Смещение источника по X выходит за пределы слоёв")
        n_layers = len(layers)
        layer_starts = np.zeros(n_layers); layer_ends = np.zeros(n_layers)
        cur = 0.0
        for i, (_lm, l_thick) in enumerate(layers):
            layer_starts[i] = cur; cur += l_thick; layer_ends[i] = cur
    elif gmode == "shells":
        total_thick = sum(l[1] for l in layers)
        R = total_thick
        H = 2.0 * R
        n_layers = len(layers)
        layer_starts = np.zeros(n_layers); layer_ends = np.zeros(n_layers)
        cur = 0.0
        for i, (_lm, l_thick) in enumerate(layers):
            layer_starts[i] = cur; cur += l_thick; layer_ends[i] = cur
    elif gmode == "cylinder":
        R = float(R)
        if R <= 0:
            raise ValueError("Радиус цилиндра должен быть положительным")
        if height is None:
            height = 2.0 * R
        H = float(height)
        if H <= 0:
            raise ValueError("Высота цилиндра должна быть положительной")
        mat = layers[0][0]
        total_thick = R
        n_layers = 1
        layer_starts = np.zeros(1); layer_ends = np.array([R], dtype=np.float64)
    else:
        R = float(R)
        if R <= 0:
            raise ValueError("Радиус сферы должен быть положительным")
        H = 2.0 * R
        total_thick = R
        n_layers = 1
        layer_starts = np.zeros(1); layer_ends = np.array([R], dtype=np.float64)

    # Проверка нахождения источника внутри геометрии
    off_norm = math.sqrt(ox*ox + oy*oy + oz*oz)
    if gmode == "sphere":
        if off_norm + source_radius + (0.5 * source_length if use_capsule else 0.0) >= R * 0.995:
            raise ValueError("Источник (со смещением/радиусом/длиной) выходит за границу сферы")
    elif gmode == "shells":
        if off_norm + source_radius + (0.5 * source_length if use_capsule else 0.0) >= R * 0.995:
            raise ValueError("Источник выходит за границу сферических слоёв")
    elif gmode == "cylinder":
        if math.hypot(ox, oy) + source_radius >= R * 0.995:
            raise ValueError("Источник выходит за боковую стенку цилиндра")
        axial = abs(oz) + (0.5 * source_length if use_capsule else source_radius)
        if axial >= H * 0.495:
            raise ValueError("Источник выходит за торец цилиндра")

    Es = np.array([l[0] for l in spec_lines], dtype=np.float64)
    ws = np.array([l[1] for l in spec_lines], dtype=np.float64)
    if len(Es) == 0 or ws.sum() <= 0:
        raise ValueError("Пустой спектр источника")
    cdf = np.cumsum(ws / ws.sum()); cdf[-1] = 1.0

    tm_L = np.zeros((max(n_layers, 1), mat.NT)); c1_L = np.zeros((max(n_layers, 1), mat.NT))
    c2_L = np.zeros((max(n_layers, 1), mat.NT))
    t0_L = np.zeros(max(n_layers, 1)); sc_L = np.zeros(max(n_layers, 1))
    if gmode in ("slab", "shells"):
        for i, (l_mat, _l_thick) in enumerate(layers):
            tm_L[i] = l_mat._tm; c1_L[i] = l_mat._c1; c2_L[i] = l_mat._c2
            t0_L[i] = l_mat._t0; sc_L[i] = l_mat._sc

    if gmode == "slab":
        gsc = (ngrid - 1) / total_thick
        rad_n = 40; dr = total_thick / rad_n
    elif gmode == "cylinder":
        gsc = (ngrid - 1) / (2.0 * R)
        rad_n = 40; dr = R / rad_n
    else:
        gsc = (ngrid - 1) / (2.0 * R)
        rad_n = 40; dr = R / rad_n

    # Массы бинов и позиции детектора (одинаковы для всех батчей)
    r_c = (np.arange(rad_n) + 0.5) * dr
    layer_bounds = []
    if gmode == "slab":
        cur = 0.0
        for l_mat, l_thick in layers:
            layer_bounds.append((cur, cur + l_thick, l_mat.density))
            cur += l_thick
        smass = np.zeros(rad_n)
        for i in range(rad_n):
            z0 = i * dr; z1 = (i + 1) * dr
            m_i = 0.0
            for start, end, rho in layer_bounds:
                overlap = max(0.0, min(z1, end) - max(z0, start))
                m_i += overlap * rho
            smass[i] = m_i / 1000.0
        det_start = layer_bounds[-1][0]; det_end = layer_bounds[-1][1]
        det_indices = np.where((r_c >= det_start) & (r_c < det_end))[0]
        total_mass = sum(l[1] * l[0].density for l in layers) / 1000.0
    elif gmode == "shells":
        shell_bounds = []
        cur = 0.0
        for l_mat, l_thick in layers:
            shell_bounds.append((cur, cur + l_thick, l_mat.density))
            cur += l_thick
        smass = np.zeros(rad_n)
        for i in range(rad_n):
            r0 = i * dr; r1 = (i + 1) * dr
            m_i = 0.0
            for start, end, rho in shell_bounds:
                a = max(r0, start); b = min(r1, end)
                if b > a:
                    m_i += (4.0 / 3.0 * math.pi * (b**3 - a**3)) * rho
            smass[i] = m_i / 1000.0
        det_indices = np.array([rad_n - 1], dtype=int)
        total_mass = sum(4.0 / 3.0 * math.pi * (b**3 - a**3) * rho
                         for a, b, rho in shell_bounds) / 1000.0
    elif gmode == "cylinder":
        smass = (np.pi * ((np.arange(1, rad_n + 1) * dr) ** 2 -
                 (np.arange(rad_n) * dr) ** 2)) * H * mat.density / 1000.0
        det_indices = np.array([rad_n - 1], dtype=int)
        total_mass = math.pi * R * R * H * mat.density / 1000.0
    else:
        smass = (4.0 / 3.0 * np.pi * ((np.arange(1, rad_n + 1) * dr) ** 3 -
                 (np.arange(rad_n) * dr) ** 3)) * mat.density / 1000.0
        det_indices = np.array([rad_n - 1], dtype=int)
        total_mass = (4.0 / 3.0 * math.pi * R ** 3) * mat.density / 1000.0

    def detector_dose(rad_dep, n):
        if len(det_indices) > 0:
            det_energy = rad_dep[det_indices].sum()
            det_mass = smass[det_indices].sum()
            if det_mass > 0:
                return det_energy * MEV_TO_J / det_mass / n
            return rad_dep[-1] * MEV_TO_J / smass[-1] / n if smass[-1] > 0 else 0.0
        return rad_dep[-1] * MEV_TO_J / smass[-1] / n if smass[-1] > 0 else 0.0

    # По умолчанию 1 процесс для безопасности GUI; можно переопределить через окружение
    try:
        n_procs = max(1, int(os.environ.get("PROMETHEUS_MC_PROCS", "1")))
    except ValueError:
        n_procs = 1

    mode_int = (0, 1, 2, 3)[("sphere", "slab", "shells", "cylinder").index(gmode)]
    task_common = (
        mode_int, R, H,
        mat._tm, mat._c1, mat._c2, mat._t0, mat._sc,
        max(n_layers, 1), tm_L, c1_L, c2_L, t0_L, sc_L,
        layer_starts, layer_ends, total_thick,
        Es, cdf, ngrid, gsc, rad_n, dr, e_cut,
        source_radius, source_length if src_shape == "capsule" else 0.0, use_capsule,
        ox, oy, oz
    )

    def make_task(count, task_seed):
        return (count, task_seed) + task_common

    def run_single(count, task_seed):
        return _mc_worker(make_task(count, task_seed))

    convergence_history = []
    converged = False
    elapsed = 0.0
    t_start = time.perf_counter()

    if conv_tol is not None and conv_tol > 0:
        target = float(conv_tol)
        max_n = int(n_hist)
        if batch_hist is None:
            batch_hist = max(500, max_n // 10)
        batch_hist = max(100, int(batch_hist))
        min_b = max(1, int(min_batches))
        max_b = max(min_b, int(max_batches))
        seed_seq = np.random.SeedSequence(int(seed))
        child_seeds = seed_seq.spawn(max_b + 1)
        results = []
        n_cum = 0
        for b in range(max_b):
            if n_cum >= max_n:
                break
            if should_stop and should_stop():
                break
            count = min(batch_hist, max_n - n_cum)
            child = child_seeds[b]
            bseed = int(child.generate_state(1, dtype=np.uint32)[0] & 0x7FFFFFFF)
            res = run_single(count, bseed)
            results.append(res)
            n_cum += count
            comb = _combine_chunks(results)
            edep_b = comb[0]; edepsq_b = comb[1]
            mean_b = edep_b / max(n_cum, 1)
            var_b = (edepsq_b / max(n_cum, 1) - mean_b * mean_b) / max(n_cum, 1)
            rel_b = math.sqrt(max(var_b, 0.0)) / mean_b if mean_b > 0 else 0.0
            dose_avg_b = mean_b * MEV_TO_J / total_mass if total_mass > 0 else 0.0
            dose_det_b = detector_dose(comb[9], n_cum)
            convergence_history.append({
                "batch": b + 1, "n": int(n_cum), "rel": float(rel_b),
                "dose_avg": float(dose_avg_b), "dose_detector": float(dose_det_b),
                "elapsed": float(time.perf_counter() - t_start),
            })
            if progress:
                progress(min(1.0, n_cum / max(max_n, 1)))
            if b + 1 >= min_b and rel_b <= target:
                converged = True
                break
        if not results:
            return None
        if progress:
            progress(1.0)
        combined = _combine_chunks(results)
        n_effective = n_cum
        result_extra = {
            "converged": bool(converged),
            "conv_tol": float(target),
            "convergence": convergence_history,
            "n_batches": len(convergence_history),
            "max_hist": int(max_n),
        }
    elif n_hist < 100000 or n_procs == 1:
        combined = run_single(n_hist, int(seed))
        n_effective = int(n_hist)
        result_extra = {"converged": None, "conv_tol": None,
                        "convergence": [], "n_batches": 1, "max_hist": int(n_hist)}
        if progress:
            progress(1.0)
    else:
        # БАТЧЕВЫЙ РАСЧЕТ: прогресс + возможность остановки + SeedSequence
        n_chunks = 10
        hist_per_chunk = n_hist // n_chunks
        child_seeds = np.random.SeedSequence(int(seed)).spawn(n_chunks)
        chunk_tasks = []
        for i in range(n_chunks):
            count = hist_per_chunk if i < n_chunks - 1 else n_hist - (hist_per_chunk * (n_chunks - 1))
            bseed = int(child_seeds[i].generate_state(1, dtype=np.uint32)[0] & 0x7FFFFFFF)
            chunk_tasks.append(make_task(count, bseed))
        results = []
        with mp.Pool(processes=n_procs) as pool:
            for i, task in enumerate(chunk_tasks):
                if should_stop and should_stop():
                    pool.terminate()
                    break
                results.append(pool.apply(_mc_worker, (task,)))
                if progress: progress((i + 1) / n_chunks)
        if not results:
            return None
        combined = _combine_chunks(results)
        n_effective = sum(t[0] for t in chunk_tasks[:len(results)])
        result_extra = {"converged": None, "conv_tol": None,
                        "convergence": [], "n_batches": len(results), "max_hist": int(n_hist)}

    (edep, edepsq, nph, nco, npa, nlk, nlk_uncoll, n_colls, g2, rad_dep,
     leak_arr, coll_hist, theta_hist, backscatter_count,
     tracks, track_energies, track_lengths, track_events) = combined

    n = max(int(n_effective), 1); mean = edep / n
    var = (edepsq / n - mean * mean) / n
    rel = math.sqrt(max(var, 0)) / mean if mean > 0 else 0.0

    dose = mean * MEV_TO_J / total_mass if total_mass > 0 else 0.0

    meanE = float(np.mean(Es)) if len(Es) > 0 else 0.0
    if gmode in ("slab", "shells"):
        mu_v = layers[0][0].macro(max(meanE, layers[0][0].Emin), )
    else:
        mu_v = mat.macro(max(meanE, mat.Emin))

    if gmode in ("slab", "shells"):
        theor_escape = 1.0
        for l_mat, l_thick in layers:
            theor_escape *= np.exp(-l_mat.macro(
                max(meanE, l_mat.Emin)) * l_thick)
    elif gmode == "cylinder":
        chord = 2.0 * R * H / (H + R)
        theor_escape = np.exp(-mu_v * chord)
    else:
        theor_escape = np.exp(-mu_v * R)

    with np.errstate(divide="ignore", invalid="ignore"):
        rad_dose = np.where(smass > 0, rad_dep * MEV_TO_J / smass / n, 0.0)
    src_e_plot = np.random.choice(Es, size=min(int(n_effective), 10000), p=ws / ws.sum())

    dose_detector = detector_dose(rad_dep, n)
    elapsed = time.perf_counter() - t_start

    res_dict = {
        "mean": mean, "rel": rel, "dose": dose, "dose_eq": dose,
        "meanE": meanE, "abs": mean / meanE if meanE > 0 else 0,
        "nph": nph, "nco": nco, "npa": npa, "nlk": nlk, "n": n,
        "nlk_uncoll": nlk_uncoll, "n_colls": n_colls,
        "backscatter_count": backscatter_count,
        "leak": leak_arr, "src": src_e_plot, "grid": g2 / n,
        "R": total_thick if gmode in ("slab", "shells") else R,
        "geom": gmode,
        "H": H if gmode == "cylinder" else (2.0 * R),
        "coll_hist": coll_hist, "theta_hist": theta_hist,
        "r": r_c, "rad_dose": rad_dose, "mu": mu_v,
        "theor_escape": theor_escape,
        "mfp": 1 / mu_v if mu_v > 0 else 0,
        "hvl": math.log(2) / mu_v if mu_v > 0 else 0,
        "mu_rho": mat.mu_rho(max(meanE, mat.Emin)),
        "dose_avg": dose,
        "dose_detector": dose_detector,
        "tracks": tracks,
        "track_energies": track_energies,
        "track_lengths": track_lengths,
        "track_events": track_events,
        "source_radius": float(source_radius),
        "source_length": float(source_length) if src_shape == "capsule" else 0.0,
        "source_shape": src_shape,
        "source_offset": (float(ox), float(oy), float(oz)),
        "elapsed_mc": float(elapsed),
    }
    res_dict.update(result_extra)
    return res_dict

def attenuation_curve(mat, spec_lines, n_hist, thicknesses, seed=42):
    """Возвращает [(thickness, transmission_model, transmission_theory)] для построения кривой ослабления"""
    results = []
    mean_E = float(np.mean([l[0] for l in spec_lines])) if spec_lines else mat.Emin
    mu_macro = mat.macro(max(mean_E, mat.Emin))
    for thickness in thicknesses:
        if thickness <= 0: 
            results.append((thickness, 1.0, 1.0)); continue
        res = gamma_mc(mat=mat, R=thickness, spec_lines=spec_lines, n_hist=n_hist, seed=seed, geom="slab", layers=[(mat, thickness)])
        trans = res["nlk_uncoll"] / res["n"] if res["n"] > 0 else 0.0
        theor = float(np.exp(-mu_macro * thickness))
        results.append((thickness, trans, theor))
    return results

# Массовый коэффициент поглощения энергии в воздухе μ_en/ρ, см²/г
# (NIST XCOM, сухой воздух; узлы сетки для лог-лог интерполяции).
AIR_MU_EN_RHO = {
    0.01: 4.742, 0.015: 1.334, 0.02: 0.5389, 0.03: 0.1537,
    0.04: 0.06833, 0.05: 0.04098, 0.06: 0.03041, 0.08: 0.02407,
    0.10: 0.02325, 0.15: 0.02485, 0.20: 0.02673, 0.30: 0.02872,
    0.40: 0.02949, 0.50: 0.02966, 0.60: 0.02953, 0.662: 0.02929,
    0.80: 0.02872, 1.00: 0.02789, 1.25: 0.02666, 1.50: 0.02550,
    2.00: 0.02345, 3.00: 0.02010, 4.00: 0.01780, 5.00: 0.01620,
    6.00: 0.01500, 8.00: 0.01420, 10.0: 0.01450,
}


def air_mu_en_rho(E):
    """μ_en/ρ воздуха, см²/г, лог-лог интерполяция по таблице NIST XCOM."""
    E = max(float(E), 1e-3)
    xs = np.array(sorted(AIR_MU_EN_RHO.keys()), dtype=float)
    ys = np.array([AIR_MU_EN_RHO[x] for x in xs], dtype=float)
    if E <= xs[0]:
        return float(ys[0])
    if E >= xs[-1]:
        return float(ys[-1])
    return float(10.0 ** np.interp(np.log10(E), np.log10(xs), np.log10(ys)))


def gamma_kerma_constant(iso_name):
    """Дозовая постоянная (воздушная керма) гамма-излучения изотопа.

    Γ = (1/4π) Σ E_i · y_i · (μ_en/ρ)_воздух(E_i).
    Возвращает Γ в Гр·м²/(Бк·с) и мЗв·м²/(ч·ГБк) (1 Гр·м²/(Бк·с) = 3.6e15
    мЗв·м²/(ч·ГБк) при 1 Гр ≈ 1 Зв для фотонов: 1e9 Бк/ГБк × 3600 с/ч ×
    1000 мЗв/Зв).
    """
    rec = ISOTOPES.get(iso_name)
    if not rec:
        raise KeyError(f"Неизвестный изотоп: {iso_name}")
    lines = rec.get("lines") or []
    gy = 0.0
    sum_ey = 0.0
    for line in lines:
        if len(line) < 2:
            continue
        E, y = float(line[0]), float(line[1])
        if E <= 0 or y <= 0:
            continue
        sum_ey += E * y
        gy += E * y * air_mu_en_rho(E) * 1.602176634e-13 * 0.1
    gy /= 4.0 * math.pi
    return {
        "iso": iso_name,
        "gy_m2_bq_s": gy,
        "msv_m2_gbq_h": gy * 3.6e15,
        "sum_Ey_MeV": sum_ey,
        "mu_en_eff_cm2_g": (gy * 4.0 * math.pi /
                            (sum_ey * 1.602176634e-13 * 0.1)) if sum_ey > 0 else 0.0,
    }


def point_dose_rate(iso_name, activity_bq, distance_m):
    """Мощность воздушной кермы точечного изотропного источника на расстоянии r.

    D = A · Γ / r², где Γ — дозовая постоянная изотопа (Гр·м²/(Бк·с)).
    Поле подчиняется закону обратных квадратов.
    """
    if distance_m <= 0:
        raise ValueError("Расстояние должно быть положительным")
    if activity_bq < 0:
        raise ValueError("Активность не может быть отрицательной")
    constant = gamma_kerma_constant(iso_name)
    dose_rate = activity_bq * constant["gy_m2_bq_s"] / (float(distance_m) ** 2)
    return {
        "iso": iso_name,
        "activity_bq": float(activity_bq),
        "distance_m": float(distance_m),
        "dose_rate_gy_s": dose_rate,
        "dose_rate_msv_h": dose_rate * 3600.0 * 1000.0,
        "gamma_gy_m2_bq_s": constant["gy_m2_bq_s"],
    }


def absolute_dose(res, activity, act_unit, time, time_unit, use_decay, iso_name):
    A0= activity * ACTIVITY_U[act_unit]; T = time * TIME_U[time_unit]
    if iso_name in ISOTOPES:
        iso = ISOTOPES[iso_name]
        gpd = sum(l[1] for l in iso["lines"])
        hl = iso.get("half_life_s", 0.0)
        lam = math.log(2) / hl if hl > 0 else 0.0
    else:
        # Изотоп отсутствует в базе — считаем один гамма-квант на распад без распада
        gpd = 1.0
        lam = 0.0
        
    if use_decay and lam > 0:
        decays = A0 / lam * (1 - math.exp(-lam * T))
    else:
        decays = A0 * T
    return {"dose_abs":res["dose"]*(decays*gpd)}

def sp_heavy(T, mass, z, mat):
    if T <= 0: return 0.0
    g = 1 + T/mass
    b2 = 1 - 1/g**2
    if b2 <= 1e-9: return 0.0
    
    bg2 = b2*g**2
    I = mat["I"]*1e-6
    ZA = mat.get("ZA", 0.5)
    
    Tmax = 2*ME*bg2/(1 + 2*g*ME/mass + (ME/mass)**2)
    arg = 2*ME*bg2*Tmax/I**2
    
    if arg <= 1: return 0.0
    
    gamma = g
    beta = math.sqrt(b2)
    hw_p = 28.816 * math.sqrt(mat["rho"] * ZA) 
    delta = 0.0
    if beta * gamma > 1e-3:
        delta = math.log(hw_p / mat["I"]) + math.log(beta * gamma) - 0.5
        if delta < 0: delta = 0.0 
    
    bethe_term = 0.5*math.log(arg) - b2 - delta/2.0
    
    return max(K_BB*z**2*ZA/b2*bethe_term, 0.0) * mat["rho"]

def sp_elec(T, mat):
    if T <= 0: return 0.0, 0.0, 0.0
    tau = T/ME; g = 1+tau; b2 = 1-1/g**2
    if b2 <= 1e-9: return 0.0, 0.0, 0.0
    
    I = mat["I"] * 1e-6
    ZA = mat.get("ZA", 0.5)
    F = 1-b2 + (tau**2/8-(2*tau+1)*math.log(2))/(tau+1)**2

    # Плотностной эффект (асимптотика Штернхаймера). В формуле для электронов
    # стандартная поправка δ входит в скобку с коэффициентом 1, что вдвое
    # больше, чем в формуле Бете для тяжёлых частиц.
    beta = math.sqrt(b2)
    gamma = g
    hw_p = 28.816 * math.sqrt(mat["rho"] * ZA)
    delta = 0.0
    if beta * gamma > 1e-3:
        delta = math.log(hw_p / mat["I"]) + math.log(beta * gamma) - 0.5
        if delta < 0.0:
            delta = 0.0

    coll = max(0.153536/b2*ZA*(math.log(tau**2*(tau+2)/(2*(I/ME)**2)) + F - 2.0*delta), 0.0)
    
    # Убрали min(1.0, ...), чтобы не было ступеньки на 110 МэВ
    rad_factor = mat["Z"] * T / 800.0 
    return (coll + coll * rad_factor) * mat["rho"], coll * mat["rho"], coll * rad_factor * mat["rho"]

def csda(part, T0, mat, nstep=2000, straggling=True, seed=None):
    """CSDA с расчетом среднего пробега. Адаптивный шаг."""
    mass, z = PARTICLES[part]
    x = 0.0; T = T0
    dep = [0.0]; de = []
    
    # Адаптивный шаг: не более 1% энергии, но не меньше 0.01 МэВ
    while T > 0.05:
        dT = max(min(0.01 * T, T0 / 200), 0.01)
        
        s_val = (sp_elec(T, mat)[0] if part == "электрон" else sp_heavy(T, mass, z, mat))
        if s_val <= 0: break
        
        dx = min(dT / s_val, 5.0)  # Не более 5 см за шаг
        
        dep.append(dep[-1] + dx)
        de.append(s_val)
        x += dx
        
        # ВАЖНО: вычитаем ровно то, что потратили, чтобы не было выбросов
        T -= s_val * dx 
        
    de.append(de[-1] if de else 0.0)
    return x, np.array(dep), np.array(de)

def lateral_straggling_2d(part, T0, mat, n_particles=2000, n_steps=400):
    """2D-карта латерального рассеяния с корректным учетом 1/beta^2."""
    mass, z = PARTICLES[part]
    dT = T0 / n_steps
    X0 = 36.08 # Радиационная длина для воды (см)
    rng = np.random.default_rng()
    
    R_est, _, _ = csda(part, T0, mat, nstep=100, straggling=False)
    
    # Сетка 80x80 для плотного заполнения (без пунктира)
    x_bins = np.linspace(0, R_est * 1.05, 80)
    y_bins = np.linspace(-1.5, 1.5, 80)
    grid, _, _ = np.histogram2d([], [], bins=[x_bins, y_bins])
    
    for _ in range(n_particles):
        x, y = 0.0, 0.0
        theta = 0.0
        T = T0
        
        for i in range(n_steps):
            s_val = sp_heavy(T, mass, z, mat) if part != "электрон" else sp_elec(T, mat)[0]
            if s_val <= 0: break
            
            dx = dT / s_val 
            
            p = np.sqrt(T * (T + 2 * mass))
            beta = p / (T + mass)
            
            if p > 0 and beta > 0:
                # Формула Хайленда
                theta0 = (13.6 / (beta * p)) * z * np.sqrt(dx / X0) * (1 + 0.038 * np.log(dx / X0 + 1e-12))
                theta += rng.normal(0, theta0)
            
            x += dx * np.cos(theta)
            y += dx * np.sin(theta)
            T -= dT
            
            if 0 <= x < x_bins[-1] and y_bins[0] <= y <= y_bins[-1]:
                ix = np.searchsorted(x_bins, x) - 1
                iy = np.searchsorted(y_bins, y) - 1
                if 0 <= ix < 79 and 0 <= iy < 79:
                    grid[ix, iy] += 1

    return grid.T, x_bins, y_bins

def straggling_sigma(part, T0, mat, nstep=2000):
    """Стандартное отклонение пробега по Бору (интеграл дисперсии вдоль трека)."""
    mass, z = PARTICLES[part]
    dT = T0 / nstep
    T = T0
    sigma_R_sq = 0.0
    while T > 0.1:  # <-- Обрываем при T=0.1 МэВ, ниже формула Бора неприменима
        s_val = (sp_elec(T, mat)[0] if part == "электрон" else sp_heavy(T, mass, z, mat))
        if s_val <= 0: break
        dx = dT / s_val
        p = np.sqrt(T * (T + 2 * mass))
        beta = max(p / (T + mass), 0.01)  # <-- Кап на beta, чтобы не было деления на 0
        dOmega2_dx = 0.307 * (mat["Z"] / mat["A"]) * mat["rho"] / beta**2 * (1 - beta**2 / 2.0)
        sigma_R_sq += dOmega2_dx * dx / (s_val**2)
        T -= dT
    return np.sqrt(sigma_R_sq)

def range_vs_energy(part, mat, nE=60, seed=None):
    Emin, Emax = (0.5, 500.0) if part in ("протон", "альфа", "дейтрон") else (0.05, 50.0)
    Es = np.linspace(Emin, Emax, nE)
    # Берем средний пробег (индекс 1 - это dep, и из него [-1])
    return Es, np.array([csda(part, e, mat, nstep=800, seed=seed)[1][-1] for e in Es])

#  НЕЙТРОНЫ — мост в WSL (запускает OpenMC в Linux)
NEUTRON_SCRIPT = r'''
import os, json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
import openmc

C = json.loads(os.environ["PROM_CFG"])

def build_mat(name):
    m = openmc.Material()
    if name == "water":
        m.add_nuclide("H1", 2); m.add_nuclide("O16", 1); m.set_density("g/cm3", 1.0); m.add_s_alpha_beta("c_H_in_H2O")
    elif name == "heavy_water":
        m.add_nuclide("H2", 2); m.add_nuclide("O16", 1); m.set_density("g/cm3", 1.11); m.add_s_alpha_beta("c_D_in_D2O")
    elif name == "polyethylene":
        m.add_nuclide("H1", 2); m.add_nuclide("C0", 1); m.set_density("g/cm3", 0.94); m.add_s_alpha_beta("c_H_in_CH2")
    elif name == "borated_polyethylene":
        m.add_nuclide("H1", 2); m.add_nuclide("C0", 1); m.add_nuclide("B10", 0.5); m.set_density("g/cm3", 1.0); m.add_s_alpha_beta("c_H_in_CH2")
    elif name == "concrete":
        for el, w in [("H",0.01),("O",0.529),("Si",0.337),("Ca",0.044),("Al",0.034),("Fe",0.014),("Na",0.016),("Mg",0.002)]: m.add_element(el, w, "wo")
        m.set_density("g/cm3", 2.3)
    elif name == "concrete_magnetite":
        for el, w in [("H",0.005),("O",0.250),("Fe",0.600),("Si",0.050),("Ca",0.050),("Al",0.045)]: m.add_element(el, w, "wo")
        m.set_density("g/cm3", 4.0)
    elif name == "iron": m.add_element("Fe", 1.0); m.set_density("g/cm3", 7.874)
    elif name == "steel_304": m.add_element("Fe", 0.7); m.add_element("Cr", 0.19); m.add_element("Ni", 0.09); m.set_density("g/cm3", 8.0)
    elif name == "lead": m.add_element("Pb", 1.0); m.set_density("g/cm3", 11.35)
    elif name == "tungsten": m.add_element("W", 1.0); m.set_density("g/cm3", 19.3)
    elif name == "graphite": m.add_nuclide("C0", 1.0); m.set_density("g/cm3", 1.7); m.add_s_alpha_beta("c_Graphite")
    elif name == "beryllium": m.add_element("Be", 1.0); m.set_density("g/cm3", 1.85)
    elif name == "uranium": m.add_nuclide("U235", 0.05); m.add_nuclide("U238", 0.95); m.set_density("g/cm3", 19.0)
    elif name == "b4c": m.add_nuclide("B10", 4.0); m.add_nuclide("B11", 16.0); m.add_nuclide("C0", 5.0); m.set_density("g/cm3", 2.52)
    elif name == "cadmium": m.add_element("Cd", 1.0); m.set_density("g/cm3", 8.65)
    elif name == "gadolinium": m.add_element("Gd", 1.0); m.set_density("g/cm3", 7.9)
    elif name == "hafnium": m.add_element("Hf", 1.0); m.set_density("g/cm3", 13.3)
    elif name == "zircaloy": m.add_element("Zr", 0.982); m.add_element("Sn", 0.015); m.set_density("g/cm3", 6.56)
    elif name == "borated_steel": m.add_element("Fe", 0.98, "wo"); m.add_element("B", 0.02, "wo"); m.set_density("g/cm3", 7.8)
    elif name == "lih": m.add_element("Li", 1.0); m.add_nuclide("H1", 1.0); m.set_density("g/cm3", 0.78)
    elif name == "lif": m.add_element("Li", 1.0); m.add_element("F", 1.0); m.set_density("g/cm3", 2.64)
    elif name == "beo": m.add_element("Be", 1.0); m.add_element("O", 1.0); m.set_density("g/cm3", 3.01)
    elif name == "uo2": m.add_nuclide("U235", 0.05); m.add_nuclide("U238", 0.95); m.add_element("O", 2.0); m.set_density("g/cm3", 10.97)
    elif name == "wc": m.add_element("W", 1.0); m.add_element("C", 1.0); m.set_density("g/cm3", 15.6)
    else: raise ValueError("Материал '" + str(name) + "' не поддержан в NEUTRON_SCRIPT")
    return m

mat = build_mat(C["material"])
materials = openmc.Materials([mat])
R = float(C["radius"])
sph = openmc.Sphere(r=R, boundary_type="vacuum")
cell = openmc.Cell(fill=mat, region=-sph)
geom = openmc.Geometry([cell])

src = openmc.IndependentSource()
src.space= openmc.stats.Point((0,0,0))
src.angle  = openmc.stats.Isotropic()

spec_type = C.get("spectrum", "mono")
if spec_type == "u235":
    # Стандартный спектр деления U-235 (Watt)
    src.energy = openmc.stats.Watt(a=0.988, b=2.249)
elif spec_type == "cf252":
    # Спектр спонтанного деления Cf-252 (Watt)
    src.energy = openmc.stats.Watt(a=1.18, b=1.034)
else:
    # Моноэнергетический
    src.energy = openmc.stats.Discrete([C["energy_MeV"]*1e6], [1.0])
src.particle = "neutron"

st = openmc.Settings()
st.run_mode = "fixed source"
st.source   = src
st.particles = int(C["particles"])
st.batches   = int(C["batches"])

tals= openmc.Tallies()
ebins = np.logspace(-3, 7, 100)
ef= openmc.EnergyFilter(ebins)
tsp   = openmc.Tally(name="spectrum")
tsp.filters = [ef]; tsp.scores = ["flux"]
tals.append(tsp)

n = int(C["mesh_n"])
mesh = openmc.RegularMesh()
mesh.dimension= [n, 1, n]
mesh.lower_left  = [-R, -R/n, -R]
mesh.upper_right = [ R,  R/n,  R]
tm = openmc.Tally(name="mesh")
tm.filters = [openmc.MeshFilter(mesh)]; tm.scores = ["flux"]
tals.append(tm)

tg = openmc.Tally(name="glob")
tg.scores = ["absorption","fission","scatter","(n,gamma)"]
tals.append(tg)

# --- Многогрупповой анализ (Тепловые, Резонансные, Быстрые) ---
# 0 - 0.625 эВ (тепловые), 0.625 - 100 кэВ (резонансные), > 100 кэВ (быстрые)
group_bins = [0.0, 0.625, 100000.0, 20000000.0] 
gf = openmc.EnergyFilter(group_bins)
tgrp = openmc.Tally(name="groups")
tgrp.filters = [gf]; tgrp.scores = ["flux", "absorption", "fission"]
tals.append(tgrp)

model = openmc.Model(geom, materials, st, tals)
sp_path = model.run(output=True)

with openmc.StatePoint(sp_path) as sp:
    flux = sp.get_tally(name="spectrum").mean.flatten()
    mm= sp.get_tally(name="mesh").mean.reshape((n,1,n))[:,0,:].T
    df   = sp.get_tally(name="glob").get_pandas_dataframe()
    def gv(s):
        r = df[df["score"]==s]["mean"].values
        return float(r[0]) if len(r) else 0.0
    absb = gv("absorption"); fiss = gv("fission")
    scat = gv("scatter");ng   = gv("(n,gamma)")
    
    # РАСЧЕТ ДОЗЫ ЧЕРЕЗ КОЭФФИЦИЕНТЫ (OpenMC 0.15.3)
    # Добавляем расчет ec здесь, чтобы он был доступен для дозы
    ec = np.sqrt(ebins[:-1]*ebins[1:])
    
    # РАСЧЕТ ДОЗЫ ЧЕРЕЗ КОЭФФИЦИЕНТЫ (OpenMC >= 0.15.3)
    try:
        # Получаем энергии (в эВ) и коэффициенты (в пЗв·см²) для нейтронов
        dose_energies, dose_coeffs = openmc.data.dose_coefficients(particle='neutron', geometry='AP', data_source='icrp74')
        
        # Интерполируем коэффициенты на наш энергетический спектр (ec - это середины бинов)
        interp_coeffs = np.interp(ec, dose_energies, dose_coeffs) / 1e12
        
        # Считаем дозу: сумма (поток * коэффициент)
        # Поток из OpenMC уже проинтегрирован по бину, поэтому умножать на ширину не нужно
        dose_val = float(np.sum(flux * interp_coeffs))
    except Exception as e:
        print(f"Ошибка расчета дозы: {e}")
        dose_val = 0.0

    # Извлечение группового потока
    try:
        grp_df = sp.get_tally(name="groups").get_pandas_dataframe()
        # Усредняем по всем ячейкам, если их несколько
        grp_flux = grp_df[grp_df["score"]=="flux"]["mean"].values.tolist()
        if not grp_flux: grp_flux = [0.0, 0.0, 0.0]
    except Exception:
        grp_flux = [0.0, 0.0, 0.0]

ec = np.sqrt(ebins[:-1]*ebins[1:])

plt.figure(figsize=(8,5))
plt.step(ec, flux, where="mid", color="teal", lw=1.5)
plt.xscale("log"); plt.yscale("log")
plt.xlabel("Энергия нейтронов, эВ"); plt.ylabel("Поток (усл. ед.)")
plt.title("Спектр нейтронов: " + C["material"] +f", источник {C['energy_MeV']} МэВ")
plt.axvline(0.0253, color="red", ls="--", alpha=.6, label="kT = 0.0253 эВ (T=293 K)")
plt.axvline(C["energy_MeV"]*1e6, color="orange", ls="--", alpha=.6, label="источник")
plt.legend(); plt.grid(alpha=.3, which="both"); plt.tight_layout()
plt.savefig(C["out_spec"], dpi=120); plt.close()

mm2 = mm.copy(); pos = mm2[mm2>0]
vmin = pos.min() if pos.size else 1e-12; mm2[mm2<=0] = vmin
plt.figure(figsize=(7,6))
im = plt.imshow(mm2, origin="lower", extent=[-R,R,-R,R], cmap="inferno", norm=LogNorm(vmin=vmin, vmax=mm2.max()))
plt.colorbar(im, label="Поток нейтронов")
plt.xlabel("X, см"); plt.ylabel("Z, см")
plt.title("2D карта потока нейтронов: " + C["material"])
plt.tight_layout(); plt.savefig(C["out_map"], dpi=120); plt.close()

json.dump({
    "absorption": absb, "fission": fiss, "scatter": scat, "ngamma": ng, 
    "dose": dose_val, "groups": grp_flux,
    "spectrum_E": ec.tolist(), "spectrum_flux": flux.tolist()
}, open(C["out_json"], "w"))
print("NEUTRON_DONE")
'''
def run_neutrons_wsl(cfg, log_cb):
    tmp = tempfile.mkdtemp(prefix="prom_")
    def to_wsl(p):
        p = os.path.abspath(p).replace("\\", "/")
        if len(p) > 1 and p[1] == ":": p = "/mnt/" + p[0].lower() + p[2:]
        return p
    try:
        script_path = os.path.join(tmp, "neu.py")
        with open(script_path, "w", encoding="utf-8") as f: f.write(NEUTRON_SCRIPT)
        cfg = dict(cfg)
        cfg["out_spec"] = to_wsl(os.path.join(tmp, "spec.png"))
        cfg["out_map"]  = to_wsl(os.path.join(tmp, "map.png"))
        cfg["out_json"] = to_wsl(os.path.join(tmp, "res.json"))
        
        cfg_json = json.dumps(cfg)
        wsl_script = to_wsl(script_path)
        wsl_dir = os.path.dirname(wsl_script)
        
        # ФИКС: После выполнения скрипта даем полные права на папку (chmod 777), 
        # чтобы Windows мог прочитать созданные файлы (res.json, spec.png)
        inner = (f"export PROM_CFG='{cfg_json}'; source ~/.bashrc > /dev/null 2>&1; "
                 f"conda activate openmc && cd {wsl_dir} && python {wsl_script} && chmod -R 777 {wsl_dir}")
        log_cb(f"[WSL] запуск OpenMC: материал={cfg['material']}, R={cfg['radius']} см, E={cfg['energy_MeV']} МэВ")
        log_cb("[WSL] подождите, первый запуск может занять минуту...")
        
        try:
            proc = subprocess.run(["wsl", "bash", "-lc", inner], capture_output=True, text=True, timeout=3600)
        except FileNotFoundError:
            raise RuntimeError("Команда 'wsl' не найдена.\nУбедись, что WSL установлен (wsl --install).")
        except subprocess.TimeoutExpired:
            raise RuntimeError("OpenMC в WSL превысил лимит времени (3600 с). Уменьшите число частиц/батчей.")
            
        if proc.stdout:
            # Фильтруем C++ спам от OpenMC
            lines = proc.stdout.splitlines()
            clean_lines = []
            for line in lines:
                if any(spam in line for spam in ["Copyright", "Date/Time", "MPI Processes", "####", "====", "TIMING STATISTICS", "Calculation Rate", "Reading", "Preparing", "Writing"]):
                    continue
                if line.strip() == "":
                    continue
                clean_lines.append(line)
            
            if clean_lines:
                log_cb("[WSL STDOUT]\n" + "\n".join(clean_lines[-50:])) # Показываем последние 50 полезных строк

        if proc.returncode != 0 and proc.stderr: 
            log_cb("[WSL stderr] " + proc.stderr[-1000:])
        if "NEUTRON_DONE" not in (proc.stdout or ""): 
            stderr_tail = (proc.stderr or "").strip()[-2000:]
            hint = ""
            if "openmc" in stderr_tail.lower() and "not found" in stderr_tail.lower():
                hint = "\nПодсказка: активируйте окружение OpenMC в WSL (conda activate openmc)."
            raise RuntimeError("OpenMC (WSL) не завершился успешно." + hint + "\n" + stderr_tail)
            
        res_path = os.path.join(tmp, "res.json")
        with open(res_path, encoding="utf-8") as f: stats = json.load(f)
        
        return {"spec_img": os.path.join(tmp, "spec.png"),
                "map_img":  os.path.join(tmp, "map.png"),
                "stats":    stats}
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    # ЛОГИ
_logger  = logging.getLogger("prometheus")
_logger.setLevel(logging.DEBUG)
_log_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
_LOG_PATH = None

def setup_log_file(out_dir):
    """Создаёт файл лога и удаляет старые (храним последние 20)."""
    global _LOG_PATH
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(out_dir, f"prom_log_{ts}.txt")
    logs = sorted(glob.glob(os.path.join(out_dir, "prom_log_*.txt")))
    for old in logs[:-19]:
        try:
            os.remove(old)
        except OSError:
            pass
    # Не дублируем обработчики при повторном вызове
    for h in list(_logger.handlers):
        if isinstance(h, logging.FileHandler):
            _logger.removeHandler(h)
            try: h.close()
            except Exception: pass
    fh = logging.FileHandler(path, encoding="utf-8")
    fh.setFormatter(_log_fmt)
    _logger.addHandler(fh)
    _LOG_PATH = path
    return path


def get_log_path():
    return _LOG_PATH


# Загружаем пользовательские материалы из output/custom_materials.json (если есть)
load_custom_materials()


def run_neutrons_docker(cfg, log_cb):
    import tempfile, subprocess, os, json, shutil
    if shutil.which("docker") is None:
        raise RuntimeError(
            "Docker не найден в PATH.\n"
            "Установите и запустите Docker Desktop, затем соберите образ:\n"
            "  docker build -t prometheus-openmc ."
        )
    tmp = tempfile.mkdtemp(prefix="prom_")
    try:
        # Сохраняем скрипт во временную папку
        script_path = os.path.join(tmp, "neu.py")
        with open(script_path, "w", encoding="utf-8") as f: 
            f.write(NEUTRON_SCRIPT)
        
        cfg = dict(cfg)
        cfg["out_spec"] = "/data/spec.png"
        cfg["out_map"]  = "/data/map.png"
        cfg["out_json"] = "/data/res.json"
        
        cfg_json = json.dumps(cfg)
        
        # Docker Desktop на Windows принимает путь вида C:/path
        win_path = os.path.abspath(tmp).replace("\\", "/")

        # Проверяем наличие образа с понятным сообщением
        try:
            img = subprocess.run(
                ["docker", "image", "inspect", "prometheus-openmc"],
                capture_output=True, text=True, timeout=15)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Docker не отвечает (timeout 15 с). Убедитесь, что Docker Desktop запущен.")
        except FileNotFoundError:
            raise RuntimeError("Команда 'docker' не найдена. Установите Docker Desktop.")
        if img.returncode != 0:
            raise RuntimeError(
                "Docker-образ 'prometheus-openmc' не найден.\n"
                "Соберите его в папке проекта:\n"
                "  docker build -t prometheus-openmc ."
            )
            
        # Команда запуска Docker
        cmd = [
            "docker", "run", "--rm",
            "-v", f"{win_path}:/data",
            "-e", f"PROM_CFG={cfg_json}",
            "prometheus-openmc",
            "python", "/data/neu.py"
        ]
        
        log_cb(f"[DOCKER] запуск OpenMC: материал={cfg['material']}, R={cfg['radius']} см, E={cfg['energy_MeV']} МэВ")
        log_cb("[DOCKER] подождите, контейнер запускается...")
        
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        except subprocess.TimeoutExpired:
            raise RuntimeError("OpenMC в Docker превысил лимит времени (3600 с). Уменьшите число частиц/батчей.")
        
        # Фильтрация логов (убираем C++ спам)
        if proc.stdout: 
            lines = proc.stdout.splitlines()
            clean = [l for l in lines if not any(s in l for s in ["Copyright", "Date/Time", "TIMING", "Reading", "Preparing", "Writing", "####", "===="])]
            if clean: log_cb("[DOCKER STDOUT]\n" + "\n".join(clean[-20:]))
            
        if proc.returncode != 0 and proc.stderr: 
            log_cb("[DOCKER stderr] " + proc.stderr[-1000:])
            
        if "NEUTRON_DONE" not in (proc.stdout or ""): 
            stderr_tail = (proc.stderr or "").strip()[-2000:]
            raise RuntimeError("OpenMC (Docker) не завершился успешно.\n" + stderr_tail)
            
        res_path = os.path.join(tmp, "res.json")
        with open(res_path, encoding="utf-8") as f: 
            stats = json.load(f)
        
        return {
            "spec_img": os.path.join(tmp, "spec.png"),
            "map_img":  os.path.join(tmp, "map.png"),
            "stats":    stats
        }
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

def attach_log_widget(widget):
    class _QH(logging.Handler):
        def __init__(self, w): super().__init__(); self.w = w
        def emit(self, r):
            try:
                # Локальный импорт, чтобы не было ошибки Undefined name 'QtGui'
                from PySide6 import QtGui 
                msg = self.format(r)
                if r.levelno >= logging.ERROR: color = "#ef5350"
                elif r.levelno >= logging.WARNING: color = "#ffa726"
                else: color = "#66bb6a"
                
                import html
                safe_msg = html.escape(msg).replace("\n", "<br>")
                html_msg = f'<span style="color:{color}; white-space: pre-wrap; font-family: Consolas, monospace;">{safe_msg}</span>'
                
                # Принудительно вставляем как HTML в конец
                cur = self.w.textCursor()
                cur.movePosition(QtGui.QTextCursor.MoveOperation.End)
                self.w.setTextCursor(cur)
                self.w.insertHtml(html_msg)
                self.w.insertHtml("<br>")
                self.w.ensureCursorVisible()
            except Exception: pass
    qh = _QH(widget); qh.setFormatter(_log_fmt); _logger.addHandler(qh)

def plog(msg, level="info"): getattr(_logger, level)(msg)

def fmt_hl(s):
    if s >= _Y: return f"{s/_Y:.3g} лет"
    if s >= _D: return f"{s/_D:.3g} сут"
    if s >= _H: return f"{s/_H:.3g} ч"
    if s >= 60: return f"{s/60:.3g} мин"
    return f"{s:.3g} с"

if __name__ == "__main__":
    print("=== Самопроверка physics.py ===")
    print(f"Материалов: {len(GAMMA_MATS)}, Изотопов: {len(ISOTOPES)}")
    m = make_gamma_mat("water"); print(f"Вода: mu/rho @ 1 МэВ = {m.mu_rho(1.0):.4f}")
    R_p, _, _ = csda("протон", 100.0, CP_MAT["вода"]); print(f"Протон 100 МэВ: пробег = {R_p:.3f} см")
    print("=== Всё OK ===")