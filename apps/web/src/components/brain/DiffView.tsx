export function DiffView({ diff, emptyText = "Tidak ada perubahan." }: { diff: string; emptyText?: string }) {
  if (!diff.trim()) return <p className="text-sm text-slate-500">{emptyText}</p>;
  return (
    <pre className="max-h-[28rem] overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs leading-5">
      {diff.split("\n").map((line, i) => {
        let tone = "text-slate-400";
        if (line.startsWith("+++") || line.startsWith("---")) tone = "text-slate-500";
        else if (line.startsWith("+")) tone = "bg-emerald-500/10 text-emerald-300";
        else if (line.startsWith("-")) tone = "bg-rose-500/10 text-rose-300";
        else if (line.startsWith("@@")) tone = "text-sky-400";
        return (
          <div key={i} className={tone}>
            {line || " "}
          </div>
        );
      })}
    </pre>
  );
}
