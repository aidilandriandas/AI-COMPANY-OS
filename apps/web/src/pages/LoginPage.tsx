import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Alert, Button, Field } from "../components/ui";
import { api } from "../services/api";
import { useAuthStore } from "../stores/authStore";

export function LoginPage() {
  const status = useAuthStore((s) => s.status);
  const navigate = useNavigate();
  const location = useLocation();
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const from = (location.state as { from?: string } | null)?.from ?? "/";
  if (status === "authenticated") return <Navigate to={from} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(login, password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login gagal.");
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 px-4 text-slate-100">
      <form onSubmit={onSubmit} className="w-full max-w-sm space-y-4 rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <div>
          <div className="text-xl font-semibold tracking-tight">
            AI Company <span className="text-indigo-400">OS</span>
          </div>
          <p className="mt-1 text-sm text-slate-400">Masuk sebagai Human Manager</p>
        </div>
        {error && <Alert>{error}</Alert>}
        <Field
          label="Username atau email"
          name="login"
          autoComplete="username"
          value={login}
          onChange={(e) => setLogin(e.target.value)}
          required
          autoFocus
        />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        <Button type="submit" variant="primary" disabled={busy || !login || !password} className="w-full py-2">
          {busy ? "Memeriksa…" : "Masuk"}
        </Button>
        <p className="text-xs text-slate-500">
          Belum punya akun Manager? Buat lewat terminal: <code className="text-slate-400">create-manager</code> (lihat
          dokumentasi setup).
        </p>
      </form>
    </div>
  );
}
