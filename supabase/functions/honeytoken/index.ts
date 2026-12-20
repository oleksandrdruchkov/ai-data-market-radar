// Edge Function `honeytoken`: приймає звернення до приманки й записує спрацювання (sql/047_honeytokens.sql).
//
// Деплой: з ВИМКНЕНОЮ перевіркою JWT (приманку відкриває хто завгодно):
//   supabase functions deploy honeytoken --no-verify-jwt
// Секрети: HONEYTOKEN_SALT (випадковий рядок для хешування IP). SUPABASE_URL і SUPABASE_SERVICE_ROLE_KEY Supabase додає сам.
//
// Принципи:
//  - відповідь ЗАВЖДИ однакова (404 {"error":"not found"}), знаний токен чи ні: зловмисник не дізнається, що влучив;
//  - сам IP нікуди не пишеться: лише солоний хеш (сіль + місяць + IP), тож повʼязати відвідувача між місяцями не можна;
//  - сервісний ключ вміє лише викликати honeytoken_record(); невідомі токени функція ігнорує;
//  - помилка запису не змінює відповіді й нічого не друкує про токен.

export type Env = { url: string; key: string; salt: string };

const NOT_FOUND = () =>
  new Response(JSON.stringify({ error: "not found" }), {
    status: 404,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });

/** Токен - останній сегмент шляху (…/honeytoken/<токен>) або параметр ?t=. */
export function tokenFrom(url: URL): string | null {
  const last = url.pathname.split("/").filter(Boolean).pop() ?? "";
  const cand = last !== "honeytoken" ? last : (url.searchParams.get("t") ?? "");
  return /^[A-Za-z0-9_-]{16,128}$/.test(cand) ? cand : null;
}

/** Грубий тип клієнта за User-Agent; сам рядок у зведення не потрапляє. */
export function uaKind(ua: string | null): string {
  const s = (ua ?? "").trim().toLowerCase();
  if (!s) return "none";
  if (/(zgrab|masscan|nuclei|censys|shodan|nmap|nikto|sqlmap|scanner|crawler|spider|bot\b|\bbot)/.test(s)) return "scanner";
  if (/(curl|wget|libcurl)/.test(s)) return "curl";
  if (/(python|aiohttp|httpx|urllib|requests)/.test(s)) return "python";
  if (/go-http-client|fasthttp/.test(s)) return "go";
  if (/(node|axios|undici|got\/|okhttp)/.test(s)) return "node";
  if (s.startsWith("mozilla/")) return "browser";
  return "other";
}

/** Перший IP із ланцюжка X-Forwarded-For, інакше cf-connecting-ip. */
export function clientIp(h: Headers): string {
  const xff = (h.get("x-forwarded-for") ?? "").split(",")[0].trim();
  return xff || (h.get("cf-connecting-ip") ?? "").trim();
}

export async function ipHash(ip: string, salt: string, now: Date): Promise<string | null> {
  if (!ip || !salt) return null;                                 // без солі й IP не хешуємо: краще не мати хеша, ніж слабкий
  const month = `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, "0")}`;
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${salt}|${month}|${ip}`));
  return Array.from(new Uint8Array(buf)).slice(0, 12).map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function handle(req: Request, env: Env, now: Date = new Date()): Promise<Response> {
  const token = tokenFrom(new URL(req.url));
  if (token && env.url && env.key) {
    try {
      const body = {
        p_token: token,
        p_method: req.method,
        p_country: (req.headers.get("cf-ipcountry") ?? "").slice(0, 2) || null,
        p_ua_kind: uaKind(req.headers.get("user-agent")),
        p_ua_raw: req.headers.get("user-agent"),
        p_ip_hash: await ipHash(clientIp(req.headers), env.salt, now),
      };
      await fetch(`${env.url}/rest/v1/rpc/honeytoken_record`, {
        method: "POST",
        headers: { "content-type": "application/json", apikey: env.key, authorization: `Bearer ${env.key}` },
        body: JSON.stringify(body),
      });
    } catch (_) {
      // запис не вдався: відповідь від цього не міняється
    }
  }
  return NOT_FOUND();
}

// @ts-ignore: Deno є лише в середовищі Edge Functions
if (typeof Deno !== "undefined") {
  // @ts-ignore
  Deno.serve((req: Request) =>
    // @ts-ignore
    handle(req, { url: Deno.env.get("SUPABASE_URL") ?? "", key: Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "", salt: Deno.env.get("HONEYTOKEN_SALT") ?? "" })
  );
}
