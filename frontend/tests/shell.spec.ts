import { expect, test } from "@playwright/test";
test("navigation, absence de fausses métriques et rendu 1280px", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Les faits d’abord/ })).toBeVisible();
  await expect(page.getByText("AUCUN RÉSULTAT CHARGÉ")).toBeVisible();
  await expect(page.locator(".metric-grid")).toHaveCount(0);
  await page.screenshot({ path: "test-results/claimlens-bureau-light-1280.png", fullPage: true });
  for (const [label, heading] of [["Dossiers", "Le registre des sinistres."], ["Revue humaine", "Les points à trancher."], ["Red Team Lab", "Mettre la méthode à l’épreuve."], ["Évaluation", "Le bilan des analyses."]]) {
    await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: label, exact: true }).click();
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: label, exact: true })).toHaveAttribute("aria-current", "page");
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});
test("thème clair et sombre persistants", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Activer le thème clair" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.screenshot({ path: "test-results/claimlens-light-1280.png", fullPage: true });
  await page.getByRole("button", { name: "Activer le thème sombre" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.screenshot({ path: "test-results/claimlens-bureau-dark-1280.png", fullPage: true });
});
test("onglets clavier et états des modules sans backend", async ({ page }) => {
  await page.goto("/claims/test-ui");
  await expect(page.getByText("existence et contenu du dossier non vérifiés", { exact: false })).toBeVisible();
  await expect(page.locator(".module-row")).toHaveCount(16);
  const firstTab = page.getByRole("tab", { name: "Analyse en direct", exact: true });
  await firstTab.focus();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("tab", { name: "Décision", exact: true })).toBeFocused();
  await expect(page.getByRole("tabpanel")).toContainText("Décision : en attente d’intégration");
  await page.getByRole("tab", { name: "Et si ?", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Simulation — aucune modification officielle");
  await page.getByRole("tab", { name: "Projet de courrier", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Projet de courrier à valider");
});
test("menu mobile et absence de débordement", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const menu = page.getByRole("button", { name: "Ouvrir le menu", exact: true });
  await menu.click();
  await expect(page.getByRole("button", { name: "Fermer le menu", exact: true }).last()).toHaveAttribute("aria-expanded", "true");
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Dossiers", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Le registre des sinistres." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Ouvrir le menu", exact: true })).toHaveAttribute("aria-expanded", "false");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});



test("planche de repérage interactive et accueil mobile", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("img", { name: "Schéma illustratif d’une automobile vue du dessus" })).toBeVisible();
  await page.getByRole("button", { name: "Profil", exact: true }).click();
  await expect(page.getByRole("button", { name: "Profil", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("img", { name: "Schéma illustratif d’une automobile de profil" })).toBeVisible();
  await page.getByRole("button", { name: "Dessus", exact: true }).click();
  await expect(page.getByText("Schéma de repérage · aucune analyse de dommage", { exact: false })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/claimlens-bureau-mobile.png", fullPage: true });
  await page.getByRole("button", { name: "Ouvrir le menu", exact: true }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Ouvrir le menu", exact: true })).toHaveAttribute("aria-expanded", "false");
});

test("identité AXA, logo réel et police locale", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("img", { name: "AXA", exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: "AXA", exact: true })).toHaveJSProperty("complete", true);
  expect(await page.getByRole("img", { name: "AXA", exact: true }).evaluate(image => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await page.evaluate(() => document.fonts.ready);
  expect(await page.evaluate(() => document.fonts.check('16px "Source Sans 3"'))).toBe(true);
  expect(await page.evaluate(() => getComputedStyle(document.body).fontFamily)).toContain("Source Sans 3");
  await page.getByRole("button", { name: "Activer le thème clair" }).click();
  expect(await page.locator("html").evaluate(el => getComputedStyle(el).getPropertyValue("--accent").trim())).toBe("#00008f");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("img", { name: "AXA", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
