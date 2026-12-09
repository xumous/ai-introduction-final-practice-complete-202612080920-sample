/* ==========================================================================
   pages.js —— MindCare 心理健康陪伴机器人的业务页面

   四个视图（与 PROJECT_INFO.json 的 features 一一对应）：
   1. Companion chat：共情对话、快捷情绪入口、风险横幅与安全资源、会话列表；
   2. Mood diary：心情/焦虑/睡眠记录、ECharts 趋势与分布、最近记录；
   3. Exercises：分步骤接地练习与倒计时；
   4. Resources & privacy：热线、急救、自助建议、隐私说明、数据删除、模型卡片；
      管理员额外看到安全告警总览（危机告警对管理员可见）。

   平台能力通过 window.AIP 访问；组件运行时才解构，避免文件加载阶段报错。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    /* ------------------------------------------------------------------
       一、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 已知心情标签的翻译；未知标签直接显示原值。
    function tagLabel(tag, t) {
        // ↓ 允许的标签集合。
        const known = ["academic", "sleep", "anxiety", "relationships", "health", "general"];
        // ↓ 已知则翻译，未知则原样返回。
        return known.indexOf(tag) >= 0 ? t("mc.tag." + tag) : tag;
    }

    // ↓ 风险等级对应的徽标样式。
    function riskBadgeClass(level) {
        // ↓ 高危用危险色，中危用警告色，低危用成功色。
        return level === "high" ? "badge-danger" : (level === "medium" ? "badge-warning" : "badge-success");
    }

    // ↓ 情感标签对应的徽标样式。
    function sentimentBadgeClass(label) {
        // ↓ 积极=成功，消极=危险，中性=默认。
        return label === "positive" ? "badge-success" : (label === "negative" ? "badge-danger" : "");
    }

    // ↓ 读取当前主题的 CSS 变量，供 ECharts 使用（深浅色都能适配）。
    function cssVar(name, fallback) {
        // ↓ 读取根元素计算样式。
        const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        // ↓ 空值回退。
        return value || fallback;
    }

    // ↓ 秒数转 mm:ss。
    function mmss(total) {
        // ↓ 防御负数与非法值。
        const seconds = Math.max(0, Math.round(Number(total) || 0));
        // ↓ 分钟。
        const minutes = Math.floor(seconds / 60);
        // ↓ 剩余秒。
        const rest = seconds % 60;
        // ↓ 两位补零后拼接。
        return (minutes < 10 ? "0" + minutes : String(minutes)) + ":" + (rest < 10 ? "0" + rest : String(rest));
    }

    // ↓ 把电话号码转成 tel: 链接（去掉空格与括号）。
    function telHref(number) {
        // ↓ 只保留数字与加号。
        return "tel:" + String(number || "").replace(/[^0-9+]/g, "");
    }

    /* ------------------------------------------------------------------
       二、伴侣对话视图
       ------------------------------------------------------------------ */
    const CompanionView = {
        // ↓ 组件名，便于调试。
        name: "MindCareCompanion",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mc.chat.title') }}</h1>
            <p class="page-sub">{{ t('mc.chat.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="newChat">
              <Icon name="plus" :size="15" /> {{ t('mc.chat.newChat') }}
            </button>
          </div>
        </div>

        <!-- ↓ 初始加载失败提示 -->
        <div v-if="loadError" class="card" style="border-color:var(--danger);background:var(--danger-soft);">
          <div class="card-body between">
            <span class="small" style="color:var(--danger);">{{ loadError }}</span>
            <button class="btn btn-sm btn-ghost" @click="reloadAll">{{ t('mc.chat.retry') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：风险横幅 + 对话 -->
          <div class="stack">
            <!-- ↓ 风险横幅：只有中/高风险出现，role=alert 让读屏软件立即播报 -->
            <section v-if="lastRisk && (lastRisk.level === 'high' || lastRisk.level === 'medium')"
                     class="card" role="alert" aria-live="assertive"
                     :style="bannerStyle">
              <div class="card-body">
                <div class="between">
                  <div class="strong" :style="{ color: lastRisk.level === 'high' ? 'var(--danger)' : 'var(--warning)' }">
                    <Icon name="alert" :size="15" />
                    {{ lastRisk.level === 'high' ? t('mc.chat.riskHighTitle') : t('mc.chat.riskMediumTitle') }}
                  </div>
                  <span class="badge" :class="riskBadgeClass(lastRisk.level)">
                    {{ t('mc.chat.score') }} {{ lastRisk.score }} / 100
                  </span>
                </div>
                <p class="small" style="margin:8px 0;">
                  {{ lastRisk.level === 'high' ? t('mc.chat.riskHighText') : t('mc.chat.riskMediumText') }}
                </p>
                <!-- ↓ 热线列表：tel: 链接可直接在手机上拨号 -->
                <div class="stack" style="gap:4px;">
                  <a v-for="h in bannerHotlines" :key="h.number + h.name" class="small strong"
                     :href="telHref(h.number)" style="color:var(--accent);">
                    {{ h.name }} · {{ h.number }}
                  </a>
                </div>
                <!-- ↓ 高风险额外展示急救电话 -->
                <div v-if="lastRisk.level === 'high' && bannerEmergency.length" class="row mt-8" style="gap:8px;flex-wrap:wrap;">
                  <a v-for="e in bannerEmergency" :key="e.number" class="badge badge-danger"
                     :href="telHref(e.number)" style="text-decoration:none;">
                    {{ e.name }} {{ e.number }}
                  </a>
                </div>
                <div class="faint small mt-8">{{ t('mc.chat.demoResources') }}</div>
              </div>
            </section>

            <!-- ↓ 对话卡片 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ currentTitle }}</div>
                <div class="row" style="gap:6px;">
                  <span v-if="lastSentiment" class="badge" :class="sentimentBadgeClass(lastSentiment.label)">
                    {{ lastSentiment.label_text[locale] }}
                  </span>
                  <span v-if="lastRisk" class="badge" :class="riskBadgeClass(lastRisk.level)">
                    {{ lastRisk.label[locale] }}
                  </span>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 加载状态 -->
                <div v-if="loadingChat" class="table-empty">{{ t('common.loading') }}</div>
                <!-- ↓ 对话区 -->
                <div v-else class="chat" ref="chatBox">
                  <!-- ↓ 欢迎/空状态 -->
                  <div v-if="messages.length === 0" class="empty" style="padding:30px 16px;">
                    <div class="empty-icon" style="width:56px;height:56px;"><Icon name="message" :size="26" /></div>
                    <div class="empty-title">{{ t('mc.chat.welcomeTitle') }}</div>
                    <div class="empty-text">{{ t('mc.chat.welcomeText') }}</div>
                    <div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap;justify-content:center;">
                      <span class="badge">{{ t('mc.chat.welcomeHint') }}</span>
                    </div>
                  </div>
                  <!-- ↓ 消息气泡 -->
                  <div v-for="(m, i) in messages" :key="m.id || ('tmp-' + i)" class="bubble"
                       :class="m.role === 'user' ? 'user' : 'bot'">
                    <div>{{ m.content }}</div>
                    <div class="bubble-meta">
                      <span>{{ m.role === 'user' ? t('mc.chat.you') : t('mc.chat.companion') }}</span>
                      <span v-if="m.meta && m.meta.sentiment" class="badge ml-8" :class="sentimentBadgeClass(m.meta.sentiment.label)">
                        {{ m.meta.sentiment.label_text[locale] }}
                      </span>
                      <span v-if="m.meta && m.meta.risk" class="badge" :class="riskBadgeClass(m.meta.risk.level)">
                        {{ m.meta.risk.label[locale] }}
                      </span>
                      <span v-else-if="m.risk" class="badge" :class="riskBadgeClass(m.risk)">
                        {{ m.risk_label ? m.risk_label[locale] : m.risk }}
                      </span>
                      <span v-if="m.meta && m.meta.safety_mode" class="badge badge-danger">{{ t('mc.chat.safetyProtocol') }}</span>
                      <span v-if="m.created_at" class="faint"> · {{ fmtDate(m.created_at) }}</span>
                    </div>
                  </div>
                  <!-- ↓ 机器人“正在思考”占位 -->
                  <div v-if="sending" class="bubble bot">
                    <span class="btn-spinner"></span>
                    <span style="margin-left:6px;">{{ t('mc.chat.thinking') }}</span>
                  </div>
                </div>

                <!-- ↓ 快捷情绪入口：只填入输入框，用户仍可修改后再发送 -->
                <div class="hint mt-8">{{ t('mc.chat.quickTitle') }}</div>
                <div class="row mt-8" style="gap:6px;flex-wrap:wrap;">
                  <button v-for="chip in quickChips" :key="chip.key" class="chip" @click="useChip(chip)">
                    {{ t(chip.labelKey) }}
                  </button>
                </div>

                <!-- ↓ 输入区 -->
                <div class="composer">
                  <textarea ref="composer" class="textarea" rows="2" v-model="input"
                            :placeholder="t('mc.chat.placeholder')"
                            @keydown.ctrl.enter.prevent="send"></textarea>
                  <button class="btn btn-primary" :disabled="sending || !input.trim()" @click="send">
                    <span v-if="sending" class="btn-spinner"></span>
                    <Icon v-else name="send" :size="15" />
                  </button>
                </div>
                <div class="hint mt-8">{{ t('mc.chat.privacy') }}</div>
              </div>
            </section>

            <!-- ↓ 永久免责声明 -->
            <p class="hint" style="margin:0;">{{ disclaimer || t('mc.chat.disclaimer') }}</p>
          </div>

          <!-- ↓ 右栏：统计 + 会话列表 + 说明 -->
          <div class="stack">
            <!-- ↓ 个人统计 -->
            <section v-if="stats" class="card">
              <div class="card-body">
                <div class="grid grid-3">
                  <div>
                    <div class="stat-label">{{ t('mc.chat.statSessions') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ stats.sessions }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('mc.chat.statMoods') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ stats.moods }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('mc.chat.statStreak') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ stats.streak_days }}</div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 会话列表 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mc.chat.conversations') }}</div>
                <button class="btn btn-sm btn-ghost" @click="loadSessions" :title="t('common.refresh')">
                  <Icon name="refresh" :size="14" />
                </button>
              </div>
              <div class="card-body" style="max-height:460px;overflow-y:auto;">
                <div v-if="loadingSessions" class="table-empty">{{ t('common.loading') }}</div>
                <div v-else-if="sessions.length === 0" class="muted small">{{ t('mc.chat.noSessions') }}</div>
                <div v-else class="stack" style="gap:6px;">
                  <div v-for="s in sessions" :key="s.id" class="card"
                       :style="s.id === sessionId ? { boxShadow: 'none', borderColor: 'var(--accent)', background: 'var(--accent-soft)' } : { boxShadow: 'none' }">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="between">
                        <button class="nav-item" style="padding:0;background:none;flex:1;text-align:left;color:var(--ink);"
                                @click="openSession(s)">
                          <div class="small strong">{{ s.title || t('mc.chat.untitled') }}</div>
                          <div class="faint small">{{ fmtDate(s.updated_at) }}</div>
                        </button>
                        <button class="icon-btn" @click.stop="removeSession(s)" :title="t('common.delete')">
                          <Icon name="trash" :size="14" />
                        </button>
                      </div>
                      <div class="row mt-8" style="gap:4px;">
                        <span class="badge" :class="riskBadgeClass(s.risk)">{{ s.risk_label[locale] }}</span>
                        <span class="badge">{{ s.message_count }} {{ t('mc.chat.sessionMessages') }}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 工作原理说明 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mc.chat.howTitle') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('mc.chat.how1') }}</li>
                  <li>{{ t('mc.chat.how2') }}</li>
                  <li>{{ t('mc.chat.how3') }}</li>
                  <li>{{ t('mc.chat.how4') }}</li>
                </ol>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,          // ↓ 平台门面，模板里可用于调试。
                sessions: [],            // ↓ 会话列表。
                messages: [],            // ↓ 当前会话消息。
                sessionId: 0,            // ↓ 当前会话 ID，0 表示新会话。
                input: "",               // ↓ 输入框内容。
                sending: false,          // ↓ 是否正在发送。
                loadingSessions: true,   // ↓ 会话列表加载中。
                loadingChat: false,      // ↓ 会话详情加载中。
                loadError: "",           // ↓ 初始加载错误。
                lastRisk: null,          // ↓ 最近一次风险对象。
                lastSentiment: null,     // ↓ 最近一次情感对象。
                safety: null,            // ↓ 最近一次安全资源。
                disclaimer: "",          // ↓ 免责声明。
                hotlines: [],            // ↓ 资源页热线（兜底给横幅）。
                emergency: [],           // ↓ 急救电话。
                stats: null,             // ↓ 个人统计。
                // ↓ 快捷情绪入口：labelKey 用于显示，textKey 用于填入输入框。
                quickChips: [
                    {key: "anxious", labelKey: "mc.chat.quickAnxious", textKey: "mc.chat.starterAnxious"},
                    {key: "sad", labelKey: "mc.chat.quickSad", textKey: "mc.chat.starterSad"},
                    {key: "stressed", labelKey: "mc.chat.quickStressed", textKey: "mc.chat.starterStressed"},
                    {key: "okay", labelKey: "mc.chat.quickOkay", textKey: "mc.chat.starterOkay"},
                    {key: "hopeful", labelKey: "mc.chat.quickHopeful", textKey: "mc.chat.starterHopeful"},
                ],
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前界面语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t;
            },
            currentTitle() {
                // ↓ 当前会话标题；新会话显示欢迎标题。
                if (!this.sessionId) return this.t("mc.chat.welcomeTitle");
                // ↓ 找到会话。
                const session = this.sessions.find((item) => item.id === this.sessionId);
                // ↓ 返回标题或默认值。
                return session ? (session.title || this.t("mc.chat.untitled")) : this.t("mc.chat.conversations");
            },
            bannerHotlines() {
                // ↓ 优先使用后端随消息返回的安全资源（name 已是当前语言字符串）。
                if (this.safety && this.safety.hotlines && this.safety.hotlines.length) return this.safety.hotlines;
                // ↓ 否则用资源页加载到的热线，并把双语名称转成当前语言字符串。
                return this.hotlines.slice(0, 4).map((item) => ({
                    name: this.pickText(item.name),
                    number: item.number,
                }));
            },
            bannerEmergency() {
                // ↓ 优先使用安全资源中的急救电话。
                if (this.safety && this.safety.emergency && this.safety.emergency.length) return this.safety.emergency;
                // ↓ 兜底：把双语名称转成字符串。
                return this.emergency.slice(0, 3).map((item) => ({
                    name: this.pickText(item.name),
                    number: item.number,
                }));
            },
            bannerStyle() {
                // ↓ 高风险用危险色，中风险用警告色。
                const danger = this.lastRisk && this.lastRisk.level === "high";
                // ↓ 返回样式对象。
                return {
                    borderColor: danger ? "var(--danger)" : "var(--warning)",
                    background: danger ? "var(--danger-soft)" : "var(--warning-soft)",
                };
            },
        },
        // ↓ 挂载：并行加载资源、会话与统计。
        mounted() {
            // ↓ 资源与免责声明。
            this.loadResources();
            // ↓ 会话列表。
            this.loadSessions();
            // ↓ 统计。
            this.loadStats();
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板。
            tagLabel: tagLabel,
            riskBadgeClass: riskBadgeClass,
            sentimentBadgeClass: sentimentBadgeClass,
            telHref: telHref,
            // ↓ 日期格式化。
            fmtDate(value) {
                // ↓ 复用平台格式化。
                return window.AIP.fmtDate(value);
            },
            // ↓ 加载资源：热线与免责声明。
            async loadResources() {
                // ↓ try 包裹；失败不影响聊天。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/mindcare/resources");
                    // ↓ 保存。
                    this.disclaimer = this.pickText(data.disclaimer);
                    this.hotlines = data.hotlines || [];
                    this.emergency = data.emergency || [];
                } catch (err) {
                    // ↓ 安静失败，横幅会使用空列表。
                    this.hotlines = [];
                    this.emergency = [];
                }
            },
            // ↓ 从双语对象中取当前语言文本。
            pickText(obj) {
                // ↓ 空值保护。
                if (!obj) return "";
                // ↓ 当前语言优先，其次英文。
                return obj[this.locale] || obj.en || "";
            },
            // ↓ 加载会话列表。
            async loadSessions() {
                // ↓ 加载状态。
                this.loadingSessions = true;
                // ↓ 清空错误。
                this.loadError = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/mindcare/sessions");
                    // ↓ 保存。
                    this.sessions = data.items || [];
                } catch (err) {
                    // ↓ 记录错误。
                    this.loadError = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loadingSessions = false;
                }
            },
            // ↓ 加载个人统计。
            async loadStats() {
                // ↓ try 包裹：统计失败不影响主流程。
                try {
                    // ↓ 请求。
                    this.stats = await window.AIP.api.get("/api/domain/mindcare/stats");
                } catch (err) {
                    // ↓ 安静失败。
                    this.stats = null;
                }
            },
            // ↓ 重新加载全部。
            reloadAll() {
                // ↓ 资源。
                this.loadResources();
                // ↓ 会话。
                this.loadSessions();
                // ↓ 统计。
                this.loadStats();
            },
            // ↓ 新建对话。
            newChat() {
                // ↓ 清空当前会话。
                this.sessionId = 0;
                this.messages = [];
                this.lastRisk = null;
                this.lastSentiment = null;
                this.safety = null;
                this.input = "";
                // ↓ 聚焦输入框。
                this.focusComposer();
            },
            // ↓ 聚焦输入框。
            focusComposer() {
                // ↓ 等 DOM 更新后聚焦。
                this.$nextTick(() => {
                    // ↓ 存在则聚焦。
                    if (this.$refs.composer) this.$refs.composer.focus();
                });
            },
            // ↓ 使用快捷入口。
            useChip(chip) {
                // ↓ 填入对应语言的起始句。
                this.input = this.t(chip.textKey);
                // ↓ 聚焦。
                this.focusComposer();
            },
            // ↓ 打开会话。
            async openSession(session) {
                // ↓ 避免重复点击。
                if (this.loadingChat) return;
                // ↓ 清空错误。
                this.loadError = "";
                // ↓ 重置上一次的安全资源，避免横幅沿用旧会话。
                this.safety = null;
                // ↓ 加载状态。
                this.loadingChat = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/mindcare/sessions/" + session.id);
                    // ↓ 保存会话与消息。
                    this.sessionId = data.session.id;
                    this.messages = data.messages || [];
                    // ↓ 从消息中恢复最近的风险与情感。
                    this.restoreLastAnalysis();
                    // ↓ 滚动到底部。
                    this.$nextTick(this.scrollChat);
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loadingChat = false;
                }
            },
            // ↓ 从消息里恢复最近分析。
            restoreLastAnalysis() {
                // ↓ 复制并倒序，便于查找最近一条。
                const reversed = this.messages.slice().reverse();
                // ↓ 找最近一条带 meta.risk 的用户消息。
                const withRisk = reversed.find((m) => m.meta && m.meta.risk);
                // ↓ 找到则恢复。
                if (withRisk) {
                    this.lastRisk = withRisk.meta.risk;
                    this.lastSentiment = withRisk.meta.sentiment || null;
                    return;
                }
                // ↓ 退化：找最近带 risk 字段的消息。
                const fallback = reversed.find((m) => m.risk);
                // ↓ 构造最小风险对象。
                this.lastRisk = fallback ? {
                    level: fallback.risk,
                    label: fallback.risk_label || {en: fallback.risk, zh: fallback.risk},
                    score: 0
                } : null;
                // ↓ 情感清空。
                this.lastSentiment = null;
            },
            // ↓ 滚动聊天区到底部。
            scrollChat() {
                // ↓ 取容器。
                const box = this.$refs.chatBox;
                // ↓ 存在则滚动。
                if (box) box.scrollTop = box.scrollHeight;
            },
            // ↓ 发送消息。
            async send() {
                // ↓ 内容。
                const text = this.input.trim();
                // ↓ 空或正在发送则返回。
                if (!text || this.sending) return;
                // ↓ 清空输入。
                this.input = "";
                // ↓ 发送状态。
                this.sending = true;
                // ↓ 本地追加用户气泡（服务器返回后会整体刷新）。
                this.messages.push({role: "user", content: text, created_at: new Date().toISOString()});
                // ↓ 滚动。
                this.$nextTick(this.scrollChat);
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/mindcare/chat", {
                        message: text,
                        session_id: this.sessionId,
                        locale: this.locale,
                    });
                    // ↓ 更新会话 ID。
                    this.sessionId = data.session_id;
                    // ↓ 保存风险/情感/资源。
                    this.lastRisk = data.risk;
                    this.lastSentiment = data.sentiment;
                    this.safety = data.safety_resources || null;
                    // ↓ 如果后端给了免责声明则更新。
                    if (data.disclaimer) this.disclaimer = data.disclaimer;
                    // ↓ 重新拉取消息，确保 ID、时间和元信息与服务端一致。
                    await this.reloadMessages();
                    // ↓ 刷新会话列表与统计。
                    this.loadSessions();
                    this.loadStats();
                } catch (err) {
                    // ↓ 恢复输入，方便重试。
                    this.input = text;
                    // ↓ 追加错误气泡。
                    this.messages.push({role: "bot", content: this.t("mc.chat.error") + " " + err.message});
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束发送。
                    this.sending = false;
                    // ↓ 滚动。
                    this.$nextTick(this.scrollChat);
                }
            },
            // ↓ 重新拉取当前会话消息。
            async reloadMessages() {
                // ↓ 没有会话则跳过。
                if (!this.sessionId) return;
                // ↓ 请求。
                const data = await window.AIP.api.get("/api/domain/mindcare/sessions/" + this.sessionId);
                // ↓ 保存。
                this.messages = data.messages || [];
                // ↓ 恢复分析。
                this.restoreLastAnalysis();
                // ↓ 滚动。
                this.$nextTick(this.scrollChat);
            },
            // ↓ 删除会话。
            async removeSession(session) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("common.delete"), this.t("mc.chat.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ try 包裹。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/mindcare/sessions/" + session.id);
                    // ↓ 如果删的是当前会话，清空。
                    if (this.sessionId === session.id) this.newChat();
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 刷新列表与统计。
                    this.loadSessions();
                    this.loadStats();
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、心情日记视图
       ------------------------------------------------------------------ */
    const MoodView = {
        // ↓ 组件名。
        name: "MindCareMood",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mc.mood.title') }}</h1>
            <p class="page-sub">{{ t('mc.mood.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误提示 -->
        <div v-if="error" class="card" style="border-color:var(--danger);background:var(--danger-soft);">
          <div class="card-body between">
            <span class="small" style="color:var(--danger);">{{ error }}</span>
            <button class="btn btn-sm btn-ghost" @click="load">{{ t('mc.mood.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 概览统计 -->
        <div class="grid grid-4" v-if="trend">
          <div class="card stat-card">
            <div class="stat-label">{{ t('mc.mood.averageMood') }}</div>
            <div class="stat-value">{{ avgMood }}<span class="faint" style="font-size:14px;"> / 10</span></div>
            <div class="stat-foot">{{ t('mc.mood.entries') }} {{ entriesCount }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('mc.mood.averageAnxiety') }}</div>
            <div class="stat-value">{{ avgAnxiety }}<span class="faint" style="font-size:14px;"> / 10</span></div>
            <div class="stat-foot">{{ t('mc.mood.trendSub') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('mc.mood.streak') }}</div>
            <div class="stat-value">{{ streak }}<span class="faint" style="font-size:14px;"> {{ t('mc.mood.days') }}</span></div>
            <div class="stat-foot">{{ t('mc.mood.streakHint') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('mc.mood.averageSleep') }}</div>
            <div class="stat-value">{{ avgSleep }}<span class="faint" style="font-size:14px;"> h</span></div>
            <div class="stat-foot">{{ t('mc.mood.entries') }} {{ entriesCount }}</div>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：记录表单 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mc.mood.entry') }}</div>
                <span class="badge badge-accent">{{ t('mc.mood.private') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 心情滑块 -->
                <div class="field">
                  <label class="label">{{ t('mc.mood.mood') }} <span class="mono">{{ form.mood }}</span> / 10</label>
                  <input class="input" type="range" min="1" max="10" step="1" v-model.number="form.mood" />
                  <div class="between faint small"><span>1</span><span>10</span></div>
                </div>
                <!-- ↓ 焦虑滑块 -->
                <div class="field">
                  <label class="label">{{ t('mc.mood.anxiety') }} <span class="mono">{{ form.anxiety }}</span> / 10</label>
                  <input class="input" type="range" min="1" max="10" step="1" v-model.number="form.anxiety" />
                  <div class="between faint small"><span>1</span><span>10</span></div>
                </div>
                <!-- ↓ 睡眠小时 -->
                <div class="field">
                  <label class="label">{{ t('mc.mood.sleep') }}</label>
                  <input class="input" type="number" min="0" max="24" step="0.5" v-model.number="form.sleep_hours" />
                </div>
                <!-- ↓ 标签 -->
                <div class="field">
                  <label class="label">{{ t('mc.mood.tags') }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <button v-for="tag in tagOptions" :key="tag" class="chip" @click="toggleTag(tag)"
                            :style="isTag(tag) ? { background: 'var(--accent)', color: '#fff', borderColor: 'var(--accent)' } : {}">
                      {{ tagLabel(tag, t) }}
                    </button>
                  </div>
                  <div class="hint">{{ t('mc.mood.tagsHint') }}</div>
                </div>
                <!-- ↓ 备注 -->
                <div class="field">
                  <label class="label">{{ t('mc.mood.note') }}</label>
                  <textarea class="textarea" rows="3" v-model="form.note" :placeholder="t('mc.mood.notePlaceholder')"></textarea>
                </div>
                <div class="row between">
                  <span class="hint">{{ t('mc.mood.privacyHint') }}</span>
                  <button class="btn btn-primary" :disabled="saving" @click="save">
                    <span v-if="saving" class="btn-spinner"></span>
                    <Icon v-else name="check" :size="15" />
                    <span>{{ t('mc.mood.save') }}</span>
                  </button>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：趋势与分布 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mc.mood.trend') }}</div>
                <span class="badge">{{ trend ? trend.points.length : 0 }} {{ t('mc.mood.points') }}</span>
              </div>
              <div class="card-body">
                <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
                <div v-else-if="!trend || trend.points.length === 0" class="empty" style="padding:36px 16px;">
                  <div class="empty-icon"><Icon name="chart" /></div>
                  <div class="empty-title">{{ t('mc.mood.noEntries') }}</div>
                  <div class="empty-text">{{ t('mc.mood.noEntriesText') }}</div>
                </div>
                <div v-else ref="trendChart" class="chart"></div>
                <p class="hint mt-8" v-if="trend && trend.points.length">{{ t('mc.mood.trendSub') }}</p>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mc.mood.distribution') }}</div></div>
              <div class="card-body">
                <div v-if="!loading && trend && trend.points.length" ref="distChart" class="chart sm"></div>
                <div v-else class="muted small">{{ t('mc.mood.noEntries') }}</div>
              </div>
            </section>
          </div>
        </div>

        <!-- ↓ 最近记录 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('mc.mood.recent') }}</div>
            <span class="badge">{{ entries.length }}</span>
          </div>
          <div class="card-body">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="entries.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('mc.mood.noEntries') }}</div>
              <div class="empty-text">{{ t('mc.mood.noEntriesText') }}</div>
            </div>
            <div v-else class="stack">
              <div v-for="m in entries" :key="m.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:12px 14px;">
                  <div class="between">
                    <div class="row" style="gap:8px;flex-wrap:wrap;">
                      <span class="badge badge-accent">{{ t('mc.mood.mood') }} {{ m.mood }}</span>
                      <span class="badge badge-warning">{{ t('mc.mood.anxiety') }} {{ m.anxiety }}</span>
                      <span class="badge">{{ t('mc.mood.sleep') }} {{ m.sleep_hours }}h</span>
                      <span v-for="tag in m.tags" :key="tag" class="badge">{{ tagLabel(tag, t) }}</span>
                    </div>
                    <span class="faint small">{{ fmtDate(m.created_at) }}</span>
                  </div>
                  <p v-if="m.note" class="small mt-8" style="margin-bottom:0;">{{ m.note }}</p>
                </div>
              </div>
            </div>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                entries: [],       // ↓ 最近记录。
                trend: null,       // ↓ 趋势数据。
                stats: null,       // ↓ 个人统计（连续天数）。
                loading: true,     // ↓ 加载中。
                saving: false,     // ↓ 保存中。
                error: "",         // ↓ 错误信息。
                // ↓ 表单。
                form: {
                    mood: 6,
                    anxiety: 5,
                    sleep_hours: 7.5,
                    tags: [],
                    note: "",
                },
                // ↓ 可选标签。
                tagOptions: ["academic", "sleep", "anxiety", "relationships", "health", "general"],
                trendChart: null,  // ↓ ECharts 实例。
                distChart: null,   // ↓ ECharts 实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t;
            },
            avgMood() {
                // ↓ 趋势平均值。
                return this.trend && this.trend.average ? this.trend.average.mood : 0;
            },
            avgAnxiety() {
                // ↓ 平均焦虑。
                return this.trend && this.trend.average ? this.trend.average.anxiety : 0;
            },
            avgSleep() {
                // ↓ 平均睡眠。
                return this.trend && this.trend.average ? this.trend.average.sleep : 0;
            },
            entriesCount() {
                // ↓ 记录条数。
                return this.entries.length;
            },
            streak() {
                // ↓ 连续天数。
                return this.stats ? this.stats.streak_days : 0;
            },
        },
        // ↓ 监听语言切换：图表文案是命令式渲染的，需要手动重绘。
        watch: {
            locale() {
                // ↓ 等模板更新后重绘。
                this.$nextTick(this.renderCharts);
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载数据。
            this.load();
        },
        // ↓ 卸载：销毁图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 趋势图。
            if (this.trendChart) this.trendChart.dispose();
            // ↓ 分布图。
            if (this.distChart) this.distChart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板。
            tagLabel: tagLabel,
            // ↓ 日期格式化。
            fmtDate(value) {
                // ↓ 复用平台。
                return window.AIP.fmtDate(value);
            },
            // ↓ 是否已选标签。
            isTag(tag) {
                // ↓ 查找。
                return this.form.tags.indexOf(tag) >= 0;
            },
            // ↓ 切换标签。
            toggleTag(tag) {
                // ↓ 找到下标。
                const idx = this.form.tags.indexOf(tag);
                // ↓ 已选则移除。
                if (idx >= 0) this.form.tags.splice(idx, 1);
                // ↓ 未选则添加。
                else this.form.tags.push(tag);
            },
            // ↓ 加载全部数据。
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 并行请求：记录、趋势、统计。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/mindcare/moods?limit=50"),
                        window.AIP.api.get("/api/domain/mindcare/moods/trend?days=30"),
                        window.AIP.api.get("/api/domain/mindcare/stats"),
                    ]);
                    // ↓ 保存。
                    this.entries = results[0].items || [];
                    this.trend = results[1];
                    this.stats = results[2];
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 保存记录。
            async save() {
                // ↓ 防重复。
                if (this.saving) return;
                // ↓ 保存状态。
                this.saving = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    await window.AIP.api.post("/api/domain/mindcare/moods", {
                        mood: this.form.mood,
                        anxiety: this.form.anxiety,
                        sleep_hours: this.form.sleep_hours,
                        tags: this.form.tags,
                        note: this.form.note,
                    });
                    // ↓ 提示。
                    window.AIP.toast(this.t("mc.mood.saved"), "success");
                    // ↓ 清空备注与标签，保留滑块方便连续记录。
                    this.form.note = "";
                    this.form.tags = [];
                    // ↓ 重新加载。
                    await this.load();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            // ↓ 渲染两张图。
            renderCharts() {
                // ↓ 趋势图：有数据和容器才画。
                if (this.trend && this.trend.points.length && this.$refs.trendChart) {
                    // ↓ 主题色。
                    const accent = window.AIP.accent();
                    // ↓ 文本色。
                    const text = cssVar("--muted", "#64748b");
                    // ↓ 分隔线色。
                    const line = cssVar("--line", "#e3dfd4");
                    // ↓ 焦虑色。
                    const warning = cssVar("--warning", "#a75b07");
                    // ↓ 日期。
                    const dates = this.trend.points.map((point) => point.date.slice(5));
                    // ↓ 心情。
                    const moods = this.trend.points.map((point) => point.mood);
                    // ↓ 焦虑。
                    const anxieties = this.trend.points.map((point) => point.anxiety);
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "axis"},
                        legend: {
                            data: [this.t("mc.mood.chartMood"), this.t("mc.mood.chartAnxiety"), this.t("mc.mood.chartMoving")],
                            textStyle: {color: text, fontSize: 10},
                            top: 0,
                        },
                        grid: {left: 34, right: 14, top: 34, bottom: 26},
                        xAxis: {
                            type: "category",
                            data: dates,
                            axisLabel: {color: text, fontSize: 9},
                            axisLine: {lineStyle: {color: line}},
                        },
                        yAxis: {
                            type: "value",
                            min: 0,
                            max: 10,
                            axisLabel: {color: text, fontSize: 9},
                            splitLine: {lineStyle: {color: line}},
                        },
                        series: [
                            {
                                name: this.t("mc.mood.chartMood"),
                                type: "line",
                                smooth: true,
                                symbolSize: 5,
                                data: moods,
                                lineStyle: {width: 2.2, color: accent},
                                itemStyle: {color: accent},
                                areaStyle: {opacity: 0.08, color: accent},
                            },
                            {
                                name: this.t("mc.mood.chartAnxiety"),
                                type: "line",
                                smooth: true,
                                symbolSize: 4,
                                data: anxieties,
                                lineStyle: {width: 1.5, color: warning},
                                itemStyle: {color: warning},
                            },
                            {
                                name: this.t("mc.mood.chartMoving"),
                                type: "line",
                                smooth: true,
                                symbol: "none",
                                data: this.trend.moving_average || [],
                                lineStyle: {width: 1.4, type: "dashed", color: text},
                                itemStyle: {color: text},
                            },
                        ],
                    };
                    // ↓ 销毁旧实例。
                    if (this.trendChart) this.trendChart.dispose();
                    // ↓ 创建。
                    this.trendChart = window.AIP.chart(this.$refs.trendChart, option);
                }
                // ↓ 分布图。
                if (this.trend && this.trend.points.length && this.$refs.distChart) {
                    // ↓ 文本色。
                    const text = cssVar("--muted", "#64748b");
                    // ↓ 分布数据。
                    const distribution = this.trend.distribution || {low: 0, mid: 0, high: 0};
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "item"},
                        legend: {bottom: 0, textStyle: {color: text, fontSize: 10}},
                        series: [{
                            type: "pie",
                            radius: ["42%", "68%"],
                            center: ["50%", "44%"],
                            itemStyle: {borderColor: "transparent", borderWidth: 2},
                            label: {color: text, fontSize: 10},
                            data: [
                                {
                                    name: this.t("mc.mood.low"),
                                    value: distribution.low || 0,
                                    itemStyle: {color: "#94a3b8"}
                                },
                                {
                                    name: this.t("mc.mood.mid"),
                                    value: distribution.mid || 0,
                                    itemStyle: {color: cssVar("--warning", "#a75b07")}
                                },
                                {
                                    name: this.t("mc.mood.high"),
                                    value: distribution.high || 0,
                                    itemStyle: {color: window.AIP.accent()}
                                },
                            ],
                        }],
                    };
                    // ↓ 销毁旧实例。
                    if (this.distChart) this.distChart.dispose();
                    // ↓ 创建。
                    this.distChart = window.AIP.chart(this.$refs.distChart, option);
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、接地练习视图
       ------------------------------------------------------------------ */
    const ExercisesView = {
        // ↓ 组件名。
        name: "MindCareExercises",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mc.ex.title') }}</h1>
            <p class="page-sub">{{ t('mc.ex.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误提示 -->
        <div v-if="error" class="card" style="border-color:var(--danger);background:var(--danger-soft);">
          <div class="card-body between">
            <span class="small" style="color:var(--danger);">{{ error }}</span>
            <button class="btn btn-sm btn-ghost" @click="load">{{ t('mc.ex.retry') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：练习列表 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mc.ex.list') }}</div>
                <span class="badge">{{ items.length }}</span>
              </div>
              <div class="card-body" style="max-height:560px;overflow-y:auto;">
                <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
                <div v-else-if="items.length === 0" class="empty">
                  <div class="empty-icon"><Icon name="activity" /></div>
                  <div class="empty-title">{{ t('mc.ex.noItems') }}</div>
                </div>
                <div v-else class="stack" style="gap:8px;">
                  <button v-for="ex in items" :key="ex.id" class="card" @click="select(ex)"
                          :style="selected && selected.id === ex.id ? { boxShadow: 'none', borderColor: 'var(--accent)', background: 'var(--accent-soft)' } : { boxShadow: 'none' }">
                    <div class="card-body" style="padding:12px 14px;text-align:left;">
                      <div class="between">
                        <div class="strong small">{{ ex.title[locale] }}</div>
                        <span class="badge">{{ Math.round(ex.duration_sec / 60) }} {{ t('mc.ex.minutes') }}</span>
                      </div>
                      <p class="faint small" style="margin:6px 0 0;">{{ ex.desc[locale] }}</p>
                    </div>
                  </button>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：计时引导 -->
          <div class="stack">
            <section v-if="selected" class="card">
              <div class="card-head">
                <div class="card-title">{{ selected.title[locale] }}</div>
                <span class="badge badge-accent">{{ stepIndex + 1 }} / {{ selected.steps.length }}</span>
              </div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ selected.desc[locale] }}</p>
                <!-- ↓ 计时器 -->
                <div class="between mt-8">
                  <div>
                    <div class="stat-label">{{ t('mc.ex.currentStep') }}</div>
                    <div class="strong">{{ currentStep.title[locale] }}</div>
                  </div>
                  <div class="mono strong" style="font-size:28px;">{{ timerText }}</div>
                </div>
                <!-- ↓ 当前步骤正文 -->
                <div class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px;">
                    <p class="small" style="margin:0;">{{ currentStep.body[locale] }}</p>
                  </div>
                </div>
                <!-- ↓ 总进度条 -->
                <div class="bar mt-16"><div class="bar-fill" :style="{ width: progress + '%', background: 'var(--accent)' }"></div></div>
                <!-- ↓ 控制按钮 -->
                <div class="row mt-16" style="gap:8px;flex-wrap:wrap;">
                  <button class="btn btn-primary" @click="toggle">
                    <Icon :name="running ? 'x' : 'play'" :size="15" />
                    {{ running ? t('mc.ex.pause') : (remaining > 0 && progress > 0 ? t('mc.ex.resume') : t('mc.ex.start')) }}
                  </button>
                  <button class="btn btn-ghost" @click="reset">
                    <Icon name="refresh" :size="15" /> {{ t('mc.ex.reset') }}
                  </button>
                  <span class="hint">{{ t('mc.ex.timerHint') }}</span>
                </div>
                <!-- ↓ 全部步骤列表 -->
                <div class="stack mt-16" style="gap:8px;">
                  <div v-for="(step, i) in selected.steps" :key="i" class="row"
                       :style="{ alignItems: 'flex-start', opacity: i > stepIndex ? 0.62 : 1 }">
                    <span class="badge" :class="i < stepIndex ? 'badge-success' : (i === stepIndex ? 'badge-accent' : '')">{{ i + 1 }}</span>
                    <div>
                      <div class="small strong">{{ step.title[locale] }}</div>
                      <div class="faint small">{{ step.body[locale] }}</div>
                      <div class="faint small mono">{{ step.seconds }}s</div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
            <!-- ↓ 未选择提示 -->
            <section v-else class="card">
              <div class="empty" style="padding:48px 20px;">
                <div class="empty-icon"><Icon name="activity" /></div>
                <div class="empty-title">{{ t('mc.ex.selectPrompt') }}</div>
                <div class="empty-text">{{ t('mc.ex.subtitle') }}</div>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],        // ↓ 练习列表。
                loading: true,    // ↓ 加载中。
                error: "",        // ↓ 错误。
                selected: null,   // ↓ 当前练习。
                stepIndex: 0,     // ↓ 当前步骤下标。
                remaining: 0,     // ↓ 当前步骤剩余秒数。
                running: false,   // ↓ 是否正在计时。
                timerId: null,    // ↓ setInterval 句柄。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t;
            },
            currentStep() {
                // ↓ 没有选择时返回空占位，避免模板访问 null。
                if (!this.selected || !this.selected.steps.length) return {title: {}, body: {}, seconds: 0};
                // ↓ 边界保护。
                return this.selected.steps[Math.min(this.stepIndex, this.selected.steps.length - 1)];
            },
            timerText() {
                // ↓ 格式化为 mm:ss。
                return mmss(this.remaining);
            },
            progress() {
                // ↓ 没有选择时为 0。
                if (!this.selected || !this.selected.steps.length) return 0;
                // ↓ 已完成的秒数。
                let elapsed = 0;
                // ↓ 累加当前步骤之前的步骤。
                for (let i = 0; i < this.stepIndex; i += 1) {
                    // ↓ 累加。
                    elapsed += Number(this.selected.steps[i].seconds || 0);
                }
                // ↓ 加上当前步骤已过去的秒数。
                elapsed += Math.max(0, Number(this.currentStep.seconds || 0) - this.remaining);
                // ↓ 总秒数。
                let total = 0;
                // ↓ 逐步骤累加。
                for (let i = 0; i < this.selected.steps.length; i += 1) {
                    // ↓ 累加。
                    total += Number(this.selected.steps[i].seconds || 0);
                }
                // ↓ 百分比。
                return total > 0 ? Math.min(100, Math.round(elapsed / total * 100)) : 0;
            },
        },
        // ↓ 挂载：加载练习。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载：清理计时器。
        beforeUnmount() {
            // ↓ 停止。
            this.stopTimer();
        },
        // ↓ 方法。
        methods: {
            // ↓ 加载练习。
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/mindcare/exercises");
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 默认选中第一个。
                    if (this.items.length) this.select(this.items[0]);
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 选择练习。
            select(exercise) {
                // ↓ 先停掉正在跑的计时器。
                this.stopTimer();
                // ↓ 保存选择。
                this.selected = exercise;
                // ↓ 回到第一步。
                this.stepIndex = 0;
                // ↓ 当前步骤剩余时间。
                this.remaining = exercise.steps && exercise.steps.length ? Number(exercise.steps[0].seconds || 0) : 0;
                // ↓ 未运行。
                this.running = false;
            },
            // ↓ 开始/暂停。
            toggle() {
                // ↓ 正在运行则暂停。
                if (this.running) {
                    this.pause();
                    return;
                }
                // ↓ 否则开始。
                this.start();
            },
            // ↓ 开始计时。
            start() {
                // ↓ 没有选择或没有步骤则返回。
                if (!this.selected || !this.selected.steps.length) return;
                // ↓ 如果已经到末尾，从头开始。
                if (this.remaining <= 0) {
                    this.stepIndex = 0;
                    this.remaining = Number(this.selected.steps[0].seconds || 0);
                }
                // ↓ 清除旧计时器，防止重复。
                this.stopTimer();
                // ↓ 标记运行。
                this.running = true;
                // ↓ 每秒 tick。
                this.timerId = setInterval(() => this.tick(), 1000);
            },
            // ↓ 暂停。
            pause() {
                // ↓ 标记停止。
                this.running = false;
                // ↓ 清除计时器。
                this.stopTimer();
            },
            // ↓ 重置。
            reset() {
                // ↓ 停止。
                this.stopTimer();
                // ↓ 未运行。
                this.running = false;
                // ↓ 回到第一步。
                this.stepIndex = 0;
                // ↓ 恢复第一步时间。
                this.remaining = this.selected && this.selected.steps.length ? Number(this.selected.steps[0].seconds || 0) : 0;
            },
            // ↓ 清除计时器。
            stopTimer() {
                // ↓ 有句柄则清除。
                if (this.timerId) {
                    clearInterval(this.timerId);
                    this.timerId = null;
                }
            },
            // ↓ 每秒推进。
            tick() {
                // ↓ 未运行或无选择则忽略。
                if (!this.running || !this.selected) return;
                // ↓ 还有剩余秒数。
                if (this.remaining > 1) {
                    this.remaining -= 1;
                    return;
                }
                // ↓ 当前步骤结束：还有下一步则进入下一步。
                if (this.stepIndex < this.selected.steps.length - 1) {
                    this.stepIndex += 1;
                    this.remaining = Number(this.selected.steps[this.stepIndex].seconds || 0);
                    return;
                }
                // ↓ 全部完成。
                this.remaining = 0;
                this.running = false;
                this.stopTimer();
                // ↓ 提示。
                window.AIP.toast(this.t("mc.ex.completed"), "success");
            },
        },
    };

    /* ------------------------------------------------------------------
       五、资源与隐私视图（管理员额外看到告警总览）
       ------------------------------------------------------------------ */
    const ResourcesView = {
        // ↓ 组件名。
        name: "MindCareResources",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mc.res.title') }}</h1>
            <p class="page-sub">{{ t('mc.res.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载/错误 -->
        <div v-if="loading" class="card"><div class="card-body table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card" style="border-color:var(--danger);background:var(--danger-soft);">
          <div class="card-body between">
            <span class="small" style="color:var(--danger);">{{ error }}</span>
            <button class="btn btn-sm btn-ghost" @click="load">{{ t('mc.res.retry') }}</button>
          </div>
        </div>

        <template v-else-if="data">
          <!-- ↓ 演示数据警告：必须让用户知道号码需要核实 -->
          <div class="card" style="border-color:var(--warning);background:var(--warning-soft);">
            <div class="card-body">
              <div class="strong" style="color:var(--warning);">
                <Icon name="alert" :size="15" /> {{ pick(data.meta.title) }}
              </div>
              <p class="small" style="margin:6px 0 0;">{{ pick(data.meta.note) }}</p>
            </div>
          </div>

          <!-- ↓ 急救号码 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('mc.res.emergency') }}</div>
              <span class="badge badge-danger">{{ t('mc.res.telHint') }}</span>
            </div>
            <div class="card-body">
              <div class="grid grid-4">
                <a v-for="item in data.emergency" :key="item.id" class="card stat-card"
                   :href="telHref(item.number)" style="text-decoration:none;">
                  <div class="stat-label">{{ pick(item.name) }}</div>
                  <div class="stat-value" style="font-size:24px;">{{ item.number }}</div>
                  <div class="stat-foot">{{ pick(item.region) }}</div>
                </a>
              </div>
            </div>
          </section>

          <div class="split mt-16">
            <!-- ↓ 左栏：热线与自助 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('mc.res.hotlines') }}</div>
                  <span class="badge">{{ data.hotlines.length }}</span>
                </div>
                <div class="card-body">
                  <div v-for="item in data.hotlines" :key="item.id" class="between"
                       style="padding:10px 0;border-bottom:1px solid var(--line);gap:10px;">
                    <div>
                      <div class="small strong">{{ pick(item.name) }}</div>
                      <div class="faint small">{{ pick(item.region) }} · {{ pick(item.hours) }}</div>
                      <div class="faint small">{{ pick(item.note) }}</div>
                    </div>
                    <div class="row" style="gap:6px;">
                      <span v-if="item.demo" class="badge">{{ t('mc.res.demoBadge') }}</span>
                      <a class="btn btn-sm btn-ghost" :href="telHref(item.number)">{{ item.number }}</a>
                    </div>
                  </div>
                </div>
              </section>

              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('mc.res.selfHelp') }}</div></div>
                <div class="card-body">
                  <div class="grid grid-2">
                    <div v-for="item in data.self_help" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="small strong">{{ pick(item.title) }}</div>
                        <p class="small muted" style="margin:6px 0 0;">{{ pick(item.body) }}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('mc.res.campus') }}</div></div>
                <div class="card-body">
                  <ul class="muted small" style="padding-left:18px;margin:0;">
                    <li v-for="(item, i) in data.campus" :key="i">{{ pick(item) }}</li>
                  </ul>
                </div>
              </section>
            </div>

            <!-- ↓ 右栏：隐私、数据控制、模型卡片 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('mc.res.privacy') }}</div>
                  <span class="badge badge-success">{{ t('mc.res.localOnly') }}</span>
                </div>
                <div class="card-body">
                  <ul class="muted small" style="padding-left:18px;margin:0;">
                    <li v-for="(point, i) in privacyPoints" :key="i">{{ pick(point) }}</li>
                  </ul>
                  <div class="divider"></div>
                  <div class="label">{{ t('mc.res.dataControl') }}</div>
                  <p class="small muted">{{ t('mc.res.dataControlText') }}</p>
                  <button class="btn btn-danger" :disabled="deleting" @click="deleteData">
                    <span v-if="deleting" class="btn-spinner"></span>
                    <Icon v-else name="trash" :size="15" />
                    <span>{{ t('mc.res.deleteData') }}</span>
                  </button>
                </div>
              </section>

              <!-- ↓ 模型卡片：展示训练指标，满足可审计要求 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('mc.res.modelCard') }}</div></div>
                <div class="card-body">
                  <div class="kv"><span class="faint">{{ t('mc.res.modelTrained') }}</span><span class="mono">{{ fmtDate(model.trained_at) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('mc.res.modelSamples') }}</span><span class="mono">{{ modelSamples }}</span></div>
                  <div class="kv"><span class="faint">{{ t('mc.res.modelSentiment') }}</span><span class="mono">{{ modelAccuracy('sentiment_svm') }}</span></div>
                  <div class="kv"><span class="faint">{{ t('mc.res.modelNB') }}</span><span class="mono">{{ modelAccuracy('sentiment_nb') }}</span></div>
                  <div class="kv"><span class="faint">{{ t('mc.res.modelRisk') }}</span><span class="mono">{{ modelAccuracy('risk_tree') }}</span></div>
                  <div class="divider"></div>
                  <p class="hint" style="margin:0;">{{ t('mc.res.modelNote') }}</p>
                </div>
              </section>
            </div>
          </div>

          <!-- ↓ 管理员安全总览 -->
          <section v-if="isAdmin" class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('mc.res.adminSafety') }}</div>
              <span class="badge badge-danger">{{ t('mc.res.openAlerts') }} {{ admin ? admin.totals.open_alerts : 0 }}</span>
            </div>
            <div class="card-body">
              <div v-if="adminLoading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="adminError" class="muted small">{{ adminError }}</div>
              <div v-else-if="admin">
                <div class="grid grid-3">
                  <div class="card stat-card">
                    <div class="stat-label">{{ t('mc.res.sessions') }}</div>
                    <div class="stat-value">{{ admin.totals.sessions }}</div>
                  </div>
                  <div class="card stat-card">
                    <div class="stat-label">{{ t('mc.res.activeUsers') }}</div>
                    <div class="stat-value">{{ admin.totals.active_users }}</div>
                  </div>
                  <div class="card stat-card">
                    <div class="stat-label">{{ t('mc.res.openAlerts') }}</div>
                    <div class="stat-value">{{ admin.totals.open_alerts }}</div>
                  </div>
                </div>
                <div class="grid grid-2 mt-16">
                  <div>
                    <div class="label">{{ t('mc.res.riskDistribution') }}</div>
                    <div ref="riskChart" class="chart sm"></div>
                  </div>
                  <div>
                    <div class="label">{{ t('mc.res.alerts') }}</div>
                    <div v-if="!admin.alerts.length" class="muted small">{{ t('mc.res.noAlerts') }}</div>
                    <div v-else class="table-wrap" style="max-height:320px;overflow-y:auto;">
                      <table class="table">
                        <thead>
                          <tr>
                            <th>{{ t('mc.res.user') }}</th>
                            <th>{{ t('mc.res.trigger') }}</th>
                            <th>{{ t('common.status') }}</th>
                            <th>{{ t('mc.res.time') }}</th>
                            <th class="right">{{ t('common.actions') }}</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="alert in admin.alerts" :key="alert.id">
                            <td class="small">{{ alert.username }}</td>
                            <td class="small" style="max-width:260px;">{{ alert.trigger }}</td>
                            <td><span class="badge" :class="statusBadge(alert.status)">{{ t('mc.res.status.' + alert.status) }}</span></td>
                            <td class="faint small nowrap">{{ fmtDate(alert.created_at) }}</td>
                            <td>
                              <button v-if="alert.status === 'open'" class="btn btn-sm btn-ghost" @click="acknowledge(alert)">
                                {{ t('mc.res.acknowledge') }}
                              </button>
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </template>
        <div v-else class="empty">
          <div class="empty-icon"><Icon name="shield" /></div>
          <div class="empty-title">{{ t('mc.res.empty') }}</div>
          <div class="empty-text">{{ t('mc.res.subtitle') }}</div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                data: null,          // ↓ 资源数据。
                loading: true,       // ↓ 加载中。
                error: "",           // ↓ 错误。
                deleting: false,     // ↓ 删除中。
                admin: null,         // ↓ 管理员总览。
                adminLoading: false, // ↓ 管理员加载中。
                adminError: "",      // ↓ 管理员错误。
                riskChart: null,     // ↓ 风险分布图。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t;
            },
            isAdmin() {
                // ↓ 当前用户是否管理员。
                return !!(window.AIP.state.user && window.AIP.state.user.role === "admin");
            },
            privacyPoints() {
                // ↓ 安全取隐私条目。
                return this.data && this.data.privacy && this.data.privacy.points ? this.data.privacy.points : [];
            },
            model() {
                // ↓ 模型元数据。
                return this.data && this.data.model ? this.data.model : {};
            },
            modelSamples() {
                // ↓ 情感与风险样本量拼接。
                const dataset = this.model.dataset || {};
                return (dataset.sentiment_samples || 0) + " / " + (dataset.risk_samples || 0);
            },
        },
        // ↓ 监听语言切换：重绘风险分布图。
        watch: {
            locale() {
                // ↓ 管理员且已有数据时重绘。
                if (this.isAdmin && this.admin) this.$nextTick(this.renderRiskChart);
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载资源。
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 销毁。
            if (this.riskChart) this.riskChart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板。
            telHref: telHref,
            riskBadgeClass: riskBadgeClass,
            // ↓ 取双语文本。
            pick(obj) {
                // ↓ 空值保护。
                if (!obj) return "";
                // ↓ 当前语言优先。
                return obj[this.locale] || obj.en || "";
            },
            // ↓ 日期格式化。
            fmtDate(value) {
                // ↓ 复用平台。
                return window.AIP.fmtDate(value);
            },
            // ↓ 模型准确率百分比。
            modelAccuracy(key) {
                // ↓ 取指标。
                const metrics = this.model.metrics || {};
                // ↓ 取准确率。
                const accuracy = metrics[key] ? metrics[key].accuracy : 0;
                // ↓ 转百分比。
                return Math.round(Number(accuracy || 0) * 100) + "%";
            },
            // ↓ 告警状态徽标。
            statusBadge(status) {
                // ↓ open=危险，acknowledged=警告，resolved=成功。
                return status === "open" ? "badge-danger" : (status === "acknowledged" ? "badge-warning" : "badge-success");
            },
            // ↓ 加载资源。
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    this.data = await window.AIP.api.get("/api/domain/mindcare/resources");
                    // ↓ 管理员加载总览。
                    if (this.isAdmin) this.loadAdmin();
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 加载管理员总览。
            async loadAdmin() {
                // ↓ 加载状态。
                this.adminLoading = true;
                // ↓ 清空错误。
                this.adminError = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    this.admin = await window.AIP.api.get("/api/domain/mindcare/admin/overview");
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderRiskChart);
                } catch (err) {
                    // ↓ 错误。
                    this.adminError = err.message;
                } finally {
                    // ↓ 结束。
                    this.adminLoading = false;
                }
            },
            // ↓ 渲染风险分布柱状图。
            renderRiskChart() {
                // ↓ 容器与数据检查。
                if (!this.$refs.riskChart || !this.admin) return;
                // ↓ 文本色。
                const text = cssVar("--muted", "#64748b");
                // ↓ 分隔线色。
                const line = cssVar("--line", "#e3dfd4");
                // ↓ 分布。
                const dist = this.admin.risk_distribution || {};
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    grid: {left: 30, right: 12, top: 18, bottom: 26},
                    xAxis: {
                        type: "category",
                        data: [this.t("mc.mood.low"), this.t("mc.mood.mid"), this.t("mc.mood.high")],
                        axisLabel: {color: text, fontSize: 10},
                        axisLine: {lineStyle: {color: line}},
                    },
                    yAxis: {
                        type: "value",
                        minInterval: 1,
                        axisLabel: {color: text, fontSize: 9},
                        splitLine: {lineStyle: {color: line}},
                    },
                    series: [{
                        type: "bar",
                        barWidth: 26,
                        data: [
                            {value: dist.low || 0, itemStyle: {color: cssVar("--success", "#177a58")}},
                            {value: dist.medium || 0, itemStyle: {color: cssVar("--warning", "#a75b07")}},
                            {value: dist.high || 0, itemStyle: {color: cssVar("--danger", "#b3261e")}},
                        ],
                        itemStyle: {borderRadius: [6, 6, 0, 0]},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.riskChart) this.riskChart.dispose();
                // ↓ 创建。
                this.riskChart = window.AIP.chart(this.$refs.riskChart, option);
            },
            // ↓ 标记告警已处理。
            async acknowledge(alert) {
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    await window.AIP.api.patch("/api/domain/mindcare/admin/alerts/" + alert.id, {status: "acknowledged"});
                    // ↓ 提示。
                    window.AIP.toast(this.t("mc.res.acknowledged"), "success");
                    // ↓ 刷新。
                    this.loadAdmin();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除我的全部数据。
            async deleteData() {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("mc.res.deleteData"), this.t("mc.res.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 删除状态。
                this.deleting = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    await window.AIP.api.del("/api/domain/mindcare/mydata");
                    // ↓ 提示。
                    window.AIP.toast(this.t("mc.res.deleted"), "success");
                    // ↓ 管理员刷新总览。
                    if (this.isAdmin) this.loadAdmin();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.deleting = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入伴侣对话。
        home: "chat",
        // ↓ 四个业务视图。
        views: [
            {
                key: "chat",
                icon: "message",
                label: {en: "Companion", zh: "陪伴对话"},
                roles: ["user", "admin"],
                component: CompanionView
            },
            {
                key: "mood",
                icon: "chart",
                label: {en: "Mood diary", zh: "心情日记"},
                roles: ["user", "admin"],
                component: MoodView
            },
            {
                key: "exercises",
                icon: "activity",
                label: {en: "Exercises", zh: "接地练习"},
                roles: ["user", "admin"],
                component: ExercisesView
            },
            {
                key: "resources",
                icon: "shield",
                label: {en: "Resources & privacy", zh: "资源与隐私"},
                roles: ["user", "admin"],
                component: ResourcesView
            },
        ],
        // ↓ 项目文案。
        i18n: {
            en: {
                "mc.chat.title": "Companion",
                "mc.chat.subtitle": "An empathetic listener that notices risk and offers grounded next steps. It never replaces professional care.",
                "mc.chat.newChat": "New conversation",
                "mc.chat.conversations": "Conversations",
                "mc.chat.noSessions": "No conversations yet. Start by writing what is on your mind.",
                "mc.chat.loading": "Loading your conversations…",
                "mc.chat.loadFailed": "Could not load your conversations.",
                "mc.chat.retry": "Retry",
                "mc.chat.welcomeTitle": "A quiet place to start",
                "mc.chat.welcomeText": "You can tell me how your day is going, what is worrying you, or what feels heavy. There is no right way to begin.",
                "mc.chat.welcomeHint": "Private · offline · not a therapist",
                "mc.chat.placeholder": "What is on your mind? (Ctrl+Enter to send)",
                "mc.chat.send": "Send",
                "mc.chat.thinking": "Listening…",
                "mc.chat.error": "The message could not be sent.",
                "mc.chat.you": "You",
                "mc.chat.companion": "MindCare",
                "mc.chat.quickTitle": "Not sure what to say? Start with a feeling:",
                "mc.chat.quickAnxious": "Anxious",
                "mc.chat.quickSad": "Low",
                "mc.chat.quickStressed": "Stressed",
                "mc.chat.quickOkay": "Okay",
                "mc.chat.quickHopeful": "Hopeful",
                "mc.chat.starterAnxious": "I feel anxious and my mind will not slow down.",
                "mc.chat.starterSad": "I feel low today and I do not know why.",
                "mc.chat.starterStressed": "I am stressed about my exams and deadlines.",
                "mc.chat.starterOkay": "I feel okay today, just a little tired.",
                "mc.chat.starterHopeful": "Something went well today and I feel hopeful.",
                "mc.chat.privacy": "Everything stays on this machine. You can delete it at any time from Resources & privacy.",
                "mc.chat.disclaimer": "MindCare is an AI companion for reflection and grounding. It does not diagnose or replace professional mental health care.",
                "mc.chat.riskHighTitle": "Immediate support available",
                "mc.chat.riskMediumTitle": "This deserves real support",
                "mc.chat.riskHighText": "What you are describing may involve serious risk. Please contact a crisis line or emergency service now, and tell someone nearby. I am an AI, not a crisis service.",
                "mc.chat.riskMediumText": "What you are describing sounds heavy. Please consider talking to a counselor or one of the support lines below today.",
                "mc.chat.score": "Concern score",
                "mc.chat.demoResources": "Demo/local resource dataset — verify numbers before relying on them in a real emergency.",
                "mc.chat.deleteConfirm": "Delete this conversation and its messages?",
                "mc.chat.safetyProtocol": "Safety protocol",
                "mc.chat.sentiment": "Sentiment",
                "mc.chat.risk": "Risk",
                "mc.chat.statSessions": "Conversations",
                "mc.chat.statMoods": "Mood entries",
                "mc.chat.statStreak": "Day streak",
                "mc.chat.howTitle": "How MindCare listens",
                "mc.chat.how1": "A trained SVM reads the emotional tone of your message.",
                "mc.chat.how2": "A decision tree estimates risk, and explicit crisis language always overrides it.",
                "mc.chat.how3": "Relevant CBT reflections and questions are retrieved, then ranked by a character n-gram model.",
                "mc.chat.how4": "If risk is high, the reply switches to a safety protocol with hotlines and emergency steps.",
                "mc.chat.sessionMessages": "messages",
                "mc.chat.untitled": "Untitled conversation",
                "mc.chat.open": "Open",
                "mc.chat.crisis": "Crisis",
                "mc.mood.title": "Mood diary",
                "mc.mood.subtitle": "Track how you feel over time. Patterns are easier to see when they are written down.",
                "mc.mood.entry": "New entry",
                "mc.mood.mood": "Mood",
                "mc.mood.anxiety": "Anxiety",
                "mc.mood.sleep": "Sleep (hours)",
                "mc.mood.tags": "Tags",
                "mc.mood.note": "Note",
                "mc.mood.notePlaceholder": "What happened today? What helped, even a little?",
                "mc.mood.save": "Save entry",
                "mc.mood.saved": "Entry saved.",
                "mc.mood.saveFailed": "Could not save the entry.",
                "mc.mood.recent": "Recent entries",
                "mc.mood.noEntries": "No entries yet",
                "mc.mood.noEntriesText": "Add your first entry to start the trend line.",
                "mc.mood.trend": "Mood and anxiety trend",
                "mc.mood.trendSub": "Daily averages over the last 30 days. A rising line means more good days.",
                "mc.mood.distribution": "Distribution",
                "mc.mood.distributionSub": "How many days fell into each mood range.",
                "mc.mood.averageMood": "Average mood",
                "mc.mood.averageAnxiety": "Average anxiety",
                "mc.mood.averageSleep": "Average sleep",
                "mc.mood.streak": "Current streak",
                "mc.mood.streakHint": "Consecutive days with an entry",
                "mc.mood.entries": "Entries",
                "mc.mood.days": "days",
                "mc.mood.points": "points",
                "mc.mood.low": "Low (1–4)",
                "mc.mood.mid": "Mid (5–7)",
                "mc.mood.high": "Good (8–10)",
                "mc.mood.chartMood": "Mood",
                "mc.mood.chartAnxiety": "Anxiety",
                "mc.mood.chartMoving": "3-day average",
                "mc.mood.loading": "Loading mood history…",
                "mc.mood.loadFailed": "Could not load mood history.",
                "mc.mood.retry": "Retry",
                "mc.mood.tagsHint": "Choose any that fit. Tags help you spot patterns later.",
                "mc.mood.private": "Private",
                "mc.mood.privacyHint": "Stored locally. You can delete everything from Resources & privacy.",
                "mc.tag.academic": "Academic",
                "mc.tag.sleep": "Sleep",
                "mc.tag.anxiety": "Anxiety",
                "mc.tag.relationships": "Relationships",
                "mc.tag.health": "Health",
                "mc.tag.general": "General",
                "mc.ex.title": "Grounding exercises",
                "mc.ex.subtitle": "Short, guided practices for moments when your mind is racing or your body feels tense.",
                "mc.ex.list": "Exercises",
                "mc.ex.minutes": "min",
                "mc.ex.currentStep": "Current step",
                "mc.ex.start": "Start",
                "mc.ex.pause": "Pause",
                "mc.ex.resume": "Resume",
                "mc.ex.reset": "Reset",
                "mc.ex.completed": "Exercise complete. Notice how you feel now.",
                "mc.ex.loading": "Loading exercises…",
                "mc.ex.loadFailed": "Could not load exercises.",
                "mc.ex.retry": "Retry",
                "mc.ex.noItems": "No exercises available",
                "mc.ex.selectPrompt": "Choose an exercise to begin",
                "mc.ex.steps": "steps",
                "mc.ex.total": "Total",
                "mc.ex.timerHint": "You can pause at any time. Stop if you feel dizzy or uncomfortable.",
                "mc.res.title": "Resources and privacy",
                "mc.res.subtitle": "Emergency contacts, self-help ideas, model transparency, and full control over your local data.",
                "mc.res.demoWarning": "Demo/local dataset",
                "mc.res.emergency": "Emergency numbers",
                "mc.res.hotlines": "Crisis and support hotlines",
                "mc.res.selfHelp": "Self-help ideas",
                "mc.res.campus": "For friends and campus life",
                "mc.res.privacy": "Privacy notice",
                "mc.res.dataControl": "Your data, your control",
                "mc.res.dataControlText": "Delete every conversation, mood entry and alert created by your account. This cannot be undone.",
                "mc.res.deleteData": "Delete all my MindCare data",
                "mc.res.deleteConfirm": "Delete all conversations, mood entries and alerts in your account? This cannot be undone.",
                "mc.res.deleted": "Your MindCare data has been deleted.",
                "mc.res.modelCard": "Model card",
                "mc.res.modelTrained": "Trained at",
                "mc.res.modelSamples": "Samples (sentiment / risk)",
                "mc.res.modelSentiment": "SVM sentiment accuracy",
                "mc.res.modelNB": "Naive Bayes accuracy",
                "mc.res.modelRisk": "Risk tree accuracy",
                "mc.res.modelAccuracy": "Accuracy",
                "mc.res.modelNote": "All models were trained locally from synthetic bilingual utterances. Metrics are test-set accuracy from a fixed 80/20 split; they describe the teaching dataset, not clinical validity.",
                "mc.res.adminSafety": "Safety overview (administrators)",
                "mc.res.adminSub": "Crisis alerts are visible here so a human can follow up.",
                "mc.res.alerts": "Recent alerts",
                "mc.res.noAlerts": "No alerts yet.",
                "mc.res.acknowledge": "Acknowledge",
                "mc.res.acknowledged": "Alert acknowledged.",
                "mc.res.trigger": "Trigger",
                "mc.res.user": "User",
                "mc.res.status": "Status",
                "mc.res.time": "Time",
                "mc.res.actions": "Actions",
                "mc.res.status.open": "Open",
                "mc.res.status.acknowledged": "Acknowledged",
                "mc.res.status.resolved": "Resolved",
                "mc.res.loading": "Loading resources…",
                "mc.res.loadFailed": "Could not load resources.",
                "mc.res.empty": "No resource data available.",
                "mc.res.retry": "Retry",
                "mc.res.demoBadge": "Demo",
                "mc.res.telHint": "Tap to call",
                "mc.res.riskDistribution": "Risk distribution",
                "mc.res.clearDataHint": "Deletion is immediate.",
                "mc.res.localOnly": "Local only",
                "mc.res.openAlerts": "Open alerts",
                "mc.res.sessions": "Conversations",
                "mc.res.activeUsers": "Active users",
            },
            zh: {
                "mc.chat.title": "陪伴对话",
                "mc.chat.subtitle": "以共情倾听你的感受，识别风险并给出可靠的下一步。它不替代专业心理或医疗服务。",
                "mc.chat.newChat": "新建对话",
                "mc.chat.conversations": "对话记录",
                "mc.chat.noSessions": "还没有对话。可以从写下此刻的想法开始。",
                "mc.chat.loading": "正在加载对话…",
                "mc.chat.loadFailed": "对话加载失败。",
                "mc.chat.retry": "重试",
                "mc.chat.welcomeTitle": "从一个安静的地方开始",
                "mc.chat.welcomeText": "你可以告诉我今天过得怎样、在担心什么，或者什么让你觉得沉重。没有“正确”的开头。",
                "mc.chat.welcomeHint": "私密 · 离线 · 非治疗师",
                "mc.chat.placeholder": "此刻你在想什么？（Ctrl+Enter 发送）",
                "mc.chat.send": "发送",
                "mc.chat.thinking": "正在倾听…",
                "mc.chat.error": "消息发送失败。",
                "mc.chat.you": "你",
                "mc.chat.companion": "MindCare",
                "mc.chat.quickTitle": "不知道说什么？可以先选一种感受：",
                "mc.chat.quickAnxious": "焦虑",
                "mc.chat.quickSad": "低落",
                "mc.chat.quickStressed": "压力大",
                "mc.chat.quickOkay": "还行",
                "mc.chat.quickHopeful": "有希望",
                "mc.chat.starterAnxious": "我感到焦虑，脑子停不下来。",
                "mc.chat.starterSad": "我今天情绪很低落，却不知道原因。",
                "mc.chat.starterStressed": "考试和截止日期让我压力很大。",
                "mc.chat.starterOkay": "我今天还行，只是有点累。",
                "mc.chat.starterHopeful": "今天有件事进展不错，我感到有希望。",
                "mc.chat.privacy": "所有内容只保存在本机。你可以随时在“资源与隐私”页删除。",
                "mc.chat.disclaimer": "MindCare 是用于自我觉察与情绪稳定的 AI 陪伴工具，不做诊断，也不替代专业心理或医疗服务。",
                "mc.chat.riskHighTitle": "现在可以获得真实支持",
                "mc.chat.riskMediumTitle": "这值得真实的支持",
                "mc.chat.riskHighText": "你描述的情况可能涉及严重风险。请现在联系危机热线或急救服务，并告诉身边的人。我是 AI，不是危机干预服务。",
                "mc.chat.riskMediumText": "你描述的这些听起来很沉重。请考虑今天联系心理咨询师或下方的一条支持热线。",
                "mc.chat.score": "关注分数",
                "mc.chat.demoResources": "演示/本地资源数据集——真实紧急情况下请先核实号码。",
                "mc.chat.deleteConfirm": "确定删除这条对话及其消息？",
                "mc.chat.safetyProtocol": "安全协议",
                "mc.chat.sentiment": "情感",
                "mc.chat.risk": "风险",
                "mc.chat.statSessions": "对话数",
                "mc.chat.statMoods": "心情记录",
                "mc.chat.statStreak": "连续天数",
                "mc.chat.howTitle": "MindCare 如何倾听",
                "mc.chat.how1": "训练好的 SVM 读取你消息中的情绪倾向。",
                "mc.chat.how2": "决策树估计风险等级，而明确的危机语言始终拥有最高优先级。",
                "mc.chat.how3": "系统检索相关的 CBT 反映与提问，再用字符 n-gram 模型排序。",
                "mc.chat.how4": "如果风险为高，回复会切换为包含热线与急救步骤的安全协议。",
                "mc.chat.sessionMessages": "条消息",
                "mc.chat.untitled": "未命名对话",
                "mc.chat.open": "打开",
                "mc.chat.crisis": "危机",
                "mc.mood.title": "心情日记",
                "mc.mood.subtitle": "记录情绪随时间的变化。写下来之后，规律会更容易被看见。",
                "mc.mood.entry": "新增记录",
                "mc.mood.mood": "心情",
                "mc.mood.anxiety": "焦虑",
                "mc.mood.sleep": "睡眠（小时）",
                "mc.mood.tags": "标签",
                "mc.mood.note": "备注",
                "mc.mood.notePlaceholder": "今天发生了什么？有哪件事哪怕一点点帮到了你？",
                "mc.mood.save": "保存记录",
                "mc.mood.saved": "记录已保存。",
                "mc.mood.saveFailed": "记录保存失败。",
                "mc.mood.recent": "最近记录",
                "mc.mood.noEntries": "还没有记录",
                "mc.mood.noEntriesText": "添加第一条记录，趋势线就会开始出现。",
                "mc.mood.trend": "心情与焦虑趋势",
                "mc.mood.trendSub": "最近 30 天的每日平均值。线往上走，说明好日子在变多。",
                "mc.mood.distribution": "心情分布",
                "mc.mood.distributionSub": "各心情区间分别有多少天。",
                "mc.mood.averageMood": "平均心情",
                "mc.mood.averageAnxiety": "平均焦虑",
                "mc.mood.averageSleep": "平均睡眠",
                "mc.mood.streak": "当前连续",
                "mc.mood.streakHint": "连续记录的天数",
                "mc.mood.entries": "条记录",
                "mc.mood.days": "天",
                "mc.mood.points": "个数据点",
                "mc.mood.low": "低 (1–4)",
                "mc.mood.mid": "中 (5–7)",
                "mc.mood.high": "好 (8–10)",
                "mc.mood.chartMood": "心情",
                "mc.mood.chartAnxiety": "焦虑",
                "mc.mood.chartMoving": "3 日均线",
                "mc.mood.loading": "正在加载心情记录…",
                "mc.mood.loadFailed": "心情记录加载失败。",
                "mc.mood.retry": "重试",
                "mc.mood.tagsHint": "选择符合的标签。之后更容易发现规律。",
                "mc.mood.private": "私密",
                "mc.mood.privacyHint": "只保存在本机。你可以随时在“资源与隐私”页删除全部数据。",
                "mc.tag.academic": "学业",
                "mc.tag.sleep": "睡眠",
                "mc.tag.anxiety": "焦虑",
                "mc.tag.relationships": "人际关系",
                "mc.tag.health": "健康",
                "mc.tag.general": "日常",
                "mc.ex.title": "接地练习",
                "mc.ex.subtitle": "当思绪打转或身体紧绷时，用简短的引导练习把自己带回当下。",
                "mc.ex.list": "练习列表",
                "mc.ex.minutes": "分钟",
                "mc.ex.currentStep": "当前步骤",
                "mc.ex.start": "开始",
                "mc.ex.pause": "暂停",
                "mc.ex.resume": "继续",
                "mc.ex.reset": "重置",
                "mc.ex.completed": "练习完成。留意一下此刻的感受。",
                "mc.ex.loading": "正在加载练习…",
                "mc.ex.loadFailed": "练习加载失败。",
                "mc.ex.retry": "重试",
                "mc.ex.noItems": "暂无练习",
                "mc.ex.selectPrompt": "选择一个练习开始",
                "mc.ex.steps": "步",
                "mc.ex.total": "总计",
                "mc.ex.timerHint": "你可以随时暂停。如果感到头晕或不适，请停止。",
                "mc.res.title": "资源与隐私",
                "mc.res.subtitle": "急救联系方式、自助建议、模型透明度，以及对本地数据的完整控制。",
                "mc.res.demoWarning": "演示/本地数据集",
                "mc.res.emergency": "急救电话",
                "mc.res.hotlines": "危机与支持热线",
                "mc.res.selfHelp": "自助建议",
                "mc.res.campus": "给朋友与校园生活",
                "mc.res.privacy": "隐私说明",
                "mc.res.dataControl": "你的数据，由你控制",
                "mc.res.dataControlText": "删除你的账号创建的全部对话、心情记录与告警。此操作无法撤销。",
                "mc.res.deleteData": "删除我的全部 MindCare 数据",
                "mc.res.deleteConfirm": "确定删除账号内的全部对话、心情记录与告警？此操作无法撤销。",
                "mc.res.deleted": "你的 MindCare 数据已删除。",
                "mc.res.modelCard": "模型卡片",
                "mc.res.modelTrained": "训练时间",
                "mc.res.modelSamples": "样本数（情感 / 风险）",
                "mc.res.modelSentiment": "SVM 情感准确率",
                "mc.res.modelNB": "朴素贝叶斯准确率",
                "mc.res.modelRisk": "风险决策树准确率",
                "mc.res.modelAccuracy": "准确率",
                "mc.res.modelNote": "所有模型均由合成的双语句子在本机训练。指标是固定 80/20 划分下的测试集准确率，只描述教学数据集，不代表临床有效性。",
                "mc.res.adminSafety": "安全总览（管理员）",
                "mc.res.adminSub": "危机告警在这里可见，方便真人跟进。",
                "mc.res.alerts": "最近告警",
                "mc.res.noAlerts": "暂无告警。",
                "mc.res.acknowledge": "标记已处理",
                "mc.res.acknowledged": "告警已标记。",
                "mc.res.trigger": "触发内容",
                "mc.res.user": "用户",
                "mc.res.status": "状态",
                "mc.res.time": "时间",
                "mc.res.actions": "操作",
                "mc.res.status.open": "待处理",
                "mc.res.status.acknowledged": "已处理",
                "mc.res.status.resolved": "已解决",
                "mc.res.loading": "正在加载资源…",
                "mc.res.loadFailed": "资源加载失败。",
                "mc.res.empty": "暂无资源数据。",
                "mc.res.retry": "重试",
                "mc.res.demoBadge": "演示",
                "mc.res.telHint": "点击拨号",
                "mc.res.riskDistribution": "风险分布",
                "mc.res.clearDataHint": "删除立即生效。",
                "mc.res.localOnly": "仅本地",
                "mc.res.openAlerts": "待处理告警",
                "mc.res.sessions": "对话数",
                "mc.res.activeUsers": "活跃用户",
            },
        },
    };
})();
