"""글 본문을 네이버 블로그(스마트에디터 ONE)에 붙여넣기 좋은 HTML로 바꾼다.

네이버 편집기는 붙여넣은 HTML의 CSS 클래스를 버리고 인라인 스타일만 읽는다.
그래서 사이트가 클래스로 꾸민 서식(강조 박스, 포인트 글씨, 형광펜, 표, 사진 설명)을
인라인 스타일로 옮긴다. 목록(ul/ol)은 붙여넣을 때 모양이 무너지기 쉬워
글머리표를 붙인 문단으로 바꾼다. 사진은 사이트 주소를 붙인 절대 주소로 바꾸고,
글 끝에는 태그를 #태그 로 붙인다.
"""

import html
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from django.conf import settings

# 테마별 색: 사이트 CSS 의 rgba 값을 흰 바탕 위에 칠한 단색으로 옮겼다.
THEMES = {
    "blue": {"point": "#2563eb", "soft": "#f1f5fe", "highlight": "#ffee99"},
    "teal": {"point": "#0f766e", "soft": "#eff6f6", "highlight": "#d9f8a5"},
    "violet": {"point": "#7c3aed", "soft": "#f7f3fe", "highlight": "#fcdcee"},
    "amber": {"point": "#b45309", "soft": "#fbf5f0", "highlight": "#d1e5fe"},
}
DEFAULT_THEME = {"point": "#1d4ed8", "soft": "#f1f5f9", "highlight": "#fde68a"}
HIGHLIGHTS = {
    "cbl-highlight-yellow": "#ffed96",
    "cbl-highlight-green": "#d9f8a5",
    "cbl-highlight-pink": "#fcdcee",
    "cbl-highlight-sky": "#d1e5fe",
    "yellow-highlight": "#fde68a",
}

FONT = "font-family:Arial,Malgun Gothic,sans-serif;"
P_STYLE = FONT + "font-size:16px;color:#333333;line-height:1.85;margin:0 0 12px;"
LINK_STYLE = "color:#2563eb;text-decoration:underline;"
HEADING_STYLE = {
    "h1": "font-size:1.6em;font-weight:bold;line-height:1.4;",
    "h2": "font-size:1.5em;font-weight:bold;line-height:1.4;",
    "h3": "font-size:1.25em;font-weight:bold;line-height:1.4;",
    "h4": "font-size:1.1em;font-weight:bold;line-height:1.4;",
    "h5": "font-size:1em;font-weight:bold;line-height:1.4;",
    "h6": "font-size:1em;font-weight:bold;line-height:1.4;",
}
CAPTION_STYLE = FONT + "text-align:center;font-size:13px;color:#6b7280;line-height:1.6;"
CELL_STYLE = FONT + "border:1px solid #cbd5e1;padding:10px 12px;text-align:center;vertical-align:middle;font-size:14px;line-height:1.6;color:#334155;"
HEADING_PX = {"h1":24,"h2":22,"h3":19,"h4":17,"h5":16,"h6":16}
SPACER = "<p>&nbsp;</p>"

BLOCK_TAGS = {
    "p", "div", "section", "article", "aside", "header", "footer", "main", "figure", "figcaption",
    "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "blockquote", "hr", "img",
    "iframe", "video", "pre",
}
DROP_TAGS = {
    "script", "style", "noscript", "ins", "button", "input", "form", "select", "textarea",
    "label", "svg", "canvas", "audio", "source", "object", "embed", "head", "title", "meta", "link",
}
KEEP_STYLE_PROPS = {"color", "background-color", "font-weight", "font-style", "text-decoration"}
POINT_CLASSES = {"cbl-ai-point", "blue-point"}
BULLETS = ("•", "◦", "▪")


def site_origin():
    return "https://" + settings.SITE_DOMAIN


def _classes(node):
    return set(node.get("class") or [])


def _abs(url, origin):
    url = (url or "").strip()
    if not url or url.lower().startswith(("javascript:", "data:")):
        return ""
    return urljoin(origin + "/", url)


