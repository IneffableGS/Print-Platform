# Print-Platform Design System

唯一的前端视觉规范。模式是 **Operate**：保险电子保单三方比对工作台。

最后更新：2026-11-24。设置页增加「告警与推送」（SMTP、值班收件人、自动识别推送），不新增颜色或字号。

视觉测量来自 2026-11-16 在桌面宽度下打开的 https://directoryyy.com/ 亮色主题（计算样式与 CSS 变量，不是文字印象）。工作台翻译这套语言，不复制作品集扇形卡、540px 窄栏和悬浮分类栏。主色是白和蓝。Directoryyy 的强调色本身就是 `#3232ff`。

## Design Philosophy

复核人要在一屏里完成上传、比对、定位和归档。界面保持明亮、安静、可扫读。

- 白底和近白底承担页面，蓝色只承担品牌标记、主按钮、当前步骤、焦点和链接。
- 灰色承担正文和次要信息。绿、琥珀、红只表达通过、警告、失败，以及旧平台 / 新平台通道。
- 控件用填充色区分，不用一圈描边。层级靠 0.5px 发丝阴影，不靠厚边框。
- 步骤导航是文字，不是实心胶囊。当前项是黑色文字加 6px 蓝点。
- 不把作品集的超大留白套进 PDF 双屏和表格。数据区保持紧凑，区块之间留出呼吸。

## Visual Direction

场景：质检人员在办公室显示器前长时间扫差异。环境光是普通室内光，所以界面是亮色，不是深色控制台。

从 Directoryyy 带走的规则：

| 测量对象 | 实测 | 工作台用法 |
|---|---|---|
| 页面底 | `#fbfbfb` | `--color-surface-1` |
| 正文色 | `#707070` | 大号说明文字可用；14px 以下改用 `#5c5c5c`，因为 `#a3a3a3` 在底色上对比度只有约 2.4:1 |
| 强文字 | `#000` | 标题、当前导航、主数据 |
| 搜索井 | `#f2f2f2`，高 36px，圆角 8px，无边框 | 输入框、上传槽 |
| 次级井 | `#eee`，圆角 6px | 徽章、分段控件轨道 |
| 强调色 | `#3232ff` | 主按钮、蓝点、焦点环 |
| 焦点 | `0 0 0 2px color-mix(accent 35%, transparent)` | 全局 `:focus-visible` |
| 卡片阴影 | `0 0 0 .5px #e4e4e4, 0 1px 2px #00000008, 0 6px 20px -8px #00000012` | `.wb-card` |
| 抬起阴影 | `0 0 0 .5px #00000014, inset 0 1px 0 #fff, 0 12px 32px -8px #00000030` | 弹窗 |
| 列表行 | 15px / 500，内边距 8px，间距 12px，圆角 6px | `.wb-row` |
| 行内名字悬停变强调色 | 150ms | 选中缺陷名使用 `--color-brand-700` |
| 筛选按钮 | 高 32px，14px / 500，左右 12px，圆角 6px | `.wb-nav`、`.wb-chip` |
| 日期 | Geist Mono 12px，tabular-nums | `.wb-count`、表格数字 |
| 缓动 | `cubic-bezier(.645, .045, .355, 1)` | 位移类过渡 |
| 颜色过渡 | 150ms | 悬停 |
| 透明度过渡 | 200ms | Directoryyy 列表会把未悬停行降到 0.45。数据表不用这一招，否则数字会被藏住 |

不带走：居中 540px 内容柱、左侧悬浮分类、封面扇形、主题切换、整页营销首屏。

## Color System

全部定义在 `src/index.css` 的 `@theme`。Tailwind 用法是去掉 `--color-` 前缀，例如 `bg-surface-1`、`text-ink-900`、`bg-brand-600`。

### 表面

