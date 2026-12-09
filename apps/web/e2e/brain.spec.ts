import { expect, test } from "@playwright/test";

// Membutuhkan backend nyata + akun Manager (AICOS_E2E_USER / AICOS_E2E_PASSWORD).
// Tes membuat satu catatan sementara di vault lalu menghapusnya kembali.
const user = process.env.AICOS_E2E_USER;
const password = process.env.AICOS_E2E_PASSWORD;

test.skip(!user || !password, "Set AICOS_E2E_USER dan AICOS_E2E_PASSWORD (akun Manager) untuk menjalankan E2E.");

test("Brain Explorer: buat catatan, diff, cari, riwayat, edit, hapus", async ({ page }) => {
  const slug = `e2e-${Date.now()}`;
  const path = `03-knowledge/${slug}.md`;
  page.on("dialog", (dialog) => void dialog.accept());

  await page.goto("/login");
  await page.getByLabel("Username atau email").fill(user!);
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Masuk" }).click();
  await page.getByTestId("nav-brain").click();
  await expect(page.getByText("Catatan terindeks")).toBeVisible();

  // Buat catatan: wajib lihat perubahan (diff + secret scan) sebelum simpan
  await page.getByRole("button", { name: "+ Catatan baru" }).click();
  await page.getByLabel("Path catatan").fill(path);
  await page.getByLabel("Isi catatan (Markdown)").fill(`# Catatan ${slug}\n\nKata unik zebrakopi untuk tes pencarian.\n`);
  await page.getByRole("button", { name: "Lihat perubahan" }).click();
  await expect(page.getByText("+Kata unik zebrakopi untuk tes pencarian.")).toBeVisible();
  await page.getByRole("button", { name: "Buat catatan" }).click();
  await expect(page.getByText(/Tersimpan/)).toBeVisible();
  await expect(page.getByRole("heading", { name: `Catatan ${slug}`, level: 2 })).toBeVisible();

  // Rahasia ditolak
  await page.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Isi catatan (Markdown)").fill(`# Catatan ${slug}\n\nOPENAI_API_KEY=sk-proj-${"Ab9".repeat(12)}\n`);
  await page.getByRole("button", { name: "Lihat perubahan" }).click();
  await expect(page.getByText(/API key OpenAI/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Simpan" })).toBeDisabled();

  // Edit valid → versi kedua
  await page.getByRole("tab", { name: "Tulis" }).click();
  await page.getByLabel("Isi catatan (Markdown)").fill(`# Catatan ${slug}\n\nKata unik zebrakopi, versi kedua.\n`);
  await page.getByRole("button", { name: "Lihat perubahan" }).click();
  await page.getByRole("button", { name: "Simpan" }).click();
  await expect(page.getByText("versi kedua")).toBeVisible();

  // Cari
  await page.getByRole("button", { name: "Cari", exact: true }).first().click();
  await page.getByLabel("Cari di Brain").fill("zebrakopi");
  await page.getByRole("button", { name: "Cari", exact: true }).last().click();
  await expect(page.getByText(path)).toBeVisible();

  // Riwayat versi (Git vault)
  await page.getByText(path).click();
  await page.getByRole("button", { name: "Riwayat versi" }).click();
  await expect(page.getByText(`brain: ubah ${path}`)).toBeVisible();
  await expect(page.getByText(`brain: buat ${path}`)).toBeVisible();
  await page.getByRole("button", { name: "← Kembali ke catatan" }).click();

  // Hapus (Forget) dengan konfirmasi
  await page.getByRole("button", { name: "Hapus (Forget)" }).click();
  await expect(page.getByText(`Catatan ${path} dihapus.`)).toBeVisible();

  // Tercatat di audit log
  await page.getByTestId("nav-audit").click();
  await expect(page.getByTestId("audit-table")).toContainText("brain.note.deleted");
});
