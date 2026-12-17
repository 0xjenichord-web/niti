import re
import json
import urllib.request
from math import radians, sin, cos, sqrt, atan2
import duckdb

REGIONS = [
    ("Kota Tasikmalaya", -7.405, 108.160, -7.275, 108.275),
    ("Kab. Tasikmalaya", -7.480, 108.040, -7.150, 108.320),
    ("Kab. Garut",       -7.285, 107.825, -7.145, 107.985),
    ("Kab. Ciamis",      -7.385, 108.285, -7.265, 108.435),
    ("Kota Banjar",      -7.415, 108.475, -7.325, 108.605),
    ("Kab. Pangandaran", -7.765, 108.435, -7.605, 108.705)
]

def get_latest_release():
    url = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/?list-type=2&prefix=release/&delimiter=/"
    xml_txt = urllib.request.urlopen(url, timeout=20).read().decode("utf-8")
    rels = sorted(re.findall(r"<Prefix>release/([^/]+)/</Prefix>", xml_txt))
    if not rels:
        raise RuntimeError("Gagal mendeteksi rilis Overture Maps.")
    return rels[-1]

def map_kategori(cat_raw, nama):
    c = (cat_raw or "").lower()
    n = (nama or "").lower()
    if "baso" in n or "bakso" in n: return "bakso"
    if any(k in c for k in ("pharmacy", "drugstore")): return "apotek"
    if any(k in c for k in ("hospital",)): return "hospital"
    if any(k in c for k in ("clinic", "medical", "doctor", "dentist", "health")): return "klinik"
    if any(k in c for k in ("coffee", "cafe", "tea")): return "cafe"
    if any(k in c for k in ("restaurant", "food", "bakery", "eatery", "bistro", "diner", "casual_eatery")): return "restaurant"
    if any(k in c for k in ("supermarket", "grocery", "convenience", "store", "shop", "retail", "mart")): return "convenience"
    if any(k in c for k in ("mall", "shopping_center")): return "mall"
    if any(k in c for k in ("gas_station", "fuel")): return "spbu"
    if any(k in c for k in ("automotive", "repair", "tire", "car_", "motorcycle")): return "bengkel"
    if any(k in c for k in ("bank", "atm", "financial")): return "bank"
    if any(k in c for k in ("train_station", "railway")): return "stasiun"
    if any(k in c for k in ("bus_station", "transit")): return "terminal"
    if any(k in c for k in ("airport",)): return "bandara"
    if any(k in c for k in ("port", "harbor", "ferry")): return "pelabuhan"
    if any(k in c for k in ("market",)): return "pasar"
    return None

def deteksi_daerah(la, lo):
    for nama_d, la1, lo1, la2, lo2 in REGIONS:
        if la1 <= la <= la2 and lo1 <= lo <= lo2:
            return nama_d
    return None

def jarak_km(la1, lo1, la2, lo2):
    R = 6371
    dl, dlo = radians(la2 - la1), radians(lo2 - lo1)
    a = sin(dl/2)**2 + cos(radians(la1))*cos(radians(la2))*sin(dlo/2)**2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))

def main():
    rel = get_latest_release()
    print(f"Rilis Overture Maps terbaru: {rel}")
    s3_path = f"s3://overturemaps-us-west-2/release/{rel}/theme=places/type=place/*"

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")

    query = f"""
    SELECT
        names.primary AS nama,
        COALESCE(taxonomy.primary, '') || ' ' || COALESCE(basic_category, '') AS cat,
        addresses[1].freeform AS alamat,
        phones[1] AS telp,
        ROUND((bbox.ymin + bbox.ymax) / 2.0, 5) AS la,
        ROUND((bbox.xmin + bbox.xmax) / 2.0, 5) AS lo,
        confidence
    FROM read_parquet('{s3_path}', hive_partitioning=1)
    WHERE bbox.xmin BETWEEN 107.825 AND 108.705
      AND bbox.ymin BETWEEN -7.765 AND -7.145
      AND confidence >= 0.65
      AND names.primary IS NOT NULL
      AND (operating_status IS NULL OR operating_status = 'open')
    ORDER BY confidence DESC
    LIMIT 1200;
    """
    print("Menarik data Overture Maps untuk Priangan Timur...")
    rows = con.execute(query).fetchall()
    print(f"Ditemukan {len(rows)} kandidat titik dari Overture Maps.")

    with open("niti_direktori.json", "r", encoding="utf-8") as f:
        direktori = json.load(f)

    ditambah = 0
    for nama, cat, alamat, telp, la, lo, conf in rows:
        daerah = deteksi_daerah(la, lo)
        if not daerah:
            continue
        kat = map_kategori(cat, nama)
        if not kat:
            continue
        # Cek duplikat dalam radius 250m dengan nama mirip
        nama_low = nama.strip().lower()
        sudah_ada = any(
            (x["n"].lower() == nama_low or nama_low in x["n"].lower() or x["n"].lower() in nama_low)
            and jarak_km(x["la"], x["lo"], la, lo) < 0.25
            for x in direktori
        )
        if sudah_ada:
            continue

        direktori.append({
            "n": nama.strip(),
            "k": kat,
            "a": (alamat or daerah).strip(),
            "w": daerah,
            "t": (telp or "").strip(),
            "la": la,
            "lo": lo
        })
        ditambah += 1

    with open("niti_direktori.json", "w", encoding="utf-8") as f:
        json.dump(direktori, f, ensure_ascii=False)

    print(f"✅ +{ditambah} titik baru dari Overture Maps berhasil digabung! Total sekarang: {len(direktori)} titik.")

if __name__ == "__main__":
    main()
