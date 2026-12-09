/* ==========================================================================
   pages.js —— 无障碍出行导航助手的业务页面

   页面结构：
   - Navigator：上传街景照片 → CNN 障碍识别；选择起点/终点/画像 → A* 路线；
     地图高亮无障碍路线；逐条语音指引；紧急位置分享；
   - Facilities：坡道、电梯、无障碍卫生间、盲道等设施检索与筛选；
   - History：路线历史（详情/删除）与障碍/紧急分享记录；
   - Method：CNN 结构、训练指标、PCA 基线、A* 代价公式与权重校准。

   平台能力通过 window.AIP 访问；它在 shell.js 中创建，因此本文件只在运行时使用。
   所有模板字符串里禁止出现 ${}（Vue 模板会把它当插值），一律用 + 拼接。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误、未声明变量尽早暴露为异常。

    /* ------------------------------------------------------------------
       一、无障碍偏好：高对比度 / 大字号
       ------------------------------------------------------------------ */
    // ↓ 本地存储键：保存用户对高对比度与大字号的选择。
    const A11Y_KEY = "accessnav_a11y";
    // ↓ 默认关闭：普通用户先看到平台原有配色。
    const A11Y_DEFAULT = {contrast: false, large: false};

    function loadA11y() {
        /* 读取本地偏好；任何异常都回退到默认值，避免隐私模式禁用 localStorage 时崩溃。 */
        // ↓ try 包裹 JSON 解析。
        try {
            // ↓ 读取并解析。
            const raw = JSON.parse(localStorage.getItem(A11Y_KEY) || "{}");
            // ↓ 只取布尔值，防止脏数据污染。
            return {contrast: !!raw.contrast, large: !!raw.large};
        } catch (err) {
            // ↓ 解析失败返回默认。
            return Object.assign({}, A11Y_DEFAULT);
        }
    }

    function saveA11y(prefs) {
        /* 保存偏好；写入失败（例如无痕模式）时静默忽略，不影响当前会话。 */
        // ↓ try 包裹写入。
        try {
            // ↓ 序列化。
            localStorage.setItem(A11Y_KEY, JSON.stringify(prefs));
        } catch (err) {
            // ↓ 忽略存储异常。
            return;
        }
    }

    function applyA11y(prefs) {
        /* 把偏好映射为 <html> 上的类名，由注入的 CSS 统一放大字号与提高对比度。 */
        // ↓ 根元素。
        const root = document.documentElement;
        // ↓ toggle 的第二个参数为 true 时添加类，false 时移除。
        root.classList.toggle("an-contrast", !!prefs.contrast);
        // ↓ 大字号类。
        root.classList.toggle("an-large", !!prefs.large);
        // ↓ 让读屏软件知道语言无关的可访问性设置已变化。
        root.setAttribute("data-a11y", (prefs.contrast ? "contrast " : "") + (prefs.large ? "large" : ""));
    }

    function injectStyles() {
        /* 注入项目专用的小段 CSS：只补充 ui.css 没有的组件，不改平台冻结文件。 */
        // ↓ 已经注入过就不重复创建，避免热重载时样式叠加。
        if (document.getElementById("an-styles")) {
            // ↓ 直接返回。
            return;
        }
        // ↓ 创建 style 元素。
        const style = document.createElement("style");
        // ↓ 设置 id，便于幂等判断。
        style.id = "an-styles";
        // ↓ 逐行注释的 CSS 文本；使用数组拼接，避免任何模板插值风险。
        style.textContent = [
            "/* 画像切换条：横向排列，窄屏自动换行 */",
            ".an-profile-bar { display:flex; flex-wrap:wrap; gap:16px; justify-content:space-between; align-items:flex-start; padding:16px 18px; }",
            "/* 胶囊按钮组：用于画像、无障碍开关、设施类型筛选 */",
            ".an-chips { display:flex; flex-wrap:wrap; gap:8px; }",
            "/* 单个胶囊按钮：继承字体大小，保证大字号模式下同步放大 */",
            ".an-chip { border:1px solid var(--line); background:var(--surface-2); color:var(--ink); border-radius:999px; padding:6px 14px; font-size:13px; cursor:pointer; transition:background 0.15s, border-color 0.15s; }",
            "/* 悬停：边框换成主题色，提示可点击 */",
            ".an-chip:hover { border-color:var(--accent); }",
            "/* 选中态：主题色底 + 白字，保证对比度 */",
            ".an-chip.active { background:var(--accent); border-color:var(--accent); color:#ffffff; }",
            "/* 键盘焦点：高对比度焦点环，方便键盘用户 */",
            ".an-chip:focus-visible { outline:3px solid var(--accent); outline-offset:2px; }",
            "/* 上传拖拽区：虚线边框明确“可放置文件”的语义 */",
            ".an-drop { border:2px dashed var(--line-strong); border-radius:12px; padding:18px 12px; text-align:center; cursor:pointer; background:var(--surface-2); }",
            "/* 悬停时边框变主题色 */",
            ".an-drop:hover { border-color:var(--accent); }",
            "/* 上传图片预览：限制高度，避免把左栏撑得过长 */",
            ".an-preview { display:block; max-width:100%; max-height:220px; margin:10px auto 0; border-radius:10px; border:1px solid var(--line); }",
            "/* 概率行：三列网格（名称 / 条形 / 百分比），对齐更整齐 */",
            ".an-prob-row { display:grid; grid-template-columns:110px 1fr 44px; gap:10px; align-items:center; }",
            "/* 概率条背景 */",
            ".an-prob-bar { height:8px; border-radius:999px; background:var(--surface-2); overflow:hidden; }",
            "/* 概率条填充：宽度由内联样式控制 */",
            ".an-prob-fill { height:100%; border-radius:999px; transition:width 0.4s var(--ease); }",
            "/* 步骤行：序号 + 文本 + 朗读按钮 */",
            ".an-step { display:flex; gap:12px; align-items:flex-start; padding:12px 0; border-bottom:1px solid var(--line); }",
            "/* 最后一条不画分割线 */",
            ".an-step:last-child { border-bottom:0; }",
            "/* 步骤序号：圆形徽标，颜色与主题一致 */",
            ".an-step-num { width:26px; height:26px; border-radius:50%; background:var(--accent-soft); color:var(--accent-deep); display:flex; align-items:center; justify-content:center; font-size:12px; font-weight:600; flex:none; }",
            "/* 分享文本：保留换行，等宽感更接近短信内容 */",
            ".an-share { white-space:pre-wrap; background:var(--surface-2); border:1px solid var(--line); border-radius:10px; padding:12px; font-size:13px; line-height:1.55; }",
            "/* 图例：小圆点 + 说明 */",
            ".an-legend { display:flex; flex-wrap:wrap; gap:14px; font-size:12px; color:var(--muted); margin-top:10px; }",
            "/* 图例圆点 */",
            ".an-dot { width:10px; height:10px; border-radius:50%; display:inline-block; margin-right:6px; }",
            "/* 错误提示：红底红字，配合 role=alert 让读屏软件立即播报 */",
            ".an-alert { border:1px solid var(--danger); background:var(--danger-soft); color:var(--danger); padding:10px 12px; border-radius:10px; font-size:13px; }",
            "/* 混淆矩阵单元格：居中，数字用等宽字体 */",
            ".an-cm td, .an-cm th { text-align:center; font-variant-numeric:tabular-nums; }",
            "/* 高对比度模式：覆盖设计令牌，黑底白字 + 亮绿强调色 */",
            "html.an-contrast { --bg:#000000; --surface:#0b0b0b; --surface-2:#161616; --ink:#ffffff; --muted:#e8e8e8; --faint:#c9c9c9; --line:#4d4d4d; --line-strong:#808080; --accent:#00e09a; --accent-deep:#00b87e; --accent-soft:#063b2c; }",
            "/* 高对比度下卡片边框加深，避免黑底上看不清边界 */",
            "html.an-contrast .card { border-color:#5c5c5c; }",
            "/* 高对比度下主按钮文字改为深色，保证亮底上的可读性 */",
            "html.an-contrast .btn-primary { color:#001b12; }",
            "/* 大字号模式：根字号放大，影响 rem 单位（平台外壳） */",
            "html.an-large { font-size:19px; }",
            "/* 大字号下页面基础字号提高，正文与说明同步放大 */",
            "html.an-large .page { font-size:17px; }",
            "/* 大字号下标题再放大一档 */",
            "html.an-large .page-title { font-size:34px; }",
            "/* 大字号下次级说明也保持可读 */",
            "html.an-large .page-sub { font-size:16px; }",
            "/* 大字号下卡片标题放大 */",
            "html.an-large .page .card-title { font-size:16px; }",
            "/* 大字号下的小号文字不得低于 15px */",
            "html.an-large .page .small, html.an-large .page .hint, html.an-large .page .label { font-size:15px; }",
            "/* 大字号下徽标同步放大，避免与正文比例失衡 */",
            "html.an-large .page .badge { font-size:13px; }",
            "/* 大字号下表单控件同步放大，方便触屏与低视力用户 */",
            "html.an-large .page .btn, html.an-large .page .input, html.an-large .page .select, html.an-large .page .textarea { font-size:16px; }",
            "/* 大字号下正文行高略增，减少串行 */",
            "html.an-large .page .small { line-height:1.6; }",
            "/* 小屏：两栏布局改为单栏，避免地图被挤压 */",
            "@media (max-width: 980px) { .an-profile-bar { flex-direction:column; } }"
        ].join("\n");
        // ↓ 挂到 head。
        document.head.appendChild(style);
    }

    // ↓ 模块加载时立刻注入样式并应用已保存的偏好。
    injectStyles();
    // ↓ 应用偏好。
    applyA11y(loadA11y());

    /* ------------------------------------------------------------------
       二、通用小工具
       ------------------------------------------------------------------ */
    function nodeName(node, locale) {
        /* 返回节点的本地化名称；节点缺失时给出占位符。 */
        // ↓ 防御空值。
        if (!node) {
            // ↓ 占位。
            return "—";
        }
        // ↓ 中文优先 name_zh。
        return locale === "zh" ? (node.name_zh || node.name_en || node.id) : (node.name_en || node.name_zh || node.id);
    }

    function hazardClass(level) {
        /* 把风险等级映射到平台的徽标样式。 */
        // ↓ 高 → 危险。
        if (level === "high") {
            // ↓ 返回。
            return "badge-danger";
        }
        // ↓ 中 → 警告。
        if (level === "medium") {
            // ↓ 返回。
            return "badge-warning";
        }
        // ↓ 其它 → 信息。
        return "badge-info";
    }

    function speakText(text, locale) {
        /* 用浏览器内置 SpeechSynthesis 朗读文本，完全离线。 */
        // ↓ 空文本直接返回 false。
        if (!text) {
            // ↓ 未朗读。
            return false;
        }
        // ↓ 浏览器不支持时提示用户。
        if (!("speechSynthesis" in window)) {
            // ↓ 提示（AIP 此时一定存在，因为组件已挂载）。
            window.AIP.toast(window.AIP.t("an.voiceUnsupported"), "error");
            // ↓ 返回。
            return false;
        }
        // ↓ 先取消上一条，避免两段语音重叠。
        window.speechSynthesis.cancel();
        // ↓ 创建朗读对象。
        const utter = new window.SpeechSynthesisUtterance(text);
        // ↓ 按界面语言选择语音；zh-CN 与 en-US 是系统最常见的中英文语音。
        utter.lang = locale === "zh" ? "zh-CN" : "en-US";
        // ↓ 略慢于默认速度，方便听清街道名。
        utter.rate = 0.92;
        // ↓ 正常音高。
        utter.pitch = 1.0;
        // ↓ 开始朗读。
        window.speechSynthesis.speak(utter);
        // ↓ 成功。
        return true;
    }

    function stopSpeech() {
        /* 立即停止所有朗读。 */
        // ↓ 特性检测，避免旧浏览器报错。
        if ("speechSynthesis" in window) {
            // ↓ 取消队列。
            window.speechSynthesis.cancel();
        }
    }

    /* ------------------------------------------------------------------
       三、Navigator：检测 + 路线 + 地图 + 语音 + 紧急分享
       ------------------------------------------------------------------ */
    const NavigatorView = {
        // ↓ 组件名：Vue 调试工具中显示。
        name: "AccessNavigator",
        // ↓ 模板：所有区块都带中文注释（HTML 注释放在标签外）。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、副标题、停止朗读与刷新 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('an.navigator') }}</h1>
            <p class="page-sub">{{ t('an.navigatorSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="stopVoice"><Icon name="x" :size="15" /> {{ t('an.stopVoice') }}</button>
            <button class="btn btn-ghost" @click="reloadAll"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 画像与无障碍偏好：画像改变路由与界面，开关改变对比度与字号 -->
        <section class="card an-profile-bar" aria-label="profile and accessibility">
          <div>
            <div class="label">{{ t('an.profile') }}</div>
            <div class="an-chips mt-8">
              <button class="an-chip" :class="{ active: profile === 'wheelchair' }" :aria-pressed="profile === 'wheelchair'" @click="setProfile('wheelchair')">{{ t('an.profileWheelchair') }}</button>
              <button class="an-chip" :class="{ active: profile === 'low_vision' }" :aria-pressed="profile === 'low_vision'" @click="setProfile('low_vision')">{{ t('an.profileLowVision') }}</button>
            </div>
            <p class="hint mt-8" style="margin-bottom:0;">{{ profile === 'wheelchair' ? t('an.profileWheelchairHint') : t('an.profileLowVisionHint') }}</p>
          </div>
          <div>
            <div class="label">{{ t('an.accessibility') }}</div>
            <div class="an-chips mt-8">
              <button class="an-chip" :class="{ active: a11y.contrast }" :aria-pressed="a11y.contrast" @click="toggleContrast">{{ t('an.highContrast') }}</button>
              <button class="an-chip" :class="{ active: a11y.large }" :aria-pressed="a11y.large" @click="toggleLarge">{{ t('an.largeText') }}</button>
            </div>
            <p class="hint mt-8" style="margin-bottom:0;">{{ t('an.a11yHint') }}</p>
          </div>
        </section>

        <div class="split mt-16">
          <!-- ↓ 左栏：照片检测、路线表单、紧急分享 -->
          <div class="stack">
            <!-- ↓ 照片上传与检测 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('an.photoTitle') }}</div>
                <span class="badge" :class="modelReady ? 'badge-success' : 'badge-warning'">{{ modelReady ? t('an.modelReady') : t('an.modelFallback') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 上传中：显示加载态，避免重复点击 -->
                <div v-if="uploading" class="empty" style="padding:24px;">
                  <span class="btn-spinner"></span>
                  <div class="empty-text">{{ t('an.uploading') }}</div>
                </div>
                <template v-else>
                  <!-- ↓ 可点击 / 可键盘触发的上传区 -->
                  <div class="an-drop" role="button" tabindex="0" :aria-label="t('an.chooseFile')" @click="triggerFile" @keydown.enter.prevent="triggerFile" @keydown.space.prevent="triggerFile">
                    <Icon name="upload" :size="26" />
                    <div class="strong mt-8">{{ t('an.chooseFile') }}</div>
                    <div class="hint">{{ t('an.uploadHint') }}</div>
                  </div>
                  <!-- ↓ 隐藏的原生文件输入：由上传区代理点击 -->
                  <input ref="file" type="file" accept="image/*" style="display:none" @change="onFile" />
                  <div class="row between mt-8">
                    <button class="btn btn-ghost btn-sm" @click="useSamplePhoto"><Icon name="spark" :size="14" /> {{ t('an.useSample') }}</button>
                    <span v-if="imageName" class="faint small mono">{{ imageName }}</span>
                  </div>
                  <!-- ↓ 图片预览：地址带令牌，img 才能通过鉴权 -->
                  <img v-if="previewUrl" :src="previewUrl" class="an-preview" :alt="imageName || t('an.photoTitle')" />
                  <!-- ↓ 检测错误 -->
                  <div v-if="detectError" class="an-alert mt-8" role="alert">{{ detectError }}</div>
                  <!-- ↓ 检测按钮：未上传或检测中时禁用 -->
                  <button class="btn btn-primary mt-8" style="width:100%;" :disabled="!storedName || detecting" @click="detect">
                    <span v-if="detecting" class="btn-spinner"></span>
                    <Icon v-else name="search" :size="15" />
                    <span>{{ detecting ? t('an.detecting') : t('an.detect') }}</span>
                  </button>
                  <!-- ↓ 空状态提示 -->
                  <p v-if="!storedName" class="hint mt-8" style="margin-bottom:0;">{{ t('an.detectEmpty') }}</p>
                </template>
              </div>
            </section>

            <!-- ↓ 检测结果：类别、置信度、全部概率、建议、知识库依据 -->
            <section v-if="detection" class="card">
              <div class="card-head">
                <div class="card-title">{{ t('an.detectedAs') }}</div>
                <span class="badge" :class="detection.hazard ? 'badge-danger' : 'badge-success'">{{ locale === 'zh' ? detection.label_info.label_zh : detection.label_info.label_en }}</span>
              </div>
              <div class="card-body">
                <div class="row between">
                  <span class="stat-label">{{ t('an.confidence') }}</span>
                  <span class="mono strong">{{ Math.round(detection.confidence * 100) }}%</span>
                </div>
                <!-- ↓ 置信度条：颜色使用类别自身颜色，帮助快速识别风险等级 -->
                <div class="bar mt-8"><div class="bar-fill" :style="{ width: Math.round(detection.confidence * 100) + '%', background: detection.label_info.color }"></div></div>
                <div class="label mt-16">{{ t('an.probabilities') }}</div>
                <div class="stack" style="gap:8px;">
                  <div v-for="p in detection.probabilities" :key="p.key" class="an-prob-row">
                    <span class="small">{{ locale === 'zh' ? p.label_zh : p.label_en }}</span>
                    <div class="an-prob-bar"><div class="an-prob-fill" :style="{ width: Math.round(p.prob * 100) + '%', background: detection.label_info.color }"></div></div>
                    <span class="mono small faint right">{{ Math.round(p.prob * 100) }}%</span>
                  </div>
                </div>
                <div class="label mt-16">{{ t('an.advice') }}</div>
                <p class="small" style="margin:0 0 8px;">{{ locale === 'zh' ? detection.advice_zh : detection.advice_en }}</p>
                <button class="btn btn-sm btn-ghost" @click="speakAdvice"><Icon name="play" :size="14" /> {{ t('an.speakAdvice') }}</button>
                <!-- ↓ 离线知识库召回的原文片段 -->
                <template v-if="detection.evidence && detection.evidence.length">
                  <div class="label mt-16">{{ t('an.evidence') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="(e, i) in detection.evidence" :key="i" class="small muted" style="border-left:2px solid var(--line-strong);padding-left:8px;">{{ e.text }}</div>
                  </div>
                </template>
              </div>
            </section>

            <!-- ↓ 路线表单 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('an.routeTitle') }}</div>
                <span class="badge badge-accent">{{ profile === 'wheelchair' ? t('an.profileWheelchair') : t('an.profileLowVision') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label" for="an-start">{{ t('an.start') }}</label>
                    <select id="an-start" class="select" v-model="start">
                      <option v-for="n in nodes" :key="n.id" :value="n.id">{{ locale === 'zh' ? n.name_zh : n.name_en }}</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label" for="an-goal">{{ t('an.goal') }}</label>
                    <select id="an-goal" class="select" v-model="goal">
                      <option v-for="n in nodes" :key="n.id" :value="n.id">{{ locale === 'zh' ? n.name_zh : n.name_en }}</option>
                    </select>
                  </div>
                </div>
                <!-- ↓ 规划错误（例如无无障碍路线） -->
                <div v-if="routeError" class="an-alert" role="alert">{{ routeError }}</div>
                <button class="btn btn-primary" style="width:100%;" :disabled="routing || start === goal" @click="planRoute">
                  <span v-if="routing" class="btn-spinner"></span>
                  <Icon v-else name="send" :size="15" />
                  <span>{{ routing ? t('an.planning') : t('an.plan') }}</span>
                </button>
                <div class="label mt-16">{{ t('an.sampleRoutes') }}</div>
                <div class="an-chips">
                  <button v-for="s in samples" :key="s.key" class="an-chip" @click="applySample(s)">{{ locale === 'zh' ? s.title_zh : s.title_en }}</button>
                </div>
              </div>
            </section>

            <!-- ↓ 紧急位置分享 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('an.emergencyTitle') }}</div>
                <span class="badge badge-warning">{{ t('an.emergencyShort') }}</span>
              </div>
              <div class="card-body">
                <div class="field">
                  <label class="label" for="an-landmark">{{ t('an.landmark') }}</label>
                  <select id="an-landmark" class="select" v-model="emergencyNode">
                    <option v-for="n in nodes" :key="n.id" :value="n.id">{{ locale === 'zh' ? n.name_zh : n.name_en }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label" for="an-note">{{ t('an.note') }}</label>
                  <textarea id="an-note" class="textarea" rows="2" v-model="emergencyNote" :placeholder="t('an.notePlaceholder')"></textarea>
                </div>
                <div v-if="emergencyError" class="an-alert" role="alert">{{ emergencyError }}</div>
                <button class="btn btn-danger" style="width:100%;" :disabled="sharing" @click="shareEmergency">
                  <span v-if="sharing" class="btn-spinner"></span>
                  <Icon v-else name="alert" :size="15" />
                  <span>{{ sharing ? t('an.sharing') : t('an.shareLocation') }}</span>
                </button>
                <!-- ↓ 分享结果：可复制、可朗读 -->
                <div v-if="emergency" class="mt-16">
                  <div class="label">{{ t('an.shareReady') }}</div>
                  <div class="an-share">{{ locale === 'zh' ? emergency.share_zh : emergency.share_en }}</div>
                  <div class="row mt-8">
                    <button class="btn btn-sm btn-ghost" @click="copyShare"><Icon name="copy" :size="14" /> {{ t('an.copyShare') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="speakShare"><Icon name="play" :size="14" /> {{ t('an.speakShare') }}</button>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：地图与逐步指引 -->
          <div class="stack">
            <!-- ↓ 路线地图 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('an.mapTitle') }}</div>
                <span class="badge">{{ mapData ? (locale === 'zh' ? mapData.city_zh : mapData.city_en) : t('common.loading') }}</span>
              </div>
              <div class="card-body">
                <div v-if="mapLoading" class="empty" style="padding:32px;"><span class="btn-spinner"></span><div class="empty-text">{{ t('common.loading') }}</div></div>
                <div v-else-if="mapError" class="an-alert" role="alert">{{ mapError }}</div>
                <template v-else>
                  <!-- ↓ ECharts 容器：由 renderMap 初始化 -->
                  <div ref="map" class="chart lg" role="img" :aria-label="t('an.mapHint')"></div>
                  <div class="an-legend">
                    <span><span class="an-dot" :style="{ background: accent }"></span>{{ t('an.legendRoute') }}</span>
                    <span><span class="an-dot" style="background:#b3261e"></span>{{ t('an.legendBlocked') }}</span>
                    <span><span class="an-dot" style="background:#94a3b8"></span>{{ t('an.legendNode') }}</span>
                  </div>
                  <!-- ↓ 选中节点详情：可设为起点或终点 -->
                  <div v-if="selectedNode" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <div class="strong">{{ locale === 'zh' ? selectedNode.name_zh : selectedNode.name_en }}</div>
                        <span class="badge badge-accent">{{ selectedNode.kind }}</span>
                      </div>
                      <p class="small muted" style="margin:6px 0;">{{ locale === 'zh' ? selectedNode.note_zh : selectedNode.note_en }}</p>
                      <div class="an-chips" v-if="selectedNode.tags && selectedNode.tags.length">
                        <span v-for="tag in selectedNode.tags" :key="tag" class="badge">{{ tag }}</span>
                      </div>
                      <div class="label mt-8">{{ t('an.facilitiesHere') }}</div>
                      <div v-if="nodeFacilities.length === 0" class="small faint">{{ t('an.noFacilities') }}</div>
                      <div v-else class="stack" style="gap:4px;">
                        <div v-for="f in nodeFacilities" :key="f.id" class="small">• {{ locale === 'zh' ? f.name_zh : f.name_en }}</div>
                      </div>
                      <div class="row mt-8">
                        <button class="btn btn-sm btn-ghost" @click="setStart(selectedNode.id)">{{ t('an.setStart') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="setGoal(selectedNode.id)">{{ t('an.setGoal') }}</button>
                      </div>
                    </div>
                  </div>
                </template>
              </div>
            </section>

            <!-- ↓ 逐步指引 -->
            <section v-if="route" class="card">
              <div class="card-head">
                <div class="card-title">{{ t('an.steps') }}</div>
                <div class="row">
                  <button class="btn btn-sm btn-ghost" @click="speakAllSteps"><Icon name="play" :size="14" /> {{ t('an.speakAll') }}</button>
                  <button class="btn btn-sm btn-ghost" @click="stopVoice"><Icon name="x" :size="14" /> {{ t('an.stopVoice') }}</button>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 关键指标 -->
                <div class="grid grid-4">
                  <div>
                    <div class="stat-label">{{ t('an.distance') }}</div>
                    <div class="stat-value" style="font-size:20px;">{{ route.distance }} <span class="small faint">m</span></div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('an.minutes') }}</div>
                    <div class="stat-value" style="font-size:20px;">{{ route.minutes }} <span class="small faint">min</span></div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('an.hazards') }}</div>
                    <div class="stat-value" style="font-size:20px;">{{ hazardCount }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('an.profileStat') }}</div>
                    <div class="stat-value" style="font-size:16px;">{{ locale === 'zh' ? route.profile_label.zh : route.profile_label.en }}</div>
                  </div>
                </div>
                <p class="small muted mt-8">{{ locale === 'zh' ? route.summary_zh : route.summary_en }}</p>
                <!-- ↓ 硬约束说明：排除了哪些台阶/陡坡 -->
                <div class="an-chips mt-8" v-if="route.constraints && route.constraints.length">
                  <span v-for="c in route.constraints" :key="c.key" class="badge badge-warning">{{ locale === 'zh' ? c.zh : c.en }}</span>
                </div>
                <!-- ↓ 步骤列表 -->
                <div class="mt-16">
                  <div v-for="s in route.steps" :key="s.index" class="an-step">
                    <span class="an-step-num">{{ s.index }}</span>
                    <div style="flex:1;">
                      <div class="small">{{ locale === 'zh' ? s.instruction_zh : s.instruction_en }}</div>
                      <div class="row" style="gap:6px;flex-wrap:wrap;margin-top:4px;">
                        <span v-if="s.distance" class="badge">{{ s.distance }} m</span>
                        <span v-if="s.minutes" class="badge">{{ s.minutes }} min</span>
                        <span v-if="s.tactile" class="badge badge-success">{{ t('an.tactile') }}</span>
                        <span v-if="s.lift" class="badge badge-success">{{ t('an.lift') }}</span>
                        <span v-for="(h, i) in s.hazards" :key="i" class="badge" :class="hazardClass(h.level)">{{ locale === 'zh' ? h.zh : h.en }}</span>
                      </div>
                    </div>
                    <button class="btn btn-sm btn-ghost" :aria-label="t('an.speak')" @click="speakStep(s)"><Icon name="play" :size="14" /></button>
                  </div>
                </div>
                <!-- ↓ 终点设施 -->
                <div v-if="route.facilities_at_goal && route.facilities_at_goal.length" class="mt-16">
                  <div class="label">{{ t('an.facilitiesAtGoal') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="f in route.facilities_at_goal" :key="f.id" class="small">
                      <span class="badge badge-accent">{{ f.type }}</span>
                      {{ locale === 'zh' ? f.name_zh : f.name_en }} · {{ locale === 'zh' ? f.detail_zh : f.detail_en }}
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 空状态：还没有规划路线 -->
            <div v-else class="card">
              <div class="empty" style="padding:48px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="activity" :size="26" /></div>
                <div class="empty-title">{{ t('an.routeEmpty') }}</div>
                <div class="empty-text">{{ t('an.routeEmptyText') }}</div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 初始数据。
        data() {
            return {
                // ↓ 平台对象：模板中可直接访问，避免每个方法都写 window.AIP。
                AIP: window.AIP,
                // ↓ 当前画像。
                profile: "wheelchair",
                // ↓ 无障碍偏好。
                a11y: loadA11y(),
                // ↓ 地图数据。
                mapData: null,
                // ↓ 地图加载中。
                mapLoading: true,
                // ↓ 地图错误。
                mapError: "",
                // ↓ 全部设施：用于节点详情。
                allFacilities: [],
                // ↓ 起点。
                start: "main_gate",
                // ↓ 终点。
                goal: "clinic_door",
                // ↓ 规划中。
                routing: false,
                // ↓ 规划结果。
                route: null,
                // ↓ 规划错误。
                routeError: "",
                // ↓ 上传中。
                uploading: false,
                // ↓ 检测中。
                detecting: false,
                // ↓ 原始文件名。
                imageName: "",
                // ↓ 服务器存储名。
                storedName: "",
                // ↓ 预览地址（带令牌）。
                previewUrl: "",
                // ↓ 检测结果。
                detection: null,
                // ↓ 检测错误。
                detectError: "",
                // ↓ 紧急分享地标。
                emergencyNode: "main_gate",
                // ↓ 紧急备注。
                emergencyNote: "",
                // ↓ 分享中。
                sharing: false,
                // ↓ 分享结果。
                emergency: null,
                // ↓ 分享错误。
                emergencyError: "",
                // ↓ 示例路线。
                samples: [],
                // ↓ 选中的地图节点。
                selectedNode: null,
                // ↓ ECharts 实例。
                chart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                /* 当前界面语言；切换语言时组件会自动重渲染。 */
                // ↓ 读取平台状态。
                return window.AIP.state.locale;
            },
            t() {
                /* 平台翻译函数。 */
                // ↓ 直接返回引用。
                return window.AIP.t;
            },
            accent() {
                /* 当前主题色：用于地图路线与图例。 */
                // ↓ 平台函数读取 CSS 变量。
                return window.AIP.accent();
            },
            nodes() {
                /* 地图节点列表；未加载时返回空数组，模板可安全遍历。 */
                // ↓ 防御空值。
                return (this.mapData && this.mapData.nodes) || [];
            },
            modelReady() {
                /* CNN 是否成功加载。 */
                // ↓ 从地图响应读取。
                return !!(this.mapData && this.mapData.model_ready);
            },
            nodeFacilities() {
                /* 当前选中节点的设施。 */
                // ↓ 未选中返回空。
                if (!this.selectedNode) {
                    // ↓ 空数组。
                    return [];
                }
                // ↓ 过滤同节点设施。
                return this.allFacilities.filter((f) => f.node_id === this.selectedNode.id);
            },
            hazardCount() {
                /* 路线中的风险条目数量（不含正向提示）。 */
                // ↓ 无路线返回 0。
                if (!this.route) {
                    // ↓ 返回。
                    return 0;
                }
                // ↓ 过滤并计数。
                return (this.route.hazards || []).filter((h) => h.level !== "info").length;
            },
        },
        // ↓ 挂载后加载数据。
        mounted() {
            // ↓ 应用偏好：从其它页面返回时保持用户选择。
            applyA11y(this.a11y);
            // ↓ 加载地图并渲染。
            this.loadMap();
            // ↓ 加载设施。
            this.loadFacilities();
            // ↓ 加载示例路线。
            this.loadSamples();
        },
        // ↓ 卸载时释放图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 有实例才销毁。
            if (this.chart) {
                // ↓ 销毁。
                this.chart.dispose();
                // ↓ 清空引用。
                this.chart = null;
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板的辅助函数。
            hazardClass: hazardClass,
            // ↓ 停止语音。
            stopVoice() {
                /* 停止当前朗读。 */
                // ↓ 调用全局函数。
                stopSpeech();
            },
            // ↓ 重新加载地图、设施与示例。
            reloadAll() {
                /* 刷新按钮：三个数据源一起重新拉取。 */
                // ↓ 地图。
                this.loadMap();
                // ↓ 设施。
                this.loadFacilities();
                // ↓ 示例。
                this.loadSamples();
            },
            // ↓ 切换画像。
            setProfile(profile) {
                /* 切换轮椅 / 低视力：会改变路由代价与界面可读性。 */
                // ↓ 保存画像。
                this.profile = profile;
                // ↓ 低视力画像自动开启大字号与高对比度，用户仍可手动关闭。
                if (profile === "low_vision") {
                    // ↓ 合并偏好。
                    this.a11y = {contrast: true, large: true};
                    // ↓ 持久化。
                    saveA11y(this.a11y);
                    // ↓ 应用。
                    applyA11y(this.a11y);
                }
                // ↓ 已有路线则按新画像重新规划，保证界面与画像一致。
                if (this.route) {
                    // ↓ 重新规划。
                    this.planRoute();
                }
            },
            // ↓ 高对比度开关。
            toggleContrast() {
                /* 切换高对比度并持久化。 */
                // ↓ 取反。
                this.a11y = {contrast: !this.a11y.contrast, large: this.a11y.large};
                // ↓ 保存。
                saveA11y(this.a11y);
                // ↓ 应用。
                applyA11y(this.a11y);
            },
            // ↓ 大字号开关。
            toggleLarge() {
                /* 切换大字号并持久化。 */
                // ↓ 取反。
                this.a11y = {contrast: this.a11y.contrast, large: !this.a11y.large};
                // ↓ 保存。
                saveA11y(this.a11y);
                // ↓ 应用。
                applyA11y(this.a11y);
            },
            // ↓ 加载地图。
            async loadMap() {
                /* 拉取节点、边、设施类型与模型状态，并绘制地图。 */
                // ↓ 进入加载态。
                this.mapLoading = true;
                // ↓ 清除旧错误。
                this.mapError = "";
                // ↓ try 捕获网络错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/map");
                    // ↓ 保存。
                    this.mapData = data;
                    // ↓ 第一次加载时把起点终点设为示例中的有效节点。
                    if (!data.nodes.some((n) => n.id === this.start)) {
                        // ↓ 回退到第一个节点。
                        this.start = data.nodes.length ? data.nodes[0].id : "";
                    }
                    // ↓ 终点同样校验。
                    if (!data.nodes.some((n) => n.id === this.goal)) {
                        // ↓ 回退。
                        this.goal = data.nodes.length ? data.nodes[0].id : "";
                    }
                    // ↓ DOM 更新后绘图。
                    this.$nextTick(this.renderMap);
                } catch (err) {
                    // ↓ 保存错误文案。
                    this.mapError = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.mapLoading = false;
                }
            },
            // ↓ 加载设施。
            async loadFacilities() {
                /* 一次性拉取全部设施，节点详情与终点设施都复用这份数据。 */
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/facilities");
                    // ↓ 保存。
                    this.allFacilities = data.items || [];
                } catch (err) {
                    // ↓ 设施失败不影响主流程，只清空。
                    this.allFacilities = [];
                }
            },
            // ↓ 加载示例路线。
            async loadSamples() {
                /* 拉取示例路线，点击后一键填充表单。 */
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/samples");
                    // ↓ 保存。
                    this.samples = data.routes || [];
                } catch (err) {
                    // ↓ 忽略：示例只是便利功能。
                    this.samples = [];
                }
            },
            // ↓ 代理文件选择。
            triggerFile() {
                /* 触发隐藏的 file input。 */
                // ↓ 引用存在才点击。
                if (this.$refs.file) {
                    // ↓ 打开系统文件选择器。
                    this.$refs.file.click();
                }
            },
            // ↓ 文件选择回调。
            onFile(event) {
                /* 校验类型与大小后上传。 */
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 重置输入，允许再次选择同一个文件。
                event.target.value = "";
                // ↓ 未选择。
                if (!file) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 类型校验：必须是图片。
                if (file.type.indexOf("image/") !== 0) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("an.badImage"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 大小校验：平台上限 20 MB。
                if (file.size > 20 * 1024 * 1024) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("an.badImage"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 上传。
                this.uploadFile(file);
            },
            // ↓ 上传文件。
            async uploadFile(file) {
                /* 调用平台上传接口，拿到 stored_name 后生成带令牌的预览地址。 */
                // ↓ 进入上传态。
                this.uploading = true;
                // ↓ 清除旧结果。
                this.detectError = "";
                // ↓ 清除旧检测。
                this.detection = null;
                // ↓ try 捕获错误。
                try {
                    // ↓ 上传。
                    const data = await window.AIP.api.upload(file);
                    // ↓ 保存存储名。
                    this.storedName = data.stored_name;
                    // ↓ 保存原始名。
                    this.imageName = data.original_name || file.name;
                    // ↓ 生成带令牌的预览地址。
                    this.previewUrl = window.AIP.fileUrl(data.stored_name);
                    // ↓ 提示成功。
                    window.AIP.toast(window.AIP.t("common.upload"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束上传态。
                    this.uploading = false;
                }
            },
            // ↓ 使用内置示例照片。
            async useSamplePhoto() {
                /* 从后端读取训练脚本生成的施工街景，作为 File 上传。 */
                // ↓ try 捕获错误。
                try {
                    // ↓ 原始响应。
                    const response = await window.AIP.api.request("/api/domain/sample-photo", {raw: true});
                    // ↓ 转 Blob。
                    const blob = await response.blob();
                    // ↓ 构造 File（浏览器支持 File 构造器；旧 Edge 会抛错，已由 try 兜底）。
                    const file = new File([blob], "sample_street.png", {type: "image/png"});
                    // ↓ 走统一上传流程。
                    await this.uploadFile(file);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 执行检测。
            async detect() {
                /* 把 stored_name 交给后端 CNN，返回类别、概率与建议。 */
                // ↓ 没有文件不执行。
                if (!this.storedName || this.detecting) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 进入检测态。
                this.detecting = true;
                // ↓ 清除错误。
                this.detectError = "";
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/detect", {stored_name: this.storedName});
                    // ↓ 保存结果。
                    this.detection = data;
                    // ↓ 提示完成。
                    window.AIP.toast(window.AIP.t("an.detectedAs") + " " + (this.locale === "zh" ? data.label_info.label_zh : data.label_info.label_en), "success");
                } catch (err) {
                    // ↓ 错误文案。
                    this.detectError = err.message;
                } finally {
                    // ↓ 结束检测态。
                    this.detecting = false;
                }
            },
            // ↓ 朗读检测建议。
            speakAdvice() {
                /* 按当前语言朗读安全建议。 */
                // ↓ 防御空值。
                if (!this.detection) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 选择语言。
                const text = this.locale === "zh" ? this.detection.advice_zh : this.detection.advice_en;
                // ↓ 朗读。
                speakText(text, this.locale);
            },
            // ↓ 规划路线。
            async planRoute() {
                /* 提交起点、终点与画像，成功后重绘地图并保存历史。 */
                // ↓ 防止重复提交。
                if (this.routing) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 清除旧错误。
                this.routeError = "";
                // ↓ 进入规划态。
                this.routing = true;
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/route", {
                        start: this.start,
                        goal: this.goal,
                        profile: this.profile,
                    });
                    // ↓ 保存结果。
                    this.route = data;
                    // ↓ 重绘地图（高亮新路线）。
                    this.$nextTick(this.renderMap);
                    // ↓ 提示成功。
                    window.AIP.toast(window.AIP.t("an.plan") + " ✓", "success");
                } catch (err) {
                    // ↓ 保存错误。
                    this.routeError = err.message;
                } finally {
                    // ↓ 结束规划态。
                    this.routing = false;
                }
            },
            // ↓ 应用示例路线。
            applySample(sample) {
                /* 点击示例：填充起点/终点/画像并立即规划。 */
                // ↓ 起点。
                this.start = sample.start;
                // ↓ 终点。
                this.goal = sample.goal;
                // ↓ 画像。
                this.profile = sample.profile;
                // ↓ 规划。
                this.planRoute();
            },
            // ↓ 设置起点。
            setStart(nodeId) {
                /* 从地图选中节点设为起点。 */
                // ↓ 赋值。
                this.start = nodeId;
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("an.setStart") + ": " + nodeName(this.selectedNode, this.locale), "info");
            },
            // ↓ 设置终点。
            setGoal(nodeId) {
                /* 从地图选中节点设为终点。 */
                // ↓ 赋值。
                this.goal = nodeId;
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("an.setGoal") + ": " + nodeName(this.selectedNode, this.locale), "info");
            },
            // ↓ 朗读单个步骤。
            speakStep(step) {
                /* 按语言朗读一条指引。 */
                // ↓ 选择文本。
                const text = this.locale === "zh" ? step.instruction_zh : step.instruction_en;
                // ↓ 朗读。
                speakText(text, this.locale);
            },
            // ↓ 朗读全部步骤。
            speakAllSteps() {
                /* 先播报摘要，再依次朗读每一步。 */
                // ↓ 无路线直接结束。
                if (!this.route) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 摘要。
                const summary = this.locale === "zh" ? this.route.summary_zh : this.route.summary_en;
                // ↓ 逐条指引。
                const steps = this.route.steps.map((s) => (this.locale === "zh" ? s.instruction_zh : s.instruction_en));
                // ↓ 用句号连接，朗读更自然。
                speakText(summary + " " + steps.join(" "), this.locale);
            },
            // ↓ 分享紧急位置。
            async shareEmergency() {
                /* 提交地标与备注，后端返回可朗读的分享文本。 */
                // ↓ 防止重复。
                if (this.sharing) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 进入分享态。
                this.sharing = true;
                // ↓ 清除旧错误。
                this.emergencyError = "";
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/alerts", {
                        kind: "emergency",
                        node_id: this.emergencyNode,
                        note: this.emergencyNote,
                    });
                    // ↓ 保存结果。
                    this.emergency = data;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("an.shareReady"), "success");
                } catch (err) {
                    // ↓ 保存错误。
                    this.emergencyError = err.message;
                } finally {
                    // ↓ 结束分享态。
                    this.sharing = false;
                }
            },
            // ↓ 复制分享文本。
            copyShare() {
                /* 复制当前语言的分享文本到剪贴板。 */
                // ↓ 防御空值。
                if (!this.emergency) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 选择文本。
                const text = this.locale === "zh" ? this.emergency.share_zh : this.emergency.share_en;
                // ↓ 平台复制函数会给出提示。
                window.AIP.copy(text);
            },
            // ↓ 朗读分享文本。
            speakShare() {
                /* 朗读当前语言的分享文本。 */
                // ↓ 防御空值。
                if (!this.emergency) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 选择文本。
                const text = this.locale === "zh" ? this.emergency.share_zh : this.emergency.share_en;
                // ↓ 朗读。
                speakText(text, this.locale);
            },
            // ↓ 绘制地图。
            renderMap() {
                /* 用 ECharts graph 的固定布局绘制 24 个节点与 33 条边，并高亮路线。 */
                // ↓ 容器或数据缺失则跳过。
                if (!this.$refs.map || !this.mapData) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 节点列表。
                const nodes = this.mapData.nodes || [];
                // ↓ 边列表。
                const edges = this.mapData.edges || [];
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 高对比度模式下地图文字与底色线需要换成亮色，保证黑底可读。
                const contrastMode = document.documentElement.classList.contains("an-contrast");
                // ↓ 地图标签颜色。
                const labelColor = contrastMode ? "#ffffff" : "#64748b";
                // ↓ 普通路段颜色。
                const baseLineColor = contrastMode ? "#8a8a8a" : "#d6d2c8";
                // ↓ 路线节点集合。
                const onRoute = {};
                // ↓ 路线边集合（用两端排序键）。
                const routeEdges = {};
                // ↓ 有路线时填充。
                if (this.route && this.route.path) {
                    // ↓ 逐个节点。
                    this.route.path.forEach((id) => {
                        // ↓ 标记。
                        onRoute[id] = true;
                    });
                    // ↓ 逐段边。
                    for (let i = 0; i < this.route.path.length - 1; i += 1) {
                        // ↓ 两端。
                        const a = this.route.path[i];
                        // ↓ 另一端。
                        const b = this.route.path[i + 1];
                        // ↓ 排序键。
                        routeEdges[a + "|" + b] = true;
                        // ↓ 反向键。
                        routeEdges[b + "|" + a] = true;
                    }
                }
                // ↓ 计算坐标范围，把地图缩放到 60..500 × 50..340 的可视区域。
                const xs = nodes.map((n) => n.x);
                // ↓ 纵坐标。
                const ys = nodes.map((n) => n.y);
                // ↓ 最小值。
                const minX = Math.min.apply(null, xs);
                // ↓ 最大值。
                const maxX = Math.max.apply(null, xs);
                // ↓ 纵向最小。
                const minY = Math.min.apply(null, ys);
                // ↓ 纵向最大。
                const maxY = Math.max.apply(null, ys);
                // ↓ 横向跨度（防止除零）。
                const spanX = Math.max(1, maxX - minX);
                // ↓ 纵向跨度。
                const spanY = Math.max(1, maxY - minY);
                // ↓ 起点 id。
                const startId = this.route ? this.route.start.id : this.start;
                // ↓ 终点 id。
                const goalId = this.route ? this.route.goal.id : this.goal;
                // ↓ 节点数据。
                const data = nodes.map((n) => {
                    // ↓ 是否在路线上。
                    const active = !!onRoute[n.id];
                    // ↓ 是否起点。
                    const isStart = n.id === startId;
                    // ↓ 是否终点。
                    const isGoal = n.id === goalId;
                    // ↓ 像素横坐标：线性映射到 70..500。
                    const px = 70 + ((n.x - minX) / spanX) * 430;
                    // ↓ 像素纵坐标：线性映射到 40..330。
                    const py = 40 + ((n.y - minY) / spanY) * 290;
                    // ↓ 节点颜色。
                    let color = "#94a3b8";
                    // ↓ 起点绿色。
                    if (isStart) {
                        // ↓ 绿色。
                        color = "#059669";
                    }
                    // ↓ 终点红色。
                    if (isGoal) {
                        // ↓ 红色。
                        color = "#b3261e";
                    }
                    // ↓ 路线节点用主题色。
                    if (active && !isStart && !isGoal) {
                        // ↓ 主题色。
                        color = this.accent;
                    }
                    // ↓ 返回节点。
                    return {
                        id: n.id,
                        name: locale === "zh" ? (n.name_zh || n.id) : (n.name_en || n.id),
                        x: px,
                        y: py,
                        symbolSize: isStart || isGoal ? 22 : (active ? 15 : 9),
                        itemStyle: {color: color, borderColor: "#ffffff", borderWidth: active ? 2 : 0},
                        label: {
                            show: active || isStart || isGoal,
                            position: "right",
                            fontSize: 10,
                            color: labelColor,
                            formatter: locale === "zh" ? n.name_zh : n.name_en,
                        },
                        raw: n,
                    };
                });
                // ↓ 边数据。
                const links = edges.map((e) => {
                    // ↓ 是否在路线上。
                    const active = !!routeEdges[e.from + "|" + e.to];
                    // ↓ 是否对当前画像禁行。
                    const blocked = this.profile === "wheelchair" && !e.wheelchair_open;
                    // ↓ 基础样式。
                    let lineStyle = {color: baseLineColor, width: 1, opacity: 0.9};
                    // ↓ 路线：主题色加粗。
                    if (active) {
                        // ↓ 主题色。
                        lineStyle = {color: this.accent, width: 3.6, opacity: 1, curveness: 0.05};
                    } else if (blocked) {
                        // ↓ 禁行：红色虚线。
                        lineStyle = {color: "#b3261e", width: 1.1, opacity: 0.55, type: "dashed"};
                    }
                    // ↓ 返回。ECharts graph 的 source/target 使用节点 id。
                    return {
                        source: e.from,
                        target: e.to,
                        value: locale === "zh" ? e.name_zh : e.name_en,
                        lineStyle: lineStyle,
                    };
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {
                        formatter: (params) => {
                            // ↓ 节点显示名称与类型。
                            if (params.dataType === "node") {
                                // ↓ 返回。
                                return params.name;
                            }
                            // ↓ 边显示街道名。
                            return params.data ? params.data.value : "";
                        },
                    },
                    series: [{
                        type: "graph",
                        layout: "none",
                        roam: true,
                        draggable: true,
                        data: data,
                        links: links,
                        lineStyle: {color: baseLineColor},
                        emphasis: {focus: "adjacency", lineStyle: {width: 3}},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) {
                    // ↓ 释放。
                    this.chart.dispose();
                }
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.map, option);
                // ↓ 点击节点：显示详情，不直接改表单，避免误操作。
                if (this.chart) {
                    // ↓ 事件。
                    this.chart.on("click", (params) => {
                        // ↓ 只处理节点。
                        if (params.dataType !== "node") {
                            // ↓ 结束。
                            return;
                        }
                        // ↓ 找到原始节点。
                        const node = nodes.find((n) => n.id === params.data.id);
                        // ↓ 保存。
                        this.selectedNode = node || null;
                    });
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、Facilities：设施检索
       ------------------------------------------------------------------ */
    const FacilitiesView = {
        // ↓ 组件名。
        name: "AccessFacilities",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('an.facilities') }}</h1>
            <p class="page-sub">{{ t('an.facilitiesSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 筛选条件：搜索、参考地标、类型胶囊 -->
        <section class="card">
          <div class="card-body">
            <div class="form-row">
              <div class="field">
                <label class="label" for="an-q">{{ t('an.facilitySearch') }}</label>
                <input id="an-q" class="input" v-model="q" :placeholder="t('an.searchPlaceholder')" @keyup.enter="load" />
              </div>
              <div class="field">
                <label class="label" for="an-near">{{ t('an.nearLandmark') }}</label>
                <select id="an-near" class="select" v-model="near" @change="load">
                  <option value="">{{ t('an.noNear') }}</option>
                  <option v-for="n in nodes" :key="n.id" :value="n.id">{{ locale === 'zh' ? n.name_zh : n.name_en }}</option>
                </select>
              </div>
              <div class="field" style="align-self:flex-end;">
                <button class="btn btn-primary" @click="load"><Icon name="search" :size="15" /> {{ t('an.searchFacilities') }}</button>
              </div>
            </div>
            <div class="an-chips mt-8">
              <button class="an-chip" :class="{ active: filter === 'all' }" @click="setType('all')">{{ t('an.allTypes') }}</button>
              <button v-for="tp in types" :key="tp.key" class="an-chip" :class="{ active: filter === tp.key }" @click="setType(tp.key)">{{ locale === 'zh' ? tp.label_zh : tp.label_en }}</button>
            </div>
          </div>
        </section>

        <!-- ↓ 加载 / 错误 / 空状态 -->
        <div v-if="loading" class="card mt-16"><div class="empty" style="padding:40px;"><span class="btn-spinner"></span><div class="empty-text">{{ t('common.loading') }}</div></div></div>
        <div v-else-if="error" class="card mt-16"><div class="card-body"><div class="an-alert" role="alert">{{ error }}</div></div></div>
        <div v-else-if="items.length === 0" class="card mt-16">
          <div class="empty" style="padding:44px;">
            <div class="empty-icon"><Icon name="search" :size="24" /></div>
            <div class="empty-title">{{ t('an.noFacilitiesFound') }}</div>
            <div class="empty-text">{{ t('an.facilityEmptyText') }}</div>
          </div>
        </div>

        <!-- ↓ 结果卡片 -->
        <div v-else class="grid grid-2 mt-16">
          <section v-for="item in items" :key="item.id" class="card">
            <div class="card-head">
              <div class="card-title">{{ locale === 'zh' ? item.name_zh : item.name_en }}</div>
              <span class="badge badge-accent">{{ locale === 'zh' ? item.type_label.zh : item.type_label.en }}</span>
            </div>
            <div class="card-body">
              <div class="row" style="gap:8px;flex-wrap:wrap;">
                <span class="badge"><Icon name="home" :size="12" /> {{ locale === 'zh' ? item.node_name_zh : item.node_name_en }}</span>
                <span v-if="item.distance_m !== null" class="badge badge-info">{{ item.distance_m }} {{ t('an.metersAway') }}</span>
              </div>
              <p class="small mt-8" style="margin-bottom:6px;">{{ locale === 'zh' ? item.detail_zh : item.detail_en }}</p>
              <div class="small faint">{{ t('an.hours') }}: {{ item.hours }} · {{ t('an.floor') }}: {{ item.floor }}</div>
              <div class="row mt-8">
                <button class="btn btn-sm btn-ghost" @click="speakItem(item)"><Icon name="play" :size="14" /> {{ t('an.speak') }}</button>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 结果。
                items: [],
                // ↓ 设施类型。
                types: [],
                // ↓ 所有节点。
                nodes: [],
                // ↓ 当前类型过滤。
                filter: "all",
                // ↓ 关键词。
                q: "",
                // ↓ 参考地标。
                near: "",
                // ↓ 加载中。
                loading: true,
                // ↓ 错误。
                error: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                /* 当前语言。 */
                // ↓ 读取。
                return window.AIP.state.locale;
            },
            t() {
                /* 翻译。 */
                // ↓ 返回。
                return window.AIP.t;
            },
        },
        // ↓ 挂载：先取节点与类型，再查设施。
        async mounted() {
            // ↓ try 捕获错误。
            try {
                // ↓ 地图元数据。
                const data = await window.AIP.api.get("/api/domain/map");
                // ↓ 节点。
                this.nodes = data.nodes || [];
                // ↓ 设施类型。
                this.types = data.facility_types || [];
            } catch (err) {
                // ↓ 元数据失败只影响地标选择。
                this.nodes = [];
            }
            // ↓ 查询设施。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 切换类型。
            setType(key) {
                /* 修改过滤条件并重新查询。 */
                // ↓ 保存。
                this.filter = key;
                // ↓ 查询。
                this.load();
            },
            // ↓ 查询设施。
            async load() {
                /* 按筛选条件请求 /facilities。 */
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ 清除错误。
                this.error = "";
                // ↓ 拼接查询串（encodeURIComponent 防止中文与特殊字符破坏 URL）。
                let path = "/api/domain/facilities?type=" + encodeURIComponent(this.filter);
                // ↓ 有关键词时追加。
                if (this.q.trim()) {
                    // ↓ 追加。
                    path += "&q=" + encodeURIComponent(this.q.trim());
                }
                // ↓ 有参考地标时追加。
                if (this.near) {
                    // ↓ 追加。
                    path += "&near=" + encodeURIComponent(this.near);
                }
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get(path);
                    // ↓ 保存结果。
                    this.items = data.items || [];
                    // ↓ 类型列表以服务端为准，防止前端写死过期。
                    this.types = data.types || this.types;
                } catch (err) {
                    // ↓ 保存错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 朗读设施信息。
            speakItem(item) {
                /* 用当前语言读出名称、节点、距离与说明。 */
                // ↓ 选择名称。
                const name = this.locale === "zh" ? item.name_zh : item.name_en;
                // ↓ 选择节点名。
                const node = this.locale === "zh" ? item.node_name_zh : item.node_name_en;
                // ↓ 选择详情。
                const detail = this.locale === "zh" ? item.detail_zh : item.detail_en;
                // ↓ 距离短语。
                const distance = item.distance_m === null ? "" : (this.locale === "zh" ? "距离约 " + item.distance_m + " 米。" : "About " + item.distance_m + " metres away.");
                // ↓ 拼接。
                const text = name + "。" + node + "。" + detail + " " + distance;
                // ↓ 朗读。
                speakText(text, this.locale);
            },
        },
        // ↓ 卸载时停止朗读，避免离开页面后仍在播放。
        beforeUnmount() {
            // ↓ 停止。
            stopSpeech();
        },
    };

    /* ------------------------------------------------------------------
       五、History：路线与告警历史
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "AccessHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('an.history') }}</h1>
            <p class="page-sub">{{ t('an.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 选项卡 -->
        <div class="an-chips">
          <button class="an-chip" :class="{ active: tab === 'routes' }" @click="tab = 'routes'">{{ t('an.routesTab') }}</button>
          <button class="an-chip" :class="{ active: tab === 'alerts' }" @click="tab = 'alerts'">{{ t('an.alertsTab') }}</button>
        </div>

        <!-- ↓ 加载与错误 -->
        <div v-if="loading" class="card mt-16"><div class="empty" style="padding:40px;"><span class="btn-spinner"></span><div class="empty-text">{{ t('common.loading') }}</div></div></div>
        <div v-else-if="error" class="card mt-16"><div class="card-body"><div class="an-alert" role="alert">{{ error }}</div></div></div>

        <!-- ↓ 路线表 -->
        <section v-else-if="tab === 'routes'" class="card mt-16">
          <div class="card-body flush">
            <div v-if="routes.length === 0" class="empty" style="padding:44px;">
              <div class="empty-icon"><Icon name="clock" :size="24" /></div>
              <div class="empty-title">{{ t('an.noRoutes') }}</div>
              <div class="empty-text">{{ t('an.noRoutesText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('an.start') }}</th>
                    <th>{{ t('an.goal') }}</th>
                    <th>{{ t('an.profileStat') }}</th>
                    <th>{{ t('an.distance') }}</th>
                    <th>{{ t('an.minutes') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in routes" :key="item.id">
                    <td class="small">{{ locale === 'zh' ? item.start_name_zh : item.start_name_en }}</td>
                    <td class="small">{{ locale === 'zh' ? item.goal_name_zh : item.goal_name_en }}</td>
                    <td><span class="badge badge-accent">{{ locale === 'zh' ? item.profile_label.zh : item.profile_label.en }}</span></td>
                    <td class="mono">{{ item.distance }} m</td>
                    <td class="mono">{{ item.minutes }} min</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="openRoute(item)">{{ t('an.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="removeRoute(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 告警表 -->
        <section v-else class="card mt-16">
          <div class="card-body flush">
            <div v-if="alerts.length === 0" class="empty" style="padding:44px;">
              <div class="empty-icon"><Icon name="alert" :size="24" /></div>
              <div class="empty-title">{{ t('an.noAlerts') }}</div>
              <div class="empty-text">{{ t('an.noAlertsText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('common.status') }}</th>
                    <th>{{ t('an.node') }}</th>
                    <th>{{ t('an.notes') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in alerts" :key="item.id">
                    <td>
                      <span class="badge" :class="item.kind === 'emergency' ? 'badge-danger' : 'badge-warning'">
                        {{ item.kind === 'emergency' ? t('an.emergencyShare') : (locale === 'zh' ? (item.label_info.label_zh || t('an.obstacle')) : (item.label_info.label_en || t('an.obstacle'))) }}
                      </span>
                    </td>
                    <td class="small">{{ locale === 'zh' ? item.node_name_zh : item.node_name_en }}</td>
                    <td class="small muted">{{ item.note }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="speakAlert(item)"><Icon name="play" :size="14" /> {{ t('an.speak') }}</button>
                        <button class="btn btn-sm btn-danger" @click="removeAlert(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 路线详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('an.routeDetail') }} · {{ locale === 'zh' ? detail.route.goal_name_zh : detail.route.goal_name_en }}</div>
              <button class="icon-btn" aria-label="close" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-3">
                <div><div class="stat-label">{{ t('an.distance') }}</div><div class="stat-value" style="font-size:20px;">{{ detail.route.distance }} m</div></div>
                <div><div class="stat-label">{{ t('an.minutes') }}</div><div class="stat-value" style="font-size:20px;">{{ detail.route.minutes }} min</div></div>
                <div><div class="stat-label">{{ t('an.hazards') }}</div><div class="stat-value" style="font-size:20px;">{{ detail.route.hazard_count }}</div></div>
              </div>
              <p class="small muted mt-8">{{ locale === 'zh' ? (detail.detail.summary_zh || '') : (detail.detail.summary_en || '') }}</p>
              <div class="row mt-8">
                <button class="btn btn-sm btn-ghost" @click="speakDetail"><Icon name="play" :size="14" /> {{ t('an.speakAll') }}</button>
                <button class="btn btn-sm btn-ghost" @click="stopVoice"><Icon name="x" :size="14" /> {{ t('an.stopVoice') }}</button>
              </div>
              <div class="mt-16" style="max-height:340px;overflow-y:auto;">
                <div v-for="s in (detail.detail.steps || [])" :key="s.index" class="an-step">
                  <span class="an-step-num">{{ s.index }}</span>
                  <div style="flex:1;">
                    <div class="small">{{ locale === 'zh' ? s.instruction_zh : s.instruction_en }}</div>
                    <div class="row" style="gap:6px;flex-wrap:wrap;margin-top:4px;">
                      <span v-if="s.distance" class="badge">{{ s.distance }} m</span>
                      <span v-for="(h, i) in s.hazards" :key="i" class="badge" :class="hazardClass(h.level)">{{ locale === 'zh' ? h.zh : h.en }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 当前选项卡。
                tab: "routes",
                // ↓ 路线列表。
                routes: [],
                // ↓ 告警列表。
                alerts: [],
                // ↓ 加载中。
                loading: true,
                // ↓ 错误。
                error: "",
                // ↓ 详情对象。
                detail: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                /* 当前语言。 */
                // ↓ 读取。
                return window.AIP.state.locale;
            },
            t() {
                /* 翻译。 */
                // ↓ 返回。
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载两类数据。
            this.loadAll();
        },
        // ↓ 卸载时停止语音。
        beforeUnmount() {
            // ↓ 停止。
            stopSpeech();
        },
        // ↓ 方法。
        methods: {
            // ↓ 风险样式。
            hazardClass: hazardClass,
            // ↓ 日期格式化：复用平台函数。
            fmtDate(value) {
                /* 把 UTC ISO 转成本地时间。 */
                // ↓ 调用平台。
                return window.AIP.fmtDate(value);
            },
            // ↓ 停止语音。
            stopVoice() {
                /* 停止朗读。 */
                // ↓ 调用全局。
                stopSpeech();
            },
            // ↓ 加载全部。
            async loadAll() {
                /* 同时加载路线与告警；任一失败都显示错误。 */
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ 清除错误。
                this.error = "";
                // ↓ try 捕获错误。
                try {
                    // ↓ 并行请求，减少等待时间。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/routes"),
                        window.AIP.api.get("/api/domain/alerts"),
                    ]);
                    // ↓ 保存路线。
                    this.routes = results[0].items || [];
                    // ↓ 保存告警。
                    this.alerts = results[1].items || [];
                } catch (err) {
                    // ↓ 保存错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 查看详情。
            async openRoute(item) {
                /* 拉取完整步骤并打开弹窗。 */
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/routes/" + item.id);
                    // ↓ 保存。
                    this.detail = data;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                /* 关闭弹窗并停止朗读。 */
                // ↓ 清空。
                this.detail = null;
                // ↓ 停止语音。
                stopSpeech();
            },
            // ↓ 删除路线。
            async removeRoute(item) {
                /* 二次确认后删除。 */
                // ↓ 确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("an.deleteRouteConfirm"), true);
                // ↓ 取消。
                if (!ok) {
                    // ↓ 结束。
                    return;
                }
                // ↓ try 捕获错误。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/routes/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 重新加载。
                    this.loadAll();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除告警。
            async removeAlert(item) {
                /* 二次确认后删除。 */
                // ↓ 确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("an.deleteAlertConfirm"), true);
                // ↓ 取消。
                if (!ok) {
                    // ↓ 结束。
                    return;
                }
                // ↓ try 捕获错误。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/alerts/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 重新加载。
                    this.loadAll();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 朗读路线。
            speakDetail() {
                /* 朗读路线摘要与全部步骤。 */
                // ↓ 无详情结束。
                if (!this.detail) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 摘要。
                const summary = this.locale === "zh" ? (this.detail.detail.summary_zh || "") : (this.detail.detail.summary_en || "");
                // ↓ 步骤。
                const steps = (this.detail.detail.steps || []).map((s) => (this.locale === "zh" ? s.instruction_zh : s.instruction_en));
                // ↓ 朗读。
                speakText(summary + " " + steps.join(" "), this.locale);
            },
            // ↓ 朗读告警。
            speakAlert(item) {
                /* 朗读告警类型、节点与备注。 */
                // ↓ 类型文本。
                const kind = item.kind === "emergency" ? (this.locale === "zh" ? "紧急位置分享" : "Emergency location share") : (this.locale === "zh" ? "障碍上报" : "Obstacle report");
                // ↓ 节点。
                const node = this.locale === "zh" ? item.node_name_zh : item.node_name_en;
                // ↓ 拼接。
                const text = kind + "。" + node + "。" + item.note;
                // ↓ 朗读。
                speakText(text, this.locale);
            },
        },
    };

    /* ------------------------------------------------------------------
       六、Method：算法与模型说明
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "AccessMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('an.method') }}</h1>
            <p class="page-sub">{{ t('an.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载与错误 -->
        <div v-if="loading" class="card"><div class="empty" style="padding:40px;"><span class="btn-spinner"></span><div class="empty-text">{{ t('common.loading') }}</div></div></div>
        <div v-else-if="error" class="card"><div class="card-body"><div class="an-alert" role="alert">{{ error }}</div></div></div>

        <template v-else-if="model">
          <!-- ↓ 关键指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('an.accuracy') }}</div>
              <div class="stat-value">{{ Math.round((meta.accuracy || 0) * 1000) / 10 }}%</div>
              <div class="stat-foot">{{ meta.test_samples || 0 }} {{ t('an.samples') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('an.samples') }}</div>
              <div class="stat-value">{{ meta.samples || 0 }}</div>
              <div class="stat-foot">{{ meta.epochs || 0 }} {{ t('an.epochs') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('an.parameters') }}</div>
              <div class="stat-value">{{ fmtNum(meta.parameters || 0) }}</div>
              <div class="stat-foot">{{ meta.architecture || '' }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('an.baselineAccuracy') }}</div>
              <div class="stat-value">{{ Math.round(((meta.pca_baseline || {}).accuracy || 0) * 1000) / 10 }}%</div>
              <div class="stat-foot">PCA(12) + KNN</div>
            </div>
          </div>

          <!-- ↓ CNN 结构、训练配置、损失曲线 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('an.architecture') }}</div>
              <span class="badge badge-accent">{{ ready ? t('an.ready') : t('an.notAvailable') }}</span>
            </div>
            <div class="card-body">
              <div class="split">
                <div>
                  <div class="kv"><span class="faint">{{ t('an.architecture') }}</span><span class="mono small">{{ meta.architecture }}</span></div>
                  <div class="kv"><span class="faint">{{ t('an.training') }}</span><span class="mono small">{{ meta.optimizer }}</span></div>
                  <div class="kv"><span class="faint">{{ t('an.epochs') }}</span><span class="mono">{{ meta.epochs }} · batch {{ meta.batch_size }} · lr {{ meta.learning_rate }}</span></div>
                  <div class="kv"><span class="faint">{{ t('an.generated') }}</span><span class="mono small">{{ meta.generated_at }}</span></div>
                  <p class="hint mt-8" style="margin-bottom:0;">{{ t('an.classesText') }}</p>
                </div>
                <div>
                  <div class="label">{{ t('an.lossCurve') }}</div>
                  <!-- ↓ 损失曲线容器 -->
                  <div ref="loss" class="chart sm"></div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 混淆矩阵 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('an.confusion') }}</div><span class="badge">{{ t('an.predicted') }} → / {{ t('an.actual') }} ↓</span></div>
            <div class="card-body">
              <div class="table-wrap">
                <table class="table an-cm">
                  <thead>
                    <tr>
                      <th></th>
                      <th v-for="c in classes" :key="c.key">{{ locale === 'zh' ? c.label_zh : c.label_en }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, i) in confusion" :key="i">
                      <th class="small">{{ locale === 'zh' ? classes[i].label_zh : classes[i].label_en }}</th>
                      <td v-for="(cell, j) in row" :key="j" class="mono" :style="{ background: cell > 0 ? 'var(--accent-soft)' : 'transparent' }">{{ cell }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 分类报告与 PCA -->
          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('an.classReport') }}</div></div>
              <div class="card-body flush">
                <div class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr><th>{{ t('an.classesTitle') }}</th><th>{{ t('an.precision') }}</th><th>{{ t('an.recall') }}</th><th>{{ t('an.f1') }}</th><th>{{ t('an.support') }}</th></tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in reportRows" :key="row.key">
                        <td class="small">{{ row.label }}</td>
                        <td class="mono">{{ row.precision }}</td>
                        <td class="mono">{{ row.recall }}</td>
                        <td class="mono">{{ row.f1 }}</td>
                        <td class="mono">{{ row.support }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('an.pcaTitle') }}</div></div>
              <div class="card-body">
                <p class="small muted">{{ t('an.pcaText') }}</p>
                <div class="kv"><span class="faint">{{ t('an.baselineAccuracy') }}</span><span class="mono">{{ Math.round(((meta.pca_baseline || {}).accuracy || 0) * 1000) / 10 }}%</span></div>
                <div class="kv"><span class="faint">{{ t('an.explainedVariance') }}</span><span class="mono">{{ Math.round(((meta.pca_baseline || {}).explained_variance || 0) * 1000) / 10 }}%</span></div>
                <div class="kv"><span class="faint">{{ t('an.components') }}</span><span class="mono">{{ (meta.pca_baseline || {}).components }} / {{ (meta.pca_baseline || {}).feature_dim }} dims</span></div>
                <div class="divider"></div>
                <div class="kv"><span class="faint">{{ t('an.documents') }}</span><span class="mono">{{ (model.corpus || {}).documents }}</span></div>
                <div class="kv"><span class="faint">{{ t('an.nodes') }}</span><span class="mono">{{ (model.map || {}).nodes }}</span></div>
                <div class="kv"><span class="faint">{{ t('an.edges') }}</span><span class="mono">{{ (model.map || {}).edges }}</span></div>
                <div class="kv"><span class="faint">{{ t('an.facilityCount') }}</span><span class="mono">{{ (model.map || {}).facilities }}</span></div>
              </div>
            </section>
          </div>

          <!-- ↓ 代价模型 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('an.costTitle') }}</div><span class="badge badge-accent">A*</span></div>
            <div class="card-body">
              <p class="small muted">{{ t('an.costText') }}</p>
              <pre class="code" style="margin:0 0 12px;">{{ model.cost.formula }}</pre>
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('an.profileStat') }}</th>
                      <th>{{ t('an.maxSlope') }}</th>
                      <th>{{ t('an.maxSteps') }}</th>
                      <th>{{ t('an.minWidth') }}</th>
                      <th>{{ t('an.speed') }}</th>
                      <th>{{ t('an.r2') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in profileRows" :key="row.key">
                      <td class="small">{{ row.label }}</td>
                      <td class="mono">{{ row.spec.max_slope }}°</td>
                      <td class="mono">{{ row.spec.max_steps }}</td>
                      <td class="mono">{{ row.spec.min_width }} m</td>
                      <td class="mono">{{ row.spec.speed }} m/min</td>
                      <td class="mono">{{ row.r2 }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="label mt-16">{{ t('an.calibration') }}</div>
              <div class="grid grid-2">
                <div v-for="fit in fitRows" :key="fit.profile" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="between"><span class="strong small">{{ fit.label }}</span><span class="badge badge-success">R² {{ fit.r2 }}</span></div>
                    <div class="small faint mt-8">{{ fit.samples }} {{ t('an.samples') }} · {{ t('an.feature') }}: {{ featureCount }}</div>
                    <div class="mono small mt-8" style="word-break:break-all;">{{ fit.coef }}</div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 障碍类别 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('an.classesTitle') }}</div><span class="badge">{{ classes.length }}</span></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div v-for="c in classes" :key="c.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="between">
                      <div class="row" style="gap:8px;">
                        <span class="an-dot" :style="{ background: c.color }"></span>
                        <span class="strong small">{{ locale === 'zh' ? c.label_zh : c.label_en }}</span>
                      </div>
                      <span class="badge" :class="c.severity === 'high' ? 'badge-danger' : (c.severity === 'medium' ? 'badge-warning' : 'badge-info')">{{ c.severity }}</span>
                    </div>
                    <p class="small muted" style="margin:8px 0 0;">{{ locale === 'zh' ? c.advice_zh : c.advice_en }}</p>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 模型响应。
                model: null,
                // ↓ 加载中。
                loading: true,
                // ↓ 错误。
                error: "",
                // ↓ 损失图实例。
                lossChart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                /* 当前语言。 */
                // ↓ 读取。
                return window.AIP.state.locale;
            },
            t() {
                /* 翻译。 */
                // ↓ 返回。
                return window.AIP.t;
            },
            meta() {
                /* CNN 模型卡片。 */
                // ↓ 空对象兜底，模板可安全访问。
                return (this.model && this.model.model) || {};
            },
            ready() {
                /* 模型是否加载成功。 */
                // ↓ 读取。
                return !!(this.model && this.model.ready);
            },
            classes() {
                /* 障碍类别列表。 */
                // ↓ 空数组兜底。
                return (this.model && this.model.classes) || [];
            },
            confusion() {
                /* 混淆矩阵。 */
                // ↓ 空数组兜底。
                return this.meta.confusion_matrix || [];
            },
            reportRows() {
                /* 把分类报告对象转成表格行。 */
                // ↓ 报告。
                const report = this.meta.report || {};
                // ↓ 逐类别。
                return this.classes.map((item, index) => {
                    // ↓ 当前类别的报告。
                    const row = report[String(index)] || {};
                    // ↓ 返回。
                    return {
                        key: item.key,
                        label: this.locale === "zh" ? item.label_zh : item.label_en,
                        precision: row.precision !== undefined ? row.precision : "-",
                        recall: row.recall !== undefined ? row.recall : "-",
                        f1: row.f1 !== undefined ? row.f1 : "-",
                        support: row.support !== undefined ? row.support : 0,
                    };
                });
            },
            profileRows() {
                /* 画像权重行：供表格展示。 */
                // ↓ 画像对象。
                const profiles = (this.model && this.model.cost && this.model.cost.profiles) || {};
                // ↓ 校准结果。
                const fits = (this.model && this.model.cost && this.model.cost.fits) || {};
                // ↓ 逐画像。
                return Object.keys(profiles).map((key) => {
                    // ↓ 返回。
                    return {
                        key: key,
                        label: key === "wheelchair" ? this.t("an.profileWheelchair") : this.t("an.profileLowVision"),
                        spec: profiles[key],
                        r2: (fits[key] || {}).r2 !== undefined ? (fits[key] || {}).r2 : "-",
                    };
                });
            },
            fitRows() {
                /* 校准卡片行。 */
                // ↓ 拟合对象。
                const fits = (this.model && this.model.cost && this.model.cost.fits) || {};
                // ↓ 逐画像。
                return Object.keys(fits).map((key) => {
                    // ↓ 返回。
                    return {
                        profile: key,
                        label: key === "wheelchair" ? this.t("an.profileWheelchair") : this.t("an.profileLowVision"),
                        r2: fits[key].r2,
                        samples: fits[key].samples,
                        coef: (fits[key].coef || []).join(", "),
                    };
                });
            },
            featureCount() {
                /* 回归特征数量。 */
                // ↓ 读取。
                return ((this.model && this.model.cost && this.model.cost.feature_names) || []).length;
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载模型卡片。
            this.load();
        },
        // ↓ 卸载时释放图表与语音。
        beforeUnmount() {
            // ↓ 释放损失图。
            if (this.lossChart) {
                // ↓ 销毁。
                this.lossChart.dispose();
                // ↓ 清空。
                this.lossChart = null;
            }
            // ↓ 停止语音。
            stopSpeech();
        },
        // ↓ 方法。
        methods: {
            // ↓ 数字格式化。
            fmtNum(value) {
                /* 复用平台千分位格式化。 */
                // ↓ 调用。
                return window.AIP.fmtNum(value);
            },
            // ↓ 加载模型信息。
            async load() {
                /* 请求 /model 并绘制损失曲线。 */
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ 清除错误。
                this.error = "";
                // ↓ try 捕获错误。
                try {
                    // ↓ 请求。
                    this.model = await window.AIP.api.get("/api/domain/model");
                    // ↓ DOM 更新后画图。
                    this.$nextTick(this.renderLoss);
                } catch (err) {
                    // ↓ 保存错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 绘制损失曲线。
            renderLoss() {
                /* 用折线图展示每轮训练损失，直观说明收敛。 */
                // ↓ 容器与数据校验。
                if (!this.$refs.loss || !this.meta.loss_history) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 损失序列。
                const losses = this.meta.loss_history;
                // ↓ x 轴：轮次。
                const epochs = losses.map((_, i) => i + 1);
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 38, right: 12, top: 16, bottom: 26},
                    tooltip: {trigger: "axis"},
                    xAxis: {type: "category", data: epochs, axisLabel: {fontSize: 10, color: "#8b8f9a"}},
                    yAxis: {
                        type: "value",
                        axisLabel: {fontSize: 10, color: "#8b8f9a"},
                        splitLine: {lineStyle: {color: "#e3dfd4"}}
                    },
                    series: [{
                        type: "line",
                        smooth: true,
                        symbolSize: 4,
                        data: losses,
                        lineStyle: {color: window.AIP.accent(), width: 2},
                        areaStyle: {color: window.AIP.accent(), opacity: 0.08},
                    }],
                };
                // ↓ 销毁旧图。
                if (this.lossChart) {
                    // ↓ 释放。
                    this.lossChart.dispose();
                }
                // ↓ 初始化。
                this.lossChart = window.AIP.chart(this.$refs.loss, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       七、注册视图与文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入导航页。
        home: "navigator",
        // ↓ 视图列表：
        //   navigator —— 检测 + 路线 + 地图 + 语音 + 紧急分享；
        //   facilities —— 设施查询；
        //   history —— 路线与告警历史；
        //   method —— CNN / A* / 模型指标。
        views: [
            {
                key: "navigator",
                icon: "activity",
                label: {en: "Navigator", zh: "无障碍导航"},
                roles: ["user", "admin"],
                component: NavigatorView
            },
            {
                key: "facilities",
                icon: "search",
                label: {en: "Facilities", zh: "设施查询"},
                roles: ["user", "admin"],
                component: FacilitiesView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & model", zh: "方法与模型"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：所有键同时提供中英文。
        i18n: {
            en: {
                "an.navigator": "Accessible navigation",
                "an.navigatorSub": "Upload a street photo so the CNN flags obstacles, then plan a step-free route with voice guidance and emergency location sharing.",
                "an.facilities": "Accessible facilities",
                "an.facilitiesSub": "Find ramps, lifts, accessible toilets, tactile paving, rest areas and step-free entrances near any landmark.",
                "an.history": "Route & alert history",
                "an.historySub": "Every plan, obstacle report and emergency share is stored locally so you can review or delete it.",
                "an.method": "Method & model",
                "an.methodSub": "How the obstacle CNN, the PCA baseline and the accessibility-weighted A* planner work, with the measured metrics.",
                "an.profile": "Profile",
                "an.profileWheelchair": "Wheelchair",
                "an.profileLowVision": "Low vision",
                "an.profileWheelchairHint": "Avoids every stair, blocks slopes above 8 degrees and narrow paths below 0.9 m, then prefers ramps and lifts.",
                "an.profileLowVisionHint": "Accepts short staircases with handrails, prefers tactile paving, and penalises unsignalised crossings and crowds. High contrast and large text are switched on automatically.",
                "an.accessibility": "Accessibility",
                "an.highContrast": "High contrast",
                "an.largeText": "Large text",
                "an.a11yHint": "High contrast and large text also apply to the spoken guidance, so you can cross-check what you hear.",
                "an.stopVoice": "Stop voice",
                "an.voiceUnsupported": "This browser does not provide speech synthesis. The written guidance is still complete.",
                "an.photoTitle": "Street photo",
                "an.chooseFile": "Choose a photo",
                "an.uploadHint": "PNG or JPEG, up to 20 MB. A pavement view works best.",
                "an.useSample": "Use the sample photo",
                "an.uploading": "Uploading…",
                "an.detect": "Detect obstacles",
                "an.detecting": "Analysing…",
                "an.detectEmpty": "Upload a photo to run the CNN. The sample photo is a construction scene.",
                "an.detectedAs": "Detected obstacle",
                "an.confidence": "Confidence",
                "an.probabilities": "Class probabilities",
                "an.advice": "Safety advice",
                "an.evidence": "Knowledge base evidence",
                "an.modelReady": "CNN loaded",
                "an.modelFallback": "Rule fallback",
                "an.speakAdvice": "Speak the advice",
                "an.detectionFailed": "Detection failed.",
                "an.badImage": "Please choose an image file under 20 MB.",
                "an.routeTitle": "Plan a barrier-free route",
                "an.start": "Start",
                "an.goal": "Destination",
                "an.plan": "Plan route",
                "an.planning": "Planning…",
                "an.routeError": "No route could be planned.",
                "an.routeEmpty": "No route yet",
                "an.routeEmptyText": "Pick a start and destination, choose a profile, then plan. The map will highlight the path and every step can be spoken.",
                "an.distance": "Distance",
                "an.minutes": "Time",
                "an.hazards": "Hazards",
                "an.profileStat": "Profile",
                "an.steps": "Turn-by-turn guidance",
                "an.speakAll": "Speak all",
                "an.speak": "Speak",
                "an.sampleRoutes": "Sample routes",
                "an.facilitiesAtGoal": "Facilities at the destination",
                "an.tactile": "Tactile paving",
                "an.ramp": "Ramp",
                "an.lift": "Lift",
                "an.crossing": "Crossing",
                "an.mapTitle": "City map",
                "an.mapHint": "Interactive map of 24 landmarks and 33 paths, with the accessible route highlighted.",
                "an.legendRoute": "Accessible route",
                "an.legendBlocked": "Blocked for this profile",
                "an.legendNode": "Other landmark",
                "an.selectedNode": "Selected landmark",
                "an.setStart": "Set as start",
                "an.setGoal": "Set as destination",
                "an.facilitiesHere": "Facilities here",
                "an.noFacilities": "No listed facility at this landmark.",
                "an.emergencyTitle": "Emergency location share",
                "an.emergencyShort": "Offline",
                "an.landmark": "Landmark",
                "an.note": "Note (optional)",
                "an.notePlaceholder": "Floor, entrance, what you need…",
                "an.shareLocation": "Create share text",
                "an.sharing": "Creating…",
                "an.shareReady": "Ready to share",
                "an.copyShare": "Copy",
                "an.speakShare": "Speak",
                "an.emergencyFailed": "Could not create the share text.",
                "an.facilitySearch": "Search facilities",
                "an.searchPlaceholder": "Ramp, lift, toilet, tactile…",
                "an.allTypes": "All types",
                "an.nearLandmark": "Distance from",
                "an.noNear": "Anywhere",
                "an.hours": "Hours",
                "an.floor": "Level",
                "an.metersAway": "m away",
                "an.noFacilitiesFound": "No matching facility",
                "an.facilityEmptyText": "Try another type, clear the keyword or choose a different landmark.",
                "an.searchFacilities": "Search",
                "an.routesTab": "Routes",
                "an.alertsTab": "Obstacles & shares",
                "an.noRoutes": "No saved routes",
                "an.noRoutesText": "Plan a route in the navigator and it will appear here.",
                "an.noAlerts": "No reports yet",
                "an.noAlertsText": "Detected hazards and emergency shares are listed here.",
                "an.view": "View",
                "an.deleteRouteConfirm": "Delete this route from the history?",
                "an.deleteAlertConfirm": "Delete this record?",
                "an.routeDetail": "Route detail",
                "an.detectedAt": "Detected",
                "an.emergencyShare": "Emergency share",
                "an.obstacle": "Obstacle",
                "an.node": "Landmark",
                "an.notes": "Note",
                "an.time": "Time",
                "an.close": "Close",
                "an.delete": "Delete",
                "an.modelTitle": "Model card",
                "an.accuracy": "Test accuracy",
                "an.samples": "samples",
                "an.parameters": "Parameters",
                "an.architecture": "Network",
                "an.training": "Training",
                "an.epochs": "epochs",
                "an.optimizer": "Optimizer",
                "an.confusion": "Confusion matrix",
                "an.predicted": "Predicted",
                "an.actual": "Actual",
                "an.classReport": "Per-class report",
                "an.precision": "Precision",
                "an.recall": "Recall",
                "an.f1": "F1",
                "an.support": "Support",
                "an.pcaTitle": "PCA feature compression",
                "an.pcaText": "A 16×16 grayscale image is flattened to 256 dimensions, projected onto 12 principal components, then classified with KNN. It is a transparent baseline for the CNN.",
                "an.baselineAccuracy": "Baseline accuracy",
                "an.explainedVariance": "Variance kept",
                "an.components": "Components",
                "an.costTitle": "Accessibility-weighted A*",
                "an.costText": "Each path is scored by distance × surface factor × slope factor × width factor, plus stair, crossing and crowd penalties, minus a tactile-paving discount. Hard constraints block stairs and slopes above the profile limit before A* runs; the heuristic is the straight-line distance scaled by the minimum cost per coordinate unit, so it never overestimates.",
                "an.profileWeights": "Profile weights",
                "an.maxSlope": "Max slope",
                "an.maxSteps": "Max steps",
                "an.minWidth": "Min width",
                "an.speed": "Speed",
                "an.calibration": "Linear calibration of the surcharge terms",
                "an.r2": "R²",
                "an.feature": "features",
                "an.coef": "Coefficients",
                "an.formula": "Formula",
                "an.classesTitle": "Obstacle classes",
                "an.classesText": "The CNN is trained on 660 procedurally drawn street scenes (110 per class) at 48×48 RGB.",
                "an.classAdvice": "Advice",
                "an.severity": "Severity",
                "an.knowledge": "Knowledge base",
                "an.knowledgeText": "The detection result retrieves supporting passages from a bilingual accessibility corpus using TF-IDF and BM25.",
                "an.documents": "Corpus documents",
                "an.mapStats": "Map statistics",
                "an.nodes": "Nodes",
                "an.edges": "Edges",
                "an.facilityCount": "Facilities",
                "an.loading": "Loading…",
                "an.error": "Something went wrong.",
                "an.retry": "Retry",
                "an.ready": "Loaded",
                "an.notAvailable": "Not available",
                "an.lossCurve": "Training loss",
                "an.trainingConfig": "Training configuration",
                "an.generated": "Generated",
                "an.meters": "m",
                "an.minShort": "min",
                "an.loss": "Loss",
                "an.startPoint": "Start",
                "an.goalPoint": "Destination",
                "an.helpVoice": "Voice guidance uses the browser speech engine and works offline.",
            },
            zh: {
                "an.navigator": "无障碍导航",
                "an.navigatorSub": "上传街景照片，CNN 标记障碍；选择画像后规划无台阶路线，逐条语音播报，并可分享紧急位置。",
                "an.facilities": "无障碍设施",
                "an.facilitiesSub": "查询任意地标附近的坡道、电梯、无障碍卫生间、盲道、休息区与无台阶入口。",
                "an.history": "路线与告警历史",
                "an.historySub": "每次规划、障碍上报与紧急分享都保存在本机，可随时查看或删除。",
                "an.method": "方法与模型",
                "an.methodSub": "障碍 CNN、PCA 基线与带无障碍权重的 A* 规划器如何工作，以及实测指标。",
                "an.profile": "画像",
                "an.profileWheelchair": "轮椅",
                "an.profileLowVision": "低视力",
                "an.profileWheelchairHint": "避开所有台阶，禁行坡度超过 8 度或净宽不足 0.9 米的路段，并优先坡道与电梯。",
                "an.profileLowVisionHint": "可接受带扶手的短台阶，优先盲道，对无信号过街与人群加权；选择后自动开启高对比度与大字号。",
                "an.accessibility": "无障碍显示",
                "an.highContrast": "高对比度",
                "an.largeText": "大字号",
                "an.a11yHint": "高对比度与大字号同样作用于语音指引对应的文字，方便核对听到的内容。",
                "an.stopVoice": "停止朗读",
                "an.voiceUnsupported": "当前浏览器不支持语音合成，文字指引仍然完整。",
                "an.photoTitle": "街景照片",
                "an.chooseFile": "选择照片",
                "an.uploadHint": "支持 PNG / JPEG，最大 20 MB；人行道视角效果最好。",
                "an.useSample": "使用示例照片",
                "an.uploading": "上传中…",
                "an.detect": "识别障碍",
                "an.detecting": "分析中…",
                "an.detectEmpty": "上传照片后即可运行 CNN；示例照片是一张施工街景。",
                "an.detectedAs": "检测结果",
                "an.confidence": "置信度",
                "an.probabilities": "各类别概率",
                "an.advice": "安全建议",
                "an.evidence": "知识库依据",
                "an.modelReady": "CNN 已加载",
                "an.modelFallback": "规则降级",
                "an.speakAdvice": "朗读建议",
                "an.detectionFailed": "检测失败。",
                "an.badImage": "请选择 20 MB 以内的图片文件。",
                "an.routeTitle": "规划无障碍路线",
                "an.start": "起点",
                "an.goal": "终点",
                "an.plan": "规划路线",
                "an.planning": "规划中…",
                "an.routeError": "无法规划路线。",
                "an.routeEmpty": "还没有路线",
                "an.routeEmptyText": "选择起点、终点与画像后点击规划；地图会高亮路线，每一步都可以朗读。",
                "an.distance": "距离",
                "an.minutes": "时间",
                "an.hazards": "风险",
                "an.profileStat": "画像",
                "an.steps": "逐步指引",
                "an.speakAll": "朗读全部",
                "an.speak": "朗读",
                "an.sampleRoutes": "示例路线",
                "an.facilitiesAtGoal": "终点设施",
                "an.tactile": "盲道",
                "an.ramp": "坡道",
                "an.lift": "电梯",
                "an.crossing": "过街",
                "an.mapTitle": "城市地图",
                "an.mapHint": "包含 24 个地标与 33 条路径的交互地图，无障碍路线会高亮显示。",
                "an.legendRoute": "无障碍路线",
                "an.legendBlocked": "当前画像禁行",
                "an.legendNode": "其它地标",
                "an.selectedNode": "选中的地标",
                "an.setStart": "设为起点",
                "an.setGoal": "设为终点",
                "an.facilitiesHere": "此处设施",
                "an.noFacilities": "该地标暂无登记设施。",
                "an.emergencyTitle": "紧急位置分享",
                "an.emergencyShort": "离线",
                "an.landmark": "地标",
                "an.note": "备注（可选）",
                "an.notePlaceholder": "楼层、入口、需要的帮助…",
                "an.shareLocation": "生成分享文本",
                "an.sharing": "生成中…",
                "an.shareReady": "可分享",
                "an.copyShare": "复制",
                "an.speakShare": "朗读",
                "an.emergencyFailed": "无法生成分享文本。",
                "an.facilitySearch": "搜索设施",
                "an.searchPlaceholder": "坡道、电梯、卫生间、盲道…",
                "an.allTypes": "全部类型",
                "an.nearLandmark": "距离参考地标",
                "an.noNear": "不限",
                "an.hours": "开放时间",
                "an.floor": "楼层",
                "an.metersAway": "米",
                "an.noFacilitiesFound": "没有匹配的设施",
                "an.facilityEmptyText": "换一个类型、清空关键词或选择其它地标试试。",
                "an.searchFacilities": "查询",
                "an.routesTab": "路线",
                "an.alertsTab": "障碍与分享",
                "an.noRoutes": "还没有保存的路线",
                "an.noRoutesText": "在导航页规划一条路线，它会出现在这里。",
                "an.noAlerts": "还没有记录",
                "an.noAlertsText": "检测到的风险与紧急分享会列在这里。",
                "an.view": "查看",
                "an.deleteRouteConfirm": "确定从历史中删除这条路线？",
                "an.deleteAlertConfirm": "确定删除这条记录？",
                "an.routeDetail": "路线详情",
                "an.detectedAt": "检测时间",
                "an.emergencyShare": "紧急分享",
                "an.obstacle": "障碍",
                "an.node": "地标",
                "an.notes": "备注",
                "an.time": "时间",
                "an.close": "关闭",
                "an.delete": "删除",
                "an.modelTitle": "模型卡片",
                "an.accuracy": "测试准确率",
                "an.samples": "样本",
                "an.parameters": "参数量",
                "an.architecture": "网络结构",
                "an.training": "训练",
                "an.epochs": "轮",
                "an.optimizer": "优化器",
                "an.confusion": "混淆矩阵",
                "an.predicted": "预测",
                "an.actual": "真实",
                "an.classReport": "分类报告",
                "an.precision": "精确率",
                "an.recall": "召回率",
                "an.f1": "F1",
                "an.support": "样本数",
                "an.pcaTitle": "PCA 特征压缩",
                "an.pcaText": "把 16×16 灰度图展平成 256 维，投影到 12 个主成份后用 KNN 分类，作为 CNN 的可解释基线。",
                "an.baselineAccuracy": "基线准确率",
                "an.explainedVariance": "保留方差",
                "an.components": "主成份",
                "an.costTitle": "带无障碍权重的 A*",
                "an.costText": "每条路段按“距离 × 路面 × 坡度 × 宽度”计分，再加台阶、过街与人群惩罚，并减去盲道折扣。硬约束会在 A* 之前排除台阶与超过画像上限的陡坡；启发函数取直线距离乘以“每坐标单位最小代价”，因此不会高估。",
                "an.profileWeights": "画像权重",
                "an.maxSlope": "最大坡度",
                "an.maxSteps": "最大台阶",
                "an.minWidth": "最小净宽",
                "an.speed": "速度",
                "an.calibration": "附加代价项的线性校准",
                "an.r2": "R²",
                "an.feature": "特征",
                "an.coef": "系数",
                "an.formula": "公式",
                "an.classesTitle": "障碍类别",
                "an.classesText": "CNN 使用 660 张程序化绘制的 48×48 RGB 街景训练，每类 110 张。",
                "an.classAdvice": "建议",
                "an.severity": "风险",
                "an.knowledge": "知识库",
                "an.knowledgeText": "检测结果会用 TF-IDF 与 BM25 从中英双语无障碍语料中召回依据片段。",
                "an.documents": "语料条目",
                "an.mapStats": "地图统计",
                "an.nodes": "节点",
                "an.edges": "路段",
                "an.facilityCount": "设施",
                "an.loading": "加载中…",
                "an.error": "出现错误。",
                "an.retry": "重试",
                "an.ready": "已加载",
                "an.notAvailable": "不可用",
                "an.lossCurve": "训练损失",
                "an.trainingConfig": "训练配置",
                "an.generated": "生成时间",
                "an.meters": "米",
                "an.minShort": "分钟",
                "an.loss": "损失",
                "an.startPoint": "起点",
                "an.goalPoint": "终点",
                "an.helpVoice": "语音由浏览器内置引擎合成，完全离线。",
            },
        },
    };
})();