| Token | HEX | 用途 |
|---|---|---|
| `--color-surface-0` | `#ffffff` | 卡片、弹窗、分段控件的选中块 |
| `--color-surface-1` | `#fbfbfb` | 页面底、粘性顶栏 |
| `--color-surface-2` | `#f2f2f2` | 输入、上传槽、代码正文底、行悬停 |
| `--color-surface-3` | `#eeeeee` | 徽章、次级按钮悬停 |

### 边框

多数控件没有边框。下面两个 token 只用于分隔线，不用于给每个盒子描一圈。

| Token | HEX | 用途 |
|---|---|---|
| `--color-border-subtle` | `#e4e4e4` | 卡片发丝色（通常走阴影，不走 border） |
| `--color-border-strong` | `#e0e0e0` | 表头下划线、页脚分隔、1px 分割 |

### 文字

| Token | HEX | 用途 |
|---|---|---|
| `--color-ink-900` | `#000000` | 标题、当前步骤、主数据 |
| `--color-ink-800` | `#1a1a1a` | 接近纯黑的正文强调 |
| `--color-ink-700` | `#3d3d3d` | 15px 正文。比参考站 `#707070` 更深，保证中文长句舒适 |
| `--color-ink-600` | `#5c5c5c` | 14px 以下的次要文字、占位符。对比度按 `#fbfbfb` 计算高于 4.5:1 |
| `--color-ink-500` | `#5c5c5c` | 与 ink-600 相同，兼容旧类名 |
| `--color-ink-400` | `#6b6b6b` | 更弱但仍可读的提示 |

不要用 `#a3a3a3` 做可读文字。

### 蓝色

| Token | HEX | 用途 |
|---|---|---|
| `--color-brand-50` | `#f4f4ff` | 极浅的选中底 |
| `--color-brand-100` | `#e8e8ff` | 品牌徽章底 |
| `--color-brand-200` | `#c8c8f4` | 浅色伴随 |
| `--color-brand-400` | `#6a6aff` | 页码状态点等小面积中间蓝 |
| `--color-brand-600` | `#3232ff` | 主按钮、标记、当前蓝点 |
| `--color-brand-700` | `#2424d4` | 主按钮悬停、选中名称 |
| `--color-brand-800` | `#1a1aa8` | 主按钮按下、品牌徽章字 |
| `--color-brand-900` | `#121270` | 少量深色品牌字 |

白字放在 `brand-600` 上。不要做大面积饱和蓝底，顶栏和页面底保持白色。

### 语义色

只用于状态和通道，不用于品牌。

| Token | HEX | 软底 | 分隔 | 用途 |
|---|---|---|---|---|
| `--color-success` | `#0a7d32` | `#eef8f2` | `#c5e4d0` | 通过、旧平台 PDF |
| `--color-warning` | `#9a3412` | `#fbf6ee` | `#ead4b4` | 严重、待复测 |
| `--color-danger` | `#c42323` | `#fdf2f2` | `#f0c8c8` | 失败、致命、新平台缺陷 |

通道：XML 用品牌蓝，旧平台用 success，新平台缺陷用 danger。软底类名是 `bg-success-soft`、`border-success-line`，warning 和 danger 同理。

禁止把紫色、粉色、橙色、近黑顶栏当作品牌。不要渐变字、霓虹光、装饰性毛玻璃。

## Typography

字体在 `index.html` 引入。Token 在 `src/index.css` 的 `@theme`。

| 角色 | 字体栈 | 类名 |
|---|---|---|
| 展示 / 模块标题（衬线） | `Noto Serif SC`, Songti SC | `.wb-display` / `.wb-title` |
| UI / 正文（无衬线） | `Public Sans`, `Noto Sans SC` | `.wb-body` / `.wb-meta` / 默认 |
| 等宽数据 | `Geist Mono`, `JetBrains Mono` | `.wb-data` / `.wb-matrix-value` |

中文正文走 Noto Sans SC；标题走 Noto Serif SC。不要把衬线铺到按钮、表格正文和导航。

