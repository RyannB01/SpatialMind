import { NextResponse } from "next/server";
import { binaryProxyResponse, fetchBackend } from "../../../../../lib/backend";
const allowedAssets = new Set(["model.glb", "point-cloud.ply", "mesh.ply", "mesh.obj"]);

export async function GET(_: Request, { params }: { params: Promise<{ id: string; asset: string }> }) {
  const { id, asset } = await params;
  if (!allowedAssets.has(asset)) return NextResponse.json({ detail: "Asset not found" }, { status: 404 });
  const response = await fetchBackend(`/models/${encodeURIComponent(id)}/${asset}`);
  if (!response) return binaryProxyResponse(null, "application/octet-stream");
  if (!response.ok) return NextResponse.json({ detail: "Asset not found" }, { status: response.status });
  return binaryProxyResponse(response, "application/octet-stream");
}
