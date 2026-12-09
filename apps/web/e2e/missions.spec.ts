import { expect, test } from "@playwright/test";

// Membutuhkan backend nyata + akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD).
// Tes membuat satu misi sementara lalu mengarsipkannya (misi tidak pernah dihapus permanen;
// catatan Brain-nya tetap di 01-missions/<slug>/).
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Mission Center, Mission Switcher, Policy Engine, dan Kill Switch", async ({ page }) => {
  const name = `E2E Misi ${Date.now()}`;
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();

  // Buat misi dari Blank Mission
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("new-mission").click();
  await page.getByTestId("template-blank").click();
  await page.getByLabel("Nama misi").fill(name);
  await page.getByLabel("Tujuan (bahasa natural)").fill("Uji end-to-end Mission Center.");
  await page.getByRole("button", { name: "+ KPI" }).click();
  await page.getByLabel("Nama KPI").fill("Artikel terbit");
  await page.getByRole("button", { name: "Buat misi" }).click();
  await expect(page.getByText(/Misi dibuat sebagai Draft/)).toBeVisible();
  const detail = page.getByTestId("mission-detail");
  await expect(detail.getByRole("heading", { name })).toBeVisible();
  await expect(detail.getByTestId("mission-status")).toHaveText("Draft");

  // Lifecycle
  await page.getByTestId("mission-action-start").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Berjalan");
  await page.getByTestId("mission-action-pause").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Dijeda");

  // Mission Switcher → dashboard per misi
  await page.getByTestId("mission-switcher").selectOption({ label: `${name} · Dijeda` });
  await page.getByTestId("nav-dashboard").click();
  await expect(page.getByTestId("dashboard-scope")).toHaveText(`Misi: ${name}`);
  await expect(page.getByTestId("status-count-paused")).toContainText("1");
  await page.getByTestId("mission-switcher").selectOption({ label: "Semua Misi" });
  await expect(page.getByTestId("dashboard-scope")).toHaveText("Semua Misi");

  // Policy: R5 tidak bisa otomatis, R4 bisa diubah lalu dikembalikan
  await page.getByTestId("nav-settings").click();
  await expect(page.getByTestId("policy-R5-select").locator("option", { hasText: "Otomatis" })).toHaveCount(0);
  await page.getByTestId("policy-R4-select").selectOption("blocked");
  await expect(page.getByTestId("policy-R4-effective")).toHaveText("Dilarang");
  await page.getByLabel("Tingkat risiko").selectOption("R4");
  await page.getByTestId("simulate").click();
  await expect(page.getByTestId("simulation-result")).toContainText("Diblokir");
  await page.getByTestId("policy-R4-select").selectOption("");
  await expect(page.getByTestId("policy-R4-effective")).toHaveText("Butuh approval Manager");

  // Kill Switch global
  await page.getByLabel("Alasan Kill Switch").fill("Uji E2E");
  await page.getByTestId("kill-switch-on").click();
  await expect(page.getByTestId("kill-switch-banner")).toContainText("KILL SWITCH AKTIF");
  await page.getByLabel("Tingkat risiko").selectOption("R2");
  await page.getByTestId("simulate").click();
  await expect(page.getByTestId("simulation-result")).toContainText("Kill Switch global aktif");
  await page.getByTestId("kill-switch-off").click();
  await expect(page.getByTestId("kill-switch-banner")).toHaveCount(0);
  await expect(page.getByTestId("kill-switch-state")).toContainText("OFF");

  // Bersihkan: arsipkan misi
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("mission-item").filter({ hasText: name }).click();
  await page.getByTestId("mission-action-archive").click();
  await expect(page.getByText(`Misi “${name}” diarsipkan.`)).toBeVisible();
  await expect(page.getByTestId("mission-item").filter({ hasText: name })).toHaveCount(0);
});
