import { expect, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { maskIssue, rleRectangles, validBox } from "../lib/geometry";

test("Géométrie : RLE traversant plusieurs lignes, runs nuls et coordonnées EXIF", () => {
  const mask = { encoding: "rle-row-major" as const, width: 4, height: 3, counts: [2, 7, 3] };
  expect(maskIssue(mask, { width: 4, height: 3 })).toBeNull();
  expect(Array.from(rleRectangles(mask))).toEqual([[2, 0, 2, 1], [0, 1, 4, 1], [0, 2, 1, 1]]);
  expect(Array.from(rleRectangles({ ...mask, counts: [0, 12] }))).toEqual([[0, 0, 4, 3]]);
  expect(maskIssue(mask, { width: 3, height: 4 })).toContain("grille orientée");
  expect(maskIssue({ ...mask, counts: [2, 6, 3] }, { width: 4, height: 3 })).toContain("invalide");
  expect(validBox([0, 0, 4, 3], { width: 4, height: 3 })).toBe(true);
  expect(validBox([0, 0, 5, 3], { width: 4, height: 3 })).toBe(false);
  expect(validBox([1, 1, 0, 0], { width: 4, height: 3 })).toBe(false);
});

test("Évaluation : valeurs publiées, empreinte et CSV réels, aucun accès arbitraire", async ({ page }) => {
  const local = await readFile("../results/whisper-french-independent.json");
  const manifestResponse = await page.request.get("/api/research");
  expect(manifestResponse.ok()).toBe(true);
  const manifest = await manifestResponse.json();
  const artifact = manifest.files.find((file: { name: string }) => file.name === "whisper-french-independent.json");
  expect(artifact.sha256).toBe(createHash("sha256").update(local).digest("hex"));
  const response = await page.request.get("/api/research?file=whisper-french-independent.json");
  expect(response.headers()["x-content-sha256"]).toBe(artifact.sha256);
  expect(await response.json()).toEqual(JSON.parse(local.toString()));
  expect((await page.request.get("/api/research?file=..%2F.env")).status()).toBe(404);
  const csv = await page.request.get("/api/research?file=whisper-french-independent.csv");
  expect(csv.headers()["content-type"]).toContain("text/csv");
  await page.goto("/evaluation");
  await expect(page.getByRole("heading", { name: "Campagnes complémentaires" })).toBeVisible();
  await expect(page.getByRole("main")).toContainText("52 / 56");
  await expect(page.getByRole("main")).toContainText(artifact.sha256);
  await page.getByRole("button", { name: "RAG", exact: true }).click();
  await expect(page.getByRole("main")).toContainText("hybrid_reranked");
  await expect(page.getByRole("main")).toContainText("90.00 %");
  await page.getByRole("button", { name: "Juge", exact: true }).click();
  await expect(page.getByRole("columnheader", { name: "Faux accords" })).toBeVisible();
  await page.getByRole("button", { name: "Vision", exact: true }).click();
  await expect(page.getByRole("main")).toContainText("bbox_class_agnostic");
  await expect(page.getByRole("main")).toContainText("389");
  await page.screenshot({ path: "test-results/claimlens-evaluation-v2.png", fullPage: true });
});

test("Visualiseur contrôlé : comparaison et zoom sur pixel de test, sans métrique modèle", async ({ page }) => {
  const store = await (await page.request.get("/api/claims/CLM-SYN-001/evidence?version=1")).json();
  const evidence = store.evidences.find((item: { source_type: string }) => item.source_type === "image");
  expect(evidence).toBeTruthy();
  // Explicit UI test double: a known PNG pixel, never a model prediction or published metric.
  const source = await (await page.request.get("/api/claims/CLM-SYN-001/evidence/" + evidence.evidence_id + "/source?version=1")).json();
  await page.route("**/evidence/" + evidence.evidence_id + "/source?version=1", route => route.fulfill({ json: { ...source, mime_type: "image/png", content_base64: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aCfcAAAAASUVORK5CYII=", limits: ["Fixture contrôlée du visualiseur ; aucune inférence modèle."] } }));
  const extensions = await (await page.request.get("/api/claims/CLM-SYN-001/extensions?version=1")).json();
  const region = { ...extensions.vision.find((item: { evidence_id: string }) => item.evidence_id === evidence.evidence_id), bbox_xyxy_px: [0, 0, 1, 1], mask: { encoding: "rle-row-major", width: 1, height: 1, counts: [0, 1] }, extractor: "controlled-ui-test", model_id: "test-double", category: "Région contrôlée", limits: ["Géométrie synthétique de test UI, aucune mesure de modèle."] };
  await page.route("**/CLM-SYN-001/extensions?version=1", route => route.fulfill({ json: { ...extensions, vision: [region] } }));
  await page.goto("/claims/CLM-SYN-001");
  await page.getByRole("combobox", { name: "Version consultée" }).selectOption("1");
  await page.getByRole("tab", { name: "Preuves & médias", exact: true }).click();
  await page.locator(".evidence-row").filter({ hasText: evidence.source_ref }).getByRole("button", { name: "Voir la source", exact: true }).click();
  await expect(page.locator(".image-inspector")).toBeVisible();
  await expect(page.locator(".mask-layer")).toBeVisible();
  await expect.poll(() => page.locator(".mask-layer").evaluate((canvas: HTMLCanvasElement) => canvas.getContext("2d")?.getImageData(0, 0, 1, 1).data[3])).toBe(255);
  await page.getByRole("button", { name: "Inspecter la région 1", exact: true }).click();
  await expect(page.locator(".image-inspector")).toContainText("Géométrie synthétique de test UI");
  await page.getByLabel("Masques", { exact: true }).uncheck();
  await expect(page.locator(".mask-layer")).toHaveCount(0);
  await expect(page.locator(".box-layer rect")).toHaveCount(1);
  await page.getByLabel("Comparer", { exact: true }).check();
  await expect(page.getByText("Original immuable", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Zoom +", exact: true }).click();
  await expect(page.locator(".image-inspector")).toContainText("150 %");
  await page.getByRole("button", { name: "Voir l’original seul", exact: true }).click();
  await expect(page.getByRole("button", { name: "Afficher les annotations", exact: true })).toHaveAttribute("aria-pressed", "true");
});

