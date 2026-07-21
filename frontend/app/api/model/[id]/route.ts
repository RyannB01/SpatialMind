import { backendUnavailableResponse, fetchBackend, jsonProxyResponse } from "../../../../lib/backend";

export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const response = await fetchBackend(`/model/${encodeURIComponent(id)}`);
  if (!response) return backendUnavailableResponse();
  if (!response.ok) return jsonProxyResponse(response);
  let model: { representation?: string };
  try {
    model = await response.json();
  } catch {
    return new Response(JSON.stringify({ detail: "The local service returned an unreadable model response." }), {
      status: 502,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
    });
  }
  const assetDefinitions = [
    { name: "model.glb", label: "GLB model" },
    { name: "point-cloud.ply", label: "Point-cloud PLY" },
    ...(model.representation === "surface-mesh"
      ? [
          { name: "mesh.ply", label: "Surface-mesh PLY" },
          { name: "mesh.obj", label: "Surface-mesh OBJ" },
        ]
      : []),
  ];
  const assets = await Promise.all(assetDefinitions.map(async (asset) => {
    const assetResponse = await fetchBackend(`/models/${encodeURIComponent(id)}/${asset.name}`, { method: "HEAD" });
    return assetResponse?.ok ? { ...asset, url: `/api/models/${encodeURIComponent(id)}/${asset.name}` } : null;
  }));
  return Response.json({ ...model, url: `/api/models/${encodeURIComponent(id)}/model.glb`, assets: assets.filter(Boolean) }, { headers: { "Cache-Control": "no-store" } });
}
