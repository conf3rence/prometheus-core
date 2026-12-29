import json
import os
import xraylib

COMPOSITIONS = {
    # Биологические ткани (ICRU)
    "lead": {"Z": 82.0, "A": 207.2, "rho": 11.35},
    "iron": {"Z": 26.0, "A": 55.845, "rho": 7.874},
    "aluminum": {"Z": 13.0, "A": 26.98, "rho": 2.70},
    "water": {"H": 0.1119, "O": 0.8881}, 
    "icru_tissue": {"H": 0.101, "C": 0.111, "N": 0.026, "O": 0.762},
    "muscle_skeletal": {"H": 0.102, "C": 0.143, "N": 0.034, "O": 0.710, "Na": 0.001, "P": 0.002, "S": 0.003, "K": 0.004, "Ca": 0.001},
    "adipose": {"H": 0.120, "C": 0.768, "N": 0.003, "O": 0.109},
    "lung_tissue": {"H": 0.103, "C": 0.105, "N": 0.031, "O": 0.749, "Na": 0.002, "P": 0.002, "S": 0.003, "K": 0.002, "Ca": 0.001},
    "bone_cortical": {"H": 0.034, "C": 0.155, "N": 0.042, "O": 0.435, "Na": 0.001, "Mg": 0.002, "P": 0.103, "S": 0.003, "Ca": 0.225},
    "skin": {"H": 0.100, "C": 0.228, "N": 0.046, "O": 0.619, "Na": 0.001, "P": 0.001, "S": 0.002, "K": 0.001, "Ca": 0.002},
    # Защита и строительство
    "air": {"N": 0.755, "O": 0.232, "Ar": 0.013},
    "concrete": {"H": 0.01, "O": 0.529, "Si": 0.337, "Ca": 0.044, "Al": 0.034, "Fe": 0.014, "Na": 0.016, "Mg": 0.002},
    "concrete_magnetite": {"H": 0.005, "O": 0.250, "Fe": 0.600, "Si": 0.050, "Ca": 0.050, "Al": 0.045},
    "glass": {"O": 0.459, "Na": 0.096, "Mg": 0.005, "Al": 0.022, "Si": 0.336, "K": 0.008, "Ca": 0.074},
    "lead_glass": {"O": 0.112, "Si": 0.256, "Pb": 0.632},
    "soil": {"O": 0.490, "Si": 0.330, "Al": 0.080, "Fe": 0.040, "C": 0.020, "Ca": 0.015, "K": 0.015, "Na": 0.010},
    "seawater": {"H": 0.108, "O": 0.857, "Na": 0.0108, "Cl": 0.0194, "Mg": 0.0013, "S": 0.0009, "Ca": 0.0004, "K": 0.0004},
    # Полимеры
    "polyethylene": {"H": 0.143, "C": 0.857}, 
    "borated_polyethylene": {"H": 0.115, "C": 0.807, "B": 0.078},
    "pmma": {"H": 0.080, "C": 0.600, "O": 0.320}, 
    "paraffin": {"H": 0.148, "C": 0.852},
    "teflon": {"C": 0.240, "F": 0.760},
    # Реакторные материалы
    "zircaloy": {"Zr": 0.982, "Sn": 0.015, "Fe": 0.001, "Cr": 0.001},
    "stainless_steel_304": {"Fe": 0.700, "Cr": 0.190, "Ni": 0.090},
    "stainless_steel_316": {"Fe": 0.680, "Cr": 0.170, "Ni": 0.120, "Mo": 0.025},
    "inconel": {"Ni": 0.580, "Cr": 0.210, "Fe": 0.050, "Nb": 0.050},
    "titanium_alloy": {"Ti": 0.900, "Al": 0.060, "V": 0.040},
    "borated_steel": {"Fe": 0.980, "B": 0.020},
    "ag_in_cd": {"Ag": 0.800, "In": 0.150, "Cd": 0.050},
    "tungsten_alloy": {"W": 0.950, "Ni": 0.030, "Fe": 0.020},
    # Газы и жидкости
    "heavy_water": {"H": 0.111, "O": 0.889},
    "liquid_lead_bismuth": {"Pb": 0.445, "Bi": 0.555},
    "carbon_dioxide": {"C": 0.273, "O": 0.727},
    "methane": {"C": 0.749, "H": 0.251},
    "nai": {"Na": 0.153, "I": 0.847},
    # Полимеры и органические материалы
    "polypropylene": {"C": 0.857, "H": 0.143},
    "polystyrene": {"C": 0.923, "H": 0.077},
    "pvc": {"C": 0.384, "H": 0.048, "Cl": 0.568},
    "nylon": {"C": 0.637, "H": 0.097, "N": 0.124, "O": 0.142},
    "rubber": {"C": 0.882, "H": 0.118},
    "polycarbonate": {"C": 0.756, "H": 0.055, "O": 0.189},
    "kapton": {"C": 0.691, "H": 0.026, "N": 0.073, "O": 0.210},
    "mylar": {"C": 0.625, "H": 0.042, "O": 0.333},
    "epoxy": {"C": 0.750, "H": 0.070, "O": 0.180},
    "silicone": {"C": 0.324, "H": 0.081, "O": 0.216, "Si": 0.378},
    "neoprene": {"C": 0.543, "H": 0.057, "Cl": 0.400},
    "bakelite": {"C": 0.750, "H": 0.060, "O": 0.190},
    "paper": {"C": 0.444, "H": 0.062, "O": 0.494},
    "wood": {"C": 0.500, "H": 0.060, "O": 0.440},
    # Строительные и природные материалы
    "ice": {"H": 0.112, "O": 0.888},
    "snow": {"H": 0.112, "O": 0.888},
    "brick": {"O": 0.500, "Si": 0.300, "Al": 0.100, "Fe": 0.050, "Ca": 0.050},
    "granite": {"O": 0.480, "Si": 0.340, "Al": 0.080, "K": 0.040, "Na": 0.030, "Fe": 0.030},
    "limestone": {"Ca": 0.400, "C": 0.120, "O": 0.480},
    "asphalt": {"C": 0.850, "H": 0.100, "S": 0.050},
    "borosilicate_glass": {"Si": 0.380, "O": 0.530, "B": 0.040, "Na": 0.030, "Al": 0.010, "K": 0.010},
    # Керамика, оксиды, карбиды, соли
    "sapphire": {"Al": 0.529, "O": 0.471},
    "quartz": {"Si": 0.467, "O": 0.533},
    "lithium_fluoride": {"Li": 0.268, "F": 0.732},
    "lithium_hydride": {"Li": 0.874, "H": 0.126},
    "beryllium_oxide": {"Be": 0.360, "O": 0.640},
    "boron_carbide": {"B": 0.783, "C": 0.217},
    "silicon_carbide": {"Si": 0.700, "C": 0.300},
    "titanium_hydride": {"Ti": 0.960, "H": 0.040},
    "zirconium_hydride": {"Zr": 0.978, "H": 0.022},
    "lead_oxide": {"Pb": 0.928, "O": 0.072},
    "bismuth_oxide": {"Bi": 0.897, "O": 0.103},
    "uo2": {"U": 0.881, "O": 0.119},
    "wc": {"W": 0.939, "C": 0.061},
    "thorium_oxide": {"Th": 0.878, "O": 0.122},
    "potassium_iodide": {"K": 0.236, "I": 0.764},
    "calcium_fluoride": {"Ca": 0.513, "F": 0.487},
    "magnesium_oxide": {"Mg": 0.603, "O": 0.397},
    "aluminum_nitride": {"Al": 0.660, "N": 0.340},
    "sodium_chloride": {"Na": 0.393, "Cl": 0.607},
    # Сплавы
    "brass": {"Cu": 0.650, "Zn": 0.350},
    "bronze": {"Cu": 0.880, "Sn": 0.120},
    "nichrome": {"Ni": 0.800, "Cr": 0.200},
    "kovar": {"Fe": 0.540, "Ni": 0.290, "Co": 0.170},
    "solder": {"Sn": 0.630, "Pb": 0.370},
    "steel_321": {"Fe": 0.700, "Cr": 0.180, "Ni": 0.100, "Ti": 0.020},
    "steel_430": {"Fe": 0.820, "Cr": 0.180},
    "hastelloy": {"Ni": 0.570, "Cr": 0.160, "Mo": 0.160, "Fe": 0.060, "W": 0.040, "Co": 0.010},
    "monel": {"Ni": 0.670, "Cu": 0.300, "Fe": 0.030},
    "ferrite": {"Fe": 0.724, "O": 0.276},
    "hematite": {"Fe": 0.699, "O": 0.301},
    # Биологические материалы (ICRU)
    "blood": {"H": 0.102, "C": 0.110, "N": 0.033, "O": 0.745, "Na": 0.001,
              "P": 0.001, "S": 0.002, "Cl": 0.003, "K": 0.002, "Ca": 0.001},
    "brain": {"H": 0.107, "C": 0.145, "N": 0.022, "O": 0.712, "Na": 0.002,
              "P": 0.002, "S": 0.002, "Cl": 0.003, "K": 0.004, "Ca": 0.001},
    "liver": {"H": 0.102, "C": 0.139, "N": 0.030, "O": 0.716, "Na": 0.002,
              "P": 0.003, "S": 0.003, "Cl": 0.002, "K": 0.003},
}

