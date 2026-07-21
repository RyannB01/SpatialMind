import { binaryProxyResponse, fetchBackend } from "../../../../lib/backend";

export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return binaryProxyResponse(await fetchBackend(`/floor-plan/${encodeURIComponent(id)}`), "image/svg+xml");
}
