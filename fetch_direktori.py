import json
import time
import urllib.request
import urllib.parse

# Daftar 6 Daerah (Nama, Kode Kemendagri, Kotak Batas: min_lat, min_lon, max_lat, max_lon)
REGIONS = [
    ("Kota Tasikmalaya", "32.78", -7.405, 108.160, -7.275, 108.275),
    ("Kab. Tasikmalaya", "32.06", -7.480, 108.040, -7.150, 108.320),
    ("Kab. Garut",       "32.05", -7.285, 107.825, -7.145, 107.985),
    ("Kab. Ciamis",      "32.07", -7.385, 108.285, -7.265, 108.435),
    ("Kota Banjar",      "32.79", -7.415, 108.475, -7.325, 108.605),
    ("Kab. Pangandaran", "32.18", -7.765, 108.435, -7.605, 108.705)
]

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
]

hasil = []
unik = set()

def inside_box(lat, lon, box):
    return box[0] <= lat <= box[2] and box[1] <= lon <= box[3]

def tambah_tempat(nama, jenis, alamat, daerah, telp, lat, lon):
    if not nama or not lat or not lon:
        return
    la, lo = float(lat), float(lon)
    # Pastikan titik di dalam kotak Kota Tasik tidak dilabeli Kab. Tasik
    if daerah == "Kab. Tasikmalaya" and inside_box(la, lo, (-7.405, 108.160, -7.275, 108.275)):
        daerah = "Kota Tasikmalaya"

    kunci = (nama.lower().strip(), round(la, 3), round(lo, 3))
    if kunci in unik:
        return
    unik.add(kunci)
    hasil.append({
        "n": nama.strip(),
        "k": jenis or "tempat",
        "a": alamat or daerah,
        "w": daerah,
        "t": telp or "",
        "la": round(la, 5),
        "lo": round(lo, 5)
    })

for nama_daerah, kode, min_la, min_lo, max_la, max_lo in REGIONS:
    print(f"\n=== Menarik peta: {nama_daerah} ({kode}) ===")
    query = f"""
    [out:json][timeout:20];
    (
      nwr["amenity"~"restaurant|fast_food|cafe|pharmacy|hospital|clinic|doctors|fuel|bank|marketplace|bus_station|taxi|ferry_terminal"]({min_la},{min_lo},{max_la},{max_lo});
      nwr["healthcare"~"hospital|clinic|centre|pharmacy|doctor"]({min_la},{min_lo},{max_la},{max_lo});
      nwr["shop"~"car_repair|motorcycle|supermarket|bakery|mall"]({min_la},{min_lo},{max_la},{max_lo});
      nwr["railway"="station"]({min_la},{min_lo},{max_la},{max_lo});
      nwr["aeroway"="aerodrome"]({min_la},{min_lo},{max_la},{max_lo});
    );
    out center 120;
    """
    awal = len(hasil)
    for url in MIRRORS:
        try:
            req = urllib.request.Request(
                url,
                data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
                headers={"User-Agent": "NITI-Regional/1.2"}
            )
            with urllib.request.urlopen(req, timeout=25) as res:
                data = json.loads(res.read().decode("utf-8"))
                for el in data.get("elements", []):
                    tags = el.get("tags") or {}
                    lat = el.get("lat") or (el.get("center") or {}).get("lat")
                    lon = el.get("lon") or (el.get("center") or {}).get("lon")
                    tambah_tempat(
                        tags.get("name", ""),
                        tags.get("amenity") or tags.get("healthcare") or tags.get("shop") or tags.get("railway") or tags.get("aeroway"),
                        tags.get("addr:street") or tags.get("addr:full") or tags.get("addr:suburb"),
                        nama_daerah,
                        tags.get("phone") or tags.get("contact:phone") or tags.get("contact:whatsapp"),
                        lat, lon
                    )
                break
        except Exception as e:
            print(f"  Mirror {url.split('/')[2]} sibuk: {e}")

    # Tambah titik kunci via Nominatim bounded=1 (puskesmas, rs, stasiun, terminal, pasar, bandara/pelabuhan)
    for kw, jns in [("rumah sakit", "hospital"), ("puskesmas", "klinik"), ("apotek", "apotek"), ("stasiun", "stasiun"), ("terminal", "terminal"), ("pasar", "pasar"), ("bandara", "bandara"), ("pelabuhan", "pelabuhan")]:
        try:
            q = urllib.parse.urlencode({
                "q": kw, "format": "json", "addressdetails": 1, "extratags": 1,
                "countrycodes": "id", "viewbox": f"{min_lo},{max_la},{max_lo},{min_la}", "bounded": 1, "limit": 6
            })
            req = urllib.request.Request(
                f"https://nominatim.openstreetmap.org/search?{q}",
                headers={"User-Agent": "NITI-Regional-Dir/1.2 (https://niti.miniweb.workers.dev/)"}
            )
            with urllib.request.urlopen(req, timeout=12) as res:
                for it in (json.loads(res.read().decode("utf-8")) or []):
                    nm = (it.get("display_name") or "").split(",")[0]
                    ad = it.get("address") or {}
                    alm = ad.get("road") or ad.get("suburb") or ad.get("village") or nama_daerah
                    ex = it.get("extratags") or {}
                    tlp = ex.get("phone") or ex.get("contact:phone") or ex.get("contact:whatsapp") or ""
                    tambah_tempat(nm, jns, alm, nama_daerah, tlp, it.get("lat"), it.get("lon"))
            time.sleep(1.05)
        except Exception:
            pass

    print(f"  ✅ +{len(hasil) - awal} titik masuk untuk {nama_daerah}")
    time.sleep(1.5)

with open("niti_direktori.json", "w", encoding="utf-8") as f:
    json.dump(hasil, f, ensure_ascii=False)

print(f"\n🎉 SELESAI! Total {len(hasil)} titik peta lintas 6 Kota/Kabupaten tersimpan di niti_direktori.json")
