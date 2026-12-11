import { createHash } from "node:crypto";
import { readFile, readdir, stat } from "node:fs/promises";
import { resolve } from "node:path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
// Public aggregates only; raw dossiers and predictions remain outside this directory.
const allowed = /^(?:metrics|holdout-(?:protocol|confusion|metrics)|claimlens-official-development|bm25-optimization|contract-ablation|whisper-french-(?:independent|reference-text)|judge-(?:qwen2b|gemma4b)|context-vision-(?:qwen2b|gemma4b(?:-probe)?)|vehide-(?:validation|seg-(?:comparison|data-audit|tune-colcar|tune-world)|colab-pilot(?:-fastapi|-guided-vlm)?|vlm-guard-replay)|(?:qwen-)?vlm-fusion|vericlaim-extension-smoke|vision-api-smoke|yolo11-(?:tune|test|qualification)(?:-[a-z0-9-]+)?)\.(json|csv)$/;
export async function GET(request: Request) {
  const directory = resolve(/* turbopackIgnore: true */ process.env.CLAIMLENS_RESULTS_DIR || resolve(process.cwd(), "..", "results"));
  const headers = { "Cache-Control": "no-store" };
  try {
    const names = (await readdir(/* turbopackIgnore: true */ directory)).filter(name => allowed.test(name)).sort();
    const file = new URL(request.url).searchParams.get("file");
    if (file) {
      if (!allowed.test(file) || !names.includes(file)) return Response.json({ error: { message: "Agrégat public introuvable." } }, { status: 404, headers });
      const info = await stat(/* turbopackIgnore: true */ resolve(directory, file));
      if (!info.isFile() || info.size > 10_000_000) return Response.json({ error: { message: "Agrégat non pris en charge." } }, { status: 422, headers });
      const bytes = await readFile(/* turbopackIgnore: true */ resolve(directory, file));
      return new Response(bytes, { headers: { ...headers, "Content-Type": file.endsWith(".csv") ? "text/csv; charset=utf-8" : "application/json; charset=utf-8", "Content-Disposition": `inline; filename="${file}"`, "X-Content-SHA256": createHash("sha256").update(bytes).digest("hex"), "X-Content-Type-Options": "nosniff" } });
    }
    const files = await Promise.all(names.map(async name => {
      const info = await stat(/* turbopackIgnore: true */ resolve(directory, name));
      if (!info.isFile() || info.size > 10_000_000) return null;
      const bytes = await readFile(/* turbopackIgnore: true */ resolve(directory, name));
      return { name, bytes: info.size, sha256: createHash("sha256").update(bytes).digest("hex") };
    }));
    return Response.json({ scope: "published_aggregates", files: files.filter(Boolean) }, { headers });
  } catch {
    return Response.json({ error: { message: "Répertoire des agrégats indisponible. Configurez CLAIMLENS_RESULTS_DIR côté serveur." } }, { status: 503, headers });
  }
}
