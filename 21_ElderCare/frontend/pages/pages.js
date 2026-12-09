/* ==========================================================================
   pages.js —— 智慧社区养老陪伴机器人（ElderCare）的业务页面

   页面结构（4 个视图，全部为适老化的大字号、高对比度设计）：
   1. companion：大字号陪聊、快捷指令、心情问候、意图解释、紧急求助按钮与安全面板；
   2. reminders：今日提醒、到期提示、新增/编辑/完成提醒、Q-Learning 提醒策略建议；
   3. safety：家属与社区联系人、SOS 历史、安全设置（默认联系人、自动求助、免打扰、高对比度）；
   4. method：意图分类器与 Q-Learning 的原理、指标、混淆矩阵、Q 热力图与小实验。

   平台能力通过 window.AIP 访问（shell.js 在页面脚本之后加载，AIP 只在组件运行时使用）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误、隐式全局变量尽早变成异常，减少调试成本。

    /* ------------------------------------------------------------------
       一、适老化样式注入
       ------------------------------------------------------------------ */
    // ↓ 样式表唯一 id：重复挂载视图时避免重复插入 <style>。
    const STYLE_ID = "eldercare-accessibility-style";

    // ↓ 把适老化 CSS 注入 <head>；ui.css 是平台冻结文件，不能改，所以用运行时注入扩展。
    function ensureStyles() {
        // ↓ 已经注入过就直接返回，保证幂等。
        if (document.getElementById(STYLE_ID)) return;
        // ↓ 创建 style 元素。
        const style = document.createElement("style");
        // ↓ 设置 id，便于重复调用时识别。
        style.id = STYLE_ID;
        // ↓ 样式内容：每一组都写中文注释，解释为什么这样设计。
        style.textContent = [
            "/* ↓ 页面基础字号：17px 起步，明显大于普通后台，减轻老花眼阅读负担。 */",
            ".ec-page { font-size: 17px; line-height: 1.65; }",
            "/* ↓ 页面标题加大到 32px，保证第一眼就能看清当前在哪个页面。 */",
            ".ec-page .page-title { font-size: 32px; letter-spacing: -0.02em; }",
            "/* ↓ 副标题也放大，并限制行宽，避免一行太长导致串行。 */",
            ".ec-page .page-sub { font-size: 17px; max-width: 72ch; }",
            "/* ↓ 正文字号统一放大，符合 WCAG 对老年用户的可读性建议。 */",
            ".ec-page p, .ec-page li, .ec-page td, .ec-page th { font-size: 1.02rem; }",
            "/* ↓ 焦点环：键盘操作时用 3px 高对比描边，保证看得见当前焦点。 */",
            ".ec-page .btn:focus-visible, .ec-page .input:focus-visible, .ec-page .select:focus-visible, .ec-page .textarea:focus-visible, .ec-page .ec-switch:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }",

            "/* ↓ 顶部安全横条：常驻显示“是否安全”，颜色随状态变化，老人不用寻找。 */",
            ".ec-safety-strip { display: flex; align-items: center; justify-content: space-between; gap: 18px; flex-wrap: wrap; padding: 16px 20px; margin-bottom: 18px; background: var(--surface); border: 2px solid var(--line); border-left: 8px solid var(--success); border-radius: 18px; box-shadow: var(--shadow-sm); }",
            "/* ↓ 警告状态：有漏服提醒时用琥珀色左边框。 */",
            ".ec-safety-strip.is-warning { border-left-color: var(--warning); background: var(--warning-soft); }",
            "/* ↓ 危险状态：有未处理 SOS 时用红色左边框与浅红底，形成强提示。 */",
            ".ec-safety-strip.is-danger { border-left-color: var(--danger); background: var(--danger-soft); }",
            "/* ↓ 横条左侧内容：图标 + 文字。 */",
            ".ec-safety-main { display: flex; align-items: center; gap: 14px; min-width: 0; }",
            "/* ↓ 安全图标：用主题色强调，尺寸更大。 */",
            ".ec-safety-icon { display: inline-flex; align-items: center; justify-content: center; width: 52px; height: 52px; border-radius: 14px; background: var(--surface-2); color: var(--accent); flex: none; }",
            "/* ↓ 横条标题：18px 加粗，是老人最先读到的安全结论。 */",
            ".ec-safety-title { font-size: 1.16rem; font-weight: 700; }",
            "/* ↓ 横条副标题：解释原因与下一步。 */",
            ".ec-safety-sub { font-size: .98rem; color: var(--muted); }",

            "/* ↓ 紧急求助按钮：红色、超大，永远放在安全横条右侧。 */",
            ".ec-sos-btn { display: inline-flex; align-items: center; justify-content: center; gap: 10px; min-height: 72px; padding: 0 26px; border: none; border-radius: 16px; background: var(--danger); color: #fff; font-size: 1.16rem; font-weight: 700; cursor: pointer; box-shadow: var(--shadow-md); flex: none; }",
            "/* ↓ 悬停时略压暗，给出可点击反馈。 */",
            ".ec-sos-btn:hover { filter: brightness(.92); }",
            "/* ↓ 按下时轻微下沉，模拟真实按钮手感。 */",
            ".ec-sos-btn:active { transform: translateY(1px); }",

            "/* ↓ 陪聊页两栏：左侧聊天为主，右侧安全与解释为辅。 */",
            ".ec-grid { display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(320px, 1fr); gap: 18px; align-items: start; }",
            "/* ↓ 窄屏自动变成单列，手机与平板也能用。 */",
            "@media (max-width: 1080px) { .ec-grid { grid-template-columns: minmax(0, 1fr); } }",

            "/* ↓ 聊天卡片内容纵向排列：消息区、快捷指令、输入区依次排开。 */",
            ".ec-chat-body { display: flex; flex-direction: column; gap: 14px; }",
            "/* ↓ 消息区：浅色底、可滚动，限制高度避免页面无限变长。 */",
            ".ec-chat { display: flex; flex-direction: column; gap: 12px; min-height: 320px; max-height: 52vh; overflow-y: auto; padding: 16px; background: var(--surface-2); border: 1px solid var(--line); border-radius: 16px; }",
            "/* ↓ 气泡：1.12rem 字号，行高 1.6，保证长句也容易读。 */",
            ".ec-bubble { max-width: 84%; padding: 14px 18px; border-radius: 18px; font-size: 1.12rem; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }",
            "/* ↓ 用户气泡靠右、主题色底白字，方向感明确。 */",
            ".ec-bubble.user { align-self: flex-end; background: var(--accent); color: #fff; border-bottom-right-radius: 6px; }",
            "/* ↓ 助手气泡靠左、白底细边框，像一张温和的便签。 */",
            ".ec-bubble.bot { align-self: flex-start; background: var(--surface); border: 1px solid var(--line); border-bottom-left-radius: 6px; }",
            "/* ↓ 气泡下方的元信息：意图、置信度、时间等。 */",
            ".ec-bubble-meta { margin-top: 6px; font-size: .82rem; color: var(--muted); }",
            "/* ↓ 快捷指令区：自动换行的大按钮，减少打字负担。 */",
            ".ec-quick { display: flex; flex-wrap: wrap; gap: 10px; }",
            "/* ↓ 快捷按钮：至少 52px 高，手指更容易点中。 */",
            ".ec-quick .btn { min-height: 52px; padding: 0 18px; font-size: 1rem; }",
            "/* ↓ 输入区：文本域与发送按钮底部对齐。 */",
            ".ec-composer { display: flex; gap: 10px; align-items: stretch; }",
            "/* ↓ 输入框：1.1rem 字号、64px 高，输入时不费眼。 */",
            ".ec-composer .textarea { flex: 1; min-height: 64px; font-size: 1.1rem; }",
            "/* ↓ 发送按钮：与输入框同高，图标清晰。 */",
            ".ec-composer .btn { min-height: 64px; min-width: 64px; }",
            "/* ↓ 心情问候按钮行。 */",
            ".ec-mood-row { display: flex; flex-wrap: wrap; gap: 10px; }",
            "/* ↓ 心情按钮同样放大，方便点选。 */",
            ".ec-mood-row .btn { min-height: 52px; font-size: 1rem; }",

            "/* ↓ 指标网格：右侧快照用两列小卡片。 */",
            ".ec-stat-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }",
            "/* ↓ 单个指标卡片：浅底、细边框、圆角。 */",
            ".ec-stat { padding: 12px 14px; background: var(--surface-2); border: 1px solid var(--line); border-radius: 12px; }",
            "/* ↓ 指标数值：1.6rem 加粗，是视觉重点。 */",
            ".ec-stat-value { font-size: 1.6rem; font-weight: 700; font-variant-numeric: tabular-nums; }",
            "/* ↓ 指标名称：略小、次级颜色。 */",
            ".ec-stat-label { font-size: .92rem; color: var(--muted); }",

            "/* ↓ 置信度进度条：用主题色填充，直观展示模型把握。 */",
            ".ec-confidence { height: 12px; overflow: hidden; background: var(--surface-2); border: 1px solid var(--line); border-radius: 999px; }",
            "/* ↓ 进度条填充。 */",
            ".ec-confidence-fill { height: 100%; background: var(--accent); transition: width .35s var(--ease); }",
            "/* ↓ 置信度较低时用琥珀色提醒用户“可能没听清”。 */",
            ".ec-confidence-fill.low { background: var(--warning); }",
            "/* ↓ 模糊匹配行：左右分布，底部虚线分隔。 */",
            ".ec-fuzzy-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 0; border-bottom: 1px dashed var(--line); font-size: 1rem; }",
            "/* ↓ 最后一行去掉分隔线。 */",
            ".ec-fuzzy-row:last-child { border-bottom: none; }",

            "/* ↓ 联系人卡片：左侧姓名电话，右侧大号拨号按钮。 */",
            ".ec-contact-card { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 14px 16px; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; }",
            "/* ↓ 相邻卡片之间留出间距。 */",
            ".ec-contact-card + .ec-contact-card { margin-top: 10px; }",
            "/* ↓ 联系人姓名：加粗放大。 */",
            ".ec-contact-name { font-size: 1.08rem; font-weight: 700; }",
            "/* ↓ 联系人关系与电话：次级颜色。 */",
            ".ec-contact-meta { font-size: .95rem; color: var(--muted); }",
            "/* ↓ 拨号按钮：至少 48px 高，符合触控最小尺寸。 */",
            ".ec-call-btn { min-height: 48px; white-space: nowrap; }",

            "/* ↓ 提醒行：左侧时间、中间内容、右侧操作，状态用左边框颜色区分。 */",
            ".ec-reminder-row { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; gap: 16px; align-items: center; padding: 16px; background: var(--surface); border: 1px solid var(--line); border-left: 7px solid var(--line-strong); border-radius: 14px; }",
            "/* ↓ 行与行之间留白，避免视觉拥挤。 */",
            ".ec-reminder-row + .ec-reminder-row { margin-top: 12px; }",
            "/* ↓ 到期：琥珀色左边框与浅琥珀底。 */",
            ".ec-reminder-row.is-due { border-left-color: var(--warning); background: var(--warning-soft); }",
            "/* ↓ 漏服：红色左边框与浅红底，提醒尽快处理。 */",
            ".ec-reminder-row.is-missed { border-left-color: var(--danger); background: var(--danger-soft); }",
            "/* ↓ 已完成：绿色左边框，并稍微降低存在感。 */",
            ".ec-reminder-row.is-done { border-left-color: var(--success); }",
            "/* ↓ 时间列：1.7rem 等宽数字，老人一眼能读出几点。 */",
            ".ec-reminder-time { font-size: 1.7rem; font-weight: 700; font-variant-numeric: tabular-nums; }",
            "/* ↓ 提醒标题：1.16rem 加粗。 */",
            ".ec-reminder-title { font-size: 1.16rem; font-weight: 700; }",
            "/* ↓ 提醒元信息：标签、剂量、渠道自动换行。 */",
            ".ec-reminder-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 6px; font-size: .95rem; color: var(--muted); }",
            "/* ↓ 右侧操作区纵向排列。 */",
            ".ec-reminder-side { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }",
            "/* ↓ 操作按钮自动换行，窄屏不会溢出。 */",
            ".ec-reminder-side .row { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px; }",
            "/* ↓ 窄屏时提醒行改为纵向，避免三列被压扁。 */",
            "@media (max-width: 760px) { .ec-reminder-row { grid-template-columns: 1fr; } .ec-reminder-side { align-items: flex-start; } }",

            "/* ↓ 策略卡：左侧说明、右侧最佳时间，窄屏可换行。 */",
            ".ec-policy { display: flex; align-items: center; justify-content: space-between; gap: 20px; flex-wrap: wrap; }",
            "/* ↓ 策略右侧：大号时间 + 渠道标签。 */",
            ".ec-policy-best { text-align: right; }",
            "/* ↓ 最佳时间：2rem 加粗。 */",
            ".ec-policy-time { font-size: 2rem; font-weight: 700; font-variant-numeric: tabular-nums; }",
            "/* ↓ Q 值列表：三列网格，方便对比不同动作。 */",
            ".ec-policy-q { display: grid; gap: 8px; margin-top: 14px; }",
            "/* ↓ 单行 Q 值：动作名、条形、数值。 */",
            ".ec-policy-q-row { display: grid; grid-template-columns: minmax(110px, 170px) minmax(0, 1fr) 62px; gap: 10px; align-items: center; font-size: .93rem; }",
            "/* ↓ 条形轨道：比置信度条更细。 */",
            ".ec-q-track { height: 9px; overflow: hidden; background: var(--surface-2); border-radius: 999px; border: 1px solid var(--line); }",
            "/* ↓ 条形填充。 */",
            ".ec-q-fill { height: 100%; background: var(--accent); }",
            "/* ↓ 最佳动作的条形用成功色突出。 */",
            ".ec-q-fill.best { background: var(--success); }",

            "/* ↓ 表单网格：两列，备注与标题占满整行。 */",
            ".ec-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }",
            "/* ↓ 占满整行字段。 */",
            ".ec-form-grid .full { grid-column: 1 / -1; }",
            "/* ↓ 窄屏表单改为单列。 */",
            "@media (max-width: 720px) { .ec-form-grid { grid-template-columns: 1fr; } }",
            "/* ↓ 表单控件统一放大到 1.08rem、52px 高。 */",
            ".ec-page .input, .ec-page .select, .ec-page .textarea { font-size: 1.08rem; min-height: 52px; }",
            "/* ↓ 标签加粗，便于快速定位字段。 */",
            ".ec-page .label { font-size: 1rem; font-weight: 600; }",

            "/* ↓ 开关行：左说明右开关，底部细线分隔。 */",
            ".ec-switch-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 0; border-bottom: 1px solid var(--line); }",
            "/* ↓ 最后一行去掉分隔线。 */",
            ".ec-switch-row:last-child { border-bottom: none; }",
            "/* ↓ 开关说明主文本。 */",
            ".ec-switch-text { font-size: 1.02rem; font-weight: 600; }",
            "/* ↓ 开关说明副文本。 */",
            ".ec-switch-sub { margin-top: 2px; font-size: .92rem; color: var(--muted); }",
            "/* ↓ 自定义开关：用 appearance:none 去掉原生样式，保持大尺寸。 */",
            ".ec-switch { position: relative; flex: none; width: 56px; height: 32px; appearance: none; border: none; border-radius: 999px; background: var(--line-strong); cursor: pointer; transition: background .2s; }",
            "/* ↓ 选中时主题色。 */",
            ".ec-switch:checked { background: var(--accent); }",
            "/* ↓ 开关滑块：白色圆点。 */",
            ".ec-switch::after { content: ''; position: absolute; top: 4px; left: 4px; width: 24px; height: 24px; border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,.3); transition: transform .2s; }",
            "/* ↓ 选中时滑块右移。 */",
            ".ec-switch:checked::after { transform: translateX(24px); }",

            "/* ↓ SOS 弹窗警告：红色边框与浅红底，提醒这是重要操作。 */",
            ".ec-sos-warning { padding: 14px 16px; background: var(--danger-soft); border: 2px solid var(--danger); border-radius: 14px; color: var(--ink); font-size: 1rem; }",
            "/* ↓ 联系人单选项：整行可点，选中时红色边框。 */",
            ".ec-contact-option { display: flex; align-items: center; gap: 12px; margin-top: 10px; padding: 12px 14px; background: var(--surface); border: 2px solid var(--line); border-radius: 14px; cursor: pointer; }",
            "/* ↓ 选中态。 */",
            ".ec-contact-option.active { border-color: var(--danger); background: var(--danger-soft); }",
            "/* ↓ 单选框放大到 22px，老人更容易点中。 */",
            ".ec-contact-option input { width: 22px; height: 22px; accent-color: var(--danger); flex: none; }",
            "/* ↓ SOS 历史条目：与联系人卡片类似的浅底卡片。 */",
            ".ec-sos-item { padding: 16px; background: var(--surface); border: 1px solid var(--line); border-left: 7px solid var(--success); border-radius: 14px; }",
            "/* ↓ 未处理 SOS：红色左边框。 */",
            ".ec-sos-item.is-open { border-left-color: var(--danger); background: var(--danger-soft); }",
            "/* ↓ 相邻历史条目留白。 */",
            ".ec-sos-item + .ec-sos-item { margin-top: 12px; }",

            "/* ↓ 方法页卡片网格：两列展示算法说明与指标。 */",
            ".ec-method-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }",
            "/* ↓ 窄屏单列。 */",
            "@media (max-width: 980px) { .ec-method-grid { grid-template-columns: 1fr; } }",
            "/* ↓ 大指标：2rem 加粗数字。 */",
            ".ec-metric-value { font-size: 2rem; font-weight: 700; font-variant-numeric: tabular-nums; }",
            "/* ↓ 指标说明。 */",
            ".ec-metric-label { font-size: .95rem; color: var(--muted); }",
            "/* ↓ 词条云：自动换行的小胶囊。 */",
            ".ec-token-list { display: flex; flex-wrap: wrap; gap: 6px; }",
            "/* ↓ 单个词条：等宽字体，便于查看具体 token。 */",
            ".ec-token { padding: 4px 10px; font-family: var(--font-mono); font-size: .84rem; background: var(--surface-2); border: 1px solid var(--line); border-radius: 999px; }",
            "/* ↓ 公式块：浅底等宽，突出算法。 */",
            ".ec-formula { padding: 12px 14px; font-family: var(--font-mono); font-size: .92rem; background: var(--surface-2); border: 1px solid var(--line); border-radius: 12px; overflow-x: auto; }",

            "/* ↓ 高对比度模式：覆盖设计令牌，把文字与边框对比拉到最高。 */",
            "html.ec-high-contrast { --ink: #000; --muted: #1a1a1a; --faint: #333; --line: #777; --line-strong: #000; --surface: #fff; --surface-2: #f3f3f3; --bg: #fff; }",
            "/* ↓ 深色主题下的高对比度：黑底白字。 */",
            "html.ec-high-contrast[data-theme='dark'] { --ink: #fff; --muted: #ededed; --faint: #cfcfcf; --line: #999; --line-strong: #fff; --surface: #000; --surface-2: #141414; --bg: #000; }",
            "/* ↓ 高对比度下整体字号再放大。 */",
            "html.ec-high-contrast .ec-page { font-size: 19px; }",
            "/* ↓ 高对比度下聊天气泡再放大。 */",
            "html.ec-high-contrast .ec-bubble { font-size: 1.22rem; }",
            "/* ↓ 高对比度下安全横条边框更粗。 */",
            "html.ec-high-contrast .ec-safety-strip { border-width: 3px; }",
        ].join("\n");
        // ↓ 挂到 <head>，样式立即生效。
        document.head.appendChild(style);
    }

    // ↓ 文件加载时就注入样式，避免用户第一次进入页面时闪烁。
    ensureStyles();

    /* ------------------------------------------------------------------
       二、小工具函数
       ------------------------------------------------------------------ */
    // ↓ 高对比度偏好的 localStorage 键名。
    const CONTRAST_KEY = "eldercare_high_contrast";

    // ↓ 应用或取消高对比度：直接给 <html> 加类，CSS 通过类选择器覆盖变量。
    function applyContrast(enabled) {
        // ↓ toggle 的第二个参数为 true 时添加，false 时移除。
        document.documentElement.classList.toggle("ec-high-contrast", !!enabled);
        // ↓ 持久化，下次打开仍然生效。
        localStorage.setItem(CONTRAST_KEY, enabled ? "1" : "0");
    }

    // ↓ 读取高对比度偏好：默认关闭。
    function readContrast() {
        // ↓ localStorage 可能因隐私模式抛异常，用 try 包裹。
        try {
            // ↓ 等于 "1" 表示开启。
            return localStorage.getItem(CONTRAST_KEY) === "1";
        } catch (err) {
            // ↓ 读取失败按关闭处理。
            return false;
        }
    }

    // ↓ 从后端返回的双语对象中取当前语言的文本。
    function loc(value, locale) {
        // ↓ 空值兜底。
        if (!value) return "";
        // ↓ 字符串直接返回。
        if (typeof value === "string") return value;
        // ↓ 优先当前语言，其次英文，最后中文。
        return value[locale] || value.en || value.zh || "";
    }

    // ↓ 状态 → 徽标样式类。
    function statusBadge(status) {
        // ↓ 已完成用成功色。
        if (status === "done") return "badge-success";
        // ↓ 到期用警告色。
        if (status === "due") return "badge-warning";
        // ↓ 漏服用危险色。
        if (status === "missed") return "badge-danger";
        // ↓ 未到时间用中性色。
        return "badge";
    }

    // ↓ 状态 → i18n 键。
    function statusKey(status) {
        // ↓ 首字母大写拼出 ec.statusDone 这类键。
        return "ec.status" + String(status || "upcoming").charAt(0).toUpperCase() + String(status || "upcoming").slice(1);
    }

    // ↓ 意图 id → 中英文标签；用于聊天历史与解释面板（后端也会返回同样结构）。
    const INTENT_LABELS = {
        greet: {en: "Greeting", zh: "打招呼"},
        med_taken: {en: "Medicine taken", zh: "已经吃药"},
        med_reminder: {en: "Medicine reminder", zh: "吃药提醒"},
        appointment: {en: "Appointment", zh: "看病预约"},
        mood_good: {en: "Good mood", zh: "心情很好"},
        mood_bad: {en: "Low mood", zh: "心情低落"},
        sos: {en: "Emergency SOS", zh: "紧急呼救"},
        weather: {en: "Weather", zh: "天气"},
        call_family: {en: "Call family", zh: "联系家人"},
        entertainment: {en: "Entertainment", zh: "娱乐消遣"},
        meal: {en: "Meal", zh: "吃饭"},
        sleep: {en: "Sleep", zh: "睡觉"},
        pain: {en: "Pain or discomfort", zh: "身体不适"},
        thanks: {en: "Thanks", zh: "感谢"},
        goodbye: {en: "Goodbye", zh: "道别"},
        smalltalk: {en: "Small talk", zh: "闲聊"},
    };

    // ↓ 意图来源 → i18n 键。
    function sourceKey(source) {
        // ↓ 朴素贝叶斯。
        if (source === "naive_bayes") return "ec.sourceNaive";
        // ↓ 模糊匹配。
        if (source === "fuzzy_match") return "ec.sourceFuzzy";
        // ↓ 紧急规则（包括聊天与规则触发）。
        if (source === "emergency_rule" || source === "chat" || source === "rule") return "ec.sourceEmergency";
        // ↓ 手动求助。
        if (source === "manual") return "ec.sourceManual";
        // ↓ 关键词兜底。
        return "ec.sourceKeyword";
    }

    // ↓ 百分比格式化：0.9778 → 97.8%。
    function pct(value) {
        // ↓ 转数字并防御 NaN。
        const num = Number(value);
        // ↓ 非法返回占位。
        if (isNaN(num)) return "—";
        // ↓ 保留一位小数。
        return (num * 100).toFixed(1) + "%";
    }

    // ↓ 读取主题变量，供 ECharts 在深浅主题下使用正确文字颜色。
    function themeColor(name, fallback) {
        // ↓ 读取计算后的 CSS 变量。
        const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        // ↓ 空值回退。
        return value || fallback;
    }

    /* ------------------------------------------------------------------
       三、陪聊视图（Companion）
       ------------------------------------------------------------------ */
    const CompanionView = {
        // ↓ 组件名，便于 Vue 调试工具识别。
        name: "ElderCareCompanion",
        // ↓ 模板：使用平台卡片与自定义适老化类名。
        template: `
      <div class="page ec-page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ec.companionTitle') }}</h1>
            <p class="page-sub">{{ t('ec.companionSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="refresh" :disabled="loading">
              <Icon name="refresh" :size="16" /> {{ t('ec.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 常驻安全横条：安全状态 + 紧急求助按钮 -->
        <div class="ec-safety-strip" :class="safetyClass">
          <div class="ec-safety-main">
            <span class="ec-safety-icon"><Icon name="shield" :size="28" /></span>
            <div>
              <div class="ec-safety-title">{{ safetyTitle }}</div>
              <div class="ec-safety-sub">{{ safetySub }}</div>
            </div>
          </div>
          <button class="ec-sos-btn" @click="openSos" :aria-label="t('ec.emergencyButton')">
            <Icon name="alert" :size="26" /> {{ t('ec.emergencyButton') }}
          </button>
        </div>

        <div class="ec-grid">
          <!-- ↓ 左栏：大字号聊天与快捷指令 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ec.chatTitle') }}</div>
              <div class="row" style="gap:8px;">
                <span class="badge badge-accent" v-if="last">{{ intentLabel(last.intent) }}</span>
                <button class="btn btn-sm btn-ghost" @click="newChat" :disabled="sending">
                  <Icon name="message" :size="14" /> {{ t('ec.newChat') }}
                </button>
              </div>
            </div>
            <div class="card-body ec-chat-body">
              <!-- ↓ 初次加载时显示加载状态 -->
              <div v-if="loading" class="empty" style="padding:36px 20px;">
                <div class="empty-icon"><Icon name="clock" :size="26" /></div>
                <div class="empty-title">{{ t('ec.loading') }}</div>
                <div class="empty-text">{{ t('ec.loadingChat') }}</div>
              </div>
              <!-- ↓ 加载失败时给出重试按钮 -->
              <div v-else-if="error" class="empty" style="padding:36px 20px;">
                <div class="empty-icon"><Icon name="alert" :size="26" /></div>
                <div class="empty-title">{{ t('ec.errorTitle') }}</div>
                <div class="empty-text">{{ error }}</div>
                <button class="btn btn-primary mt-8" @click="refresh">{{ t('ec.retry') }}</button>
              </div>
              <!-- ↓ 正常状态：消息列表 -->
              <div v-else class="ec-chat" ref="chat">
                <div v-for="(m, i) in messages" :key="i" class="ec-bubble" :class="m.role === 'user' ? 'user' : 'bot'">
                  {{ m.content }}
                  <div class="ec-bubble-meta" v-if="m.role === 'assistant' && m.intent">
                    {{ intentLabel(m.intent) }} · {{ Math.round((m.confidence || 0) * 100) }}%
                  </div>
                </div>
                <!-- ↓ 等待助手回复时的思考气泡 -->
                <div v-if="sending" class="ec-bubble bot">
                  <span class="btn-spinner"></span> {{ t('ec.thinking') }}
                </div>
              </div>

              <!-- ↓ 快捷指令：大按钮，直接发送常见问题 -->
              <div>
                <div class="label" style="margin-bottom:8px;">{{ t('ec.quickCommands') }}</div>
                <div class="ec-quick">
                  <button v-for="q in quick" :key="q.key" class="btn btn-ghost" :disabled="sending" @click="sendQuick(q)">
                    {{ locale === 'zh' ? q.text_zh : q.text_en }}
                  </button>
                </div>
              </div>

              <!-- ↓ 心情问候：三个大按钮，对应每日心情检查 -->
              <div>
                <div class="label" style="margin-bottom:8px;">{{ t('ec.moodCheck') }}</div>
                <div class="ec-mood-row">
                  <button class="btn btn-primary" :disabled="sending" @click="moodCheck('good')">
                    <Icon name="spark" :size="16" /> {{ t('ec.moodGood') }}
                  </button>
                  <button class="btn btn-ghost" :disabled="sending" @click="moodCheck('neutral')">
                    <Icon name="dot" :size="16" /> {{ t('ec.moodNeutral') }}
                  </button>
                  <button class="btn btn-ghost" :disabled="sending" @click="moodCheck('bad')">
                    <Icon name="alert" :size="16" /> {{ t('ec.moodBad') }}
                  </button>
                </div>
              </div>

              <!-- ↓ 输入区：Ctrl+Enter 发送，发送按钮有加载状态 -->
              <div class="ec-composer">
                <textarea class="textarea" v-model="input" rows="2" :placeholder="t('ec.typeMessage')" :disabled="sending" @keydown.ctrl.enter="send"></textarea>
                <button class="btn btn-primary" :disabled="sending || !input.trim()" @click="send" :aria-label="t('ec.send')">
                  <span v-if="sending" class="btn-spinner"></span>
                  <Icon v-else name="send" :size="20" />
                </button>
              </div>
              <div class="hint">{{ t('ec.chatHint') }}</div>
            </div>
          </section>

          <!-- ↓ 右栏：今日快照、安全联系人、意图解释 -->
          <div class="stack">
            <!-- ↓ 每日总结快照 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.todaySnapshot') }}</div>
                <span class="badge badge-accent" v-if="summary">{{ greetingText }}</span>
              </div>
              <div class="card-body">
                <div v-if="!summary && !error" class="muted small">{{ t('ec.loading') }}</div>
                <div v-else-if="error && !stats" class="empty" style="padding:16px;">
                  <div class="empty-text">{{ error }}</div>
                  <button class="btn btn-sm btn-primary mt-8" @click="refresh">{{ t('ec.retry') }}</button>
                </div>
                <template v-else>
                  <div class="ec-stat-grid">
                    <div class="ec-stat">
                      <div class="ec-stat-value">{{ remindersDone }}/{{ remindersTotal }}</div>
                      <div class="ec-stat-label">{{ t('ec.remindersDone') }}</div>
                    </div>
                    <div class="ec-stat">
                      <div class="ec-stat-value">{{ remindersDue }}</div>
                      <div class="ec-stat-label">{{ t('ec.dueNow') }}</div>
                    </div>
                    <div class="ec-stat">
                      <div class="ec-stat-value">{{ chatsToday }}</div>
                      <div class="ec-stat-label">{{ t('ec.chatsToday') }}</div>
                    </div>
                    <div class="ec-stat">
                      <div class="ec-stat-value">{{ contactsCount }}</div>
                      <div class="ec-stat-label">{{ t('ec.contactsLabel') }}</div>
                    </div>
                  </div>
                  <!-- ↓ 依从性进度条 -->
                  <div class="row between mt-16" style="margin-bottom:6px;">
                    <span class="small muted">{{ t('ec.adherence') }}</span>
                    <span class="mono small">{{ Math.round((adherenceRate || 0) * 100) }}%</span>
                  </div>
                  <div class="bar"><div class="bar-fill" :style="{ width: Math.round((adherenceRate || 0) * 100) + '%', background: 'var(--success)' }"></div></div>
                  <!-- ↓ 每日小贴士 -->
                  <div class="mt-16" v-if="summary">
                    <div class="label">{{ t('ec.dailyTip') }}</div>
                    <p class="muted small" style="margin:6px 0 0;">{{ summary.tip ? summary.tip[locale] : '' }}</p>
                  </div>
                  <!-- ↓ 下一个提醒 -->
                  <div class="mt-16">
                    <div class="label">{{ t('ec.nextReminder') }}</div>
                    <div v-if="summary && summary.next_reminder" class="row between" style="margin-top:6px;">
                      <span class="strong">{{ summary.next_reminder.title }}</span>
                      <span class="badge badge-accent">{{ summary.next_reminder.time_hhmm }}</span>
                    </div>
                    <div v-else class="muted small" style="margin-top:6px;">{{ t('ec.noneUpcoming') }}</div>
                  </div>
                  <button class="btn btn-ghost btn-block mt-16" @click="goReminders">
                    <Icon name="clock" :size="16" /> {{ t('ec.openReminders') }}
                  </button>
                </template>
              </div>
            </section>

            <!-- ↓ 安全面板：联系人电话与页面入口 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.contactsTitle') }}</div>
                <span class="badge" v-if="settingsAutoSos">{{ t('ec.autoSosOn') }}</span>
              </div>
              <div class="card-body">
                <p class="muted small" style="margin-top:0;">{{ t('ec.contactsSub') }}</p>
                <div v-if="contacts.length === 0" class="empty" style="padding:18px;">
                  <div class="empty-text">{{ t('ec.noContacts') }}</div>
                </div>
                <div v-for="c in topContacts" :key="c.key" class="ec-contact-card">
                  <div style="min-width:0;">
                    <div class="ec-contact-name">{{ contactName(c) }}</div>
                    <div class="ec-contact-meta">{{ contactRelation(c) }} · {{ c.phone }}</div>
                  </div>
                  <a class="btn btn-ghost ec-call-btn" :href="'tel:' + c.phone">
                    <Icon name="message" :size="16" /> {{ t('ec.call') }}
                  </a>
                </div>
                <button class="btn btn-ghost btn-block mt-16" @click="goSafety">
                  <Icon name="shield" :size="16" /> {{ t('ec.viewSafety') }}
                </button>
              </div>
            </section>

            <!-- ↓ 意图解释：让老人与家属都能看到“机器人听成了什么” -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.intentTitle') }}</div>
                <span class="badge" v-if="last && last.emergency" style="background:var(--danger);color:#fff;">{{ t('ec.emergencyDetected') }}</span>
              </div>
              <div class="card-body">
                <div v-if="!last" class="muted small">{{ t('ec.noIntentText') }}</div>
                <template v-else>
                  <div class="row between">
                    <span class="badge badge-accent">{{ intentLabel(last.intent) }}</span>
                    <span class="mono small">{{ Math.round((last.confidence || 0) * 100) }}%</span>
                  </div>
                  <div class="ec-confidence mt-8">
                    <div class="ec-confidence-fill" :class="{ low: (last.confidence || 0) < 0.5 }" :style="{ width: Math.round((last.confidence || 0) * 100) + '%' }"></div>
                  </div>
                  <div class="faint small mt-8">{{ t('ec.source') }}：{{ t(sourceKey(last.source)) }}</div>
                  <div class="label mt-16">{{ t('ec.fuzzyTitle') }}</div>
                  <div v-if="!last.fuzzy || last.fuzzy.length === 0" class="muted small">{{ t('ec.fuzzyEmpty') }}</div>
                  <div v-else>
                    <div v-for="(f, i) in last.fuzzy" :key="i" class="ec-fuzzy-row">
                      <span>{{ f.phrase }}</span>
                      <span class="badge">{{ Math.round((f.similarity || 0) * 100) }}%</span>
                    </div>
                  </div>
                </template>
              </div>
            </section>
          </div>
        </div>

        <!-- ↓ SOS 确认弹窗：先选联系人、填原因，再按红色按钮确认 -->
        <div v-if="sosModal" class="modal-mask" @click.self="closeSos">
          <div class="modal" role="dialog" aria-modal="true" aria-labelledby="ec-sos-title">
            <div class="modal-head">
              <div class="modal-title" id="ec-sos-title">{{ t('ec.sosConfirmTitle') }}</div>
              <button class="icon-btn" @click="closeSos" :aria-label="t('ec.cancel')"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="ec-sos-warning">{{ t('ec.sosConfirmText') }}</div>
              <div class="field mt-16">
                <label class="label">{{ t('ec.sosReason') }}</label>
                <textarea class="textarea" v-model="sosReason" rows="3" :placeholder="t('ec.sosReasonPlaceholder')"></textarea>
              </div>
              <div class="field">
                <label class="label">{{ t('ec.sosContactLabel') }}</label>
                <label v-for="c in contacts" :key="c.key" class="ec-contact-option" :class="{ active: sosContact === c.key }">
                  <input type="radio" name="ec-sos-contact" :value="c.key" v-model="sosContact">
                  <div>
                    <div class="ec-contact-name">{{ contactName(c) }}</div>
                    <div class="ec-contact-meta">{{ contactRelation(c) }} · {{ c.phone }}</div>
                  </div>
                </label>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeSos" :disabled="sosLoading">{{ t('ec.cancel') }}</button>
              <button class="btn btn-danger" @click="triggerSos" :disabled="sosLoading">
                <span v-if="sosLoading" class="btn-spinner"></span>
                <Icon v-else name="alert" :size="16" /> {{ t('ec.sosSend') }}
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,
                loading: true,
                error: "",
                sending: false,
                messages: [],
                sessionId: null,
                input: "",
                quick: [],
                contacts: [],
                last: null,
                summary: null,
                stats: null,
                sosModal: false,
                sosReason: "",
                sosContact: "",
                sosLoading: false,
                highContrast: readContrast(),
                latestSos: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 安全状态：危险 > 警告 > 正常。
            safetyStatus() {
                // ↓ 有未处理 SOS。
                if (this.stats && this.stats.sos_open > 0) return "danger";
                // ↓ 有漏服提醒。
                if (this.stats && this.stats.reminders_missed > 0) return "warning";
                // ↓ 正常。
                return "ok";
            },
            // ↓ 安全横条样式类。
            safetyClass() {
                return "is-" + this.safetyStatus;
            },
            // ↓ 安全标题。
            safetyTitle() {
                // ↓ 危险。
                if (this.safetyStatus === "danger") return this.t("ec.safetyDanger");
                // ↓ 警告。
                if (this.safetyStatus === "warning") return this.t("ec.safetyWarning");
                // ↓ 正常。
                return this.t("ec.safetyOk");
            },
            // ↓ 安全副标题。
            safetySub() {
                // ↓ 危险：提示有未处理求助。
                if (this.safetyStatus === "danger") return this.t("ec.safetyDangerText");
                // ↓ 警告：提示有漏服。
                if (this.safetyStatus === "warning") return this.t("ec.safetyWarningText");
                // ↓ 正常：提示已连接联系人。
                return this.t("ec.safetyOkText");
            },
            // ↓ 今日提醒完成数。
            remindersDone() {
                return this.stats ? this.stats.reminders_done || 0 : 0;
            },
            // ↓ 今日提醒总数。
            remindersTotal() {
                return this.stats ? this.stats.reminders_total || 0 : 0;
            },
            // ↓ 到期提醒数。
            remindersDue() {
                return this.stats ? this.stats.reminders_due || 0 : 0;
            },
            // ↓ 今日聊天数。
            chatsToday() {
                return this.stats ? this.stats.chats_today || 0 : 0;
            },
            // ↓ 联系人数量。
            contactsCount() {
                return this.contacts.length || (this.stats ? this.stats.contacts || 0 : 0);
            },
            // ↓ 依从率。
            adherenceRate() {
                return this.stats && this.stats.adherence ? this.stats.adherence.rate : 0;
            },
            // ↓ 是否开启聊天自动求助。
            settingsAutoSos() {
                return this.stats && this.stats.settings ? !!this.stats.settings.auto_sos : false;
            },
            // ↓ 只展示前三位联系人，保持右栏紧凑。
            topContacts() {
                return this.contacts.slice(0, 3);
            },
            // ↓ 时段问候文案。
            greetingText() {
                // ↓ 没有总结时返回空串。
                if (!this.summary) return "";
                // ↓ 按后端给的 key 取翻译。
                return this.t("ec.greeting" + String(this.summary.greeting || "morning").charAt(0).toUpperCase() + String(this.summary.greeting || "morning").slice(1));
            },
        },
        // ↓ 挂载：加载数据与历史消息。
        mounted() {
            // ↓ 应用保存的高对比度偏好。
            applyContrast(this.highContrast);
            // ↓ 拉取全部数据。
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            // ↓ 通用双语取值。
            loc(value) {
                return loc(value, this.locale);
            },
            // ↓ 意图标签。
            intentLabel(intentId) {
                // ↓ 没有 id 时返回未知。
                if (!intentId) return this.t("ec.unknown");
                // ↓ 静态标签表按语言取。
                const known = INTENT_LABELS[intentId];
                // ↓ 有已知标签则返回。
                if (known) return this.locale === "zh" ? known.zh : known.en;
                // ↓ 兜底显示 id。
                return intentId;
            },
            // ↓ 联系人姓名。
            contactName(contact) {
                return this.locale === "zh" ? contact.name_zh : contact.name_en;
            },
            // ↓ 联系人关系。
            contactRelation(contact) {
                return this.locale === "zh" ? contact.relation_zh : contact.relation_en;
            },
            // ↓ 来源标签。
            sourceKey(key) {
                return sourceKey(key);
            },
            // ↓ 加载统计、总结、快捷指令、联系人。
            async loadAll() {
                // ↓ 标记加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 并行请求，缩短首屏等待。
                try {
                    // ↓ 同时发起四个请求。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/ec/stats"),
                        window.AIP.api.get("/api/domain/ec/summary/daily"),
                        window.AIP.api.get("/api/domain/ec/chat/quick"),
                        window.AIP.api.get("/api/domain/ec/contacts"),
                    ]);
                    // ↓ 保存统计。
                    this.stats = results[0];
                    // ↓ 保存每日总结。
                    this.summary = results[1];
                    // ↓ 保存快捷指令。
                    this.quick = results[2].items || [];
                    // ↓ 保存联系人。
                    this.contacts = results[3].items || [];
                    // ↓ 默认 SOS 联系人。
                    this.ensureSosContact();
                    // ↓ 读取最近会话。
                    await this.loadLatestSession();
                } catch (err) {
                    // ↓ 记录错误，页面显示重试按钮。
                    this.error = err.message;
                    // ↓ 同时弹提示，保证用户知道失败。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                    // ↓ 滚动到聊天底部。
                    this.$nextTick(this.scrollChat);
                }
            },
            // ↓ 轻量刷新：只更新统计与总结，不打断聊天。
            async refreshLight() {
                // ↓ try 包裹，失败不影响聊天。
                try {
                    // ↓ 并行请求。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/ec/stats"),
                        window.AIP.api.get("/api/domain/ec/summary/daily"),
                    ]);
                    // ↓ 更新。
                    this.stats = results[0];
                    // ↓ 更新。
                    this.summary = results[1];
                } catch (err) {
                    // ↓ 静默失败，避免刷屏。
                }
            },
            // ↓ 加载最近一次会话的消息，保证聊天连续。
            async loadLatestSession() {
                // ↓ 请求会话列表。
                const sessions = await window.AIP.api.get("/api/domain/ec/chat/sessions");
                // ↓ 没有历史会话则显示欢迎语。
                if (!sessions.items || sessions.items.length === 0) {
                    this.showWelcome();
                    return;
                }
                // ↓ 取最近一个。
                const latest = sessions.items[0];
                // ↓ 请求详情。
                const detail = await window.AIP.api.get("/api/domain/ec/chat/sessions/" + latest.id);
                // ↓ 保存会话 id，后续消息接续。
                this.sessionId = latest.id;
                // ↓ 只保留角色与内容，界面不需要内部字段。
                this.messages = (detail.messages || []).map(function (m) {
                    return {role: m.role, content: m.content, intent: m.intent, confidence: m.confidence};
                });
                // ↓ 空会话也显示欢迎语。
                if (this.messages.length === 0) this.showWelcome();
            },
            // ↓ 显示欢迎气泡：不写入数据库，只是界面提示。
            showWelcome() {
                this.messages = [{role: "assistant", content: this.t("ec.welcome")}];
            },
            // ↓ 新建聊天：断开旧会话，清空消息。
            newChat() {
                // ↓ 会话 id 置空，下一条消息会创建新会话。
                this.sessionId = null;
                // ↓ 清空最近结果。
                this.last = null;
                // ↓ 显示欢迎语。
                this.showWelcome();
                // ↓ 提示。
                window.AIP.toast(this.t("ec.newChatDone"), "info");
            },
            // ↓ 滚动到聊天底部。
            scrollChat() {
                // ↓ 取容器。
                const box = this.$refs.chat;
                // ↓ 存在则滚到底。
                if (box) box.scrollTop = box.scrollHeight;
            },
            // ↓ 发送输入框内容。
            send() {
                // ↓ 交给统一发送方法。
                this.sendRaw(this.input, "");
                // ↓ 清空输入框。
                this.input = "";
            },
            // ↓ 发送快捷指令。
            sendQuick(item) {
                // ↓ 按语言取文本。
                const text = this.locale === "zh" ? item.text_zh : item.text_en;
                // ↓ 心情类快捷指令附带显式心情。
                const mood = item.key === "mood_good" ? "good" : (item.key === "mood_bad" ? "bad" : "");
                // ↓ 发送。
                this.sendRaw(text, mood);
            },
            // ↓ 心情按钮。
            moodCheck(mood) {
                // ↓ 根据心情取要发送的句子。
                const text = mood === "good" ? this.t("ec.moodMessageGood") : (mood === "bad" ? this.t("ec.moodMessageBad") : this.t("ec.moodMessageNeutral"));
                // ↓ 发送。
                this.sendRaw(text, mood);
            },
            // ↓ 统一发送方法。
            async sendRaw(text, mood) {
                // ↓ 去掉首尾空白。
                const value = String(text || "").trim();
                // ↓ 空文本或正在发送则忽略。
                if (!value || this.sending) return;
                // ↓ 标记发送中。
                this.sending = true;
                // ↓ 先本地追加用户消息，界面立即反馈。
                this.messages.push({role: "user", content: value});
                // ↓ 滚动到底部。
                this.$nextTick(this.scrollChat);
                // ↓ 请求。
                try {
                    // ↓ 发送到后端。
                    const data = await window.AIP.api.post("/api/domain/ec/chat", {
                        message: value,
                        session_id: this.sessionId,
                        locale: this.locale,
                        mood: mood || "",
                    });
                    // ↓ 保存会话 id。
                    this.sessionId = data.session_id;
                    // ↓ 追加助手回复与解释信息。
                    this.messages.push({
                        role: "assistant",
                        content: data.reply,
                        intent: data.intent,
                        confidence: data.confidence,
                    });
                    // ↓ 保存最近一次识别结果。
                    this.last = data;
                    // ↓ 如果自动创建了 SOS，刷新安全数据并提示。
                    if (data.sos) {
                        // ↓ 提示。
                        window.AIP.toast(this.t("ec.sosAutoSent"), "info");
                        // ↓ 刷新。
                        await this.refreshLight();
                    } else {
                        // ↓ 普通聊天只做轻量刷新。
                        await this.refreshLight();
                    }
                } catch (err) {
                    // ↓ 追加错误气泡。
                    this.messages.push({role: "assistant", content: this.t("ec.chatError")});
                    // ↓ 弹错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束发送。
                    this.sending = false;
                    // ↓ 滚动到底部。
                    this.$nextTick(this.scrollChat);
                }
            },
            // ↓ 刷新全部数据。
            refresh() {
                this.loadAll();
            },
            // ↓ 打开 SOS 弹窗。
            openSos() {
                // ↓ 确保有默认联系人。
                this.ensureSosContact();
                // ↓ 清空原因。
                this.sosReason = "";
                // ↓ 打开。
                this.sosModal = true;
            },
            // ↓ 关闭 SOS 弹窗。
            closeSos() {
                // ↓ 加载中不允许关闭，避免请求状态丢失。
                if (this.sosLoading) return;
                // ↓ 关闭。
                this.sosModal = false;
            },
            // ↓ 选择默认联系人：优先安全设置里的默认联系人，其次第一个。
            ensureSosContact() {
                // ↓ 已经选过则保留。
                if (this.sosContact) return;
                // ↓ 找 is_fallback 的联系人。
                const fallback = this.contacts.find(function (c) {
                    return c.is_fallback;
                });
                // ↓ 优先默认，否则第一个。
                this.sosContact = fallback ? fallback.key : (this.contacts[0] ? this.contacts[0].key : "");
            },
            // ↓ 真正触发 SOS。
            async triggerSos() {
                // ↓ 防重复。
                if (this.sosLoading) return;
                // ↓ 标记加载。
                this.sosLoading = true;
                // ↓ 请求。
                try {
                    // ↓ 发送求助。
                    const data = await window.AIP.api.post("/api/domain/ec/sos", {
                        reason: this.sosReason,
                        contact_key: this.sosContact,
                        source: "manual",
                    });
                    // ↓ 关闭弹窗。
                    this.sosModal = false;
                    // ↓ 提示成功。
                    window.AIP.toast(this.t("ec.sosSent"), "success");
                    // ↓ 保存最近一次事件，方便安全面板展示。
                    this.latestSos = data.event;
                    // ↓ 刷新统计与总结。
                    await this.refreshLight();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sosLoading = false;
                }
            },
            // ↓ 跳转到提醒页。
            goReminders() {
                window.AIP.go("reminders");
            },
            // ↓ 跳转到家庭与安全页。
            goSafety() {
                window.AIP.go("safety");
            },
        },
    };

    /* ------------------------------------------------------------------
       四、提醒视图（Reminders）
       ------------------------------------------------------------------ */
    const RemindersView = {
        // ↓ 组件名。
        name: "ElderCareReminders",
        // ↓ 模板：今日列表 + Q-Learning 策略 + 新增/编辑弹窗。
        template: `
      <div class="page ec-page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ec.remindersTitle') }}</h1>
            <p class="page-sub">{{ t('ec.remindersSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll" :disabled="loading">
              <Icon name="refresh" :size="16" /> {{ t('ec.refresh') }}
            </button>
            <button class="btn btn-primary" @click="openAdd()">
              <Icon name="plus" :size="16" /> {{ t('ec.addReminder') }}
            </button>
          </div>
        </div>

        <!-- ↓ 到期提醒横幅：有到期或漏服时出现 -->
        <div v-if="summary && (summary.due > 0 || summary.missed > 0)" class="ec-safety-strip" :class="summary.missed > 0 ? 'is-danger' : 'is-warning'">
          <div class="ec-safety-main">
            <span class="ec-safety-icon"><Icon name="clock" :size="26" /></span>
            <div>
              <div class="ec-safety-title">{{ summary.missed > 0 ? t('ec.overdueAlert') : t('ec.dueAlert') }}</div>
              <div class="ec-safety-sub">{{ summary.missed }} {{ t('ec.summaryMissed') }} · {{ summary.due }} {{ t('ec.summaryDue') }}</div>
            </div>
          </div>
          <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="16" /> {{ t('ec.refresh') }}</button>
        </div>

        <!-- ↓ 摘要指标 -->
        <div class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('ec.summaryTotal') }}</div>
            <div class="stat-value">{{ summary ? summary.total : '—' }}</div>
            <div class="stat-foot">{{ today }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ec.summaryDone') }}</div>
            <div class="stat-value">{{ summary ? summary.done : '—' }}</div>
            <div class="stat-foot">{{ t('ec.summaryDoneHint') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ec.summaryDue') }}</div>
            <div class="stat-value">{{ summary ? summary.due : '—' }}</div>
            <div class="stat-foot">{{ t('ec.summaryDueHint') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ec.summaryMissed') }}</div>
            <div class="stat-value">{{ summary ? summary.missed : '—' }}</div>
            <div class="stat-foot">{{ t('ec.summaryMissedHint') }}</div>
          </div>
        </div>

        <!-- ↓ Q-Learning 策略建议 -->
        <section class="card mt-16" v-if="policy">
          <div class="card-head">
            <div class="card-title">{{ t('ec.policyTitle') }}</div>
            <span class="badge badge-accent">{{ t('ec.policyBadge') }}</span>
          </div>
          <div class="card-body">
            <div class="ec-policy">
              <div style="min-width:0;">
                <div class="label">{{ t('ec.policyState') }}</div>
                <div class="strong">{{ loc(policy.state_label) }}</div>
                <p class="muted small" style="margin:8px 0 0;">{{ loc(policy.rationale) }}</p>
                <div class="row mt-8" style="flex-wrap:wrap;">
                  <button class="btn btn-primary btn-sm" @click="applyPolicy">
                    <Icon name="clock" :size="14" /> {{ t('ec.applySuggestion') }}
                  </button>
                  <button class="btn btn-ghost btn-sm" @click="feedback(true)" :disabled="feedbackBusy">
                    <Icon name="check" :size="14" /> {{ t('ec.helpful') }}
                  </button>
                  <button class="btn btn-ghost btn-sm" @click="feedback(false)" :disabled="feedbackBusy">
                    <Icon name="x" :size="14" /> {{ t('ec.notHelpful') }}
                  </button>
                </div>
              </div>
              <div class="ec-policy-best">
                <div class="stat-label">{{ t('ec.bestAction') }}</div>
                <div class="ec-policy-time">{{ policy.slot }}</div>
                <span class="badge badge-accent">{{ loc(policy.label) }}</span>
              </div>
            </div>
            <!-- ↓ Q 值对比：让家属看到每个动作学到的价值 -->
            <div class="ec-policy-q">
              <div v-for="(a, i) in policy.actions" :key="i" class="ec-policy-q-row">
                <span>{{ loc(a) }}</span>
                <div class="ec-q-track"><div class="ec-q-fill" :class="{ best: i === policy.best_action }" :style="{ width: qPercent(i) + '%' }"></div></div>
                <span class="mono" style="text-align:right;">{{ policy.q_values[i] }}</span>
              </div>
            </div>
            <div class="hint mt-8">{{ t('ec.policyHint') }}</div>
          </div>
        </section>

        <!-- ↓ 今日提醒列表 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('ec.todayList') }}</div>
            <span class="badge" v-if="today">{{ today }}</span>
          </div>
          <div class="card-body">
            <div v-if="loading" class="empty" style="padding:32px;">
              <div class="empty-icon"><Icon name="clock" :size="26" /></div>
              <div class="empty-title">{{ t('ec.loading') }}</div>
              <div class="empty-text">{{ t('ec.loadingReminders') }}</div>
            </div>
            <div v-else-if="error" class="empty" style="padding:32px;">
              <div class="empty-icon"><Icon name="alert" :size="26" /></div>
              <div class="empty-title">{{ t('ec.errorTitle') }}</div>
              <div class="empty-text">{{ error }}</div>
              <button class="btn btn-primary mt-8" @click="loadAll">{{ t('ec.retry') }}</button>
            </div>
            <div v-else-if="items.length === 0" class="empty" style="padding:32px;">
              <div class="empty-icon"><Icon name="bell" :size="26" /></div>
              <div class="empty-title">{{ t('ec.emptyReminders') }}</div>
              <div class="empty-text">{{ t('ec.emptyRemindersText') }}</div>
              <button class="btn btn-primary mt-8" @click="openAdd()"><Icon name="plus" :size="16" /> {{ t('ec.addFirst') }}</button>
            </div>
            <div v-else>
              <div v-for="item in items" :key="item.id" class="ec-reminder-row" :class="'is-' + item.status">
                <div class="ec-reminder-time">{{ item.time_hhmm }}</div>
                <div style="min-width:0;">
                  <div class="ec-reminder-title">{{ item.title }}</div>
                  <div class="ec-reminder-meta">
                    <span class="badge" :class="item.kind === 'medication' ? 'badge-accent' : 'badge-info'">{{ loc(item.kind_label) }}</span>
                    <span>{{ loc(item.channel_label) }}</span>
                    <span v-if="item.dosage">{{ item.dosage }}</span>
                    <span class="faint">{{ repeatLabel(item.repeat_days) }}</span>
                  </div>
                  <div v-if="item.notes" class="small muted" style="margin-top:4px;">{{ item.notes }}</div>
                </div>
                <div class="ec-reminder-side">
                  <span class="badge" :class="statusBadge(item.status)">{{ statusLabel(item.status) }}</span>
                  <div class="row">
                    <button class="btn btn-sm btn-primary" :disabled="item.status === 'done' || ackingId === item.id" @click="ack(item)">
                      <span v-if="ackingId === item.id" class="btn-spinner"></span>
                      <Icon v-else name="check" :size="14" /> {{ item.status === 'done' ? t('ec.done') : t('ec.markDone') }}
                    </button>
                    <button class="btn btn-sm btn-ghost" @click="openEdit(item)">
                      <Icon name="edit" :size="14" /> {{ t('ec.edit') }}
                    </button>
                    <button class="btn btn-sm btn-danger" @click="remove(item)">
                      <Icon name="trash" :size="14" /> {{ t('ec.delete') }}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 新增/编辑弹窗 -->
        <div v-if="modalOpen" class="modal-mask" @click.self="closeModal">
          <div class="modal" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ editingId ? t('ec.editReminder') : t('ec.addReminder') }}</div>
              <button class="icon-btn" @click="closeModal" :aria-label="t('ec.cancel')"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="ec-form-grid">
                <div class="field full">
                  <label class="label">{{ t('ec.titleLabel') }}</label>
                  <input class="input" v-model.trim="form.title" maxlength="120" :placeholder="t('ec.titlePlaceholder')">
                </div>
                <div class="field">
                  <label class="label">{{ t('ec.kind') }}</label>
                  <select class="select" v-model="form.kind">
                    <option value="medication">{{ t('ec.medication') }}</option>
                    <option value="appointment">{{ t('ec.appointment') }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('ec.time') }}</label>
                  <input class="input" type="time" v-model="form.time_hhmm">
                  <div class="hint">{{ t('ec.timeHint') }}</div>
                </div>
                <div class="field">
                  <label class="label">{{ t('ec.channel') }}</label>
                  <select class="select" v-model="form.channel">
                    <option value="voice">{{ t('ec.voice') }}</option>
                    <option value="call">{{ t('ec.callChannel') }}</option>
                    <option value="screen">{{ t('ec.screen') }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('ec.repeat') }}</label>
                  <select class="select" v-model="form.repeat_days">
                    <option value="daily">{{ t('ec.daily') }}</option>
                    <option value="weekly">{{ t('ec.weekly') }}</option>
                  </select>
                </div>
                <div class="field full">
                  <label class="label">{{ t('ec.dosage') }}</label>
                  <input class="input" v-model.trim="form.dosage" maxlength="200" :placeholder="t('ec.dosagePlaceholder')">
                </div>
                <div class="field full">
                  <label class="label">{{ t('ec.notes') }}</label>
                  <textarea class="textarea" v-model.trim="form.notes" rows="3" maxlength="500" :placeholder="t('ec.notesPlaceholder')"></textarea>
                </div>
              </div>
              <div v-if="formError" class="error-text mt-8">{{ formError }}</div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeModal" :disabled="saving">{{ t('ec.cancel') }}</button>
              <button class="btn btn-primary" @click="save" :disabled="saving">
                <span v-if="saving" class="btn-spinner"></span>
                <Icon v-else name="check" :size="16" /> {{ t('ec.save') }}
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],
                summary: null,
                today: "",
                policy: null,
                loading: true,
                error: "",
                modalOpen: false,
                editingId: 0,
                saving: false,
                ackingId: 0,
                feedbackBusy: false,
                formError: "",
                form: {
                    title: "",
                    kind: "medication",
                    time_hhmm: "08:00",
                    channel: "voice",
                    dosage: "",
                    notes: "",
                    repeat_days: "daily"
                },
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载列表与策略。
        mounted() {
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            // ↓ 空表单。
            emptyForm() {
                return {
                    title: "",
                    kind: "medication",
                    time_hhmm: "08:00",
                    channel: "voice",
                    dosage: "",
                    notes: "",
                    repeat_days: "daily"
                };
            },
            // ↓ 双语取值。
            loc(value) {
                return loc(value, this.locale);
            },
            // ↓ 状态徽标类。
            statusBadge(status) {
                return statusBadge(status);
            },
            // ↓ 状态文案。
            statusLabel(status) {
                return this.t(statusKey(status));
            },
            // ↓ 重复规则文案。
            repeatLabel(value) {
                return value === "weekly" ? this.t("ec.weekly") : this.t("ec.daily");
            },
            // ↓ Q 值百分比：把最小-最大映射到 0-100，条形更容易比较。
            qPercent(index) {
                // ↓ 没有策略时返回 0。
                if (!this.policy || !this.policy.q_values) return 0;
                // ↓ 全部 Q 值。
                const values = this.policy.q_values;
                // ↓ 最小与最大。
                const min = Math.min.apply(null, values);
                // ↓ 最大。
                const max = Math.max.apply(null, values);
                // ↓ 全相等时给 50%，避免除零。
                if (max === min) return 50;
                // ↓ 线性映射。
                return Math.round(((values[index] - min) / (max - min)) * 100);
            },
            // ↓ 加载列表与策略。
            async loadAll() {
                // ↓ 标记加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行请求，减少等待。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/ec/reminders"),
                        window.AIP.api.get("/api/domain/ec/policy/suggestion"),
                    ]);
                    // ↓ 保存提醒。
                    this.items = results[0].items || [];
                    // ↓ 保存摘要。
                    this.summary = results[0].summary || null;
                    // ↓ 保存日期。
                    this.today = results[0].today || "";
                    // ↓ 保存策略。
                    this.policy = results[1].suggestion || null;
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开新增弹窗；可传入建议的时间与渠道。
            openAdd(prefill) {
                // ↓ 编辑 id 置零表示新增。
                this.editingId = 0;
                // ↓ 重置表单。
                this.form = this.emptyForm();
                // ↓ 应用预填建议。
                if (prefill) {
                    // ↓ 时间。
                    this.form.time_hhmm = prefill.slot || this.form.time_hhmm;
                    // ↓ 渠道。
                    this.form.channel = prefill.channel || this.form.channel;
                }
                // ↓ 清空错误。
                this.formError = "";
                // ↓ 打开。
                this.modalOpen = true;
            },
            // ↓ 打开编辑弹窗。
            openEdit(item) {
                // ↓ 记录编辑 id。
                this.editingId = item.id;
                // ↓ 复制字段到表单，避免直接修改列表数据。
                this.form = {
                    title: item.title,
                    kind: item.kind,
                    time_hhmm: item.time_hhmm,
                    channel: item.channel,
                    dosage: item.dosage || "",
                    notes: item.notes || "",
                    repeat_days: item.repeat_days || "daily",
                };
                // ↓ 清空错误。
                this.formError = "";
                // ↓ 打开。
                this.modalOpen = true;
            },
            // ↓ 关闭弹窗。
            closeModal() {
                // ↓ 保存中不允许关闭。
                if (this.saving) return;
                // ↓ 关闭。
                this.modalOpen = false;
            },
            // ↓ 应用 Q 策略建议：把最佳时间与渠道填进新增表单。
            applyPolicy() {
                // ↓ 没有策略直接返回。
                if (!this.policy) return;
                // ↓ 打开新增并预填。
                this.openAdd({slot: this.policy.slot, channel: this.policy.channel});
                // ↓ 提示。
                window.AIP.toast(this.t("ec.policyApplied"), "info");
            },
            // ↓ 保存提醒（新增或更新）。
            async save() {
                // ↓ 前端校验：标题必填。
                if (!this.form.title) {
                    // ↓ 显示错误。
                    this.formError = this.t("ec.titleRequired");
                    // ↓ 结束。
                    return;
                }
                // ↓ 前端校验：时间必填。
                if (!this.form.time_hhmm) {
                    // ↓ 显示错误。
                    this.formError = this.t("ec.timeInvalid");
                    // ↓ 结束。
                    return;
                }
                // ↓ 防重复提交。
                if (this.saving) return;
                // ↓ 标记保存中。
                this.saving = true;
                // ↓ 清空错误。
                this.formError = "";
                // ↓ 请求。
                try {
                    // ↓ 有编辑 id 则 PATCH，否则 POST。
                    if (this.editingId) {
                        // ↓ 更新。
                        await window.AIP.api.patch("/api/domain/ec/reminders/" + this.editingId, this.form);
                    } else {
                        // ↓ 新建。
                        await window.AIP.api.post("/api/domain/ec/reminders", this.form);
                    }
                    // ↓ 关闭弹窗。
                    this.modalOpen = false;
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.saved"), "success");
                    // ↓ 刷新。
                    this.loadAll();
                } catch (err) {
                    // ↓ 显示错误。
                    this.formError = err.message;
                    // ↓ 弹提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            // ↓ 确认完成提醒。
            async ack(item) {
                // ↓ 已完成则忽略。
                if (item.status === "done") return;
                // ↓ 标记正在确认的 id。
                this.ackingId = item.id;
                // ↓ 请求。
                try {
                    // ↓ 调用确认接口。
                    const data = await window.AIP.api.post("/api/domain/ec/reminders/" + item.id + "/ack", {});
                    // ↓ 后端会返回最新策略，直接更新。
                    if (data.suggestion) this.policy = data.suggestion;
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.markedDone"), "success");
                    // ↓ 刷新列表。
                    await this.loadAll();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.ackingId = 0;
                }
            },
            // ↓ 删除提醒。
            async remove(item) {
                // ↓ 二次确认，防止误删。
                const ok = await window.AIP.confirm(this.t("ec.deleteTitle"), this.t("ec.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 请求。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/ec/reminders/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.deleted"), "success");
                    // ↓ 刷新。
                    this.loadAll();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 提交策略反馈（模拟反馈，用于演示 Q-Learning 在线更新）。
            async feedback(helpful) {
                // ↓ 没有策略或正在提交则忽略。
                if (!this.policy || this.feedbackBusy) return;
                // ↓ 标记提交中。
                this.feedbackBusy = true;
                // ↓ 请求。
                try {
                    // ↓ 有用给 +1，没用给 -0.5；下一个状态保持不变，模拟一次单步反馈。
                    const data = await window.AIP.api.post("/api/domain/ec/policy/update", {
                        state: this.policy.state,
                        action: this.policy.best_action,
                        reward: helpful ? 1.0 : -0.5,
                        next_state: this.policy.state,
                        done: false,
                    });
                    // ↓ 更新策略。
                    if (data.suggestion) this.policy = data.suggestion;
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.feedbackSent"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.feedbackBusy = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、家庭与安全视图（Family & Safety）
       ------------------------------------------------------------------ */
    const SafetyView = {
        // ↓ 组件名。
        name: "ElderCareSafety",
        // ↓ 模板：联系人、安全设置、SOS 历史。
        template: `
      <div class="page ec-page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ec.safetyPageTitle') }}</h1>
            <p class="page-sub">{{ t('ec.safetyPageSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll" :disabled="loading">
              <Icon name="refresh" :size="16" /> {{ t('ec.refresh') }}
            </button>
            <button class="ec-sos-btn" @click="triggerSos" :disabled="sosBusy" style="min-height:56px;font-size:1rem;">
              <span v-if="sosBusy" class="btn-spinner"></span>
              <Icon v-else name="alert" :size="20" /> {{ t('ec.triggerSos') }}
            </button>
          </div>
        </div>

        <!-- ↓ 安全状态横条 -->
        <div class="ec-safety-strip" :class="openCount > 0 ? 'is-danger' : 'is-ok'">
          <div class="ec-safety-main">
            <span class="ec-safety-icon"><Icon name="shield" :size="28" /></span>
            <div>
              <div class="ec-safety-title">{{ openCount > 0 ? t('ec.safetyDanger') : t('ec.safetyOk') }}</div>
              <div class="ec-safety-sub">{{ openCount > 0 ? t('ec.safetyDangerText') : t('ec.safetyOkText') }}</div>
            </div>
          </div>
          <span class="badge" :class="openCount > 0 ? 'badge-danger' : 'badge-success'">{{ openCount }} {{ t('ec.openSosCount') }}</span>
        </div>

        <div class="grid grid-2">
          <!-- ↓ 联系人面板 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ec.contactsTitle') }}</div>
              <span class="badge">{{ contacts.length }}</span>
            </div>
            <div class="card-body">
              <p class="muted small" style="margin-top:0;">{{ t('ec.contactsSub') }}</p>
              <div v-if="loading" class="empty" style="padding:24px;">
                <div class="empty-title">{{ t('ec.loading') }}</div>
              </div>
              <div v-else-if="error" class="empty" style="padding:24px;">
                <div class="empty-text">{{ error }}</div>
                <button class="btn btn-sm btn-primary mt-8" @click="loadAll">{{ t('ec.retry') }}</button>
              </div>
              <div v-else-if="contacts.length === 0" class="empty" style="padding:24px;">
                <div class="empty-text">{{ t('ec.noContacts') }}</div>
              </div>
              <div v-else>
                <div v-for="c in contacts" :key="c.key" class="ec-contact-card">
                  <div style="min-width:0;">
                    <div class="ec-contact-name">
                      {{ contactName(c) }}
                      <span class="badge badge-accent" v-if="c.is_fallback" style="margin-left:6px;">{{ t('ec.defaultContact') }}</span>
                    </div>
                    <div class="ec-contact-meta">{{ contactRelation(c) }} · {{ c.phone }}</div>
                    <div class="ec-contact-meta">{{ t('ec.available') }}：{{ c.available }}</div>
                    <div class="ec-contact-meta" v-if="c.note_en || c.note_zh">{{ contactNote(c) }}</div>
                  </div>
                  <a class="btn btn-ghost ec-call-btn" :href="'tel:' + c.phone">
                    <Icon name="message" :size="16" /> {{ t('ec.call') }}
                  </a>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 安全设置面板 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ec.settingsTitle') }}</div>
              <span class="badge badge-info">{{ t('ec.settingsBadge') }}</span>
            </div>
            <div class="card-body">
              <div v-if="loading || !settings" class="empty" style="padding:24px;">
                <div class="empty-title">{{ t('ec.loading') }}</div>
              </div>
              <template v-else>
                <div class="field">
                  <label class="label">{{ t('ec.fallbackContact') }}</label>
                  <select class="select" v-model="settings.fallback_contact">
                    <option v-for="c in contacts" :key="c.key" :value="c.key">{{ contactName(c) }} · {{ c.phone }}</option>
                  </select>
                  <div class="hint">{{ t('ec.fallbackContactHint') }}</div>
                </div>
                <div class="ec-switch-row">
                  <div>
                    <div class="ec-switch-text">{{ t('ec.autoSos') }}</div>
                    <div class="ec-switch-sub">{{ t('ec.autoSosHint') }}</div>
                  </div>
                  <input class="ec-switch" type="checkbox" v-model="settings.auto_sos" :aria-label="t('ec.autoSos')">
                </div>
                <div class="ec-switch-row">
                  <div>
                    <div class="ec-switch-text">{{ t('ec.shareLocation') }}</div>
                    <div class="ec-switch-sub">{{ t('ec.shareLocationHint') }}</div>
                  </div>
                  <input class="ec-switch" type="checkbox" v-model="settings.share_location" :aria-label="t('ec.shareLocation')">
                </div>
                <div class="ec-switch-row">
                  <div>
                    <div class="ec-switch-text">{{ t('ec.highContrast') }}</div>
                    <div class="ec-switch-sub">{{ t('ec.highContrastHint') }}</div>
                  </div>
                  <input class="ec-switch" type="checkbox" v-model="highContrast" @change="toggleContrast" :aria-label="t('ec.highContrast')">
                </div>
                <div class="ec-form-grid mt-16">
                  <div class="field">
                    <label class="label">{{ t('ec.quietStart') }}</label>
                    <input class="input" type="time" v-model="settings.quiet_start">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ec.quietEnd') }}</label>
                    <input class="input" type="time" v-model="settings.quiet_end">
                  </div>
                </div>
                <div class="hint">{{ t('ec.quietHoursHint') }}</div>
                <button class="btn btn-primary btn-block mt-16" @click="saveSettings" :disabled="saving">
                  <span v-if="saving" class="btn-spinner"></span>
                  <Icon v-else name="check" :size="16" /> {{ t('ec.saveSettings') }}
                </button>
              </template>
            </div>
          </section>
        </div>

        <!-- ↓ SOS 历史 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('ec.sosHistory') }}</div>
            <span class="badge" :class="openCount > 0 ? 'badge-danger' : ''">{{ sosItems.length }} {{ t('ec.records') }}</span>
          </div>
          <div class="card-body">
            <div v-if="loading" class="empty" style="padding:24px;">
              <div class="empty-title">{{ t('ec.loading') }}</div>
            </div>
            <div v-else-if="sosItems.length === 0" class="empty" style="padding:24px;">
              <div class="empty-icon"><Icon name="shield" :size="26" /></div>
              <div class="empty-title">{{ t('ec.noSos') }}</div>
              <div class="empty-text">{{ t('ec.noSosText') }}</div>
            </div>
            <div v-else>
              <div v-for="item in sosItems" :key="item.id" class="ec-sos-item" :class="{ 'is-open': item.status === 'open' }">
                <div class="row between" style="flex-wrap:wrap;">
                  <div class="row" style="gap:8px;flex-wrap:wrap;">
                    <span class="badge" :class="item.status === 'open' ? 'badge-danger' : 'badge-success'">{{ item.status === 'open' ? t('ec.openStatus') : t('ec.resolvedStatus') }}</span>
                    <span class="badge">{{ t(sourceKey(item.source)) }}</span>
                    <span class="faint small">{{ fmtDate(item.created_at) }}</span>
                  </div>
                  <button class="btn btn-sm btn-danger" v-if="item.status === 'open'" @click="openResolve(item)">
                    <Icon name="check" :size="14" /> {{ t('ec.resolve') }}
                  </button>
                </div>
                <div class="strong mt-8">{{ item.reason || t('ec.sosNoReason') }}</div>
                <div class="small muted mt-8">{{ t('ec.notified') }}：{{ notifiedNames(item) }}</div>
                <div class="small muted" v-if="item.resolved_at">{{ t('ec.resolvedAt') }}：{{ fmtDate(item.resolved_at) }} · {{ item.resolution }}</div>
                <div class="hint mt-8" v-if="item.guidance">{{ item.guidance[locale] || item.guidance.en }}</div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 解决 SOS 弹窗 -->
        <div v-if="resolveModal" class="modal-mask" @click.self="closeResolve">
          <div class="modal" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('ec.resolveTitle') }}</div>
              <button class="icon-btn" @click="closeResolve" :aria-label="t('ec.cancel')"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="ec-sos-warning">{{ t('ec.resolveWarning') }}</div>
              <div class="field mt-16">
                <label class="label">{{ t('ec.resolution') }}</label>
                <textarea class="textarea" v-model="resolution" rows="3" :placeholder="t('ec.resolvePlaceholder')"></textarea>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeResolve" :disabled="resolving">{{ t('ec.cancel') }}</button>
              <button class="btn btn-primary" @click="submitResolve" :disabled="resolving">
                <span v-if="resolving" class="btn-spinner"></span>
                <Icon v-else name="check" :size="16" /> {{ t('ec.resolve') }}
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                contacts: [],
                sosItems: [],
                settings: null,
                loading: true,
                error: "",
                saving: false,
                sosBusy: false,
                resolveModal: false,
                resolveTarget: null,
                resolution: "",
                resolving: false,
                highContrast: readContrast(),
                lastEvent: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 未处理 SOS 数量。
            openCount() {
                return this.sosItems.filter(function (item) {
                    return item.status === "open";
                }).length;
            },
        },
        // ↓ 挂载：应用高对比度并加载。
        mounted() {
            applyContrast(this.highContrast);
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            // ↓ 双语取值。
            loc(value) {
                return loc(value, this.locale);
            },
            // ↓ 联系人姓名。
            contactName(contact) {
                return this.locale === "zh" ? contact.name_zh : contact.name_en;
            },
            // ↓ 联系人关系。
            contactRelation(contact) {
                return this.locale === "zh" ? contact.relation_zh : contact.relation_en;
            },
            // ↓ 联系人备注。
            contactNote(contact) {
                return this.locale === "zh" ? contact.note_zh : contact.note_en;
            },
            // ↓ 来源标签。
            sourceKey(key) {
                return sourceKey(key);
            },
            // ↓ 时间格式化。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 被通知联系人姓名：最多显示四位，避免过长。
            notifiedNames(item) {
                // ↓ 通知快照。
                const list = item.notified || [];
                // ↓ 取前四个。
                const names = list.slice(0, 4).map((entry) => {
                    return this.locale === "zh" ? entry.name_zh : entry.name_en;
                });
                // ↓ 用逗号连接；为空时提示。
                return names.length ? names.join("、") : this.t("ec.none");
            },
            // ↓ 加载联系人、SOS、设置。
            async loadAll() {
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行请求。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/ec/contacts"),
                        window.AIP.api.get("/api/domain/ec/sos"),
                        window.AIP.api.get("/api/domain/ec/settings"),
                    ]);
                    // ↓ 联系人。
                    this.contacts = results[0].items || [];
                    // ↓ SOS 历史。
                    this.sosItems = results[1].items || [];
                    // ↓ 设置。
                    this.settings = results[2].settings || null;
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 保存安全设置。
            async saveSettings() {
                // ↓ 没有设置或无变更时忽略。
                if (!this.settings || this.saving) return;
                // ↓ 标记保存。
                this.saving = true;
                // ↓ 请求。
                try {
                    // ↓ 只提交需要保存的字段。
                    const data = await window.AIP.api.patch("/api/domain/ec/settings", {
                        fallback_contact: this.settings.fallback_contact,
                        auto_sos: this.settings.auto_sos,
                        share_location: this.settings.share_location,
                        quiet_start: this.settings.quiet_start,
                        quiet_end: this.settings.quiet_end,
                    });
                    // ↓ 更新本地。
                    this.settings = data.settings;
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.settingsSaved"), "success");
                    // ↓ 刷新联系人上的默认标记。
                    await this.loadAll();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            // ↓ 切换高对比度：只影响本机，保存在 localStorage。
            toggleContrast() {
                // ↓ 应用。
                applyContrast(this.highContrast);
                // ↓ 提示。
                window.AIP.toast(this.t(this.highContrast ? "ec.contrastOn" : "ec.contrastOff"), "info");
            },
            // ↓ 从安全页触发 SOS：二次确认后提交。
            async triggerSos() {
                // ↓ 防重复。
                if (this.sosBusy) return;
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("ec.sosConfirmTitle"), this.t("ec.sosConfirmText"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 标记。
                this.sosBusy = true;
                // ↓ 请求。
                try {
                    // ↓ 使用默认联系人。
                    const data = await window.AIP.api.post("/api/domain/ec/sos", {
                        reason: this.t("ec.sosReasonDefault"),
                        contact_key: this.settings ? this.settings.fallback_contact : "",
                        source: "manual",
                    });
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.sosSent"), "success");
                    // ↓ 刷新。
                    await this.loadAll();
                    // ↓ 记录事件供调试。
                    this.lastEvent = data.event;
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sosBusy = false;
                }
            },
            // ↓ 打开解决弹窗。
            openResolve(item) {
                // ↓ 记录目标。
                this.resolveTarget = item;
                // ↓ 清空说明。
                this.resolution = "";
                // ↓ 打开。
                this.resolveModal = true;
            },
            // ↓ 关闭解决弹窗。
            closeResolve() {
                // ↓ 提交中不允许关闭。
                if (this.resolving) return;
                // ↓ 关闭。
                this.resolveModal = false;
            },
            // ↓ 提交解决说明。
            async submitResolve() {
                // ↓ 没有目标则忽略。
                if (!this.resolveTarget || this.resolving) return;
                // ↓ 标记。
                this.resolving = true;
                // ↓ 请求。
                try {
                    // ↓ 调用接口。
                    await window.AIP.api.post("/api/domain/ec/sos/" + this.resolveTarget.id + "/resolve", {
                        resolution: this.resolution,
                    });
                    // ↓ 关闭弹窗。
                    this.resolveModal = false;
                    // ↓ 提示。
                    window.AIP.toast(this.t("ec.resolvedToast"), "success");
                    // ↓ 刷新。
                    await this.loadAll();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.resolving = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、方法与说明视图（Method & About）
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "ElderCareMethod",
        // ↓ 模板：分类器指标、Q 表可视化、方言信息与在线小实验。
        template: `
      <div class="page ec-page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ec.methodTitle') }}</h1>
            <p class="page-sub">{{ t('ec.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load" :disabled="loading">
              <Icon name="refresh" :size="16" /> {{ t('ec.refresh') }}
            </button>
          </div>
        </div>

        <div v-if="loading" class="card">
          <div class="empty" style="padding:48px;">
            <div class="empty-icon"><Icon name="chart" :size="26" /></div>
            <div class="empty-title">{{ t('ec.loading') }}</div>
            <div class="empty-text">{{ t('ec.loadingModel') }}</div>
          </div>
        </div>
        <div v-else-if="error" class="card">
          <div class="empty" style="padding:48px;">
            <div class="empty-icon"><Icon name="alert" :size="26" /></div>
            <div class="empty-title">{{ t('ec.errorTitle') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary mt-8" @click="load">{{ t('ec.retry') }}</button>
          </div>
        </div>

        <template v-else-if="model">
          <!-- ↓ 顶部指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('ec.methodAccuracy') }}</div>
              <div class="stat-value">{{ pct(model.classifier.accuracy) }}</div>
              <div class="stat-foot">{{ t('ec.methodAccuracyHint') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ec.methodMacroF1') }}</div>
              <div class="stat-value">{{ pct(model.classifier.macro_f1) }}</div>
              <div class="stat-foot">{{ t('ec.methodMacroF1Hint') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ec.methodDataset') }}</div>
              <div class="stat-value">{{ model.classifier.dataset_size }}</div>
              <div class="stat-foot">{{ t('ec.methodTrainTestHint', { train: model.classifier.train_size, test: model.classifier.test_size }) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ec.methodIntents') }}</div>
              <div class="stat-value">{{ model.intents }}</div>
              <div class="stat-foot">{{ t('ec.methodIntentsHint') }}</div>
            </div>
          </div>

          <div class="ec-method-grid mt-16">
            <!-- ↓ 分类器说明 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.methodClassifier') }}</div>
                <span class="badge badge-accent">{{ model.classifier.ready ? t('ec.ready') : t('ec.fallback') }}</span>
              </div>
              <div class="card-body">
                <p class="muted small" style="margin-top:0;">{{ t('ec.methodClassifierText') }}</p>
                <div class="ec-formula">P(c|d) ∝ P(c) · Π P(t|c)^n_t<br>P(t|c) = (count(t,c) + α) / (Σ count(t,c) + α|V|)</div>
                <div class="grid grid-2 mt-16">
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ pct(model.classifier.accuracy) }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodAccuracy') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.classifier.train_size }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodTrainSize') }}</div>
                  </div>
                </div>
                <div class="label mt-16">{{ t('ec.methodConfusion') }}</div>
                <div ref="confusion" class="chart"></div>
              </div>
            </section>

            <!-- ↓ Q-Learning 说明 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.methodPolicy') }}</div>
                <span class="badge badge-accent">{{ t('ec.methodPolicyBadge') }}</span>
              </div>
              <div class="card-body">
                <p class="muted small" style="margin-top:0;">{{ t('ec.methodPolicyText') }}</p>
                <div class="ec-formula">Q(s,a) ← Q(s,a) + α [ r + γ · max Q(s',a') − Q(s,a) ]</div>
                <div class="grid grid-2 mt-16">
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.policy.metrics.episodes || '—' }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodEpisodes') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ pct(model.policy.metrics.last_50_success_rate) }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodSuccessRate') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.policy.metrics.last_50_avg_reward }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodLastReward') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.policy.metrics.final_epsilon }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodEpsilon') }}</div>
                  </div>
                </div>
                <div class="label mt-16">{{ t('ec.methodCompare') }}</div>
                <div ref="compare" class="chart sm"></div>
              </div>
            </section>
          </div>

          <div class="ec-method-grid mt-16">
            <!-- ↓ Q 表热力图 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.methodQTable') }}</div>
                <span class="badge">{{ t('ec.methodQBadge') }}</span>
              </div>
              <div class="card-body">
                <div ref="qchart" class="chart"></div>
                <div class="stack mt-8">
                  <div v-for="state in model.policy.states" :key="state.key" class="row between" style="padding:8px 0;border-bottom:1px solid var(--line);">
                    <span class="strong">{{ loc(state) }}</span>
                    <span class="badge badge-accent">{{ bestLabel(state.key) }}</span>
                  </div>
                </div>
                <div class="hint mt-8">{{ t('ec.methodQHint') }}</div>
              </div>
            </section>

            <!-- ↓ 方言归一化与在线实验 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ec.methodDialect') }}</div>
                <span class="badge">{{ model.dialect.variants }} {{ t('ec.methodVariants') }}</span>
              </div>
              <div class="card-body">
                <div class="ec-stat-grid">
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.dialect.canonical_words }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodCanonical') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.dialect.variants }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodVariants') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.dialect.particles }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodParticles') }}</div>
                  </div>
                  <div class="ec-stat">
                    <div class="ec-stat-value">{{ model.corpus_documents }}</div>
                    <div class="ec-stat-label">{{ t('ec.methodCorpus') }}</div>
                  </div>
                </div>
                <div class="label mt-16">{{ t('ec.methodTryIt') }}</div>
                <div class="row" style="gap:8px;align-items:stretch;">
                  <input class="input" v-model.trim="testText" :placeholder="t('ec.methodTryPlaceholder')" @keydown.enter="runTest">
                  <button class="btn btn-primary" @click="runTest" :disabled="testing || !testText">
                    <span v-if="testing" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="16" /> {{ t('ec.methodClassify') }}
                  </button>
                </div>
                <div v-if="testResult" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px 16px;">
                    <div class="row between" style="flex-wrap:wrap;">
                      <span class="badge badge-accent">{{ intentLabel(testResult.intent) }}</span>
                      <span class="mono small">{{ pct(testResult.confidence) }}</span>
                    </div>
                    <div class="ec-confidence mt-8"><div class="ec-confidence-fill" :class="{ low: testResult.confidence < 0.5 }" :style="{ width: pct(testResult.confidence) }"></div></div>
                    <div class="small muted mt-8">{{ t('ec.source') }}：{{ t(sourceKey(testResult.source)) }}</div>
                    <div class="small mt-8"><span class="faint">{{ t('ec.methodNormalized') }}：</span><span class="mono">{{ testResult.normalized }}</span></div>
                    <div class="small mt-8" v-if="testResult.fuzzy && testResult.fuzzy.length">
                      <div class="faint" style="margin-bottom:4px;">{{ t('ec.fuzzyTitle') }}</div>
                      <div v-for="(f, i) in testResult.fuzzy" :key="i" class="ec-fuzzy-row">
                        <span>{{ f.phrase }}</span>
                        <span class="badge">{{ pct(f.similarity) }}</span>
                      </div>
                    </div>
                    <div class="small mt-8" style="padding:10px 12px;background:var(--surface);border:1px solid var(--line);border-radius:10px;">
                      {{ testResult.reply }}
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 每类指标 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ec.methodPerClass') }}</div>
              <span class="badge">{{ model.classifier.classes.length }} {{ t('ec.methodClasses') }}</span>
            </div>
            <div class="card-body">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('ec.methodClassName') }}</th>
                      <th class="right">{{ t('ec.methodPrecision') }}</th>
                      <th class="right">{{ t('ec.methodRecall') }}</th>
                      <th class="right">{{ t('ec.methodF1') }}</th>
                      <th class="right">{{ t('ec.methodSupport') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in perClassRows" :key="row.key">
                      <td><span class="badge">{{ loc(row.label) }}</span></td>
                      <td class="right mono">{{ pct(row.precision) }}</td>
                      <td class="right mono">{{ pct(row.recall) }}</td>
                      <td class="right mono">{{ pct(row.f1) }}</td>
                      <td class="right mono">{{ row.support }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 每类高权重词 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ec.methodTopTokens') }}</div>
              <span class="badge">{{ t('ec.methodTopTokensHint') }}</span>
            </div>
            <div class="card-body">
              <div class="ec-method-grid">
                <div v-for="row in topTokenRows" :key="row.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="strong" style="margin-bottom:8px;">{{ loc(row.label) }}</div>
                    <div class="ec-token-list">
                      <span v-for="(token, i) in row.tokens" :key="i" class="ec-token">{{ token.token }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 离线说明 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ec.methodOffline') }}</div>
              <span class="badge badge-success">{{ t('ec.methodOfflineBadge') }}</span>
            </div>
            <div class="card-body">
              <p class="muted small" style="margin:0;">{{ t('ec.methodOfflineText') }}</p>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                model: null,
                loading: true,
                error: "",
                testText: "",
                testResult: null,
                testing: false,
                charts: {confusion: null, compare: null, qchart: null},
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 每类指标行。
            perClassRows() {
                // ↓ 没有模型时返回空。
                if (!this.model) return [];
                // ↓ 每类指标。
                const perClass = this.model.classifier.per_class || {};
                // ↓ 转数组。
                return Object.keys(perClass).map((key) => {
                    return {
                        key: key,
                        label: this.model.classifier.labels[key] || {en: key, zh: key},
                        precision: perClass[key].precision,
                        recall: perClass[key].recall,
                        f1: perClass[key].f1,
                        support: perClass[key].support,
                    };
                });
            },
            // ↓ 每类高权重词行。
            topTokenRows() {
                // ↓ 没有模型时返回空。
                if (!this.model) return [];
                // ↓ 高权重词字典。
                const tokens = this.model.classifier.top_tokens || {};
                // ↓ 只取前 8 个意图，避免页面过长。
                return Object.keys(tokens).slice(0, 8).map((key) => {
                    return {
                        key: key,
                        label: this.model.classifier.labels[key] || {en: key, zh: key},
                        tokens: (tokens[key] || []).slice(0, 6),
                    };
                });
            },
        },
        // ↓ 挂载：加载模型信息。
        mounted() {
            this.load();
        },
        // ↓ 卸载：销毁图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 遍历图表实例。
            Object.keys(this.charts).forEach((key) => {
                // ↓ 存在则销毁。
                if (this.charts[key]) this.charts[key].dispose();
            });
        },
        // ↓ 方法。
        methods: {
            // ↓ 双语取值。
            loc(value) {
                return loc(value, this.locale);
            },
            // ↓ 百分比。
            pct(value) {
                return pct(value);
            },
            // ↓ 来源标签。
            sourceKey(key) {
                return sourceKey(key);
            },
            // ↓ 意图标签。
            intentLabel(intentId) {
                // ↓ 没有模型或 id 时兜底。
                if (!this.model || !intentId) return intentId || "";
                // ↓ 标签。
                const label = (this.model.classifier.labels || {})[intentId];
                // ↓ 有标签则按语言取。
                if (label) return loc(label, this.locale);
                // ↓ 兜底。
                return intentId;
            },
            // ↓ 动作短标签：时间 + 渠道。
            actionLabel(action) {
                // ↓ 渠道文案。
                const channel = action.channel === "call" ? this.t("ec.callChannel") : this.t("ec.voice");
                // ↓ 拼接。
                return action.slot + " · " + channel;
            },
            // ↓ 某状态的最优动作标签。
            bestLabel(stateKey) {
                // ↓ 最优动作元数据。
                const best = (this.model.policy.best_actions || {})[stateKey];
                // ↓ 没有则返回占位。
                if (!best) return "—";
                // ↓ 拼接时间与渠道。
                return best.slot + " · " + (best.channel === "call" ? this.t("ec.callChannel") : this.t("ec.voice"));
            },
            // ↓ 加载模型信息。
            async load() {
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 获取模型。
                    this.model = await window.AIP.api.get("/api/domain/ec/model");
                    // ↓ 等 DOM 更新后画图。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 渲染三个图表。
            renderCharts() {
                // ↓ 没有模型则跳过。
                if (!this.model) return;
                // ↓ 混淆矩阵。
                this.renderConfusion();
                // ↓ Q 热力图。
                this.renderQ();
                // ↓ 策略对比。
                this.renderCompare();
            },
            // ↓ 混淆矩阵热力图。
            renderConfusion() {
                // ↓ 容器。
                const el = this.$refs.confusion;
                // ↓ 不存在则返回。
                if (!el) return;
                // ↓ 类别。
                const classes = this.model.classifier.classes || [];
                // ↓ 轴标签（按当前语言）。
                const labels = classes.map((id) => this.intentLabel(id));
                // ↓ 矩阵。
                const matrix = this.model.classifier.confusion || [];
                // ↓ 热力图数据：[x, y, value]。
                const data = [];
                // ↓ 最大值，供 visualMap 使用。
                let maxValue = 1;
                // ↓ 遍历行。
                matrix.forEach((row, y) => {
                    // ↓ 遍历列。
                    row.forEach((value, x) => {
                        // ↓ 追加。
                        data.push([x, y, value]);
                        // ↓ 更新最大值。
                        if (value > maxValue) maxValue = value;
                    });
                });
                // ↓ 文字颜色。
                const ink = themeColor("--ink", "#171a21");
                // ↓ 主色。
                const accent = window.AIP.accent();
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {position: "top"},
                    grid: {left: 90, right: 20, top: 20, bottom: 90},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {rotate: 38, fontSize: 10, color: ink},
                        splitArea: {show: true}
                    },
                    yAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {fontSize: 10, color: ink},
                        splitArea: {show: true}
                    },
                    visualMap: {
                        min: 0,
                        max: maxValue,
                        calculable: true,
                        orient: "horizontal",
                        left: "center",
                        bottom: 0,
                        inRange: {color: ["#f1f0ea", accent]},
                        textStyle: {color: ink, fontSize: 10}
                    },
                    series: [{
                        type: "heatmap",
                        data: data,
                        label: {show: true, fontSize: 9, color: ink},
                        emphasis: {itemStyle: {shadowBlur: 8, shadowColor: "rgba(0,0,0,.25)"}},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.charts.confusion) this.charts.confusion.dispose();
                // ↓ 创建。
                this.charts.confusion = window.AIP.chart(el, option);
            },
            // ↓ Q 表热力图。
            renderQ() {
                // ↓ 容器。
                const el = this.$refs.qchart;
                // ↓ 不存在则返回。
                if (!el) return;
                // ↓ 状态。
                const states = this.model.policy.states || [];
                // ↓ 动作。
                const actions = this.model.policy.actions || [];
                // ↓ Q 表。
                const q = this.model.policy.q || {};
                // ↓ 轴标签。
                const stateLabels = states.map((state) => loc(state, this.locale));
                // ↓ 动作标签。
                const actionLabels = actions.map((action) => this.actionLabel(action));
                // ↓ 数据。
                const data = [];
                // ↓ 最大值。
                let maxValue = 1;
                // ↓ 遍历状态。
                states.forEach((state, y) => {
                    // ↓ 该状态的动作价值。
                    const values = q[state.key] || [];
                    // ↓ 遍历动作。
                    values.forEach((value, x) => {
                        // ↓ 追加。
                        data.push([x, y, value]);
                        // ↓ 更新最大值。
                        if (value > maxValue) maxValue = value;
                    });
                });
                // ↓ 文字颜色。
                const ink = themeColor("--ink", "#171a21");
                // ↓ 主色。
                const accent = window.AIP.accent();
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {position: "top"},
                    grid: {left: 110, right: 20, top: 20, bottom: 80},
                    xAxis: {
                        type: "category",
                        data: actionLabels,
                        axisLabel: {rotate: 30, fontSize: 10, color: ink},
                        splitArea: {show: true}
                    },
                    yAxis: {
                        type: "category",
                        data: stateLabels,
                        axisLabel: {fontSize: 10, color: ink},
                        splitArea: {show: true}
                    },
                    visualMap: {
                        min: 0,
                        max: maxValue,
                        calculable: true,
                        orient: "horizontal",
                        left: "center",
                        bottom: 0,
                        inRange: {color: ["#f1f0ea", accent]},
                        textStyle: {color: ink, fontSize: 10}
                    },
                    series: [{
                        type: "heatmap",
                        data: data,
                        label: {show: true, fontSize: 9, color: ink},
                        emphasis: {itemStyle: {shadowBlur: 8, shadowColor: "rgba(0,0,0,.25)"}},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.charts.qchart) this.charts.qchart.dispose();
                // ↓ 创建。
                this.charts.qchart = window.AIP.chart(el, option);
            },
            // ↓ 贪心策略 vs 随机策略对比柱状图。
            renderCompare() {
                // ↓ 容器。
                const el = this.$refs.compare;
                // ↓ 不存在则返回。
                if (!el) return;
                // ↓ 指标。
                const metrics = this.model.policy.metrics || {};
                // ↓ 文字颜色。
                const ink = themeColor("--ink", "#171a21");
                // ↓ 成功色。
                const success = themeColor("--success", "#177a58");
                // ↓ 警告色。
                const warning = themeColor("--warning", "#a75b07");
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    grid: {left: 50, right: 20, top: 24, bottom: 36},
                    xAxis: {
                        type: "category",
                        data: [this.t("ec.methodGreedy"), this.t("ec.methodRandom")],
                        axisLabel: {fontSize: 12, color: ink}
                    },
                    yAxis: {
                        type: "value",
                        max: 100,
                        axisLabel: {formatter: "{value}%", fontSize: 11, color: ink},
                        splitLine: {lineStyle: {color: themeColor("--line", "#e3dfd4")}}
                    },
                    series: [{
                        type: "bar",
                        barWidth: "46%",
                        data: [
                            {
                                value: Math.round((metrics.greedy_eval_success_rate || 0) * 100),
                                itemStyle: {color: success, borderRadius: [8, 8, 0, 0]}
                            },
                            {
                                value: Math.round((metrics.random_eval_success_rate || 0) * 100),
                                itemStyle: {color: warning, borderRadius: [8, 8, 0, 0]}
                            },
                        ],
                        label: {show: true, position: "top", formatter: "{c}%", color: ink, fontSize: 12},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.charts.compare) this.charts.compare.dispose();
                // ↓ 创建。
                this.charts.compare = window.AIP.chart(el, option);
            },
            // ↓ 在线小实验：只调用分类接口，不写聊天记录。
            async runTest() {
                // ↓ 空文本或正在请求则忽略。
                if (!this.testText.trim() || this.testing) return;
                // ↓ 标记。
                this.testing = true;
                // ↓ 请求。
                try {
                    // ↓ 调用 /classify。
                    this.testResult = await window.AIP.api.post("/api/domain/ec/classify", {
                        text: this.testText,
                        locale: this.locale,
                    });
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.testing = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       七、中英文文案与视图注册
       ------------------------------------------------------------------ */
    // ↓ 注册页面：home 指向陪聊页，默认英文（平台要求），可切换中文。
    window.ProjectPages = {
        // ↓ 登录后的默认视图。
        home: "companion",
        // ↓ 四个业务视图；管理员也能使用（roles 同时包含 user 与 admin）。
        views: [
            {
                key: "companion",
                icon: "message",
                label: {en: "Companion", zh: "陪聊"},
                roles: ["user", "admin"],
                component: CompanionView
            },
            {
                key: "reminders",
                icon: "clock",
                label: {en: "Reminders", zh: "提醒"},
                roles: ["user", "admin"],
                component: RemindersView
            },
            {
                key: "safety",
                icon: "shield",
                label: {en: "Family & Safety", zh: "家庭与安全"},
                roles: ["user", "admin"],
                component: SafetyView
            },
            {
                key: "method",
                icon: "chart",
                label: {en: "Method & About", zh: "方法与说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目自定义文案：全部界面字符串都走 i18n，保证双语一致。
        i18n: {
            // ↓ 英文（默认）。
            en: {
                // ---- 导航与通用 ----
                "ec.companion": "Companion",
                "ec.reminders": "Reminders",
                "ec.safety": "Family & Safety",
                "ec.method": "Method & About",
                "ec.refresh": "Refresh",
                "ec.loading": "Loading…",
                "ec.errorTitle": "Something went wrong",
                "ec.retry": "Try again",
                "ec.cancel": "Cancel",
                "ec.save": "Save",
                "ec.done": "Done",
                "ec.unknown": "Unknown",
                "ec.none": "None",
                "ec.records": "records",
                "ec.source": "Source",
                "ec.ready": "Ready",
                "ec.fallback": "Fallback",
                "ec.call": "Call",
                "ec.available": "Available",

                // ---- 陪聊页 ----
                "ec.companionTitle": "Companion",
                "ec.companionSub": "Talk in your own words. The robot listens, checks your mood, and keeps your family close.",
                "ec.emergencyButton": "Emergency help",
                "ec.chatTitle": "Talk with me",
                "ec.newChat": "New chat",
                "ec.newChatDone": "Started a new conversation.",
                "ec.loadingChat": "Preparing your chat…",
                "ec.thinking": "Listening…",
                "ec.quickCommands": "Quick commands",
                "ec.moodCheck": "How do you feel today?",
                "ec.moodGood": "I feel good",
                "ec.moodNeutral": "Just so-so",
                "ec.moodBad": "I feel low",
                "ec.typeMessage": "Type here, or press the big buttons above…",
                "ec.send": "Send",
                "ec.chatHint": "Tip: press Ctrl + Enter to send. If you speak in dialect, I will try my best to understand.",
                "ec.todaySnapshot": "Today at a glance",
                "ec.remindersDone": "Reminders done",
                "ec.dueNow": "Due now",
                "ec.chatsToday": "Chats today",
                "ec.contactsLabel": "Contacts",
                "ec.adherence": "Reminder adherence",
                "ec.dailyTip": "Daily tip",
                "ec.nextReminder": "Next reminder",
                "ec.noneUpcoming": "Nothing scheduled right now.",
                "ec.openReminders": "Open reminders",
                "ec.contactsTitle": "Family & community",
                "ec.contactsSub": "Tap a number to call. Your family can also see the safety panel.",
                "ec.noContacts": "No contacts are configured.",
                "ec.viewSafety": "Open family & safety",
                "ec.intentTitle": "What I heard",
                "ec.emergencyDetected": "Emergency words detected",
                "ec.noIntentText": "Say something and I will show what I understood, how confident I am, and which dialect phrase was closest.",
                "ec.fuzzyTitle": "Closest dialect phrases",
                "ec.fuzzyEmpty": "No close phrase found.",
                "ec.sosConfirmTitle": "Send an emergency alert?",
                "ec.sosConfirmText": "This records an SOS alert and shows it to your family and community contacts. This offline prototype does not place real phone calls. For a real emergency, call 120 immediately.",
                "ec.sosReason": "What happened?",
                "ec.sosReasonPlaceholder": "For example: I fell and cannot stand up.",
                "ec.sosContactLabel": "Who should be notified first?",
                "ec.sosSend": "Send SOS now",
                "ec.sosSent": "SOS alert recorded. Your contacts are shown in the safety panel.",
                "ec.sosAutoSent": "Emergency words detected. An SOS alert was recorded automatically.",
                "ec.chatError": "I could not answer just now. Please try again, or use the red emergency button if this is urgent.",
                "ec.welcome": "Hello, I am your companion. You can tell me how you feel, ask about your medicine, or press the red button if you need help.",
                "ec.moodMessageGood": "I feel happy today.",
                "ec.moodMessageBad": "I feel a little down today.",
                "ec.moodMessageNeutral": "I feel okay today.",
                "ec.safetyDanger": "An SOS alert is open",
                "ec.safetyDangerText": "A call for help is still marked as open. Check the safety page or call 120 if this is real.",
                "ec.safetyWarning": "A reminder was missed",
                "ec.safetyWarningText": "One medicine or appointment reminder was not confirmed. Please check the reminder list.",
                "ec.safetyOk": "You are safe and connected",
                "ec.safetyOkText": "Family and community contacts are available. The red button is always here if you need it.",
                "ec.greetingMorning": "Good morning",
                "ec.greetingNoon": "Good noon",
                "ec.greetingAfternoon": "Good afternoon",
                "ec.greetingEvening": "Good evening",
                "ec.autoSosOn": "Auto SOS on",
                "ec.sourceNaive": "Naive Bayes classifier",
                "ec.sourceFuzzy": "Levenshtein fuzzy match",
                "ec.sourceEmergency": "Emergency rule",
                "ec.sourceKeyword": "Keyword fallback",

                // ---- 提醒页 ----
                "ec.remindersTitle": "Reminders",
                "ec.remindersSub": "Medicine and appointments in large type, with a learned suggestion for the best time and channel.",
                "ec.addReminder": "Add reminder",
                "ec.dueAlert": "A reminder is due now",
                "ec.overdueAlert": "A reminder was missed",
                "ec.summaryTotal": "Today total",
                "ec.summaryDone": "Done",
                "ec.summaryDue": "Due",
                "ec.summaryMissed": "Missed",
                "ec.summaryDoneHint": "Confirmed today",
                "ec.summaryDueHint": "Within the reminder window",
                "ec.summaryMissedHint": "More than one hour late",
                "ec.policyTitle": "Learned reminder policy",
                "ec.policyBadge": "Q-Learning",
                "ec.policyState": "Current adherence state",
                "ec.applySuggestion": "Use this suggestion",
                "ec.helpful": "Helpful",
                "ec.notHelpful": "Not helpful",
                "ec.bestAction": "Best action",
                "ec.policyHint": "The Q-table learns from acknowledgements and feedback. Use the buttons to simulate feedback and watch the suggestion update.",
                "ec.policyApplied": "Suggestion copied into the new reminder form.",
                "ec.todayList": "Today's reminders",
                "ec.loadingReminders": "Reading your reminder list…",
                "ec.emptyReminders": "No reminders yet",
                "ec.emptyRemindersText": "Add your medicine or appointment so the robot can remind you on time.",
                "ec.addFirst": "Add the first reminder",
                "ec.markDone": "Mark done",
                "ec.markedDone": "Marked as done. The reminder policy was updated.",
                "ec.edit": "Edit",
                "ec.delete": "Delete",
                "ec.editReminder": "Edit reminder",
                "ec.titleLabel": "Title",
                "ec.titlePlaceholder": "For example: Blood pressure medicine",
                "ec.kind": "Type",
                "ec.medication": "Medicine",
                "ec.appointment": "Appointment",
                "ec.time": "Time",
                "ec.timeHint": "Use the time picker; the reminder follows local time.",
                "ec.channel": "Channel",
                "ec.voice": "Voice",
                "ec.callChannel": "Family call",
                "ec.screen": "Screen message",
                "ec.repeat": "Repeat",
                "ec.daily": "Every day",
                "ec.weekly": "Every week",
                "ec.dosage": "Dosage / instruction",
                "ec.dosagePlaceholder": "For example: 1 tablet after breakfast",
                "ec.notes": "Notes",
                "ec.notesPlaceholder": "Anything the family or nurse should know",
                "ec.titleRequired": "Please enter a title.",
                "ec.timeInvalid": "Please choose a time.",
                "ec.saved": "Reminder saved.",
                "ec.deleted": "Reminder deleted.",
                "ec.deleteTitle": "Delete this reminder?",
                "ec.deleteConfirm": "This cannot be undone.",
                "ec.feedbackSent": "Thank you. The policy has been updated.",
                "ec.statusDone": "Done",
                "ec.statusDue": "Due now",
                "ec.statusMissed": "Missed",
                "ec.statusUpcoming": "Upcoming",

                // ---- 家庭与安全 ----
                "ec.safetyPageTitle": "Family & Safety",
                "ec.safetyPageSub": "Contacts, SOS history, and the settings that keep the safety net working.",
                "ec.triggerSos": "Emergency SOS",
                "ec.openSosCount": "open SOS",
                "ec.settingsTitle": "Safety settings",
                "ec.settingsBadge": "Stored offline",
                "ec.fallbackContact": "Default emergency contact",
                "ec.fallbackContactHint": "This contact is selected first when you press the red button.",
                "ec.autoSos": "Automatic SOS from chat",
                "ec.autoSosHint": "If emergency words are detected in chat, record an SOS alert automatically.",
                "ec.shareLocation": "Share location in alerts",
                "ec.shareLocationHint": "In this prototype it is a stored preference only; no location leaves the device.",
                "ec.highContrast": "High-contrast mode",
                "ec.highContrastHint": "Stronger text and border contrast, plus larger type. Saved on this device.",
                "ec.quietStart": "Quiet hours start",
                "ec.quietEnd": "Quiet hours end",
                "ec.quietHoursHint": "Non-urgent family calls should avoid this window.",
                "ec.saveSettings": "Save settings",
                "ec.settingsSaved": "Safety settings saved.",
                "ec.contrastOn": "High-contrast mode is on.",
                "ec.contrastOff": "High-contrast mode is off.",
                "ec.sosHistory": "SOS history",
                "ec.noSos": "No SOS events",
                "ec.noSosText": "When you use the red emergency button, the record will appear here.",
                "ec.openStatus": "Open",
                "ec.resolvedStatus": "Resolved",
                "ec.resolve": "Mark resolved",
                "ec.sosNoReason": "No reason recorded",
                "ec.notified": "Notified",
                "ec.resolvedAt": "Resolved",
                "ec.resolveTitle": "Resolve this SOS event",
                "ec.resolveWarning": "Only mark resolved when you or your family have confirmed that you are safe.",
                "ec.resolution": "What happened / who helped?",
                "ec.resolvePlaceholder": "For example: My son called back and came over. I am safe now.",
                "ec.resolvedToast": "SOS event marked resolved.",
                "ec.defaultContact": "Default",
                "ec.sosReasonDefault": "Manual SOS from the family and safety page",
                "ec.sourceManual": "Manual",

                // ---- 方法与说明 ----
                "ec.methodTitle": "Method & About",
                "ec.methodSub": "How the offline intent classifier, dialect normalisation, fuzzy matching and Q-Learning reminder policy work.",
                "ec.loadingModel": "Loading model metrics…",
                "ec.methodAccuracy": "Test accuracy",
                "ec.methodAccuracyHint": "Held-out utterances with noise",
                "ec.methodMacroF1": "Macro F1",
                "ec.methodMacroF1Hint": "Balanced across intents",
                "ec.methodDataset": "Synthetic dataset",
                "ec.methodTrainTestHint": "Train {train} · Test {test}",
                "ec.methodIntents": "Intents",
                "ec.methodIntentsHint": "Mandarin + dialect variants",
                "ec.methodClassifier": "Naive Bayes intent classifier",
                "ec.methodClassifierText": "Each utterance is normalised (dialect words mapped to Mandarin, fillers removed) and tokenised into Chinese characters, bigrams and English words. Multinomial Naive Bayes multiplies smoothed token likelihoods with the class prior; log-sum-exp turns the scores into the confidence shown in the chat.",
                "ec.methodTrainSize": "Training utterances",
                "ec.methodConfusion": "Confusion matrix",
                "ec.methodPolicy": "Q-Learning reminder policy",
                "ec.methodPolicyBadge": "Tabular RL",
                "ec.methodPolicyText": "The state is the elder's adherence level (low / medium / high). The six actions combine three reminder times with voice or family-call channels. A simulated elder confirms reminders more often at preferred times and channels; each acknowledgement raises the adherence state, each miss lowers it. The agent learns which action has the best long-term value.",
                "ec.methodEpisodes": "Training episodes",
                "ec.methodSuccessRate": "Last-50 success",
                "ec.methodLastReward": "Last-50 reward",
                "ec.methodEpsilon": "Final ε",
                "ec.methodCompare": "Greedy vs random policy",
                "ec.methodGreedy": "Greedy Q policy",
                "ec.methodRandom": "Random policy",
                "ec.methodQTable": "Learned Q-table",
                "ec.methodQBadge": "State × action",
                "ec.methodQHint": "Brighter cells have higher learned value. The best action for each state is listed below the chart.",
                "ec.methodDialect": "Dialect normalisation",
                "ec.methodVariants": "variants",
                "ec.methodCanonical": "Canonical words",
                "ec.methodParticles": "Particles removed",
                "ec.methodCorpus": "Offline knowledge snippets",
                "ec.methodTryIt": "Try the classifier",
                "ec.methodTryPlaceholder": "For example: 侬好，我药喫过了",
                "ec.methodClassify": "Classify",
                "ec.methodNormalized": "Normalised text",
                "ec.methodPerClass": "Per-intent metrics",
                "ec.methodClasses": "intents",
                "ec.methodClassName": "Intent",
                "ec.methodPrecision": "Precision",
                "ec.methodRecall": "Recall",
                "ec.methodF1": "F1",
                "ec.methodSupport": "Support",
                "ec.methodTopTokens": "Most informative tokens",
                "ec.methodTopTokensHint": "Log-likelihood difference",
                "ec.methodOffline": "About this offline prototype",
                "ec.methodOfflineBadge": "No internet",
                "ec.methodOfflineText": "Models are trained once by ml/train_eldercare.py and stored in models/. The executable loads them locally; if a model file is missing, the backend falls back to keywords. This is a teaching prototype: medical advice and SOS notifications are demonstrations, not a substitute for professional care or a real emergency call.",
            },
            // ↓ 中文。
            zh: {
                // ---- 导航与通用 ----
                "ec.companion": "陪聊",
                "ec.reminders": "提醒",
                "ec.safety": "家庭与安全",
                "ec.method": "方法与说明",
                "ec.refresh": "刷新",
                "ec.loading": "正在加载…",
                "ec.errorTitle": "出了点问题",
                "ec.retry": "重试",
                "ec.cancel": "取消",
                "ec.save": "保存",
                "ec.done": "已完成",
                "ec.unknown": "未知",
                "ec.none": "无",
                "ec.records": "条记录",
                "ec.source": "识别来源",
                "ec.ready": "已就绪",
                "ec.fallback": "降级模式",
                "ec.call": "拨打",
                "ec.available": "可联系时间",

                // ---- 陪聊页 ----
                "ec.companionTitle": "陪伴",
                "ec.companionSub": "用你自己的话说就行。机器人会听、会关心心情，也会把家人放在身边。",
                "ec.emergencyButton": "紧急求助",
                "ec.chatTitle": "跟我说说话",
                "ec.newChat": "新对话",
                "ec.newChatDone": "已开始新的对话。",
                "ec.loadingChat": "正在准备聊天…",
                "ec.thinking": "我在听…",
                "ec.quickCommands": "快捷指令",
                "ec.moodCheck": "今天心情怎么样？",
                "ec.moodGood": "我很好",
                "ec.moodNeutral": "一般般",
                "ec.moodBad": "我有点难过",
                "ec.typeMessage": "在这里输入，或按上面的大按钮…",
                "ec.send": "发送",
                "ec.chatHint": "小提示：按 Ctrl + Enter 发送。说方言也没关系，我会尽量听懂。",
                "ec.todaySnapshot": "今日一览",
                "ec.remindersDone": "已完成提醒",
                "ec.dueNow": "现在到期",
                "ec.chatsToday": "今日聊天",
                "ec.contactsLabel": "联系人",
                "ec.adherence": "提醒依从率",
                "ec.dailyTip": "每日小贴士",
                "ec.nextReminder": "下一个提醒",
                "ec.noneUpcoming": "现在没有安排。",
                "ec.openReminders": "打开提醒页",
                "ec.contactsTitle": "家人与社区",
                "ec.contactsSub": "点号码就能拨打。家人也能看到安全面板。",
                "ec.noContacts": "还没有配置联系人。",
                "ec.viewSafety": "打开家庭与安全",
                "ec.intentTitle": "我听到的意思",
                "ec.emergencyDetected": "检测到紧急用语",
                "ec.noIntentText": "说一句话吧，我会显示听懂的意思、把握有多大，以及最接近的方言说法。",
                "ec.fuzzyTitle": "最接近的方言说法",
                "ec.fuzzyEmpty": "没有找到很接近的说法。",
                "ec.sosConfirmTitle": "要发出紧急求助吗？",
                "ec.sosConfirmText": "这会记录一条 SOS 求助，并展示给家人和社区联系人。这是离线教学原型，不会真的拨打电话。真实紧急情况请立即拨打 120。",
                "ec.sosReason": "发生了什么？",
                "ec.sosReasonPlaceholder": "例如：我摔倒了，站不起来。",
                "ec.sosContactLabel": "先通知谁？",
                "ec.sosSend": "立即发出求助",
                "ec.sosSent": "求助记录已发出，联系人信息在安全面板里。",
                "ec.sosAutoSent": "检测到紧急用语，已自动记录一条 SOS 求助。",
                "ec.chatError": "刚才没能回答。请再试一次；如果情况紧急，请按红色求助按钮。",
                "ec.welcome": "你好呀，我是你的陪伴助手。可以跟我说心情、问吃药，需要帮助时按红色按钮。",
                "ec.moodMessageGood": "我今天很开心。",
                "ec.moodMessageBad": "我今天有点难过。",
                "ec.moodMessageNeutral": "我今天感觉一般。",
                "ec.safetyDanger": "有一条求助还没处理",
                "ec.safetyDangerText": "求助记录仍是未处理状态。请查看安全页；如果确有紧急情况，请拨打 120。",
                "ec.safetyWarning": "有提醒被漏掉了",
                "ec.safetyWarningText": "有一条用药或预约提醒没有确认，请查看提醒列表。",
                "ec.safetyOk": "你是安全的，联系畅通",
                "ec.safetyOkText": "家人和社区联系人都可用。需要时红色按钮一直在这里。",
                "ec.greetingMorning": "早上好",
                "ec.greetingNoon": "中午好",
                "ec.greetingAfternoon": "下午好",
                "ec.greetingEvening": "晚上好",
                "ec.autoSosOn": "自动求助已开",
                "ec.sourceNaive": "朴素贝叶斯分类器",
                "ec.sourceFuzzy": "编辑距离模糊匹配",
                "ec.sourceEmergency": "紧急规则引擎",
                "ec.sourceKeyword": "关键词兜底",

                // ---- 提醒页 ----
                "ec.remindersTitle": "提醒",
                "ec.remindersSub": "用大字号管理吃药与预约，并根据学习结果建议最合适的时间与渠道。",
                "ec.addReminder": "添加提醒",
                "ec.dueAlert": "现在有提醒到期",
                "ec.overdueAlert": "有提醒被漏掉了",
                "ec.summaryTotal": "今日总数",
                "ec.summaryDone": "已完成",
                "ec.summaryDue": "到期",
                "ec.summaryMissed": "漏掉",
                "ec.summaryDoneHint": "今天已确认",
                "ec.summaryDueHint": "已进入提醒窗口",
                "ec.summaryMissedHint": "超过一小时未确认",
                "ec.policyTitle": "学习到的提醒策略",
                "ec.policyBadge": "Q-Learning",
                "ec.policyState": "当前依从性状态",
                "ec.applySuggestion": "采用这个建议",
                "ec.helpful": "有帮助",
                "ec.notHelpful": "没帮助",
                "ec.bestAction": "最佳动作",
                "ec.policyHint": "Q 表会从确认记录与反馈中学习。点按钮模拟一次反馈，可以看到建议如何变化。",
                "ec.policyApplied": "建议已填入新增提醒表单。",
                "ec.todayList": "今天的提醒",
                "ec.loadingReminders": "正在读取提醒列表…",
                "ec.emptyReminders": "还没有提醒",
                "ec.emptyRemindersText": "把吃药或复诊安排加进来，机器人才能按时提醒你。",
                "ec.addFirst": "添加第一条提醒",
                "ec.markDone": "标记完成",
                "ec.markedDone": "已标记完成，提醒策略也更新了。",
                "ec.edit": "编辑",
                "ec.delete": "删除",
                "ec.editReminder": "编辑提醒",
                "ec.titleLabel": "标题",
                "ec.titlePlaceholder": "例如：降压药",
                "ec.kind": "类型",
                "ec.medication": "用药",
                "ec.appointment": "预约",
                "ec.time": "时间",
                "ec.timeHint": "用时间选择器；提醒按本机时间执行。",
                "ec.channel": "提醒渠道",
                "ec.voice": "语音",
                "ec.callChannel": "家属电话",
                "ec.screen": "屏幕消息",
                "ec.repeat": "重复",
                "ec.daily": "每天",
                "ec.weekly": "每周",
                "ec.dosage": "剂量 / 注意事项",
                "ec.dosagePlaceholder": "例如：早饭后 1 片",
                "ec.notes": "备注",
                "ec.notesPlaceholder": "家人或护士需要知道的事情",
                "ec.titleRequired": "请填写标题。",
                "ec.timeInvalid": "请选择时间。",
                "ec.saved": "提醒已保存。",
                "ec.deleted": "提醒已删除。",
                "ec.deleteTitle": "删除这条提醒？",
                "ec.deleteConfirm": "删除后无法恢复。",
                "ec.feedbackSent": "谢谢，策略已更新。",
                "ec.statusDone": "已完成",
                "ec.statusDue": "现在到期",
                "ec.statusMissed": "已漏掉",
                "ec.statusUpcoming": "还没到",

                // ---- 家庭与安全 ----
                "ec.safetyPageTitle": "家庭与安全",
                "ec.safetyPageSub": "联系人、求助历史，以及让安全网持续有效的设置。",
                "ec.triggerSos": "紧急求助",
                "ec.openSosCount": "条未处理求助",
                "ec.settingsTitle": "安全设置",
                "ec.settingsBadge": "离线保存",
                "ec.fallbackContact": "默认紧急联系人",
                "ec.fallbackContactHint": "按红色按钮时，会优先选中这位联系人。",
                "ec.autoSos": "聊天中自动求助",
                "ec.autoSosHint": "聊天里检测到紧急用语时，自动记录一条 SOS 求助。",
                "ec.shareLocation": "求助时共享位置",
                "ec.shareLocationHint": "本原型只保存偏好，不会把位置发送到设备外。",
                "ec.highContrast": "高对比度模式",
                "ec.highContrastHint": "文字与边框对比更强，字号更大。只保存在本机。",
                "ec.quietStart": "免打扰开始",
                "ec.quietEnd": "免打扰结束",
                "ec.quietHoursHint": "非紧急的家属电话应尽量避开这个时间段。",
                "ec.saveSettings": "保存设置",
                "ec.settingsSaved": "安全设置已保存。",
                "ec.contrastOn": "已开启高对比度模式。",
                "ec.contrastOff": "已关闭高对比度模式。",
                "ec.sosHistory": "求助历史",
                "ec.noSos": "还没有求助记录",
                "ec.noSosText": "使用红色紧急按钮后，记录会出现在这里。",
                "ec.openStatus": "未处理",
                "ec.resolvedStatus": "已解决",
                "ec.resolve": "标记已解决",
                "ec.sosNoReason": "没有填写原因",
                "ec.notified": "已通知",
                "ec.resolvedAt": "解决时间",
                "ec.resolveTitle": "处理这条求助",
                "ec.resolveWarning": "只有在你或家人确认安全之后，才标记为已解决。",
                "ec.resolution": "发生了什么 / 谁来帮忙？",
                "ec.resolvePlaceholder": "例如：儿子回电话并赶过来了，我现在安全。",
                "ec.resolvedToast": "求助已标记为解决。",
                "ec.defaultContact": "默认",
                "ec.sosReasonDefault": "在家庭与安全页手动发出的求助",
                "ec.sourceManual": "手动",

                // ---- 方法与说明 ----
                "ec.methodTitle": "方法与说明",
                "ec.methodSub": "离线意图分类、方言归一化、模糊匹配与 Q-Learning 提醒策略是怎么工作的。",
                "ec.loadingModel": "正在加载模型指标…",
                "ec.methodAccuracy": "测试准确率",
                "ec.methodAccuracyHint": "带噪声的留出语句",
                "ec.methodMacroF1": "宏平均 F1",
                "ec.methodMacroF1Hint": "各类别均衡评估",
                "ec.methodDataset": "合成数据集",
                "ec.methodTrainTestHint": "训练 {train} · 测试 {test}",
                "ec.methodIntents": "意图数量",
                "ec.methodIntentsHint": "普通话 + 方言变体",
                "ec.methodClassifier": "朴素贝叶斯意图分类器",
                "ec.methodClassifierText": "每句话先做归一化（方言词映射为普通话、去掉句首句末语气词），再切成中文单字、二元组与英文单词。多项式朴素贝叶斯把平滑后的词似然与类别先验相乘；运行时用 log-sum-exp 转成聊天里看到的置信度。",
                "ec.methodTrainSize": "训练语句数",
                "ec.methodConfusion": "混淆矩阵",
                "ec.methodPolicy": "Q-Learning 提醒策略",
                "ec.methodPolicyBadge": "表格型强化学习",
                "ec.methodPolicyText": "状态是老人的服药依从性（低 / 中 / 高），六个动作由三个提醒时段与语音 / 家属电话两种渠道组合而成。模拟环境里，老人在偏好时段与偏好渠道更容易确认；每次确认会提升依从性，漏掉会降低。智能体学习哪个动作的长期价值最高。",
                "ec.methodEpisodes": "训练回合",
                "ec.methodSuccessRate": "后 50 回合成功率",
                "ec.methodLastReward": "后 50 回合回报",
                "ec.methodEpsilon": "最终 ε",
                "ec.methodCompare": "贪心策略 vs 随机策略",
                "ec.methodGreedy": "贪心 Q 策略",
                "ec.methodRandom": "随机策略",
                "ec.methodQTable": "学习到的 Q 表",
                "ec.methodQBadge": "状态 × 动作",
                "ec.methodQHint": "颜色越亮表示学到的价值越高，图表下方列出每个状态的最优动作。",
                "ec.methodDialect": "方言归一化",
                "ec.methodVariants": "个变体",
                "ec.methodCanonical": "规范词",
                "ec.methodParticles": "清理语气词",
                "ec.methodCorpus": "离线知识片段",
                "ec.methodTryIt": "试一试分类器",
                "ec.methodTryPlaceholder": "例如：侬好，我药喫过了",
                "ec.methodClassify": "识别",
                "ec.methodNormalized": "归一化文本",
                "ec.methodPerClass": "各意图指标",
                "ec.methodClasses": "个意图",
                "ec.methodClassName": "意图",
                "ec.methodPrecision": "精确率",
                "ec.methodRecall": "召回率",
                "ec.methodF1": "F1",
                "ec.methodSupport": "样本数",
                "ec.methodTopTokens": "最具判别力的词",
                "ec.methodTopTokensHint": "对数似然差",
                "ec.methodOffline": "关于这个离线原型",
                "ec.methodOfflineBadge": "无需联网",
                "ec.methodOfflineText": "模型由 ml/train_eldercare.py 一次性训练并保存在 models/。可执行文件在本地加载；如果模型文件缺失，后端会降级为关键词规则。这是教学原型：健康建议与 SOS 通知用于演示，不能替代专业照护或真实紧急呼叫。",
            },
        },
    };
})();
