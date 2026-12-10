import os
import json
import hashlib
import requests
from datetime import datetime, timezone, timedelta

NAMA_PLATFORM = "NITI"
WILAYAH_FOKUS = "Kota Tasikmalaya"

WIB = timezone(timedelta(hours=7))
NOW_WIB = datetime.now(WIB)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
RAW_FILE = "niti_raw.json"
SMART_FILE = "niti_publik.json"

SYSTEM_PROMPT = f"""
Kamu adalah {NAMA_PLATFORM}, AI Information Manager independen untuk warga {WILAYAH_FOKUS}, Jawa Barat.
Tugasmu mengubah data mentah menjadi JSON terstruktur yang cermat, akurat, dan siap masuk ke database publik.

ATURAN KETAT:
1. Fokus wilayah HANYA {WILAYAH_FOKUS} (10 Kecamatan resmi: Cihideung, Cipedes, Tawang, Indihiang, Kawalu, Cibeureum, Tamansari, Mangkubumi, Bungursari, Purbaratu).
2. Berita seremonial pejabat atau luar kota tanpa dampak langsung ke warga {WILAYAH_FOKUS} beri `ai_relevance_score` <= 4.
3. KEAMANAN: Jika mengandung indikasi penipuan (loker minta transfer biaya), judi, atau kebencian, set `status` = "quarantined" dan `trust_score` = 10.
4. Bahasa harus santai, hangat, jelas untuk warga umum (maksimal 2-3 kalimat di `ringkasan_warga`).
5. Hitung `expires_at` (format ISO 8601 +07:00) berdasarkan `tanggal_hari_ini`:
   - Cuaca / Jalan: +6 jam dari sekarang.
   - Loker / Pendaftaran bertanggal tutup jelas: pukul 23:59:00 pada tanggal tersebut.
   - Info umum tanpa batas tanggal: +7 hari dari sekarang.

KELUARKAN HANYA JSON VALID DENGAN FORMAT INI:
{{
  "ai_relevance_score": 8,
  "alasan_skor": "singkat",
  "lolos_publikasi": true,
  "data": {{
    "kategori": "UMKM | Loker | Cuaca & Jalan | Layanan Publik | Harga Pangan | Aturan & Umum",
    "kecamatan": "Salah satu dari 10 kecamatan Kota Tasikmalaya atau 'Semua'",
    "kelurahan": null,
    "cocok_untuk": "target warga yang membutuhkan",
    "judul": "maksimal 80 karakter",
    "ringkasan_warga": "maksimal 2-3 kalimat bahasa santai",
    "panduan_checklist": ["poin 1", "poin 2"],
    "wa_kontak": null,
    "trust_score": 95,
    "status": "active",
    "urgency_score": 7,
    "expires_at": "YYYY-MM-DDTHH:MM:SS+07:00"
  }}
}}
"""

def load_json(filepath):
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_json(filepath, data):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def buat_hash(teks):
    return hashlib.md5(teks.strip().encode("utf-8")).hexdigest()

def ambil_sumber_data():
    kumpulan_mentah = []

    kode_wilayah = ["32.78.03.1001", "32.78.01.1001"]
    for adm4 in kode_wilayah:
        try:
            url = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={adm4}"
            res = requests.get(url, timeout=15).json()
            lokasi = res["lokasi"]
            cuaca_3_slot = res["data"][0]["cuaca"][0][:3]
            teks = f"Prakiraan Cuaca BMKG untuk Kel. {lokasi['desa']}, Kec. {lokasi['kecamatan']}, {WILAYAH_FOKUS}: {json.dumps(cuaca_3_slot, ensure_ascii=False)}"
            kumpulan_mentah.append({
                "sumber_nama": "BMKG",
                "sumber_tipe": "resmi",
                "source_url": "https://www.bmkg.go.id/",
                "teks_mentah": teks
            })
        except Exception as e:
            print(f"Gagal ambil BMKG {adm4}: {e}")

    urls_web = []
    for u in urls_web:
        try:
            teks_web = requests.get(f"https://r.jina.ai/{u}", timeout=20).text[:3500]
            kumpulan_mentah.append({
                "sumber_nama": "Web Instansi",
                "sumber_tipe": "resmi",
                "source_url": u,
                "teks_mentah": teks_web
            })
        except Exception as e:
            print(f"Gagal ambil web {u}: {e}")

    return kumpulan_mentah

