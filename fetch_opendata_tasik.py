import json
import time
import urllib.request

BASE_API = "https://opendata.tasikmalayakota.go.id/api"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) NITI-Tasikmalaya/1.0"}

TARGET_SLUGS = [
    ("Jumlah Penduduk Berdasarkan Kecamatan Kota Tasikmalaya", "jumlah-penduduk-berdasarkan-kecamatan-di-kota-tasikmalaya"),
    ("Jumlah Armada Angkutan Umum per Trayek Kota Tasikmalaya", "jumlah-armada-mobil-penumpang-umum-berdasarkan-trayek-dan-status-armada-di-kota-tasikmalaya"),
    ("Daftar Trayek Angkutan Umum Kota Tasikmalaya", "daftar-trayek-angkutan-umum-di-kota-tasikmalaya"),
    ("Jumlah Objek Wisata & Kunjungan Wisata Kota Tasikmalaya", "jumlah-objek-wisata-di-kota-tasikmalaya"),
    ("Jumlah Kunjungan Wisata Kota Tasikmalaya", "jumlah-kunjungan-wisata"),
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
    for judul, slug in TARGET_SLUGS:
        print(f"Mengambil Open Data: {judul}...")
        schema, table = None, None
        for ep_meta in [f"{BASE_API}/datasets/{slug}", f"{BASE_API}/dataset/{slug}"]:
            try:
                meta = get_json(ep_meta)
                d = meta.get("data") if isinstance(meta, dict) and "data" in meta else meta
                if isinstance(d, dict) and d.get("schema") and d.get("table"):
                    schema, table = d["schema"], d["table"]
                    break
            except Exception:
                continue

        if not (schema and table):
            print(f"  Skip {slug}: metadata tidak ditemukan.")
            continue

        try:
            big = get_json(f"{BASE_API}/bigdata/{schema}/{table}?limit=500")
            rows = big.get("data") if isinstance(big, dict) else big
            if not isinstance(rows, list) or not rows:
                continue

            tahun_list = [r.get("tahun") for r in rows if isinstance(r, dict) and r.get("tahun")]
            if tahun_list:
                max_th = max(tahun_list)
                rows = [r for r in rows if r.get("tahun") == max_th]

            ringkas_all = []
            seen = set()
            total_angka = {}
            for r in rows:
                kecil = {k: v for k, v in r.items() if k not in ("id", "kode_provinsi", "nama_provinsi", "kode_kabupaten_kota", "nama_kabupaten_kota") and v not in (None, "")}
                kunci = json.dumps(kecil, sort_keys=True, ensure_ascii=False)
                if kunci not in seen:
                    seen.add(kunci)
                    ringkas_all.append(kecil)
                    for col, val in kecil.items():
                        if ("jumlah" in col or "total" in col) and isinstance(val, (int, float)):
                            total_angka[col] = total_angka.get(col, 0) + val

            hasil_opendata.append({
                "judul": judul,
                "sumber": f"https://opendata.tasikmalayakota.go.id/dataset/{slug}",
                "total_baris": len(ringkas_all),
                "ringkasan_total": total_angka,
                "data": ringkas_all[:45]
            })
            print(f"  ✅ Dapat {len(ringkas_all)} baris | Total angka: {total_angka}")
            time.sleep(0.5)
        except Exception as e:
            print(f"  Gagal tarik {schema}/{table}: {e}")

    with open("niti_opendata.json", "w", encoding="utf-8") as f:
        json.dump(hasil_opendata, f, ensure_ascii=False, indent=2)
    print(f"\n✅ Selesai! {len(hasil_opendata)} dataset resmi tersimpan di niti_opendata.json")

if __name__ == "__main__":
    main()