ELEMENTS = {
    "lithium": "Li", "beryllium": "Be", "boron": "B", "carbon": "C", "nitrogen": "N", "oxygen": "O",
    "sodium": "Na", "magnesium": "Mg", "aluminum": "Al", "silicon": "Si", "phosphorus": "P", "sulfur": "S",
    "potassium": "K", "calcium": "Ca", "titanium": "Ti", "chromium": "Cr", "manganese": "Mn", "iron": "Fe",
    "cobalt": "Co", "nickel": "Ni", "copper": "Cu", "zinc": "Zn", "gallium": "Ga", "germanium": "Ge",
    "silver": "Ag", "cadmium": "Cd", "indium": "In", "tin": "Sn", "antimony": "Sb", "tungsten": "W",
    "gold": "Au", "mercury": "Hg", "lead": "Pb", "bismuth": "Bi", "thorium": "Th", "uranium": "U",
    "graphite": "C", "steel": "Fe",
    "molybdenum": "Mo", "niobium": "Nb", "vanadium": "V",
    "antimony": "Sb", "indium": "In", "gallium": "Ga", "germanium": "Ge"
}

DENSITIES = {
    "lead": 11.35, "iron": 7.874, "aluminum": 2.70, "copper": 8.96,
    "tungsten": 19.3, "uranium": 18.95, "gold": 19.32, "silver": 10.49,
    "bismuth": 9.78, "cadmium": 8.65, "gadolinium": 7.9, "hafnium": 13.3,
    "graphite": 1.7, "lithium": 0.534, "beryllium": 1.85, "boron": 2.34,
    "nitrogen": 0.00125, "oxygen": 0.00143, "sodium": 0.968,
    "magnesium": 1.738, "silicon": 2.33, "phosphorus": 1.82, "sulfur": 2.07,
    "potassium": 0.862, "calcium": 1.55, "titanium": 4.54, "chromium": 7.19,
    "manganese": 7.47, "cobalt": 8.9, "nickel": 8.9, "zinc": 7.14,
    "gallium": 5.91, "germanium": 5.32, "tin": 7.31, "antimony": 6.68,
    "mercury": 13.53, "thorium": 11.72, "steel": 7.87,
    "water": 1.0, "air": 0.001205, "icru_tissue": 1.0,
    "muscle_skeletal": 1.04, "adipose": 0.95, "lung_tissue": 0.26,
    "bone_cortical": 1.92, "skin": 1.09, "concrete": 2.3,
    "concrete_magnetite": 4.0, "glass": 2.5, "lead_glass": 4.5,
    "soil": 1.5, "seawater": 1.025, "polyethylene": 0.94,
    "borated_polyethylene": 1.0, "pmma": 1.19, "paraffin": 0.9,
    "teflon": 2.2, "zircaloy": 6.56, "stainless_steel_304": 8.0,
    "stainless_steel_316": 8.0, "inconel": 8.4, "titanium_alloy": 4.43,
    "borated_steel": 7.8, "ag_in_cd": 10.17, "tungsten_alloy": 17.0,
    "heavy_water": 1.11, "liquid_lead_bismuth": 10.5,
    "carbon_dioxide": 0.00198, "methane": 0.0007, "nai": 3.67,
    "liquid_sodium": 0.93, "liquid_lead": 10.6, "helium": 0.000178,
    "molybdenum": 10.28, "niobium": 8.57, "vanadium": 6.11,
    "indium": 7.31, "zirconium": 6.52,
    # Полимеры и органика
    "polypropylene": 0.90, "polystyrene": 1.05, "pvc": 1.40,
    "nylon": 1.14, "rubber": 1.10, "polycarbonate": 1.20,
    "kapton": 1.42, "mylar": 1.40, "epoxy": 1.20, "silicone": 0.97,
    "neoprene": 1.23, "bakelite": 1.40, "paper": 0.80, "wood": 0.60,
    # Строительные и природные
    "ice": 0.917, "snow": 0.30, "brick": 1.80, "granite": 2.70,
    "limestone": 2.71, "asphalt": 2.30, "borosilicate_glass": 2.23,
    # Керамика, оксиды, карбиды, соли
    "sapphire": 3.95, "quartz": 2.20, "lithium_fluoride": 2.64,
    "lithium_hydride": 0.78, "beryllium_oxide": 3.01, "boron_carbide": 2.52,
    "silicon_carbide": 3.21, "titanium_hydride": 3.91,
    "zirconium_hydride": 5.60, "lead_oxide": 9.53, "bismuth_oxide": 8.90,
    "uo2": 10.97, "wc": 15.6, "thorium_oxide": 10.0,
    "potassium_iodide": 3.13, "calcium_fluoride": 3.18,
    "magnesium_oxide": 3.58, "aluminum_nitride": 3.26,
    "sodium_chloride": 2.16,
    # Сплавы
    "brass": 8.50, "bronze": 8.80, "nichrome": 8.40, "kovar": 8.36,
    "solder": 8.40, "steel_321": 8.00, "steel_430": 7.75,
    "hastelloy": 8.89, "monel": 8.80, "ferrite": 5.20, "hematite": 5.25,
    # Биологические
    "blood": 1.06, "brain": 1.04, "liver": 1.06,
}

