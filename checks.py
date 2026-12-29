"""checks.py — единый реестр автопроверок Prometheus Core.

Модуль используется и графическим «Центром верификации», и pytest.
Каждая проверка возвращает строку с подробностями или выбрасывает
исключение. Нейтронный модуль OpenMC в рантайме не запускается —
проверяется только синтаксис и полнота NEUTRON_SCRIPT.
"""
import ast
import math
import os
import sys
import time
import traceback

import numpy as np

import physics as P
import validator

GROUPS = [
    ("system", "Система и зависимости", "🧩"),
    ("data", "База данных материалов", "🗄"),
    ("nist", "Эталоны NIST", "📐"),
    ("gamma", "Гамма-Монте-Карло", "☢"),
    ("charged", "Заряженные частицы", "⚡"),
    ("bench", "Физические бенчмарки", "🎯"),
    ("neutron", "Нейтронный модуль", "⚛"),
]


class CheckSkipped(Exception):
    """Проверка пропущена по внешним причинам (не ошибка)."""


def _check_dependencies():
    required = ["numpy", "scipy", "matplotlib", "numba", "xraylib",
                "pyvista", "reportlab", "psutil", "PySide6"]
    versions = []
    missing = []
    for name in required:
        try:
            mod = __import__(name)
            ver = getattr(mod, "__version__", "")
            if name == "xraylib" and not ver:
                try:
                    ver = __import__("xraylib").__version__
                except Exception:
                    ver = ""
            versions.append(f"{name} {ver}".strip())
        except Exception as exc:
            missing.append(f"{name}: {exc}")
    if missing:
        raise AssertionError("Нет зависимостей: " + "; ".join(missing))
    return ", ".join(versions)


def _check_data_files():
    data_dir = P.DATA_DIR
    files = {
        "materials.json": os.path.join(data_dir, "materials.json"),
        "isotopes.json": os.path.join(data_dir, "isotopes.json"),
        "xcom_elements.json": os.path.join(data_dir, "xcom_elements.json"),
    }
    sizes = []
    for label, path in files.items():
        if not os.path.isfile(path):
            raise AssertionError(f"Не найден файл данных: {path}")
        size = os.path.getsize(path)
        if size <= 0:
            raise AssertionError(f"Пустой файл данных: {label}")
        sizes.append(f"{label} ({size // 1024} КБ)")
    xcom = P._get_xcom_elements()
    if len(xcom) < 45:
        raise AssertionError(f"В кэше XCOM только {len(xcom)} элементов")
    n_e = len(next(iter(xcom.values()))["E"])
    if n_e != 26:
        raise AssertionError(f"Сетка XCOM: {n_e} энергий вместо 26")
    return f"{', '.join(sizes)}; XCOM: {len(xcom)} элементов × {n_e} энергий"


def _check_materials_integrity():
    mats = P.GAMMA_MATS
    if len(mats) < 100:
        raise AssertionError(f"Мало материалов: {len(mats)} (ожидается ≥ 100)")
    n_points = 0
    for name, d in mats.items():
        E = np.asarray(d.get("E", []), dtype=float)
        mu = np.asarray(d.get("mu", []), dtype=float)
        if len(E) != 26 or len(mu) != 26:
            raise AssertionError(f"{name}: ожидается 26 энергий, получено {len(E)}/{len(mu)}")
        if not np.all(np.isfinite(E)) or np.any(E <= 0):
            raise AssertionError(f"{name}: некорректная сетка энергий")
        if not np.all(np.isfinite(mu)) or np.any(mu <= 0):
            raise AssertionError(f"{name}: μ содержит ноль/NaN/отрицательные значения")
        partial = sum(np.asarray(d.get(k, np.zeros_like(mu)), dtype=float)
                      for k in ("mu_pe", "mu_comp", "mu_coh", "mu_pair"))
        if not np.allclose(partial, mu, rtol=1e-6, atol=1e-12):
            raise AssertionError(f"{name}: сумма парциальных μ не совпадает с mu")
        for key in ("Z", "A", "rho"):
            val = float(d.get(key, 0))
            if not math.isfinite(val) or val <= 0:
                raise AssertionError(f"{name}: некорректное поле {key}={val}")
        n_points += len(E)
    return f"{len(mats)} материалов, {n_points} точек, μ>0, парциальные суммы сходятся"


def _check_isotopes_integrity():
    if len(P.ISOTOPES) < 53:
        raise AssertionError(f"Мало изотопов: {len(P.ISOTOPES)}")
    n_lines = 0
    no_gamma = []
    for name, rec in P.ISOTOPES.items():
        lines = rec.get("lines") or []
        if not lines:
            raise AssertionError(f"{name}: нет гамма-линий")
        valid = [line for line in lines
                 if len(line) >= 2 and line[0] > 0 and line[1] > 0]
        if not valid:
            # P-32 (чистый бета-излучатель) и нейтронные источники Am-Be/Pu-Be
            # не имеют гамма-линий и хранятся с нулевой заглушкой.
            if rec.get("_note"):
                no_gamma.append(name)
                continue
            raise AssertionError(f"{name}: нет корректных гамма-линий")
        if len(valid) != len(lines):
            raise AssertionError(f"{name}: некорректная линия в {lines!r}")
        n_lines += len(valid)
        hl = float(rec.get("half_life_s", 0.0))
        if not math.isfinite(hl) or hl < 0:
            raise AssertionError(f"{name}: некорректный период полураспада {hl}")
    detail = f"{len(P.ISOTOPES)} изотопов, {n_lines} гамма-линий"
    if no_gamma:
        detail += f"; без гамма-линий: {', '.join(no_gamma)}"
    return detail


