import os
import re
import json
import time
import hashlib
import requests
from datetime import datetime, timezone, timedelta

NAMA_PLATFORM = "NITI"
WILAYAH_FOKUS = "Kota Tasikmalaya"

WIB = timezone(timedelta(hours=7))
NOW_WIB = datetime.now(WIB)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
APPS_SCRIPT_URL = os.environ.get("APPS_SCRIPT_URL", "")

RAW_FILE = "niti_raw.json"
SMART_FILE = "niti_publik.json"

KECAMATAN_ADM4 = {
    "Cihideung": "32.78.01.1001",
    "Cipedes": "32.78.02.1001",
    "Tawang": "32.78.03.1001",
    "Indihiang": "32.78.04.1003",
    "Kawalu": "32.78.05.1001",
    "Cibeureum": "32.78.06.1005",
    "Tamansari": "32.78.07.1001",
    "Mangkubumi": "32.78.08.1001",
    "Bungursari": "32.78.09.1001",
    "Purbaratu": "32.78.10.1001"
}

STOPWORDS = {
    "dan", "di", "ke", "dari", "via", "yang", "untuk", "dengan", "ini", "itu",
    "atau", "pada", "dalam", "ada", "bisa", "agar", "secara", "kota", "tasik",
    "tasikmalaya", "info", "informasi", "pengumuman", "resmi", "melalui", "warga",
    "urus", "akses", "aplikasi", "layanan", "siap", "hari", "semua", "seluruh"
}

PROMPT_EKSTRAK = f"""
Kamu adalah {NAMA_PLATFORM}, AI Information Manager independen untuk warga {WILAYAH_FOKUS}, Jawa Barat.
Dari teks mentah yang diberikan, ekstrak maksimal 3 informasi paling penting yang berdampak langsung bagi warga {WILAYAH_FOKUS}.

ATURAN KETAT:
1. Fokus wilayah HANYA {WILAYAH_FOKUS} (10 Kecamatan: Cihideung, Cipedes, Tawang, Indihiang, Kawalu, Cibeureum, Tamansari, Mangkubumi, Bungursari, Purbaratu).
2. Abaikan menu navigasi website, ucapan selamat, atau berita seremonial pejabat tanpa manfaat konkret bagi warga (jangan masukkan ke `items`).
3. Jika dalam 1 halaman ada beberapa layanan dari aplikasi/program yang SAMA (misal beberapa fitur Tasikhub), GABUNGKAN menjadi 1 item saja yang lengkap.
4. Untuk cuaca 10 kecamatan: gabungkan menjadi 1 ringkasan kota ('Semua') + maksimal 1-2 kartu peringatan khusus kecamatan yang berpotensi hujan sedang/lebat/petir.
5. Untuk data harga komoditas atau pengadaan LPSE: rangkum poin paling relevan bagi rumah tangga atau UMKM/vendor lokal.
6. KEAMANAN: Jika kiriman warga mengandung penipuan (loker minta transfer biaya), judi, atau kebencian, set `status` = "quarantined" dan `trust_score` = 10.
7. Bahasa santai, hangat, jelas (maksimal 2-3 kalimat di `ringkasan_warga`).
8. Hitung `expires_at` (ISO 8601 +07:00) dari `tanggal_hari_ini`:
   - Cuaca / Jalan: +8 jam.
   - Loker / Acara bertanggal jelas: pukul 23:59:00 pada tanggal tutup tersebut (jika tanggal sudah lewat, abaikan itemnya).
   - Pengumuman / Layanan umum / Harga: +7 hari dari sekarang.

KELUARKAN HANYA JSON VALID:
{{
  "items": [
    {{
      "ai_relevance_score": 8,
      "kategori": "UMKM | Loker | Cuaca & Jalan | Layanan Publik | Harga Pangan | Aturan & Umum",
      "kecamatan": "Salah satu dari 10 kecamatan atau 'Semua'",
      "cocok_untuk": "target warga yang paling butuh info ini",
      "judul": "maksimal 80 karakter",
      "ringkasan_warga": "maksimal 2-3 kalimat bahasa santai + detail penting",
      "panduan_checklist": ["poin aksi 1", "poin aksi 2"],
      "wa_kontak": null,
      "trust_score": 95,
      "status": "active",
      "urgency_score": 7,
      "expires_at": "YYYY-MM-DDTHH:MM:SS+07:00"
    }}
  ]
}}
"""