NEW_PROPS = {
    "borated_polyethylene": {"Z": 5.2, "A": 11.5, "rho": 1.0}, "lead_glass": {"Z": 40.0, "A": 80.0, "rho": 4.5},
    "tungsten_alloy": {"Z": 74.0, "A": 183.84, "rho": 17.0}, "seawater": {"Z": 7.5, "A": 18.0, "rho": 1.025},
    "zircaloy": {"Z": 40.0, "A": 91.22, "rho": 6.56}, "stainless_steel_304": {"Z": 25.7, "A": 55.0, "rho": 8.0},
    "stainless_steel_316": {"Z": 25.7, "A": 55.0, "rho": 8.0}, "inconel": {"Z": 27.5, "A": 58.0, "rho": 8.4},
    "titanium_alloy": {"Z": 21.0, "A": 45.0, "rho": 4.43}, "borated_steel": {"Z": 25.5, "A": 54.0, "rho": 7.8},
    "ag_in_cd": {"Z": 46.0, "A": 107.0, "rho": 10.17}, "liquid_lead_bismuth": {"Z": 82.5, "A": 208.0, "rho": 10.5},
    "heavy_water": {"Z": 7.5, "A": 20.0, "rho": 1.11}, "icru_tissue": {"Z": 7.5, "A": 18.0, "rho": 1.0},
    "bone_cortical": {"Z": 13.8, "A": 28.0, "rho": 1.92}, "lung_tissue": {"Z": 7.4, "A": 17.0, "rho": 0.26},
    "adipose": {"Z": 6.2, "A": 13.0, "rho": 0.95}, "muscle_skeletal": {"Z": 7.4, "A": 17.0, "rho": 1.04},
    "skin": {"Z": 7.3, "A": 16.0, "rho": 1.09}, "teflon": {"Z": 8.0, "A": 16.0, "rho": 2.2},
    "methane": {"Z": 6.7, "A": 12.0, "rho": 0.0007}, "cadmium": {"Z": 48.0, "A": 112.4, "rho": 8.65},
    "gadolinium": {"Z": 64.0, "A": 157.2, "rho": 7.9}, "hafnium": {"Z": 72.0, "A": 178.5, "rho": 13.3},
    "bismuth": {"Z": 83.0, "A": 208.9, "rho": 9.78}, "liquid_sodium": {"Z": 11.0, "A": 23.0, "rho": 0.93},
    "liquid_lead": {"Z": 82.0, "A": 207.2, "rho": 10.6}, "helium": {"Z": 2.0, "A": 4.0, "rho": 0.000178}
}