def _check_cp_mat_integrity():
    for name, rec in P.CP_MAT.items():
        for key in ("Z", "A", "rho", "I", "ZA"):
            if key not in rec:
                raise AssertionError(f"{name}: отсутствует поле {key}")
            val = float(rec[key])
            if not math.isfinite(val) or val <= 0:
                raise AssertionError(f"{name}: некорректное {key}={val}")
        if not (0.25 < float(rec["ZA"]) < 0.65):
            raise AssertionError(f"{name}: подозрительное Z/A={rec['ZA']}")
    return f"{len(P.CP_MAT)} материалов для заряженных частиц, Z/A в норме"


def _check_nist_xcom():
    total = 0
    max_err = 0.0
    worst = ""
    for mat_name, points in validator.NIST_REF.items():
        if mat_name not in P.GAMMA_MATS:
            raise AssertionError(f"Нет материала {mat_name} для NIST-валидации")
        mat_obj = P.make_gamma_mat(mat_name)
        for E, ref_val in points.items():
            calc_val = mat_obj.mu_rho(E)
            err = abs(calc_val - ref_val) / ref_val * 100.0
            total += 1
            if err > max_err:
                max_err = err
                worst = f"{mat_name}@{E} МэВ"
    if total < 36:
        raise AssertionError(f"Слишком мало точек NIST XCOM: {total}")
    if max_err >= 1.0:
        raise AssertionError(f"Расхождение NIST XCOM {max_err:.3f}% ({worst}) ≥ 1%")
    return f"{total} точек, макс. расхождение {max_err:.3f}% ({worst})"


def _check_nist_pstar():
    from scipy.interpolate import PchipInterpolator
    mat = P.CP_MAT["вода"]
    nist_E = np.array([10, 20, 50, 100, 200, 500], dtype=float)
    nist_SP = np.array([45.64, 26.05, 12.44, 7.286, 4.491, 2.743])
    my_E = np.linspace(10, 500, 100)
    rho = mat["rho"]
    my_SP = np.array([P.sp_heavy(E, P.MP, 1, mat) / rho for E in my_E])
    good = np.isfinite(my_SP) & (my_SP > 0)
    if good.sum() == 0:
        raise AssertionError("sp_heavy вернул нули/NaN")
    spline = PchipInterpolator(np.log10(nist_E), np.log10(nist_SP))
    interp_nist = 10 ** spline(np.log10(my_E[good]))
    rel_err = np.abs((my_SP[good] - interp_nist) / interp_nist) * 100
    if float(np.max(rel_err)) >= 1.0:
        raise AssertionError(f"PSTAR: макс. расхождение {np.max(rel_err):.2f}% ≥ 1%")
    return f"средняя {np.mean(rel_err):.2f}%, макс. {np.max(rel_err):.2f}%"


def _check_nist_estar():
    mat = P.CP_MAT["вода"]
    nist = {1.0: 1.862, 10.0: 2.149, 50.0: 3.286}
    parts = []
    for E, ref in nist.items():
        val = P.sp_elec(E, mat)[0] / mat["rho"]
        err = (val - ref) / ref * 100.0
        parts.append(f"{E:g} МэВ: {err:+.2f}%")
        if abs(err) >= 5.0:
            raise AssertionError(f"ESTAR {E} МэВ: расхождение {err:+.2f}% ≥ 5%")
    return "отклонения: " + ", ".join(parts)


def _check_gamma_materials_load():
    n = 0
    for name in P.GAMMA_MATS:
        mat = P.make_gamma_mat(name)
        val = mat.mu_rho(1.0)
        if not math.isfinite(val) or val <= 0:
            raise AssertionError(f"{name}: mu_rho(1 МэВ)={val}")
        n += 1
    P.make_gamma_mat.cache_clear()
    return f"создано {n} объектов GammaMaterial"


def _check_gamma_beer_lambert():
    mat = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    thick = 1.5
    r = P.gamma_mc(mat=mat, R=thick, spec_lines=spec, n_hist=20000,
                   seed=123, geom="slab", layers=[(mat, thick)])
    if r is None:
        raise AssertionError("gamma_mc вернул None")
    sim = r["nlk_uncoll"] / r["n"]
    th = float(np.exp(-mat.macro(max(np.mean([l[0] for l in spec]), mat.Emin)) * thick))
    rel = abs(sim - th) / th * 100.0
    if rel >= 2.0:
        raise AssertionError(f"Закон Бугера: МК={sim:.4f}, теория={th:.4f}, откл. {rel:.2f}%")
    return f"вода 1.5 см: МК={sim:.4f}, теория={th:.4f}, откл. {rel:.2f}%"


def _check_gamma_sphere():
    mat = P.make_gamma_mat("lead")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    r = P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=2000, seed=42, geom="sphere")
    if r is None:
        raise AssertionError("gamma_mc вернул None")
    for key in ("dose", "dose_detector", "nlk_uncoll", "n", "theor_escape", "rad_dose"):
        if key not in r:
            raise AssertionError(f"нет ключа {key}")
    if r["n"] != 2000:
        raise AssertionError(f"n={r['n']} вместо 2000")
    if not (0 <= r["nlk_uncoll"] / r["n"] <= 1 and 0 < r["theor_escape"] <= 1):
        raise AssertionError("некорректное пропускание")
    if not math.isfinite(r["dose_detector"]):
        raise AssertionError("dose_detector не конечен")
    return f"Pb 5 см: доза={r['dose_detector']:.3e}, пропускание={r['nlk_uncoll']/r['n']:.4f}"


def _check_gamma_slab_layers():
    mats = [P.make_gamma_mat(k) for k in ("lead", "polyethylene", "concrete")]
    layers = list(zip(mats, [1.0, 2.0, 3.0]))
    spec = P.ISOTOPES["Co-60"]["lines"]
    r = P.gamma_mc(mat=mats[0], R=6.0, spec_lines=spec, n_hist=1500, seed=7,
                   geom="slab", layers=layers)
    if r is None or r["n"] != 1500:
        raise AssertionError("некорректный результат slab-расчёта")
    if not math.isfinite(r["dose_detector"]) or len(r["rad_dose"]) != 40:
        raise AssertionError("некорректный профиль дозы")
    return f"3 слоя (1+2+3 см), Co-60, доза={r['dose_detector']:.3e}"


