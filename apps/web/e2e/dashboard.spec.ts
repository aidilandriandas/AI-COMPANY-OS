import { expect, test } from "@playwright/test";

// Membutuhkan backend nyata (http://127.0.0.1:8000) + PostgreSQL + Redis, dan akun Manager.
// Atur kredensial lewat environment: AICOS_E2E_USER dan AICOS_E2E_PASSWORD.
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("login, dashboard membaca status nyata, audit log, logout", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Masuk" })).toBeVisible();

  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();

  await expect(page.getByTestId("status-backend-badge")).toHaveText(/OK/);
  await expect(page.getByTestId("status-database-badge")).toHaveText(/OK/);
  await expect(page.getByTestId("status-redis-badge")).toHaveText(/OK/);
  await expect(page.getByTestId("status-ai_provider-badge")).toHaveText(/MOCK/);
  await expect(page.getByTestId("status-brain-badge")).toHaveText(/OK/);
  await expect(page.getByTestId("safety-review")).toHaveText(/AKTIF \(terkunci\)/);

  // Sesi bertahan setelah reload (refresh token di cookie httpOnly)
  await page.reload();
  await expect(page.getByTestId("status-database-badge")).toHaveText(/OK/);

  await page.getByTestId("nav-audit").click();
  await expect(page.getByTestId("audit-table")).toContainText("auth.login");

  await page.getByTestId("nav-users").click();
  await expect(page.getByTestId("users-table")).toContainText(user!);

  await page.getByRole("button", { name: "Keluar" }).click();
  await expect(page.getByRole("button", { name: "Masuk" })).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Masuk" })).toBeVisible();
});

test("password salah ditolak", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill("Pasti-Salah-123");
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByRole("alert")).toContainText("salah");
});
