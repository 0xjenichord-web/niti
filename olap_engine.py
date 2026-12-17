import os
import re
import json
import sqlite3

DB_PATH = os.path.join("data_olap", "niti_olap.db")

with open("niti_taksonomi.json", "r", encoding="utf-8") as f:
    TAKSONOMI = json.load(f)

def klasifikasi_otomatis(nama, jenis_hint=""):
    teks = f" {nama} {jenis_hint} ".lower()
    for t in TAKSONOMI:
        if any(re.search(r"\b" + re.escape(kw) + r"\b", teks) for kw in t["keywords"]):
            return t["kode_kat"], t["skala_default"]
    return "UMKM-GEN-LAIN", "Kecil"

def main():
    with open("data_olap/master_wilayah.json", "r", encoding="utf-8") as f:
        wilayah_rows = json.load(f)

    # Peta lookup Kecamatan & Desa/Kelurahan se-Priangan Timur + penduduk
    kec_map = {}
    kel_map = {}
    kemendagri_norm = {}
    for w in wilayah_rows:
        kode = w["kode_wilayah"]
        kemendagri_norm[kode.replace(".", "")] = kode
        if w["level"] == "kecamatan" and w["kecamatan"]:
            kec_map.setdefault(w["kecamatan"].lower(), kode)
        elif w["level"] == "kelurahan_desa" and w["kelurahan"]:
            kel_map.setdefault(w["kelurahan"].lower(), kode)

    # Ambil data penduduk per kecamatan dari niti_opendata.json jika tersedia
    penduduk_map = {}
    opendata = []
    if os.path.exists("niti_opendata.json"):
        with open("niti_opendata.json", "r", encoding="utf-8") as f:
            opendata = json.load(f)
        for ds in opendata:
            if "Penduduk Berdasarkan Kecamatan" in ds.get("judul", ""):
                for r in ds.get("data", []):
                    k_raw = str(r.get("kemendagri_kode_kecamatan") or "").strip()
                    k_code = kemendagri_norm.get(k_raw.replace(".", ""), k_raw)
                    jml = r.get("jumlah_penduduk") or 0
                    if k_code and jml:
                        penduduk_map[k_code] = int(jml)

    entitas = []
    eid = 1

    # Sumber 1: niti_direktori.json dengan Auto Geo-Mapper Kecamatan & Desa
    if os.path.exists("niti_direktori.json"):
        with open("niti_direktori.json", "r", encoding="utf-8") as f:
            for d in json.load(f):
                nama = d.get("n", "")
                alamat = d.get("a") or ""
                kode_kat, skala = klasifikasi_otomatis(nama, d.get("k", ""))
                teks_wil = f" {nama} {alamat} ".lower()

                WILAYAH_KODE_MAP = {
                    "Kota Tasikmalaya": "32.78", "Kab. Tasikmalaya": "32.06",
                    "Kab. Garut": "32.05", "Kab. Ciamis": "32.07",
                    "Kota Banjar": "32.79", "Kab. Pangandaran": "32.18"
                }
                kode_wil = WILAYAH_KODE_MAP.get(d.get("w", ""), "32.78")
                matched = False
                for k_name, k_code in kec_map.items():
                    if len(k_name) >= 5 and re.search(r"\b" + re.escape(k_name) + r"\b", teks_wil):
                        kode_wil = k_code
                        matched = True
                        break
                if not matched:
                    for v_name, v_code in kel_map.items():
                        if len(v_name) >= 6 and re.search(r"\b" + re.escape(v_name) + r"\b", teks_wil):
                            kode_wil = v_code
                            break

                entitas.append((eid, kode_wil, kode_kat, nama, skala, 1, "Aktif", 2026, "OpenStreetMap"))
                eid += 1

    # Sumber 2: niti_opendata.json dengan nama kolom asli yang sudah dikalibrasi
    for ds in opendata:
        judul = ds.get("judul", "")
        if "Armada Angkutan Umum" in judul:
            for r in ds.get("data", []):
                jml = r.get("jumlah_armada") or 0
                st_raw = str(r.get("status") or "").strip()
                nm_raw = str(r.get("nama_trayek") or "").strip()
                if not jml or "jumlah" in st_raw.lower() or "total" in st_raw.lower() or "jumlah" in nm_raw.lower():
                    continue
                status = "Non-Aktif" if "tidak" in st_raw.lower() else "Aktif"
                entitas.append((eid, "32.78", "TRN-DAR-ANG", nm_raw or "Trayek Angkot", "Kecil", int(jml), status, int(r.get("tahun") or 2022), "OpenData Dishub"))
                eid += 1

        elif "Komoditas Unggulan UMKM" in judul:
            for r in ds.get("data", []):
                jml = r.get("jumlah_usaha") or 0
                if not jml: continue
                kom = str(r.get("jenis_komoditas") or "UMKM")
                skala = "Kecil" if "konveksi" in kom.lower() else "Mikro"
                entitas.append((eid, "32.78", "UMKM-IND-KRIYA", f"Sentra {kom}", skala, int(jml), "Aktif", int(r.get("tahun") or 2025), "OpenData Diskumkm"))
                eid += 1

        elif "Objek Wisata" in judul:
            for r in ds.get("data", []):
                jml = r.get("jumlah_objek_wisata") or 0
                if jml:
                    entitas.append((eid, "32.78", "UMKM-KUL-WRG", "Objek Wisata Kota Tasikmalaya (Rekap)", "Menengah", int(jml), "Aktif", int(r.get("tahun") or 2025), "OpenData Disporabudpar"))
                    eid += 1

        elif "Parkir" in judul:
            for r in ds.get("data", []):
                loc = r.get("lokasi") or ""
                if not loc: continue
                entitas.append((eid, "32.78", "PEM-TRN-PARK", f"Parkir {loc}", "Kecil", 1, "Aktif", int(r.get("tahun") or 2023), "OpenData Dishub"))
                eid += 1

        elif "Puskesmas" in judul:
            pusk_seen = set()
            for r in ds.get("data", []):
                p_name = r.get("nama_puskesmas") or r.get("puskesmas")
                k_name = (r.get("kemendagri_nama_kecamatan") or r.get("kecamatan") or "").lower()
                if not p_name or p_name in pusk_seen: continue
                pusk_seen.add(p_name)
                entitas.append((eid, kec_map.get(k_name, "32.78"), "PEM-KES-PUSK", f"Puskesmas {p_name}", "Menengah", 1, "Aktif", int(r.get("tahun") or 2024), "OpenData Dinkes"))
                eid += 1

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE master_wilayah (
            kode_wilayah TEXT PRIMARY KEY, level TEXT, parent_kode TEXT, jenis_daerah TEXT,
            pulau TEXT, provinsi TEXT, kab_kota TEXT, kecamatan TEXT, kelurahan TEXT, jumlah_penduduk INTEGER
        )
    """)
    cur.executemany(
        "INSERT INTO master_wilayah VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(w["kode_wilayah"], w["level"], w["parent_kode"], w["jenis_daerah"], w["pulau"], w["provinsi"], w["kab_kota"], w["kecamatan"], w["kelurahan"], penduduk_map.get(w["kode_wilayah"], 0)) for w in wilayah_rows]
    )

    cur.execute("CREATE TABLE master_taksonomi (kode_kat TEXT PRIMARY KEY, sektor TEXT, kategori TEXT, sub_kategori TEXT, skala_default TEXT)")
    cur.executemany(
        "INSERT INTO master_taksonomi VALUES (?,?,?,?,?)",
        [(t["kode_kat"], t["sektor"], t["kategori"], t["sub_kategori"], t["skala_default"]) for t in TAKSONOMI]
    )

    cur.execute("""
        CREATE TABLE entitas_objek (
            id INTEGER PRIMARY KEY, kode_wilayah TEXT, kode_kat TEXT, nama_entitas TEXT,
            skala TEXT, jumlah_unit INTEGER, status TEXT, tahun INTEGER, sumber TEXT
        )
    """)
    cur.executemany("INSERT INTO entitas_objek VALUES (?,?,?,?,?,?,?,?,?)", entitas)
    cur.execute("CREATE INDEX idx_ent_wil ON entitas_objek(kode_wilayah)")
    cur.execute("CREATE INDEX idx_ent_kat ON entitas_objek(kode_kat)")

    cur.execute("""
        CREATE TABLE agregat_hierarki (
            pulau TEXT, provinsi TEXT, kab_kota TEXT, kecamatan TEXT, kelurahan TEXT,
            sektor TEXT, kategori TEXT, sub_kategori TEXT, skala TEXT,
            total_objek INTEGER, total_unit INTEGER
        )
    """)

    wil_levels = [
        ("'INDONESIA'", "'SEMUA'", "'SEMUA'", "'SEMUA'", "'SEMUA'", "1=1"),
        ("w.pulau", "'SEMUA'", "'SEMUA'", "'SEMUA'", "'SEMUA'", "w.pulau IS NOT NULL"),
        ("w.pulau", "w.provinsi", "'SEMUA'", "'SEMUA'", "'SEMUA'", "w.provinsi IS NOT NULL"),
        ("w.pulau", "w.provinsi", "w.kab_kota", "'SEMUA'", "'SEMUA'", "w.kab_kota IS NOT NULL"),
        ("w.pulau", "w.provinsi", "w.kab_kota", "w.kecamatan", "'SEMUA'", "w.kecamatan IS NOT NULL"),
        ("w.pulau", "w.provinsi", "w.kab_kota", "w.kecamatan", "w.kelurahan", "w.kelurahan IS NOT NULL")
    ]
    kat_levels = [
        ("'SEMUA_SEKTOR'", "'SEMUA_KATEGORI'", "'SEMUA_SUB'", "'SEMUA_SKALA'"),
        ("t.sektor", "'SEMUA_KATEGORI'", "'SEMUA_SUB'", "'SEMUA_SKALA'"),
        ("t.sektor", "t.kategori", "'SEMUA_SUB'", "'SEMUA_SKALA'"),
        ("t.sektor", "t.kategori", "t.sub_kategori", "'SEMUA_SKALA'"),
        ("t.sektor", "t.kategori", "t.sub_kategori", "e.skala")
    ]

    for wp, wpr, wk, wkc, wkl, w_cond in wil_levels:
        for ks, kk, ksub, ksk in kat_levels:
            grp = [x for x in [wp, wpr, wk, wkc, wkl, ks, kk, ksub, ksk] if not x.startswith("'")]
            grp_sql = ("GROUP BY " + ", ".join(grp)) if grp else ""
            cur.execute(f"""
                INSERT INTO agregat_hierarki
                SELECT {wp}, {wpr}, {wk}, {wkc}, {wkl}, {ks}, {kk}, {ksub}, {ksk},
                       COUNT(*), COALESCE(SUM(e.jumlah_unit), 0)
                FROM entitas_objek e
                JOIN master_wilayah w ON e.kode_wilayah = w.kode_wilayah
                JOIN master_taksonomi t ON e.kode_kat = t.kode_kat
                WHERE {w_cond}
                {grp_sql}
            """)

    con.commit()

    print("\n=== LAPORAN TERKALIBRASI: PER KOTA/KAB -> SEKTOR -> SUB-KATEGORI ===")
    for r in cur.execute("""
        SELECT kab_kota, sektor, kategori, sub_kategori, total_objek, total_unit
        FROM agregat_hierarki
        WHERE kab_kota != 'SEMUA' AND kecamatan = 'SEMUA'
          AND sektor != 'SEMUA_SEKTOR' AND sub_kategori != 'SEMUA_SUB' AND skala = 'SEMUA_SKALA'
        ORDER BY kab_kota, total_unit DESC
    """):
        print(f"  [{r[0]}] {r[1]} -> {r[2]} -> {r[3]}: {r[4]} catatan | {r[5]:,} unit")

    print("\n=== REKAP LEVEL SEKTOR NASIONAL (INDONESIA) ===")
    for r in cur.execute("""
        SELECT sektor, total_objek, total_unit
        FROM agregat_hierarki
        WHERE pulau = 'INDONESIA' AND sektor != 'SEMUA_SEKTOR' AND kategori = 'SEMUA_KATEGORI'
        ORDER BY total_unit DESC
    """):
        print(f"  • {r[0]}: {r[1]} catatan | {r[2]:,} unit")

    cur.row_factory = sqlite3.Row
    stats = [dict(r) for r in cur.execute("SELECT * FROM agregat_hierarki WHERE total_unit > 0 ORDER BY total_unit DESC LIMIT 400")]
    with open("data_olap/niti_hirarki_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Kalibrasi Selesai! Database: {DB_PATH} | niti_hirarki_stats.json ({len(stats)} baris agregat)")
    con.close()

if __name__ == "__main__":
    main()
