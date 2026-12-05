import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Alert, Button, Card, Field, formatDateTime } from "../components/ui";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";
import type { RoleRecord, UserRecord } from "../types/api";

const ROLE_LABEL: Record<string, string> = { manager: "Manager", operator: "Operator", viewer: "Viewer" };

export function UsersPage() {
  const canManage = useAuthStore((s) => s.can("users:manage"));
  const me = useAuthStore((s) => s.user);
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [roles, setRoles] = useState<RoleRecord[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);

  const load = useCallback(async () => {
    try {
      const [u, r] = await Promise.all([api.users(), api.roles()]);
      setUsers(u);
      setRoles(r);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat data.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function run(action: () => Promise<unknown>, success: string) {
    setNotice(null);
    setError(null);
    try {
      await action();
      setNotice(success);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal.");
    }
  }

  return (
    <div className="space-y-4">
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}

      <Card
        title={`Pengguna (${users.length})`}
        actions={
          canManage && (
            <Button variant="primary" onClick={() => setShowForm((v) => !v)}>
              {showForm ? "Tutup" : "Tambah pengguna"}
            </Button>
          )
        }
      >
        {showForm && canManage && (
          <CreateUserForm
            roles={roles}
            onCreate={(body) =>
              run(async () => {
                await api.createUser(body);
                setShowForm(false);
              }, `Pengguna ${body.username} dibuat.`)
            }
          />
        )}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="users-table">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                <th className="py-2 pr-4">Pengguna</th>
                <th className="py-2 pr-4">Role</th>
                <th className="py-2 pr-4">Status</th>
                <th className="py-2 pr-4">Login terakhir</th>
                {canManage && <th className="py-2">Aksi</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {users.map((user) => (
                <tr key={user.id}>
                  <td className="py-2 pr-4">
                    <div className="text-slate-200">{user.full_name || user.username}</div>
                    <div className="text-xs text-slate-500">
                      {user.username} · {user.email}
                    </div>
                  </td>
                  <td className="py-2 pr-4">
                    {canManage && user.id !== me?.id ? (
                      <select
                        aria-label={`Role ${user.username}`}
                        value={user.roles[0] ?? ""}
                        onChange={(e) =>
                          run(() => api.updateUser(user.id, { roles: [e.target.value] }), `Role ${user.username} diubah.`)
                        }
                        className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
                      >
                        {roles.map((r) => (
                          <option key={r.name} value={r.name}>
                            {ROLE_LABEL[r.name] ?? r.name}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <span className="text-slate-300">{user.roles.map((r) => ROLE_LABEL[r] ?? r).join(", ")}</span>
                    )}
                  </td>
                  <td className="py-2 pr-4">
                    <span className={user.is_active ? "text-emerald-300" : "text-slate-500"}>
                      {user.is_active ? "Aktif" : "Nonaktif"}
                    </span>
                  </td>
                  <td className="py-2 pr-4 text-slate-400">{formatDateTime(user.last_login_at)}</td>
                  {canManage && (
                    <td className="py-2">
                      {user.id !== me?.id && (
                        <Button
                          variant={user.is_active ? "danger" : "default"}
                          onClick={() =>
                            run(
                              () => api.updateUser(user.id, { is_active: !user.is_active }),
                              `${user.username} ${user.is_active ? "dinonaktifkan" : "diaktifkan"}.`,
                            )
                          }
                        >
                          {user.is_active ? "Nonaktifkan" : "Aktifkan"}
                        </Button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Role & Izin">
        <div className="grid gap-3 md:grid-cols-3">
          {roles.map((role) => (
            <div key={role.name} className="rounded-lg border border-slate-800 p-3" data-testid={`role-${role.name}`}>
              <div className="font-medium text-slate-200">{ROLE_LABEL[role.name] ?? role.name}</div>
              <p className="mt-1 text-xs text-slate-400">{role.description}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {role.permissions.map((p) => (
                  <span
                    key={p}
                    className={`rounded px-1.5 py-0.5 text-[10px] ${p === "approval:decide" ? "bg-indigo-500/20 text-indigo-200" : "bg-slate-800 text-slate-400"}`}
                  >
                    {p}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Izin <code>approval:decide</code> (menyetujui upload) hanya dimiliki role Manager. AI Employee tidak memiliki
          akun login.
        </p>
      </Card>
    </div>
  );
}

function CreateUserForm({
  roles,
  onCreate,
}: {
  roles: RoleRecord[];
  onCreate: (body: { username: string; email: string; full_name: string; password: string; roles: string[] }) => void;
}) {
  const [form, setForm] = useState({ username: "", email: "", full_name: "", password: "", role: "operator" });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });

  function submit(event: FormEvent) {
    event.preventDefault();
    onCreate({
      username: form.username,
      email: form.email,
      full_name: form.full_name,
      password: form.password,
      roles: [form.role],
    });
  }

  return (
    <form onSubmit={submit} className="mb-4 grid gap-3 rounded-lg border border-slate-800 p-3 md:grid-cols-2" aria-label="Form pengguna baru">
      <Field label="Username" value={form.username} onChange={set("username")} required minLength={3} />
      <Field label="Email" type="email" value={form.email} onChange={set("email")} required />
      <Field label="Nama lengkap" value={form.full_name} onChange={set("full_name")} />
      <Field
        label="Password awal (min. 12 karakter)"
        type="password"
        autoComplete="new-password"
        value={form.password}
        onChange={set("password")}
        required
      />
      <label className="block text-sm">
        <span className="mb-1 block text-slate-400">Role</span>
        <select
          value={form.role}
          onChange={set("role")}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
        >
          {roles.map((r) => (
            <option key={r.name} value={r.name}>
              {ROLE_LABEL[r.name] ?? r.name}
            </option>
          ))}
        </select>
      </label>
      <div className="flex items-end">
        <Button type="submit" variant="primary">
          Simpan pengguna
        </Button>
      </div>
    </form>
  );
}