| 角色 | 大小 | 字重 | 行高 | 用途 |
|---|---|---|---|---|
| 展示标题 `.wb-display` | 24px | 600 | 1.35 | 系统产品名 |
| 模块标题 `.wb-title` | 18px | 600 | 1.4 | 数据源上传、验证对比、矩阵标题 |
| 正文 `.wb-body` | 16px | 500 | 1.55 | 说明句、面板正文 |
| 控件 | 15px | 500 | — | 按钮、输入、分段 |
| 元信息 `.wb-meta` | 13px | 500 | 1.45 | 辅助说明、表头 |
| 数据 `.wb-data` | 13px | 500 | — | 保单号、XPath、计数，必须等宽 + `tabular-nums` |

规则：

- 字重只用 400、500、600。展示标题可用 600，不要用 800。
- 字距保持 `normal`；展示标题可 `0.01em`。
- 等宽只用于编号、XPath、代码、计数。
- 不要新写 `text-[9px]` / `text-[10px]` / `text-[11px]`。最小可读字号 13px（数据/元信息）。
- 标题与说明间距 12px；区块间距 32–48px。

## Spacing System

只用这组：`4 / 8 / 12 / 16 / 20 / 24 / 32`，对应 Tailwind 的 `1 / 2 / 3 / 4 / 5 / 6 / 8`。

| 位置 | 值 |
|---|---|
| 顶栏上内边距 | 24px（`pt-6`） |
| 页面左右 | 16px，`sm` 起 32px（`px-4 sm:px-8`） |
| 主栏区块间距 | 24px（`space-y-6`） |
| 卡片内边距 | 16px，宽屏 20px |
| 上传三列间距 | 12px |
| 列表行内边距 | 8px |
| 导航项间距 | 2px |

一组控件内部用 8px 或 12px。两个区块之间用 24px。标题上方的空间要大于标题下方。

## Layout System

| 项 | 值 |
|---|---|
| 内容最大宽度 | `1120px`（`max-w-[1120px]` 居中流） |
| 氛围 | `DirectoryEdgeScrims` 上下边缘模糊 |
| 顶导航 | 居中悬浮胶囊 `DirectoryFloatingPillNav`，不是宽屏后台顶栏 |
| 左侧筛选 | 不使用 |
| 内容容器 | `.dir-tray`（浅井）包 `.dir-sheet`（抬起白纸），禁止卡片套卡片 |
| 数据源 / 对比区 | 各自独立 `.wb-title`，区块间距 48px（`space-y-12`），sheet 内边距 20–28px；上传 `lg` 起 3 列 |
| 底部动作 | `DirectoryStickyCta` 磁吸胶囊：保存验证记录 / 导出清单 |
| 页脚 | `DirectoryFooter`：顶部分割线 +「XML × 旧平台 × 新平台三方核对 · 模板 … · 时钟 CST」 |

断点沿用 Tailwind：`sm` 640、`md` 768、`lg` 1024。双屏 PDF 在内容柱内横向滚动，画布尺寸契约不变。

禁止新增宽屏 sticky 后台顶栏。

## Component Design

类名都在 `src/index.css`。布局与交互原语在 `src/components/DirectoryPrimitives.tsx`。新界面优先用 `.dir-*` / `.wb-*`，不要再写一套颜色。

### 壳层

