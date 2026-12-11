import { expect, test } from "@playwright/test";

test("Red Team : lancement réel de la suite contrôlée et statut d’évaluation réel", async ({ page }) => {
  await page.goto("/redteam");
  await page.getByRole("button", { name: "Lancer les contrôles synthétiques", exact: true }).click();
  await expect(page.locator(".data-table tbody tr").first()).toBeVisible({ timeout: 30000 });
  await expect(page.getByRole("main")).toContainText("controlled");
  const response = await page.request.get("/api/evaluation/results");
  expect(response.ok()).toBe(true);
  const evaluation = await response.json();
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Évaluation", exact: true }).click();
  if (evaluation.status === "not_run") await expect(page.getByText("Aucun résultat d’évaluation généré.", { exact: false })).toBeVisible();
});

test("Revue humaine : correction justifiée, nouvelle version et intervention dans le Replay", async ({ page }) => {
  const id = "CLM-SYN-003";
  const initial = await (await page.request.post("/api/claims/" + id + "/process", { data: {} })).json();
  await expect.poll(async () => (await (await page.request.get("/api/claims/" + id + "/runs/" + initial.run_id)).json()).status, { timeout: 30000 }).toBe("completed");
  const detail = await (await page.request.get("/api/claims/" + id)).json();
  const store = await (await page.request.get("/api/claims/" + id + "/evidence?version=" + detail.version)).json();
  const declared = store.evidences.find((item: { attributes: { kind: string } }) => item.attributes.kind === "declared_amount");
  const quote = store.evidences.find((item: { attributes: { kind: string } }) => item.attributes.kind === "quote_amount");
  const newValue = String(quote.attributes.value);
  const reason = "Démonstration synthétique : aligner le montant déclaré sur le devis fourni.";
  await page.goto("/claims/" + id);
  await page.getByRole("tab", { name: "Décision", exact: true }).click();
  await page.getByText("Correction humaine documentée", { exact: true }).click();
  const editor = page.locator(".review-editor");
  await editor.getByRole("combobox", { name: "Preuve", exact: true }).selectOption(declared.evidence_id);
  await editor.getByRole("combobox", { name: "Champ", exact: true }).selectOption("amount_eur");
  await editor.getByLabel("Valeur corrigée", { exact: true }).fill(newValue);
  await editor.getByLabel("Observation corrigée", { exact: true }).fill("Montant déclaré corrigé sur justificatif synthétique : " + newValue + " EUR.");
  await editor.getByLabel("Justification", { exact: true }).fill(reason);
  await editor.getByLabel("Référence du justificatif", { exact: true }).fill(quote.source_ref);
  await editor.getByRole("button", { name: "Publier une nouvelle version", exact: true }).click();
  await expect(page.getByRole("combobox", { name: "Version consultée" })).toHaveValue(String(detail.version + 1));
  await page.getByRole("tab", { name: "Replay", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Intervention humaine");
  const history = await (await page.request.get("/api/claims/" + id + "/versions")).json();
  expect(history.chain_valid).toBe(true);
  expect(history.items.find((item: { version: number }) => item.version === detail.version + 1).intervention.corrections[0].reason).toBe(reason);
});
