import type { KeyboardEvent } from "react";
import { AvatarGlyph } from "../components/company/Avatar";
import { EMPLOYEE_STATUS_LABELS } from "../components/company/labels";
import { KillSwitchBadge, StatusBadge } from "../components/missions/StatusBadge";
import type { OfficeEmployee, OfficeFloor, OfficeRoom } from "../types/api";

/**
 * AI Office v2 — denah SVG yang digambar dari DATA (lantai = misi, ruangan = departemen,
 * meja = AI Employee). Status, speech bubble, progres, dan label provider berasal dari backend
 * (snapshot + event WebSocket); tidak ada status acak. Semua bentuk digambar sendiri (aset orisinal).
 * `animate=false` (Low Power) mematikan semua animasi.
 */
const CELL_W = 150;
const CELL_H = 166;
const HEADER = 30;
const PAD = 10;
const MAX_COLS = 4;

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

/** Memecah kalimat menjadi maksimal dua baris pendek untuk speech bubble. */
export function bubbleLines(text: string, width = 24): string[] {
  const words = text.replace(/\s+/g, " ").trim().split(" ");
  const lines: string[] = [""];
  for (const word of words) {
    const current = lines[lines.length - 1];
    if (!current) lines[lines.length - 1] = word;
    else if (`${current} ${word}`.length <= width) lines[lines.length - 1] = `${current} ${word}`;
    else if (lines.length < 2) lines.push(word);
    else {
      lines[1] = `${truncate(lines[1], width - 1)}…`;
      break;
    }
  }
  return lines.map((line) => truncate(line, width));
}

/** Kalimat speech bubble: tugas saat ini, dari backend. Kosong bila agent tidak sedang mengerjakan apa pun. */
export function bubbleText(e: OfficeEmployee): string | null {
  if (e.status === "disabled") return null;
  if (e.status === "working" || e.status === "waiting" || e.status === "error") {
    return e.status_message || (e.current_task ? `Tugas: ${e.current_task}` : null);
  }
  if (e.run_status === "queued") return `Antre: ${e.current_task ?? "tugas"}`;
  if (e.run_status === "paused") return `Dijeda: ${e.current_task ?? "tugas"}`;
  return null;
}

function SpeechBubble({ text, tone }: { text: string; tone: "default" | "warn" | "error" }) {
  const lines = bubbleLines(text);
  const fill = tone === "error" ? "#3f1d2b" : tone === "warn" ? "#3a2d12" : "#1e293b";
  const stroke = tone === "error" ? "#fb7185" : tone === "warn" ? "#fbbf24" : "#475569";
  const h = 10 + lines.length * 12;
  return (
    <g data-testid="speech-bubble">
      <rect x={8} y={2} width={CELL_W - 16} height={h} rx={7} fill={fill} stroke={stroke} />
      <path d={`M ${CELL_W / 2 - 5} ${2 + h} L ${CELL_W / 2} ${8 + h} L ${CELL_W / 2 + 5} ${2 + h} Z`} fill={fill} stroke={stroke} />
      <rect x={CELL_W / 2 - 4} y={h} width={8} height={3} fill={fill} />
      {lines.map((line, i) => (
        <text key={i} x={CELL_W / 2} y={14 + i * 12} textAnchor="middle" fontSize={9.5} fill="#e2e8f0">
          {line}
        </text>
      ))}
    </g>
  );
}

function StatusIcon({ status, animate }: { status: OfficeEmployee["status"]; animate: boolean }) {
  if (status === "waiting") {
    // jam pasir
    return (
      <g transform="translate(112 50)" aria-hidden data-testid="icon-waiting">
        <path d="M0 0 H12 L7 7 L12 14 H0 L5 7 Z" fill="#fbbf24" opacity={0.9} />
      </g>
    );
  }
  if (status === "error") {
    return (
      <g transform="translate(110 48)" aria-hidden className={animate ? "animate-pulse" : undefined} data-testid="icon-error">
        <path d="M8 0 L16 15 H0 Z" fill="#fb7185" />
        <text x={8} y={13} textAnchor="middle" fontSize={10} fontWeight={700} fill="#1f0a10">
          !
        </text>
      </g>
    );
  }
  return null;
}