- 品牌锁区 `.wb-brand-lockup`：Logo `.wb-brand-logo` 高 52px，右侧 `.wb-display` 产品名「保险电子保单比对」，间距 16px。不放装饰图标。
- 品牌下方不放严重度摘要句（「承保 XML × … 致命 / 严重 / 轻微」），也不放「当前差异」`DirectoryActionLink`。
- 视图切换：`DirectoryFloatingPillNav`（对比验证 / 上传合同 / 偏差清单 / 批量任务 / 实施指南）。
- 「一键核对」= 全页识别 + 全页语义核对；主按钮样式与「本页 AI 识别」相同（`.wb-btn-primary`）。
- AI 基座三场景：`recognize`（本页 AI 识别）、`audit`（本页 AI 语义核对）、`one_click`（一键核对）。
- 「导出清单」仅在偏差清单可用，且需多选至少一条保单合同号后才可导出。
- 不展示「导入 / 切换 XML」快捷气泡，也不展示「视觉模型已配置」状态徽章。
- 首屏可放 `DirectoryCollage`；XML 不默认载入，在数据源上传区操作。
- 主 CTA 在 `DirectoryStickyCta`，不放宽屏顶栏按钮条。
- 页脚必须清晰可读：三方核对说明、模板链接、实时 CST 时钟。
- 「全合同文字可读率」「全合同逐页章节索引」标题用 `.wb-title`，与三方核对矩阵同级；章节索引宽屏一行 8 页（`lg:grid-cols-8`）。
- 「偏差清单」列表每条单行；详情用 `z-50` 遮罩弹窗，不在列表下方展开。

### 托盘与纸面

- `.dir-tray`：浅底圆角 8px，内边距 10px。
- `.dir-sheet`：白底、发丝阴影、圆角 4px。业务内容放在 sheet 上。
- 不要在 `.wb-card` 里再套 `.wb-card` / `.dir-sheet`。

### 按钮

高 36px，圆角 8px，14px / 500，左右 12px。

| 类 | 外观 |
|---|---|
| `.wb-btn-primary` | 底 `#3232ff`，白字。悬停 `#2424d4`，按下 `#1a1aa8`。阴影是参考站 badge 的发丝高光 |
| `.wb-btn-secondary` | 底 `#f2f2f2`，黑字，无边框。悬停 `#eee` |
| `.wb-btn-ghost` | 透明，`ink-600`。悬停底 `#f2f2f2`、字变黑 |
| `.wb-btn-danger` | 仅用于不可恢复的删除 |

一个区域只有一个 primary。禁用是 `opacity: 0.45`，并 `cursor: not-allowed`。

PDF 页码翻页组（`.wb-seg` + 页码 `select`）与「本页 AI 识别」同高 36px，不要再缩成矮控件。

### 输入 `.wb-input`

高 36px，圆角 8px，底 `#f2f2f2`，无边框，14px / 500，左右 12px。占位符 `ink-600`。聚焦时底变白，并套 2px 品牌焦点环。搜索图标放在左侧 12px，输入左内边距至少 36px。

### 分段控件 `.wb-seg`

轨道是 `#f2f2f2`，内边距 2px，圆角 8px。子项用 `.wb-chip`。选中项加 `.wb-chip-active`：白底、黑字、`--shadow-xs`。用于 PDF 子视图、模板引擎切换、页码翻页组。不要在这里用实心蓝胶囊。

### 徽章 `.wb-badge`

高 22px，圆角 6px，12px / 500，底 `#eee`。变体：`wb-badge-brand`、`wb-badge-success`、`wb-badge-warning`、`wb-badge-danger`。不要再加 1px 彩色边框。

### 卡片 `.wb-card`

白底，圆角 12px，`--shadow-sm`。不要再加 `border`。卡片里不要套卡片。上传三槽是 `#f2f2f2` 的圆角 8px 井，放在同一张卡片里。

拖放区 `.wb-drop`：白底、`--shadow-xs`、圆角 8px。悬停或 `.is-hot` 时换成焦点环，而不是虚线彩框。

### 列表 `.wb-row`

15px / 500，圆角 6px，内边距 8px，间距 12px。悬停底 `#f2f2f2`。名字用 `ink-900`，说明用 `ink-700`。

缺陷列表的选中项是 `surface-2` 底，字段名变为 `brand-700`。不要用整块蓝底白字。

### 表格 `.wb-table`

表头 13px / `ink-700`，底部分割线 `border-strong`。单元格 15px / `ink-900`，内边距 12–14px。行悬停 `surface-2`。严重级别用语义字色和徽章，不只靠颜色，保留文字。

### 三方核对矩阵 `.wb-matrix`