PROMPT_MERGER = """
Kamu adalah AI Editor "NITI" Kota Tasikmalaya. Bandingkan `info_lama` dan `info_baru` yang berpotensi membahas hal sama.
Tentukan keputusannya:
- "DUPLIKAT_IDENTIK": Sama persis tanpa fakta baru.
- "UPDATE_KONDISI": Topik/program/aplikasi/kejadian sama dan membawa detail tambahan atau pembaruan. Gabungkan poin ringkasan dan panduan checklist keduanya agar menjadi 1 kartu lengkap!
- "BEDA_TOPIK": Ternyata topik berbeda.

KELUARKAN HANYA JSON VALID:
{
  "keputusan": "DUPLIKAT_IDENTIK | UPDATE_KONDISI | BEDA_TOPIK",
  "ringkasan_terbaru": "gabungan ringkasan lama + baru (maks 3 kalimat) jika UPDATE_KONDISI, selain itu null",
  "checklist_terbaru": ["gabungan poin aksi lama + baru jika UPDATE_KONDISI"],
  "log_update_singkat": "string misal '[Update] Ditambahkan detail tambahan dari sumber terkait.' jika UPDATE_KONDISI, selain itu null"
}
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

def bersihkan_token(teks):
    bersih = re.sub(r"[^a-z0-9\s]", " ", (teks or "").lower())
    return {w for w in bersih.split() if len(w) > 2 and w not in STOPWORDS}

def bersihkan_teks_web(teks):
    """Buang gambar markdown, URL panjang, dan baris menu pendek agar hemat 75% token"""
    teks = re.sub(r"\[!\[.*?\]\(.*?\)\]\(.*?\)", " ", teks)
    teks = re.sub(r"!\[.*?\]\(.*?\)", " ", teks)
    teks = re.sub(r"\[([^\]]+)\]\(https?://[^\)]+\)", r"\1", teks)
    teks = re.sub(r"https?://\S+", "", teks)
    baris_bersih = []
    for b in teks.splitlines():
        b = re.sub(r"\s+", " ", b).strip(" *|-")
        if len(b) > 15 and not b.lower().startswith(("title:", "url source:", "markdown content:")):
            baris_bersih.append(b)
    return "\n".join(baris_bersih)[:5000]

def panggil_groq(system_prompt, user_prompt):
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY belum diset!")
    for percobaan in range(1, 4):
        res = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json={
                "model": "qwen/qwen3.8-27b",
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ]
            },
            timeout=45
        )
        if res.status_code == 200:
            return json.loads(res.json()["choices"][0]["message"]["content"])
        if res.status_code == 429 and percobaan < 3:
            print(f"[RATE LIMIT 429] Tunggu 22 detik lalu ulangi (percobaan {percobaan})...")
            time.sleep(22)
            continue
        raise RuntimeError(f"Groq API error {res.status_code}: {res.text}")

def ambil_bmkg_10_kecamatan():
    ringkasan_cuaca = []
    for kec, adm4 in KECAMATAN_ADM4.items():
        try:
            url = f"https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={adm4}"
            res = requests.get(url, timeout=12).json()
            slot = res["data"][0]["cuaca"][0][:3]
            info_singkat = [f"{s.get('local_datetime','')[-8:-3]}: {s.get('weather_desc','')} ({s.get('t','')}C)" for s in slot]
            ringkasan_cuaca.append(f"- Kec. {kec}: " + ", ".join(info_singkat))
            time.sleep(1.1)
        except Exception as e:
            print(f"Gagal ambil BMKG {kec}: {e}")
    if not ringkasan_cuaca:
        return None
    return {
        "sumber_nama": "BMKG (10 Kec)",
        "sumber_tipe": "resmi",
        "source_url": "https://www.bmkg.go.id/",
        "teks_mentah": f"Prakiraan Cuaca BMKG 10 Kecamatan {WILAYAH_FOKUS}:\n" + "\n".join(ringkasan_cuaca)
    }

def ambil_sumber_web():
    hasil = []
    target_web = [
        ("Pengumuman Pemkot Tasik", "https://portal.tasikmalayakota.go.id/index.php/q/pengumuman"),
        ("Komoditas Pasar Tasik", "https://portal.tasikmalayakota.go.id/index.php/q/komoditas"),
        ("LPSE Pengadaan Tasik", "https://lpse.tasikmalayakota.go.id/"),
        ("Diskominfo Tasik", "https://diskominfo.tasikmalayakota.go.id/"),
        ("DKP3 Pangan Tasik", "https://dkp3.tasikmalayakota.go.id/")
    ]
    for nama, url in target_web:
        try:
            r = requests.get(f"https://r.jina.ai/{url}", timeout=25)
            teks_bersih = bersihkan_teks_web(r.text)
            if r.status_code == 200 and len(teks_bersih) > 120:
                hasil.append({
                    "sumber_nama": nama,
                    "sumber_tipe": "resmi",
                    "source_url": url,
                    "teks_mentah": teks_bersih
                })
            time.sleep(1.2)
        except Exception as e:
            print(f"Skip web {nama}: {e}")
    return hasil

def ambil_inbox_warga():
    if not APPS_SCRIPT_URL:
        return []
    try:
        res = requests.get(f"{APPS_SCRIPT_URL}?action=ambil_pending", timeout=20).json()
        return res.get("items", [])
    except Exception as e:
        print(f"Skip inbox warga: {e}")
        return []

def tandai_inbox_selesai(row_ids):
    if not APPS_SCRIPT_URL or not row_ids:
        return
    try:
        requests.post(
            APPS_SCRIPT_URL,
            data=json.dumps({"action": "tandai_selesai", "rows": row_ids}),
            headers={"Content-Type": "text/plain"},
            timeout=15
        )
    except Exception as e:
        print(f"Gagal update status sheet: {e}")

def cari_kandidat_mirip(item_baru, smart_db):
    token_baru = bersihkan_token(item_baru.get("judul", "") + " " + item_baru.get("ringkasan_warga", ""))
    if not token_baru:
        return None, None
    for idx, lama in enumerate(smart_db):
        if lama.get("kecamatan") not in (item_baru.get("kecamatan"), "Semua") and item_baru.get("kecamatan") != "Semua":
            continue
        token_lama = bersihkan_token(lama.get("judul", "") + " " + lama.get("ringkasan", ""))
        if not token_lama:
            continue
        irisan = len(token_baru & token_lama)
        skor = irisan / min(len(token_baru), len(token_lama))
        if skor >= 0.35 or (irisan >= 2 and any(len(w) >= 7 for w in (token_baru & token_lama))):
            return idx, lama
    return None, None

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

    kumpulan_mentah = []
    bmkg_item = ambil_bmkg_10_kecamatan()
    if bmkg_item:
        kumpulan_mentah.append(bmkg_item)
    kumpulan_mentah.extend(ambil_sumber_web())

    inbox_items = ambil_inbox_warga()
    processed_rows = []
    for w in inbox_items:
        kumpulan_mentah.append({
            "sumber_nama": "Warga Tasik",
            "sumber_tipe": "warga",
            "source_url": "",
            "row_id": w.get("row"),
            "teks_mentah": f"Kategori: {w.get('kategori')} | Kecamatan: {w.get('kecamatan')} | Judul: {w.get('judul')} | Isi: {w.get('isi')} | WA: {w.get('wa')}"
        })

    for idx_src, item in enumerate(kumpulan_mentah):
        c_hash = buat_hash(item["teks_mentah"])
        if c_hash in hash_tersimpan:
            print(f"[SKIP DUPLIKAT MENTAH] {item['sumber_nama']}")
            if item.get("row_id"):
                processed_rows.append(item["row_id"])
            continue

        print(f"[PROSES AI] {item['sumber_nama']} ({len(item['teks_mentah'])} chars)...")
        try:
            user_prompt = f"tanggal_hari_ini: {NOW_WIB.isoformat()}\nsumber_tipe: {item['sumber_tipe']}\nsumber_nama: {item['sumber_nama']}\nteks_mentah:\n\"\"\"{item['teks_mentah']}\"\"\""
            hasil_ai = panggil_groq(PROMPT_EKSTRAK, user_prompt)
            if idx_src < len(kumpulan_mentah) - 1:
                time.sleep(16)  # Jeda aman agar token per menit Groq Free Tier tidak jebol
        except Exception as e:
            print(f"Error AI ekstrak ({item['sumber_nama']}): {e}")
            continue

        raw_db.append({
            "content_hash": c_hash,
            "source_name": item["sumber_nama"],
            "source_url": item["source_url"],
            "fetched_at": NOW_WIB.isoformat(),
            "raw_text": item["teks_mentah"][:1200]
        })
        if item.get("row_id"):
            processed_rows.append(item["row_id"])

        for d in hasil_ai.get("items", []):
            if d.get("ai_relevance_score", 0) < 6 or d.get("status") == "quarantined":
                print(f"[DISARING/KARANTINA] {d.get('judul')} (skor {d.get('ai_relevance_score')})")
                continue

            idx_lama, info_lama = cari_kandidat_mirip(d, smart_db)
            if info_lama is not None:
                try:
                    m_prompt = f"info_lama: {json.dumps({'judul': info_lama['judul'], 'ringkasan': info_lama['ringkasan'], 'checklist': info_lama.get('panduanAI', [])}, ensure_ascii=False)}\ninfo_baru: {json.dumps(d, ensure_ascii=False)}"
                    keputusan = panggil_groq(PROMPT_MERGER, m_prompt)
                    time.sleep(3)
                    if keputusan.get("keputusan") == "DUPLIKAT_IDENTIK":
                        print(f"[SMART MERGE: SKIP] {d['judul']}")
                        continue
                    elif keputusan.get("keputusan") == "UPDATE_KONDISI":
                        if keputusan.get("ringkasan_terbaru"):
                            smart_db[idx_lama]["ringkasan"] = keputusan["ringkasan_terbaru"]
                        if keputusan.get("checklist_terbaru"):
                            smart_db[idx_lama]["panduanAI"] = keputusan["checklist_terbaru"]
                        if keputusan.get("log_update_singkat"):
                            smart_db[idx_lama].setdefault("catatanWarga", []).insert(0, keputusan["log_update_singkat"])
                        smart_db[idx_lama]["expires_at"] = d["expires_at"]
                        smart_db[idx_lama]["batasWaktu"] = d["expires_at"][:10]
                        print(f"[SMART MERGE: GABUNG] {info_lama['judul']} <- {d['judul']}")
                        continue
                except Exception as e:
                    print(f"Skip merger: {e}")

            trust = 95 if item["sumber_tipe"] == "resmi" else 55
            ikon = "🔵 Data Resmi" if item["sumber_tipe"] == "resmi" else "🟠 Laporan Warga"
            smart_db.insert(0, {
                "id": int(NOW_WIB.timestamp() * 1000) + len(smart_db),
                "sumberTipe": item["sumber_tipe"],
                "sumberLabel": f"{ikon} • {item['sumber_nama']} (Skor {trust})",
                "kategori": d.get("kategori", "Aturan & Umum"),
                "kecamatan": d.get("kecamatan", "Semua"),
                "judul": d["judul"],
                "ringkasan": d["ringkasan_warga"],
                "batasWaktu": d["expires_at"][:10],
                "expires_at": d["expires_at"],
                "cocokUntuk": d.get("cocok_untuk", "Warga Kota Tasikmalaya"),
                "panduanAI": d.get("panduan_checklist", []),
                "catatanWarga": [],
                "linkResmi": item["source_url"] or "",
                "waKontak": d.get("wa_kontak") or "",
                "urgency_score": d.get("urgency_score", 5)
            })
            print(f"[LOLOS] {d['judul']}")

    tandai_inbox_selesai(processed_rows)
    save_json(RAW_FILE, raw_db[-500:])
    save_json(SMART_FILE, smart_db[:80])
    print(f"Selesai! Total info aktif di {SMART_FILE}: {len(smart_db[:80])}")

if __name__ == "__main__":
    main()
