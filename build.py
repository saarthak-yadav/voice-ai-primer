#!/usr/bin/env python3
"""Rebuild index.html from https://voiceaiandvoiceagents.com/ (CC0).

    python3 build.py            # fetch the live page, rewrite index.html only if the text changed
    python3 build.py page.html  # build from a saved copy instead

Each numbered chapter becomes one unit with its own Speeedy link. A chapter whose intro is only a heading
(chapter 5) is split at its subsections instead. Images are dropped; captions stay. Stdlib only.
Exit code 0 always; prints "changed" or "unchanged".
"""
import base64, datetime, hashlib, html, re, sys, urllib.request
from html.parser import HTMLParser

SRC = "https://voiceaiandvoiceagents.com/"
OUT = "index.html"
SPEEEDY = "https://speeedy.pages.dev/#/read/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:159.0) Gecko/20100101 Firefox/159.0"

KEEP = {"h1", "h2", "h3", "h4", "p", "ul", "ol", "li", "a", "strong", "em", "b", "i", "code", "pre", "sup",
        "table", "thead", "tbody", "tr", "td", "th", "blockquote", "br"}
DROP = {"img", "svg", "script", "style", "figure", "picture", "video", "nav", "header", "footer", "button"}
VOID = {"br", "img", "hr", "source", "meta", "link", "input"}
BLOCK = {"h1", "h2", "h3", "h4", "p", "li", "pre", "tr", "blockquote", "table"}


