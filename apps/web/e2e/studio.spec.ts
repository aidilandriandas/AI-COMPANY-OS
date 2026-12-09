import { expect, test, type Page } from "@playwright/test";

// Phase 9: Website + Growth end-to-end dengan backend + worker NYATA: riset → cek fakta → rencana → tulis artikel →
// build situs statis → QA → promosi → paket review dengan pratinjau situs → approval R3 terikat hash bundle →
// deploy manual (ZIP + URL) → posting promosi MOCK memakai URL situs. Juga Startup Builder: dokumen, MVP di git, test node.
// Membutuhkan backend (PUBLISHING_ENABLED=true) + PostgreSQL + Redis + worker dan akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD).
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await expect(page.getByTestId("dashboard-scope")).toBeVisible();
}

async function createMission(page: Page, template: string, name: string, goal: string) {
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("new-mission").click();
  await page.getByTestId(`template-${template}`).click();
  await page.getByLabel("Nama misi").fill(name);
  await page.getByLabel("Tujuan (bahasa natural)").fill(goal);
  await page.getByRole("button", { name: "Buat misi" }).click();
  const detail = page.getByTestId("mission-detail");
  await page.getByTestId("generate-plan").click();
  await page.getByTestId("approve-plan").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Berjalan");
  await page.getByTestId("mission-switcher").selectOption({ label: `${name} · Berjalan` });
}

async function archiveMission(page: Page) {
  const detail = page.getByTestId("mission-detail");
  await page.getByTestId("nav-missions").click();
  await page.getByTestId("mission-action-pause").click();
  await expect(detail.getByTestId("mission-status")).toHaveText("Dijeda");
  await page.getByTestId("mission-action-archive").click();
}

