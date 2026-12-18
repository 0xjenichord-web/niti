const GITHUB_BASE = "https://0xjenichord-web.github.io/niti";

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type"
};

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", ...CORS_HEADERS }
  });
}

async function fetchJson(url, ttl = 30) {
  try {
    const res = await fetch(url + "?v=" + Math.floor(Date.now() / (ttl * 1000)), { cf: { cacheTtl: ttl } });
    if (res.ok) return await res.json();
  } catch (e) {}
  return null;
}

function jarakKm(la1, lo1, la2, lo2) {
  const R = 6371;
  const dLa = ((la2 - la1) * Math.PI) / 180;
  const dLo = ((lo2 - lo1) * Math.PI) / 180;
  const a = Math.sin(dLa / 2) ** 2 + Math.cos((la1 * Math.PI) / 180) * Math.cos((la2 * Math.PI) / 180) * Math.sin(dLo / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

async function callGroq(env, models, systemPrompt, userPrompt, temperature = 0.1) {
  let lastErr = "";
  for (const mdl of models) {
    const res = await fetch("https://api.groq.com/openai/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": `Bearer ${env.GROQ_API_KEY}` },
      body: JSON.stringify({
        model: mdl,
        response_format: { type: "json_object" },
        temperature,
        messages: [{ role: "system", content: systemPrompt }, { role: "user", content: userPrompt }]
      })
    });
    if (res.ok) {
      const data = await res.json();
      return JSON.parse(data.choices[0].message.content);
    }
    lastErr = `Groq ${res.status}: ${await res.text()}`;
    if (res.status !== 429) break;
  }
  throw new Error(lastErr);
}

const ROUTER_PROMPT = `Kamu adalah Intent Router untuk NITI (Platform Informasi Daerah Jawa Barat / Priangan Timur).
Tentukan TEPAT SATU intent berdasarkan pertanyaan user:
1. "INFO": Tanya berita, pengumuman, layanan digital (Super App, Tasikhub, PPID, SP4N-LAPOR), cuaca, harga pangan, loker, pelatihan, aturan/JDIH.
   Pilih taksonomi_id: INFO-CUACA | INFO-PANGAN | INFO-LAYANAN | INFO-ATURAN | INFO-LOKER | INFO-UMKM | ALL
2. "STATISTIK": Tanya angka jumlah/rekap/perbandingan penduduk, armada angkot, jumlah usaha UMKM, jumlah pabrik/pasar/objek wisata.
3. "LOKASI": Mencari tempat fisik terdekat atau di wilayah tertentu (apotek, klinik, rumah sakit, puskesmas, bengkel, kuliner/bakso/warung, kopi/kafe, toko/minimarket, mall, spbu, bank/atm, stasiun, terminal, bandara, pelabuhan, pasar, sekolah, masjid, kantor kelurahan/pemerintah).
   Pilih TEPAT SATU taksonomi_id:
   ENT-KES-APOTEK | ENT-KES-KLINIK | ENT-KES-RS | ENT-KES-PUSKESMAS | ENT-EKO-BENGKEL | ENT-EKO-KULINER | ENT-EKO-KOPI | ENT-EKO-TOKO | ENT-EKO-MALL | ENT-EKO-SPBU | ENT-EKO-BANK | ENT-EKO-PABRIK | ENT-TRN-STASIUN | ENT-TRN-TERMINAL | ENT-TRN-BANDARA | ENT-TRN-PELABUHAN | ENT-PEM-PASAR | ENT-PEM-KANTOR | ENT-SOS-SEKOLAH | ENT-SOS-IBADAH | ENT-SOS-WISATA | ENT-SOS-PERUMAHAN | UNCLEAR (jika user hanya bilang "lokasi terdekat" tanpa menyebut jenis tempat)
4. "UMUM": Tanya hal umum kota (wali kota, darurat 112, syarat SIM, sejarah, sapaan).

KELUARKAN HANYA JSON VALID:
{
  "intent": "INFO | STATISTIK | LOKASI | UMUM",
  "taksonomi_id": "kode di atas atau ALL",
  "kata_kunci": "2-4 kata inti pencarian",
  "wilayah_disebut": "nama kota/kab/kecamatan jika disebut di pertanyaan, atau null",
  "topik_stat": "Layanan Publik & SIM | Kuliner & Tempat | Pemerintahan & Aturan | UMKM & Usaha | Cuaca & Jalan | Transportasi"
}`;

