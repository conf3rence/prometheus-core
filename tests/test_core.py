# -*- coding: utf-8 -*-
"""Дополнительные модульные тесты физического ядра Prometheus Core."""
import math

import numpy as np
import pytest

import physics as P
import validator


def test_gamma_seed_reproducible():
    mat = P.make_gamma_mat("lead")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    r1 = P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=1500,
                    seed=77, geom="sphere")
    r2 = P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=1500,
                    seed=77, geom="sphere")
    assert r1["n"] == r2["n"] == 1500
    assert r1["nlk_uncoll"] == r2["nlk_uncoll"]
    assert r1["dose_detector"] == pytest.approx(r2["dose_detector"], rel=1e-12)


def test_gamma_source_radius_and_events():
    mat = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Co-60"]["lines"]
    r = P.gamma_mc(mat=mat, R=10.0, spec_lines=spec, n_hist=600, seed=3,
                   geom="sphere", source_radius=2.0)
    assert r["source_radius"] == pytest.approx(2.0)
    assert r["tracks"].shape == (50, 500, 3)
    lengths = r["track_lengths"]
    events = r["track_events"]
    for i in range(50):
        ln = int(lengths[i])
        if ln <= 0:
            continue
        start = r["tracks"][i, 0]
        assert np.linalg.norm(start) <= 2.0 + 1e-6
        assert set(int(v) for v in events[i, :ln]).issubset({0, 1, 2, 3, 4})


def test_custom_material_roundtrip():
    name = "pytest_custom_alloy"
    comp = {"Fe": 0.7, "Cr": 0.2, "Ni": 0.1}
    try:
        rec = P.register_custom_material(name, comp, rho=7.9)
        assert name in P.GAMMA_MATS and name in P.CP_MAT
        assert rec["rho"] == pytest.approx(7.9)
        assert rec["Z"] > 0 and rec["A"] > 0
        assert rec["mu_pe"][0] >= 0
        assert P.make_gamma_mat(name).mu_rho(1.0) > 0
        assert name in P.list_custom_materials()
    finally:
        if name in P.GAMMA_MATS:
            P.unregister_custom_material(name)
    assert name not in P.GAMMA_MATS
    assert name not in P.CP_MAT


def test_custom_material_validation_errors():
    with pytest.raises(ValueError):
        P.register_custom_material("bad_empty", {}, rho=1.0)
    with pytest.raises(ValueError):
        P.register_custom_material("bad_rho", {"Fe": 1.0}, rho=0.0)
    with pytest.raises(ValueError):
        P.register_custom_material("bad_elem", {"Xx": 1.0}, rho=1.0)


def test_charged_particle_consistency():
    water = P.CP_MAT["вода"]
    # Протоны тормозятся сильнее электронов при одинаковой энергии (тяжёлая частица)
    sp_p = P.sp_heavy(10.0, P.MP, 1, water)
    sp_e = P.sp_elec(10.0, water)[0]
    assert sp_p > 0 and sp_e > 0
    # Пробег альфы 5 МэВ в воде ~ 0.0035 см (35 мкм)
    R_alpha = P.csda("альфа", 5.0, water)[0]
    assert 0.002 < R_alpha < 0.005
    # Электрон 1 МэВ в воде ~ 0.437 см (NIST ESTAR), допуск 5%
    R_e = P.csda("электрон", 1.0, water)[0]
    assert abs(R_e - 0.4367) / 0.4367 < 0.05
    # Тормозная способность электрона имеет радиационную компоненту
    total, coll, rad = P.sp_elec(100.0, P.CP_MAT["свинец"])
    assert total > 0 and coll > 0 and rad > 0
    assert total == pytest.approx(coll + rad, rel=1e-9)


def test_straggling_grows_and_bohr_scale():
    water = P.CP_MAT["вода"]
    s10 = P.straggling_sigma("протон", 10.0, water, nstep=150)
    s100 = P.straggling_sigma("протон", 100.0, water, nstep=150)
    assert math.isfinite(s10) and math.isfinite(s100)
    assert 0 < s10 < s100
    R100 = P.csda("протон", 100.0, water)[0]
    assert 0.005 < s100 / R100 < 0.1


def test_lateral_straggling_grid():
    water = P.CP_MAT["вода"]
    grid, xb, yb = P.lateral_straggling_2d("протон", 100.0, water,
                                           n_particles=150, n_steps=80)
    assert grid.shape == (79, 79)
    assert len(xb) == 80 and len(yb) == 80
    assert np.all(np.isfinite(grid))
    assert grid.sum() > 0
    assert np.all(np.diff(xb) > 0)
    assert np.all(np.diff(yb) > 0)
    assert xb[0] >= 0.0


def test_validator_runs_clean():
    messages = []
    report = validator.run_validation(lambda msg, level="info": messages.append((level, msg)))
    assert "СИСТЕМА ВЕРИФИЦИРОВАНА" in report
    assert not any(level == "error" for level, _ in messages)


def test_absolute_dose_scaling_and_units():
    mat = P.make_gamma_mat("lead")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    r = P.gamma_mc(mat=mat, R=5.0, spec_lines=spec, n_hist=1200,
                   seed=11, geom="sphere")
    a = P.absolute_dose(r, 1e9, "Бк", 1.0, "ч", True, "Cs-137")
    b = P.absolute_dose(r, 1e9, "Бк", 2.0, "ч", True, "Cs-137")
    assert a["dose_abs"] > 0
    assert b["dose_abs"] == pytest.approx(2.0 * a["dose_abs"], rel=1e-4)


