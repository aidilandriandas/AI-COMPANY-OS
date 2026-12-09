// Splash lokal: tunggu backend siap, beri tahu shell Tauri origin yang diizinkan, lalu buka dashboard
// yang disajikan backend. Tidak ada rahasia di sini — hanya alamat backend (disimpan di localStorage).
const KEY = "aicos.desktop.backend";
const DEFAULT_URL = "http://127.0.0.1:8000";
const status = document.getElementById("status");
const input = document.getElementById("url");
let timer = null;

function say(text, isError = false) {
  status.textContent = text;
  status.classList.toggle("error", isError);
}

async function reachable(base) {
  try {
    // no-cors: respons apa pun (termasuk 401 health) berarti backend hidup
    await fetch(`${base}/api/v1/health`, { mode: "no-cors", cache: "no-store" });
    return true;
  } catch {
    return false;
  }
}

async function connect(base, attempt = 1) {
  clearTimeout(timer);
  base = base.trim().replace(/\/+$/, "");
  try {
    const origin = await window.__TAURI__.core.invoke("set_backend", { url: base });
    if (await reachable(origin)) {
      localStorage.setItem(KEY, origin);
      say("Terhubung. Membuka dashboard…");
      window.location.replace(`${origin}/`);
      return;
    }
    say(`Backend belum menjawab di ${origin} (percobaan ${attempt}). Mencoba lagi…`, attempt > 3);
    timer = setTimeout(() => connect(base, attempt + 1), Math.min(10000, 1000 * attempt));
  } catch (err) {
    say(String(err), true);
  }
}

input.value = localStorage.getItem(KEY) || DEFAULT_URL;
document.getElementById("form").addEventListener("submit", (event) => {
  event.preventDefault();
  connect(input.value);
});
connect(input.value);