def _attr(value):
    return html.escape(value or "", quote=True)


def _kept_style(node):
    kept = []
    for part in (node.get("style") or "").split(";"):
        name, _, value = part.partition(":")
        name, value = name.strip().lower(), value.strip()
        if name in KEEP_STYLE_PROPS and value and "var(" not in value and "url(" not in value.lower():
            kept.append(f"{name}:{value};")
    return "".join(kept)


def _theme_of(soup):
    for node in soup.find_all(class_=re.compile(r"^cbl-human-theme-")):
        for name in _classes(node):
            if name.startswith("cbl-human-theme-") and name[16:] in THEMES:
                return THEMES[name[16:]]
    return DEFAULT_THEME


def _point_color(node, theme):
    for name in _classes(node):
        if name.startswith("cbl-point-") and name[10:] in THEMES:
            return THEMES[name[10:]]["point"]
    if "blue-point" in _classes(node):
        return DEFAULT_THEME["point"]
    return theme["point"]


def _highlight_color(node, theme):
    classes = _classes(node)
    for name, color in HIGHLIGHTS.items():
        if name in classes:
            return color
    return theme["highlight"]


def _is_block(node):
    return isinstance(node, Tag) and node.name in BLOCK_TAGS


def _has_block_child(node):
    return any(_is_block(child) for child in node.descendants)