E_LIST = [0.01, 0.015, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
XCOM_PATH = os.path.join(BASE_DIR, "data", "xcom_elements.json")

with open(XCOM_PATH, encoding="utf-8") as f:
    XCOM = json.load(f)

for sym, rec in XCOM.items():
    if len(rec["E"]) != len(E_LIST) or any(abs(a - b) > 1e-9 for a, b in zip(rec["E"], E_LIST)):
        raise ValueError(f"XCOM: сетка энергий для {sym} не совпадает с E_LIST")


def get_mu_partial(mat_name, idx):
    """Возвращает (mu_photo, mu_incoherent, mu_coherent, mu_pair) в см²/г.

    Данные — NIST XCOM (PIC, cm²/g). Для соединений применяется правило
    аддитивности Брэгга с нормировкой весовых долей на 1.
    """
    if mat_name in ELEMENTS:
        rec = XCOM[ELEMENTS[mat_name]]
        return (rec["photo"][idx], rec["incoh"][idx], rec["coh"][idx],
                rec["pair_nuc"][idx] + rec["pair_ele"][idx])

    comp = COMPOSITIONS.get(mat_name)
    if not comp:
        raise KeyError(f"Нет состава для материала: {mat_name}")

    total_w = sum(w for k, w in comp.items() if k not in ("Z", "A", "rho"))
    if total_w <= 0:
        raise ValueError(f"Нулевая сумма весов для материала: {mat_name}")

    mu_pe = mu_comp = mu_coh = mu_pair = 0.0
    for sym, weight in comp.items():
        if sym in ("Z", "A", "rho"):
            continue
        wf = weight / total_w
        rec = XCOM[sym]
        mu_pe += wf * rec["photo"][idx]
        mu_comp += wf * rec["incoh"][idx]
        mu_coh += wf * rec["coh"][idx]
        mu_pair += wf * (rec["pair_nuc"][idx] + rec["pair_ele"][idx])
    return mu_pe, mu_comp, mu_coh, mu_pair


data = {}

def _comp_z_a(comp):
    """Эффективные Z и A по весовым долям элементов.

    Используется взвешенное по массовым долям усреднение; точная
    электронная плотность Z/A для заряженных частиц считается отдельно
    в physics._comp_props по числу атомов.
    """
    total_w = sum(w for k, w in comp.items() if k not in ("Z", "A", "rho"))
    if total_w <= 0:
        raise ValueError("Нулевая сумма весов состава")
    z_sum = 0.0
    a_sum = 0.0
    for sym, w in comp.items():
        if sym in ("Z", "A", "rho"):
            continue
        if sym not in XCOM:
            raise KeyError(f"Нет данных NIST XCOM для элемента {sym}")
        z = float(xraylib.SymbolToAtomicNumber(sym))
        a = float(xraylib.AtomicWeight(int(z)))
        z_sum += w * z
        a_sum += w * a
    return round(z_sum / total_w, 3), round(a_sum / total_w, 3)


# --- ГЛАВНЫЙ ЦИКЛ ГЕНЕРАЦИИ ---
for mat_name in COMPOSITIONS:
    comp = COMPOSITIONS[mat_name]
    if "Z" in comp and "A" in comp:
        z, a = comp["Z"], comp["A"]
    else:
        z, a = _comp_z_a(comp)

    rho = DENSITIES.get(mat_name, comp.get("rho", 1.0))
    props = {"Z": z, "A": a, "rho": rho}

    mu_pe_list, mu_comp_list, mu_coh_list, mu_pair_list, mu_total_list = [], [], [], [], []
    for idx, E in enumerate(E_LIST):
        pe, c, coh, pair = get_mu_partial(mat_name, idx)
        mu_t = pe + c + coh + pair
        if mu_t <= 0:
            raise ValueError(f"{mat_name} @ {E} МэВ: неположительный mu = {mu_t}")
        mu_total_list.append(mu_t); mu_pe_list.append(pe)
        mu_comp_list.append(c); mu_coh_list.append(coh); mu_pair_list.append(pair)

    data[mat_name] = {
        "E": E_LIST, "mu": mu_total_list, "mu_pe": mu_pe_list,
        "mu_comp": mu_comp_list, "mu_coh": mu_coh_list, "mu_pair": mu_pair_list,
        "v": True, **props,
    }

for elem_name, sym in ELEMENTS.items():
    z = float(xraylib.SymbolToAtomicNumber(sym))
    props = dict(NEW_PROPS.get(elem_name, {}))
    props.setdefault("Z", z)
    props.setdefault("A", float(xraylib.AtomicWeight(int(props["Z"]))))
    props["rho"] = DENSITIES.get(elem_name, props.get("rho", 1.0))

    mu_pe_list, mu_comp_list, mu_coh_list, mu_pair_list, mu_total_list = [], [], [], [], []
    for idx, E in enumerate(E_LIST):
        pe, comp, coh, pair = get_mu_partial(elem_name, idx)
        mu_t = pe + comp + coh + pair
        if mu_t <= 0:
            raise ValueError(f"{elem_name} @ {E} МэВ: неположительный mu = {mu_t}")
        mu_total_list.append(mu_t); mu_pe_list.append(pe); mu_comp_list.append(comp); mu_coh_list.append(coh); mu_pair_list.append(pair)
    data[elem_name] = {"E": E_LIST, "mu": mu_total_list, "mu_pe": mu_pe_list, "mu_comp": mu_comp_list, "mu_coh": mu_coh_list, "mu_pair": mu_pair_list, "v": True}
    data[elem_name].update(props)

with open(os.path.join(BASE_DIR, "data", "materials.json"), "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
print("Готово! materials.json перезаписан (NIST XCOM).")