def _check_gamma_energy_conservation():
    mat = P.make_gamma_mat("lead")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    n = 1000
    r = P.gamma_mc(mat=mat, R=2.0, spec_lines=spec, n_hist=n, seed=5,
                   geom="slab", layers=[(mat, 2.0)])
    mean_E0 = sum(e * w for e, w in spec) / sum(w for _, w in spec)
    e_dep = r["mean"] * n
    e_leak = float(np.sum(r["leak"]))
    total = e_dep + e_leak
    expected = mean_E0 * n
    rel = abs(total - expected) / expected
    if rel > 1e-5:
        raise AssertionError(f"Баланс энергии: {total:.6g} vs {expected:.6g} (Δ={rel:.2e})")
    return f"E_dep+E_leak={total:.6g} МэВ, ожидается {expected:.6g} МэВ (Δ={rel:.1e})"


def _check_gamma_tracks_3d():
    mat = P.make_gamma_mat("lead")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    r = P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=500, seed=1,
                   geom="sphere", source_radius=1.0)
    tracks = r["tracks"]
    lengths = r["track_lengths"]
    events = r["track_events"]
    if tracks.shape != (50, 500, 3) or lengths.shape != (50,) or events.shape != (50, 500):
        raise AssertionError("некорректные размеры массивов треков")
    all_events = set()
    for i in range(50):
        ln = int(lengths[i])
        if ln < 1:
            continue
        all_events.update(int(v) for v in events[i, :ln])
        start = tracks[i, 0]
        if np.linalg.norm(start) > 1.001:
            raise AssertionError(f"старт трека {i} вне радиуса источника: {start}")
    if not all_events.issubset({0, 1, 2, 3, 4}):
        raise AssertionError(f"неизвестные типы событий: {all_events}")
    if not (all_events & {1, 2}):
        raise AssertionError("в треках нет ни одного взаимодействия (фото/Комптон)")
    if not r["source_radius"] == 1.0:
        raise AssertionError("source_radius не сохранён в результате")
    return f"50 треков, события {sorted(all_events)}, старт в сфере R=1 см"


def _check_gamma_absolute_dose():
    mat = P.make_gamma_mat("lead")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    r = P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=1000, seed=1, geom="sphere")
    res = P.absolute_dose(r, 1e9, "Бк", 1.0, "ч", True, "Cs-137")
    res2 = P.absolute_dose(r, 2e9, "Бк", 1.0, "ч", True, "Cs-137")
    if res["dose_abs"] <= 0:
        raise AssertionError("dose_abs ≤ 0")
    if abs(res2["dose_abs"] / res["dose_abs"] - 2.0) > 1e-9:
        raise AssertionError("доза нелинейна по активности")
    res_unknown = P.absolute_dose(r, 1e9, "Бк", 1.0, "ч", False, "Unknown-999")
    if res_unknown["dose_abs"] <= 0:
        raise AssertionError("fallback изотопа не работает")
    return f"1 ГБк×1ч: {res['dose_abs']:.3e} Зв; линейность и fallback OK"


def _check_charged_stopping():
    mat = P.CP_MAT["вода"]
    out = []
    for part, mass, z in (("протон", P.MP, 1), ("альфа", P.MALPHA, 2),
                          ("дейтрон", 2 * P.MP, 1)):
        v = P.sp_heavy(100.0, mass, z, mat)
        if not math.isfinite(v) or v <= 0:
            raise AssertionError(f"{part}: sp_heavy={v}")
        out.append(f"{part}={v:.3f}")
    se = P.sp_elec(100.0, mat)
    if not math.isfinite(se[0]) or se[0] <= 0:
        raise AssertionError(f"электрон: sp_elec={se}")
    out.append(f"электрон={se[0]:.3f}")
    return ", ".join(out) + " МэВ/см (вода, 100 МэВ)"


def _check_charged_csda():
    mat = P.CP_MAT["вода"]
    out = []
    for part, E in (("протон", 100.0), ("альфа", 5.0),
                    ("электрон", 1.0), ("дейтрон", 100.0)):
        R, dep, de = P.csda(part, E, mat)
        if not math.isfinite(R) or R <= 0:
            raise AssertionError(f"{part}({E}): R={R}")
        if len(dep) != len(de) or len(dep) < 10 or not np.all(np.isfinite(de)):
            raise AssertionError(f"{part}: некорректные массивы dE/dx")
        out.append(f"{part}({E}) R={R:.3g} см")
    R_e = P.csda("электрон", 1.0, mat)[0]
    if abs(R_e - 0.4367) / 0.4367 > 0.05:
        raise AssertionError(f"CSDA электрона 1 МэВ: {R_e:.4f} vs NIST 0.4367 см")
    return "; ".join(out) + f"; R_e(1 МэВ)={R_e:.4f} см"


def _check_charged_range_curve():
    mat = P.CP_MAT["вода"]
    x, y = P.range_vs_energy("протон", mat, nE=20)
    if len(x) != 20 or len(y) != 20 or not np.all(np.diff(y) > 0):
        raise AssertionError("кривая пробег-энергия не монотонна")
    return f"20 точек, R(0.5 МэВ)≈{y[0]:.3g} см, R(500 МэВ)={y[-1]:.3g} см"


def _check_charged_straggling():
    mat = P.CP_MAT["вода"]
    s100 = P.straggling_sigma("протон", 100.0, mat, nstep=200)
    s200 = P.straggling_sigma("протон", 200.0, mat, nstep=200)
    R100 = P.csda("протон", 100.0, mat)[0]
    if not (math.isfinite(s100) and s100 > 0):
        raise AssertionError(f"sigma(100)={s100}")
    if not s200 > s100:
        raise AssertionError(f"sigma не растёт с энергией: {s100:.3e} -> {s200:.3e}")
    if not (0.0001 < s100 / R100 < 0.2):
        raise AssertionError(f"подозрительное sigma/R={s100 / R100:.3f}")
    return f"σ(100 МэВ)={s100:.3e} см, σ/R={s100 / R100 * 100:.2f}%, σ(200)={s200:.3e} см"


