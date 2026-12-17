import re
import json
import urllib.request
from math import radians, sin, cos, sqrt, atan2
import duckdb

REGIONS = [
    ("Kota Tasikmalaya", -7.405, 108.160, -7.275, 108.275, 800),
    ("Kab. Tasikmalaya", -7.480, 108.040, -7.150, 108.320, 400),
    ("Kab. Garut",       -7.285, 107.825, -7.145, 107.985, 400),
    ("Kab. Ciamis",      -7.385, 108.285, -7.265, 108.435, 400),
    ("Kota Banjar",      -7.415, 108.475, -7.325, 108.605, 300),
    ("Kab. Pangandaran", -7.765, 108.435, -7.605, 108.705, 400)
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
    has = lambda pat, txt: bool(re.search(r"\b(" + pat + r")\b", txt))
    if has("masjid|mushola|musala|mosque", n) or "mosque" in c: return "tempat_ibadah"
    if has("raudhatul athfal|madrasah|pesantren|sdn|smpn|sman|smkn|paud|tk|sekolah|universitas|kampus", n) or "school" in c: return "pendidikan"
    if has("baso|bakso", n): return "bakso"
    if has("apotek|apotik|farma", n) or has("pharmacy|drugstore", c): return "apotek"
    if has("rs|rsud|rsia|rumah sakit", n) or "hospital" in c: return "hospital"
    if has("klinik|puskesmas|praktek dokter|bidan", n) or has("clinic|medical|doctor|dentist|health", c): return "klinik"
    if has("kopi|coffee|kafe|cafe|koffie", n) or has("coffee|cafe|tea", c): return "cafe"
    if has("warung|rm|rumah makan|seblak|martabak|soto|sate|ayam|geprek|pecel|tutug|kedai|kantin", n) or has("restaurant|food|bakery|eatery|bistro|diner|casual_eatery", c): return "restaurant"
    if has("bengkel|motor|mobil|servis|ban|ahass|yamaha|honda|autocare|wash", n) or has("automotive|repair|tire|car_wash|motorcycle", c): return "bengkel"
    if has("mall|plaza", n) or has("mall|shopping_center", c): return "mall"
    if has("spbu|pertamina", n) or has("gas_station|fuel", c): return "spbu"
    if has("toko|alfamart|indomaret|yomart|swalayan|cell|optik|laptop|komputer", n) or has("supermarket|grocery|convenience|store|shop|retail", c): return "convenience"
    if has("bank|atm|financial", c): return "bank"
    if has("train_station|railway", c): return "stasiun"
    if has("bus_station|transit", c): return "terminal"
    if "airport" in c: return "bandara"
    if has("port|seaport|harbor|ferry|ferry_terminal|pelabuhan|dermaga", c): return "pelabuhan"
    if has("market|marketplace", c): return "pasar"
    return None

def deteksi_daerah(la, lo):
    for nama_d, la1, lo1, la2, lo2, _ in REGIONS:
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
      AND confidence >= 0.45
      AND names.primary IS NOT NULL
      AND (operating_status IS NULL OR operating_status = 'open')
    ORDER BY confidence DESC;
    """
    print("Menarik seluruh kandidat Overture Maps Priangan Timur (confidence >= 0.45)...")
    rows = con.execute(query).fetchall()
    print(f"Total kandidat ditemukan di Overture: {len(rows)}")

    with open("niti_direktori.json", "r", encoding="utf-8") as f:
        direktori_raw = json.load(f)

    # Bersihkan titik nyasar yang hanya bernama jalan saja (misal "Jalan Rumah Sakit")
    direktori = [
        x for x in direktori_raw
        if not (x["n"].lower().startswith(("jalan ", "jl. ")) and x["k"] in ("hospital", "klinik", "apotek", "pasar"))
    ]

    kuota_region = {r[0]: r[5] for r in REGIONS}
    terisi_region = {r[0]: 0 for r in REGIONS}
    ditambah = 0

    for nama, cat, alamat, telp, la, lo, conf in rows:
        daerah = deteksi_daerah(la, lo)
        if not daerah or terisi_region[daerah] >= kuota_region[daerah]:
            continue
        kat = map_kategori(cat, nama)
        if not kat:
            continue

        nama_low = nama.strip().lower()
        if nama_low.startswith(("jalan ", "jl. ")):
            continue

        sudah_ada = any(
            (x["n"].lower() == nama_low or (len(nama_low) > 5 and (nama_low in x["n"].lower() or x["n"].lower() in nama_low)))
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
        terisi_region[daerah] += 1
        ditambah += 1

    with open("niti_direktori.json", "w", encoding="utf-8") as f:
        json.dump(direktori, f, ensure_ascii=False)

    print(f"✅ +{ditambah} titik baru masuk! Rincian tambahan: {terisi_region}")
    print(f"Total keseluruhan di niti_direktori.json sekarang: {len(direktori)} titik.")

if __name__ == "__main__":
    main()
