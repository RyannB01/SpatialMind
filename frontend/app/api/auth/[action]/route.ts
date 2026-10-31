import { fetchBackend, jsonProxyResponse } from "../../../../lib/backend";
type Context = { params: Promise<{ action: string }> };
export async function POST(request: Request, context: Context) {
  const { action } = await context.params;
  if (!["login", "logout"].includes(action)) return new Response(null, { status: 404 });
  const response = await fetchBackend(`/auth/${action}`, { method: "POST", headers: { "content-type": "application/json" }, body: await request.text() });
  const output = await jsonProxyResponse(response);
  const cookie = response?.headers.get("set-cookie");
  if (cookie) output.headers.set("set-cookie", new URL(request.url).protocol === "https:" && !cookie.toLowerCase().includes("secure") ? cookie + "; Secure" : cookie);
  return output;
}
