#!/usr/bin/env python3
"""微信公众号文章静态合规检查（无浏览器降级方案）。

覆盖可在静态 DOM 上判定的规则；需要真实布局测量的规则（line-height 叠字、
height 溢出、width 三类差异）只在 unchecked 中声明，不做判定。

用法：
    static_check.py <article.html> [--json]
退出码：0 无 error、1 存在 error、2 读取/解析失败。
"""

import json
import re
import sys
from html.parser import HTMLParser

VOID = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
BLOCK = {
    "section", "div", "p", "table", "thead", "tbody", "tr", "td", "th",
    "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote",
}
UNCHECKED = ["line-height", "height-nodisplay", "width:measured"]


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = attrs
        self.children = []
        self.parent = parent
        self.text = ""

    def has_attr(self, name):
        return name in self.attrs

    def style(self):
        raw = self.attrs.get("style") or ""
        out = {}
        for part in raw.split(";"):
            if ":" not in part:
                continue
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
        return out

    def text_content(self):
        if self.text:
            return self.text
        return "".join(c.text_content() for c in self.children)

    def ancestors(self):
        cur = self.parent
        while cur is not None:
            yield cur
            cur = cur.parent


class Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k.lower(): (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag, {k.lower(): (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(Node("#text", {}, self.stack[-1]))
        self.stack[-1].children[-1].text = data


def walk(node, depth=0):
    yield node, depth
    for c in node.children:
        if c.tag != "#text":
            yield from walk(c, depth + 1)


def walk_all(node):
    yield node
    for c in node.children:
        yield from walk_all(c)


def visible_text(node):
    return node.text_content().strip()


def element_children(node):
    return [c for c in node.children if c.tag != "#text"]


def path_of(node):
    parts = []
    cur = node
    while cur is not None and cur.tag != "#root":
        idx = 1
        if cur.parent is not None:
            siblings = [c for c in cur.parent.children if c.tag == cur.tag]
            idx = siblings.index(cur) + 1
        parts.append(f"{cur.tag}:nth-of-type({idx})")
        cur = cur.parent
    return " > ".join(reversed(parts)) or "(root)"


def snippet(node):
    keep = ("style", "leaf", "nodeleaf", "data-w", "begin", "opacity")
    attrs = "".join(f' {k}="{v}"' for k, v in node.attrs.items() if k in keep)
    text = visible_text(node)
    inner = text[:40] + ("…" if len(text) > 40 else "")
    if node.tag in VOID:
        return f"<{node.tag}{attrs}>"
    return f"<{node.tag}{attrs}>{inner}</{node.tag}>"


def parse_style_num(value):
    if value is None:
        return None
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*(px|pt|em|rem|%)?\s*$", value.lower())
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2) or "px"
    if unit == "pt":
        num *= 4 / 3
    elif unit in ("em", "rem"):
        num *= 16
    return num, unit


def is_bad_line_height(raw):
    """line-height 过小的静态判定：无单位 0、px<12、em/rem<0.8、%<80。"""
    if not raw:
        return False
    n = parse_style_num(raw)
    if not n:
        return False
    val, unit = n
    if re.match(r"^\s*-?\d+(?:\.\d+)?\s*$", raw.lower()):
        return val <= 0
    if unit == "px":
        return val < 12
    if unit in ("em", "rem"):
        return val < 0.8
    if unit == "%":
        return val < 80
    return False


def text_align_conflicts(node, value):
    """官方语义：start/end 只在解析结果与祖先对齐不一致时才构成问题。"""
    def resolve(v):
        v = (v or "").strip().lower()
        if v == "start":
            return "left"
        if v == "end":
            return "right"
        return v

    node_side = resolve(value)
    ancestor_ta = ""
    for cur in node.ancestors():
        v = (cur.style().get("text-align") or "").strip().lower()
        if v:
            ancestor_ta = v
            break
    ancestor_side = resolve(ancestor_ta) or "left"
    return node_side != ancestor_side and not (node_side == "left" and ancestor_side == "justify")


def parse_color(value):
    if not value:
        return None
    v = value.strip().lower()
    named = {"white": (255, 255, 255, 1.0), "black": (0, 0, 0, 1.0), "red": (255, 0, 0, 1.0)}
    if v in named:
        return named[v]
    if v == "transparent":
        return (0, 0, 0, 0.0)
    m = re.match(r"^#([0-9a-f]{3}|[0-9a-f]{6})$", v)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    m = re.match(r"^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$", v)
    if m:
        return (float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4) or 1.0))
    return None


