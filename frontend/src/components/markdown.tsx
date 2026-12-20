// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { Fragment } from "react";
import { parseInline, parseMarkdown } from "@/lib/markdown";

function InlineText({ text }: { text: string }) {
  return (
    <>
      {parseInline(text).map((seg, i) => {
        if (seg.type === "bold") return <strong key={i}>{seg.text}</strong>;
        if (seg.type === "code") {
          return (
            <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">
              {seg.text}
            </code>
          );
        }
        return <Fragment key={i}>{seg.text}</Fragment>;
      })}
    </>
  );
}

/** Rendu Markdown minimal (voir lib/markdown.ts), sans HTML brut ni dependance externe. */
export function MarkdownView({ source }: { source: string }) {
  const blocks = parseMarkdown(source);
  if (blocks.length === 0) {
    return <p className="text-sm text-muted-foreground">Rapport vide.</p>;
  }
  return (
    <div className="space-y-3 text-sm leading-relaxed">
      {blocks.map((b, i) => {
        switch (b.type) {
          case "heading": {
            const cls =
              b.level === 1
                ? "text-lg font-semibold"
                : b.level === 2
                  ? "mt-2 text-base font-semibold"
                  : "text-sm font-semibold uppercase text-muted-foreground";
            if (b.level === 1)
              return (
                <h3 key={i} className={cls}>
                  <InlineText text={b.text} />
                </h3>
              );
            if (b.level === 2)
              return (
                <h4 key={i} className={cls}>
                  <InlineText text={b.text} />
                </h4>
              );
            return (
              <h5 key={i} className={cls}>
                <InlineText text={b.text} />
              </h5>
            );
          }
          case "paragraph":
            return (
              <p key={i}>
                <InlineText text={b.text} />
              </p>
            );
          case "list": {
            const items = b.items.map((it, j) => (
              <li key={j}>
                <InlineText text={it} />
              </li>
            ));
            return b.ordered ? (
              <ol key={i} className="list-decimal space-y-1 pl-5">
                {items}
              </ol>
            ) : (
              <ul key={i} className="list-disc space-y-1 pl-5">
                {items}
              </ul>
            );
          }
          case "code":
            return (
              <pre key={i} className="overflow-x-auto rounded-md bg-muted p-2 font-mono text-xs">
                {b.text}
              </pre>
            );
          case "table":
            return (
              <div key={i} className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border">
                      {b.header.map((h, j) => (
                        <th
                          key={j}
                          className="px-2 py-1 text-left font-medium text-muted-foreground"
                        >
                          <InlineText text={h} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {b.rows.map((r, j) => (
                      <tr key={j} className="border-b border-border last:border-0">
                        {r.map((c, k) => (
                          <td key={k} className="px-2 py-1">
                            <InlineText text={c} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
        }
      })}
    </div>
  );
}
