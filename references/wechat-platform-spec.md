# 微信公众号文章合规规则（压缩版）

> 来源：微信官方《微信公众平台编辑器功能规范》及其官方实现 `verify-article-structure-spec`（v0.2.x）。官方会持续更新，本文件只是可执行摘要，**权威判定以官方 CLI 为准**。
>
> 用法：写完 `body.html` 后逐条对照，再执行 `scripts/check.sh body.html`。每条格式为：规则 / ❌ 最小反例 / ✅ 修法。
>
> 档位：🔴 硬红线＝粘贴后被编辑器删除改写，或移动端不可见；🟡 软建议＝跨端不一致或 Dark Mode 可读性差。

## A. 🔴 硬红线：粘贴后的存活与可见性

### A1 嵌套层级（官方 key：`nest-level`）
同一标签、同一内联样式、只有一个子节点的连续嵌套 **不得超过 10 层**，超出会被编辑器自动删层。图片/视频/SVG 不受限。
❌ `<section><section>…×12<span>正文</span></section></section>`（每层无新样式）
✅ 合并同款空壳，只保留真正带样式的容器；跑 `check.sh --dedupe` 自动清理

### A2 span[leaf] 只能放行内内容（`span-leaf`）
❌ `<span leaf><section>正文</section></span>`
✅ `<span leaf>正文<strong>加粗</strong></span>`；块级内容移出，改用 `<section>` 承载

### A3 section[nodeleaf] 只能放官方组件或图片（`node-leaf`）
❌ `<section nodeleaf><section>任意块</section></section>`
✅ `<section nodeleaf><img src="…" data-w="1080"></section>`

### A4 height:0 不得包文字（`height`）
❌ `<section style="height:0"><p>正文</p></section>`
✅ 去掉 height 或改 `height:auto`；纯图片无缝拼接可用 0 高度（内部无文字不违规）

### A5 固定高度不得裁剪内容（`height-nodisplay`）
❌ `<section style="height:1px;overflow:hidden"><p>很长的正文…</p></section>`
✅ 改 `height:auto`；必须限高时加 `overflow-y:auto`（可滚动容器豁免）

### A6 opacity:0 + SVG 背景图（`opacity`）
❌ `<img style="opacity:0">` 上面叠一张 SVG 背景图——发布后无法在后台改图
✅ 直接用真实 `<img>`；不要用「透明 img + SVG 背景」伪造图片

### A7 caret-color 不得全透明（`caret-color`）
❌ `caret-color: rgba(0,0,0,0)`　✅ 不设置该属性

### A8 text-align 禁用 start / end（`text-align`）
❌ `<span style="text-align:start">…</span>`（iOS 与安卓解析不一致）
✅ 用 `left / center / right`

### A9 pre 不得包普通段落（`pre`）
❌ `<pre><span leaf>普通正文…</span></pre>`（`white-space:pre` 导致窄屏截断）
✅ 普通正文用 `<section>` 或 `<p>`；代码块才用 `<pre>` 并加 `overflow-x:auto`

### A10 SVG 动画 begin 要双事件（`animate-begin`）
❌ `begin="touchstart"`
✅ `begin="touchstart; click"`，否则 PC 端鼠标点不动

### A11 line-height 不得小于字号（`line-height` / `line-height-overlapping`）
❌ `<div style="line-height:0">第一行<br>第二行<br>第三行</div>`
✅ 多行文字 `line-height≥1.4`；行高 0 只允许用于无文字图片拼接或单行文本

## B. 🟡 软建议：跨端一致性

### B1 宽度不过度固定（`width`）
固定 px 宽、`margin-left` 过大、固定列宽表格，会产生「编辑器居中 / PC 居左」「窄屏溢出」「各屏占比不一」。
❌ `<section style="width:586px">…</section>`　❌ `<section style="margin-left:294pt">…</section>`
✅ 优先 `width:100%` / `max-width:100%`；图片加 **`data-w="原始像素宽"`** 让测量有兜底
✅ 确需固定宽（横向滚动、裁剪特效、第三方组件）时在节点加 `data-ignore-width`

### B2 字体一律不设（`font-family`）
❌ `<section style="font-family:'Segoe UI',Roboto,…">…</section>`
✅ 删除 `font-family`，使用平台默认字体栈（编辑器与 iOS/安卓才一致）

### B3 不使用 !important
❌ `style="width:677px !important"`
✅ 靠行内样式优先级即可；`!important` 会压掉平台公共样式并干扰 Dark Mode 转换

## C. 🟡 Dark Mode

### C1 文字与背景保持适中对比度（`darkmode-low-contrast`）
❌ 深红底 + 深灰字　✅ 浅底深字或深底浅字；确无需调整时加 `data-ignore-dm="low-contrast"`

