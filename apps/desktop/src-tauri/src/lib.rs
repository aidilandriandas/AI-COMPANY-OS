//! AI Company OS — jendela desktop.
//!
//! Aplikasi ini TIDAK berisi logika bisnis maupun rahasia. Ia hanya:
//! 1. menampilkan splash lokal yang menunggu backend AI Company OS siap,
//! 2. lalu membuka dashboard yang DISAJIKAN backend (satu origin → cookie refresh `SameSite=strict`,
//!    WebSocket, dan CORS bekerja tanpa pengecualian),
//! 3. membatasi navigasi jendela ke origin backend itu; tautan lain dibuka di browser sistem.
//!
//! Halaman backend (remote) tidak mendapat akses IPC Tauri — hanya splash lokal yang boleh memanggil
//! perintah `set_backend`.

use std::sync::Mutex;

use tauri::{Manager, Url, WebviewUrl, WebviewWindowBuilder};

#[derive(Default)]
struct Backend(Mutex<Option<Url>>);

/// Splash memberi tahu backend mana yang dipakai. Hanya http/https; mengembalikan origin yang diizinkan.
#[tauri::command]
fn set_backend(url: String, state: tauri::State<'_, Backend>) -> Result<String, String> {
    let parsed = Url::parse(url.trim()).map_err(|e| format!("URL tidak valid: {e}"))?;
    if !matches!(parsed.scheme(), "http" | "https") || parsed.host_str().is_none() {
        return Err("URL backend harus http:// atau https:// dengan host.".into());
    }
    let origin = parsed.origin().ascii_serialization();
    *state.0.lock().map_err(|_| "state terkunci")? = Some(parsed);
    Ok(origin)
}

/// Halaman bawaan aplikasi (splash): `tauri://localhost` (macOS/Linux) atau `http(s)://tauri.localhost` (Windows).
fn is_bundled_page(url: &Url) -> bool {
    url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost")
}

fn is_allowed(app: &tauri::AppHandle, url: &Url) -> bool {
    if is_bundled_page(url) || url.scheme() == "about" || url.scheme() == "blob" || url.scheme() == "data" {
        return true;
    }
    let state = app.state::<Backend>();
    let guard = state.0.lock();
    matches!(guard.as_deref(), Ok(Some(backend)) if backend.origin() == url.origin())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(Backend::default())
        .invoke_handler(tauri::generate_handler![set_backend])
        .setup(|app| {
            let handle = app.handle().clone();
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("AI Company OS")
                .inner_size(1440.0, 900.0)
                .min_inner_size(1024.0, 680.0)
                .on_navigation(move |url| {
                    if is_allowed(&handle, url) {
                        return true;
                    }
                    if matches!(url.scheme(), "http" | "https" | "mailto") {
                        use tauri_plugin_opener::OpenerExt;
                        let _ = handle.opener().open_url(url.as_str(), None::<&str>);
                    }
                    false
                })
                .build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("gagal menjalankan AI Company OS");
}