def luminance(rgb):
    def ch(x):
        x = x / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b, _ = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def ignored_dm(node, rule):
    for cur in [node] + list(node.ancestors()):
        val = (cur.attrs.get("data-ignore-dm") or "").lower()
        if rule in val:
            return True
    return False


def ignored_width(node):
    return any(cur.has_attr("data-ignore-width") for cur in [node] + list(node.ancestors()))


class Report:
    def __init__(self):
        self.items = []

    def add(self, key, severity, node, message, fix):
        self.items.append({
            "key": key,
            "severity": severity,
            "path": path_of(node) if node is not None else "",
            "outerHTML": snippet(node) if node is not None else "",
            "message": message,
            "fix": fix,
        })


def check(nodes, report):
    # 1. 结构规则
    for node, _ in nodes:
        style = node.style()

        if node.tag == "span" and node.has_attr("leaf"):
            if any(d.tag in BLOCK for d in node.children if d.tag != "#text"):
                report.add("span-leaf", "error", node,
                           "span[leaf] 内出现块级元素，编辑器会删除或改写该结构",
                           "把块级内容移出 span[leaf]，只保留文本/行内元素")

        if node.tag == "section" and node.has_attr("nodeleaf"):
            if any(d.tag in BLOCK for d in node.children if d.tag != "#text"):
                report.add("node-leaf", "error", node,
                           "section[nodeleaf] 内出现块级元素，该容器只允许官方组件或 img",
                           "移除内部块级节点，只保留官方组件或 <img>")

        if node.tag == "pre" and visible_text(node):
            if style.get("overflow-x", "").lower() not in ("auto", "scroll"):
                report.add("pre", "warn", node,
                           "pre 包裹普通文本，窄屏下长内容会被截断（官方按实际溢出判定）",
                           "普通正文改用 section/p；代码块需加 overflow-x:auto")

        if node.tag == "animate":
            begin = (node.attrs.get("begin") or "").lower()
            if "touchstart" in begin and "click" not in begin:
                report.add("animate-begin", "error", node,
                           "SVG 动画 begin 只有 touchstart，PC 端鼠标无法触发",
                           '改为 begin="touchstart; click"')

        # 2. CSS 规则
        if "font-family" in style and style["font-family"].strip():
            report.add("font-family", "warn", node,
                       "设置了 font-family，编辑器与 iOS/安卓渲染可能不一致",
                       "删除 font-family，使用平台默认字体栈")

        opacity = style.get("opacity") or node.attrs.get("opacity")
        num = parse_style_num(opacity) if opacity is not None else None
        if node.tag == "img" and num and num[0] == 0:
            report.add("opacity", "error", node,
                       "图片 opacity 为 0，移动端可能不显示且发布后无法后台换图",
                       "使用真实可见的 <img>，不要用透明图 + SVG 背景伪造")

        caret = (style.get("caret-color") or "").lower()
        caret_rgb = parse_color(caret)
        if caret == "transparent" or (caret_rgb and caret_rgb[3] == 0):
            report.add("caret-color", "error", node,
                       "caret-color 全透明，编辑时无法定位光标",
                       "删除 caret-color 设置")

        ta = (style.get("text-align") or "").strip().lower()
        if ta in ("start", "end") and text_align_conflicts(node, ta):
            report.add("text-align", "error", node,
                       "text-align 使用 start/end 且与外层对齐冲突，iOS 与安卓解析不一致",
                       "改用 left / center / right")

        h = parse_style_num(style.get("height", ""))
        if h and h[1] != "%" and h[0] <= 3 and visible_text(node):
            key = "height" if h[0] == 0 else "height-nodisplay"
            report.add(key, "error", node,
                       f"容器 height≈{h[0]:g}px 且内部有文字，移动端会被隐藏或裁剪",
                       "改用 height:auto；确需限高时加 overflow-y:auto")

        # 3. 宽度（静态近似，仅高置信场景）
        if not ignored_width(node) and node.tag not in ("img", "svg", "br", "hr"):
            w = parse_style_num(style.get("width", ""))
            if w and w[1] == "px" and w[0] >= 375:
                report.add("width", "warn", node,
                           f"出现固定宽度 width:{w[0]:g}px，可能在不同屏幕下居中不一致或占比不同（需实测确认）",
                           "优先 width:100%/max-width:100%；确需固定宽度时加 data-ignore-width")
            ml = parse_style_num(style.get("margin-left", ""))
            if ml and ml[1] == "px" and ml[0] >= 100:
                report.add("width", "warn", node,
                           f"margin-left:{ml[0]:g}px 过大，窄屏可能右侧溢出（需实测确认）",
                           "改用百分比/自动外边距；确需偏移时加 data-ignore-width")

        # 4. Dark Mode
        color = parse_color(style.get("color"))
        bg_raw = style.get("background-color")
        bg = parse_color(bg_raw) if bg_raw else None
        if color and bg and color[3] > 0.95 and bg[3] > 0.95 and visible_text(node):
            ratio = contrast_ratio(color, bg)
            if ratio < 1.5 and not ignored_dm(node, "low-contrast"):
                report.add("darkmode-low-contrast", "warn", node,
                           f"文字与背景对比度仅 {ratio:.2f}:1，Dark Mode 下可能难以辨识",
                           "提高对比度；确认无碍时加 data-ignore-dm=\"low-contrast\"")

        bgimg = (style.get("background-image") or "").lower()
        if "gradient" in bgimg and visible_text(node) and not ignored_dm(node, "text-bg-gradient"):
            report.add("darkmode-no-gradient", "warn", node,
                       "文字背景使用渐变，Dark Mode 下会被转成纯色",
                       "文字背景改纯色；装饰性渐变请移除文字或加 data-ignore-dm")

        if "!important" in (node.attrs.get("style") or "").lower():
            report.add("important", "warn", node,
                       "使用了 !important，会压掉平台公共样式并干扰 Dark Mode 转换",
                       "删除 !important，依赖行内样式优先级")

        # 5. 行高叠字：仅高置信（line-height 过小且文本含 <br>）
        if is_bad_line_height(style.get("line-height", "")):
            if any(c.tag == "br" for c in node.children):
                report.add("line-height", "error", node,
                           "line-height 过小且存在换行，多行文字会重叠",
                           "多行文本 line-height 设为 ≥1.4；0 行高只用于无文字图片拼接")

    # 6. 嵌套层级：同标签 + 同样式 + 单元素子节点，连续 >10（只在链路顶部报一次）
    for node, _ in nodes:
        parent = node.parent
        in_chain = (
            parent is not None
            and parent.tag == node.tag
            and parent.attrs.get("style") == node.attrs.get("style")
            and len(element_children(parent)) == 1
        )
        if in_chain:
            continue
        depth, cur = 1, node
        while True:
            kids = element_children(cur)
            if len(kids) != 1:
                break
            nxt = kids[0]
            if nxt.tag != cur.tag or nxt.attrs.get("style") != cur.attrs.get("style"):
                break
            depth += 1
            cur = nxt
            if depth > 12:
                break
        if depth > 10:
            report.add("nestNodes", "error", node,
                       f"同标签同样式连续嵌套约 {depth} 层（>10），编辑器会自动删层",
                       "合并同款空壳层级；或执行 check.sh --dedupe 自动清理")


