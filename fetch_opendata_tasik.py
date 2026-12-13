import json
import time
import urllib.request
import urllib.parse

BASE_API = "https://opendata.tasikmalayakota.go.id/api"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) NITI-Tasikmalaya/1.0"}

TARGET_SLUGS = [
    ("Daftar Puskesmas Kota Tasikmalaya", "jumlah-lahir-hidup-berdasarkan-puskesmas-dan-jenis-kelamin-di-kota-tasikmalaya"),
    ("Lokasi Parkir Resmi Kota Tasikmalaya", "lokasi-parkir-di-kota-tasikmalaya"),
    ("Sentra & Unit Usaha Komoditas Unggulan UMKM", "jumlah-unit-usaha-industri-komoditas-unggulan-berdasarkan-jenis-komoditas-di-kota-tasikmalaya"),
    ("Data Tempat Wisata Kuliner Tasikmalaya", "data-tempat-wisata-kuliner")
]

def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def main():
    hasil_opendata = []
    # Cari juga dataset dinamis lewat endpoint pencarian jika tersedia
    kandidat = list(TARGET_SLUGS)
    for kw in ["puskesmas", "pasar", "umkm"]:
        for ep in [f"{BASE_API}/datasets?search={kw}&limit=5", f"{BASE_API}/dataset?search={kw}&limit=5"]:
            try:
                res = get_json(ep)
                rows = res.get("data") if isinstance(res, dict) else res
                if isinstance(rows, list):
                    for row in rows[:3]:
                        slug = row.get("slug")
                        name = row.get("name") or row.get("title") or slug
                        if slug and all(s[1] != slug for s in kandidat):
                            kandidat.append((name, slug))
                break
            except Exception:
                continue

    for judul, slug in kandidat[:8]:
        print(f"Mengambil metadata Open Data: {judul}...")
        schema, table = None, None
        for ep_meta in [f"{BASE_API}/datasets/{slug}", f"{BASE_API}/dataset/{slug}"]:
            try:
                meta = get_json(ep_meta)
                d = meta.get("data") if isinstance(meta, dict) and "data" in meta else meta
                if isinstance(d, dict):
                    schema = d.get("schema")
                    table = d.get("table")
                    if schema and table:
                        break
            except Exception:
                continue

        if not (schema and table):
            print(f"  Skip {slug}: metadata schema/table tidak ditemukan.")
            continue

        try:
            big = get_json(f"{BASE_API}/bigdata/{schema}/{table}?limit=300")
            rows = big.get("data") if isinstance(big, dict) else big
            if not isinstance(rows, list) or not rows:
                continue

            # Ambil tahun terbaru jika ada kolom 'tahun'
            tahun_list = [r.get("tahun") for r in rows if isinstance(r, dict) and r.get("tahun")]
            if tahun_list:
                max_th = max(tahun_list)
                rows = [r for r in rows if r.get("tahun") == max_th]

            # Ringkas record unik agar ringan dan mudah dibaca AI
            ringkas = []
            seen = set()
            for r in rows:
                kecil = {k: v for k, v in r.items() if k not in ("id", "kode_provinsi", "nama_provinsi", "kode_kabupaten_kota", "nama_kabupaten_kota") and v not in (None, "")}
                kunci = json.dumps(kecil, sort_keys=True, ensure_ascii=False)
                if kunci not in seen:
                    seen.add(kunci)
                    ringkas.append(kecil)
                if len(ringkas) >= 45:
                    break

            hasil_opendata.append({
                "judul": judul,
                "sumber": f"https://opendata.tasikmalayakota.go.id/dataset/{slug}",
                "total_baris": len(ringkas),
                "data": ringkas
            })
            print(f"  ✅ Berhasil menarik {len(ringkas)} baris data resmi!")
            time.sleep(0.6)
        except Exception as e:
            print(f"  Gagal tarik bigdata {schema}/{table}: {e}")

    with open("niti_opendata.json", "w", encoding="utf-8") as f:
        json.dump(hasil_opendata, f, ensure_ascii=False, indent=2)
    print(f"\n✅ Selesai! {len(hasil_opendata)} dataset resmi tersimpan di niti_opendata.json")

if __name__ == "__main__":
    main()
