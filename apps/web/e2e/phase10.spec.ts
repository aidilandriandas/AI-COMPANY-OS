import { expect, test } from "@playwright/test";

// Phase 10: AI Office v3 (rapat nyata lewat worker, standup, replay), Finance, Analytics, Monitoring & Backup,
// Integrations & Tools. Membutuhkan backend + worker + akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD).
// Provider karyawan eksekutif = MOCK, jadi tidak ada biaya; backup nyata ditulis ke BACKUP_PATH.
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Rapat AI, standup, replay, Finance, Analytics, Monitoring, Integrations", async ({ page }) => {
  test.setTimeout(120_000);
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();

  // --- Meeting Room: dua eksekutif, satu ronde, dijalankan worker
  await page.getByTestId("nav-office").click();
  await page.getByTestId("office-tab-meeting").click();
  const room = page.getByTestId("meeting-room");
  const agenda = `E2E rapat ${Date.now()}`;
  await room.getByLabel("Agenda rapat").fill(agenda);
  const invites = room.getByTestId("meeting-candidates").getByRole("checkbox");
  await invites.nth(0).check();
  await invites.nth(1).check();
  await room.getByLabel("Jumlah ronde").selectOption("1");
  await room.getByRole("button", { name: "Mulai rapat" }).click();
  const detail = room.getByTestId("meeting-detail");
  await expect(detail).toContainText(agenda);
  await expect(detail.getByTestId("meeting-status")).toHaveText("Selesai", { timeout: 60_000 });
  await expect(detail.getByTestId("meeting-mock")).toBeVisible(); // keluaran MOCK diberi label
  expect(await detail.getByTestId("meeting-turn").count()).toBeGreaterThanOrEqual(3); // 2 giliran + ringkasan
  await expect(detail.getByTestId("minutes-link")).toBeVisible(); // notulen di Brain

  // --- Daily Standup dari data runtime
  await page.getByTestId("office-tab-standup").click();
  await page.getByRole("button", { name: "Susun standup sekarang" }).click();
  await expect(page.getByTestId("standup-row").first()).toBeVisible();

  // --- Replay memutar event yang tersimpan (termasuk rapat barusan)
  await page.getByTestId("office-tab-replay").click();
  await expect(page.getByTestId("replay-panel")).toBeVisible();
  await expect(page.getByTestId("replay-event").first()).toBeVisible();

  // --- Finance: biaya MOCK tercatat dari rapat
  await page.getByTestId("nav-finance").click();
  await expect(page.getByTestId("finance-totals")).toBeVisible();
  await expect(page.getByTestId("cost-record").first()).toBeVisible();

  // --- Analytics: laporan disimpan ke Brain
  await page.getByTestId("nav-analytics").click();
  await expect(page.getByTestId("analytics-totals")).toBeVisible();
  const reports = await page.getByTestId("report-item").count();
  await page.getByTestId("create-report").click();
  await expect(page.getByTestId("report-item")).toHaveCount(reports + 1);

  // --- Monitoring & Backup: backup nyata (database + vault)
  await page.getByTestId("nav-monitoring").click();
  await expect(page.getByTestId("housekeeping")).toBeVisible();
  const backups = await page.getByTestId("backup-row").count();
  await page.getByRole("button", { name: "Backup sekarang" }).click();
  await expect(page.getByText(/Backup selesai: aicos-backup-/)).toBeVisible({ timeout: 60_000 });
  expect(await page.getByTestId("backup-row").count()).toBeGreaterThanOrEqual(Math.min(backups, 1));

  // --- Integrations & Tools: status jujur, MOCK diberi label
  await page.getByTestId("nav-integrations").click();
  await expect(page.getByTestId("connections-ai").getByTestId("connection").first()).toBeVisible();
  await expect(page.getByTestId("tools-table").getByTestId("tool-row").first()).toBeVisible();
});