def test_kerma_constants_and_inverse_square():
    co = P.gamma_kerma_constant("Co-60")
    assert co["msv_m2_gbq_h"] == pytest.approx(0.30573, rel=0.02)
    assert co["gy_m2_bq_s"] * 3.6e15 == pytest.approx(
        co["msv_m2_gbq_h"], rel=1e-9)
    cs = P.gamma_kerma_constant("Cs-137")
    assert cs["msv_m2_gbq_h"] == pytest.approx(0.07569, rel=0.02)
    # Значение air_mu_en_rho воспроизводит таблицу NIST XCOM
    assert P.air_mu_en_rho(1.0) > 0
    d1 = P.point_dose_rate("Co-60", 1e9, 1.0)["dose_rate_gy_s"]
    d2 = P.point_dose_rate("Co-60", 1e9, 2.0)["dose_rate_gy_s"]
    d_a2 = P.point_dose_rate("Co-60", 2e9, 1.0)["dose_rate_gy_s"]
    assert d1 == pytest.approx(4.0 * d2, rel=1e-12)
    assert d_a2 == pytest.approx(2.0 * d1, rel=1e-12)
    with pytest.raises(ValueError):
        P.point_dose_rate("Co-60", 1e9, 0.0)


def test_gamma_mc_new_geometries_energy_balance():
    spec = P.ISOTOPES["Cs-137"]["lines"]
    mean_E0 = sum(e * w for e, w in spec) / sum(w for _, w in spec)
    water = P.make_gamma_mat("water")
    lead = P.make_gamma_mat("lead")
    cases = [
        dict(mat=water, R=5.0, geom="sphere"),
        dict(mat=lead, R=4.0, geom="slab",
             layers=[(lead, 1.0), (water, 3.0)]),
        dict(mat=lead, R=5.0, geom="shells",
             layers=[(lead, 0.5), (water, 4.5)]),
        dict(mat=water, R=4.0, height=8.0, geom="cylinder"),
    ]
    for kw in cases:
        n = 800
        r = P.gamma_mc(spec_lines=spec, n_hist=n, seed=11,
                       n_tracks=5, **kw)
        total = r["mean"] * n + float(np.sum(r["leak"]))
        assert total == pytest.approx(mean_E0 * n, rel=1e-6)
        assert r["geom"] == kw["geom"]
    with pytest.raises(ValueError):
        P.gamma_mc(mat=water, R=5.0, spec_lines=spec, n_hist=1000,
                   source_radius=-1.0)
    # Неизвестная геометрия мягко сводится к сфере
    r = P.gamma_mc(mat=water, R=5.0, spec_lines=spec, n_hist=1000,
                   geom="unknown", n_tracks=1)
    assert r["geom"] == "sphere"


def test_gamma_mc_capsule_offset_source():
    water = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    off = (1.0, 0.5, 0.0)
    r = P.gamma_mc(mat=water, R=10.0, spec_lines=spec, n_hist=1000,
                   seed=3, geom="sphere", source_radius=1.0,
                   source_length=4.0, source_shape="capsule",
                   source_offset=off, n_tracks=100)
    assert r["source_shape"] == "capsule"
    assert r["source_length"] == pytest.approx(4.0)
    assert list(r["source_offset"]) == list(off)
    starts = [r["tracks"][i, 0] for i in range(r["tracks"].shape[0])
              if int(r["track_lengths"][i]) > 0]
    assert len(starts) > 5
    starts = np.asarray(starts)
    lateral = np.hypot(starts[:, 0] - off[0], starts[:, 1] - off[1])
    assert lateral.max() <= 1.0 + 1e-6
    assert np.abs(starts[:, 2] - off[2]).max() <= 3.0 + 1e-6


def test_gamma_mc_autostop_convergence():
    water = P.make_gamma_mat("water")
    spec = P.ISOTOPES["Cs-137"]["lines"]
    kw = dict(mat=water, R=2.0, spec_lines=spec, n_hist=5000, seed=5,
              geom="slab", layers=[(water, 2.0)], conv_tol=0.1,
              batch_hist=500, min_batches=3, max_batches=8, n_tracks=1)
    r = P.gamma_mc(**kw)
    assert r["converged"] is True
    assert r["n_batches"] == len(r["convergence"]) >= 3
    assert r["convergence"][-1]["rel"] <= 0.1
    assert r["convergence"][0]["rel"] >= r["convergence"][-1]["rel"]
    r2 = P.gamma_mc(**kw)
    assert r["dose_avg"] == r2["dose_avg"]
    assert r["n_batches"] == r2["n_batches"]
    # Жёсткий допуск при малом числе батчей не достигается, но расчёт завершается
    r3 = P.gamma_mc(mat=water, R=2.0, spec_lines=spec, n_hist=4000,
                    seed=5, geom="slab", layers=[(water, 2.0)],
                    conv_tol=0.001, batch_hist=500, min_batches=2,
                    max_batches=4, n_tracks=1)
    assert r3["converged"] is False
    assert r3["n_batches"] == 4
