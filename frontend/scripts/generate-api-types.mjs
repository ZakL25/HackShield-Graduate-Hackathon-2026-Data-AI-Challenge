import { existsSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
const snapshot = new URL("../../contracts/claimlens-openapi.json", import.meta.url);
if (!existsSync(snapshot)) {
  console.error("Snapshot absent : demander contracts/claimlens-openapi.json au développeur A. Aucun type généré.");
  process.exit(1);
}
mkdirSync(new URL("../lib", import.meta.url), { recursive: true });
const result = spawnSync(process.execPath, [fileURLToPath(new URL("../node_modules/openapi-typescript/bin/cli.js", import.meta.url)), fileURLToPath(snapshot), "-o", fileURLToPath(new URL("../lib/api-types.ts", import.meta.url))], { stdio: "inherit" });
process.exit(result.status ?? 1);