function Desk({ employee, x, y, onSelect, animate }: { employee: OfficeEmployee; x: number; y: number; onSelect: (id: string) => void; animate: boolean }) {
  const label = `${employee.name}, ${employee.title}, status ${EMPLOYEE_STATUS_LABELS[employee.status]}${employee.current_task ? `, tugas: ${employee.current_task}` : ""}`;
  const onKey = (e: KeyboardEvent<SVGGElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelect(employee.id);
    }
  };
  const bubble = bubbleText(employee);
  const working = employee.status === "working";
  const lampOff = employee.status === "disabled";
  const progress = employee.step_total > 0 ? employee.step_index / employee.step_total : null;
  return (
    <g
      role="button"
      tabIndex={0}
      aria-label={label}
      data-testid="office-avatar"
      data-employee-id={employee.id}
      data-status={employee.status}
      className="cursor-pointer outline-none [&:focus-visible>rect.focus]:stroke-indigo-400"
      onClick={() => onSelect(employee.id)}
      onKeyDown={onKey}
      transform={`translate(${x} ${y})`}
    >
      <title>{label}</title>
      <rect className="focus" x={4} y={2} width={CELL_W - 8} height={CELL_H - 6} rx={10} fill="transparent" stroke="transparent" strokeWidth={2} />
      {employee.status === "error" && (
        <rect x={18} y={70} width={CELL_W - 36} height={32} rx={6} fill="#fb7185" opacity={0.14} className={animate ? "animate-pulse" : undefined} />
      )}
      {bubble && <SpeechBubble text={bubble} tone={employee.status === "error" ? "error" : employee.status === "waiting" ? "warn" : "default"} />}
      {/* meja + monitor */}
      <rect x={24} y={86} width={CELL_W - 48} height={14} rx={3} fill={lampOff ? "#1e293b" : "#334155"} />
      <rect x={CELL_W / 2 - 15} y={72} width={30} height={16} rx={2} fill={working ? "#0e7490" : "#1e293b"} stroke="#475569" />
      {working && (
        <g aria-hidden data-testid="typing">
          {[0, 1, 2].map((i) => (
            <circle
              key={i}
              cx={CELL_W / 2 - 7 + i * 7}
              cy={80}
              r={1.6}
              fill="#a5f3fc"
              className={animate ? "animate-pulse" : undefined}
              style={animate ? { animationDelay: `${i * 0.2}s` } : undefined}
            />
          ))}
        </g>
      )}
      <AvatarGlyph
        code={employee.code}
        status={employee.status}
        executive={!!employee.executive_role}
        x={CELL_W / 2}
        y={54}
        size={34}
        animate={animate}
        avatar={employee.avatar}
      />
      <StatusIcon status={employee.status} animate={animate} />
      <text x={CELL_W / 2} y={116} textAnchor="middle" fontSize={12} fill={lampOff ? "#64748b" : "#e2e8f0"} fontWeight={600}>
        {truncate(employee.name, 18)}
      </text>
      <text x={CELL_W / 2} y={129} textAnchor="middle" fontSize={10} fill="#94a3b8">
        {truncate(employee.title, 22)}
      </text>
      <g data-testid="provider-label">
        {employee.provider_mock ? (
          <>
            <rect x={CELL_W / 2 - 48} y={134} width={30} height={12} rx={3} fill="#451a03" stroke="#f59e0b" strokeWidth={0.8} />
            <text x={CELL_W / 2 - 33} y={143} textAnchor="middle" fontSize={8} fontWeight={700} fill="#fcd34d">
              MOCK
            </text>
            <text x={CELL_W / 2 - 14} y={143} fontSize={8.5} fill="#94a3b8">
              {truncate(`${employee.provider}/${employee.model}`, 18)}
            </text>
          </>
        ) : (
          <text x={CELL_W / 2} y={143} textAnchor="middle" fontSize={8.5} fill="#94a3b8">
            {truncate(`${employee.provider}/${employee.model}`, 26)}
          </text>
        )}
      </g>
      {progress !== null && (
        <g data-testid="desk-progress">
          <rect x={24} y={151} width={CELL_W - 48} height={4} rx={2} fill="#1e293b" />
          <rect x={24} y={151} width={(CELL_W - 48) * progress} height={4} rx={2} fill="#34d399" />
        </g>
      )}
      {employee.open_tasks > 0 && (
        <g transform={`translate(${CELL_W - 32} 64)`}>
          <rect width={22} height={16} rx={8} fill="#312e81" />
          <text x={11} y={12} textAnchor="middle" fontSize={10} fill="#c7d2fe">
            {employee.open_tasks}
          </text>
        </g>
      )}
    </g>
  );
}

function Room({ room, onSelect, patternId, animate }: { room: OfficeRoom; onSelect: (id: string) => void; patternId: string; animate: boolean }) {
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
        <Desk key={e.id} employee={e} x={PAD + (i % cols) * CELL_W} y={HEADER + Math.floor(i / cols) * CELL_H} onSelect={onSelect} animate={animate} />
      ))}
    </svg>
  );
}

export function OfficeMap({ floors, onSelect, animate = true }: { floors: OfficeFloor[]; onSelect: (id: string) => void; animate?: boolean }) {
  return (
    <div className="space-y-4" data-testid="office-map">
      {floors.map((floor) => (
        <section key={floor.key} className="rounded-xl border border-slate-800 bg-slate-900/40 p-3" data-testid="office-floor" aria-label={`Lantai ${floor.level}: ${floor.name}`}>
          <header className="mb-2 flex flex-wrap items-center gap-2">
            <span className="rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-xs text-slate-300">Lt. {floor.level}</span>
            <h3 className="text-sm font-medium text-slate-200">{floor.name}</h3>
            {floor.mission_status && <StatusBadge status={floor.mission_status} />}
            {floor.kill_switch && <KillSwitchBadge />}
            {floor.custom_layout && (
              <span className="text-xs text-slate-500" data-testid="custom-layout">
                · tata letak Office Editor
              </span>
            )}
          </header>
          {floor.rooms.length === 0 ? (
            <p className="text-sm text-slate-500">Belum ada AI Employee di lantai ini — approve Mission Plan untuk mengisi kantor.</p>
          ) : (
            <div className="flex flex-wrap gap-3">
              {floor.rooms.map((room) => (
                <Room key={room.key} room={room} onSelect={onSelect} patternId={`floor-${floor.key}-${room.key}`} animate={animate} />
              ))}
            </div>
          )}
        </section>
      ))}
    </div>
  );
}
