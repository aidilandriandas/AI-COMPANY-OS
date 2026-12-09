import type { KeyboardEvent } from "react";
import { AvatarGlyph } from "../components/company/Avatar";
import { EMPLOYEE_STATUS_LABELS } from "../components/company/labels";
import { KillSwitchBadge, StatusBadge } from "../components/missions/StatusBadge";
import type { OfficeEmployee, OfficeFloor, OfficeRoom } from "../types/api";

/**
 * AI Office v1 — denah SVG statis yang digambar dari DATA (lantai = misi, ruangan = departemen,
 * meja = AI Employee). Tidak ada animation loop: tampilan berubah hanya saat status di backend berubah.
 * Semua bentuk digambar sendiri (aset orisinal).
 */
const CELL_W = 128;
const CELL_H = 118;
const HEADER = 30;
const PAD = 10;
const MAX_COLS = 4;

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function Desk({ employee, x, y, onSelect }: { employee: OfficeEmployee; x: number; y: number; onSelect: (id: string) => void }) {
  const label = `${employee.name}, ${employee.title}, status ${EMPLOYEE_STATUS_LABELS[employee.status]}${employee.current_task ? `, tugas: ${employee.current_task}` : ""}`;
  const onKey = (e: KeyboardEvent<SVGGElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelect(employee.id);
    }
  };
  return (
    <g
      role="button"
      tabIndex={0}
      aria-label={label}
      data-testid="office-avatar"
      className="cursor-pointer outline-none [&:focus-visible>rect.focus]:stroke-indigo-400"
      onClick={() => onSelect(employee.id)}
      onKeyDown={onKey}
      transform={`translate(${x} ${y})`}
    >
      <title>{label}</title>
      <rect className="focus" x={4} y={2} width={CELL_W - 8} height={CELL_H - 6} rx={10} fill="transparent" stroke="transparent" strokeWidth={2} />
      {/* meja + monitor */}
      <rect x={22} y={56} width={CELL_W - 44} height={14} rx={3} fill="#334155" />
      <rect x={CELL_W / 2 - 13} y={42} width={26} height={15} rx={2} fill={employee.status === "working" ? "#0e7490" : "#1e293b"} stroke="#475569" />
      <AvatarGlyph code={employee.code} status={employee.status} executive={!!employee.executive_role} x={CELL_W / 2} y={28} size={36} />
      <text x={CELL_W / 2} y={86} textAnchor="middle" fontSize={12} fill="#e2e8f0" fontWeight={600}>
        {truncate(employee.name, 16)}
      </text>
      <text x={CELL_W / 2} y={100} textAnchor="middle" fontSize={10} fill="#94a3b8">
        {truncate(employee.title, 20)}
      </text>
      {employee.open_tasks > 0 && (
        <g transform={`translate(${CELL_W - 30} 8)`}>
          <rect width={22} height={16} rx={8} fill="#312e81" />
          <text x={11} y={12} textAnchor="middle" fontSize={10} fill="#c7d2fe">
            {employee.open_tasks}
          </text>
        </g>
      )}
    </g>
  );
}

function Room({ room, onSelect, patternId }: { room: OfficeRoom; onSelect: (id: string) => void; patternId: string }) {
  const n = Math.max(1, room.employees.length);
  const cols = Math.min(MAX_COLS, n);
  const rows = Math.ceil(n / cols);
  const width = PAD * 2 + cols * CELL_W;
  const height = HEADER + rows * CELL_H + PAD;
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      className="h-auto max-w-full"
      role="group"
      aria-label={`Ruangan ${room.name}, ${room.employees.length} AI Employee`}
      data-testid="office-room"
    >
      <defs>
        <pattern id={patternId} width={24} height={24} patternUnits="userSpaceOnUse">
          <rect width={24} height={24} fill="#0b1324" />
          <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#16213a" strokeWidth={1} />
        </pattern>
      </defs>
      <rect x={1} y={1} width={width - 2} height={height - 2} rx={12} fill={`url(#${patternId})`} stroke="#334155" strokeWidth={2} />
      <rect x={1} y={1} width={width - 2} height={HEADER - 4} rx={12} fill="#111c33" />
      <text x={PAD + 2} y={19} fontSize={12} fill="#cbd5e1" fontWeight={600}>
        {room.name}
      </text>
      <text x={width - PAD - 2} y={19} fontSize={11} fill="#64748b" textAnchor="end">
        {room.employees.length} orang
      </text>
      {room.employees.length === 0 && (
        <text x={width / 2} y={HEADER + 50} textAnchor="middle" fontSize={11} fill="#64748b">
          Ruangan kosong
        </text>
      )}
      {room.employees.map((e, i) => (
        <Desk key={e.id} employee={e} x={PAD + (i % cols) * CELL_W} y={HEADER + Math.floor(i / cols) * CELL_H} onSelect={onSelect} />
      ))}
    </svg>
  );
}

export function OfficeMap({ floors, onSelect }: { floors: OfficeFloor[]; onSelect: (id: string) => void }) {
  return (
    <div className="space-y-4" data-testid="office-map">
      {floors.map((floor) => (
        <section key={floor.key} className="rounded-xl border border-slate-800 bg-slate-900/40 p-3" data-testid="office-floor" aria-label={`Lantai ${floor.level}: ${floor.name}`}>
          <header className="mb-2 flex flex-wrap items-center gap-2">
            <span className="rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-xs text-slate-300">Lt. {floor.level}</span>
            <h3 className="text-sm font-medium text-slate-200">{floor.name}</h3>
            {floor.mission_status && <StatusBadge status={floor.mission_status} />}
            {floor.kill_switch && <KillSwitchBadge />}
          </header>
          {floor.rooms.length === 0 ? (
            <p className="text-sm text-slate-500">Belum ada AI Employee di lantai ini — approve Mission Plan untuk mengisi kantor.</p>
          ) : (
            <div className="flex flex-wrap gap-3">
              {floor.rooms.map((room) => (
                <Room key={room.key} room={room} onSelect={onSelect} patternId={`floor-${floor.key}-${room.key}`} />
              ))}
            </div>
          )}
        </section>
      ))}
    </div>
  );
}
