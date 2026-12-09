import { expect, test } from "@playwright/test";

// Phase 6: runtime agent nyata (LangGraph + checkpoint) lewat worker, WebSocket real-time,
// Production Monitor, AI Office v2, Talk to Employee, Workflow Studio.
// Membutuhkan backend + PostgreSQL + Redis + worker antrean (Celery: `uv run celery -A workers.celery_app worker`,
// atau ORCHESTRATOR_QUEUE=thread) dan akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD).
// Misi uji diarsipkan di akhir (data tidak dihapus permanen).
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Jalankan misi → agent bekerja nyata, real-time, handoff, Talk to Employee, Workflow Studio", async ({ page }) => {
  test.setTimeout(120_000);
  const name = `E2E Orkestrasi ${Date.now()}`;
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();

  // Misi Blank → rencana AI CEO (MOCK) → approve
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("new-mission").click();
  await page.getByTestId("template-blank").click();
  await page.getByLabel("Nama misi").fill(name);
  await page.getByLabel("Tujuan (bahasa natural)").fill("Riset dan tulis artikel blog resep sehat.");
  await page.getByRole("button", { name: "Buat misi" }).click();
  const detail = page.getByTestId("mission-detail");
  await page.getByTestId("generate-plan").click();
  await page.getByTestId("approve-plan").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Berjalan");
  await page.getByTestId("mission-switcher").selectOption({ label: `${name} · Berjalan` });

  // Workflow Studio: tahap review Manager wajib (tidak bisa dihapus)
  await page.getByTestId("nav-workflow").click();
  const stages = page.getByTestId("workflow-stage");
  await expect(stages.first()).toBeVisible();
  const count = await stages.count();
  expect(count).toBeGreaterThanOrEqual(2);
  await expect(stages.last().getByRole("button", { name: /^Hapus tahap/ })).toBeDisabled();

  // Production Monitor: worker nyata, jalankan misi
  await page.getByTestId("nav-production").click();
  await expect(page.getByTestId("realtime-status")).toHaveAttribute("data-status", "online");
  await expect(page.getByTestId("worker-status")).not.toContainText(" 0 worker");
  await page.getByRole("button", { name: "▶ Jalankan misi" }).click();
  await expect(page.getByRole("status").filter({ hasText: "tugas dimulai" })).toBeVisible();
  // Semua tahap berjalan berurutan sampai selesai (auto-continue + handoff)
  await page.getByRole("tab", { name: "Semua" }).click();
  await expect
    .poll(async () => page.getByTestId("run-row").filter({ hasText: "Selesai" }).count(), { timeout: 90_000, intervals: [1000] })
    .toBeGreaterThanOrEqual(count - 1);
  await page.getByTestId("run-row").first().getByRole("button").first().click();
  const drawer = page.getByTestId("run-detail");
  await expect(drawer.getByTestId("run-steps").locator("li")).toHaveCount(4);
  await expect(drawer).toContainText("[MOCK mock/");
  await expect(drawer).toContainText("Handoff note");
  await drawer.getByRole("button", { name: "Tutup detail run" }).click();

  // AI Office v2: real-time online, Activity Feed berisi kejadian nyata, panel agent
  await page.getByTestId("nav-office").click();
  await expect(page.getByTestId("realtime-status")).toHaveAttribute("data-status", "online");
  const feed = page.getByTestId("activity-feed");
  await expect(feed).toContainText("menyelesaikan");
  await expect(feed).toContainText("Handoff:");
  const floor = page.getByTestId("office-floor").filter({ hasText: name });
  await floor.getByTestId("office-avatar").first().click();
  const panel = page.getByTestId("employee-panel");
  await expect(panel.getByTestId("last-handoff")).toContainText("Langkah berikutnya");

  // Talk to Employee: instruksi biasa → inbox; instruksi berisiko → Approval Center
  const chat = panel.getByTestId("talk-to-employee");
  const input = chat.getByRole("textbox");
  await input.fill("Tambahkan satu paragraf tentang sayur lokal.");
  await chat.getByRole("button", { name: "Kirim" }).click();
  await expect(chat.getByTestId("chat-reply").last()).toContainText("[MOCK");
  await input.fill("Upload sekarang ke YouTube");
  await chat.getByRole("button", { name: "Kirim" }).click();
  await expect(chat.getByTestId("chat-instruction").last()).toContainText("diajukan ke Approval Center");
  await panel.getByRole("button", { name: "Tutup panel" }).click();

  // Bersihkan: jeda lalu arsipkan misi uji
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("mission-action-pause").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Dijeda");
  await page.getByTestId("mission-action-archive").click();
  await expect(page.getByText(`Misi “${name}” diarsipkan.`)).toBeVisible();
});
