"""Look up the towns named on the map (Open-Meteo geocoding, GeoNames data, CC BY 4.0)."""
import json
import requests

TOWNS = {"Assam": ["Guwahati", "Silchar", "Dibrugarh", "Jorhat", "Tezpur", "Tinsukia", "Dhubri", "Diphu", "Haflong", "Bongaigaon"],
         "Arunachal Pradesh": ["Itanagar", "Tawang", "Pasighat", "Ziro", "Tezu", "Along", "Bomdila", "Khonsa"],
         "Manipur": ["Imphal", "Churachandpur", "Ukhrul"], "Meghalaya": ["Shillong", "Tura", "Jowai", "Nongstoin"],
         "Mizoram": ["Aizawl", "Lunglei", "Champhai", "Saiha"], "Nagaland": ["Kohima", "Dimapur", "Mokokchung", "Tuensang"],
         "Sikkim": ["Gangtok"], "Tripura": ["Agartala", "Dharmanagar", "Udaipur"]}
MAJOR = {"Guwahati", "Silchar", "Dibrugarh", "Itanagar", "Imphal", "Shillong", "Aizawl", "Kohima", "Gangtok", "Agartala", "Tawang", "Tura"}
out = []
for state, names in TOWNS.items():
    for name in names:
        r = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=20,
                         params={"name": name, "count": 20, "countryCode": "IN"}).json().get("results", [])
        hits = [x for x in r if x.get("admin1") == state]
        if not hits:
            print("not found:", name, state)
            continue
        b = max(hits, key=lambda x: x.get("population") or 0)
        out.append({"name": name, "lat": round(b["latitude"], 3), "lon": round(b["longitude"], 3), "major": name in MAJOR})
json.dump(out, open("web/data/towns.json", "w"), indent=0)
print(len(out), "towns")
