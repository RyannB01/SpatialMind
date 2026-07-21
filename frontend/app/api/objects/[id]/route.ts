import { fetchBackend, jsonProxyResponse } from "../../../../lib/backend";

export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return jsonProxyResponse(await fetchBackend(`/objects/${encodeURIComponent(id)}`));
}
