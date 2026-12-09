import { expect, test } from "@playwright/test";

// Phase 8: Approval & Publishing end-to-end dengan backend + worker NYATA.
// Produksi video sungguhan → paket review di Approval Center → edit metadata, tanda waktu, checklist → Setujui →
// YouTube Shorts diunggah otomatis lewat adapter MOCK (berlabel MOCK, tidak ada upload sungguhan),
// TikTok lewat Manual Publishing (paket manual → tandai terpublikasi).
// Membutuhkan PUBLISHING_ENABLED=true di .env backend (hanya untuk uji lokal), worker, FFmpeg, dan akun Manager
// (AICOS_E2E_USER / AICOS_E2E_PASSWORD). Akun MOCK diputus, jendela waktu dikembalikan, dan misi diarsipkan di akhir.
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Produksi → review → approve terikat hash → upload MOCK otomatis + paket manual", async ({ page }) => {
  test.setTimeout(360_000);
  const stamp = Date.now();
  const name = `E2E Approval ${stamp}`;
  const title = `Borobudur ${String(stamp).slice(-5)}`;
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();

  // Publishing Center: PUBLISHING_ENABLED aktif, hubungkan akun MOCK YouTube + mode API, jendela 24 jam (agar langsung jalan)
  await page.getByTestId("nav-publishing").click();
  await expect(page.getByTestId("publishing-status")).toContainText("PUBLISHING_ENABLED = true");
  const yt = page.getByTestId("channel-youtube_shorts");
  if (await yt.getByRole("button", { name: "Putuskan akun" }).isVisible()) {
    await yt.getByRole("button", { name: "Putuskan akun" }).click();
  }
  await yt.getByTestId("connect-mock-youtube_shorts").click();
  await expect(yt).toContainText("Terhubung");
  await expect(yt).toContainText("MOCK");
  await yt.getByLabel("Mode YouTube Shorts").selectOption("api");
  await yt.getByLabel("Jendela mulai").fill("00:00");
  await yt.getByLabel("Jendela selesai").fill("23:59");
  await yt.getByTestId("save-channel-youtube_shorts").click();
  await expect(yt).toContainText("Upload otomatis (API)");

  // Misi + produksi video nyata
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

  await page.getByTestId("nav-library").click();
  await page.getByTestId("new-content").click();
  const form = page.getByTestId("content-form");
  await form.getByLabel("Misi produksi").selectOption({ label: name });
  await form.getByLabel("Judul video").fill(title);
  await form.getByLabel("Topik").fill("Candi Borobudur");
  const facts = [
    "Borobudur dibangun pada abad ke-8 dan ke-9 pada masa Dinasti Syailendra.",
    "Candi ini memiliki 504 arca Buddha dan 72 stupa berlubang.",
    "Borobudur menjadi Situs Warisan Dunia UNESCO pada tahun 1991.",
  ];
  for (const [i, claim] of facts.entries()) {
    if (i > 0) await form.getByRole("button", { name: "+ Klaim" }).click();
    await form.getByLabel(`Klaim ${i + 1}`, { exact: true }).fill(claim);
    await form.getByLabel(`URL sumber ${i + 1}`).fill("https://whc.unesco.org/en/list/592/");
    await form.getByLabel(`Nama sumber ${i + 1}`).fill("UNESCO");
  }
  await form.getByRole("button", { name: "Mulai produksi" }).click();
  const panel = page.getByTestId("content-detail");
  await expect(panel.getByTestId("content-status")).toHaveText("Siap review", { timeout: 240_000 });

  // Library → Approval Center (lewat tautan, bukan URL tersembunyi)
  await panel.getByTestId("open-approval").click();
  await expect(page).toHaveURL(/\/approvals/);
  await page.getByTestId("review-queue").getByText(title).click();
  const review = page.getByTestId("review-panel");
  await expect(review.getByTestId("review-status")).toHaveText("Menunggu review");
  await expect(review).toContainText("SHA-256");

  // Paket review: video bisa diputar, tab lengkap
  const video = review.getByTestId("review-player");
  await expect(video).toBeVisible();
  await expect.poll(async () => video.evaluate((v: { readyState: number }) => v.readyState), { timeout: 20_000 }).toBeGreaterThanOrEqual(1);
  await review.getByRole("tab", { name: "Naskah & subtitle" }).click();
  await expect(review.getByTestId("review-srt")).toContainText("-->");
  await review.getByRole("tab", { name: "QC" }).click();
  await expect(review.getByTestId("content-qc")).toContainText("LULUS");
  await review.getByRole("tab", { name: "Biaya" }).click();
  await expect(review.getByTestId("review-cost")).toContainText("USD 0.00");
  await review.getByRole("tab", { name: "Rencana upload" }).click();
  await expect(review.getByTestId("review-plan")).toContainText("Upload otomatis (mock)");
  await expect(review.getByTestId("review-plan")).toContainText("Manual Publishing");

  // Tanda waktu (posisi video saat ini) — hanya tampil, tidak mengubah apa pun sampai revisi diminta
  await review.getByLabel("Catatan penanda").fill("Hook bagus");
  await review.getByTestId("add-mark").click();
  await expect(review.getByTestId("marks")).toContainText("Hook bagus");

  // Manager mengedit judul YouTube → revisi metadata baru (hash baru)
  await review.getByRole("tab", { name: "Metadata" }).click();
  await review.getByTestId("edit-metadata-youtube_shorts").click();
  const newTitle = `${title} — 3 Fakta`;
  await review.getByLabel("Judul YouTube Shorts").fill(newTitle);
  await review.getByLabel("Catatan perubahan").fill("Judul lebih spesifik");
  await review.getByRole("button", { name: "Simpan revisi metadata" }).click();
  await expect(review).toContainText("Metadata disimpan sebagai revisi baru.");
  await expect(review.getByTestId("review-metadata")).toContainText(newTitle);
  await expect(review.getByTestId("review-metadata")).toContainText("r2");

  // Checklist wajib → tombol Setujui aktif; hanya YouTube (MOCK otomatis) + TikTok (manual)
  const submit = review.getByTestId("submit-approve");
  await expect(submit).toBeDisabled();
  const checklist = review.getByTestId("checklist");
  const boxes = checklist.getByRole("checkbox");
  for (let i = 0; i < (await boxes.count()); i++) await boxes.nth(i).check();
  await review.getByRole("checkbox", { name: /^Instagram Reels/ }).uncheck();
  await review.getByRole("checkbox", { name: /^Facebook Reels/ }).uncheck();
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(review).toContainText("Disetujui untuk 2 platform");
  await expect(review.getByTestId("review-status")).toHaveText("Disetujui");

  // Publishing Center: YouTube MOCK terunggah otomatis, TikTok siap upload manual
  await page.getByTestId("nav-publishing").click();
  const ytRow = page.getByTestId("job-row").filter({ hasText: "YouTube Shorts" });
  await expect(ytRow.getByTestId("job-status")).toHaveText("Terpublikasi", { timeout: 60_000 });
  await expect(ytRow).toContainText("MOCK");
  const tkRow = page.getByTestId("job-row").filter({ hasText: "TikTok" });
  await expect(tkRow.getByTestId("job-status")).toHaveText("Siap upload manual");
  await tkRow.getByTestId("open-package").click();
  const pkg = page.getByTestId("manual-package");
  await expect(pkg).toContainText("Caption");
  await expect(pkg.getByRole("link", { name: /Buka TikTok/ })).toHaveAttribute("href", /tiktok\.com/);
  const [download] = await Promise.all([page.waitForEvent("download"), pkg.getByTestId("manual-download").click()]);
  expect(download.suggestedFilename()).toMatch(/\.mp4$/);
  await pkg.getByPlaceholder("https://…").fill("https://www.tiktok.com/@contoh/video/1234567890");
  await pkg.getByTestId("mark-published").click();
  await expect(pkg).toBeHidden();
  await expect(tkRow.getByTestId("job-status")).toHaveText("Terpublikasi");

  // Notifikasi muncul di lonceng
  await page.getByTestId("notification-bell").click();
  await expect(page.getByTestId("notification-panel")).toContainText(title);
  await page.getByTestId("notification-bell").click();

  // Library menampilkan status baru
  await page.getByTestId("nav-library").click();
  await expect(page.getByTestId("content-card").filter({ hasText: title }).getByTestId("content-status")).toHaveText("Terpublikasi");

  // Bersihkan: putuskan akun MOCK, kembalikan jendela waktu, arsipkan misi
  await page.getByTestId("nav-publishing").click();
  await yt.getByLabel("Jendela mulai").fill("08:00");
  await yt.getByLabel("Jendela selesai").fill("21:00");
  await yt.getByTestId("save-channel-youtube_shorts").click();
  await yt.getByRole("button", { name: "Putuskan akun" }).click();
  await expect(yt).toContainText("Belum terhubung");
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("mission-action-pause").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Dijeda");
  await page.getByTestId("mission-action-archive").click();
  await expect(page.getByText(`Misi “${name}” diarsipkan.`)).toBeVisible();
});
