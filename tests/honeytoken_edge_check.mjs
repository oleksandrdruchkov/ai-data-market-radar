import { handle, tokenFrom, uaKind, ipHash } from "../supabase/functions/honeytoken/index.ts";
const calls = [];
globalThis.fetch = async (url, init) => { calls.push({ url, init, body: JSON.parse(init.body) }); return new Response("true"); };
const env = { url: "https://x.supabase.co", key: "K", salt: "S" };
const now = new Date("2026-12-20T20:00:00Z");
const tok = "abcDEF123456_-xyzABC";
const r = await handle(new Request(`https://x.supabase.co/functions/v1/honeytoken/${tok}`, { headers: { "user-agent": "curl/8.4", "x-forwarded-for": "203.0.113.9, 10.0.0.1", "cf-ipcountry": "NL" } }), env, now);
console.log(JSON.stringify({ status: r.status, body: await r.json(), n: calls.length, p: calls[0]?.body, auth: calls[0]?.init.headers.authorization,
  rpc: calls[0]?.url, raw_ip_leaked: JSON.stringify(calls[0]?.body).includes("203.0.113.9") }));
// невідомий формат токена: нічого не пишемо, відповідь та сама
calls.length = 0;
const r2 = await handle(new Request("https://x.supabase.co/functions/v1/honeytoken/short"), env, now);
console.log(JSON.stringify({ status: r2.status, body: await r2.json(), n: calls.length }));
// помилка запису не міняє відповідь
globalThis.fetch = async () => { throw new Error("down"); };
const r3 = await handle(new Request(`https://x.supabase.co/functions/v1/honeytoken?t=${tok}`), env, now);
console.log(JSON.stringify({ status: r3.status, body: await r3.json() }));
// хеш залежить від місяця й солі, без солі хеша немає
const a = await ipHash("1.2.3.4", "S", now), b = await ipHash("1.2.3.4", "S", new Date("2027-01-02T00:00:00Z")), c = await ipHash("1.2.3.4", "", now);
console.log(JSON.stringify({ same_month: a === await ipHash("1.2.3.4", "S", now), next_month_differs: a !== b, len: a.length, nosalt: c }));
console.log(JSON.stringify(["", "curl/8", "python-requests/2", "Go-http-client/1.1", "Mozilla/5.0 (X11)", "zgrab/0.x", "node-fetch", "Weird"].map(uaKind)));
console.log(JSON.stringify([tokenFrom(new URL(`https://h/functions/v1/honeytoken/${tok}`)), tokenFrom(new URL("https://h/functions/v1/honeytoken")), tokenFrom(new URL(`https://h/functions/v1/honeytoken?t=${tok}`))]));
