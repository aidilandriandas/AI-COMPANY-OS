import { useCallback, useEffect, useMemo, useState, type DragEvent } from "react";
import { AVATAR_VARIANTS, Avatar, defaultAvatar } from "../components/company/Avatar";
import { Alert, Button, Card } from "../components/ui";
import { api, ApiError } from "../services/api";
import type { LayoutDesk, LayoutRoom, OfficeFloor } from "../types/api";

const DRAG_TYPE = "application/x-aicos-desk";

export function floorId(floor: OfficeFloor): string {
  return floor.mission_id ?? "executive";
}

function slug(text: string, taken: Set<string>): string {
  const base = text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 30) || "ruang";
  let key = base;
  for (let i = 2; taken.has(key); i += 1) key = `${base}-${i}`;
  return key;
}

/** Tata letak awal editor = kantor saat ini (ruangan departemen + posisi meja + avatar otomatis). */
export function seedFromFloor(floor: OfficeFloor): { rooms: LayoutRoom[]; desks: Record<string, LayoutDesk> } {
  const rooms = floor.rooms.map((r) => ({ key: r.key, name: r.name, department_id: r.department_id }));
  const desks: Record<string, LayoutDesk> = {};
  for (const room of floor.rooms) for (const e of room.employees) desks[e.id] = { room: room.key, avatar: e.avatar ?? defaultAvatar(e.code) };
  return { rooms, desks };
}

/**
 * Office Editor: ubah nama ruangan, tambah/hapus/urutkan ruangan, seret meja (drag & drop) antar ruangan,
 * pilih avatar bawaan. Disimpan per lantai (misi) dengan versi — perubahan orang lain tidak ditimpa diam-diam.
 */