SHORT_HEX_RE = re.compile(r"#[0-9a-fA-F]{3}(?![0-9a-fA-F])")
DATA_URI_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,([A-Za-z0-9+/=\s]+)", re.I)

def analyze_base64(nodes):
    """统计正文中的 base64 图片数量/单图最大体积/总体积（仅统计，不作失败判定）。"""
    count = 0
    max_bytes = 0
    total = 0
    for node in nodes:
        if node.tag != "img":
            continue
        m = DATA_URI_RE.match((node.attrs.get("src") or "").strip())
        if not m:
            continue
        b64 = re.sub(r"\s+", "", m.group(1))
        pad = len(b64) - len(b64.rstrip("="))
        size = max(0, len(b64) * 3 // 4 - pad)
        count += 1
        total += size
        max_bytes = max(max_bytes, size)
    return {"count": count, "max_kb": round(max_bytes / 1024), "total_kb": round(total / 1024)}


def check_project(nodes, report):
    """一键复制兼容规则（--project-strict），默认不启用。"""
    for node in nodes:
        if node.tag == "#text":
            if "·" in node.text or "・" in node.text:
                parent = node.parent if node.parent is not None else node
                report.add("project-middle-dot", "warn", parent,
                           "正文含中点字符「·」或「・」，部分旧编辑器/字体下易丢失或变形",
                           "改用「—」或「｜」分隔")
            continue

        style = node.style()

        if node.tag == "div":
            report.add("project-div", "error", node,
                       "使用了 div，一键复制链路建议统一用 section",
                       "改为 <section>")

        if node.tag == "span" and any(
                k in ("background", "background-color", "background-image") for k in style):
            report.add("project-span-background", "error", node,
                       "给 span 设置了背景色，粘贴后容易丢失或只覆盖文字区域",
                       "改用 <strong style=\"color:…\"> 或独立 section 色块")

        for key, value in style.items():
            if not value:
                continue
            m = SHORT_HEX_RE.search(value)
            if m:
                report.add("project-short-hex", "warn", node,
                           f"使用了 3 位色值 {m.group(0)}，旧编辑器可能解析不一致",
                           "改为 6 位色值（如 #333333）")
                break

        for key in style:
            if (key == "border" or key.startswith("border-")) and "radius" not in key:
                report.add("project-border", "warn", node,
                           f"使用了 {key}，粘贴后边框可能丢失",
                           "用 background-color 色块或 padding 模拟分隔")
                break

        if "bold" in (style.get("font-weight") or "").lower():
            report.add("project-font-weight-bold", "warn", node,
                       "使用了 font-weight:bold，部分旧编辑器会重置字重",
                       "改为 font-weight:700")

        if (style.get("font-style") or "").strip().lower() in ("italic", "oblique"):
            report.add("project-italic", "warn", node,
                       "使用了斜体，部分字体/编辑器下会被忽略",
                       "去掉斜体，改用颜色或加粗强调")

        if "opacity" in style:
            num = parse_style_num(style["opacity"])
            if num and num[0] != 0:
                report.add("project-opacity", "warn", node,
                           f"设置了 opacity:{style['opacity']}，复制链路可能被剥离或叠加异常",
                           "去掉 opacity，直接写目标颜色（如 #999999）")

        if "nowrap" in (style.get("white-space") or "").lower():
            report.add("project-nowrap", "error", node,
                       "使用了 white-space:nowrap，窄屏会横向溢出",
                       "允许换行，或缩短文案")

        if node.tag == "p":
            text = visible_text(node)
            looks_like_label = (
                "inline-block" in (style.get("display") or "").lower()
                or "background-color" in style
                or "background" in style
            )
            if looks_like_label and 0 < len(text) <= 16:
                report.add("project-p-label", "warn", node,
                           "用 p 充当分类标签，p 的默认样式可能覆盖行内样式",
                           "分类标签改用 <section style=\"display:inline-block;…\">")

        if style.get("object-fit"):
            report.add("project-object-fit", "warn", node,
                       "使用了 object-fit，旧编辑器可能不生效导致图片变形",
                       "按目标比例预裁图，或固定宽高 + display:block")


def extract_body_html(html):
    """预览页（index.html）的正文在 post-data JSON 里，取出 body_html 再检查，跳过壳。"""
    m = re.search(r'<script[^>]*id=["\']post-data["\'][^>]*>(.*?)</script>', html, re.S | re.I)
    if not m:
        return html
    try:
        data = json.loads(m.group(1))
    except (ValueError, TypeError):
        return html
    body = data.get("body_html")
    if isinstance(body, str) and body.strip():
        return body
    return html


def pick_content_scope(root):
    """定位正文容器：优先 #articleContent / #postBody，其次 body，最后整棵树。
    返回 (scope, include_self)；include_self=False 时只检查其子元素（跳过 body 壳样式）。"""
    for node in walk_all(root):
        if node.tag != "#text" and node.attrs.get("id") in ("articleContent", "postBody"):
            return node, False
    for child in root.children:
        if child.tag == "body":
            return child, False
    return root, False


def scoped_nodes(scope, include_self, with_text=False):
    walker = walk_all if with_text else walk
    if include_self:
        seq = walker(scope)
    else:
        seq = []
        for child in scope.children:
            if child.tag != "#text":
                seq.extend(walker(child))
    if with_text:
        return list(seq)
    return list(seq)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    as_json = "--json" in argv
    strict = "--project-strict" in argv
    if not args:
        print("用法：static_check.py <article.html> [--json] [--project-strict]", file=sys.stderr)
        return 2
    src = args[0]
    try:
        with open(src, "r", encoding="utf-8") as f:
            html = f.read()
    except OSError as e:
        print(f"读取失败：{e}", file=sys.stderr)
        return 2

    parser = Builder()
    try:
        parser.feed(extract_body_html(html))
    except Exception as e:  # noqa: BLE001
        print(f"解析失败：{e}", file=sys.stderr)
        return 2

    report = Report()
    scope, include_self = pick_content_scope(parser.root)
    nodes = scoped_nodes(scope, include_self, with_text=False)
    check(nodes, report)
    base64_stats = None
    if strict:
        strict_nodes = scoped_nodes(scope, include_self, with_text=True)
        check_project(strict_nodes, report)
        base64_stats = analyze_base64(strict_nodes)

    errors = [i for i in report.items if i["severity"] == "error"]
    warns = [i for i in report.items if i["severity"] == "warn"]
    project_items = [i for i in report.items if i["key"].startswith("project-")]
    project_warns = [i for i in project_items if i["severity"] == "warn"]
    valid = len(errors) == 0 and not (strict and project_items)
    result = {
        "engine": "static",
        "source": src,
        "project_strict": strict,
        "isValid": valid,
        "summary": {"errors": len(errors), "warnings": len(warns) - len(project_warns), "project": len(project_items)},
        "base64": base64_stats,
        "violations": report.items,
        "unchecked": UNCHECKED,
    }

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        title = "文章合规检查（静态降级模式"
        if strict:
            title += " · 一键复制严格"
        print(title + "）")
        print("━━━━━━━━━━━━━━━━━━━━")
        print(f"来源：{src}")
        print(f"结果：{len(errors)} 个错误 / {len(warns) - len(project_warns)} 个提醒" + (f" / {len(project_items)} 个复制兼容问题" if strict else ""))
        if strict and base64_stats is not None:
            print(f"base64 图片：{base64_stats['count']} 张，最大 {base64_stats['max_kb']}KB，合计 {base64_stats['total_kb']}KB")
        for item in report.items:
            tag = "ERROR" if item["severity"] == "error" else " WARN"
            print(f"\n[{tag}] {item['key']}  {item['path']}")
            print(f"  {item['message']}")
            print(f"  HTML: {item['outerHTML']}")
            print(f"  修法: {item['fix']}")
        print("\n未覆盖（需官方 CLI 或人工确认）：" + "、".join(UNCHECKED))
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