class Clean(HTMLParser):
    """Keep <main> only, whitelist tags, drop images."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out, self.in_main, self.skip, self.stack = [], False, 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "main":
            self.in_main = True
            return
        if not self.in_main:
            return
        if tag in VOID:
            if not self.skip and tag == "br":
                self.out.append("<br>")
            return
        dropping = self.skip or tag in DROP
        self.stack.append((tag, dropping and not self.skip))
        if dropping:
            self.skip += 1 if self.stack[-1][1] else 0
            return
        if tag in KEEP:
            extra = ""
            if tag == "a" and a.get("href"):
                extra = f' href="{html.escape(a["href"], quote=True)}"'
            if tag in ("h1", "h2", "h3") and a.get("id"):
                extra = f' id="{html.escape(a["id"], quote=True)}"'
            self.out.append(f"<{tag}{extra}>")

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
            return
        if not self.in_main or tag in VOID or all(t != tag for t, _ in self.stack):
            return
        while self.stack:
            t, opened_skip = self.stack.pop()
            if opened_skip:
                self.skip -= 1
            elif not self.skip and t in KEEP:
                self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, d):
        if self.in_main and not self.skip:
            self.out.append(d)

    def handle_entityref(self, n):
        self.handle_data(f"&{n};")

    def handle_charref(self, n):
        self.handle_data(f"&#{n};")


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in BLOCK:
            self.parts.append("\n\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self.parts.append("\n\n")

    def handle_data(self, d):
        self.parts.append(d)


def to_text(fragment):
    p = Text()
    p.feed(fragment)
    blocks = [re.sub(r"\s+", " ", b).strip(" |") for b in "".join(p.parts).split("\n\n")]
    return "\n\n".join(b for b in blocks if b)


def words(t):
    return len(t.split())


def units(main_html):
    """[(title, sub, html)] for each numbered chapter, chapter 5 style split at h2."""
    chapters = re.split(r"(?=<h1[ >])", main_html)
    out = []
    for ch in chapters:
        m = re.match(r"<h1[^>]*>(.*?)</h1>", ch, re.S)
        if not m:
            continue
        title = to_text(m.group(1))
        if not re.match(r"\d+\.", title):
            continue  # Contributors etc.
        parts = re.split(r"(?=<h2[ >])", ch)
        intro = to_text(re.sub(r"<h1[^>]*>.*?</h1>", "", parts[0], flags=re.S))
        if len(parts) > 1 and words(intro) < 30:
            for k, part in enumerate(parts[1:]):
                h2 = to_text(re.match(r"<h2[^>]*>(.*?)</h2>", part, re.S).group(1))
                if k == 0:
                    out.append((f"{title} · {h2}", False, parts[0] + part))
                else:
                    out.append((h2, True, part))
        else:
            out.append((title, False, ch))
    return out


def build(page):
    c = Clean()
    c.feed(page)
    main = re.sub(r"\n\s*\n+", "\n", "".join(c.out))
    us = units(main)
    if len(us) < 10:
        sys.exit(f"ABORT: only {len(us)} units found; the source layout probably changed")
    texts = [to_text(h) for _, _, h in us]
    digest = hashlib.sha256("\n\n".join(texts).encode()).hexdigest()[:16]
    return us, texts, digest, sum(map(words, texts))


def link(text):
    return SPEEEDY + base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def render(us, texts, digest, total, today):
    e = html.escape
    toc, body = [], []
    for n, ((title, sub, frag), text) in enumerate(zip(us, texts), 1):
        w = words(text)
        mins = max(1, round(w / 500))
        cls = ' class="sub"' if sub else ""
        toc.append(f'<li{cls}><a href="#u{n}">{e(title)}</a> <span class="m">{w:,} words · {mins} min at 500 WPM</span> '
                   f'<a class="sp" href="{link(text)}">Speeedy</a></li>')
        body.append(f'<section id="u{n}"><p class="top"><a href="{link(text)}">Read in Speeedy</a> · '
                    f'<a href="#toc">Contents</a></p>\n{frag.strip()}\n</section>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Voice AI Primer</title>
<meta name="source-digest" content="{digest}">
<style>
:root{{--bg:#fbfaf7;--fg:#1d1d1b;--mute:#6b6a66;--link:#1f5fbf;--line:#e3e1db}}
@media (prefers-color-scheme:dark){{:root{{--bg:#121212;--fg:#e8e6e1;--mute:#9a988f;--link:#7fb0ff;--line:#2c2c2a}}}}
body{{background:var(--bg);color:var(--fg);font:17px/1.6 Georgia,serif;margin:0 auto;max-width:42rem;padding:0 16px 4rem}}
a{{color:var(--link)}} h1{{font-size:1.6rem;margin:1.5rem 0 .3rem}} section h1,section h2{{font-size:1.4rem;border-top:1px solid var(--line);padding-top:1.5rem}}
section h1+h2{{border:0;padding-top:0}}
.m{{color:var(--mute);font-size:.85rem;display:block}} .sp{{font:600 .85rem system-ui,sans-serif}}
#toc+p+ol li{{margin:.7rem 0}} li.sub{{margin-left:1.2rem}} .top{{font:.85rem system-ui,sans-serif;margin-top:2rem}}
table{{border-collapse:collapse;display:block;overflow-x:auto;font-size:.85rem}} td,th{{border:1px solid var(--line);padding:4px 6px}}
pre{{overflow-x:auto;font-size:.8rem}}
</style></head><body>
<h1 id="toc">Voice AI &amp; Voice Agents: An Illustrated Primer</h1>
<p class="m">From <a href="{SRC}">voiceaiandvoiceagents.com</a> (CC0), last synced {today}. Diagrams not included. {total:,} words, about {round(total / 500)} min at 500 WPM. Rebuilt automatically when the source text changes.</p>
<ol>{"".join(toc)}</ol>
{"".join(body)}
</body></html>
"""


def main():
    if len(sys.argv) > 1:
        page = open(sys.argv[1], encoding="utf-8").read()
    else:
        req = urllib.request.Request(SRC, headers={"User-Agent": UA, "Accept": "text/html"})
        page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
    us, texts, digest, total = build(page)
    try:
        old = re.search(r'name="source-digest" content="(\w+)"', open(OUT, encoding="utf-8").read())
    except FileNotFoundError:
        old = None
    if old and old.group(1) == digest:
        print("unchanged", digest)
        return
    open(OUT, "w", encoding="utf-8").write(render(us, texts, digest, total, datetime.date.today().isoformat()))
    print("changed", digest, f"{len(us)} units, {total:,} words")


if __name__ == "__main__":
    main()
