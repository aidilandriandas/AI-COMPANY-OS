import { useState } from "react";
import type { BrainTreeNode, BrainTreeNote } from "../../types/api";

export interface TreeFilter {
  type: string;
  mission: string;
  tag: string;
}

function matches(note: BrainTreeNote, filter: TreeFilter): boolean {
  if (filter.type && note.note_type !== filter.type) return false;
  if (filter.mission && note.mission !== filter.mission) return false;
  if (filter.tag && !note.tags.includes(filter.tag)) return false;
  return true;
}

function countNotes(node: BrainTreeNode, filter: TreeFilter): number {
  if (node.kind === "note") return matches(node, filter) ? 1 : 0;
  return node.children.reduce((sum, child) => sum + countNotes(child, filter), 0);
}

interface Props {
  nodes: BrainTreeNode[];
  selected: string | null;
  filter: TreeFilter;
  onSelect: (path: string) => void;
}

export function FileTree({ nodes, selected, filter, onSelect }: Props) {
  const filtering = Boolean(filter.type || filter.mission || filter.tag);
  return (
    <ul className="space-y-0.5 text-sm" role="tree" aria-label="Isi vault Brain">
      {nodes.map((node) => (
        <TreeItem key={node.path} node={node} depth={0} selected={selected} filter={filter} filtering={filtering} onSelect={onSelect} />
      ))}
    </ul>
  );
}

function TreeItem({
  node,
  depth,
  selected,
  filter,
  filtering,
  onSelect,
}: {
  node: BrainTreeNode;
  depth: number;
  selected: string | null;
  filter: TreeFilter;
  filtering: boolean;
  onSelect: (path: string) => void;
}) {
  const [open, setOpen] = useState(() => depth > 0 || Boolean(selected?.startsWith(`${node.path}/`)));
  const indent = { paddingLeft: `${depth * 12 + 4}px` };

  if (node.kind === "note") {
    if (!matches(node, filter)) return null;
    const active = selected === node.path;
    return (
      <li role="treeitem" aria-selected={active}>
        <button
          type="button"
          onClick={() => onSelect(node.path)}
          style={indent}
          title={node.path}
          className={`flex w-full items-center gap-1.5 truncate rounded px-1 py-0.5 text-left ${
            active ? "bg-indigo-500/20 text-indigo-200" : "text-slate-300 hover:bg-slate-800"
          }`}
        >
          <span className="text-slate-500">•</span>
          <span className="truncate">{node.title}</span>
          {node.pinned && <span title="Pinned">📌</span>}
          {node.locked && <span title="Terkunci">🔒</span>}
          {node.has_secrets && (
            <span title="Berisi kemungkinan rahasia — tidak diindeks" className="text-rose-400">
              ⚠
            </span>
          )}
          {node.trust === "unverified" && !node.has_secrets && (
            <span title="Belum terverifikasi" className="text-[10px] text-amber-400">
              ?
            </span>
          )}
        </button>
      </li>
    );
  }

  const count = countNotes(node, filter);
  if (filtering && count === 0) return null;
  const expanded = open || filtering;
  return (
    <li role="treeitem" aria-expanded={expanded} aria-selected={false}>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        style={indent}
        className="flex w-full items-center gap-1.5 rounded px-1 py-0.5 text-left text-slate-200 hover:bg-slate-800"
      >
        <span className="w-3 text-xs text-slate-500">{expanded ? "▾" : "▸"}</span>
        <span className="truncate">{node.name}</span>
        <span className="ml-auto text-xs text-slate-500">{count}</span>
      </button>
      {expanded && node.children.length > 0 && (
        <ul role="group">
          {node.children.map((child) => (
            <TreeItem key={child.path} node={child} depth={depth + 1} selected={selected} filter={filter} filtering={filtering} onSelect={onSelect} />
          ))}
        </ul>
      )}
    </li>
  );
}