用于「XML × 旧平台 PDF × 新平台 PDF」字段矩阵。外层 `.wb-matrix-wrap`。列仅为：核对字段、承保中心 XML、旧平台 PDF、新平台 PDF、比对结论。不设「定位修复」列。

| 区域 | 样式 |
|---|---|
| 表头 | `brand-100` 底、`brand-900` 字；旧列偏 success 软底，新列偏 danger 软底 |
| 奇数行 | 白底 `surface-0` |
| 偶数行 | 极浅蓝 `brand-50` |
| 悬停 | `brand-100` |
| 不匹配行 | 左侧 3px `danger` 内描边（`.is-mismatch`），不整行深红底 |
| 状态 | 只用 `.wb-badge` / `.wb-badge-*`，字号 ≥13px，不与行底色抢对比 |
| 字段名 | `.wb-matrix-field`；XPath `.wb-matrix-xpath`；值 `.wb-matrix-value` |

禁止在矩阵单元格里再铺大面积 success/danger 底色（会冲掉斑马纹与徽章）。

### 代码 `.wb-code`

白底卡片。顶栏 `.wb-code-bar` 是 14px 黑字加底部分割。代码区底 `#f2f2f2`，字 `#000`，13px Geist Mono。不要用近黑代码主题当品牌。

### 弹窗

遮罩 `rgba(0,0,0,0.4)`，不要毛玻璃。面板白底、圆角 12px、`--shadow-lg`、`z-50`。XML 检查器的开关行为保持不变。

### 空、加载、错误

- 空：一句 `ink-600` 说明，加一个明确动作。
- 加载：`Loader2` 旋转，颜色 `brand-700`。
- 错误：`danger-soft` 底、`danger` 字，写清失败原因。

## Border & Radius

| Token | 值 | 用途 |
|---|---|---|
| `--radius-sm` / `--radius-md` | 6px | 导航、徽章、列表行、小按钮内的芯片 |
| `--radius-lg` | 8px | 输入、分段轨道、拖放区 |
| 卡片 / 弹窗 | 12px | `.wb-card`、`.wb-code`、弹窗，写死 12px，不跟 `--radius-xl` 漂移 |
| 圆点 | 999px | 当前步骤的 6px 点 |

分割线只有 1px `border-strong`。不要用 3px 以上的色条边。

## Shadow & Elevation

| Token | 值 | 用途 |
|---|---|---|
| `--shadow-xs` | `inset 0 .5px 0 #fff, 0 0 0 .5px #e0e0e0, inset 0 -.5px 0 #d0d0d0, 0 2px 5px #00000010` | 选中芯片、拖放区 |
| `--shadow-sm` | `0 0 0 .5px #e4e4e4, 0 1px 2px #00000008, 0 6px 20px -8px #00000012` | 卡片 |
| `--shadow-lg` | `0 0 0 .5px #00000014, inset 0 1px 0 #fff, 0 12px 32px -8px #00000030` | 弹窗 |
| `--wb-focus` | `0 0 0 2px color-mix(in srgb, #3232ff 35%, transparent)` | 键盘焦点、拖放热态 |

阴影必须有偏移或发丝描边。不要用无偏移的彩色光晕当装饰，也不要硬偏移投影。

## Iconography

使用 `lucide-react`，描边图标，同一屏里尺寸只取 14px 或 16px（`w-3.5` / `w-4`）。图标颜色跟随文字，不要给每个图标单独铺一块彩色方底。步骤导航不放图标，标签已经说明步骤。

不要用 emoji 代替图标。

## Interaction States

| 状态 | 规则 |
|---|---|
| Hover | 150ms 只改颜色或底色。导航变黑。次级按钮底变 `#eee`。行变 `#f2f2f2` |
| Focus | 全局 2px 品牌环，35% 混合。不要浏览器默认蓝框 |
| Active | 主按钮 `#1a1aa8`。导航当前项见上 |
| Disabled | 不透明度 0.45，禁止指针 |
| Loading | 按钮内或文字旁的旋转图标，不跳动布局 |
| Selected | 列表用浅井加品牌色名字。分段控件用白块。页码当前项用 2px 品牌环，不用整块蓝底 |

