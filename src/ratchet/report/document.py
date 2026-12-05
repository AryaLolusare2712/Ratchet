"""A tiny document model rendered to Markdown or self-contained HTML.

Report content includes untrusted data (task inputs, tool output, model text),
so every string is redacted and, for HTML, escaped. The HTML has no scripts,
no external assets and a strict Content-Security-Policy.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Any

from ratchet.observe.redact import NULL_REDACTOR, Redactor


@dataclass
class Heading:
    """A section heading."""

    text: str
    level: int = 2


@dataclass
class Para:
    """A paragraph of plain text."""

    text: str
    note: bool = False


@dataclass
class Table:
    """A table with a header row."""

    header: list[str]
    rows: list[list[Any]]


@dataclass
class Code:
    """A preformatted block (diffs, YAML)."""

    text: str
    lang: str = ""


@dataclass
class Bullets:
    """A bullet list."""

    items: list[str]


Block = Heading | Para | Table | Code | Bullets


@dataclass
class Document:
    """An ordered list of blocks with a title."""

    title: str
    blocks: list[Block] = field(default_factory=list[Block])

    def add(self, *blocks: Block) -> Document:
        """Append blocks; returns self."""
        self.blocks.extend(blocks)
        return self

    # ------------------------------------------------------------------ markdown
    def to_markdown(self, redactor: Redactor = NULL_REDACTOR) -> str:
        """Render as GitHub-flavoured Markdown."""
        r = redactor.text
        out = [f"# {r(self.title)}", ""]
        for b in self.blocks:
            if isinstance(b, Heading):
                out += [f"{'#' * b.level} {r(b.text)}", ""]
            elif isinstance(b, Para):
                out += [f"> {r(b.text)}" if b.note else r(b.text), ""]
            elif isinstance(b, Bullets):
                out += [f"- {r(i)}" for i in b.items] + [""]
            elif isinstance(b, Code):
                out += [f"```{b.lang}", r(b.text).rstrip("\n"), "```", ""]
            else:
                out.append("| " + " | ".join(_md_cell(r(str(h))) for h in b.header) + " |")
                out.append("|" + "---|" * len(b.header))
                out += ["| " + " | ".join(_md_cell(r(_fmt(c))) for c in row) + " |" for row in b.rows]
                out.append("")
        return "\n".join(out).rstrip() + "\n"

    # ------------------------------------------------------------------ html
    def to_html(self, redactor: Redactor = NULL_REDACTOR) -> str:
        """Render as one self-contained HTML page (no scripts, no external requests)."""

        def e(s: Any) -> str:
            return html.escape(redactor.text(_fmt(s)))

        body: list[str] = []
        for b in self.blocks:
            if isinstance(b, Heading):
                lvl = min(max(b.level, 2), 4)
                body.append(f"<h{lvl}>{e(b.text)}</h{lvl}>")
            elif isinstance(b, Para):
                body.append(f'<p class="{"note" if b.note else ""}">{e(b.text)}</p>')
            elif isinstance(b, Bullets):
                body.append("<ul>" + "".join(f"<li>{e(i)}</li>" for i in b.items) + "</ul>")
            elif isinstance(b, Code):
                body.append(f"<pre><code>{_diff_html(redactor.text(b.text)) if b.lang == 'diff' else e(b.text)}</code></pre>")
            else:
                head = "".join(f"<th>{e(h)}</th>" for h in b.header)
                rows = "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in row) + "</tr>" for row in b.rows)
                body.append(f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>')
        return _PAGE.format(title=e(self.title), body="\n".join(body))


def _fmt(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.4g}"
    if value is None:
        return "-"
    return str(value)


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _diff_html(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        cls = (
            "add"
            if line.startswith("+") and not line.startswith("+++")
            else "del"
            if line.startswith("-") and not line.startswith("---")
            else ""
        )
        lines.append(f'<span class="{cls}">{html.escape(line)}</span>' if cls else html.escape(line))
    return "\n".join(lines)


_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; --fg:#1d2330; --muted:#5b6475; --bg:#ffffff; --line:#dde2ea; --head:#f3f5f9;
  --add:#e6f6ea; --del:#fdeaea; --accent:#3651c9; }}
@media (prefers-color-scheme: dark) {{ :root {{ --fg:#e6e9ef; --muted:#9aa3b5; --bg:#14171e; --line:#2b313d; --head:#1c212b;
  --add:#173323; --del:#3a1d1f; --accent:#8ea2ff; }} }}
body {{ font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--fg); background: var(--bg);
  max-width: 1100px; margin: 2rem auto; padding: 0 1.25rem; }}
h1 {{ font-size: 1.6rem; margin-bottom: .25rem; }} h2 {{ margin-top: 2rem; border-bottom: 1px solid var(--line); padding-bottom: .3rem; }}
.note {{ color: var(--muted); border-left: 3px solid var(--accent); padding-left: .75rem; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; margin: .75rem 0; font-variant-numeric: tabular-nums; }}
th, td {{ border: 1px solid var(--line); padding: .35rem .6rem; text-align: left; vertical-align: top; }}
th {{ background: var(--head); }}
pre {{ background: var(--head); padding: .8rem; overflow-x: auto; border-radius: 6px; font-size: 13px; }}
.add {{ background: var(--add); display: inline-block; width: 100%; }} .del {{ background: var(--del); display: inline-block; width: 100%; }}
</style>
</head>
<body>
<h1>{title}</h1>
{body}
</body>
</html>
"""
