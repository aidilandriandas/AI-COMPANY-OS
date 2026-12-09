import { expect, test } from "@playwright/test";

// Phase 5: Mission Builder (AI CEO MOCK) → approve → AI Employees → AI Office.
// Membutuhkan backend nyata + akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD).
// Misi uji diarsipkan di akhir (data tidak dihapus permanen).
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Mission Builder, Employee Center, dan AI Office", async ({ page }) => {
  test.setTimeout(60_000);
  const name = `E2E Kantor ${Date.now()}`;
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();

  // Misi baru dari template Website + Growth
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("new-mission").click();
  await page.getByTestId("template-website-growth").click();
  await page.getByLabel("Nama misi").fill(name);
  await page.getByLabel("Tujuan (bahasa natural)").fill("Website resep nusantara dengan 20 artikel.");
  await page.getByRole("button", { name: "Buat misi" }).click();
  const detail = page.getByTestId("mission-detail");
  await expect(detail.getByTestId("mission-status")).toHaveText("Draft");

  // AI CEO (MOCK) menyusun rencana → status Menunggu Approval
  await page.getByTestId("generate-plan").click();
  const planCard = page.getByTestId("mission-plan");
  await expect(planCard.getByTestId("mock-badge")).toHaveText("MOCK PLANNER");
  await expect(planCard).toContainText("Deploy publik (setelah approval)");
  await expect(detail.getByTestId("mission-status")).toHaveText("Menunggu Approval");

  // Manager mengedit: hapus departemen Growth
  await page.getByRole("button", { name: "Ubah rencana" }).click();
  const editor = page.getByTestId("plan-editor");
  await editor.getByRole("button", { name: "Hapus departemen Growth" }).click();
  // tugas untuk peran Growth otomatis kembali "belum ditugaskan"
  await editor.getByRole("button", { name: "Simpan perubahan rencana" }).click();
  await expect(page.getByText("Perubahan rencana disimpan.")).toBeVisible();
  await expect(planCard).toContainText("diedit Manager");

  // Approve → employee direkrut, tugas dibuat, misi berjalan
  await page.getByTestId("approve-plan").click();
  await expect(page.getByText(/AI Employee direkrut/)).toBeVisible();
  await expect(detail.getByTestId("mission-status")).toHaveText("Berjalan");
  await expect(page.getByTestId("mission-team").locator("li")).toHaveCount(4); // Web Developer, Content Writer, SEO Specialist, Fact Checker
  await expect(page.getByTestId("task-row").first()).toContainText("Ditugaskan");

  // AI Office: lantai misi ini + Executive, panel detail dari klik avatar
  await page.getByTestId("mission-switcher").selectOption({ label: `${name} · Berjalan` });
  await page.getByTestId("nav-office").click();
  const floors = page.getByTestId("office-floor");
  await expect(floors).toHaveCount(2);
  await expect(floors.first()).toContainText("Lantai Eksekutif");
  await expect(floors.nth(1)).toContainText(name);
  await floors.nth(1).getByTestId("office-avatar").first().click();
  const panel = page.getByTestId("employee-panel");
  await expect(panel.getByTestId("employee-status")).toHaveText("Siaga");
  await expect(panel.getByTestId("mock-badge")).toBeVisible();
  await panel.getByRole("button", { name: "Tutup panel" }).click();
  await page.getByRole("tab", { name: "Daftar" }).click();
  await expect(page.getByTestId("office-list").locator("tbody tr")).toHaveCount(7);

  // Employee Center: template library tersedia
  await page.getByTestId("nav-employees").click();
  await expect(page.getByTestId("employee-card").first()).toBeVisible();
  await page.getByRole("tab", { name: "Agent Template Library" }).click();
  await expect(page.getByTestId("agent-template").first()).toBeVisible();

  // Bersihkan: jeda lalu arsipkan misi uji
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("mission-action-pause").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Dijeda");
  await page.getByTestId("mission-action-archive").click();
  await expect(page.getByText(`Misi “${name}” diarsipkan.`)).toBeVisible();
});
