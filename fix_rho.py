import json, os
PATH = os.path.join(os.path.dirname(__file__), "data", "materials.json")
DENSITIES = { ... }   # та же таблица

with open(PATH, "r", encoding="utf-8") as f: data = json.load(f)

fixed, missing = 0, []
for k, d in data.items():
    if k.startswith("_"): continue
    if k in DENSITIES:
        if d.get("rho") != DENSITIES[k]:
            fixed += 1
        d["rho"] = DENSITIES[k]
    else:
        missing.append(k)

with open(PATH, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)

print(f"Плотности обновлены: {fixed}")
if missing:
    print(f"ВНИМАНИЕ, нет плотности для: {missing}")