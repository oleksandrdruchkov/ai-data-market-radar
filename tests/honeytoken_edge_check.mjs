import { handle, tokenFrom, uaKind, clientIp } from "../supabase/functions/honeytoken/index.ts";
const calls = [];
globalThis.fetch = async (url, init) => { calls.push({ url, init, body: JSON.parse(init.body) }); return new Response("true"); };
const env = { url: "https://x.supabase.co", key: "K" };
const now = new Date("2026-12-20T20:00:00Z");
const tok = "abcDEF123456_-xyzABC";
const r = await handle(new Request(`https://x.supabase.co/functions/v1/honeytoken/${tok}`, { headers: { "user-agent": "curl/8.4", "cf-connecting-ip": "203.0.113.9", "x-forwarded-for": "6.6.6.6, 10.0.0.1", "cf-ipcountry": "NL" } }), env, now);
console.log(JSON.stringify({ status: r.status, body: await r.json(), n: calls.length, p: calls[0]?.body, auth: calls[0]?.init.headers.authorization,
  rpc: calls[0]?.url }));
// невідомий формат токена: нічого не пишемо, відповідь та сама
calls.length = 0;
const r2 = await handle(new Request("https://x.supabase.co/functions/v1/honeytoken/short"), env, now);
console.log(JSON.stringify({ status: r2.status, body: await r2.json(), n: calls.length }));
// помилка запису не міняє відповідь
globalThis.fetch = async () => { throw new Error("down"); };
const r3 = await handle(new Request(`https://x.supabase.co/functions/v1/honeytoken?t=${tok}`), env, now);
console.log(JSON.stringify({ status: r3.status, body: await r3.json() }));
// IP: інфраструктурні заголовки важливіші за підроблюваний X-Forwarded-For
const hh = (o) => new Headers(o);
console.log(JSON.stringify({ cf: clientIp(hh({ "cf-connecting-ip": "1.1.1.1", "x-forwarded-for": "9.9.9.9" })), real: clientIp(hh({ "x-real-ip": "2.2.2.2", "x-forwarded-for": "9.9.9.9" })),
  xff: clientIp(hh({ "x-forwarded-for": "3.3.3.3, 4.4.4.4" })), none: clientIp(hh({})) }));
console.log(JSON.stringify(["", "curl/8", "python-requests/2", "Go-http-client/1.1", "Mozilla/5.0 (X11)", "zgrab/0.x", "node-fetch", "Weird"].map(uaKind)));
console.log(JSON.stringify([tokenFrom(new URL(`https://h/functions/v1/honeytoken/${tok}`)), tokenFrom(new URL("https://h/functions/v1/honeytoken")), tokenFrom(new URL(`https://h/functions/v1/honeytoken?t=${tok}`))]));
