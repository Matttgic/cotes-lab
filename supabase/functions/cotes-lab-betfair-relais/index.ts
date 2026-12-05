// Relais Betfair dédié pour cotes-lab : Betfair Exchange refuse la France, l'Allemagne et les États-Unis (HTTP 403).
// Le workflow GitHub Actions appelle cette fonction Edge Supabase avec l'en-tête x-region: eu-west-1 (Irlande) ;
// elle relaie uniquement les trois hôtes publics Betfair Exchange et renvoie { status, corps }.
//
// Sécurité : verify_jwt=false, authentification obligatoire par en-tête x-secret comparé en temps constant à
// COTES_LAB_BETFAIR_SECRET (strictement isolé du relais cotes-value).
export const HOTES = new Set(["www.betfair.com", "scan-inbf.betfair.com", "ero.betfair.com"]);
export const METHODES = new Set(["GET", "POST"]);
const CORPS_MAX = 20_000;
const ENTETES = {
  "User-Agent":
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
  Accept: "application/json, text/plain, */*",
  Origin: "https://www.betfair.com",
  Referer: "https://www.betfair.com/exchange/plus/",
};

export function secretIdentique(fourni: string, attendu: string): boolean {
  const a = new TextEncoder().encode(fourni);
  const b = new TextEncoder().encode(attendu);
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a[i] ?? 0) ^ (b[i] ?? 0);
  return diff === 0 && attendu.length > 0;
}

export type Demande = { methode: string; url: URL; corps: unknown };

export function demandeDepuis(brut: unknown): Demande | null {
  if (!brut || typeof brut !== "object") return null;
  const d = brut as Record<string, unknown>;
  const methode = typeof d.methode === "string" ? d.methode.toUpperCase() : "";
  if (!METHODES.has(methode) || typeof d.url !== "string") return null;
  let url: URL;
  try {
    url = new URL(d.url);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || !HOTES.has(url.hostname) || url.username || url.password || url.port) return null;
  if (d.params && typeof d.params === "object") {
    for (const [k, v] of Object.entries(d.params as Record<string, unknown>)) {
      if (["string", "number", "boolean"].includes(typeof v)) url.searchParams.set(k, String(v));
    }
  }
  const corps = methode === "POST" ? (d.corps ?? null) : null;
  if (corps != null && JSON.stringify(corps).length > CORPS_MAX) return null;
  return { methode, url, corps };
}

export async function relayer(dem: Demande, fetchImpl: typeof fetch = fetch): Promise<Response> {
  const html = dem.url.hostname === "www.betfair.com";
  try {
    const r = await fetchImpl(dem.url.toString(), {
      method: dem.methode,
      headers: {
        ...ENTETES,
        ...(html ? { Accept: "text/html" } : {}),
        ...(dem.corps != null ? { "Content-Type": "application/json" } : {}),
      },
      body: dem.corps != null ? JSON.stringify(dem.corps) : undefined,
      redirect: "follow",
      signal: AbortSignal.timeout(25_000),
    });
    const corps = await r.text();
    return Response.json({ status: r.status, corps });
  } catch (e) {
    return Response.json({ status: 0, corps: "", erreur: String(e).slice(0, 160) });
  }
}

export async function handler(req: Request, fetchImpl: typeof fetch = fetch): Promise<Response> {
  if (req.method !== "POST") return new Response("methode", { status: 405 });
  const attendu = Deno.env.get("COTES_LAB_BETFAIR_SECRET") ?? "";
  if (!secretIdentique(req.headers.get("x-secret") ?? "", attendu)) {
    return new Response("non autorise", { status: 401 });
  }
  let brut: unknown;
  try {
    brut = await req.json();
  } catch {
    return new Response("corps", { status: 400 });
  }
  const dem = demandeDepuis(brut);
  if (!dem) return new Response("demande refusee", { status: 400 });
  return relayer(dem, fetchImpl);
}

if (import.meta.main) Deno.serve((req) => handler(req));
