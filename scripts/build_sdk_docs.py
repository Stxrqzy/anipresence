"""Build offline, versioned searchable SDK documentation without web dependencies."""
import argparse
import html
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.0"


def inline(value):
    value = html.escape(value)
    value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
    value = re.sub(r"\[([^\[\]<>]+)\]\((https://(?:github\.com/Stxrqzy/|stxrqzy\.github\.io/)[\w./-]+)\)",
                   r'<a href="\2">\1</a>', value)
    value = value.replace("[Visual builder](BUILDER.md)", '<a href="builder.md">Visual builder</a>')
    marketplace = "https://anipresence-marketplace.tnahexy.workers.dev/#/extensions"
    value = value.replace(f"[Marketplace]({marketplace})", f'<a href="{marketplace}">Marketplace</a>')
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)


def render_markdown(text):
    """Render the deliberately small documentation subset; raw HTML stays escaped."""
    output: list[str] = []
    paragraph: list[str] = []
    code: list[str] | None = None
    rows: list[list[str]] = []

    def flush():
        if paragraph:
            output.append("<p>"+inline(" ".join(paragraph))+"</p>")
            paragraph.clear()
        if rows:
            output.append("<div class=table-wrap><table>")
            for index, row in enumerate(rows):
                tag = "th" if index == 0 else "td"
                output.append("<tr>"+"".join(f"<{tag}>"+inline(cell)+f"</{tag}>" for cell in row)+"</tr>")
            output.append("</table></div>")
            rows.clear()

    for line in text.splitlines():
        if line.startswith("```"):
            flush()
            if code is None:
                code = []
            else:
                output.append("<pre><code>"+html.escape("\n".join(code))+"</code></pre>")
                code = None
        elif code is not None:
            code.append(line)
        elif line.startswith("|"):
            if not re.fullmatch(r"[\s|:\-]+", line):
                rows.append([part.strip() for part in line.strip().strip("|").split("|")])
        elif line.startswith("- ") or re.match(r"\d+\. ", line):
            flush()
            output.append("<p class=list-item>"+inline(line)+"</p>")
        elif not line.strip():
            flush()
        else:
            paragraph.append(line.strip())
    flush()
    if code is not None:
        raise ValueError("Unclosed documentation code block")
    return "\n".join(output)


def build(output):
    output = Path(output)
    if output.exists():
        raise ValueError("Choose a new documentation output directory")
    readme = (ROOT / "docs/sdk" / VERSION / "README.md").read_text(encoding="utf-8")
    parts = re.split(r"^## (.+)$", readme, flags=re.MULTILINE)
    sections = [("Overview", parts[0].split("\n", 1)[1])]
    sections.extend(zip(parts[1::2], parts[2::2]))
    # Append the guide so existing topic anchors in the reference stay stable.
    guide = ROOT / "docs/sdk" / VERSION / "BUILDER.md"
    topics = re.split(r"^#{1,2} (.+)$", guide.read_text(encoding="utf-8"), flags=re.MULTILINE)
    sections.extend(zip(topics[1::2], topics[2::2]))
    navigation, body = [], []
    for index, (title, text) in enumerate(sections):
        identity = "topic-"+str(index)
        navigation.append(f'<a href="#{identity}" data-link="{identity}">'+html.escape(title)+"</a>")
        body.append(f'<section id="{identity}" data-topic><h2>'+html.escape(title)+"</h2>"+render_markdown(text)+"</section>")
    target = output / VERSION
    target.mkdir(parents=True)
    for name in ("manifest", "rules"):
        shutil.copyfile(ROOT / "anipresence_sdk/schemas" / (name+".schema.json"), target / (name+".schema.json"))
    shutil.copyfile(ROOT / "docs/sdk" / VERSION / "README.md", target / "reference.md")
    shutil.copyfile(guide, target / "builder.md")
    page = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'">
<title>AniPresence Plugin SDK 1.0.0</title><link rel="stylesheet" href="../style.css"></head>
<body><header><span class="brand">AniPresence</span><span>Plugin SDK <b>1.0.0</b></span></header>
<div class="layout"><aside><label for="search">Search documentation</label>
<input id="search" type="search" placeholder="Permissions, fixtures, signing…" autocomplete="off">
<p id="results" aria-live="polite"></p><nav aria-label="SDK topics">NAVIGATION</nav>
<div class="schemas"><a href="manifest.schema.json">Manifest schema</a><a href="rules.schema.json">Rules schema</a>
<a href="reference.md">Markdown reference</a><a href="builder.md">Visual builder guide</a></div></aside>
<main><h1>Build anime Extensions.</h1><p class="intro">The declarative AniPresence Plugin SDK.
Versioned reference · offline search · no analytics</p>SECTIONS
<p id="empty" hidden>No matching topics. Try a shorter search.</p></main></div>
<script src="../search.js"></script></body></html>"""
    (target / "index.html").write_text(page.replace("NAVIGATION", "\n".join(navigation)).replace("SECTIONS", "\n".join(body)), encoding="utf-8")
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>AniPresence Plugin SDK</title>'
        '<h1>AniPresence Plugin SDK</h1><a href="1.0.0/">Read version 1.0.0</a></html>', encoding="utf-8")
    for name in ("search.js", "style.css"):
        shutil.copyfile(ROOT / "docs/sdk/site" / name, output / name)
    (output / ".nojekyll").write_text("")
    return {"directory": str(output.resolve()), "version": VERSION, "topics": len(sections), "published": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    import json
    print(json.dumps(build(args.output)))