def _check_charged_lateral():
    mat = P.CP_MAT["вода"]
    grid, xb, yb = P.lateral_straggling_2d("протон", 100.0, mat,
                                           n_particles=200, n_steps=100)
    if grid.shape != (79, 79) or len(xb) != 80 or len(yb) != 80:
        raise AssertionError(f"некорректная сетка: {grid.shape}, {len(xb)}, {len(yb)}")
    if not np.all(np.isfinite(grid)) or grid.sum() <= 0:
        raise AssertionError("пустая или некорректная 2D-карта")
    return f"grid={grid.shape}, заполнено {int((grid > 0).sum())} ячеек"


def _check_neutron_script_syntax():
    try:
        compile(P.NEUTRON_SCRIPT, "NEUTRON_SCRIPT", "exec")
        ast.parse(P.NEUTRON_SCRIPT)
    except SyntaxError as exc:
        raise AssertionError(f"Синтаксическая ошибка NEUTRON_SCRIPT: {exc}")
    required = ["build_mat", "borated_steel", "water", "lih", "lif",
                "beo", "uo2", "wc", "heavy_water", "concrete_magnetite"]
    missing = [name for name in required if name not in P.NEUTRON_SCRIPT]
    if missing:
        raise AssertionError("В NEUTRON_SCRIPT отсутствуют: " + ", ".join(missing))
    if "fallback" in P.NEUTRON_SCRIPT.lower():
        raise AssertionError("В build_mat остался fallback-материал")
    return f"синтаксис OK, {len(required)} обязательных материалов/функций на месте"


def _check_bench_inverse_square():
    """Закон обратных квадратов для точечного изотропного источника."""
    ref_iso = "Co-60"
    ref = P.point_dose_rate(ref_iso, 1e9, 1.0)["dose_rate_gy_s"]
    max_dev = 0.0
    parts = []
    for r in (0.25, 0.5, 1.0, 2.0, 5.0, 10.0):
        d = P.point_dose_rate(ref_iso, 1e9, r)["dose_rate_gy_s"]
        dev = abs(d * r * r / ref - 1.0) * 100.0
        max_dev = max(max_dev, dev)
        if dev > 1e-6:
            raise AssertionError(
                f"1/R² нарушен на r={r} м: D·r²={d*r*r:.6e} vs {ref:.6e}")
        if r in (0.5, 1.0, 2.0):
            parts.append(f"r={r:g} м: {d*3600*1000:.4g} мЗв/ч")
    # Линейность по активности и сверка с постоянной Co-60 (~0.3057)
    d2 = P.point_dose_rate(ref_iso, 2e9, 1.0)["dose_rate_gy_s"]
    if abs(d2 / ref - 2.0) > 1e-9:
        raise AssertionError("мощность дозы нелинейна по активности")
    gamma = P.gamma_kerma_constant(ref_iso)["msv_m2_gbq_h"]
    if abs(gamma - 0.3057) / 0.3057 > 0.02:
        raise AssertionError(f"Γ(Co-60)={gamma:.5f} мЗв·м²/(ч·ГБк), ожидается ~0.3057")
    return (f"1/R² (1 ГБк Co-60): " + ", ".join(parts) +
            f"; Γ={gamma:.5f} мЗв·м²/(ч·ГБк); макс. откл. {max_dev:.1e}%")


def _check_bench_convergence_sqrt_n():
    """Статистическая погрешность МК убывает как 1/sqrt(N)."""
    import physics as _P
    mat = _P.make_gamma_mat("water")
    spec = _P.ISOTOPES["Cs-137"]["lines"]
    layers = [(mat, 2.0)]

    def mean_rel(n_hist):
        vals = []
        for seed in range(100, 105):
            r = _P.gamma_mc(mat=mat, R=2.0, spec_lines=spec, n_hist=n_hist,
                            seed=seed, geom="slab", layers=layers, n_tracks=1)
            vals.append(float(r["rel"]))
        return float(np.mean(vals))

    rel_small = mean_rel(1000)
    rel_large = mean_rel(4000)
    ratio = rel_small / rel_large if rel_large > 0 else 0.0
    if not (1.5 <= ratio <= 2.5):
        raise AssertionError(
            f"σ(1000)/σ(4000)={ratio:.2f}, ожидается ~2.0 (1/sqrt(N))")
    return (f"σ_отн(1000)={rel_small*100:.2f}%, σ_отн(4000)={rel_large*100:.2f}%, "
            f"отношение {ratio:.2f} (теория 2.00)")


def _check_bench_seed_invariance():
    """Независимые seed дают результат в пределах статистической погрешности."""
    mat = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    n = 4000
    r1 = P.gamma_mc(mat=mat, R=2.0, spec_lines=spec, n_hist=n, seed=42,
                    geom="slab", layers=[(mat, 2.0)], n_tracks=1)
    r2 = P.gamma_mc(mat=mat, R=2.0, spec_lines=spec, n_hist=n, seed=137,
                    geom="slab", layers=[(mat, 2.0)], n_tracks=1)
    d1, d2 = r1["dose_avg"], r2["dose_avg"]
    sigma = math.sqrt((r1["rel"] * d1) ** 2 + (r2["rel"] * d2) ** 2)
    mean = 0.5 * (d1 + d2)
    z = abs(d1 - d2) / sigma if sigma > 0 else 0.0
    rel_diff = abs(d1 - d2) / mean * 100.0 if mean > 0 else 0.0
    if z > 3.5:
        raise AssertionError(
            f"seed 42 vs 137: Δ={rel_diff:.2f}% при {z:.2f}σ (> 3.5σ)")
    return (f"N={n}, seed 42/137: Δ={rel_diff:.2f}%, z={z:.2f}σ "
            f"(порог 3.5σ); σ1={r1['rel']*100:.2f}%, σ2={r2['rel']*100:.2f}%")


