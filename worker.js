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
    const res = await fetch(url + "?v=" + Math.floor(Date.now() / (ttl * 1000)), {
      cf: { cacheTtl: ttl }
    });
    if (res.ok) return await res.json();
  } catch (e) {}
  return null;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    // Gambar AI Otomatis per Kartu/Kategori (Workers AI + Cache KV 7 Hari)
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
            const bytes = Uint8Array.from(atob(cachedB64), c => c.charCodeAt(0));
            return new Response(bytes, {
              headers: { "Content-Type": "image/jpeg", "Cache-Control": "public, max-age=604800", ...CORS_HEADERS }
            });
          }
        } catch (e) {}
      }

      const styleMap = {
        "Cuaca & Jalan": "modern clean editorial illustration of Indonesian tropical sky clouds rain and city street, soft teal and blue tones, no text",
        "UMKM": "warm aesthetic modern photography style of Indonesian local artisan craft workshop and small business products, no text",
        "Harga Pangan": "bright clean fresh Indonesian market vegetables rice chili baskets in natural morning light, editorial photo, no text",
        "Layanan Publik": "modern clean minimalist public service center digital counter friendly bright atmosphere, teal accents, no text",
        "Aturan & Umum": "clean minimalist modern Indonesian city hall architecture and legal document aesthetic, daylight, no text",
        "Loker": "clean modern collaborative workspace desk laptop notebook bright minimal style, no text"
      };
      const baseStyle = styleMap[kat] || "modern clean minimalist Indonesian city editorial illustration, no text";
      const prompt = `${baseStyle}, theme: ${judul || kat}, crisp 16:9 framing, strictly no text, no letters, no watermark`;

      try {
        const aiRes = await env.AI.run("@cf/black-forest-labs/flux-1-schnell", { prompt, steps: 4 });
        if (aiRes && aiRes.image) {
          if (env.NITI_KV) {
            try { await env.NITI_KV.put(cacheKey, aiRes.image, { expirationTtl: 604800 }); } catch (e) {}
          }
          const bytes = Uint8Array.from(atob(aiRes.image), c => c.charCodeAt(0));
          return new Response(bytes, {
            headers: { "Content-Type": "image/jpeg", "Cache-Control": "public, max-age=604800", ...CORS_HEADERS }
          });
        }
      } catch (e) {}
      return new Response("Image unavailable", { status: 404 });
    }

    // Health check
    if (request.method === "GET" && (url.pathname === "/api/health" || url.pathname === "/api")) {
      return jsonResponse({
        status: "ok",
        service: "NITI API Worker",
        groq_configured: Boolean(env.GROQ_API_KEY),
        kv_configured: Boolean(env.NITI_KV)
      });
    }

    // Ambil daftar Demand Gaps dari Cloudflare KV (untuk NITI Studio)
    if (request.method === "GET" && (url.pathname === "/stats" || url.pathname === "/api/stats")) {
      if (!env.NITI_KV) return jsonResponse({ configured: false });
      const stats = (await env.NITI_KV.get("stats:tasik", "json")) || {
        total: 0, terjawab: 0, gap: 0, topik: {}, kecamatan: {}, updated_at: null
      };
      return jsonResponse({ configured: true, stats });
    }

    if (request.method === "GET" && url.pathname === "/api/visits") {
      if (!env.NITI_KV) return jsonResponse({ configured: false, today: 0, month: 0, total: 0 });
      const nowWIB = new Date(Date.now() + 7 * 3600000);
      const dayKey = "visit:day:" + nowWIB.toISOString().slice(0, 10);
      const monKey = "visit:mon:" + nowWIB.toISOString().slice(0, 7);
      const [t, m, tot] = await Promise.all([
        env.NITI_KV.get(dayKey),
        env.NITI_KV.get(monKey),
        env.NITI_KV.get("visit:total")
      ]);
      return jsonResponse({ configured: true, today: Number(t || 0), month: Number(m || 0), total: Number(tot || 0) });
    }

    if (request.method === "GET" && url.pathname === "/api/mitra-stats") {
      if (!env.NITI_KV) return jsonResponse({ configured: false, stats: {} });
      const list = await env.NITI_KV.list({ prefix: "mitra_hit:" });
      const stats = {};
      for (const k of list.keys.slice(0, 100)) {
        const val = await env.NITI_KV.get(k.name);
        stats[k.name.replace("mitra_hit:", "")] = Number(val || 0);
      }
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
          const [t, m, tot] = await Promise.all([
            env.NITI_KV.get(dayKey),
            env.NITI_KV.get(monKey),
            env.NITI_KV.get("visit:total")
          ]);
          await Promise.all([
            env.NITI_KV.put(dayKey, String(Number(t || 0) + 1), { expirationTtl: 2592000 }),
            env.NITI_KV.put(monKey, String(Number(m || 0) + 1), { expirationTtl: 7776000 }),
            env.NITI_KV.put("visit:total", String(Number(tot || 0) + 1))
          ]);
        }
        return jsonResponse({ ok: true });
      }

      // Tandai/hapus 1 celah info di KV
      if (url.pathname === "/stats/reset" || url.pathname === "/api/stats/reset" || body.action === "reset_stats") {
        if (env.NITI_KV) await env.NITI_KV.delete("stats:tasik");
        return jsonResponse({ ok: true });
      }

      if (url.pathname === "/gaps/resolve" || url.pathname === "/api/gaps/resolve" || body.action === "resolve_gap") {
        if (env.NITI_KV && body.key) await env.NITI_KV.delete(body.key);
        return jsonResponse({ ok: true });
      }

      if (body.action !== "tanya_ai") {
        return jsonResponse({ ok: true, pesan: "Mode kurasi terverifikasi aktif." });
      }

      if (!env.GROQ_API_KEY) {
        return jsonResponse({
          jawaban_warga: "GROQ_API_KEY belum dipasang di pengaturan Cloudflare Workers.",
          kontak_ditemukan: [], maps_query: null
        });
      }

      const brain = (await fetchJson(`${GITHUB_BASE}/niti_brain.json`, 30)) || {
        model: "qwen/qwen3.8-27b",
        temperature: 0.15,
        kamus_kota: "Kota Tasikmalaya, Jawa Barat.",
        system_prompt: 'Jawab ramah sesuai data. Keluarkan JSON: {"jawaban_warga":"","kontak_ditemukan":[],"maps_query":null,"is_demand_gap":false,"topik_celah_info":null}'
      };

      const pertanyaan = (body.pertanyaan || "").trim();
      const kec = body.kecamatan || "Semua";
      const historyText = (body.history || []).map(h => `${h.role}: ${h.text}`).join("\n");
      const kataPencarian = (pertanyaan + " " + (body.history || []).filter(h => h.role === "user").map(h => h.text).join(" ")).toLowerCase();
      const words = kataPencarian.split(/\s+/).filter(w => w.length > 2 && !["cari", "mana", "dimana", "yang", "ada", "infokan", "dekat", "sekitar", "saya", "atau", "tasikmalaya", "kota", "daftar", "apa"].includes(w));

      // 1. Konteks berita harian
      let konteks = body.konteks || [];
      if (konteks.length === 0) {
        const publik = (await fetchJson(`${GITHUB_BASE}/niti_publik.json`, 60)) || [];
        konteks = publik.filter(x => {
          const g = `${x.judul} ${x.ringkasan} ${x.kecamatan} ${x.kategori}`.toLowerCase();
          return words.some(w => g.includes(w));
        }).slice(0, 4).map(k => ({ judul: k.judul, kec: k.kecamatan, ringkasan: k.ringkasan, panduan: k.panduanAI }));
      }

      // 2. Konteks peta lokal
      let tempatPeta = Array.isArray(body.direktori_peta) ? body.direktori_peta : null;
      if (tempatPeta === null) {
        tempatPeta = [];
        const dir = (await fetchJson(`${GITHUB_BASE}/niti_direktori.json`, 120)) || [];
        let qNorm = kataPencarian;
        if (qNorm.includes("bakso")) qNorm += " baso";
        if (qNorm.includes("baso")) qNorm += " bakso";
        const dirWords = qNorm.split(/\s+/).filter(w => w.length > 2 && !["cari", "mana", "dimana", "yang", "ada", "infokan", "dekat", "terdekat", "sekitar", "saya", "atau", "tasikmalaya", "lokasi", "tempat", "alamat"].includes(w));
        tempatPeta = dir.filter(d => {
          const t = `${d.n} ${d.k} ${d.a}`.toLowerCase();
          return dirWords.some(wd => new RegExp("\\b" + wd + "\\b", "i").test(t));
        }).slice(0, 6).map(d => ({ nama: d.n, jenis: d.k, alamat: d.a, telp: d.t }));
      }

      // 3. Konteks Open Data HANYA diambil jika pertanyaan terkait statistik/data daerah
      const opendataCocok = [];
      const butuhOpenData = /(penduduk|jiwa|warga|angkot|trayek|armada|parkir|wisata|pengunjung|umkm|komoditas|puskesmas|data|jumlah|berapa|daftar|rekap)/i.test(kataPencarian);
      if (butuhOpenData) {
        const opendataAll = (await fetchJson(`${GITHUB_BASE}/niti_opendata.json`, 300)) || [];
        for (const ds of opendataAll) {
          const j = (ds.judul || "").toLowerCase();
          const matchJudul = words.some(wd => j.includes(wd));
          const matchRows = (ds.data || []).filter(r => {
            const s = JSON.stringify(r).toLowerCase();
            return (kec === "Semua" || s.includes(kec.toLowerCase())) && words.some(wd => s.includes(wd));
          });
          if (matchJudul || matchRows.length > 0) {
            opendataCocok.push({
              dataset: ds.judul,
              ringkasan_total: ds.ringkasan_total || null,
              baris: (matchRows.length > 0 ? matchRows : ds.data).slice(0, 8)
            });
          }
        }
      }

      // 4. Konteks Hasil Mesin Hitung Hierarkis (Indonesia -> Pulau -> Prov -> Kota -> Kec x Sektor -> Sub)
      const hirarkiAll = (await []) || [];
      const hirarkiCocok = hirarkiAll.filter(h => {
        const s = JSON.stringify(h).toLowerCase();
        if (kec !== "Semua" && !s.includes(kec.toLowerCase()) && h.pulau !== "INDONESIA") return false;
        return words.some(wd => s.includes(wd)) || /(sektor|pemerintah|swasta|bumn|umkm|jumlah|berapa|total|rekap|indonesia|jawa)/i.test(kataPencarian);
      }).slice(0, 18);

      // 2B. Mitra Terverifikasi NITI (Cek status AKTIF & tanggal aktif_sampai WIB)
      const mitraAll = (await fetchJson(`${GITHUB_BASE}/niti_mitra.json`, 30)) || [];
      const todayWIB = new Date(Date.now() + 7 * 3600000).toISOString().slice(0, 10);
      const mitraCocok = mitraAll.filter(m => {
        if (String(m.status || "").toUpperCase() !== "AKTIF") return false;
        if (m.aktif_sampai && m.aktif_sampai < todayWIB) return false;
        if (kec !== "Semua") {
          const wilGab = `${m.daerah || ""} ${m.kecamatan || ""} ${m.kelurahan || ""}`.toLowerCase();
          if (!wilGab.includes(kec.toLowerCase())) return false;
        }
        const mText = `${m.nama} ${m.kategori} ${(m.kata_kunci || []).join(" ")} ${m.alamat} ${m.menu_harga}`.toLowerCase();
        return words.some(wd => new RegExp("\\b" + wd.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "i").test(mText)) || (m.kata_kunci || []).some(kw => new RegExp("\\b" + kw.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "i").test(kataPencarian));
      }).slice(0, 4);

      if (mitraCocok.length > 0 && env.NITI_KV) {
        for (const mc of mitraCocok) {
          try {
            const kHit = `mitra_hit:${mc.id}`;
            const curHit = Number((await env.NITI_KV.get(kHit)) || 0);
            await env.NITI_KV.put(kHit, String(curHit + 1));
          } catch (e) {}
        }
      }

      const userMsg = `
Riwayat Obrolan:
${historyText || "(Belum ada)"}

Pertanyaan User (Kecamatan: ${kec}): "${pertanyaan}"
[1. Info Terkini NITI]: ${JSON.stringify(konteks)}
[2. Tempat Nyata Sekitar (Peta Kota Tasikmalaya)]: ${JSON.stringify(tempatPeta)}
[ATURAN TAMPILAN KETAT: Jika [2] atau [2B] ada datanya, DILARANG menulis daftar tempat/alamat bernomor di jawaban_warga! Tulis HANYA 1 kalimat pengantar singkat (maksimal 15 kata) karena kartu detail sudah otomatis tampil di bawahnya.]
[2B. Mitra Terverifikasi NITI (Jika ada dan relevan, PRIORITASKAN tampilkan dengan label '✓ Mitra Terverifikasi', sebutkan alamat lengkap/kelurahan/kecamatan, menu/harga, jam buka, dan WAJIB masukkan nama & wa ke kontak_ditemukan)]: ${JSON.stringify(mitraCocok)}
[3. Data Resmi Open Data Kota Tasikmalaya]: ${JSON.stringify(opendataCocok.slice(0, 1))}
[4. Kamus Fasilitas Kota]: ${(tempatPeta.length > 0 && !/(rs|rumah sakit|puskesmas|sim|darurat|walikota|mpp|bale kota|wisata|penduduk|angkot)/i.test(kataPencarian)) ? 'Kota Tasikmalaya & Priangan Timur (gunakan data [2] dan [2B]).' : brain.kamus_kota}
[5. Hasil Mesin Hitung Hierarkis NITI]: ${JSON.stringify(hirarkiCocok)}
`;

      const modelList = [...new Set([brain.model || "qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"])];
      let groqData = null;
      let lastErr = "";
      for (const mdl of modelList) {
        const groqRes = await fetch("https://api.groq.com/openai/v1/chat/completions", {
          method: "POST",
          headers: { "Content-Type": "application/json", "Authorization": `Bearer ${env.GROQ_API_KEY}` },
          body: JSON.stringify({
            model: mdl,
            response_format: { type: "json_object" },
            temperature: brain.temperature ?? 0.15,
            messages: [{ role: "system", content: brain.system_prompt }, { role: "user", content: userMsg }]
          })
        });
        if (groqRes.ok) { groqData = await groqRes.json(); break; }
        lastErr = `Groq ${groqRes.status}: ${await groqRes.text()}`;
        if (groqRes.status !== 429) break;
      }
      if (!groqData) throw new Error(lastErr);
      const hasil = JSON.parse(groqData.choices[0].message.content);

      if (!hasil.maps_query && /(bakso|baso|mie|soto|sate|ayam|kopi|apotek|klinik|rs|puskesmas|bengkel|atm|spbu|masjid|pasar|parkir|sekitar|terdekat|dekat|cari)/i.test(kataPencarian)) {
        hasil.maps_query = pertanyaan + " Tasikmalaya";
      }
      if (!Array.isArray(hasil.kontak_ditemukan)) hasil.kontak_ditemukan = [];
      const mitraMaps = mitraCocok.filter(m => m.maps_url).map(m => ({ nama: m.nama, url: m.maps_url }));
      if (mitraMaps.length > 0) {
        hasil.mitra_maps = mitraMaps;
      } else if (mitraCocok.length > 0 && mitraCocok[0].alamat) {
        hasil.maps_query = mitraCocok[0].alamat;
      }

      // Susun daftar kartu terstruktur berderet ke bawah (Mitra di atas + Tempat Peta terdekat)
      const kartuTempat = [];
      for (const m of mitraCocok) {
        const mUrl = m.maps_url || ("https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(m.alamat || m.nama));
        kartuTempat.push({
          nama: m.nama,
          tipe: "mitra",
          sub: m.menu_harga || m.kategori,
          alamat: m.alamat,
          jam: m.jam_buka || "",
          jarak_km: null,
          wa: m.wa || "",
          telp: "",
          maps_url: mUrl
        });
      }
      for (const tp of tempatPeta.slice(0, 4)) {
        const mUrl = (tp.la && tp.lo)
          ? `https://www.google.com/maps/search/?api=1&query=${tp.la},${tp.lo}`
          : `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(tp.nama + " " + (tp.alamat || ""))}`;
        kartuTempat.push({
          nama: tp.nama,
          tipe: "peta",
          sub: tp.jenis || "Lokasi Peta",
          alamat: tp.alamat || "Tasikmalaya",
          jam: "",
          jarak_km: tp.jarak_km ?? null,
          wa: "",
          telp: tp.telp || "",
          maps_url: mUrl
        });
      }
      if (kartuTempat.length > 0) hasil.kartu_tempat = kartuTempat;

      // Catat Statistik Topik Anonim + Demand Gap di latar belakang (non-blocking)
      if (env.NITI_KV) {
        const logTask = (async () => {
          try {
            const stats = (await env.NITI_KV.get("stats:tasik", "json")) || {
              total: 0, terjawab: 0, gap: 0, topik: {}, kecamatan: {}, updated_at: null
            };
            stats.total = (stats.total || 0) + 1;
            if (hasil.is_demand_gap) stats.gap = (stats.gap || 0) + 1;
            else stats.terjawab = (stats.terjawab || 0) + 1;

            const tLabel = (hasil.topik_stat || "Lainnya").split("|")[0].trim().slice(0, 40) || "Lainnya";
            stats.topik[tLabel] = (stats.topik[tLabel] || 0) + 1;
            stats.kecamatan[kec] = (stats.kecamatan[kec] || 0) + 1;
            stats.updated_at = new Date().toISOString();
            await env.NITI_KV.put("stats:tasik", JSON.stringify(stats));

            if (hasil.is_demand_gap) {
              const topik = (hasil.topik_celah_info || pertanyaan).trim().slice(0, 80);
              const slug = topik.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50);
              const key = `gap:${slug || Date.now()}`;
              const existing = await env.NITI_KV.get(key, "json");
              await env.NITI_KV.put(key, JSON.stringify({
                topik,
                pertanyaan_terakhir: pertanyaan,
                kecamatan: kec,
                count: (existing ? (existing.count || 1) + 1 : 1),
                last_asked: new Date().toISOString()
              }));
            }
          } catch (e) {}
        })();
        if (ctx && ctx.waitUntil) ctx.waitUntil(logTask);
        else await logTask;
      }

      return jsonResponse(hasil);
    } catch (err) {
      return jsonResponse({
        jawaban_warga: "Maaf, sistem NITI sedang gangguan sebentar (" + err.message + ").",
        kontak_ditemukan: [], maps_query: null
      }, 200);
    }
  }
};
