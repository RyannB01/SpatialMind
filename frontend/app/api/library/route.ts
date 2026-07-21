import { fetchBackend, jsonProxyResponse } from "../../../lib/backend";

export async function GET() {
  return jsonProxyResponse(await fetchBackend("/library"));
}