def _check_bench_xcom_all_materials():
    """Все 127 материалов × 26 энергий: интерполяция GammaMaterial против XCOM."""
    mats = P.GAMMA_MATS
    max_err = 0.0
    worst = ""
    n_points = 0
    for name, table in mats.items():
        gm = P.make_gamma_mat(name)
        E = table["E"]
        mu = table["mu"]
        for E_i, mu_i in zip(E, mu):
            val = gm.mu_rho(float(E_i))
            err = abs(val - mu_i) / mu_i * 100.0
            n_points += 1
            if err > max_err:
                max_err = err
                worst = f"{name}@{E_i} МэВ"
    if n_points < 3000:
        raise AssertionError(f"Слишком мало точек: {n_points}")
    if max_err >= 0.5:
        raise AssertionError(
            f"Интерполяция μ для {worst}: расхождение {max_err:.3f}% ≥ 0.5%")
    try:
        P.make_gamma_mat.cache_clear()
    except Exception:
        pass
    return (f"{len(mats)} материалов, {n_points} точек XCOM; "
            f"макс. расхождение интерполяции {max_err:.4f}% ({worst})")


def _check_bench_kerma_constants():
    """Дозовые постоянные изотопов (NIST XCOM μ_en/ρ воздуха, ICRP-107)."""
    refs = {
        "Co-60": 0.30573, "Cs-137": 0.07569, "Ir-192": 0.07184,
        "Am-241": 0.00302, "Na-22": 0.28020, "Mn-54": 0.10974,
        "I-131": 0.03987, "Ra-226": 0.00081, "Eu-152": 0.05096,
        "Co-57": 0.02281, "Ba-133": 0.03259,
    }
    max_err = 0.0
    worst = ""
    for iso, ref in refs.items():
        val = P.gamma_kerma_constant(iso)["msv_m2_gbq_h"]
        err = abs(val - ref) / ref * 100.0
        if err > max_err:
            max_err = err
            worst = iso
        if err >= 2.0:
            raise AssertionError(
                f"{iso}: Γ={val:.5f}, эталон {ref:.5f} мЗв·м²/(ч·ГБк), "
                f"расхождение {err:.2f}%")
    co = P.gamma_kerma_constant("Co-60")["msv_m2_gbq_h"]
    cs = P.gamma_kerma_constant("Cs-137")["msv_m2_gbq_h"]
    return (f"{len(refs)} изотопов; Co-60={co:.5f}, Cs-137={cs:.5f} "
            f"мЗв·м²/(ч·ГБк); макс. откл. {max_err:.3f}% ({worst})")


def _check_bench_star_ranges():
    """CSDA-пробеги в воде против NIST PSTAR (p) и ESTAR (e⁻)."""
    mat = P.CP_MAT["вода"]
    p_ref = {10: 0.1230, 50: 2.227, 100: 7.718, 200: 25.96, 500: 117.0}
    e_ref = {0.5: 0.1766, 1.0: 0.4367, 2.0: 0.9785, 5.0: 2.550, 10.0: 4.975}
    max_err = 0.0
    worst = ""
    parts = []
    for E, ref in p_ref.items():
        val = P.csda("протон", float(E), mat)[0]
        err = abs(val - ref) / ref * 100.0
        if err > max_err:
            max_err = err
            worst = f"p {E} МэВ"
        if err >= 3.0:
            raise AssertionError(
                f"PSTAR p {E} МэВ: R={val:.4f} vs {ref:.4f} г/см² ({err:.2f}%)")
        if E in (10, 100, 500):
            parts.append(f"p {E} МэВ: {val:.4f} vs {ref:.4g} ({err:.2f}%)")
    for E, ref in e_ref.items():
        val = P.csda("электрон", float(E), mat)[0]
        err = abs(val - ref) / ref * 100.0
        if err > max_err:
            max_err = err
            worst = f"e {E} МэВ"
        if err >= 5.0:
            raise AssertionError(
                f"ESTAR e {E} МэВ: R={val:.4f} vs {ref:.4f} г/см² ({err:.2f}%)")
        if E in (1.0, 10.0):
            parts.append(f"e {E:g} МэВ: {val:.4f} vs {ref:.4g} ({err:.2f}%)")
    return (f"{len(p_ref)+len(e_ref)} точек PSTAR/ESTAR; " + "; ".join(parts) +
            f"; макс. {max_err:.2f}% ({worst})")


def _check_bench_energy_geometries():
    """Баланс энергии МК во всех 4 геометриях: сфера, слой, слои, цилиндр."""
    spec = P.ISOTOPES["Cs-137"]["lines"]
    mean_E0 = sum(e * w for e, w in spec) / sum(w for _, w in spec)
    water = P.make_gamma_mat("water")
    lead = P.make_gamma_mat("lead")
    cases = {
        "sphere": dict(mat=water, R=5.0, geom="sphere"),
        "slab": dict(mat=lead, R=4.0, geom="slab",
                     layers=[(lead, 1.0), (water, 3.0)]),
        "shells": dict(mat=lead, R=5.0, geom="shells",
                       layers=[(lead, 0.5), (water, 4.5)]),
        "cylinder": dict(mat=water, R=4.0, height=8.0, geom="cylinder"),
    }
    details = []
    max_rel = 0.0
    for name, kw in cases.items():
        n = 1000
        r = P.gamma_mc(spec_lines=spec, n_hist=n, seed=11,
                       n_tracks=10, **kw)
        e_dep = r["mean"] * n
        e_leak = float(np.sum(r["leak"]))
        expected = mean_E0 * n
        rel = abs(e_dep + e_leak - expected) / expected
        max_rel = max(max_rel, rel)
        if rel > 1e-5:
            raise AssertionError(
                f"{name}: E_dep+E_leak={e_dep+e_leak:.6g} vs {expected:.6g} "
                f"(Δ={rel:.2e})")
        details.append(f"{name} Δ={rel:.1e}")
    return "4 геометрии, макс. Δ=" + f"{max_rel:.2e}; " + ", ".join(details)


