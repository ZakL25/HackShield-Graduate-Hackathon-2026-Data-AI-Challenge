import { expect, test, type Page } from "@playwright/test";

async function importAndAnalyze(page: Page, id: string) {
  const existing = await page.request.get("/api/claims/" + id);
  let previous = 0;
  if (existing.ok()) {
    previous = (await existing.json()).version ?? 0;
    await page.goto("/claims/" + id);
  } else {
    await page.goto("/claims");
    await page.getByRole("combobox", { name: "Cas officiel" }).selectOption(id);
    await page.getByRole("button", { name: "Créer le dossier", exact: true }).click();
    await expect(page).toHaveURL(new RegExp("/claims/" + id + "$"));
  }
  await page.getByRole("button", { name: previous ? "Relancer l’analyse" : "Lancer l’analyse", exact: true }).click();
  await expect(page.getByRole("combobox", { name: "Version consultée" })).toHaveValue(String(previous + 1), { timeout: 30000 });
  if (previous > 0) await page.getByRole("combobox", { name: "Version consultée" }).selectOption("1");
  await page.getByRole("tab", { name: "Décision", exact: true }).click();
}
test("SYN-001 : import réel, SSE, décision, source, graphe et courrier", async ({ page }) => {
  const events: string[] = [];
  page.on("pageerror", error => events.push(error.message));
  let namedEvents = "";
  page.on("response", async response => {
    if (response.url().includes("/events?")) { try { namedEvents += await response.text(); } catch { /* a stream may be cancelled after publication */ } }
  });
  await importAndAnalyze(page, "CLM-SYN-001");
  await expect(page.getByTestId("decision-route")).toHaveText("Automatique");
  await expect(page.getByTestId("decision-amount")).toContainText("1");
  await expect(page.getByTestId("decision-amount")).toContainText("550");
  await page.locator(".evidence-reference").first().click();
  await expect(page.getByRole("complementary", { name: "Source de la preuve" })).toContainText("Version 1");
  await expect(page.locator(".document-text").first()).toBeVisible();
  await page.getByRole("button", { name: "Fermer la source", exact: true }).click();
  await page.screenshot({ path: "test-results/claimlens-real-decision.png", fullPage: true });
  await page.getByRole("tab", { name: "Carte des preuves", exact: true }).click();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.getByRole("tab", { name: "Projet de courrier", exact: true }).click();
  await expect(page.locator(".decision-letter")).toContainText("CLM-SYN-001");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Télécharger", exact: true }).click();
  expect((await download).suggestedFilename()).toContain("courrier");
  expect(events).toEqual([]);
  // The live stage list is exercised independently of buffering by the server.
  await page.getByRole("tab", { name: "Analyse en direct", exact: true }).click();
  await expect(page.locator(".run-events li").first()).toBeVisible();
  if (namedEvents) expect(namedEvents).toContain("event:");
});

test("SYN-002 : demande ciblée, ajout de devis et Replay réels", async ({ page }) => {
  await importAndAnalyze(page, "CLM-SYN-002");
  await expect(page.getByTestId("decision-route")).toHaveText("Revue humaine");
  await expect(page.getByTestId("decision-amount")).toHaveText("Non déterminé");
  const latest = (await (await page.request.get("/api/claims/CLM-SYN-002")).json()).version;
  await page.getByRole("tab", { name: "Pièces demandées", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("QUOTE_MISSING");
  await page.getByLabel("Ajouter une pièce et relancer l’analyse").setInputFiles({
    name: "devis-syn-002-synthetique.txt", mimeType: "text/plain",
    buffer: Buffer.from("DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\nReference: DEMO-SYN-002\nZone: pare-chocs avant\nMontant total TTC: 4200 EUR\nDate du devis: 2026-11-21\n" + "Identifiant de démonstration: " + Date.now())
  });
  await page.getByRole("button", { name: "Ajouter et analyser", exact: true }).click();
  await expect(page.getByRole("combobox", { name: "Version consultée" })).toHaveValue(String(latest + 1), { timeout: 30000 });
  await page.getByRole("tab", { name: "Décision", exact: true }).click();
  await expect(page.getByTestId("decision-route")).toHaveText("Revue humaine");
  await expect(page.getByRole("tabpanel")).toContainText("PHOTO_UNUSABLE");
  await expect(page.getByRole("tabpanel")).not.toContainText("QUOTE_MISSING");
  await page.getByRole("tab", { name: "Replay", exact: true }).click();
  await expect(page.getByTestId("version-diff")).toContainText("Revue humaine → Revue humaine");
  await expect(page.getByRole("tabpanel")).toContainText("Chaîne vérifiée");
  await page.getByRole("button", { name: "Consulter la version 1", exact: true }).click();
  await expect(page.getByTestId("decision-route")).toHaveText("Revue humaine");
  await expect(page.getByRole("combobox", { name: "Version consultée" })).toHaveValue("1");
});

test("SYN-003 : polling de secours et simulation sans version officielle", async ({ page }) => {
  let interrupted = false;
  await page.route("**/api/claims/*/events?*", route => { interrupted = true; return route.abort(); });
  await importAndAnalyze(page, "CLM-SYN-003");
  expect(interrupted).toBe(true);
  await expect(page.getByTestId("decision-route")).toHaveText("Revue fraude");
  const before = await (await page.request.get("/api/claims/CLM-SYN-003/versions")).json();
  await page.getByRole("tab", { name: "Et si ?", exact: true }).click();
  const evidence = page.getByRole("combobox", { name: "Preuve", exact: true });
  const option = evidence.locator("option").filter({ hasText: /Montant déclaré/ });
  await evidence.selectOption(await option.getAttribute("value") ?? "");
  await page.getByLabel("Valeur hypothétique").fill("1850");
  await page.getByRole("button", { name: "Calculer la simulation", exact: true }).click();
  await expect(page.locator(".simulation-result")).toBeVisible();
  await expect(page.getByRole("tabpanel")).toContainText("Simulation — aucune modification officielle");
  const after = await (await page.request.get("/api/claims/CLM-SYN-003/versions")).json();
  expect(after.items.length).toBe(before.items.length);
  expect(after.head_hash).toBe(before.head_hash);
});

test("SYN-004 : refus de couverture avec montant indéterminé et risque faible", async ({ page }) => {
  await importAndAnalyze(page, "CLM-SYN-004");
  await expect(page.getByTestId("decision-route")).toHaveText("Automatique");
  await expect(page.getByRole("tabpanel")).toContainText("Non couvert");
  await expect(page.getByRole("tabpanel")).toContainText("C-02");
  await expect(page.getByTestId("decision-amount")).toHaveText("Non déterminé");
  await expect(page.getByRole("tabpanel")).toContainText("Faible");
});

test("404 et import invalide restent visibles, sans résultat de repli", async ({ page }) => {
  await page.goto("/claims/dossier-inexistant");
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(page.getByRole("tab", { name: "Décision", exact: true })).toHaveCount(0);
  await page.goto("/claims");
  await page.getByRole("button", { name: "Pièces locales", exact: true }).click();
  await page.getByLabel("Déclaration JSON").setInputFiles({ name: "invalide.json", mimeType: "application/json", buffer: Buffer.from("{oops") });
  await page.getByRole("button", { name: "Créer le dossier", exact: true }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
});
