import { expect, test } from "@playwright/test";

// Phase 7: Content Factory end-to-end dengan backend + worker NYATA: TTS lokal, visual, subtitle, render FFmpeg,
// QC, metadata → video bisa ditonton & diunduh di Content & Asset Library.
// Membutuhkan backend + PostgreSQL + Redis + worker (`make worker` / start-worker.ps1, atau ORCHESTRATOR_QUEUE=thread),
// FFmpeg terpasang, dan akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD). Konten & misi uji diarsipkan di akhir.
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;
// Tsconfig e2e tidak memuat lib DOM; cukup bentuk properti <video> yang dibaca.
type VideoEl = { readyState: number; duration: number; videoWidth: number; videoHeight: number };

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Buat video → tim AI memproduksi MP4 nyata → tonton, cek QC & fakta, unduh", async ({ page }) => {
  test.setTimeout(300_000);
  const name = `E2E Konten ${Date.now()}`;
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();

  // Misi Content Factory → rencana AI CEO (MOCK) → approve (tim produksi direkrut)
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("new-mission").click();
  await page.getByTestId("template-content-factory").click();
  await page.getByLabel("Nama misi").fill(name);
  await page.getByLabel("Tujuan (bahasa natural)").fill("Video pendek sejarah candi Nusantara yang akurat dan bersumber.");
  await page.getByRole("button", { name: "Buat misi" }).click();
  const detail = page.getByTestId("mission-detail");
  await page.getByTestId("generate-plan").click();
  await page.getByTestId("approve-plan").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Berjalan");
  await page.getByTestId("mission-switcher").selectOption({ label: `${name} · Berjalan` });

  // Content & Asset Library: alat produksi jujur + buat video
  await page.getByTestId("nav-library").click();
  await expect(page.getByTestId("content-tools")).toContainText("FFmpeg".toLowerCase());
  await expect(page.getByTestId("library-empty")).toBeVisible();
  await page.getByTestId("new-content").click();
  const form = page.getByTestId("content-form");
  await form.getByLabel("Misi produksi").selectOption({ label: name });
  await form.getByLabel("Judul video").fill("Rahasia Candi Borobudur");
  await form.getByLabel("Topik").fill("Candi Borobudur");
  const facts = [
    ["Borobudur dibangun pada abad ke-8 dan ke-9 pada masa Dinasti Syailendra.", "https://whc.unesco.org/en/list/592/"],
    ["Candi ini memiliki 504 arca Buddha dan 72 stupa berlubang.", "https://whc.unesco.org/en/list/592/"],
    ["Borobudur menjadi Situs Warisan Dunia UNESCO pada tahun 1991.", "https://whc.unesco.org/en/list/592/"],
  ];
  for (const [i, [claim, url]] of facts.entries()) {
    if (i > 0) await form.getByRole("button", { name: "+ Klaim" }).click();
    await form.getByLabel(`Klaim ${i + 1}`, { exact: true }).fill(claim);
    await form.getByLabel(`URL sumber ${i + 1}`).fill(url);
    await form.getByLabel(`Nama sumber ${i + 1}`).fill("UNESCO");
  }
  await form.getByRole("button", { name: "Mulai produksi" }).click();

  // Detail langsung terbuka; 9 tahap berjalan berurutan di worker sampai video siap review
  const panel = page.getByTestId("content-detail");
  await expect(panel).toBeVisible();
  await expect(panel.getByTestId("content-stages").locator("li")).toHaveCount(9);
  await expect(panel.getByTestId("storage-dir")).toContainText("storage/videos/");
  await expect(panel.getByTestId("content-status")).toHaveText("Siap review", { timeout: 240_000 });

  // Pemutar 9:16: video MP4 sungguhan 30–60 detik lewat URL bertanda tangan
  const video = panel.getByTestId("video-player");
  await expect(video).toBeVisible();
  const src = await video.getAttribute("src");
  expect(src).toContain("/api/v1/media/");
  expect(src).toContain("sig=");
  await expect
    .poll(async () => video.evaluate((v: VideoEl) => (v.readyState >= 1 ? v.duration : 0)), { timeout: 20_000 })
    .toBeGreaterThanOrEqual(29.5);
  const dims = await video.evaluate((v: VideoEl) => [v.videoWidth, v.videoHeight, v.duration]);
  expect(dims[0]).toBe(1080);
  expect(dims[1]).toBe(1920);
  expect(dims[2]).toBeLessThanOrEqual(60.5);

  // QC, fakta, aset & hak, metadata
  await panel.getByRole("tab", { name: "QC" }).click();
  await expect(panel.getByTestId("content-qc")).toContainText("LULUS");
  await panel.getByRole("tab", { name: "Fakta & sumber" }).click();
  await expect(panel.getByTestId("content-facts")).toContainText("Terverifikasi");
  await panel.getByRole("tab", { name: "Aset & hak" }).click();
  await expect(panel.getByTestId("content-assets")).toContainText("video.mp4");
  await expect(panel.getByTestId("content-assets")).toContainText("owned-procedural");
  await panel.getByRole("tab", { name: "Metadata" }).click();
  await expect(panel.getByTestId("content-metadata")).toContainText("TikTok");

  // Unduh MP4
  const [download] = await Promise.all([page.waitForEvent("download"), panel.getByTestId("download-video").click()]);
  expect(download.suggestedFilename()).toMatch(/^rahasia-candi-borobudur-v1-video\.mp4$/);

  // Kartu di grid + dashboard
  await panel.getByRole("button", { name: "Tutup detail konten" }).click();
  const card = page.getByTestId("content-card").filter({ hasText: "Rahasia Candi Borobudur" });
  await expect(card.getByTestId("content-status")).toHaveText("Siap review");
  await expect(card.getByRole("img")).toBeVisible();

  // Bersihkan: arsipkan konten, jeda + arsipkan misi (file video tetap disimpan)
  await card.click();
  await page.getByTestId("content-detail").getByRole("button", { name: "Arsipkan" }).click();
  await expect(page.getByTestId("content-detail").getByTestId("content-status")).toHaveText("Arsip");
  await page.getByRole("button", { name: "Tutup detail konten" }).click();
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("mission-action-pause").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Dijeda");
  await page.getByTestId("mission-action-archive").click();
  await expect(page.getByText(`Misi “${name}” diarsipkan.`)).toBeVisible();
});
