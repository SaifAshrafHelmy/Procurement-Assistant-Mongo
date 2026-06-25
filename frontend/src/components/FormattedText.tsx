import type { ReactNode } from "react";

/** Inline: render **bold** spans; everything else is plain text. */
function renderInline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      <span key={i}>{part}</span>
    ),
  );
}

const isTableRow = (s: string) => /^\|.*\|/.test(s.trim());
const isSeparator = (s: string) => s.includes("-") && /^\|?[\s:|-]+\|?$/.test(s.trim());

/** Split a markdown table row into trimmed cells, dropping the outer pipes. */
function cells(line: string): string[] {
  const parts = line.trim().split("|");
  if (parts.length && parts[0].trim() === "") parts.shift();
  if (parts.length && parts[parts.length - 1].trim() === "") parts.pop();
  return parts.map((p) => p.trim());
}

/** Lightweight markdown: tables, bullet lists, **bold**, and paragraphs. */
export function FormattedText({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];

  const flushBullets = (key: string) => {
    if (bullets.length) {
      blocks.push(
        <ul key={key}>
          {bullets.map((b, i) => (
            <li key={i}>{renderInline(b)}</li>
          ))}
        </ul>,
      );
      bullets = [];
    }
  };

  let i = 0;
  while (i < lines.length) {
    const t = lines[i].trim();

    // Table = a header row immediately followed by a |---|---| separator.
    if (isTableRow(t) && i + 1 < lines.length && isSeparator(lines[i + 1])) {
      flushBullets(`u${i}`);
      const header = cells(t);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && isTableRow(lines[i])) {
        rows.push(cells(lines[i]));
        i += 1;
      }
      blocks.push(
        <div className="table-wrap" key={`tbl${i}`}>
          <table className="md-table">
            <thead>
              <tr>
                {header.map((h, j) => (
                  <th key={j}>{renderInline(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, ri) => (
                <tr key={ri}>
                  {header.map((_, ci) => (
                    <td key={ci}>{renderInline(r[ci] ?? "")}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    if (/^[-*•]\s+/.test(t)) {
      bullets.push(t.replace(/^[-*•]\s+/, ""));
      i += 1;
      continue;
    }

    flushBullets(`u${i}`);
    if (t) blocks.push(<p key={`p${i}`}>{renderInline(t)}</p>);
    i += 1;
  }
  flushBullets("uEnd");

  return <div className="formatted">{blocks}</div>;
}

/** Remove markdown table blocks from text (used when a chart renders the same
 *  data, so we don't show it twice; the full table stays in the query panel). */
export function stripMarkdownTables(text: string): string {
  const lines = text.split("\n");
  const out: string[] = [];
  let i = 0;
  while (i < lines.length) {
    if (isTableRow(lines[i]) && i + 1 < lines.length && isSeparator(lines[i + 1])) {
      i += 2;
      while (i < lines.length && isTableRow(lines[i])) i += 1;
      continue; // drop the whole table block
    }
    out.push(lines[i]);
    i += 1;
  }
  return out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}