test("Website: produksi → pratinjau → approval R3 → deploy manual → promosi MOCK memakai URL situs", async ({ page }) => {
  test.setTimeout(360_000);
  const stamp = Date.now();
  const name = `E2E Web ${stamp}`;
  const site = `Kopi ${String(stamp).slice(-5)}`;
  page.on("dialog", (dialog) => void dialog.accept());
  await login(page);

  // X: akun MOCK + mode API, jendela 24 jam. Website: manual (ZIP + URL).
  await page.getByTestId("nav-publishing").click();
  await expect(page.getByTestId("publishing-status")).toContainText("PUBLISHING_ENABLED = true");
  await expect(page.getByTestId("channel-group-deploy")).toContainText("Website (deploy)");
  const web = page.getByTestId("channel-website");
  await expect(web.getByTestId("connect-netlify-website")).toBeDisabled(); // tanpa NETLIFY_AUTH_TOKEN: tombol jujur nonaktif
  const x = page.getByTestId("channel-x");
  if (await x.getByRole("button", { name: "Putuskan akun" }).isVisible()) await x.getByRole("button", { name: "Putuskan akun" }).click();
  await x.getByTestId("connect-mock-x").click();
  await expect(x).toContainText("MOCK");
  await x.getByLabel("Mode X (Twitter)").selectOption("api");
  await x.getByLabel("Jendela mulai").fill("00:00");
  await x.getByLabel("Jendela selesai").fill("23:59");
  await x.getByTestId("save-channel-x").click();
  await expect(x).toContainText("Upload otomatis (API)");

  await createMission(page, "website-growth", name, "Situs edukasi kopi Nusantara dengan artikel bersumber dan promosi.");

  // Studio: buat website dengan dua artikel bersumber
  await page.getByTestId("nav-studio").click();
  await expect(page.getByTestId("project-tools")).toContainText("MOCK");
  await page.getByTestId("new-project").click();
  const form = page.getByTestId("project-form");
  await form.getByLabel("Misi proyek").selectOption({ label: name });
  await form.getByLabel("Nama", { exact: true }).fill(site);
  await form.getByLabel("Tagline").fill("Cerita kopi dari kebun ke cangkir");
  const siteUrl = `https://kopi-${stamp}.example.org`;
  await form.getByLabel("Alamat situs").fill(siteUrl); // sitemap & canonical butuh URL absolut
  await form.getByLabel("Judul artikel 1").fill("Sejarah Kopi di Jawa");
  await form.getByLabel("Artikel 1 klaim 1").fill("Kopi arabika dibawa ke Jawa oleh VOC pada akhir abad ke-17.");
  await form.getByLabel("Artikel 1 URL sumber 1").fill("https://id.wikipedia.org/wiki/Kopi_Jawa");
  await form.getByLabel("Artikel 1 judul sumber 1").fill("Wikipedia");
  await form.getByRole("button", { name: "+ Artikel" }).click();
  await form.getByLabel("Judul artikel 2").fill("Mengenal Kopi Gayo");
  await form.getByLabel("Artikel 2 klaim 1").fill("Kopi Gayo berasal dari dataran tinggi Gayo, Aceh.");
  await form.getByLabel("Artikel 2 URL sumber 1").fill("https://id.wikipedia.org/wiki/Kopi_Gayo");
  await form.getByLabel("LinkedIn").uncheck();
  await form.getByTestId("submit-project").click();

  const panel = page.getByTestId("project-detail");
  await expect(panel.getByTestId("content-status")).toHaveText("Siap review", { timeout: 240_000 });
  // Pratinjau: iframe ter-sandbox memuat situs hasil build (URL bertanda tangan, bukan token sesi)
  const frame = panel.locator('iframe[title="Pratinjau situs"]');
  await expect(frame).toHaveAttribute("sandbox", "");
  await expect(frame).toHaveAttribute("src", /\/api\/v1\/sites\/.+\/index\.html$/);
  await expect(page.frameLocator('iframe[title="Pratinjau situs"]').locator("h1")).toContainText(site);
  await panel.getByRole("tab", { name: "Halaman & artikel" }).click();
  await expect(panel.getByTestId("project-pages")).toContainText("Sejarah Kopi di Jawa");
  await expect(panel.getByTestId("project-pages")).toContainText("sitemap.xml");
  await panel.getByRole("tab", { name: "QA" }).click();
  await expect(panel.getByTestId("content-qc")).toContainText("LULUS");
  await panel.getByRole("tab", { name: "Promosi" }).click();
  await expect(panel.getByTestId("project-promo")).toContainText("{url}");
  await panel.getByRole("tab", { name: "Deploy & trafik" }).click();
  await expect(panel.getByTestId("traffic-note")).toContainText("TIDAK dikarang");

  // Approval Center: paket review menampilkan pratinjau situs, bukan pemutar video
  await panel.getByTestId("open-approval").click();
  await page.getByTestId("review-queue").getByText(site).click();
  const review = page.getByTestId("review-panel");
  await expect(review.getByTestId("review-site")).toBeVisible();
  await expect(review.getByTestId("review-player")).toHaveCount(0);
  await expect(review).toContainText("bundle situs");
  const submit = review.getByTestId("submit-approve");
  const boxes = review.getByTestId("checklist").getByRole("checkbox");
  for (let i = 0; i < (await boxes.count()); i++) await boxes.nth(i).check();
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(review.getByTestId("review-status")).toHaveText("Disetujui");

  // Publishing Center: deploy manual (ZIP persis yang disetujui) → URL → posting X MOCK memakai URL itu
  await page.getByTestId("nav-publishing").click();
  const webRow = page.getByTestId("job-row").filter({ hasText: "Website (deploy)" }).filter({ hasText: site });
  await expect(webRow.getByTestId("job-status")).toHaveText("Siap upload manual");
  const xRow = page.getByTestId("job-row").filter({ hasText: "X (Twitter)" }).filter({ hasText: site });
  await expect(xRow.getByTestId("job-status")).not.toHaveText("Terpublikasi"); // menunggu situs online
  await webRow.getByTestId("open-package").click();
  const pkg = page.getByTestId("manual-package");
  const [download] = await Promise.all([page.waitForEvent("download"), pkg.getByTestId("manual-download").click()]);
  expect(download.suggestedFilename()).toMatch(/\.zip$/);
  await expect(pkg.getByTestId("mark-published")).toBeDisabled(); // URL situs wajib
  await pkg.getByPlaceholder("https://…").fill(siteUrl);
  await pkg.getByTestId("mark-published").click();
  await expect(pkg).toBeHidden();
  await expect(webRow.getByTestId("job-status")).toHaveText("Terpublikasi");
  await expect(xRow.getByTestId("job-status")).toHaveText("Terpublikasi", { timeout: 90_000 });
  await expect(xRow).toContainText("MOCK");

  // Studio menampilkan situs online + riwayat deploy/posting
  await page.getByTestId("nav-studio").click();
  await page.getByRole("button", { name: `Buka ${site}` }).click();
  await panel.getByRole("tab", { name: "Deploy & trafik" }).click();
  await expect(panel.getByTestId("site-url")).toHaveAttribute("href", siteUrl);
  await expect(panel.getByTestId("project-deploy")).toContainText("X (Twitter)");
  await panel.getByRole("button", { name: "Tutup detail proyek" }).click();

  // Bersihkan
  await page.getByTestId("nav-publishing").click();
  await x.getByLabel("Jendela mulai").fill("08:00");
  await x.getByLabel("Jendela selesai").fill("21:00");
  await x.getByTestId("save-channel-x").click();
  await x.getByRole("button", { name: "Putuskan akun" }).click();
  await expect(x).toContainText("Belum terhubung");
  await archiveMission(page);
});