表单错误贴在控件附近。成功反馈用按钮文案变化（已复制、已保存），不弹无信息的装饰动画。

## Motion & Animation

- 颜色和底色：150ms ease。
- 较大的位移：`cubic-bezier(.645, .045, .355, 1)`。
- 不给每个区块做进场动画。
- 唯一持续运动是加载中的旋转。
- 数据表不做“悬停时其他行变淡”。

## Responsive Design

| 宽度 | 行为 |
|---|---|
| `< 768px` | 上传区 1 列；悬浮 pill 顶导航保留 |
| `≥ 768px` | 上传区 3 列；内容柱 `max-w-[1120px]` |
| 任意宽度 | 双屏 PDF 在 tray/sheet 内横向滚动 |

不要恢复宽屏后台 sticky 顶栏或左侧筛选轨。

## Accessibility

- 正文和占位符在所在底色上至少 4.5:1。因此次要文字用 `#5c5c5c`，不用参考站的 `#a3a3a3`。
- 白字在 `#3232ff` 上可用。语义色文字用上表的深色值，不使用 300 段浅色字。
- 步骤导航保留 `role="tab"` 和 `aria-selected`。短标签配 `title` 全称。
- 通过 / 失败同时有文字，不只靠颜色。
- `:focus-visible` 可见。鼠标点击不留下焦点框。
- 选区底色是品牌蓝 18% 混白，文字保持黑色。
- 滚动条拇指 `#dedede`，2px 底色描边，圆角。

## Implementation Guidelines

| 规范 | 代码 |
|---|---|
| Token | `src/index.css` `@theme` 与 `:root` |
| 字体 | `index.html` |
| 壳层与步骤 | `src/App.tsx` + `DirectoryPrimitives.tsx` |
| 结构类 | `.dir-tray` `.dir-sheet` `.dir-list` `.dir-badge` `.dir-divider` |
| 字体类 | `.wb-display` `.wb-title` `.wb-body` `.wb-meta` `.wb-data` `.wb-brand-lockup` `.wb-brand-logo` |
| 控件类 | `.wb-card` `.wb-btn-*` `.wb-chip` `.wb-seg` `.wb-input` `.wb-badge*` `.wb-code` `.wb-table` `.wb-matrix` `.wb-drop` |
| 面板 | `src/components/*.tsx` |

新代码使用 token 类：`bg-surface-*`、`text-ink-*`、`bg-brand-*`、`text-success`、`bg-danger-soft`。不要新写 `slate-*`、`emerald-*`、`rose-*`、`amber-*`、`blue-*`、`sky-*`、`indigo-*`。

以下交互尺寸是功能契约，改样式时不要动：

- `pdfBrowser` / `RealPdfDualViewer` 的画布尺寸
- `ThreeWayUploadPanel` 里文件输入的绝对定位遮罩
- `ContractViewer` 的 `transform: scale(...)`
- 点击差异后选中诊断项
- `XmlInspectorModal` 的 `z-50`

改颜色、字号、间距、阴影、圆角或组件外观时，同步改本文件。

## Change Log

### 2026-11-24 (alert email)

- 「设置」增加「告警与推送」：SMTP 与值班收件人用 `.wb-input` / `.wb-chip`，自动告警开关用 `.wb-chip-active`，测试邮件用 `.wb-btn-secondary`；不提供发件人字段与事件勾选（系统自动识别并推送），不新增颜色、字号或卡片变体。

### 2026-11-17 (nav / one-click verify / export)

- 导航「视觉双屏」改名为「对比验证」。
- 「一键核对」= 全页识别 + 全页语义核对；与「本页 AI 识别」同为 primary。
- 上传合同表头改为「保单合同号」，保存时必须解析到非空合同号。
- 「导出清单」仅偏差清单可点，支持多选批量导出。

