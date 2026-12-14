import json
import time
import urllib.request
import urllib.parse

QUERY = """
[out:json][timeout:20];
(
  nwr["amenity"~"restaurant|fast_food|cafe|pharmacy|hospital|clinic|doctors|fuel|bank|marketplace|bus_station|taxi|ferry_terminal"](-7.38,108.16,-7.29,108.26);
  nwr["railway"="station"](-7.38,108.16,-7.29,108.26);
  nwr["aeroway"="aerodrome"](-7.42,108.14,-7.26,108.29);
  nwr["shop"~"car_repair|motorcycle|supermarket|bakery"](-7.38,108.16,-7.29,108.26);
);
out center 400;
"""

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
]

hasil = []
unik = set()

def tambah_tempat(nama, jenis, alamat, telp, lat, lon):
    if not nama or not lat or not lon:
        return
    kunci = (nama.lower().strip(), round(float(lat), 3), round(float(lon), 3))
    if kunci in unik:
        return
    unik.add(kunci)
    hasil.append({
        "n": nama.strip(),
        "k": jenis or "tempat",
        "a": alamat or "Tasikmalaya",
        "t": telp or "",
        "la": round(float(lat), 5),
        "lo": round(float(lon), 5)
    })

for url in MIRRORS:
    print(f"Menarik titik & bangunan peta dari {url}...")
    try:
        req = urllib.request.Request(
            url,
            data=urllib.parse.urlencode({"data": QUERY}).encode("utf-8"),
            headers={"User-Agent": "NITI-Tasikmalaya/1.0"}
        )
        with urllib.request.urlopen(req, timeout=25) as res:
            data = json.loads(res.read().decode("utf-8"))
            for el in data.get("elements", []):
                tags = el.get("tags") or {}
                lat = el.get("lat") or (el.get("center") or {}).get("lat")
                lon = el.get("lon") or (el.get("center") or {}).get("lon")
                tambah_tempat(
                    tags.get("name", ""),
                    tags.get("amenity") or tags.get("shop") or tags.get("railway") or tags.get("aeroway"),
                    tags.get("addr:street") or tags.get("addr:full") or tags.get("addr:suburb"),
                    tags.get("phone") or tags.get("contact:phone") or tags.get("contact:whatsapp"),
                    lat, lon
                )
            if hasil:
                print(f"✅ Dapat {len(hasil)} tempat dari Overpass!")
                break
    except Exception as e:
        print(f"  Skip: {e}")

kata_kunci = [
    ("mie baso", "bakso"),
    ("bakso", "bakso"),
    ("soto", "kuliner"),
    ("sate", "kuliner"),
    ("kopi", "cafe"),
    ("apotek", "apotek"),
    ("puskesmas", "klinik"),
    ("bengkel", "bengkel"),
    ("spbu", "spbu"),
    ("pasar", "pasar"),
    ("stasiun", "stasiun"),
    ("terminal", "terminal"),
    ("bandara", "bandara"),
    ("pelabuhan", "pelabuhan")
]

print("Melengkapi data spesifik via Nominatim (~12 detik)...")
for kw, jenis_default in kata_kunci:
    try:
        q = urllib.parse.urlencode({
            "q": f"{kw} Tasikmalaya",
            "format": "json",
            "addressdetails": 1,
            "extratags": 1,
            "countrycodes": "id",
            "limit": 15
        })
        req = urllib.request.Request(
            f"https://nominatim.openstreetmap.org/search?{q}",
            headers={"User-Agent": "NITI-Tasikmalaya-Directory/1.0 (https://0xjenichord-web.github.io/niti/)"}
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            items = json.loads(res.read().decode("utf-8")) or []
            for it in items:
                nama = (it.get("display_name") or "").split(",")[0]
                addr = it.get("address") or {}
                alamat = addr.get("road") or addr.get("suburb") or addr.get("village") or "Tasikmalaya"
                extra = it.get("extratags") or {}
                telp = extra.get("phone") or extra.get("contact:phone") or extra.get("contact:whatsapp") or ""
                tambah_tempat(nama, jenis_default, alamat, telp, it.get("lat"), it.get("lon"))
        time.sleep(1.2)
    except Exception as e:
        print(f"  Skip Nominatim ({kw}): {e}")

with open("niti_direktori.json", "w", encoding="utf-8") as f:
    json.dump(hasil, f, ensure_ascii=False)

print(f"\n✅ SELESAI! Total {len(hasil)} tempat nyata tersimpan di niti_direktori.json")
bakso = [x for x in hasil if "baso" in x["n"].lower() or "bakso" in x["n"].lower()]
print(f"Contoh warung bakso/baso ditemukan ({len(bakso)}):")
for b in bakso[:8]:
    print(f"  - {b['n']} ({b['a']}) | Telp: {b['t'] or '-'}")
