// Fills one gap: an example sentence (and pronunciation) for one dictionary word.
// The caller sends only the word. The meaning is read from our own dictionary, so nobody can use this as a free chatbot.
import { createClient } from "jsr:@supabase/supabase-js@2";

const DICT = "https://raw.githubusercontent.com/aakash1stt/word-swipe/main/dict/";
const MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"];
const DAILY_CAP = 400;
const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type",
  "Content-Type": "application/json",
};
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: cors });
const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);

function shard(word: string) {
  let h = 2166136261;
  for (const b of new TextEncoder().encode(word)) h = Math.imul(h ^ b, 16777619) >>> 0;
  return h % 256;
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  let word = "";
  try { word = String((await req.json()).word ?? ""); } catch { /* handled below */ }
  if (!word || word.length > 60) return reply({ error: "bad word" }, 400);

  const res = await fetch(`${DICT}${shard(word)}.json`);
  if (!res.ok) return reply({ error: "dictionary unavailable" }, 503);
  const entry = (await res.json())[word];
  if (!entry) return reply({ error: "unknown word" }, 404);
  const [pos, meaning] = entry.m[0];

  const hit = await db.from("word_gaps").select("example, ipa").eq("word", word).eq("meaning", meaning).maybeSingle();
  if (hit.data) return reply(hit.data);

  const slot = await db.rpc("take_gap_slot", { cap: DAILY_CAP });
  if (slot.error) { console.error(slot.error.message); return reply({ error: "busy" }, 503); }
  if (!slot.data) return reply({ error: "daily limit" }, 429);

  const prompt = `Write one natural example sentence for a learner's dictionary.\nWord: ${word} (${pos})\nMeaning: ${meaning}\n` +
    `Rules: use the word itself in exactly this meaning; 8 to 16 words; everyday modern English; the sentence should help a reader guess the meaning; anything stated as fact must be true. ` +
    `Also give the British IPA pronunciation without slashes.`;
  for (const model of MODELS) {
    try {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": Deno.env.get("GEMINI_API_KEY") ?? "" },
        body: JSON.stringify({
          contents: [{ parts: [{ text: prompt }] }],
          generationConfig: {
            responseMimeType: "application/json",
            responseSchema: { type: "OBJECT", properties: { example: { type: "STRING" }, ipa: { type: "STRING" } }, required: ["example", "ipa"] },
          },
        }),
        signal: AbortSignal.timeout(9000),
      });
      if (!r.ok) { console.error(model, r.status, (await r.text()).slice(0, 300)); continue; }
      const parts = (await r.json()).candidates?.[0]?.content?.parts ?? [];
      const out = JSON.parse(parts.map((p: { text?: string }) => p.text ?? "").join(""));
      const row = { word, meaning, example: String(out.example).trim().slice(0, 240), ipa: String(out.ipa ?? "").replaceAll("/", "").trim().slice(0, 60) || null };
      if (!row.example) continue;
      await db.from("word_gaps").upsert(row);
      return reply({ example: row.example, ipa: row.ipa });
    } catch (e) { console.error(model, String(e)); }
  }
  return reply({ error: "no example" }, 502);
});