### C2 文字背景尽量不用渐变（`darkmode-no-gradient`）
渐变底上的文字会被算法转成纯色，渐变格纹会消失。
❌ `<div style="background-image:linear-gradient(…)">文字</div>`
✅ 文字用纯色底；渐变只用于无文字的装饰块；确需保留时加 `data-ignore-dm="text-bg-gradient"`

### C3 同一背景写到公共容器上
❌ 给每个文本节点分别写同一套 `background`
✅ 外层容器写背景，内部只放文本节点（算法只算一次，也不会出现空节点断层）

### C4 结构顺序必须等于视觉顺序
❌ 用 `position:absolute` 把后置节点挪到前面、把文字定位到无嵌套关系的背景上（Dark Mode 按 DOM 深度优先转换，会错配颜色）
✅ 文字放在承载其背景的容器内部；避免用绝对定位重排阅读顺序

### C5 图片/SVG 承载内容的暗色适配
❌ 用图片承载纯文字；❌ 透明底图里的黑色系内容压在 `#191919` 正文底上
✅ 文字用真实文本；透明图避免纯黑；SVG 写 `stroke="currentColor" fill="currentColor"` 或加底色

## D. 豁免属性（只在确认无意违规时用）

| 属性 | 作用 | 范围 |
|---|---|---|
| `data-ignore-width` | 跳过 width 三类检测（居中/溢出/宽度差异） | 本节点及其所有后代 |
| `data-ignore-dm="low-contrast text-bg-gradient"` | 跳过指定 Dark Mode 规则 | 仅本节点 |
| `data-no-dark` | 本节点跳过 Dark Mode 转换 | 仅本节点（后代仍转换） |
| `data-w="1080"` | 声明图片原始宽度，供测量兜底 | `<img>` |

## E. 🟡 一键复制专用规则（base64 + 旧编辑器兼容）

以下不违反官方规范，但影响「复制 → 粘贴到公众号后台」的存活率。写 `body.html` 时默认遵守；`check.sh --project-strict` 会检查前 11 条。

| # | 规则 | ❌ 反例 | ✅ 改法 |
|---|---|---|---|
| E1 | 禁用 `div` | `<div style="…">正文</div>` | 统一用 `<section>` / `<p>` |
| E2 | 色值用 6 位 | `color:#333` | `color:#333333` |
| E3 | 不依赖 `border` / `border-*` | `border-left:4px solid #c00` | 用 `<section>` 色块或 `background-color` 模拟 |
| E4 | 不用 `font-weight:bold` | `font-weight:bold` | `font-weight:700` |
| E5 | 不用斜体 | `font-style:italic` | 去掉，改用颜色/加粗强调 |
| E6 | 不设非 0 `opacity` | `opacity:0.6` | 直接写目标颜色（如 `#999999`） |
| E7 | 不用 `white-space:nowrap` | `white-space:nowrap` | 允许换行，或缩短文案 |
| E8 | 不给 `span` 加背景色 | `<span style="background-color:#fff3cd">重点</span>` | `<strong style="color:#a15c00;">重点</strong>` 或独立色块 |
| E9 | 分隔符避开中点 | `A·B`、`A・B`（U+00B7 / U+30FB） | `A — B` 或 `A ｜ B` |
| E10 | 不用 `p` 当分类标签 | `<p style="display:inline-block;…">分类</p>` | `<section style="display:inline-block;…">分类</section>` |
| E11 | 不依赖 `object-fit` | `object-fit:cover` | 按目标比例预裁图，或固定宽高 + `display:block` |
| E12 | 不用 `background` 简写 | `background:#f5f5f5` | `background-color:#f5f5f5` |
| E13 | base64 只放 `<img src>` | `background-image:url(data:…)` | 图片走 `<img>`，装饰用纯色 |

**base64 图片**：正文图片体积不设硬限制；封面建议 3000×1277，摘要建议 ≤120 字。注入时用 `inject-content.sh --embed-images` 自动转 data URI（`body.html` 本身不改写）。`--project-strict` 会输出 data URI 数量 / 单图最大体积 / 总体积，仅作参考，不判定失败；体积过大时复制会变慢，可自行压缩。

## F. 校验命令

```bash
# 官方全量规则（puppeteer 实测布局），输出 JSON；退出码 0 通过 / 1 违规 / 2 异常
scripts/check.sh body.html --json

# 清理冗余嵌套，输出干净 HTML
scripts/check.sh body.html --dedupe out.html

# 无 Node/Chromium 时强制静态检查（覆盖结构类 + 可静态判定的样式类）
scripts/check.sh body.html --static-only

# 静态检查 + 一键复制兼容规则（§E，走静态引擎）
scripts/check.sh body.html --project-strict --json
```

静态检查**不覆盖**需要真实布局测量的规则：`line-height` 叠字、`height-nodisplay` 溢出、`width` 三类差异。这些必须用官方 CLI 或人工在浏览器确认。