def _check_bench_source_capsule_offset():
    """Капсульный источник со смещением: геометрия сэмплирования старта."""
    mat = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    off = (1.0, 0.5, 0.0)
    r = P.gamma_mc(mat=mat, R=10.0, spec_lines=spec, n_hist=2000, seed=3,
                   geom="sphere", source_radius=1.0, source_length=4.0,
                   source_shape="capsule", source_offset=off, n_tracks=100)
    if r["source_shape"] != "capsule" or abs(r["source_length"] - 4.0) > 1e-9:
        raise AssertionError("параметры капсульного источника не сохранены")
    starts = []
    for i in range(r["tracks"].shape[0]):
        if int(r["track_lengths"][i]) < 1:
            continue
        starts.append(r["tracks"][i, 0])
    if len(starts) < 10:
        raise AssertionError(f"слишком мало треков: {len(starts)}")
    starts = np.asarray(starts, dtype=float)
    dx = starts[:, 0] - off[0]
    dy = starts[:, 1] - off[1]
    dz = starts[:, 2] - off[2]
    lateral = np.sqrt(dx * dx + dy * dy)
    if lateral.max() > 1.0 + 1e-6:
        raise AssertionError(f"старт вне радиуса капсулы: r_max={lateral.max():.3f}")
    if np.abs(dz).max() > 2.0 + 1.0 + 1e-6:
        raise AssertionError(f"старт вне длины капсулы: |z|max={np.abs(dz).max():.3f}")
    centroid = starts.mean(axis=0)
    shift = np.linalg.norm(centroid - np.array(off))
    if shift > 0.6:
        raise AssertionError(f"центроид старта {centroid} далёк от смещения {off}")
    return (f"{len(starts)} треков, центроид=({centroid[0]:.2f},{centroid[1]:.2f},"
            f"{centroid[2]:.2f}) vs offset {off}; r_max={lateral.max():.2f} см, "
            f"|z|max={np.abs(dz).max():.2f} см")


def _check_bench_autostop_convergence():
    """Автостоп по сходимости: батчи SeedSequence, остановка при rel ≤ tol."""
    mat = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    r = P.gamma_mc(mat=mat, R=2.0, spec_lines=spec, n_hist=20000, seed=5,
                   geom="slab", layers=[(mat, 2.0)], conv_tol=0.05,
                   batch_hist=1000, min_batches=3, max_batches=10, n_tracks=1)
    conv = r.get("convergence") or []
    if not r.get("converged"):
        raise AssertionError("автостоп не сработал при tol=0.05")
    if r.get("n_batches") != len(conv) or len(conv) < 3:
        raise AssertionError(f"некорректная история батчей: {len(conv)}")
    rels = [h["rel"] for h in conv]
    if rels[-1] > 0.05 + 1e-9 or rels[0] < rels[-1]:
        raise AssertionError(f"погрешность не убывает: {rels}")
    if any(h["n"] != 1000 * (i + 1) for i, h in enumerate(conv)):
        raise AssertionError("накопленное N в истории батчей неверно")
    r2 = P.gamma_mc(mat=mat, R=2.0, spec_lines=spec, n_hist=20000, seed=5,
                    geom="slab", layers=[(mat, 2.0)], conv_tol=0.05,
                    batch_hist=1000, min_batches=3, max_batches=10, n_tracks=1)
    if r["dose_avg"] != r2["dose_avg"]:
        raise AssertionError("автостоп недетерминирован для одного seed")
    return (f"tol=0.05: батчей {len(conv)}, N={conv[-1]['n']}, "
            f"rel: {rels[0]:.3f}→{rels[-1]:.3f}, детерминизм OK")


def _check_bench_beer_multi():
    """Закон Бугера в Pb, Fe, Al, воде на разных энергиях."""
    cases = [
        ("lead", 1.0, 0.6617, P.ISOTOPES["Cs-137"]["lines"]),
        ("iron", 3.0, 0.6617, P.ISOTOPES["Cs-137"]["lines"]),
        ("aluminum", 5.0, 1.25, [[1.25, 1.0]]),
        ("water", 10.0, 1.25, [[1.25, 1.0]]),
    ]
    max_err = 0.0
    parts = []
    for name, thick, E, spec in cases:
        mat = P.make_gamma_mat(name)
        r = P.gamma_mc(mat=mat, R=thick, spec_lines=spec, n_hist=20000,
                       seed=21, geom="slab", layers=[(mat, thick)], n_tracks=1)
        sim = r["nlk_uncoll"] / r["n"]
        th = math.exp(-mat.macro(E) * thick)
        rel = abs(sim - th) / th * 100.0
        max_err = max(max_err, rel)
        if rel >= 3.0:
            raise AssertionError(
                f"{name} {thick} см @ {E} МэВ: МК={sim:.4f}, теория={th:.4f}, "
                f"откл. {rel:.2f}%")
        parts.append(f"{name}: {sim:.3f}/{th:.3f} ({rel:.1f}%)")
    return f"4 материала/энергии; " + ", ".join(parts) + f"; макс. {max_err:.2f}%"


