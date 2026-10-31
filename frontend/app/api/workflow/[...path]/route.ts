import { binaryProxyResponse, fetchBackend, jsonProxyResponse } from "../../../../lib/backend";

type Context = { params: Promise<{ path: string[] }> };
export async function GET(request: Request, context: Context) {
  const { path } = await context.params;
  const response = await fetchBackend("/workflow/" + path.map(encodeURIComponent).join("/"));
  const last = path[path.length - 1];
  if (last === "mesh") return binaryProxyResponse(response, "model/gltf-binary");
  if (last === "export") return binaryProxyResponse(response, "application/zip", "attachment; filename=spatialmind-export.zip");
  if (last === "fields.npz") return binaryProxyResponse(response, "application/octet-stream", "attachment; filename=fields.npz");
  return jsonProxyResponse(response);
}
export async function POST(request: Request, context: Context) {
  const { path } = await context.params;
  return jsonProxyResponse(await fetchBackend("/workflow/" + path.map(encodeURIComponent).join("/"), {
    method: "POST", ...(path.join("/") === "capture/rgbd" ? { body: await request.formData() } : { headers: { "content-type": "application/json" }, body: await request.text() }),
  }));
}