class _Converter:
    def __init__(self, theme, origin):
        self.theme = theme
        self.origin = origin

    # ---------- inline ----------
    def inline(self, node):
        if isinstance(node, Comment):
            return ""
        if isinstance(node, NavigableString):
            return html.escape(str(node), quote=False)
        if not isinstance(node, Tag) or node.name in DROP_TAGS:
            return ""
        inner = "".join(self.inline(child) for child in node.children)
        name = node.name
        classes = _classes(node)
        extra = _kept_style(node)

        if name == "br":
            return "<br>"
        if name == "img":
            return ""  # 문단 안 사진은 block 처리에서 따로 꺼낸다.
        if not inner.strip():
            return inner
        if name == "a":
            href = _abs(node.get("href"), self.origin)
            if not href:
                return inner
            return f'<a href="{_attr(href)}" style="{LINK_STYLE}">{inner}</a>'
        if classes & POINT_CLASSES or any(c.startswith("cbl-point-") for c in classes):
            style = f"font-weight:bold;color:{_point_color(node, self.theme)};"
            if "cbl-ai-point" in classes:
                style += "text-decoration:underline;"
            return f'<strong style="{style}"><font color="{_point_color(node, self.theme)}">{inner}</font></strong>'
        if name == "mark" or "cbl-ai-highlight" in classes or classes & set(HIGHLIGHTS):
            color = _highlight_color(node, self.theme)
            return f'<strong style="font-weight:bold;"><span style="background-color:{color};font-weight:bold;">{inner}</span></strong>'
        if name in ("strong", "b"):
            return f'<strong style="font-weight:bold;{extra}">{inner}</strong>'
        if name in ("em", "i"):
            return f'<em style="font-style:italic;{extra}">{inner}</em>'
        if name == "u":
            return f"<u>{inner}</u>"
        if name in ("del", "s", "strike"):
            return f"<del>{inner}</del>"
        if name == "code":
            return f'<code style="font-family:monospace;background-color:#f1f5f9;">{inner}</code>'
        if extra:
            return f'<span style="{extra}">{inner}</span>'
        return inner

    def inline_text(self, nodes):
        return "".join(self.inline(child) for child in nodes).strip()

    # ---------- blocks ----------
    def container(self, node):
        """자식들을 차례로 block 으로 바꾸고, 사이에 낀 글자는 문단으로 묶는다."""
        out, run = [], []

        def flush():
            text = self.inline_text(run)
            if text and text.replace("&nbsp;", "").strip():
                out.append(f'<p style="{P_STYLE}"><span style="{FONT}font-size:16px;color:#333333;">{text}</span></p>')
            run.clear()

        for child in node.children:
            if isinstance(child, Tag) and child.name in DROP_TAGS:
                continue
            if _is_block(child) or (isinstance(child, Tag) and _has_block_child(child) and child.name not in ("a",)):
                flush()
                out.extend(self.block(child))
            else:
                run.append(child)
        flush()
        return out

    def block(self, node):
        name = node.name
        classes = _classes(node)

        if classes & {"ai-inline-image-block", "editor-image-wrap"} or name == "figure":
            return self.figure(node)
        if name == "img":
            return self.image(node)
        if "cbl-ai-emphasis-box" in classes:
            inner = self.container(node)
            return [self.box(inner)] if inner else []
        if name == "p":
            if "ai-inline-image-caption" in classes:
                return self.caption(node)
            if _has_block_child(node):
                return self.container(node)
            text = self.inline_text(node.children)
            if not text or not text.replace("&nbsp;", "").strip():
                return []
            return [f'<p style="{P_STYLE}"><span style="{FONT}font-size:16px;color:#333333;">{text}</span></p>']
        if name in HEADING_STYLE:
            text = self.inline_text(node.children)
            if not text:
                return []
            size = HEADING_PX[name]
            color = self.theme["point"]
            marker = "▌ " if name in ("h1", "h2") else ""
            legacy_size = 5 if size >= 22 else 4
            style = FONT + f"font-size:{size}px;color:{color};font-weight:bold;line-height:1.5;margin:0 0 12px;"
            return [SPACER, f'<{name} style="{style}"><strong><font color="{color}" size="{legacy_size}"><span style="font-size:{size}px;color:{color};font-weight:bold;">{marker}{text}</span></font></strong></{name}>']
        if name in ("ul", "ol"):
            return self.listing(node, 0)
        if name == "table":
            return self.table(node)
        if name == "blockquote":
            inner = self.container(node)
            return [self.box(inner)] if inner else []
        if name == "hr":
            return ['<hr style="border:0;border-top:1px solid #dddddd;">']
        if name == "pre":
            code = html.escape(node.get_text(), quote=False).replace("\n", "<br>")
            return [
                '<div style="background-color:#f6f8fa;border:1px solid #dddddd;padding:12px 16px;'
                f'font-family:monospace;font-size:0.9em;">{code}</div>'
            ]
        if name == "iframe":
            src = _abs(node.get("src"), self.origin)
            if not src:
                return []
            return [f'<p style="{P_STYLE}">영상 보기: <a href="{_attr(src)}" style="{LINK_STYLE}">{html.escape(src)}</a></p>']
        if name == "video":
            return []
        if name == "figcaption":
            return self.caption(node)
        return self.container(node)

    def box(self, paragraphs):
        body = "".join(paragraphs)
        point, soft = self.theme["point"], self.theme["soft"]
        return (
            f'<blockquote style="border-left:4px solid {point};padding:12px 16px;'
            f'background-color:{soft};margin:12px 0;">'
                f'{body}</blockquote>'
        )

    def image(self, node):
        src = _abs(node.get("src") or node.get("data-src"), self.origin)
        if not src:
            return []
        alt = _attr(node.get("alt"))
        return [f'<div style="text-align:center;"><img src="{_attr(src)}" alt="{alt}" style="max-width:100%;height:auto;"></div>']

    def caption(self, node):
        text = self.inline_text(node.children)
        return [f'<p align="center" style="{CAPTION_STYLE}"><span style="font-size:13px;color:#6b7280;">{text}</span></p>'] if text else []

    def figure(self, node):
        out = []
        for img in node.find_all("img"):
            out.extend(self.image(img))
        for cap in node.find_all(["figcaption", "p"]):
            if cap.name == "figcaption" or "ai-inline-image-caption" in _classes(cap) or cap.get_text(strip=True):
                out.extend(self.caption(cap))
        return out

    def listing(self, node, depth):
        out = []
        ordered = node.name == "ol"
        number = 0
        for li in node.find_all("li", recursive=False):
            number += 1
            marker = f"{number}." if ordered else BULLETS[min(depth, len(BULLETS) - 1)]
            own = [c for c in li.children if not (isinstance(c, Tag) and c.name in ("ul", "ol"))]
            text = self.inline_text(own)
            if text:
                indent = "&nbsp;" * (4 * depth)
                out.append(f'<p style="{P_STYLE}">{indent}{marker} {text}</p>')
            for sub in li.find_all(["ul", "ol"], recursive=False):
                out.extend(self.listing(sub, depth + 1))
        return out

    def table(self, node):
        rows = []
        for row_index, tr in enumerate(node.find_all("tr")):
            cells = []
            for cell in tr.find_all(["th", "td"], recursive=False):
                tag = cell.name
                background = self.theme["soft"] if tag == "th" else ("#f8fafc" if row_index % 2 == 0 else "#ffffff")
                color = self.theme["point"] if tag == "th" else "#334155"
                style = CELL_STYLE + f"background-color:{background};color:{color};"
                if tag == "th":
                    style += "font-weight:bold;"
                span = ""
                for key in ("colspan", "rowspan"):
                    if str(cell.get(key) or "").isdigit():
                        span += f' {key}="{cell.get(key)}"'
                parts = [self.inline_text([p]) for p in cell.children]
                text = "<br>".join(p for p in parts if p) if _has_block_child(cell) else self.inline_text(cell.children)
                text = f'<font color="{color}" size="3"><span style="font-size:14px;color:{color};">{text}</span></font>'
                if tag == "th":
                    text = f"<strong>{text}</strong>"
                cells.append(f'<{tag}{span} bgcolor="{background}" align="center" style="{style}">{text}</{tag}>')
            if cells:
                rows.append("<tr>" + "".join(cells) + "</tr>")
        if not rows:
            return []
        return [
            '<table border="1" cellpadding="10" cellspacing="0" width="100%" style="border-collapse:collapse;width:100%;font-size:14px;border:1px solid #cbd5e1;"><tbody>'
            + "".join(rows)
            + "</tbody></table>"
        ]


