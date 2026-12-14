import json
import time
import urllib.request
import urllib.parse

# Kotak batas wilayah urban Kota Tasikmalaya
MIN_LAT, MIN_LON, MAX_LAT, MAX_LON = -7.405, 108.160, -7.275, 108.275

QUERY = f"""
[out:json][timeout:20];
(
  nwr["amenity"~"restaurant|fast_food|cafe|pharmacy|hospital|clinic|doctors|fuel|bank|marketplace|bus_station|taxi"]({MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON});
  nwr["healthcare"~"hospital|clinic|centre|pharmacy|doctor"]({MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON});
  nwr["shop"~"car_repair|motorcycle|supermarket|bakery"]({MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON});
  nwr["railway"="station"]({MIN_LAT},{MIN_LON},{MAX_LAT},{MAX_LON});
  nwr["aeroway"="aerodrome"](-7.42,108.14,-7.26,108.29);
);
out center 500;
"""

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
]

hasil = []
unik = set()

def deteksi_wilayah(lat, lon, alamat):
    al = (alamat or "").lower()
    if any(k in al for k in ("singaparna", "leuwisari", "cipatujah", "ciawi", "manonjaya", "rajapolah", "cigalontang")):
        return "Kab. Tasikmalaya"
    if MIN_LAT <= float(lat) <= MAX_LAT and MIN_LON <= float(lon) <= MAX_LON:
        return "Kota Tasikmalaya"
    return "Kab. Tasikmalaya"

def tambah_tempat(nama, jenis, alamat, telp, lat, lon):
    if not nama or not lat or not lon:
        return
    la, lo = float(lat), float(lon)
    kunci = (nama.lower().strip(), round(la, 3), round(lo, 3))
    if kunci in unik:
        return
    unik.add(kunci)
    al = alamat or "Kota Tasikmalaya"
    hasil.append({
        "n": nama.strip(),
        "k": jenis or "tempat",
        "a": al,
        "w": deteksi_wilayah(la, lo, al),
        "t": telp or "",
        "la": round(la, 5),
        "lo": round(lo, 5)
    })

for url in MIRRORS:
    print(f"Menarik peta akurat dari {url}...")
    try:
        req = urllib.request.Request(
            url,
            data=urllib.parse.urlencode({"data": QUERY}).encode("utf-8"),
            headers={"User-Agent": "NITI-Tasikmalaya/1.1"}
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
                    tags.get("phone") or tags.get("contact:phone") or tags.get("contact:whatsapp"),
                    lat, lon
                )
            if hasil:
                print(f"✅ Dapat {len(hasil)} titik akurat dari Overpass!")
                break
    except Exception as e:
        print(f"  Skip: {e}")

# Nominatim dengan viewbox & bounded=1 agar HANYA mengambil yang benar-benar di dalam batas Kota Tasikmalaya!
kata_kunci = [
    ("puskesmas", "klinik"), ("klinik", "klinik"), ("rumah sakit", "hospital"),
    ("apotek", "apotek"), ("mie baso", "bakso"), ("bakso", "bakso"),
    ("kopi", "cafe"), ("bengkel", "bengkel"), ("spbu", "spbu"),
    ("pasar", "pasar"), ("stasiun", "stasiun"), ("terminal", "terminal"), ("bandara", "bandara")
]

print("Melengkapi titik dalam batas Kota Tasikmalaya via Nominatim (bounded=1)...")
for kw, jenis_default in kata_kunci:
    try:
        q = urllib.parse.urlencode({
            "q": kw,
            "format": "json",
            "addressdetails": 1,
            "extratags": 1,
            "countrycodes": "id",
            "viewbox": f"{MIN_LON},{MAX_LAT},{MAX_LON},{MIN_LAT}",
            "bounded": 1,
            "limit": 15
        })
        req = urllib.request.Request(
            f"https://nominatim.openstreetmap.org/search?{q}",
            headers={"User-Agent": "NITI-Tasikmalaya-Directory/1.1 (https://niti.miniweb.workers.dev/)"}
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            items = json.loads(res.read().decode("utf-8")) or []
            for it in items:
                nama = (it.get("display_name") or "").split(",")[0]
                addr = it.get("address") or {}
                alamat = addr.get("road") or addr.get("suburb") or addr.get("village") or "Kota Tasikmalaya"
                extra = it.get("extratags") or {}
                telp = extra.get("phone") or extra.get("contact:phone") or extra.get("contact:whatsapp") or ""
                tambah_tempat(nama, jenis_default, alamat, telp, it.get("lat"), it.get("lon"))
        time.sleep(1.1)
    except Exception as e:
        print(f"  Skip Nominatim ({kw}): {e}")

with open("niti_direktori.json", "w", encoding="utf-8") as f:
    json.dump(hasil, f, ensure_ascii=False)

klinik = [x for x in hasil if x["k"] in ("klinik", "hospital", "clinic", "doctors", "centre")]
print(f"\n✅ SELESAI! Total {len(hasil)} tempat dalam batas kota | Fasilitas Kesehatan ditemukan: {len(klinik)}")
for k in klinik[:8]:
    print(f"  - {k['n']} ({k['a']}) [{k['w']}]")