def _check_openmc_optional():
    """Опциональный smoke-тест OpenMC (Docker/WSL); иначе skip, не ошибка."""
    import shutil
    import subprocess
    docker = shutil.which("docker")
    if docker:
        try:
            probe = subprocess.run(
                [docker, "image", "inspect", "openmc/openmc:latest"],
                capture_output=True, text=True, timeout=15)
        except Exception as exc:
            raise CheckSkipped(f"Docker найден, но проверка образа не удалась: {exc}")
        if probe.returncode != 0:
            raise CheckSkipped("Docker установлен, образ openmc/openmc не загружен")
        try:
            smoke = subprocess.run(
                [docker, "run", "--rm", "openmc/openmc:latest",
                 "python", "-c", "import openmc; print(openmc.__version__)"],
                capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise CheckSkipped("OpenMC smoke-тест в Docker превысил 120 с")
        except Exception as exc:
            raise CheckSkipped(f"OpenMC smoke-тест в Docker не запустился: {exc}")
        if smoke.returncode != 0:
            raise AssertionError(
                "OpenMC smoke-тест в Docker завершился ошибкой: " +
                (smoke.stderr or smoke.stdout)[-300:])
        return f"Docker OpenMC smoke OK: {smoke.stdout.strip()[-80:]}"
    wsl = shutil.which("wsl")
    if wsl:
        try:
            probe = subprocess.run(
                [wsl, "-e", "sh", "-lc",
                 "command -v openmc >/dev/null 2>&1 && openmc --version || true"],
                capture_output=True, text=True, timeout=20)
        except Exception as exc:
            raise CheckSkipped(f"WSL найден, но проверка OpenMC не удалась: {exc}")
        out = (probe.stdout or "").strip()
        if out:
            return f"WSL OpenMC: {out[-100:]}"
        raise CheckSkipped("WSL доступен, OpenMC внутри WSL не установлен")
    raise CheckSkipped("OpenMC smoke-тест недоступен: нет Docker/WSL с OpenMC")


CHECKS = [
    {"id": "deps", "group": "system", "title": "Зависимости Python",
     "desc": "numpy, scipy, matplotlib, numba, xraylib, pyvista, reportlab, psutil, PySide6",
     "func": _check_dependencies},
    {"id": "data_files", "group": "system", "title": "Файлы данных",
     "desc": "materials.json, isotopes.json, кэш NIST XCOM (45 элементов × 26 энергий)",
     "func": _check_data_files},
    {"id": "materials", "group": "data", "title": "Целостность материалов",
     "desc": "μ > 0, нет NaN, парциальные составляющие сходятся с полным μ",
     "func": _check_materials_integrity},
    {"id": "isotopes", "group": "data", "title": "База изотопов",
     "desc": "Гамма-линии и периоды полураспада",
     "func": _check_isotopes_integrity},
    {"id": "cp_mat", "group": "data", "title": "Материалы заряженных частиц",
     "desc": "Z, A, ρ, I и Z/A для формулы Бете-Блоха",
     "func": _check_cp_mat_integrity},
    {"id": "nist_xcom", "group": "nist", "title": "NIST XCOM (гамма)",
     "desc": "36 эталонных точек: Pb, H₂O, Fe, Al; допуск 1%",
     "func": _check_nist_xcom},
    {"id": "nist_pstar", "group": "nist", "title": "NIST PSTAR (протоны)",
     "desc": "Тормозная способность протонов в воде, допуск 1%",
     "func": _check_nist_pstar},
    {"id": "nist_estar", "group": "nist", "title": "NIST ESTAR (электроны)",
     "desc": "Полная тормозная способность электронов в воде, допуск 5%",
     "func": _check_nist_estar},
    {"id": "gamma_load", "group": "gamma", "title": "Загрузка GammaMaterial",
     "desc": "Все материалы строят интерполяционные таблицы без ошибок",
     "func": _check_gamma_materials_load},
    {"id": "gamma_beer", "group": "gamma", "title": "Закон Бугера",
     "desc": "Пропускание МК сравнивается с exp(-μR) для плоского слоя",
     "func": _check_gamma_beer_lambert},
    {"id": "gamma_sphere", "group": "gamma", "title": "Гамма-МК: сфера",
     "desc": "Pb 5 см, Cs-137, 2000 историй",
     "func": _check_gamma_sphere},
    {"id": "gamma_slab", "group": "gamma", "title": "Гамма-МК: 3 слоя",
     "desc": "Pb + полиэтилен + бетон, Co-60",
     "func": _check_gamma_slab_layers},
    {"id": "gamma_energy", "group": "gamma", "title": "Баланс энергии",
     "desc": "Поглощённая энергия + утечка = энергии источника",
     "func": _check_gamma_energy_conservation},
    {"id": "gamma_tracks", "group": "gamma", "title": "Данные 3D-треков",
     "desc": "Треки, энергии, типы взаимодействий, разброс старта",
     "func": _check_gamma_tracks_3d},
    {"id": "gamma_abs_dose", "group": "gamma", "title": "Абсолютная доза",
     "desc": "Линейность по активности и распад изотопа",
     "func": _check_gamma_absolute_dose},
    {"id": "charged_stop", "group": "charged", "title": "Тормозная способность",
     "desc": "Бете-Блох для p/α/d и Berger-Seltzer для e⁻",
     "func": _check_charged_stopping},
    {"id": "charged_csda", "group": "charged", "title": "CSDA-пробеги",
     "desc": "Протоны, альфа, дейтроны, электроны; сверка R_e(1 МэВ) с NIST",
     "func": _check_charged_csda},
    {"id": "charged_range", "group": "charged", "title": "Кривая пробег-энергия",
     "desc": "Монотонность R(E) для протонов в воде",
     "func": _check_charged_range_curve},
    {"id": "charged_straggling", "group": "charged", "title": "Страгглинг",
     "desc": "Дисперсия пробега по Бору, рост с энергией",
     "func": _check_charged_straggling},
    {"id": "charged_lateral", "group": "charged", "title": "Латеральное рассеяние 2D",
     "desc": "Сетка 79×79, заполненная карта пучка",
     "func": _check_charged_lateral},
    {"id": "bench_inverse_square", "group": "bench",
     "title": "Закон обратных квадратов 1/R²",
     "desc": "Мощность дозы точечного источника Co-60 на 0.25–10 м, Γ по NIST",
     "func": _check_bench_inverse_square},
    {"id": "bench_sqrt_n", "group": "bench",
     "title": "Сходимость 1/√N",
     "desc": "Отношение σ(1000)/σ(4000) в МК ≈ 2.00 (статистика 5 seed)",
     "func": _check_bench_convergence_sqrt_n},
    {"id": "bench_seed_invariance", "group": "bench",
     "title": "Инвариантность к seed",
     "desc": "Два независимых потока N=4000 согласуются в пределах 3.5σ",
     "func": _check_bench_seed_invariance},
    {"id": "bench_xcom_materials", "group": "bench",
     "title": "XCOM: 127 материалов × 26 энергий",
     "desc": "Интерполяция μ GammaMaterial по всем узлам NIST XCOM, допуск 0.5%",
     "func": _check_bench_xcom_all_materials},
    {"id": "bench_kerma_constants", "group": "bench",
     "title": "Дозовые постоянные (ICRP-107)",
     "desc": "Γ 11 изотопов по NIST XCOM μ_en/ρ воздуха, допуск 2%",
     "func": _check_bench_kerma_constants},
    {"id": "bench_star_ranges", "group": "bench",
     "title": "Пробеги PSTAR / ESTAR",
     "desc": "CSDA-пробеги протонов и электронов в воде против NIST",
     "func": _check_bench_star_ranges},
    {"id": "bench_energy_geometries", "group": "bench",
     "title": "Баланс энергии: 4 геометрии",
     "desc": "Сфера, плоский слой, сферические слои, цилиндр",
     "func": _check_bench_energy_geometries},
    {"id": "bench_capsule_offset", "group": "bench",
     "title": "Капсульный источник со смещением",
     "desc": "Сэмплирование старта капсулы: радиус, длина, центроид",
     "func": _check_bench_source_capsule_offset},
    {"id": "bench_autostop", "group": "bench",
     "title": "Автостоп по сходимости",
     "desc": "Батчи SeedSequence, остановка при σ_отн ≤ 0.05, детерминизм",
     "func": _check_bench_autostop_convergence},
    {"id": "bench_beer_multi", "group": "bench",
     "title": "Закон Бугера: Pb, Fe, Al, H₂O",
     "desc": "Пропускание МК против exp(-μx), допуск 3%",
     "func": _check_bench_beer_multi},
    {"id": "openmc_optional", "group": "neutron",
     "title": "OpenMC smoke (опционально)",
     "desc": "Docker/WSL smoke-тест OpenMC; при отсутствии — пропуск, не ошибка",
     "func": _check_openmc_optional},
    {"id": "neutron_script", "group": "neutron", "title": "Синтаксис NEUTRON_SCRIPT",
     "desc": "Компиляция скрипта OpenMC и наличие всех материалов",
     "func": _check_neutron_script_syntax},
]

CHECKS_BY_ID = {c["id"]: c for c in CHECKS}


def run_one(check):
    """Выполняет одну проверку и возвращает структурированный результат."""
    t0 = time.perf_counter()
    res = {
        "id": check["id"],
        "group": check["group"],
        "title": check["title"],
        "desc": check.get("desc", ""),
        "status": "pass",
        "detail": "",
        "elapsed": 0.0,
        "traceback": "",
    }
    try:
        res["detail"] = str(check["func"]())
    except CheckSkipped as exc:
        res["status"] = "skip"
        res["detail"] = str(exc)
    except Exception as exc:
        res["status"] = "fail"
        res["detail"] = f"{type(exc).__name__}: {exc}"
        res["traceback"] = traceback.format_exc()
    res["elapsed"] = time.perf_counter() - t0
    return res


def run_all(on_result=None, should_stop=None):
    """Выполняет все проверки последовательно.

    on_result(result_dict) вызывается после каждой проверки.
    should_stop() позволяет прервать выполнение.
    """
    results = []
    for check in CHECKS:
        if should_stop and should_stop():
            break
        res = run_one(check)
        results.append(res)
        if on_result:
            on_result(res)
    return results


def summary(results):
    total = len(results)
    passed = sum(1 for r in results if r["status"] == "pass")
    failed = sum(1 for r in results if r["status"] == "fail")
    skipped = sum(1 for r in results if r["status"] == "skip")
    elapsed = sum(r["elapsed"] for r in results)
    return {"total": total, "passed": passed, "failed": failed,
            "skipped": skipped, "elapsed": elapsed,
            "ok": failed == 0 and total > 0}


def format_report(results):
    """Текстовый отчёт для экспорта и логов."""
    lines = ["PROMETHEUS CORE — ОТЧЁТ ЦЕНТРА ВЕРИФИКАЦИИ", "=" * 64]
    marks = {"pass": "PASS", "fail": "FAIL", "skip": "SKIP"}
    for gid, gtitle, _icon in GROUPS:
        group_results = [r for r in results if r["group"] == gid]
        if not group_results:
            continue
        lines.append(f"\n[{gtitle}]")
        for r in group_results:
            mark = marks.get(r["status"], "FAIL")
            lines.append(f"  [{mark}] {r['title']} ({r['elapsed']:.2f} с)")
            lines.append(f"         {r['detail']}")
    s = summary(results)
    lines.append("\n" + "=" * 64)
    lines.append(f"ИТОГО: {s['passed']}/{s['total']} пройдено, "
                 f"ошибок: {s['failed']}, пропущено: {s['skipped']}, "
                 f"время: {s['elapsed']:.2f} с")
    lines.append("СТАТУС: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ" if s["ok"]
                 else "СТАТУС: ОБНАРУЖЕНЫ ОШИБКИ")
    return "\n".join(lines)


def main():
    def _line(r):
        mark = {"pass": "OK", "skip": "SKIP"}.get(r["status"], "FAIL")
        return f"[{mark}] {r['title']}: {r['detail']} ({r['elapsed']:.2f}s)"

    results = run_all(on_result=lambda r: print(_line(r)))
    print()
    print(format_report(results))
    return 0 if summary(results)["ok"] else 1


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