### 2026-11-17 (ocr / ledger / type)

- 「一键识别全部合同页」改为强制全页识别（含矢量页），不再只跑纯图片页。
- 可读率与章节索引标题对齐 `.wb-title`；页码网格宽屏一行 8 列。
- 偏差清单改为单行列表 + 点击弹详情。

### 2026-11-17 (header / matrix trim)

- 删除品牌下方严重度摘要与「当前差异」跳转链。
- PDF 页码控件与「本页 AI 识别」统一 36px 控件高；按钮规范改为 36px。
- `.wb-matrix` 去掉「定位修复」列。

### 2026-11-17 (type / brand / matrix)

- 引入衬线展示字体 `Noto Serif SC`；建立 `.wb-display` / `.wb-title` / `.wb-body` / `.wb-meta` / `.wb-data`。
- 正文字号提到 16px；Logo 高 52px + 衬线产品名锁区。
- 内容柱加宽到 1120px；上传与对比区加大留白。
- 新增 `.wb-matrix` 白/浅蓝斑马核对表，状态统一走徽章。

### 2026-11-16 (shell polish)

- Logo 旁放产品名，去掉 `DirectoryMark`；删除左侧筛选轨与「导入/切换 XML」「视觉模型已配置」。
- 数据源上传与验证对比分区加标题与留白；页脚强化分隔与时钟。

### 2026-11-16 (directory shell)

- 壳层改为居中流 + `DirectoryFloatingPillNav`。
- 业务内容装入 `.dir-tray` / `.dir-sheet`；底部 `DirectoryStickyCta`，去掉宽屏后台顶栏。
- 复用 `DirectoryPrimitives.tsx` 与 `index.css` 的 `.dir-*` / `.wb-*`。

### 2026-11-17 (batch jobs)

- 导航增加「批量任务」：列表 + 详情弹窗 + 手动跑批；沿用 `.wb-row` / `.wb-badge` / 详情遮罩，不加新卡片样式。
- 「偏差清单」行内增加来源徽章（手工 / 批量S3）。

### 2026-11-16 (logo / api / trim)

- 顶栏左侧改用瑞众保险 Logo 图片；去掉「查看原始承保XML」与 XML 默认载入。
- 去掉「图片页视觉识别引擎…」状态模块。
- 开发态 API 直连 `127.0.0.1:8001`（CORS + `VITE_API_BASE`），避免 Vite 代理返回 HTML 导致 JSON 解析失败。

### 2026-11-16 (uploads / no-login / ledger)

- 导航增加「上传合同」；「偏差清单」改为已验证保单主从台账（选保单号看明细，可删除）。
- 去掉顶栏登录；验证记录与视觉接口无需鉴权。
- 去掉【旧打印平台基准版】/【新外采打印平台候选版】样例双屏；未上传 PDF 时显示空态。

### 2026-11-16 (chrome trim)

- 去掉顶栏说明句、状态长句和页脚说明句。
- 「缺陷清单」改称「偏差清单」，导出按钮改称「导出偏差清单」。
- 「三方数据源」仅在视觉双屏显示；样例双屏下的选中缺陷详情卡去掉。

### 2026-11-16

按 Directoryyy 亮色主题的实测值重建规范，并改到代码里。

- 页面底改为 `#fbfbfb`，强调色改为实测的 `#3232ff`。
- 字体改为 Public Sans、Noto Sans SC、Geist Mono。
- 顶栏从色条和实心步骤胶囊，改为文字状态句和带蓝点的文字导航。
- 卡片、输入、按钮改为无边框填充和发丝阴影。
- 代码块从近黑主题改为浅色井。
- 次要文字从参考站的 `#a3a3a3` 调整为 `#5c5c5c`，以满足对比度。
- 建立 `AGENTS.md`：之后的界面改动必须读取并维护本文件。
