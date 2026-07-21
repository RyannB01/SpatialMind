import { fetchBackend, jsonProxyResponse } from "../../../lib/backend";

export async function POST(request: Request) {
  const response = await fetchBackend(`/reconstruct${new URL(request.url).search}`, { method: "POST" });
  return jsonProxyResponse(response);
}
