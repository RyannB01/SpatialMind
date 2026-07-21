import { fetchBackend, jsonProxyResponse } from "../../../lib/backend";

export async function POST(request: Request) {
  const response = await fetchBackend("/upload", { method: "POST", body: await request.formData() });
  return jsonProxyResponse(response);
}
