import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Card, Field, formatDateTime } from "../components/ui";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { SessionRecord } from "../types/api";

export function AccountPage() {
  const user = useAuthStore((s) => s.user);
  const [sessions, setSessions] = useState<SessionRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [form, setForm] = useState({ current: "", next: "", confirm: "" });

  const load = useCallback(async () => {
    try {
      setSessions(await api.sessions());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat sesi.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function changePassword(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (form.next !== form.confirm) {
      setError("Konfirmasi password baru tidak sama.");
      return;
    }
    try {
      await api.changePassword(form.current, form.next);
      setForm({ current: "", next: "", confirm: "" });
      setNotice("Password diganti. Sesi di perangkat lain telah dikeluarkan.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal mengganti password.");
    }
  }

  async function revoke(id: string) {
    setError(null);
    try {
      await api.revokeSession(id);
      setNotice("Sesi dikeluarkan.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal.");
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-4 lg:col-span-2">
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
      </div>
      <Card title="Profil">
        <dl className="grid grid-cols-3 gap-y-2 text-sm">
          <dt className="text-slate-400">Nama</dt>
          <dd className="col-span-2">{user?.full_name || "—"}</dd>
          <dt className="text-slate-400">Username</dt>
          <dd className="col-span-2">{user?.username}</dd>
          <dt className="text-slate-400">Email</dt>
          <dd className="col-span-2">{user?.email}</dd>
          <dt className="text-slate-400">Role</dt>
          <dd className="col-span-2">{user?.roles.join(", ")}</dd>
        </dl>
      </Card>
      <Card title="Ganti password">
        <form onSubmit={changePassword} className="space-y-3" aria-label="Ganti password">
          <Field
            label="Password saat ini"
            type="password"
            autoComplete="current-password"
            value={form.current}
            onChange={(e) => setForm({ ...form, current: e.target.value })}
            required
          />
          <Field
            label="Password baru (min. 12 karakter, 3 jenis karakter)"
            type="password"
            autoComplete="new-password"
            value={form.next}
            onChange={(e) => setForm({ ...form, next: e.target.value })}
            required
          />
          <Field
            label="Ulangi password baru"
            type="password"
            autoComplete="new-password"
            value={form.confirm}
            onChange={(e) => setForm({ ...form, confirm: e.target.value })}
            required
          />
          <Button type="submit" variant="primary">
            Ganti password
          </Button>
        </form>
      </Card>
      <div className="lg:col-span-2">
        <Card title={`Sesi aktif (${sessions.length})`}>
          <ul className="divide-y divide-slate-800 text-sm" data-testid="sessions-list">
            {sessions.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div>
                  <div className="text-slate-200">
                    {s.user_agent || "Perangkat tidak dikenal"}{" "}
                    {s.current && <span className="ml-1 rounded bg-indigo-500/20 px-1.5 text-xs text-indigo-200">sesi ini</span>}
                  </div>
                  <div className="text-xs text-slate-500">
                    IP {s.ip_address ?? "—"} · login {formatDateTime(s.created_at)} · aktif {formatDateTime(s.last_used_at)}
                  </div>
                </div>
                {!s.current && (
                  <Button variant="danger" onClick={() => void revoke(s.id)}>
                    Keluarkan
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