export function OfficeEditor({ floors, onSaved }: { floors: OfficeFloor[]; onSaved: () => void }) {
  const [floorKey, setFloorKey] = useState<string>(() => (floors[1] ? floorId(floors[1]) : floors[0] ? floorId(floors[0]) : "executive"));
  const floor = floors.find((f) => floorId(f) === floorKey) ?? floors[0];
  const [rooms, setRooms] = useState<LayoutRoom[]>([]);
  const [desks, setDesks] = useState<Record<string, LayoutDesk>>({});
  const [version, setVersion] = useState(0);
  const [custom, setCustom] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [dragOver, setDragOver] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [newRoom, setNewRoom] = useState("");

  const people = useMemo(() => floor?.rooms.flatMap((r) => r.employees) ?? [], [floor]);

  const load = useCallback(async () => {
    if (!floor) return;
    try {
      const layout = await api.officeV3.layout(floorId(floor));
      const seed = seedFromFloor(floor);
      setRooms(layout.custom ? layout.rooms : seed.rooms);
      // employee baru yang belum punya meja ikut ditampilkan di ruangan aslinya
      setDesks(layout.custom ? { ...seed.desks, ...layout.desks } : seed.desks);
      setVersion(layout.version);
      setCustom(layout.custom);
      setDirty(false);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal memuat tata letak.");
    }
    // floor berubah setiap snapshot; muat ulang hanya bila lantai lain dipilih
  }, [floorKey]);

  useEffect(() => {
    void load();
  }, [load]);

  function edit(fn: () => void) {
    fn();
    setDirty(true);
    setNotice(null);
  }

  function moveDesk(employeeId: string, room: string) {
    edit(() => setDesks((d) => ({ ...d, [employeeId]: { ...(d[employeeId] ?? { avatar: "a1" }), room } })));
  }

  function onDrop(event: DragEvent<HTMLElement>, room: string) {
    event.preventDefault();
    setDragOver(null);
    const id = event.dataTransfer.getData(DRAG_TYPE);
    if (id) moveDesk(id, room);
  }

  function addRoom() {
    const name = newRoom.trim();
    if (!name) return;
    edit(() => setRooms((r) => [...r, { key: slug(name, new Set(r.map((x) => x.key))), name, department_id: null }]));
    setNewRoom("");
  }

  function moveRoom(index: number, delta: number) {
    edit(() =>
      setRooms((list) => {
        const next = [...list];
        const [item] = next.splice(index, 1);
        next.splice(index + delta, 0, item);
        return next;
      }),
    );
  }

  async function save() {
    if (!floor) return;
    setBusy(true);
    try {
      const saved = await api.officeV3.saveLayout(floorId(floor), { rooms, desks, base_version: version });
      setVersion(saved.version);
      setCustom(true);
      setDirty(false);
      setNotice(`Tata letak disimpan (versi ${saved.version}).`);
      setError(null);
      onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal menyimpan tata letak.");
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    if (!floor || !window.confirm("Kembalikan lantai ini ke tata letak otomatis (per departemen)?")) return;
    setBusy(true);
    try {
      await api.officeV3.resetLayout(floorId(floor));
      setNotice("Tata letak dikembalikan ke otomatis.");
      onSaved();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Gagal mereset tata letak.");
    } finally {
      setBusy(false);
    }
  }

  if (!floor) return <p className="text-sm text-slate-500">Belum ada lantai.</p>;

  return (
    <Card
      title="Office Editor"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Lantai"
            value={floorKey}
            onChange={(e) => setFloorKey(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
          >
            {floors.map((f) => (
              <option key={floorId(f)} value={floorId(f)}>
                Lt. {f.level} · {f.name}
              </option>
            ))}
          </select>
          {custom && (
            <Button onClick={() => void reset()} disabled={busy}>
              Reset ke otomatis
            </Button>
          )}
          <Button variant="primary" onClick={() => void save()} disabled={busy || !dirty || rooms.length === 0}>
            Simpan tata letak
          </Button>
        </div>
      }
    >
      <div className="space-y-3" data-testid="office-editor">
        <p className="text-xs text-slate-500">
          Seret kartu AI Employee ke ruangan lain (atau pakai pilihan "Pindah ke"). Avatar adalah gambar bawaan orisinal.{" "}
          {custom ? `Tata letak kustom versi ${version}.` : "Saat ini memakai tata letak otomatis per departemen."}
          {dirty && <span className="text-amber-300"> · Ada perubahan belum disimpan.</span>}
        </p>
        {error && <Alert>{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
          {rooms.map((room, index) => {
            const members = people.filter((e) => desks[e.id]?.room === room.key);
            return (
              <section
                key={room.key}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(room.key);
                }}
                onDragLeave={() => setDragOver((k) => (k === room.key ? null : k))}
                onDrop={(e) => onDrop(e, room.key)}
                className={`space-y-2 rounded-xl border p-3 ${dragOver === room.key ? "border-indigo-400 bg-indigo-500/10" : "border-slate-800 bg-slate-900/40"}`}
                data-testid="editor-room"
                aria-label={`Ruangan ${room.name}`}
              >
                <div className="flex items-center gap-1">
                  <input
                    aria-label={`Nama ruangan ${index + 1}`}
                    value={room.name}
                    maxLength={60}
                    onChange={(e) => {
                      const name = e.target.value;
                      edit(() => setRooms((list) => list.map((r) => (r.key === room.key ? { ...r, name } : r))));
                    }}
                    className="min-w-0 flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
                  />
                  <button type="button" aria-label={`Geser ${room.name} ke kiri`} disabled={index === 0} onClick={() => moveRoom(index, -1)} className="rounded px-1.5 text-slate-400 hover:bg-slate-800 disabled:opacity-30">
                    ←
                  </button>
                  <button
                    type="button"
                    aria-label={`Geser ${room.name} ke kanan`}
                    disabled={index === rooms.length - 1}
                    onClick={() => moveRoom(index, 1)}
                    className="rounded px-1.5 text-slate-400 hover:bg-slate-800 disabled:opacity-30"
                  >
                    →
                  </button>
                  <button
                    type="button"
                    aria-label={`Hapus ${room.name}`}
                    disabled={members.length > 0}
                    title={members.length > 0 ? "Pindahkan semua meja dulu" : "Hapus ruangan kosong"}
                    onClick={() => edit(() => setRooms((list) => list.filter((r) => r.key !== room.key)))}
                    className="rounded px-1.5 text-rose-300 hover:bg-slate-800 disabled:opacity-30"
                  >
                    ✕
                  </button>
                </div>
                {members.length === 0 && <p className="py-3 text-center text-xs text-slate-500">Ruangan kosong — seret meja ke sini</p>}
                <ul className="space-y-1.5">
                  {members.map((e) => (
                    <li
                      key={e.id}
                      draggable
                      onDragStart={(ev) => {
                        ev.dataTransfer.setData(DRAG_TYPE, e.id);
                        ev.dataTransfer.effectAllowed = "move";
                      }}
                      className="flex cursor-grab items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-2 py-1.5 text-sm"
                      data-testid="editor-desk"
                      data-employee-id={e.id}
                    >
                      <Avatar code={e.code} status={e.status} executive={!!e.executive_role} size={28} avatar={desks[e.id]?.avatar} />
                      <span className="min-w-0 flex-1 truncate text-slate-200">
                        {e.name}
                        <span className="block truncate text-xs text-slate-500">{e.title}</span>
                      </span>
                      <select
                        aria-label={`Avatar ${e.name}`}
                        value={desks[e.id]?.avatar ?? defaultAvatar(e.code)}
                        onChange={(ev) => {
                          const avatar = ev.target.value;
                          edit(() => setDesks((d) => ({ ...d, [e.id]: { room: d[e.id]?.room ?? room.key, avatar } })));
                        }}
                        className="rounded border border-slate-700 bg-slate-950 px-1 py-0.5 text-xs"
                      >
                        {AVATAR_VARIANTS.map((a) => (
                          <option key={a} value={a}>
                            {a.toUpperCase()}
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label={`Pindah ${e.name} ke`}
                        value={room.key}
                        onChange={(ev) => moveDesk(e.id, ev.target.value)}
                        className="max-w-28 rounded border border-slate-700 bg-slate-950 px-1 py-0.5 text-xs"
                      >
                        {rooms.map((r) => (
                          <option key={r.key} value={r.key}>
                            {r.name}
                          </option>
                        ))}
                      </select>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            aria-label="Nama ruangan baru"
            placeholder="Nama ruangan baru"
            value={newRoom}
            maxLength={60}
            onChange={(e) => setNewRoom(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addRoom()}
            className="w-56 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-sm"
          />
          <Button onClick={addRoom} disabled={!newRoom.trim() || rooms.length >= 24}>
            Tambah ruangan
          </Button>
        </div>
      </div>
    </Card>
  );
}
