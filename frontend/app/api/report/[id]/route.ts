import { binaryProxyResponse, fetchBackend } from "../../../../lib/backend";

export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return binaryProxyResponse(
    await fetchBackend(`/report/${encodeURIComponent(id)}`),
    "application/pdf",
    "attachment; filename=spatialmind-report.pdf",
  );
}
