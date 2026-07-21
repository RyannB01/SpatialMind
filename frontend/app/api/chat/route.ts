import { fetchBackend, jsonProxyResponse } from "../../../lib/backend";

export async function POST(request: Request) {
  const response = await fetchBackend("/chat", { method: "POST", headers: { "content-type": "application/json" }, body: await request.text() });
  return jsonProxyResponse(response);
}
