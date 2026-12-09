import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { BrainLink } from "../../types/api";

const WIKILINK_RE = /(!?)\[\[([^[\]\n]+?)\]\]/g;
const FENCE_RE = /^(```|~~~)/;

/** Mengubah [[wikilink]] menjadi tautan markdown `wikilink:` (blok kode tidak disentuh). */
export function wikilinksToMarkdown(body: string): string {
  let inFence = false;
  return body
    .split("\n")
    .map((line) => {
      if (FENCE_RE.test(line.trim())) {
        inFence = !inFence;
        return line;
      }
      if (inFence) return line;
      // jangan ubah inline code
      return line
        .split(/(`[^`]*`)/)
        .map((part) =>
          part.startsWith("`")
            ? part
            : part.replace(WIKILINK_RE, (_m, _embed: string, inner: string) => {
                const [targetPart, alias] = inner.split("|", 2);
                const [target] = targetPart.split("#", 1);
                const label = (alias ?? targetPart).trim().replace(/([[\]\\])/g, "\\$1");
                return `[${label}](wikilink:${encodeURIComponent(target.trim())})`;
              }),
        )
        .join("");
    })
    .join("\n");
}

function urlTransform(url: string): string {
  if (url.startsWith("wikilink:")) return url;
  return defaultUrlTransform(url);
}

interface Props {
  body: string;
  links: BrainLink[];
  onOpenNote: (path: string) => void;
  onMissingLink?: (target: string) => void;
}

export function Markdown({ body, links, onOpenNote, onMissingLink }: Props) {
  const resolved = new Map(links.map((l) => [l.target.toLowerCase(), l.path]));
  return (
    <div className="brain-markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={urlTransform}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith("wikilink:")) {
              const target = decodeURIComponent(href.slice("wikilink:".length));
              const path = resolved.get(target.toLowerCase()) ?? null;
              if (path) {
                return (
                  <button type="button" className="wikilink" onClick={() => onOpenNote(path)} title={path}>
                    {children}
                  </button>
                );
              }
              return (
                <button
                  type="button"
                  className="wikilink wikilink-missing"
                  title={`Catatan "${target}" belum ada`}
                  onClick={() => onMissingLink?.(target)}
                  disabled={!onMissingLink}
                >
                  {children}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noopener noreferrer nofollow">
                {children}
              </a>
            );
          },
          // gambar eksternal tidak dimuat otomatis (privasi & keamanan)
          img: ({ alt, src }) => (
            <span className="text-xs text-slate-500" title={typeof src === "string" ? src : undefined}>
              [gambar: {alt || "tanpa teks"}]
            </span>
          ),
        }}
      >
        {wikilinksToMarkdown(body)}
      </ReactMarkdown>
    </div>
  );
}