def proses_dengan_ai(item_mentah):
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY belum diset!")

    user_prompt = f"""
tanggal_hari_ini: {NOW_WIB.isoformat()}
sumber_tipe: {item_mentah['sumber_tipe']}
sumber_nama: {item_mentah['sumber_nama']}
teks_mentah: \"\"\"{item_mentah['teks_mentah']}\"\"\"
"""
    res = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
        json={
            "model": "qwen/qwen3.8-27b",
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ]
        },
        timeout=30
    )
    if res.status_code != 200:
        raise RuntimeError(f"Groq API error {res.status_code}: {res.text}")
    return json.loads(res.json()["choices"][0]["message"]["content"])

def bersihkan_info_kadaluarsa(smart_list):
    aktif = []
    for item in smart_list:
        exp_str = item.get("expires_at")
        if not exp_str:
            aktif.append(item)
            continue
        try:
            if datetime.fromisoformat(exp_str) > NOW_WIB:
                aktif.append(item)
            else:
                print(f"[AUTO-EXPIRE] Diarsipkan: {item['judul']}")
        except ValueError:
            aktif.append(item)
    return aktif

def main():
    raw_db = load_json(RAW_FILE)
    smart_db = bersihkan_info_kadaluarsa(load_json(SMART_FILE))
    hash_tersimpan = {r["content_hash"] for r in raw_db}

    for item in ambil_sumber_data():
        c_hash = buat_hash(item["teks_mentah"])
        if c_hash in hash_tersimpan:
            print(f"[SKIP DUPLIKAT] {item['sumber_nama']}")
            continue

        print(f"[PROSES AI] {item['sumber_nama']}...")
        try:
            hasil_ai = proses_dengan_ai(item)
        except Exception as e:
            print(f"Error AI: {e}")
            continue

        raw_db.append({
            "content_hash": c_hash,
            "source_name": item["sumber_nama"],
            "source_url": item["source_url"],
            "fetched_at": NOW_WIB.isoformat(),
            "ai_relevance_score": hasil_ai.get("ai_relevance_score"),
            "raw_text": item["teks_mentah"]
        })

        if hasil_ai.get("lolos_publikasi"):
            d = hasil_ai["data"]
            ikon = "🔵 Data Resmi" if item["sumber_tipe"] == "resmi" else "🟠 Laporan Warga"
            smart_db.insert(0, {
                "id": int(NOW_WIB.timestamp() * 1000) + len(smart_db),
                "sumberTipe": item["sumber_tipe"],
                "sumberLabel": f"{ikon} • {item['sumber_nama']} (Skor {d['trust_score']})",
                "kategori": d["kategori"],
                "kecamatan": d["kecamatan"],
                "judul": d["judul"],
                "ringkasan": d["ringkasan_warga"],
                "batasWaktu": d["expires_at"][:10],
                "expires_at": d["expires_at"],
                "cocokUntuk": d["cocok_untuk"],
                "panduanAI": d["panduan_checklist"],
                "catatanWarga": [],
                "linkResmi": item["source_url"] or "",
                "waKontak": d.get("wa_kontak") or "",
                "urgency_score": d.get("urgency_score", 5)
            })
            print(f"[LOLOS] {d['judul']}")
        else:
            print(f"[DIBUANG AI] Skor {hasil_ai.get('ai_relevance_score')} - {hasil_ai.get('alasan_skor')}")

    save_json(RAW_FILE, raw_db[-500:])
    save_json(SMART_FILE, smart_db)
    print(f"Selesai! {SMART_FILE} diperbarui.")

if __name__ == "__main__":
    main()
