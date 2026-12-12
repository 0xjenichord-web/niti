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
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    if (request.method === "GET") {
      return jsonResponse({
        status: "ok",
        service: "NITI API Worker",
        groq_configured: Boolean(env.GROQ_API_KEY)
      });
    }

    if (request.method !== "POST") {
      return jsonResponse({ error: "Method not allowed" }, 405);
    }

    try {
      const rawBody = await request.text();
      const body = rawBody ? JSON.parse(rawBody) : {};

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

      // Ambil konteks jika dikirim browser, atau ambil langsung dari GitHub Pages jika kosong
      let konteks = body.konteks || [];
      if (konteks.length === 0) {
        const publik = (await fetchJson(`${GITHUB_BASE}/niti_publik.json`, 60)) || [];
        const words = kataPencarian.split(/\s+/).filter(w => w.length > 2);
        konteks = publik.filter(x => {
          const g = `${x.judul} ${x.ringkasan} ${x.kecamatan} ${x.kategori}`.toLowerCase();
          return words.some(w => g.includes(w));
        }).slice(0, 4).map(k => ({ judul: k.judul, kec: k.kecamatan, ringkasan: k.ringkasan, panduan: k.panduanAI }));
      }

      let tempatPeta = body.direktori_peta || [];
      if (tempatPeta.length === 0) {
        const dir = (await fetchJson(`${GITHUB_BASE}/niti_direktori.json`, 120)) || [];
        let qNorm = kataPencarian;
        if (qNorm.includes("bakso")) qNorm += " baso";
        if (qNorm.includes("baso")) qNorm += " bakso";
        const words = qNorm.split(/\s+/).filter(w => w.length > 2 && !["cari", "mana", "dimana", "yang", "ada", "infokan", "dekat", "sekitar", "saya", "atau", "tasikmalaya"].includes(w));
        tempatPeta = dir.filter(d => {
          const t = `${d.n} ${d.k} ${d.a}`.toLowerCase();
          return words.some(w => t.includes(w));
        }).slice(0, 6).map(d => ({ nama: d.n, jenis: d.k, alamat: d.a, telp: d.t }));
      }

      const userMsg = `
Riwayat Obrolan:
${historyText || "(Belum ada)"}

Pertanyaan User (Kecamatan: ${kec}): "${pertanyaan}"
[1. Info Terkini NITI]: ${JSON.stringify(konteks)}
[2. Tempat Nyata Sekitar (Peta Kota Tasikmalaya)]: ${JSON.stringify(tempatPeta)}
[3. Kamus Fasilitas Kota]: ${brain.kamus_kota}
`;

      const groqRes = await fetch("https://api.groq.com/openai/v1/chat/completions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${env.GROQ_API_KEY}`
        },
        body: JSON.stringify({
          model: brain.model || "qwen/qwen3.8-27b",
          response_format: { type: "json_object" },
          temperature: brain.temperature ?? 0.15,
          messages: [
            { role: "system", content: brain.system_prompt },
            { role: "user", content: userMsg }
          ]
        })
      });

      if (!groqRes.ok) {
        const errTxt = await groqRes.text();
        throw new Error(`Groq ${groqRes.status}: ${errTxt}`);
      }

      const groqData = await groqRes.json();
      const hasil = JSON.parse(groqData.choices[0].message.content);

      if (!hasil.maps_query && /(bakso|baso|mie|soto|sate|ayam|kopi|apotek|klinik|rs|puskesmas|bengkel|atm|spbu|masjid|pasar|sekitar|terdekat|dekat|cari)/i.test(kataPencarian)) {
        hasil.maps_query = pertanyaan + " Tasikmalaya";
      }
      if (!Array.isArray(hasil.kontak_ditemukan)) hasil.kontak_ditemukan = [];

      if (hasil.is_demand_gap) {
        console.log("[DEMAND_GAP]", JSON.stringify({ kec, pertanyaan, topik: hasil.topik_celah_info }));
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