async function catatTelemetri(env, kec, topikStat, isGap, pertanyaan, topikGap) {
  if (!env.NITI_KV) return;
  try {
    const stats = (await env.NITI_KV.get("stats:tasik", "json")) || { total: 0, terjawab: 0, gap: 0, topik: {}, kecamatan: {}, updated_at: null };
    stats.total = (stats.total || 0) + 1;
    if (isGap) stats.gap = (stats.gap || 0) + 1;
    else stats.terjawab = (stats.terjawab || 0) + 1;
    const tLabel = (topikStat || "Lainnya").split("|")[0].trim().slice(0, 40) || "Lainnya";
    stats.topik[tLabel] = (stats.topik[tLabel] || 0) + 1;
    stats.kecamatan[kec] = (stats.kecamatan[kec] || 0) + 1;
    stats.updated_at = new Date().toISOString();
    await env.NITI_KV.put("stats:tasik", JSON.stringify(stats));

    if (isGap) {
      const topik = (topikGap || pertanyaan).trim().slice(0, 80);
      const slug = topik.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50);
      const key = `gap:${slug || Date.now()}`;
      const existing = await env.NITI_KV.get(key, "json");
      await env.NITI_KV.put(key, JSON.stringify({
        topik, pertanyaan_terakhir: pertanyaan, kecamatan: kec,
        count: existing ? (existing.count || 1) + 1 : 1, last_asked: new Date().toISOString()
      }));
    }
  } catch (e) {}
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    // === 1. RUTE GAMBAR AI (Workers AI + Cache KV 7 Hari) ===
    if (request.method === "GET" && url.pathname === "/api/img") {
      if (!env.AI) return new Response("AI binding missing", { status: 404 });
      const id = (url.searchParams.get("id") || "0").replace(/[^a-zA-Z0-9_-]/g, "");
      const kat = url.searchParams.get("kat") || "Umum";
      const judul = (url.searchParams.get("q") || "").slice(0, 80);
      const cacheKey = `img:${id || kat}`;
      if (env.NITI_KV) {
        try {
          const cachedB64 = await env.NITI_KV.get(cacheKey);
          if (cachedB64) {
            return new Response(Uint8Array.from(atob(cachedB64), c => c.charCodeAt(0)), {
              headers: { "Content-Type": "image/jpeg", "Cache-Control": "public, max-age=604800", ...CORS_HEADERS }
            });
          }
        } catch (e) {}
      }
      const styleMap = {
        "Cuaca & Jalan": "modern clean editorial illustration of Indonesian tropical sky clouds rain and city street, soft teal tones, no text",
        "UMKM": "warm aesthetic modern photography style of Indonesian local craft workshop and small business products, no text",
        "Harga Pangan": "bright clean fresh Indonesian market vegetables rice chili baskets in morning light, editorial photo, no text",
        "Layanan Publik": "modern clean minimalist public service center digital counter friendly bright atmosphere, teal accents, no text",
        "Aturan & Umum": "clean minimalist modern Indonesian city hall architecture daylight photography style, no text",
        "Loker": "clean modern collaborative workspace desk laptop notebook bright minimal style, no text"
      };
      const prompt = `${styleMap[kat] || "modern clean minimalist Indonesian city editorial illustration"}, theme: ${judul || kat}, 16:9 framing, strictly no text, no letters`;
      try {
        const aiRes = await env.AI.run("@cf/black-forest-labs/flux-1-schnell", { prompt, steps: 4 });
        if (aiRes && aiRes.image) {
          if (env.NITI_KV) try { await env.NITI_KV.put(cacheKey, aiRes.image, { expirationTtl: 604800 }); } catch (e) {}
          return new Response(Uint8Array.from(atob(aiRes.image), c => c.charCodeAt(0)), {
            headers: { "Content-Type": "image/jpeg", "Cache-Control": "public, max-age=604800", ...CORS_HEADERS }
          });
        }
      } catch (e) {}
      return new Response("Image unavailable", { status: 404 });
    }

    // === 2. RUTE HEALTH & TELEMETRI ADMIN (NITI Studio) ===
    if (request.method === "GET" && (url.pathname === "/api/health" || url.pathname === "/api")) {
      return jsonResponse({
        status: "ok",
        service: "NITI v2 Intent Router + D1",
        groq_configured: Boolean(env.GROQ_API_KEY),
        kv_configured: Boolean(env.NITI_KV),
        db_configured: Boolean(env.DB)
      });
    }

    if (request.method === "GET" && (url.pathname === "/stats" || url.pathname === "/api/stats")) {
      if (!env.NITI_KV) return jsonResponse({ configured: false });
      const stats = (await env.NITI_KV.get("stats:tasik", "json")) || { total: 0, terjawab: 0, gap: 0, topik: {}, kecamatan: {}, updated_at: null };
      return jsonResponse({ configured: true, stats });
    }

    if (request.method === "GET" && url.pathname === "/api/visits") {
      if (!env.NITI_KV) return jsonResponse({ configured: false, today: 0, month: 0, total: 0 });
      const nowWIB = new Date(Date.now() + 7 * 3600000);
      const [t, m, tot] = await Promise.all([
        env.NITI_KV.get("visit:day:" + nowWIB.toISOString().slice(0, 10)),
        env.NITI_KV.get("visit:mon:" + nowWIB.toISOString().slice(0, 7)),
        env.NITI_KV.get("visit:total")
      ]);
      return jsonResponse({ configured: true, today: Number(t || 0), month: Number(m || 0), total: Number(tot || 0) });
    }

    if (request.method === "GET" && url.pathname === "/api/mitra-stats") {
      if (!env.NITI_KV) return jsonResponse({ configured: false, stats: {} });
      const list = await env.NITI_KV.list({ prefix: "mitra_hit:" });
      const stats = {};
      for (const k of list.keys.slice(0, 100)) stats[k.name.replace("mitra_hit:", "")] = Number(await env.NITI_KV.get(k.name) || 0);
      return jsonResponse({ configured: true, stats });
    }

    if (request.method === "GET" && (url.pathname === "/gaps" || url.pathname === "/api/gaps")) {
      if (!env.NITI_KV) return jsonResponse({ configured: false, items: [] });
      const list = await env.NITI_KV.list({ prefix: "gap:" });
      const items = [];
      for (const k of list.keys.slice(0, 50)) {
        const val = await env.NITI_KV.get(k.name, "json");
        if (val) items.push({ key: k.name, ...val });
      }
      items.sort((a, b) => (b.count || 1) - (a.count || 1));
      return jsonResponse({ configured: true, items });
    }

    if (request.method === "GET" && env.ASSETS) {
      return env.ASSETS.fetch(request);
    }

    if (request.method !== "POST") {
      return jsonResponse({ error: "Method not allowed" }, 405);
    }

    try {
      const rawBody = await request.text();
      const body = rawBody ? JSON.parse(rawBody) : {};

      if (url.pathname === "/api/visit" || body.action === "visit") {
        if (env.NITI_KV) {
          const nowWIB = new Date(Date.now() + 7 * 3600000);
          const dayKey = "visit:day:" + nowWIB.toISOString().slice(0, 10);
          const monKey = "visit:mon:" + nowWIB.toISOString().slice(0, 7);
          const [t, m, tot] = await Promise.all([env.NITI_KV.get(dayKey), env.NITI_KV.get(monKey), env.NITI_KV.get("visit:total")]);
          await Promise.all([
            env.NITI_KV.put(dayKey, String(Number(t || 0) + 1), { expirationTtl: 2592000 }),
            env.NITI_KV.put(monKey, String(Number(m || 0) + 1), { expirationTtl: 7776000 }),
            env.NITI_KV.put("visit:total", String(Number(tot || 0) + 1))
          ]);
        }
        return jsonResponse({ ok: true });
      }

      if (url.pathname === "/stats/reset" || url.pathname === "/api/stats/reset" || body.action === "reset_stats") {
        if (env.NITI_KV) await env.NITI_KV.delete("stats:tasik");
        return jsonResponse({ ok: true });
      }

      if (url.pathname === "/gaps/resolve" || url.pathname === "/api/gaps/resolve" || body.action === "resolve_gap") {
        if (env.NITI_KV && body.key) await env.NITI_KV.delete(body.key);
        return jsonResponse({ ok: true });
      }

      if (body.action !== "tanya_ai") {
        return jsonResponse({ ok: true });
      }

      if (!env.GROQ_API_KEY) {
        return jsonResponse({ jawaban_warga: "GROQ_API_KEY belum terpasang di Cloudflare.", kartu_tempat: [], kontak_ditemukan: [] });
      }

      const pertanyaan = (body.pertanyaan || "").trim();
      const kec = body.kecamatan || "Semua";
      const brain = (await fetchJson(`${GITHUB_BASE}/niti_brain.json`, 60)) || {
        model: "qwen/qwen3.8-27b", temperature: 0.15, kamus_kota: "Kota Tasikmalaya & Priangan Timur."
      };

      // === LANGKAH 1: PURE AI INTENT ROUTER ===
      const routerModels = ["openai/gpt-oss-20b", brain.model || "qwen/qwen3.8-27b", "openai/gpt-oss-120b"];
      const route = await callGroq(env, routerModels, ROUTER_PROMPT, `Wilayah aktif: ${kec}\nPertanyaan: "${pertanyaan}"`, 0.05);
      const intent = route.intent || "UMUM";
      const taxId = route.taksonomi_id || "ALL";
      const kwWords = (route.kata_kunci || pertanyaan).toLowerCase().split(/\s+/).filter(w => w.length > 2);

      // Tentukan koordinat pusat (GPS HP > master_wilayah D1 > default Tasik)
      let refLat = body.lat || -7.3274;
      let refLon = body.lon || 108.2207;
      let wilPrefix = "";
      const wilTarget = route.wilayah_disebut || (kec !== "Semua" ? kec : null);
      if (env.DB && wilTarget && wilTarget !== "Jawa Barat") {
        const wClean = wilTarget.replace(/^(kec\.|kab\.|kota)\s+/i, "").trim();
        const { results: wRows } = await env.DB.prepare(
          "SELECT wilayah_id, lat, lon FROM master_wilayah WHERE kab_kota LIKE ? OR kecamatan LIKE ? ORDER BY length(wilayah_id) ASC LIMIT 1"
        ).bind(`%${wClean}%`, `%${wClean}%`).all();
        if (wRows && wRows[0]) {
          wilPrefix = wRows[0].wilayah_id;
          if (!body.lat && wRows[0].lat && wRows[0].lon) {
            refLat = wRows[0].lat;
            refLon = wRows[0].lon;
          }
        }
      }

      // === LANGKAH 2: AMBIL HANYA 1 SUMBER DATA BERSIH SESUAI INTENT ===
      let dataKonteks = [];
      let kartuTempat = [];
      let mapsQuery = null;

      if (intent === "LOKASI") {
        if (taxId === "UNCLEAR" || !taxId.startsWith("ENT-")) {
          const klarifikasi = "Halo! Lokasi apa yang sedang Anda cari di sekitar Anda? Misalnya: **apotek**, **klinik**, **bengkel**, **kuliner/bakso**, **kopi**, **SPBU**, **stasiun**, atau **kantor kelurahan**?";
          return jsonResponse({ jawaban_warga: klarifikasi, kartu_tempat: [], kontak_ditemukan: [], maps_query: null, is_demand_gap: false });
        }

        const todayWIB = new Date(Date.now() + 7 * 3600000).toISOString().slice(0, 10);

        // Ambil Mitra terbaru dari JSON + D1 entitas sesuai taksonomi_id baku!
        const mitraJson = (await fetchJson(`${GITHUB_BASE}/niti_mitra.json`, 30)) || [];
        const mitraAktif = mitraJson.filter(m => {
          if (String(m.status || "").toUpperCase() !== "AKTIF") return false;
          if (m.aktif_sampai && m.aktif_sampai < todayWIB) return false;
          if (wilPrefix && wilTarget && !`${m.daerah} ${m.kecamatan}`.toLowerCase().includes(wilTarget.replace(/^(kec\.|kab\.|kota)\s+/i, "").toLowerCase())) return false;
          // Cocokkan kategori mitra dengan taxId
          const mKat = `${m.kategori} ${(m.kata_kunci || []).join(" ")}`.toLowerCase();
          if (taxId === "ENT-EKO-KULINER" && /(kuliner|makan|bakso|baso|tutug|warung|soto|sate)/.test(mKat)) return true;
          if (taxId === "ENT-KES-APOTEK" && /apotek|apotik/.test(mKat)) return true;
          if (taxId === "ENT-EKO-BENGKEL" && /bengkel|servis/.test(mKat)) return true;
          return m.taksonomi_id === taxId;
        });

        for (const m of mitraAktif.slice(0, 2)) {
          kartuTempat.push({
            nama: m.nama, tipe: "mitra", sub: m.menu_harga || m.kategori,
            alamat: m.alamat, jam: m.jam_buka || "", jarak_km: null,
            wa: m.wa || "", telp: "",
            maps_url: m.maps_url || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(m.alamat || m.nama)}`
          });
          if (env.NITI_KV) {
            try {
              const kh = `mitra_hit:${m.id}`;
              await env.NITI_KV.put(kh, String(Number((await env.NITI_KV.get(kh)) || 0) + 1));
            } catch (e) {}
          }
        }

        if (env.DB) {
          let sql = "SELECT nama, alamat, detail_layanan, telp, wa, maps_url, la, lo, trust_tier FROM entitas WHERE status = 'AKTIF' AND taksonomi_id = ? AND la IS NOT NULL";
          const binds = [taxId];
          if (wilPrefix) {
            sql += " AND wilayah_id LIKE ?";
            binds.push(`${wilPrefix}%`);
          }
          const { results: entRows } = await env.DB.prepare(sql).bind(...binds).all();
          const sorted = (entRows || [])
            .filter(r => r.trust_tier !== "TIER_2_MITRA")
            .map(r => ({ ...r, jarak_km: Number(jarakKm(refLat, refLon, r.la, r.lo).toFixed(1)) }))
            .filter(r => r.jarak_km <= 8.0)
            .sort((a, b) => a.jarak_km - b.jarak_km);

          const dekat = sorted.filter(x => x.jarak_km <= 3.5);
          const pilihan = (dekat.length >= 2 ? dekat : sorted).slice(0, 4);
          for (const p of pilihan) {
            kartuTempat.push({
              nama: p.nama, tipe: "peta", sub: taxId.replace("ENT-", "").split("-").pop().toLowerCase(),
              alamat: p.alamat || "Tasikmalaya", jam: "", jarak_km: p.jarak_km,
              wa: p.wa || "", telp: p.telp || "",
              maps_url: p.maps_url || `https://www.google.com/maps/search/?api=1&query=${p.la},${p.lo}`
            });
          }
        }

        if (kartuTempat.length === 0) {
          mapsQuery = `${route.kata_kunci || taxId.split("-").pop()} ${wilTarget || "Tasikmalaya"}`;
        }
        dataKonteks = kartuTempat;

      } else if (intent === "INFO") {
        // HANYA baca info_kota (D1 + fresh niti_publik.json) -> MUSTAHIL nyasar ke Peta/Toko!
        const publikJson = (await fetchJson(`${GITHUB_BASE}/niti_publik.json`, 60)) || [];
        const matchPub = publikJson.filter(x => {
          const t = `${x.judul} ${x.ringkasan} ${x.kategori}`.toLowerCase();
          return kwWords.some(wd => t.includes(wd)) || (taxId !== "ALL" && x.kategori && taxId.includes(x.kategori.split(" ")[0].toUpperCase()));
        }).slice(0, 4);
        dataKonteks = matchPub.map(x => ({ judul: x.judul, ringkasan: x.ringkasan, wilayah: x.kecamatan, panduan: x.panduanAI }));

        if (dataKonteks.length === 0 && env.DB) {
          const { results: infoRows } = await env.DB.prepare(
            "SELECT judul, ringkasan, panduan_json, status FROM info_kota WHERE taksonomi_id = ? ORDER BY created_at DESC LIMIT 4"
          ).bind(taxId).all();
          dataKonteks = infoRows || [];
        }

      } else if (intent === "STATISTIK") {
        if (env.DB) {
          const { results: agg } = await env.DB.prepare(
            "SELECT kab_kota, kecamatan, sektor, kategori, sub_kategori, skala, total_entitas, total_unit FROM agregat_olap WHERE (kab_kota LIKE ? OR ? = '') AND kecamatan = 'SEMUA' AND sub_kategori != 'SEMUA_SUB' ORDER BY total_unit DESC LIMIT 18"
          ).bind(`%${(wilTarget || "").replace(/^(kab\.|kota)\s+/i, "")}%`, wilTarget || "").all();
          const { results: pop } = await env.DB.prepare(
            "SELECT kab_kota, kecamatan, penduduk FROM master_wilayah WHERE penduduk > 0 ORDER BY penduduk DESC LIMIT 12"
          ).all();
          dataKonteks = { agregat_olap: agg || [], penduduk_kecamatan: pop || [] };
        }
        const od = (await fetchJson(`${GITHUB_BASE}/niti_opendata.json`, 300)) || [];
        const odMatch = od.filter(ds => kwWords.some(wd => ds.judul.toLowerCase().includes(wd))).slice(0, 1);
        if (odMatch.length) dataKonteks.opendata = odMatch[0];

      } else {
        // INTENT UMUM -> Kamus Kota
        dataKonteks = { kamus_kota: brain.kamus_kota };
      }

      // === LANGKAH 3: SINTESIS JAWABAN BERSIH ===
      let synthPrompt = `Kamu adalah "Si Niti", Asisten Informasi Daerah yang ramah dan akurat.
Jawablah HANYA berdasarkan DATA SUMBER di bawah ini (dilarang mengarang angka/alamat/nomor telepon!).
Jika data sumber kosong/tidak cukup untuk menjawab pertanyaan user, katakan dengan jujur belum tersedia dan set "is_demand_gap": true.
Keluarkan HANYA JSON valid: {"jawaban_warga": "string", "kontak_ditemukan": [], "is_demand_gap": false, "topik_celah_info": null}`;

      if (intent === "LOKASI" && kartuTempat.length > 0) {
        await catatTelemetri(env, kec, route.topik_stat || "Kuliner & Tempat", false, pertanyaan, null);
        return jsonResponse({
          jawaban_warga: `Berikut beberapa lokasi terdekat yang paling sesuai untuk Anda:`,
          kartu_tempat: kartuTempat,
          kontak_ditemukan: [],
          maps_query: null,
          is_demand_gap: false,
          topik_stat: route.topik_stat || "Kuliner & Tempat"
        });
      }

      const synthModels = [brain.model || "qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"];
      const synthUser = `Pertanyaan: "${pertanyaan}"\nNiat: ${intent} (${taxId})\nDATA SUMBER:\n${JSON.stringify(dataKonteks)}\n\nCatatan Kamus Tetap:\n${intent === "UMUM" || (intent === "LOKASI" && kartuTempat.length === 0) ? brain.kamus_kota : "(Gunakan DATA SUMBER di atas)"}`;
      const hasil = await callGroq(env, synthModels, synthPrompt, synthUser, brain.temperature ?? 0.15);
      hasil.kartu_tempat = kartuTempat;
      hasil.maps_query = mapsQuery;
      hasil.topik_stat = route.topik_stat || "Lainnya";
      if (!Array.isArray(hasil.kontak_ditemukan)) hasil.kontak_ditemukan = [];

      await catatTelemetri(env, kec, hasil.topik_stat, Boolean(hasil.is_demand_gap), pertanyaan, hasil.topik_celah_info);
      return jsonResponse(hasil);
    } catch (err) {
      return jsonResponse({
        jawaban_warga: "Maaf, sistem NITI sedang gangguan sebentar (" + err.message + ").",
        kartu_tempat: [], kontak_ditemukan: [], maps_query: null
      }, 200);
    }
  }
};