def hashtags(tags):
    seen, out = set(), []
    for tag in tags:
        word = re.sub(r"[\s#,]+", "", tag or "")
        if word and word not in seen:
            seen.add(word)
            out.append("#" + word)
    return " ".join(out)


def _plain_text(blocks):
    lines = []
    for block in blocks:
        if block == SPACER:
            lines.append("")
            continue
        soup = BeautifulSoup(block.replace("<br>", "\n"), "html.parser")
        if soup.find("table"):
            for tr in soup.find_all("tr"):
                lines.append(" | ".join(c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])))
        elif soup.find("img") and not soup.get_text(strip=True):
            continue
        else:
            line = soup.get_text("\n" if soup.find("blockquote") else "").replace("\xa0", " ").strip()
            lines.append(line)
            if not re.match(r"^(\s*[•◦▪]|\s*\d+\.)\s", line):
                lines.append("")  # 문단 사이는 한 줄 띄우고, 목록 항목끼리는 붙인다.
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build(post, origin=None):
    """네이버 붙여넣기용 데이터를 만든다. 제목은 넣지 않는다(네이버는 제목 칸에 따로 적는다).

    - html: 본문(서식·사진·태그). 대표 썸네일은 별도 버튼에서만 복사한다.
    - text: 본문 글자(서식 없이 붙일 때)
    - title: 썸네일 사진의 대체 글자(alt)로만 쓴다.
    """
    origin = origin or site_origin()
    soup = BeautifulSoup(post.content or "", "html.parser")
    blocks = _Converter(_theme_of(soup), origin).container(soup)
    while blocks and blocks[0] == SPACER:
        blocks.pop(0)
    tag_line = hashtags(post.tag_list)
    if tag_line:
        blocks.extend([SPACER, f'<p style="{P_STYLE}color:#2563eb;">{html.escape(tag_line, quote=False)}</p>'])
    return {
        "title": (getattr(post, "title", "") or "").strip(),
        "html": "\n".join(blocks),
        "text": _plain_text(blocks),
    }