test("Startup Builder: dokumen, MVP di repository git dengan test node, landing page", async ({ page }) => {
  test.setTimeout(300_000);
  const stamp = Date.now();
  const name = `E2E Startup ${stamp}`;
  const startup = `Tani ${String(stamp).slice(-5)}`;
  page.on("dialog", (dialog) => void dialog.accept());
  await login(page);
  await createMission(page, "startup-builder", name, "Validasi ide marketplace hasil tani untuk petani kecil.");

  await page.getByTestId("nav-studio").click();
  await page.getByRole("tab", { name: "Startup Builder" }).click();
  await page.getByTestId("new-project").click();
  const form = page.getByTestId("project-form");
  await form.getByLabel("Misi proyek").selectOption({ label: name });
  await form.getByLabel("Nama", { exact: true }).fill(startup);
  await form.getByLabel("Tagline").fill("Jual hasil panen langsung ke pembeli");
  await form.getByLabel("Masalah").fill("Petani kecil menjual lewat tengkulak dengan harga rendah.");
  await form.getByLabel("Solusi").fill("Marketplace sederhana yang menghubungkan petani dan pembeli lokal.");
  await form.getByLabel("Target pengguna").fill("Petani kecil dan pemilik warung di kota kabupaten.");
  await form.getByLabel("Model pendapatan").fill("Komisi 3% per transaksi.");
  await form.getByLabel("Fitur 1", { exact: true }).fill("Daftar produk");
  await form.getByLabel("Deskripsi fitur 1").fill("Petani mencatat hasil panen dan harga.");
  await form.getByLabel("Pasar klaim 1").fill("Sektor pertanian menyerap sekitar 29% tenaga kerja Indonesia.");
  await form.getByLabel("Pasar URL sumber 1").fill("https://www.bps.go.id/");
  await form.getByLabel("Pasar judul sumber 1").fill("BPS");
  await form.getByTestId("submit-project").click();

  const panel = page.getByTestId("project-detail");
  await expect(panel.getByTestId("content-status")).toHaveText("Siap review", { timeout: 240_000 });
  await expect(page.frameLocator('iframe[title="Pratinjau situs"]').locator("h1")).toContainText(startup);
  await panel.getByRole("tab", { name: "Dokumen" }).click();
  await expect(panel.getByTestId("project-documents")).toContainText("PRD");
  await expect(panel.getByTestId("document-text")).not.toBeEmpty();
  await panel.getByRole("tab", { name: "Kode MVP" }).click();
  await expect(panel.getByTestId("mvp-commit")).toHaveText(/^[0-9a-f]{10}$/);
  await expect(panel.getByTestId("mvp-tests")).toContainText("lulus");
  await expect(panel.getByTestId("download-mvp")).toBeVisible();
  await panel.getByRole("button", { name: "Arsipkan" }).click();
  await expect(panel.getByTestId("content-status")).toHaveText("Arsip");
  await panel.getByRole("button", { name: "Tutup detail proyek" }).click();
  await archiveMission(page);
});
