import os
import sys
import json
import time
import urllib.request

BASE = "https://wilayah.id/api"
HEADERS = {"User-Agent": "Mozilla/5.0 NITI-OLAP/1.0"}

# Priangan Timur sebagai fokus detail awal; jalankan dengan argumen --jabar atau --all untuk skala lebih luas
PRIANGAN_TIMUR = {"32.78", "32.06", "32.05", "32.07", "32.79", "32.18"}

def get_pulau(prov_code):
    p = int(prov_code)
    if 11 <= p <= 21: return "Sumatera"
    if 31 <= p <= 36: return "Jawa"
    if 51 <= p <= 53: return "Bali & Nusa Tenggara"
    if 61 <= p <= 65: return "Kalimantan"
    if 71 <= p <= 76: return "Sulawesi"
    if 81 <= p <= 82: return "Maluku"
    return "Papua"

def jenis_daerah(nama):
    low = nama.lower()
    if "kota adm." in low or "kab. adm." in low or "jakarta" in low:
        return "Daerah Khusus"
    if low.startswith("kota "):
        return "Kota"
    return "Kabupaten"

def fetch_data(path):
    req = urllib.request.Request(f"{BASE}/{path}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8")).get("data", [])

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--priangan"
    rows = []

    # Level 1: Negara
    rows.append({
        "kode_wilayah": "ID", "level": "negara", "parent_kode": None, "jenis_daerah": "Negara",
        "pulau": None, "provinsi": None, "kab_kota": None, "kecamatan": None, "kelurahan": None
    })

    # Level 2: Pulau
    pulau_set = ["Sumatera", "Jawa", "Bali & Nusa Tenggara", "Kalimantan", "Sulawesi", "Maluku", "Papua"]
    for pl in pulau_set:
        pk = "PL-" + pl.upper().replace(" & ", "-").replace(" ", "-")
        rows.append({
            "kode_wilayah": pk, "level": "pulau", "parent_kode": "ID", "jenis_daerah": "Pulau",
            "pulau": pl, "provinsi": None, "kab_kota": None, "kecamatan": None, "kelurahan": None
        })

    # Level 3: 38 Provinsi
    print("Mengambil 38 Provinsi Indonesia...")
    provs = fetch_data("provinces.json")
    for pv in provs:
        pc, pn = pv["code"], pv["name"]
        pl = get_pulau(pc)
        pk = "PL-" + pl.upper().replace(" & ", "-").replace(" ", "-")
        rows.append({
            "kode_wilayah": pc, "level": "provinsi", "parent_kode": pk, "jenis_daerah": "Provinsi",
            "pulau": pl, "provinsi": pn, "kab_kota": None, "kecamatan": None, "kelurahan": None
        })

        # Level 4: 514 Daerah Khusus / Kota / Kabupaten
        regs = fetch_data(f"regencies/{pc}.json")
        for rg in regs:
            rc, rn = rg["code"], rg["name"]
            rows.append({
                "kode_wilayah": rc, "level": "kab_kota", "parent_kode": pc, "jenis_daerah": jenis_daerah(rn),
                "pulau": pl, "provinsi": pn, "kab_kota": rn, "kecamatan": None, "kelurahan": None
            })

            # Level 5 & 6: Kecamatan & Kelurahan/Desa (sesuai mode)
            tarik_detail = (mode == "--all") or (mode == "--jabar" and pc == "32") or (mode == "--priangan" and rc in PRIANGAN_TIMUR)
            if tarik_detail:
                print(f"  Menarik kecamatan & kelurahan: {rn} ({rc})...")
                dists = fetch_data(f"districts/{rc}.json")
                for dt in dists:
                    dc, dn = dt["code"], dt["name"]
                    rows.append({
                        "kode_wilayah": dc, "level": "kecamatan", "parent_kode": rc, "jenis_daerah": "Kecamatan",
                        "pulau": pl, "provinsi": pn, "kab_kota": rn, "kecamatan": dn, "kelurahan": None
                    })
                    vils = fetch_data(f"villages/{dc}.json")
                    for vl in vils:
                        vc, vn = vl["code"], vl["name"]
                        j_vl = "Kelurahan" if vc.split(".")[-1].startswith("1") else "Desa"
                        rows.append({
                            "kode_wilayah": vc, "level": "kelurahan_desa", "parent_kode": dc, "jenis_daerah": j_vl,
                            "pulau": pl, "provinsi": pn, "kab_kota": rn, "kecamatan": dn, "kelurahan": vn
                        })
                    time.sleep(0.05)
        time.sleep(0.05)

    out_path = os.path.join("data_olap", "master_wilayah.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    print(f"\n✅ Master Wilayah selesai ({len(rows)} baris hierarki tersimpan di {out_path})!")

if __name__ == "__main__":
    main()
