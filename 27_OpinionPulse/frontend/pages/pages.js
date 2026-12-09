/* ==========================================================================
   pages.js —— 网络舆情监测仪表盘的四个业务页面

   页面结构：
   - Pulse：KPI、实时流开关、情感趋势、声量、平台/区域分布、话题簇、注意力关键词、热门帖子；
   - Explorer：多维筛选、搜索、分页、帖子详情；
   - Brief：生成/查看/复制/下载 Markdown 简报，以及预警中心与阈值设置；
   - Method：SVM / K-Means / GMM / 注意力池化的原理、指标与混淆矩阵。

   平台能力通过 window.AIP 访问；它在 shell.js 中创建，页面组件运行时才读取，
   因此本文件加载阶段不会解构该对象，避免初始化顺序问题。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误和隐式全局变量尽早暴露出来。

    /* ------------------------------------------------------------------
       一、通用小工具（纯函数，供多个组件复用）
       ------------------------------------------------------------------ */

    // ↓ 把 0..1 的比例格式化为整数百分比，空值返回 0。
    function pct(value) {
        // ↓ 先转数字，避免后端返回字符串。
        const num = Number(value || 0);
        // ↓ 四舍五入到整数。
        return Math.round(num * 100);
    }

    // ↓ 情感对应的徽标样式：负面红、正面绿、中性灰。
    function sentimentBadge(sentiment) {
        // ↓ 负面。
        if (sentiment === "negative") return "badge-danger";
        // ↓ 正面。
        if (sentiment === "positive") return "badge-success";
        // ↓ 其它按中性处理。
        return "badge-info";
    }

    // ↓ 平台代码 → 双语名称。
    function platformLabel(code, locale) {
        // ↓ 映射表。
        const map = {
            weibo: {en: "Weibo", zh: "微博"},
            xiaohongshu: {en: "Xiaohongshu", zh: "小红书"},
            zhihu: {en: "Zhihu", zh: "知乎"},
            douyin: {en: "Douyin", zh: "抖音"},
        };
        // ↓ 找不到时直接显示原代码。
        return (map[code] || {en: code, zh: code})[locale] || code;
    }

    // ↓ 区域代码 → 双语名称。
    function regionLabel(code, locale) {
        // ↓ 映射表：校园场景用东/西/南/北区与校外。
        const map = {
            east: {en: "East campus", zh: "东区"},
            west: {en: "West campus", zh: "西区"},
            south: {en: "South campus", zh: "南区"},
            north: {en: "North campus", zh: "北区"},
            off_campus: {en: "Off-campus", zh: "校外"},
        };
        // ↓ 找不到时显示原代码。
        return (map[code] || {en: code, zh: code})[locale] || code;
    }

    // ↓ 情感代码 → 双语名称。
    function sentimentLabel(code, locale) {
        // ↓ 映射表。
        const map = {
            negative: {en: "Negative", zh: "负面"},
            neutral: {en: "Neutral", zh: "中性"},
            positive: {en: "Positive", zh: "正面"},
        };
        // ↓ 找不到时显示原代码。
        return (map[code] || {en: code, zh: code})[locale] || code;
    }

    // ↓ 事件对象 → 当前语言标题。
    function topicTitle(topic, locale) {
        // ↓ 空值兜底。
        if (!topic) return "";
        // ↓ 按语言取字段。
        return locale === "zh" ? (topic.title_zh || topic.title_en) : (topic.title_en || topic.title_zh);
    }

    // ↓ 把 UTC ISO 时间格式化为趋势图横轴标签。
    function bucketLabel(iso, windowKey, locale) {
        // ↓ 解析失败直接返回原值。
        const date = new Date(iso);
        // ↓ 非法日期。
        if (isNaN(date.getTime())) return iso;
        // ↓ 24 小时窗口显示小时与分钟。
        if (windowKey === "24h") {
            // ↓ 两位小时。
            const hh = String(date.getHours()).padStart(2, "0");
            // ↓ 两位分钟。
            const mm = String(date.getMinutes()).padStart(2, "0");
            // ↓ 例如 14:00。
            return hh + ":" + mm;
        }
        // ↓ 多日窗口显示月-日。
        const month = String(date.getMonth() + 1).padStart(2, "0");
        // ↓ 日。
        const day = String(date.getDate()).padStart(2, "0");
        // ↓ 中文与英文都用 12-07 这种紧凑格式。
        return month + "-" + day;
    }

    // ↓ 日期格式化包装：文件加载时 shell.js 还没执行，不能直接解构 window.AIP，
    //   因此这里用函数延迟到调用时再访问平台 API。
    function fmtDateSafe(value) {
        // ↓ 平台可用时交给它按本地时区格式化。
        if (window.AIP && window.AIP.fmtDate) return window.AIP.fmtDate(value);
        // ↓ 降级显示原值。
        return value || "—";
    }

    // ↓ 数字格式化包装，同样延迟访问平台 API。
    function fmtNumSafe(value) {
        // ↓ 平台可用时使用千分位格式化。
        if (window.AIP && window.AIP.fmtNum) return window.AIP.fmtNum(value);
        // ↓ 降级转为字符串。
        return String(value === null || value === undefined ? "—" : value);
    }

    // ↓ 计算简单的移动平均，用于声量图的平滑线。
    function movingAverage(values, windowSize) {
        // ↓ 输出数组。
        const out = [];
        // ↓ 逐点。
        for (let i = 0; i < values.length; i += 1) {
            // ↓ 窗口起点。
            const start = Math.max(0, i - windowSize + 1);
            // ↓ 求和。
            let sum = 0;
            // ↓ 累加窗口内数值。
            for (let j = start; j <= i; j += 1) sum += Number(values[j] || 0);
            // ↓ 平均值。
            out.push(Math.round((sum / (i - start + 1)) * 100) / 100);
        }
        // ↓ 返回。
        return out;
    }

    /* ------------------------------------------------------------------
       二、Pulse：实时舆情仪表盘
       ------------------------------------------------------------------ */
    const PulseView = {
        // ↓ 组件名，便于 Vue DevTools 定位。
        name: "OpinionPulse",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- 页面标题与全局筛选 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('op.title') }}</h1>
            <p class="page-sub">{{ t('op.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <select class="select" style="width:auto;" v-model.number="topicId" @change="onTopicChange" :disabled="loading">
              <option v-for="topic in topics" :key="topic.id" :value="topic.id">{{ topicTitle(topic, locale) }}</option>
            </select>
            <select class="select" style="width:auto;" v-model="windowKey" @change="loadAll" :disabled="loading">
              <option value="24h">{{ t('op.window24') }}</option>
              <option value="7d">{{ t('op.window7') }}</option>
              <option value="all">{{ t('op.windowAll') }}</option>
            </select>
            <button class="btn btn-ghost" @click="loadAll" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- 预警横幅：只在存在未确认预警时出现 -->
        <section v-if="openAlerts.length > 0" class="card" style="border-left:4px solid var(--danger);margin-bottom:16px;">
          <div class="card-body row between" style="gap:14px;flex-wrap:wrap;">
            <div class="row" style="gap:10px;align-items:flex-start;">
              <span class="badge badge-danger"><Icon name="alert" :size="13" /> {{ t('op.alertBanner') }}</span>
              <div>
                <div class="strong">{{ alertText(openAlerts[0]) }}</div>
                <div class="faint small">{{ openAlerts.length }} {{ t('op.openAlerts') }}</div>
              </div>
            </div>
            <button class="btn btn-sm btn-danger" @click="goBrief">
              <Icon name="bell" :size="14" /> {{ t('op.openAlertCenter') }}
            </button>
          </div>
        </section>

        <!-- 实时流控制条 -->
        <section class="card" style="margin-bottom:16px;">
          <div class="card-body row between" style="gap:14px;flex-wrap:wrap;">
            <div class="row" style="gap:12px;">
              <span class="badge" :class="live ? 'badge-success' : 'badge-info'">
                <span :style="{ display: 'inline-block', width: '7px', height: '7px', borderRadius: '50%', background: live ? 'var(--success)' : 'var(--faint)' }"></span>
                {{ live ? t('op.liveOn') : t('op.liveOff') }}
              </span>
              <label class="switch">
                <input type="checkbox" v-model="live" @change="onLiveChange" />
                <span class="switch-track"></span>
                <span>{{ t('op.live') }}</span>
              </label>
              <span class="faint small">{{ t('op.liveHint') }}</span>
            </div>
            <div class="row" style="gap:8px;">
              <span v-if="streamCursor > 0" class="mono small faint">cursor {{ streamCursor }}</span>
              <button class="btn btn-sm btn-primary" :disabled="streaming || loading" @click="pullBatch">
                <span v-if="streaming" class="btn-spinner"></span>
                <Icon v-else name="play" :size="14" />
                <span>{{ t('op.pullBatch') }}</span>
              </button>
            </div>
          </div>
          <!-- 实时流最新条目 -->
          <div v-if="feed.length > 0" class="card-body" style="border-top:1px solid var(--line);padding-top:12px;">
            <div class="stack" style="gap:8px;">
              <div v-for="item in feed" :key="item.id" class="row" style="gap:10px;align-items:flex-start;">
                <span class="badge" :class="sentimentBadge(item.sentiment)">{{ sentimentLabel(item.sentiment, locale) }}</span>
                <div class="grow">
                  <div class="small">{{ item.text }}</div>
                  <div class="faint small">{{ platformLabel(item.platform, locale) }} · {{ regionLabel(item.region, locale) }} · {{ item.author }} · {{ fmtDate(item.created_at) }}</div>
                </div>
              </div>
            </div>
          </div>
          <div v-else class="card-body faint small" style="border-top:1px solid var(--line);">{{ t('op.feedEmpty') }}</div>
        </section>

        <!-- 加载 / 错误 / 空状态 -->
        <div v-if="showInitialLoading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="card-body center">
            <div class="strong">{{ t('op.loadFailed') }}</div>
            <p class="muted small">{{ error }}</p>
            <button class="btn btn-primary" @click="loadAll">{{ t('op.retry') }}</button>
          </div>
        </div>
        <div v-else-if="statsEmpty" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="activity" /></div>
            <div class="empty-title">{{ t('op.empty') }}</div>
            <div class="empty-text">{{ t('op.emptyText') }}</div>
          </div>
        </div>

        <!-- KPI 卡片 -->
        <div v-if="hasData" class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('op.kpiPosts') }}</div>
            <div class="stat-value">{{ fmtNum(stats.total) }}</div>
            <div class="stat-foot">{{ windowLabel }} · {{ t('op.posts') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('op.kpiNegative') }}</div>
            <div class="stat-value" style="color:var(--danger);">{{ pct(stats.negative_ratio) }}%</div>
            <div class="stat-foot">{{ stats.counts.negative }} {{ t('op.negative') }} · {{ stats.counts.neutral }} {{ t('op.neutral') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('op.kpiSentiment') }}</div>
            <div class="stat-value" :style="{ color: stats.avg_score < 0 ? 'var(--danger)' : 'var(--success)' }">{{ stats.avg_score }}</div>
            <div class="stat-foot">{{ t('op.footSentiment') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('op.kpiAlerts') }}</div>
            <div class="stat-value">{{ openAlerts.length }}</div>
            <div class="stat-foot">{{ stats.velocity.last_6h }} {{ t('op.posts') }} / 6h · {{ stats.velocity.growth >= 0 ? '+' : '' }}{{ pct(stats.velocity.growth) }}%</div>
          </div>
        </div>

        <!-- 情感趋势与声量 -->
        <div v-if="hasData" class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('op.sentimentTrend') }}</div>
              <span class="badge badge-accent">{{ windowLabel }}</span>
            </div>
            <div class="card-body"><div ref="trendChart" class="chart"></div></div>
          </section>
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('op.volumeTrend') }}</div>
              <span class="badge">{{ t('op.avgScore') }}</span>
            </div>
            <div class="card-body"><div ref="volumeChart" class="chart"></div></div>
          </section>
        </div>

        <!-- 平台与区域分布 -->
        <div v-if="hasData" class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('op.platformBreakdown') }}</div></div>
            <div class="card-body"><div ref="platformChart" class="chart sm"></div></div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('op.regionBreakdown') }}</div></div>
            <div class="card-body"><div ref="regionChart" class="chart sm"></div></div>
          </section>
        </div>

        <!-- 注意力关键词 -->
        <section v-if="hasData" class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('op.attention') }}</div>
            <span class="badge badge-accent">{{ t('op.attentionHint') }}</span>
          </div>
          <div class="card-body">
            <!-- 词云式标签：字号与透明度随权重变化 -->
            <div class="row" style="flex-wrap:wrap;gap:8px;margin-bottom:14px;">
              <span v-for="(word, index) in stats.keywords" :key="'cloud-' + word.term" class="chip" :style="{ fontSize: cloudSize(word.weight) + 'px', opacity: 0.55 + word.weight * 0.45, borderColor: index < 3 ? 'var(--accent)' : 'var(--line)' }">
                {{ word.term }}
              </span>
            </div>
            <!-- 条形图：更精确地比较权重 -->
            <div class="stack" style="gap:7px;">
              <div v-for="word in stats.keywords" :key="'bar-' + word.term" class="row" style="gap:10px;">
                <span class="mono small" style="width:88px;">{{ word.term }}</span>
                <div class="bar grow"><div class="bar-fill" :style="{ width: Math.max(4, word.weight * 100) + '%' }"></div></div>
                <span class="faint small" style="width:38px;text-align:right;">{{ pct(word.weight) }}</span>
              </div>
            </div>
          </div>
        </section>

        <!-- 话题簇 -->
        <section v-if="hasData" class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('op.clusters') }}</div>
            <span class="badge">{{ t('op.clusterHint') }}</span>
          </div>
          <div class="card-body">
            <div v-if="clusters.length === 0" class="muted small">{{ t('op.loadingClusters') }}</div>
            <div v-else class="grid grid-2" style="gap:12px;">
              <div v-for="cluster in clusters" :key="cluster.index" class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:14px;">
                  <div class="between" style="margin-bottom:6px;">
                    <span class="strong">{{ locale === 'zh' ? cluster.label_zh : cluster.label_en }}</span>
                    <span class="badge" :class="cluster.negative_ratio >= 0.4 ? 'badge-danger' : 'badge-info'">{{ pct(cluster.negative_ratio) }}% {{ t('op.negative') }}</span>
                  </div>
                  <div class="faint small" style="margin-bottom:8px;">{{ cluster.size }} {{ t('op.posts') }} · GMM {{ cluster.gmm_mass }}</div>
                  <div class="bar" style="height:5px;margin-bottom:10px;">
                    <div class="bar-fill" :style="{ width: pct(cluster.share) + '%' }"></div>
                  </div>
                  <div class="row" style="flex-wrap:wrap;gap:5px;margin-bottom:8px;">
                    <span v-for="word in cluster.keywords.slice(0, 5)" :key="cluster.index + '-' + word.term" class="chip">{{ word.term }}</span>
                  </div>
                  <p v-if="cluster.samples.length" class="small muted" style="margin:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">
                    “{{ cluster.samples[0].text }}”
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 热门帖子 -->
        <section v-if="hasData" class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('op.topPosts') }}</div>
            <button class="btn btn-sm btn-ghost" @click="goExplorer">{{ t('op.exploreAll') }}</button>
          </div>
          <div class="card-body flush">
            <div class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('op.tableText') }}</th>
                    <th>{{ t('op.platform') }}</th>
                    <th>{{ t('op.sentiment') }}</th>
                    <th>{{ t('op.engagement') }}</th>
                    <th>{{ t('op.tableTime') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="post in stats.top_posts" :key="'top-' + post.id">
                    <td style="max-width:520px;">{{ post.text }}</td>
                    <td class="nowrap">{{ platformLabel(post.platform, locale) }}</td>
                    <td><span class="badge" :class="sentimentBadge(post.sentiment)">{{ sentimentLabel(post.sentiment, locale) }}</span></td>
                    <td class="mono">{{ fmtNum(post.engagement) }}</td>
                    <td class="faint nowrap">{{ fmtDate(post.created_at) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            // ↓ 返回响应式状态。
            return {
                AIP: window.AIP,
                topics: [],
                topicId: 0,
                windowKey: "7d",
                loading: false,
                error: "",
                stats: null,
                clusters: [],
                openAlerts: [],
                live: false,
                timer: null,
                streaming: false,
                streamCursor: 0,
                feed: [],
                batches: 0,
                charts: [],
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
            // ↓ 当前事件对象。
            currentTopic() {
                return this.topics.find((topic) => topic.id === this.topicId) || null;
            },
            // ↓ 是否已有可展示的数据（模板里避免使用 &&，规避编译器实体解析问题）。
            hasData() {
                return !!(this.stats && this.stats.total > 0);
            },
            // ↓ 首屏加载：正在请求且还没有数据。
            showInitialLoading() {
                return !!(this.loading && !this.stats);
            },
            // ↓ 数据已加载但窗口内没有任何帖子。
            statsEmpty() {
                return !!(this.stats && this.stats.total === 0);
            },
            // ↓ 时间窗文案。
            windowLabel() {
                // ↓ 24 小时。
                if (this.windowKey === "24h") return this.t("op.window24");
                // ↓ 全部。
                if (this.windowKey === "all") return this.t("op.windowAll");
                // ↓ 默认 7 天。
                return this.t("op.window7");
            },
        },
        // ↓ 挂载：先取事件列表，再取聚合数据。
        mounted() {
            // ↓ 立即加载。
            this.bootstrap();
        },
        // ↓ 卸载：停止轮询并销毁图表。
        beforeUnmount() {
            // ↓ 停表。
            this.stopLive(true);
            // ↓ 销毁全部 ECharts 实例，避免内存泄漏。
            this.disposeCharts();
        },
        // ↓ 监听语言变化：重新渲染图表标签。
        watch: {
            // ↓ 语言切换。
            locale() {
                // ↓ 等 DOM 更新后重绘。
                this.$nextTick(this.renderCharts);
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板要用到的纯函数挂到实例上。
            pct: pct,
            // ↓ 情感徽标。
            sentimentBadge: sentimentBadge,
            // ↓ 情感名称。
            sentimentLabel: sentimentLabel,
            // ↓ 平台名称。
            platformLabel: platformLabel,
            // ↓ 区域名称。
            regionLabel: regionLabel,
            // ↓ 事件标题。
            topicTitle: topicTitle,
            // ↓ 日期格式化。
            fmtDate: fmtDateSafe,
            // ↓ 数字格式化。
            fmtNum: fmtNumSafe,
            // ↓ 词云字号：权重越大字号越大。
            cloudSize(weight) {
                // ↓ 12px 到 26px 之间线性映射。
                return Math.round(12 + Number(weight || 0) * 14);
            },
            // ↓ 预警文案：按当前语言取字段。
            alertText(alert) {
                // ↓ 中文取 message_zh。
                if (this.locale === "zh") return alert.message_zh || alert.message_en;
                // ↓ 英文取 message_en。
                return alert.message_en || alert.message_zh;
            },
            // ↓ 初始化：事件列表 + 聚合 + 预警。
            async bootstrap() {
                // ↓ 打开加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求事件。
                    const data = await window.AIP.api.get("/api/domain/opinion/topics");
                    // ↓ 保存事件。
                    this.topics = data.items || [];
                    // ↓ 默认选第一个事件。
                    if (!this.topicId && this.topics.length) this.topicId = this.topics[0].id;
                    // ↓ 加载聚合与预警。
                    await this.loadAll();
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 关闭加载。
                    this.loading = false;
                }
            },
            // ↓ 切换事件：先停流，避免游标跨事件错乱。
            onTopicChange() {
                // ↓ 停止实时流。
                this.stopLive();
                // ↓ 清空实时流条目。
                this.feed = [];
                // ↓ 游标归零。
                this.streamCursor = 0;
                // ↓ 重新加载。
                this.loadAll();
            },
            // ↓ 并行加载仪表盘、聚类与预警。
            async loadAll() {
                // ↓ 没有事件时直接返回。
                if (!this.topicId) return;
                // ↓ 打开加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 并行请求：仪表盘需要 topic/window，聚类需要 topic。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/opinion/dashboard?topic_id=" + this.topicId + "&window=" + this.windowKey),
                        window.AIP.api.get("/api/domain/opinion/clusters?topic_id=" + this.topicId),
                        window.AIP.api.get("/api/domain/opinion/alerts?status=open&topic_id=" + this.topicId),
                    ]);
                    // ↓ 保存聚合。
                    this.stats = results[0].stats;
                    // ↓ 保存聚类。
                    this.clusters = results[1].clusters || [];
                    // ↓ 保存未确认预警。
                    this.openAlerts = results[2].items || [];
                    // ↓ 等 DOM 更新后绘制图表。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 关闭加载。
                    this.loading = false;
                }
            },
            // ↓ 渲染全部图表。
            renderCharts() {
                // ↓ 数据不存在时不画。
                if (!this.stats) return;
                // ↓ 先销毁旧实例，避免同一 DOM 上重复初始化。
                this.disposeCharts();
                // ↓ 逐个渲染。
                this.renderTrend();
                // ↓ 声量。
                this.renderVolume();
                // ↓ 平台。
                this.renderPlatform();
                // ↓ 区域。
                this.renderRegion();
            },
            // ↓ 销毁当前组件的全部图表实例。
            disposeCharts() {
                // ↓ 逐个销毁。
                this.charts.forEach((chart) => {
                    // ↓ 防御性判断。
                    if (chart && chart.dispose) chart.dispose();
                });
                // ↓ 清空引用。
                this.charts = [];
            },
            // ↓ 销毁并保存图表实例。
            mountChart(element, option) {
                // ↓ 元素不存在直接返回 null。
                if (!element) return null;
                // ↓ 断开上一次挂在该元素上的 ResizeObserver，避免观察者累积。
                if (element.__chartObserver && element.__chartObserver.disconnect) element.__chartObserver.disconnect();
                // ↓ 交给平台创建（平台会自动处理 resize）。
                const chart = window.AIP.chart(element, option);
                // ↓ 收集实例，便于卸载时统一销毁。
                this.charts.push(chart);
                // ↓ 返回。
                return chart;
            },
            // ↓ 情感趋势：堆叠柱 + 平均分折线。
            renderTrend() {
                // ↓ 容器。
                const element = this.$refs.trendChart;
                // ↓ 无容器返回。
                if (!element) return;
                // ↓ 桶数据。
                const trend = this.stats.trend || [];
                // ↓ 横轴标签。
                const labels = trend.map((bucket) => bucketLabel(bucket.start, this.windowKey, this.locale));
                // ↓ 配色。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {top: 0, textStyle: {fontSize: 10, color: "#94a3b8"}},
                    grid: {left: 34, right: 40, top: 34, bottom: 24},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        axisLine: {lineStyle: {color: "#e2e8f0"}}
                    },
                    yAxis: [
                        {
                            type: "value",
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#f1f5f9"}}
                        },
                        {
                            type: "value",
                            min: -1,
                            max: 1,
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {show: false}
                        },
                    ],
                    series: [
                        {
                            name: this.t("op.negative"),
                            type: "bar",
                            stack: "sentiment",
                            barMaxWidth: 22,
                            data: trend.map((b) => b.negative),
                            itemStyle: {color: "#dc2626", borderRadius: [0, 0, 0, 0]}
                        },
                        {
                            name: this.t("op.neutral"),
                            type: "bar",
                            stack: "sentiment",
                            barMaxWidth: 22,
                            data: trend.map((b) => b.neutral),
                            itemStyle: {color: "#94a3b8"}
                        },
                        {
                            name: this.t("op.positive"),
                            type: "bar",
                            stack: "sentiment",
                            barMaxWidth: 22,
                            data: trend.map((b) => b.positive),
                            itemStyle: {color: "#059669", borderRadius: [3, 3, 0, 0]}
                        },
                        {
                            name: this.t("op.avgScore"),
                            type: "line",
                            yAxisIndex: 1,
                            smooth: true,
                            symbolSize: 4,
                            data: trend.map((b) => b.avg_score),
                            lineStyle: {width: 2, color: window.AIP.accent()},
                            itemStyle: {color: window.AIP.accent()}
                        },
                    ],
                };
                // ↓ 绘制。
                this.mountChart(element, option);
            },
            // ↓ 声量趋势：柱 + 3 点移动平均。
            renderVolume() {
                // ↓ 容器。
                const element = this.$refs.volumeChart;
                // ↓ 无容器返回。
                if (!element) return;
                // ↓ 桶数据。
                const trend = this.stats.trend || [];
                // ↓ 横轴。
                const labels = trend.map((bucket) => bucketLabel(bucket.start, this.windowKey, this.locale));
                // ↓ 数量。
                const counts = trend.map((bucket) => bucket.total);
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {top: 0, textStyle: {fontSize: 10, color: "#94a3b8"}},
                    grid: {left: 34, right: 18, top: 34, bottom: 24},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        axisLine: {lineStyle: {color: "#e2e8f0"}}
                    },
                    yAxis: {
                        type: "value",
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "#f1f5f9"}}
                    },
                    series: [
                        {
                            name: this.t("op.posts"),
                            type: "bar",
                            barMaxWidth: 20,
                            data: counts,
                            itemStyle: {color: window.AIP.accent(), borderRadius: [3, 3, 0, 0]}
                        },
                        {
                            name: this.t("op.movingAvg"),
                            type: "line",
                            smooth: true,
                            symbolSize: 3,
                            data: movingAverage(counts, 3),
                            lineStyle: {width: 2, color: "#0f766e"},
                            itemStyle: {color: "#0f766e"}
                        },
                    ],
                };
                // ↓ 绘制。
                this.mountChart(element, option);
            },
            // ↓ 平台分布：堆叠横向柱。
            renderPlatform() {
                // ↓ 容器。
                const element = this.$refs.platformChart;
                // ↓ 无容器返回。
                if (!element) return;
                // ↓ 数据。
                const rows = this.stats.platforms || [];
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                    legend: {top: 0, textStyle: {fontSize: 10, color: "#94a3b8"}},
                    grid: {left: 74, right: 20, top: 30, bottom: 18},
                    xAxis: {
                        type: "value",
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "#f1f5f9"}}
                    },
                    yAxis: {
                        type: "category",
                        data: rows.map((row) => platformLabel(row.key, this.locale)),
                        axisLabel: {fontSize: 11, color: "#94a3b8"}
                    },
                    series: [
                        {
                            name: this.t("op.negative"),
                            type: "bar",
                            stack: "p",
                            data: rows.map((row) => row.negative),
                            itemStyle: {color: "#dc2626"}
                        },
                        {
                            name: this.t("op.neutral"),
                            type: "bar",
                            stack: "p",
                            data: rows.map((row) => row.neutral),
                            itemStyle: {color: "#94a3b8"}
                        },
                        {
                            name: this.t("op.positive"),
                            type: "bar",
                            stack: "p",
                            data: rows.map((row) => row.positive),
                            itemStyle: {color: "#059669"}
                        },
                    ],
                };
                // ↓ 绘制。
                this.mountChart(element, option);
            },
            // ↓ 区域分布：环形图。
            renderRegion() {
                // ↓ 容器。
                const element = this.$refs.regionChart;
                // ↓ 无容器返回。
                if (!element) return;
                // ↓ 数据。
                const rows = this.stats.regions || [];
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "item"},
                    legend: {bottom: 0, textStyle: {fontSize: 10, color: "#94a3b8"}},
                    series: [{
                        type: "pie",
                        radius: ["42%", "68%"],
                        center: ["50%", "44%"],
                        itemStyle: {borderColor: "transparent", borderWidth: 2},
                        label: {fontSize: 10, color: "#94a3b8", formatter: "{b} {c}"},
                        data: rows.map((row, index) => ({
                            name: regionLabel(row.key, this.locale),
                            value: row.total,
                            itemStyle: {color: ["#be185d", "#0f766e", "#b45309", "#4f46e5", "#64748b"][index % 5]},
                        })),
                    }],
                };
                // ↓ 绘制。
                this.mountChart(element, option);
            },
            // ↓ 实时开关变化。
            onLiveChange() {
                // ↓ 打开时启动，关闭时停止。
                if (this.live) this.startLive();
                // ↓ 关闭。
                else this.stopLive();
            },
            // ↓ 启动轮询。
            startLive() {
                // ↓ 先清掉旧定时器，但保持开关为“开”。
                this.stopLive(true);
                // ↓ 立即拉一批。
                this.pullBatch();
                // ↓ 每 3 秒拉一批，模拟延迟游标。
                this.timer = setInterval(() => {
                    // ↓ 调用拉取。
                    this.pullBatch();
                }, 3000);
            },
            // ↓ 停止轮询；keepFlag=true 时只清定时器，不改变开关状态。
            stopLive(keepFlag) {
                // ↓ 有定时器则清除。
                if (this.timer) {
                    // ↓ 清除。
                    clearInterval(this.timer);
                    // ↓ 置空。
                    this.timer = null;
                }
                // ↓ 非“仅清定时器”场景才把开关关掉。
                if (!keepFlag) this.live = false;
            },
            // ↓ 拉取一批模拟流。
            async pullBatch() {
                // ↓ 防止并发重复请求。
                if (this.streaming || !this.topicId) return;
                // ↓ 标记请求中。
                this.streaming = true;
                try {
                    // ↓ 请求 5 条。
                    const data = await window.AIP.api.get("/api/domain/opinion/stream?topic_id=" + this.topicId + "&limit=5");
                    // ↓ 更新游标。
                    this.streamCursor = data.cursor;
                    // ↓ 新条目放到最前面，最多保留 8 条。
                    this.feed = (data.items || []).concat(this.feed).slice(0, 8);
                    // ↓ 批次计数。
                    this.batches += 1;
                    // ↓ 每批刷新一次聚合，图表随之更新。
                    await this.refreshStats();
                    // ↓ 每 4 批刷新一次聚类和预警，减少计算量。
                    if (this.batches % 4 === 0) {
                        // ↓ 拉聚类。
                        const clusters = await window.AIP.api.get("/api/domain/opinion/clusters?topic_id=" + this.topicId);
                        // ↓ 保存。
                        this.clusters = clusters.clusters || [];
                        // ↓ 拉预警。
                        const alerts = await window.AIP.api.get("/api/domain/opinion/alerts?status=open&topic_id=" + this.topicId);
                        // ↓ 保存。
                        this.openAlerts = alerts.items || [];
                    }
                } catch (err) {
                    // ↓ 出错提示并停止轮询，避免刷屏。
                    window.AIP.toast(err.message, "error");
                    // ↓ 停止。
                    this.stopLive();
                } finally {
                    // ↓ 解除请求中。
                    this.streaming = false;
                }
            },
            // ↓ 只刷新聚合数据（不重置聚类与预警）。
            async refreshStats() {
                // ↓ 请求仪表盘。
                const data = await window.AIP.api.get("/api/domain/opinion/dashboard?topic_id=" + this.topicId + "&window=" + this.windowKey);
                // ↓ 保存。
                this.stats = data.stats;
                // ↓ 等 DOM 更新后重绘图表。
                this.$nextTick(this.renderCharts);
            },
            // ↓ 跳转预警中心。
            goBrief() {
                // ↓ 使用平台路由。
                window.AIP.go("brief");
            },
            // ↓ 跳转帖子浏览。
            goExplorer() {
                // ↓ 使用平台路由。
                window.AIP.go("explorer");
            },
        },
    };

    /* ------------------------------------------------------------------
       三、Explorer：帖子浏览与详情
       ------------------------------------------------------------------ */
    const ExplorerView = {
        // ↓ 组件名。
        name: "OpinionExplorer",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- 标题 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('op.explorerTitle') }}</h1>
            <p class="page-sub">{{ t('op.explorerSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadPosts" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- 筛选器 -->
        <section class="card">
          <div class="card-head"><div class="card-title">{{ t('op.filters') }}</div></div>
          <div class="card-body">
            <div class="form-row" style="grid-template-columns:repeat(3,minmax(0,1fr));">
              <div class="field">
                <label class="label">{{ t('op.topic') }}</label>
                <select class="select" v-model.number="filters.topicId" @change="onTopicChange">
                  <option :value="0">{{ t('op.all') }}</option>
                  <option v-for="topic in topics" :key="'ft-' + topic.id" :value="topic.id">{{ topicTitle(topic, locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.sentiment') }}</label>
                <select class="select" v-model="filters.sentiment">
                  <option value="">{{ t('op.all') }}</option>
                  <option value="negative">{{ t('op.negative') }}</option>
                  <option value="neutral">{{ t('op.neutral') }}</option>
                  <option value="positive">{{ t('op.positive') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.platform') }}</label>
                <select class="select" v-model="filters.platform">
                  <option value="">{{ t('op.all') }}</option>
                  <option value="weibo">{{ platformLabel('weibo', locale) }}</option>
                  <option value="xiaohongshu">{{ platformLabel('xiaohongshu', locale) }}</option>
                  <option value="zhihu">{{ platformLabel('zhihu', locale) }}</option>
                  <option value="douyin">{{ platformLabel('douyin', locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.region') }}</label>
                <select class="select" v-model="filters.region">
                  <option value="">{{ t('op.all') }}</option>
                  <option value="east">{{ regionLabel('east', locale) }}</option>
                  <option value="west">{{ regionLabel('west', locale) }}</option>
                  <option value="south">{{ regionLabel('south', locale) }}</option>
                  <option value="north">{{ regionLabel('north', locale) }}</option>
                  <option value="off_campus">{{ regionLabel('off_campus', locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.source') }}</label>
                <select class="select" v-model="filters.source">
                  <option value="">{{ t('op.all') }}</option>
                  <option value="seed">{{ t('op.sourceSeed') }}</option>
                  <option value="stream">{{ t('op.sourceStream') }}</option>
                  <option value="import">{{ t('op.sourceImport') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.cluster') }}</label>
                <select class="select" v-model="filters.cluster" :disabled="filters.topicId === 0">
                  <option value="">{{ t('op.all') }}</option>
                  <option v-for="cluster in clusters" :key="'fc-' + cluster.index" :value="String(cluster.index)">{{ locale === 'zh' ? cluster.label_zh : cluster.label_en }}</option>
                </select>
              </div>
            </div>
            <div class="row" style="gap:8px;margin-top:12px;flex-wrap:wrap;">
              <input class="input grow" style="min-width:220px;" v-model.trim="filters.q" :placeholder="t('op.searchPlaceholder')" @keydown.enter="applyFilters" />
              <button class="btn btn-primary" @click="applyFilters" :disabled="loading">
                <Icon name="search" :size="15" /> {{ t('op.apply') }}
              </button>
              <button class="btn btn-ghost" @click="resetFilters" :disabled="loading">{{ t('op.reset') }}</button>
            </div>
          </div>
        </section>

        <!-- 导入面板：粘贴文本或读取 CSV，提交后逐条真实推理 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('op.importTitle') }}</div>
            <span class="badge">{{ t('op.importHint') }}</span>
          </div>
          <div class="card-body">
            <div class="form-row" style="grid-template-columns:repeat(3,minmax(0,1fr));">
              <div class="field">
                <label class="label">{{ t('op.importTarget') }}</label>
                <select class="select" v-model.number="importTopicId">
                  <option v-for="topic in topics" :key="'it-' + topic.id" :value="topic.id">{{ topicTitle(topic, locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.importFormat') }}</label>
                <select class="select" v-model="importFormat">
                  <option value="auto">{{ t('op.importAuto') }}</option>
                  <option value="text">{{ t('op.importText') }}</option>
                  <option value="csv">{{ t('op.importCsv') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('op.importFile') }}</label>
                <input class="input" type="file" accept=".txt,.csv,text/plain,text/csv" @change="onImportFile" />
              </div>
            </div>
            <div class="field" style="margin-top:10px;">
              <textarea class="textarea mono" rows="5" v-model="importText" :placeholder="t('op.importPlaceholder')"></textarea>
            </div>
            <div class="row between" style="flex-wrap:wrap;gap:10px;">
              <span class="hint">{{ importResult ? importSummary : t('op.importNote') }}</span>
              <button class="btn btn-primary" :disabled="importing || !importTopicId || !importText.trim()" @click="doImport">
                <span v-if="importing" class="btn-spinner"></span>
                <Icon v-else name="upload" :size="15" />
                <span>{{ importing ? t('op.importing') : t('op.importBtn') }}</span>
              </button>
            </div>
          </div>
        </section>

        <!-- 结果：表格 + 详情 -->
        <div class="split mt-16">
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('op.results') }}</div>
              <span class="badge">{{ total }} {{ t('op.posts') }}</span>
            </div>
            <div class="card-body flush">
              <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="error" class="table-empty" style="color:var(--danger);">{{ error }}</div>
              <div v-else-if="items.length === 0" class="empty">
                <div class="empty-icon"><Icon name="search" /></div>
                <div class="empty-title">{{ t('op.noResults') }}</div>
                <div class="empty-text">{{ t('op.noResultsText') }}</div>
              </div>
              <div v-else class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('op.tableText') }}</th>
                      <th>{{ t('op.platform') }}</th>
                      <th>{{ t('op.sentiment') }}</th>
                      <th>{{ t('op.tableScore') }}</th>
                      <th>{{ t('op.tableTime') }}</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="post in items" :key="'row-' + post.id">
                      <td style="max-width:380px;">
                        <div style="display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">{{ post.text }}</div>
                        <div class="faint small">{{ post.author }} · {{ regionLabel(post.region, locale) }} · {{ post.source }}</div>
                      </td>
                      <td class="nowrap">{{ platformLabel(post.platform, locale) }}</td>
                      <td><span class="badge" :class="sentimentBadge(post.sentiment)">{{ sentimentLabel(post.sentiment, locale) }}</span></td>
                      <td class="mono small">{{ post.score }}</td>
                      <td class="faint nowrap">{{ fmtDate(post.created_at) }}</td>
                      <td class="right"><button class="btn btn-sm btn-ghost" @click="openDetail(post)">{{ t('op.view') }}</button></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <!-- 分页 -->
            <div v-if="pages > 0" class="card-body row between" style="border-top:1px solid var(--line);">
              <span class="faint small">{{ t('op.page') }} {{ page }} {{ t('op.of') }} {{ pages }}</span>
              <div class="row" style="gap:6px;">
                <button class="btn btn-sm btn-ghost" :disabled="page <= 1 || loading" @click="prevPage">{{ t('op.previous') }}</button>
                <button class="btn btn-sm btn-ghost" :disabled="page >= pages || loading" @click="nextPage">{{ t('op.next') }}</button>
              </div>
            </div>
          </section>

          <!-- 详情侧栏 -->
          <section class="card" style="align-self:flex-start;">
            <div class="card-head">
              <div class="card-title">{{ t('op.detail') }}</div>
              <button v-if="detail" class="icon-btn" @click="detail = null"><Icon name="x" :size="15" /></button>
            </div>
            <div class="card-body">
              <div v-if="!detail" class="empty" style="padding:40px 12px;">
                <div class="empty-icon"><Icon name="file" /></div>
                <div class="empty-title">{{ t('op.noSelection') }}</div>
                <div class="empty-text">{{ t('op.noSelectionText') }}</div>
              </div>
              <div v-else class="stack">
                <div class="between">
                  <span class="badge" :class="sentimentBadge(detail.sentiment)">{{ sentimentLabel(detail.sentiment, locale) }}</span>
                  <span class="faint small mono">{{ t('op.confidence') }} {{ pct(detail.confidence) }}%</span>
                </div>
                <p class="strong" style="margin:0;line-height:1.55;">{{ detail.text }}</p>
                <div class="row" style="flex-wrap:wrap;gap:5px;">
                  <span v-for="word in detail.keywords" :key="'dk-' + word.term" class="chip">{{ word.term }} · {{ word.weight }}</span>
                </div>
                <div class="divider"></div>
                <div class="kv"><span class="faint">{{ t('op.topic') }}</span><span>{{ locale === 'zh' ? detail.topic_title_zh : detail.topic_title_en }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.platform') }}</span><span>{{ platformLabel(detail.platform, locale) }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.region') }}</span><span>{{ regionLabel(detail.region, locale) }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.author') }}</span><span>{{ detail.author }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.source') }}</span><span class="mono">{{ detail.source }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.likes') }}</span><span class="mono">{{ fmtNum(detail.likes) }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.comments') }}</span><span class="mono">{{ fmtNum(detail.comments) }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.shares') }}</span><span class="mono">{{ fmtNum(detail.shares) }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.tableTime') }}</span><span class="faint small">{{ fmtDate(detail.created_at) }}</span></div>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            // ↓ 返回响应式对象。
            return {
                AIP: window.AIP,
                topics: [],
                clusters: [],
                items: [],
                detail: null,
                total: 0,
                page: 1,
                pages: 0,
                pageSize: 12,
                loading: false,
                error: "",
                filters: {topicId: 0, sentiment: "", platform: "", region: "", source: "", cluster: "", q: ""},
                importTopicId: 0,
                importText: "",
                importFormat: "auto",
                importing: false,
                importResult: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                return window.AIP.t;
            },
            // ↓ 导入结果的本地化摘要。
            importSummary() {
                // ↓ 没有结果时返回空串。
                if (!this.importResult) return "";
                // ↓ 用平台翻译函数填充数量占位符。
                return this.t("op.importDone", {n: this.importResult.imported});
            },
        },
        // ↓ 挂载：加载事件与第一页。
        mounted() {
            // ↓ 初始化。
            this.bootstrap();
        },
        // ↓ 方法。
        methods: {
            // ↓ 纯函数挂载。
            pct: pct,
            // ↓ 徽标。
            sentimentBadge: sentimentBadge,
            // ↓ 情感名。
            sentimentLabel: sentimentLabel,
            // ↓ 平台名。
            platformLabel: platformLabel,
            // ↓ 区域名。
            regionLabel: regionLabel,
            // ↓ 事件名。
            topicTitle: topicTitle,
            // ↓ 日期。
            fmtDate: fmtDateSafe,
            // ↓ 数字。
            fmtNum: fmtNumSafe,
            // ↓ 初始化。
            async bootstrap() {
                // ↓ 加载中。
                this.loading = true;
                try {
                    // ↓ 取事件。
                    const data = await window.AIP.api.get("/api/domain/opinion/topics");
                    // ↓ 保存。
                    this.topics = data.items || [];
                    // ↓ 默认选第一个事件。
                    if (this.topics.length) {
                        // ↓ 设置筛选事件。
                        this.filters.topicId = this.topics[0].id;
                        // ↓ 导入面板默认也选第一个事件。
                        this.importTopicId = this.topics[0].id;
                    }
                    // ↓ 取聚类选项。
                    await this.loadClusters();
                    // ↓ 取第一页。
                    await this.loadPosts();
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 事件变化时重新加载聚类与列表。
            onTopicChange() {
                // ↓ 簇筛选清空。
                this.filters.cluster = "";
                // ↓ 重新加载。
                this.loadClusters();
                // ↓ 第一页。
                this.applyFilters();
            },
            // ↓ 加载当前事件的聚类名称。
            async loadClusters() {
                // ↓ 未选事件则清空。
                if (!this.filters.topicId) {
                    // ↓ 清空。
                    this.clusters = [];
                    // ↓ 结束。
                    return;
                }
                // ↓ 请求。
                const data = await window.AIP.api.get("/api/domain/opinion/clusters?topic_id=" + this.filters.topicId);
                // ↓ 保存。
                this.clusters = data.clusters || [];
            },
            // ↓ 构造查询串。
            queryString() {
                // ↓ 参数。
                const params = [];
                // ↓ 事件。
                if (this.filters.topicId) params.push("topic_id=" + this.filters.topicId);
                // ↓ 情感。
                if (this.filters.sentiment) params.push("sentiment=" + this.filters.sentiment);
                // ↓ 平台。
                if (this.filters.platform) params.push("platform=" + this.filters.platform);
                // ↓ 区域。
                if (this.filters.region) params.push("region=" + this.filters.region);
                // ↓ 来源。
                if (this.filters.source) params.push("source=" + this.filters.source);
                // ↓ 簇。
                if (this.filters.cluster !== "") params.push("cluster=" + this.filters.cluster);
                // ↓ 搜索。
                if (this.filters.q) params.push("q=" + encodeURIComponent(this.filters.q));
                // ↓ 分页。
                params.push("page=" + this.page);
                // ↓ 每页数量。
                params.push("size=" + this.pageSize);
                // ↓ 拼接。
                return params.join("&");
            },
            // ↓ 加载当前页。
            async loadPosts() {
                // ↓ 打开加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/opinion/posts?" + this.queryString());
                    // ↓ 保存列表。
                    this.items = data.items || [];
                    // ↓ 总数。
                    this.total = data.total || 0;
                    // ↓ 页数。
                    this.pages = data.pages || 0;
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 关闭加载。
                    this.loading = false;
                }
            },
            // ↓ 应用筛选：回到第一页。
            applyFilters() {
                // ↓ 重置页码。
                this.page = 1;
                // ↓ 清空详情。
                this.detail = null;
                // ↓ 加载。
                this.loadPosts();
            },
            // ↓ 重置所有筛选。
            resetFilters() {
                // ↓ 保留当前事件。
                const topicId = this.filters.topicId;
                // ↓ 重置字段。
                this.filters = {
                    topicId: topicId,
                    sentiment: "",
                    platform: "",
                    region: "",
                    source: "",
                    cluster: "",
                    q: ""
                };
                // ↓ 应用。
                this.applyFilters();
            },
            // ↓ 读取本地文件内容到文本框；FileReader 是浏览器原生 API。
            onImportFile(event) {
                // ↓ 取用户选择的第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 没有文件直接返回。
                if (!file) return;
                // ↓ 创建读取器。
                const reader = new FileReader();
                // ↓ 读取完成后写入文本框。
                reader.onload = () => {
                    // ↓ 结果转字符串。
                    this.importText = String(reader.result || "");
                    // ↓ 根据扩展名自动选择格式。
                    this.importFormat = file.name.toLowerCase().endsWith(".csv") ? "csv" : "text";
                };
                // ↓ 以 UTF-8 文本读取。
                reader.readAsText(file, "utf-8");
            },
            // ↓ 提交导入。
            async doImport() {
                // ↓ 防重复与空内容。
                if (this.importing || !this.importText.trim() || !this.importTopicId) return;
                // ↓ 打开状态。
                this.importing = true;
                // ↓ 清空旧结果。
                this.importResult = null;
                try {
                    // ↓ 调用后端导入接口。
                    const data = await window.AIP.api.post("/api/domain/opinion/import", {
                        topic_id: this.importTopicId,
                        content: this.importText,
                        format: this.importFormat,
                    });
                    // ↓ 保存结果。
                    this.importResult = data;
                    // ↓ 清空输入。
                    this.importText = "";
                    // ↓ 提示成功。
                    window.AIP.toast(this.t("op.importDone", {n: data.imported}), "success");
                    // ↓ 若当前筛选事件与导入事件一致，刷新列表与聚类。
                    if (this.filters.topicId === this.importTopicId) {
                        // ↓ 重新取聚类。
                        await this.loadClusters();
                        // ↓ 重新取第一页。
                        await this.loadPosts();
                    }
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.importing = false;
                }
            },
            // ↓ 上一页。
            prevPage() {
                // ↓ 边界保护。
                if (this.page <= 1) return;
                // ↓ 减一。
                this.page -= 1;
                // ↓ 加载。
                this.loadPosts();
            },
            // ↓ 下一页。
            nextPage() {
                // ↓ 边界保护。
                if (this.page >= this.pages) return;
                // ↓ 加一。
                this.page += 1;
                // ↓ 加载。
                this.loadPosts();
            },
            // ↓ 打开详情：再请求一次以拿到完整字段。
            async openDetail(post) {
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/opinion/posts/" + post.id);
                    // ↓ 保存。
                    this.detail = data.item;
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、Brief：每日简报与预警中心
       ------------------------------------------------------------------ */
    const BriefView = {
        // ↓ 组件名。
        name: "OpinionBrief",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- 标题 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('op.briefTitle') }}</h1>
            <p class="page-sub">{{ t('op.briefSub') }}</p>
          </div>
        </div>

        <!-- 生成控制 -->
        <section class="card">
          <div class="card-body row between" style="gap:14px;flex-wrap:wrap;">
            <div class="row" style="gap:10px;flex-wrap:wrap;">
              <select class="select" style="width:auto;" v-model.number="topicId">
                <option v-for="topic in topics" :key="'bt-' + topic.id" :value="topic.id">{{ topicTitle(topic, locale) }}</option>
              </select>
              <select class="select" style="width:auto;" v-model.number="days">
                <option :value="1">{{ t('op.window1d') }}</option>
                <option :value="3">{{ t('op.window3d') }}</option>
                <option :value="7">{{ t('op.window7d') }}</option>
                <option :value="14">{{ t('op.window14d') }}</option>
              </select>
              <span class="hint">{{ locale === 'zh' ? '简报将使用当前界面语言生成' : 'The brief uses the current interface language' }}</span>
            </div>
            <button class="btn btn-primary" :disabled="generating || !topicId" @click="generate">
              <span v-if="generating" class="btn-spinner"></span>
              <Icon v-else name="spark" :size="15" />
              <span>{{ generating ? t('op.generating') : t('op.generate') }}</span>
            </button>
          </div>
        </section>

        <div class="split mt-16">
          <!-- 历史简报 -->
          <section class="card" style="align-self:flex-start;">
            <div class="card-head">
              <div class="card-title">{{ t('op.briefHistory') }}</div>
              <button class="icon-btn" @click="loadBriefs"><Icon name="refresh" :size="14" /></button>
            </div>
            <div class="card-body" style="max-height:560px;overflow-y:auto;">
              <div v-if="loadingBriefs" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="briefs.length === 0" class="empty" style="padding:36px 12px;">
                <div class="empty-icon"><Icon name="file" /></div>
                <div class="empty-title">{{ t('op.noBriefs') }}</div>
                <div class="empty-text">{{ t('op.noBriefsText') }}</div>
              </div>
              <div v-else class="stack" style="gap:6px;">
                <button v-for="brief in briefs" :key="'br-' + brief.id" class="nav-item" :style="{ background: isSelected(brief) ? 'var(--accent-soft)' : 'var(--surface-2)', color: isSelected(brief) ? 'var(--accent-deep)' : 'var(--muted)', textAlign: 'left' }" @click="openBrief(brief)">
                  <Icon name="file" :size="15" />
                  <span class="grow">{{ brief.title }}</span>
                  <span class="faint small">{{ fmtDate(brief.created_at) }}</span>
                </button>
              </div>
            </div>
          </section>

          <!-- 简报正文 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ selected ? selected.title : t('op.briefPreview') }}</div>
              <div v-if="selected" class="row" style="gap:6px;">
                <button class="btn btn-sm btn-ghost" @click="copyBrief"><Icon name="copy" :size="14" /> {{ t('common.copy') }}</button>
                <button class="btn btn-sm btn-ghost" @click="downloadBrief"><Icon name="download" :size="14" /> {{ t('common.download') }}</button>
              </div>
            </div>
            <div class="card-body">
              <div v-if="!selected" class="empty" style="padding:56px 12px;">
                <div class="empty-icon"><Icon name="file" /></div>
                <div class="empty-title">{{ t('op.briefEmpty') }}</div>
                <div class="empty-text">{{ t('op.briefEmptyText') }}</div>
              </div>
              <div v-else>
                <div class="row" style="gap:6px;margin-bottom:10px;flex-wrap:wrap;">
                  <span class="badge badge-accent">{{ selected.locale }}</span>
                  <span class="badge">{{ fmtDate(selected.created_at) }}</span>
                  <span v-if="selected.metrics" class="badge">{{ selected.metrics.total }} {{ t('op.posts') }}</span>
                  <span v-if="selected.metrics" class="badge" :class="selected.metrics.negative_ratio >= 0.4 ? 'badge-danger' : 'badge-info'">{{ pct(selected.metrics.negative_ratio) }}% {{ t('op.negative') }}</span>
                </div>
                <div class="brief-body" style="white-space:pre-wrap;font-family:var(--font-mono);font-size:12.5px;line-height:1.65;">{{ selected.content }}</div>
              </div>
            </div>
          </section>
        </div>

        <!-- 预警中心 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('op.alertCenter') }}</div>
            <div class="row" style="gap:6px;">
              <select class="select" style="width:auto;" v-model="alertFilter" @change="loadAlerts">
                <option value="open">{{ t('op.openOnly') }}</option>
                <option value="all">{{ t('op.allAlerts') }}</option>
              </select>
              <button class="icon-btn" @click="loadAlerts"><Icon name="refresh" :size="14" /></button>
            </div>
          </div>
          <div class="card-body">
            <p class="hint" style="margin-top:0;">{{ t('op.alertCenterSub') }}</p>
            <div v-if="alerts.length === 0" class="empty" style="padding:28px 12px;">
              <div class="empty-icon"><Icon name="check" /></div>
              <div class="empty-title">{{ t('op.noAlerts') }}</div>
              <div class="empty-text">{{ t('op.noAlertsText') }}</div>
            </div>
            <div v-else class="stack" style="gap:8px;">
              <div v-for="alert in alerts" :key="'al-' + alert.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:12px 14px;">
                  <div class="between" style="gap:10px;flex-wrap:wrap;">
                    <div class="row" style="gap:8px;align-items:flex-start;">
                      <span class="badge" :class="alert.level === 'danger' ? 'badge-danger' : 'badge-warning'">{{ alert.level }}</span>
                      <span class="badge" :class="alert.status === 'open' ? 'badge-accent' : 'badge-success'">{{ alert.status === 'open' ? t('op.statusOpen') : t('op.statusAck') }}</span>
                      <div>
                        <div class="small strong">{{ locale === 'zh' ? alert.message_zh : alert.message_en }}</div>
                        <div class="faint small">{{ alert.rule }} · {{ locale === 'zh' ? alert.topic_title_zh : alert.topic_title_en }} · {{ fmtDate(alert.created_at) }}</div>
                      </div>
                    </div>
                    <button v-if="alert.status === 'open'" class="btn btn-sm btn-primary" @click="ackAlert(alert)">{{ t('op.ack') }}</button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 阈值设置 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('op.thresholds') }}</div>
            <span class="badge">{{ t('op.thresholdHint') }}</span>
          </div>
          <div class="card-body">
            <div class="form-row" style="grid-template-columns:repeat(3,minmax(0,1fr));">
              <div class="field">
                <label class="label">{{ t('op.negRatio') }}</label>
                <input class="input" type="number" min="0.2" max="0.9" step="0.01" v-model.number="thresholds.negative_ratio" />
                <span class="hint">{{ t('op.negRatioHint') }}</span>
              </div>
              <div class="field">
                <label class="label">{{ t('op.volumeSpike') }}</label>
                <input class="input" type="number" min="1.1" max="5" step="0.1" v-model.number="thresholds.volume_spike" />
                <span class="hint">{{ t('op.volumeSpikeHint') }}</span>
              </div>
              <div class="field">
                <label class="label">{{ t('op.avgScoreThreshold') }}</label>
                <input class="input" type="number" min="-0.8" max="0" step="0.01" v-model.number="thresholds.avg_score" />
                <span class="hint">{{ t('op.avgScoreHint') }}</span>
              </div>
            </div>
            <div class="row between" style="margin-top:12px;">
              <span class="hint">{{ t('op.thresholdNote') }}</span>
              <button class="btn btn-primary" :disabled="savingThresholds" @click="saveThresholds">
                <span v-if="savingThresholds" class="btn-spinner"></span>
                <span>{{ t('op.saveThresholds') }}</span>
              </button>
            </div>
          </div>
        </section>
      </div>
    `,
        // ↓ 状态。
        data() {
            // ↓ 返回响应式对象。
            return {
                AIP: window.AIP,
                topics: [],
                topicId: 0,
                days: 7,
                briefs: [],
                selected: null,
                alerts: [],
                alertFilter: "open",
                thresholds: {negative_ratio: 0.35, volume_spike: 1.6, avg_score: -0.2},
                generating: false,
                loadingBriefs: false,
                savingThresholds: false,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 初始化。
            this.bootstrap();
        },
        // ↓ 方法。
        methods: {
            // ↓ 纯函数。
            pct: pct,
            // ↓ 事件标题。
            topicTitle: topicTitle,
            // ↓ 日期。
            fmtDate: fmtDateSafe,
            // ↓ 判断历史列表中的简报是否为当前选中项。
            isSelected(brief) {
                return !!(this.selected && this.selected.id === brief.id);
            },
            // ↓ 初始化。
            async bootstrap() {
                // ↓ 加载中。
                this.loadingBriefs = true;
                try {
                    // ↓ 事件列表。
                    const data = await window.AIP.api.get("/api/domain/opinion/topics");
                    // ↓ 保存。
                    this.topics = data.items || [];
                    // ↓ 默认第一个。
                    if (this.topics.length) this.topicId = this.topics[0].id;
                    // ↓ 并发加载简报、预警、阈值。
                    await Promise.all([this.loadBriefs(), this.loadAlerts(), this.loadThresholds()]);
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loadingBriefs = false;
                }
            },
            // ↓ 加载简报历史。
            async loadBriefs() {
                // ↓ 打开状态。
                this.loadingBriefs = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/opinion/briefs");
                    // ↓ 保存。
                    this.briefs = data.items || [];
                    // ↓ 默认打开最新一份。
                    if (!this.selected && this.briefs.length) await this.openBrief(this.briefs[0]);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 关闭状态。
                    this.loadingBriefs = false;
                }
            },
            // ↓ 打开某份简报。
            async openBrief(brief) {
                try {
                    // ↓ 请求完整内容。
                    const data = await window.AIP.api.get("/api/domain/opinion/briefs/" + brief.id);
                    // ↓ 保存。
                    this.selected = data.item;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 生成简报。
            async generate() {
                // ↓ 防重复。
                if (this.generating) return;
                // ↓ 状态。
                this.generating = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/opinion/brief", {
                        topic_id: this.topicId,
                        window_days: this.days,
                        locale: this.locale
                    });
                    // ↓ 设为当前。
                    this.selected = data.item;
                    // ↓ 提示。
                    window.AIP.toast(this.t("op.briefReady"), "success");
                    // ↓ 刷新列表。
                    await this.loadBriefs();
                    // ↓ 重新选中刚生成的。
                    await this.openBrief({id: data.item.id});
                    // ↓ 刷新预警：生成过程可能产生新预警。
                    await this.loadAlerts();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.generating = false;
                }
            },
            // ↓ 复制简报。
            copyBrief() {
                // ↓ 没有内容则返回。
                if (!this.selected) return;
                // ↓ 平台复制函数自带“已复制”提示。
                window.AIP.copy(this.selected.content);
            },
            // ↓ 下载 Markdown。
            downloadBrief() {
                // ↓ 没有内容则返回。
                if (!this.selected) return;
                // ↓ 创建 Blob。
                const blob = new Blob([this.selected.content], {type: "text/markdown;charset=utf-8"});
                // ↓ 临时地址。
                const url = URL.createObjectURL(blob);
                // ↓ 创建下载链接。
                const link = document.createElement("a");
                // ↓ 地址。
                link.href = url;
                // ↓ 文件名：简报 ID + .md。
                link.download = "opinion-brief-" + this.selected.id + ".md";
                // ↓ 插入文档。
                document.body.appendChild(link);
                // ↓ 触发点击。
                link.click();
                // ↓ 移除。
                link.remove();
                // ↓ 释放 URL。
                setTimeout(() => URL.revokeObjectURL(url), 1000);
            },
            // ↓ 加载预警。
            async loadAlerts() {
                try {
                    // ↓ 请求：open / all。
                    const suffix = this.alertFilter === "open" ? "?status=open" : "";
                    // ↓ 调用。
                    const data = await window.AIP.api.get("/api/domain/opinion/alerts" + suffix);
                    // ↓ 保存。
                    this.alerts = data.items || [];
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 确认预警。
            async ackAlert(alert) {
                try {
                    // ↓ 调用。
                    await window.AIP.api.post("/api/domain/opinion/alerts/" + alert.id + "/ack", {});
                    // ↓ 提示。
                    window.AIP.toast(this.t("op.acked"), "success");
                    // ↓ 刷新。
                    await this.loadAlerts();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 加载阈值。
            async loadThresholds() {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/opinion/thresholds");
                    // ↓ 保存。
                    this.thresholds = data.thresholds;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 保存阈值。
            async saveThresholds() {
                // ↓ 防止重复点击。
                if (this.savingThresholds) return;
                // ↓ 状态。
                this.savingThresholds = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/opinion/thresholds", this.thresholds);
                    // ↓ 用后端校验后的值覆盖。
                    this.thresholds = data.thresholds;
                    // ↓ 提示。
                    window.AIP.toast(this.t("op.thresholdSaved"), "success");
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.savingThresholds = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、Method：算法、指标与可解释性
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "OpinionMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- 标题 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('op.methodTitle') }}</h1>
            <p class="page-sub">{{ t('op.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card"><div class="card-body center"><div class="strong">{{ t('op.loadFailed') }}</div><p class="muted small">{{ error }}</p><button class="btn btn-primary" @click="load">{{ t('op.retry') }}</button></div></div>
        <template v-else>
          <!-- 模型缺失提示 -->
          <section v-if="modelMissing" class="card" style="border-left:4px solid var(--warning);">
            <div class="card-body">
              <div class="strong">{{ t('op.modelMissing') }}</div>
              <p class="muted small" style="margin:6px 0 0;">{{ t('op.modelMissingText') }}</p>
            </div>
          </section>

          <!-- 处理流水线 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('op.pipeline') }}</div></div>
            <div class="card-body">
              <div class="grid grid-4" style="gap:10px;">
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><span class="badge badge-accent">1</span><div class="strong" style="margin-top:6px;">{{ t('op.stepIngest') }}</div><p class="faint small" style="margin:4px 0 0;">{{ t('op.stepIngestText') }}</p></div></div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><span class="badge badge-accent">2</span><div class="strong" style="margin-top:6px;">{{ t('op.stepVector') }}</div><p class="faint small" style="margin:4px 0 0;">{{ t('op.stepVectorText') }}</p></div></div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><span class="badge badge-accent">3</span><div class="strong" style="margin-top:6px;">{{ t('op.stepSVM') }}</div><p class="faint small" style="margin:4px 0 0;">{{ t('op.stepSVMText') }}</p></div></div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><span class="badge badge-accent">4</span><div class="strong" style="margin-top:6px;">{{ t('op.stepCluster') }}</div><p class="faint small" style="margin:4px 0 0;">{{ t('op.stepClusterText') }}</p></div></div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><span class="badge badge-accent">5</span><div class="strong" style="margin-top:6px;">{{ t('op.stepAttention') }}</div><p class="faint small" style="margin:4px 0 0;">{{ t('op.stepAttentionText') }}</p></div></div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><span class="badge badge-accent">6</span><div class="strong" style="margin-top:6px;">{{ t('op.stepBrief') }}</div><p class="faint small" style="margin:4px 0 0;">{{ t('op.stepBriefText') }}</p></div></div>
              </div>
            </div>
          </section>

          <!-- 指标卡片 -->
          <div v-if="modelReady" class="grid grid-4 mt-16">
            <div class="card stat-card">
              <div class="stat-label">{{ t('op.svmAccuracy') }}</div>
              <div class="stat-value">{{ pct(model.svm.accuracy) }}%</div>
              <div class="stat-foot">{{ t('op.macroF1') }} {{ model.svm.macro_f1 }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('op.nbAccuracy') }}</div>
              <div class="stat-value">{{ pct(model.nb.accuracy) }}%</div>
              <div class="stat-foot">{{ t('op.macroF1') }} {{ model.nb.macro_f1 }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('op.vocab') }}</div>
              <div class="stat-value">{{ fmtNum(model.vocab_size) }}</div>
              <div class="stat-foot">{{ t('op.ngramHint') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('op.seedPosts') }}</div>
              <div class="stat-value">{{ fmtNum(model.data.seed_posts) }}</div>
              <div class="stat-foot">{{ model.data.train_samples }} train + {{ model.data.augmented_samples }} aug · {{ model.data.test_samples }} test</div>
            </div>
          </div>

          <!-- 算法说明 -->
          <div v-if="modelReady" class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">SVM · {{ t('op.maxMargin') }}</div></div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ t('op.svmText') }}</p>
                <div class="kv"><span class="faint">C</span><span class="mono">{{ model.svm.C }}</span></div>
                <div class="kv"><span class="faint">learning rate</span><span class="mono">{{ model.svm.lr }}</span></div>
                <div class="kv"><span class="faint">epochs</span><span class="mono">{{ model.svm.epochs }}</span></div>
                <div class="kv"><span class="faint">{{ t('op.trainedAt') }}</span><span class="mono small">{{ model.trained_at }}</span></div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">K-Means + GMM / EM</div></div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ t('op.clusterText') }}</p>
                <p class="small muted" style="margin-bottom:0;">{{ t('op.gmmText') }}</p>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('op.attention') }}</div></div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ t('op.attentionText') }}</p>
                <div class="card" style="box-shadow:none;background:var(--surface-2);"><div class="card-body" style="padding:12px;"><code class="mono small">{{ t('op.formulaAttention') }}</code></div></div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('op.limitations') }}</div></div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ t('op.limitationText') }}</p>
                <p class="small muted" style="margin-bottom:0;">{{ t('op.dataNote') }}</p>
              </div>
            </section>
          </div>

          <!-- 分类评估 -->
          <div v-if="modelReady" class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('op.perClass') }}</div><span class="badge">{{ t('op.testSet') }}</span></div>
              <div class="card-body flush">
                <div class="table-wrap">
                  <table class="table">
                    <thead><tr><th>{{ t('op.class') }}</th><th>{{ t('op.precision') }}</th><th>{{ t('op.recall') }}</th><th>{{ t('op.f1') }}</th><th>{{ t('op.support') }}</th></tr></thead>
                    <tbody>
                      <tr v-for="label in labels" :key="'pc-' + label">
                        <td><span class="badge" :class="sentimentBadge(label)">{{ sentimentLabel(label, locale) }}</span></td>
                        <td class="mono">{{ classReport(label).precision }}</td>
                        <td class="mono">{{ classReport(label).recall }}</td>
                        <td class="mono">{{ classReport(label).f1 }}</td>
                        <td class="mono">{{ classReport(label).support }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('op.confusion') }}</div><span class="badge">{{ t('op.actual') }} → {{ t('op.predicted') }}</span></div>
              <div class="card-body flush">
                <div class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr><th></th><th v-for="label in labels" :key="'ch-' + label">{{ sentimentLabel(label, locale) }}</th></tr>
                    </thead>
                    <tbody>
                      <tr v-for="(row, rowIndex) in model.svm.confusion" :key="'cr-' + rowIndex">
                        <td class="faint">{{ sentimentLabel(labels[rowIndex], locale) }}</td>
                        <td v-for="(value, colIndex) in row" :key="'cc-' + rowIndex + '-' + colIndex" class="mono" :style="{ background: value > 0 ? 'var(--accent-soft)' : 'transparent' }">{{ value }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          </div>

          <!-- 情感词典 -->
          <section v-if="modelReady" class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('op.lexicon') }}</div><span class="badge">{{ model.dictionary_size }} {{ t('op.terms') }}</span></div>
            <div class="card-body">
              <div class="row" style="gap:8px;align-items:flex-start;margin-bottom:10px;">
                <span class="badge badge-success">{{ t('op.positiveTerms') }}</span>
                <div class="row" style="flex-wrap:wrap;gap:5px;">
                  <span v-for="term in model.lexicon.positive" :key="'lp-' + term" class="chip">{{ term }}</span>
                </div>
              </div>
              <div class="row" style="gap:8px;align-items:flex-start;">
                <span class="badge badge-danger">{{ t('op.negativeTerms') }}</span>
                <div class="row" style="flex-wrap:wrap;gap:5px;">
                  <span v-for="term in model.lexicon.negative" :key="'ln-' + term" class="chip">{{ term }}</span>
                </div>
              </div>
            </div>
          </section>

          <!-- 分事件聚类参数 -->
          <section v-if="showClusterParams" class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('op.clusterParams') }}</div><span class="badge">{{ t('op.trainedParams') }}</span></div>
            <div class="card-body">
              <div class="stack" style="gap:12px;">
                <div v-for="row in topicRows" :key="'cp-' + row.code" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px;">
                    <div class="between" style="margin-bottom:8px;">
                      <span class="strong">{{ row.title }}</span>
                      <span class="faint small">{{ row.data.posts }} {{ t('op.posts') }} · K={{ row.data.kmeans.k }} · GMM logLik {{ row.data.gmm.final_log_likelihood }}</span>
                    </div>
                    <div class="table-wrap">
                      <table class="table">
                        <thead><tr><th>{{ t('op.component') }}</th><th>{{ t('op.kmeans') }} {{ t('op.size') }}</th><th>{{ t('op.terms') }}</th></tr></thead>
                        <tbody>
                          <tr v-for="(cluster, index) in row.data.kmeans.clusters" :key="'cpk-' + row.code + '-' + index">
                            <td><span class="badge">{{ locale === 'zh' ? cluster.label_zh : cluster.label_en }}</span></td>
                            <td class="mono">{{ cluster.size }}</td>
                            <td class="faint small">{{ cluster.terms.join(' · ') }}</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                    <div class="row" style="flex-wrap:wrap;gap:5px;margin-top:8px;">
                      <span class="badge badge-accent">GMM</span>
                      <span v-for="(component, index) in row.data.gmm.clusters" :key="'cpg-' + row.code + '-' + index" class="chip">
                        {{ locale === 'zh' ? component.label_zh : component.label_en }} · {{ row.data.gmm.sizes[index] }}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 状态。
        data() {
            // ↓ 返回响应式对象。
            return {AIP: window.AIP, model: null, loading: false, error: ""};
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                return window.AIP.t;
            },
            // ↓ 类别顺序。
            labels() {
                // ↓ 有模型时用模型标签，否则用默认顺序。
                return (this.model && this.model.labels) || ["negative", "neutral", "positive"];
            },
            // ↓ 模型可用（模板中避免直接写 &&）。
            modelReady() {
                return !!(this.model && this.model.available);
            },
            // ↓ 模型文件缺失。
            modelMissing() {
                return !!(this.model && this.model.available === false);
            },
            // ↓ 是否展示分事件聚类参数。
            showClusterParams() {
                return !!(this.model && this.model.available && this.topicRows.length);
            },
            // ↓ 每个事件的聚类参数行。
            topicRows() {
                // ↓ 没有模型返回空。
                if (!this.model || !this.model.clusters || !this.model.clusters.per_topic) return [];
                // ↓ 事件列表。
                return this.model.clusters.per_topic ? Object.keys(this.model.clusters.per_topic).map((code) => {
                    // ↓ 标题映射：用代码本身作为兜底。
                    const titles = {
                        canteen: {en: "Canteen price rise", zh: "食堂涨价风波"},
                        library: {en: "Library seat booking", zh: "图书馆座位预约"},
                        ebike: {en: "Campus e-bike ban", zh: "校园电动车禁令"}
                    };
                    // ↓ 当前语言标题。
                    const label = titles[code] || {en: code, zh: code};
                    // ↓ 返回。
                    return {
                        code: code,
                        title: label[this.locale] || label.en,
                        data: this.model.clusters.per_topic[code]
                    };
                }) : [];
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 纯函数。
            pct: pct,
            // ↓ 情感徽标。
            sentimentBadge: sentimentBadge,
            // ↓ 情感名。
            sentimentLabel: sentimentLabel,
            // ↓ 数字。
            fmtNum: fmtNumSafe,
            // ↓ 取某类别的评估指标。
            classReport(label) {
                // ↓ 防御。
                const per = (this.model && this.model.svm.per_class) || {};
                // ↓ 返回或默认。
                return per[label] || {precision: 0, recall: 0, f1: 0, support: 0};
            },
            // ↓ 加载模型信息。
            async load() {
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/opinion/model");
                    // ↓ 保存。
                    this.model = data;
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册页面与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入 Pulse 仪表盘。
        home: "pulse",
        // ↓ 四个视图。
        views: [
            {
                key: "pulse",
                icon: "activity",
                label: {en: "Pulse dashboard", zh: "舆情仪表盘"},
                roles: ["user", "admin"],
                component: PulseView
            },
            {
                key: "explorer",
                icon: "search",
                label: {en: "Post explorer", zh: "帖子浏览"},
                roles: ["user", "admin"],
                component: ExplorerView
            },
            {
                key: "brief",
                icon: "file",
                label: {en: "Daily brief & alerts", zh: "每日简报与预警"},
                roles: ["user", "admin"],
                component: BriefView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & metrics", zh: "方法与指标"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：英文为默认，中文逐条对应。
        i18n: {
            en: {
                "op.title": "Opinion Pulse Dashboard",
                "op.subtitle": "A live view of three campus conversations: volume, sentiment, attention keywords and alert thresholds.",
                "op.topic": "Topic",
                "op.window": "Window",
                "op.window24": "Last 24 hours",
                "op.window7": "Last 7 days",
                "op.windowAll": "Last 14 days",
                "op.posts": "posts",
                "op.kpiPosts": "Posts in window",
                "op.kpiNegative": "Negative share",
                "op.kpiSentiment": "Average sentiment",
                "op.kpiAlerts": "Open alerts",
                "op.footSentiment": "-1 very negative · +1 very positive",
                "op.footAlerts": "Based on your thresholds",
                "op.live": "Live stream",
                "op.liveOn": "Streaming",
                "op.liveOff": "Paused",
                "op.liveHint": "Pulls a new batch every 3 seconds and re-runs the local model.",
                "op.pullBatch": "Stream a batch",
                "op.feedEmpty": "Turn on the live stream to watch posts arrive.",
                "op.alertBanner": "Alert",
                "op.openAlerts": "open alerts",
                "op.openAlertCenter": "Open alert center",
                "op.noAlerts": "No open alerts",
                "op.loadingClusters": "Computing clusters…",
                "op.exploreAll": "Explore all",
                "op.sentimentTrend": "Sentiment trend",
                "op.volumeTrend": "Volume trend",
                "op.avgScore": "Average score",
                "op.movingAvg": "3-point average",
                "op.negative": "Negative",
                "op.neutral": "Neutral",
                "op.positive": "Positive",
                "op.platformBreakdown": "Platform breakdown",
                "op.regionBreakdown": "Region breakdown",
                "op.attention": "Attention keywords",
                "op.attentionHint": "TF-IDF relevance × sentiment salience",
                "op.clusters": "Topic clusters",
                "op.clusterHint": "K-Means hard clusters · GMM soft mass",
                "op.topPosts": "Top posts",
                "op.engagement": "Engagement",
                "op.empty": "No posts in this window",
                "op.emptyText": "Pick another topic or window, stream a batch, or import posts.",
                "op.loadFailed": "Could not load the dashboard",
                "op.retry": "Retry",
                "op.explorerTitle": "Post explorer",
                "op.explorerSub": "Filter by topic, sentiment, platform, region, source or cluster, then open a post to inspect the model output.",
                "op.filters": "Filters",
                "op.all": "All",
                "op.sentiment": "Sentiment",
                "op.platform": "Platform",
                "op.region": "Region",
                "op.source": "Source",
                "op.cluster": "Cluster",
                "op.sourceSeed": "Seeded demo",
                "op.sourceStream": "Live stream",
                "op.sourceImport": "Imported",
                "op.search": "Search",
                "op.searchPlaceholder": "Search text or author…",
                "op.apply": "Apply filters",
                "op.reset": "Reset",
                "op.results": "Results",
                "op.noResults": "No matching posts",
                "op.noResultsText": "Try removing a filter or widening the search.",
                "op.tableText": "Post",
                "op.tablePlatform": "Platform",
                "op.tableRegion": "Region",
                "op.tableSentiment": "Sentiment",
                "op.tableScore": "Score",
                "op.tableTime": "Time",
                "op.view": "View",
                "op.page": "Page",
                "op.of": "of",
                "op.previous": "Previous",
                "op.next": "Next",
                "op.importTitle": "Import posts",
                "op.importHint": "Text or CSV · classified by the local model",
                "op.importTarget": "Import into",
                "op.importFormat": "Format",
                "op.importAuto": "Auto detect",
                "op.importText": "Plain text",
                "op.importCsv": "CSV",
                "op.importFile": "Read from file",
                "op.importPlaceholder": "One post per line. Optional prefix: platform|region|text. CSV header: platform,region,text",
                "op.importNote": "Up to 500 lines; every row is classified by the SVM before it is stored.",
                "op.importBtn": "Import and analyze",
                "op.importing": "Importing…",
                "op.importDone": "Imported {n} posts.",
                "op.detail": "Post detail",
                "op.noSelection": "Select a post",
                "op.noSelectionText": "Choose a row to see sentiment probabilities, keywords and engagement.",
                "op.author": "Author",
                "op.confidence": "confidence",
                "op.keywords": "Keywords",
                "op.likes": "Likes",
                "op.comments": "Comments",
                "op.shares": "Shares",
                "op.briefTitle": "Daily brief & alerts",
                "op.briefSub": "Generate a Markdown brief from real aggregates, then review and acknowledge alerts.",
                "op.generate": "Generate brief",
                "op.generating": "Generating…",
                "op.briefHistory": "Brief history",
                "op.noBriefs": "No briefs yet",
                "op.noBriefsText": "Generate the first brief for this topic.",
                "op.briefPreview": "Brief",
                "op.briefEmpty": "Nothing selected",
                "op.briefEmptyText": "Generate a new brief or choose one from the history.",
                "op.briefReady": "Brief generated",
                "op.alertCenter": "Alert center",
                "op.alertCenterSub": "Rules check negative share, volume spike and the 6-hour sentiment average. Each rule fires once per day per topic.",
                "op.openOnly": "Open only",
                "op.allAlerts": "All alerts",
                "op.statusOpen": "Open",
                "op.statusAck": "Acknowledged",
                "op.ack": "Acknowledge",
                "op.acked": "Alert acknowledged",
                "op.noAlertsText": "Rules are within thresholds right now.",
                "op.thresholds": "Alert thresholds",
                "op.thresholdHint": "Saved per user",
                "op.negRatio": "Negative ratio",
                "op.negRatioHint": "Default 0.35 (35% of the last 24 hours)",
                "op.volumeSpike": "Volume spike",
                "op.volumeSpikeHint": "Default 1.6× the 7-day daily average",
                "op.avgScoreThreshold": "Sentiment floor",
                "op.avgScoreHint": "Default -0.20 for the 6-hour average",
                "op.thresholdNote": "Changes apply to the next dashboard, stream or brief refresh.",
                "op.saveThresholds": "Save thresholds",
                "op.thresholdSaved": "Thresholds saved",
                "op.window1d": "1 day",
                "op.window3d": "3 days",
                "op.window7d": "7 days",
                "op.window14d": "14 days",
                "op.methodTitle": "Method & metrics",
                "op.methodSub": "How the dashboard turns posts into sentiment, clusters and an attention-weighted brief.",
                "op.pipeline": "Processing pipeline",
                "op.stepIngest": "Ingest",
                "op.stepIngestText": "Seeded posts, the simulated stream or an imported text/CSV batch.",
                "op.stepVector": "Vectorise",
                "op.stepVectorText": "Chinese character bigrams + English words, TF-IDF with 2,500 features.",
                "op.stepSVM": "Classify",
                "op.stepSVMText": "One-vs-rest linear SVM with hinge loss; softmax gives confidence.",
                "op.stepCluster": "Cluster",
                "op.stepClusterText": "Aspect focus vectors → K-Means and GMM/EM per topic.",
                "op.stepAttention": "Attention",
                "op.stepAttentionText": "TF-IDF relevance and sentiment salience are pooled with softmax.",
                "op.stepBrief": "Brief & alert",
                "op.stepBriefText": "Threshold rules raise alerts; a Markdown brief is generated and stored.",
                "op.svmAccuracy": "SVM accuracy",
                "op.nbAccuracy": "Naive Bayes accuracy",
                "op.macroF1": "macro F1",
                "op.vocab": "Vocabulary",
                "op.ngramHint": "char + bigram tokens",
                "op.seedPosts": "Seeded posts",
                "op.maxMargin": "maximum-margin classifier",
                "op.svmText": "The linear SVM learns one weight vector per class and maximises the margin between positive and negative evidence. Hinge loss tolerates a few difficult posts, while the L2 term keeps weights small. At inference the decision scores become probabilities through a temperature-scaled softmax.",
                "op.clusterText": "Each post is projected onto four aspect keywords (price, hygiene, service, alternatives). K-Means alternates assignment and centroid updates on these focus distributions; posts with no aspect hit form a separate General discussion cluster.",
                "op.gmmText": "A Gaussian mixture treats the same focus vectors as a weighted sum of Gaussian components. EM alternates responsibility computation (E-step) and parameter updates (M-step), so the log-likelihood increases every round. The soft mass next to each cluster is the sum of responsibilities.",
                "op.attentionText": "Inside each post, dictionary terms receive a softmax attention weight proportional to TF-IDF relevance and to the absolute sentiment score. Aggregating those weights across posts yields the keyword ranking shown on the dashboard and written into the brief.",
                "op.formulaAttention": "logit(t) = tf(t,d) · idf(t) · (1 + |score(d)|); α(t) = softmax(logit)",
                "op.limitations": "Limitations",
                "op.limitationText": "The demo corpus is synthetic and template-based, so the reported accuracy is optimistic compared with noisy real social data. Clusters depend on the curated aspect dictionary and are re-estimated when new posts arrive.",
                "op.dataNote": "Everything runs offline on this machine; no data leaves the local SQLite database.",
                "op.perClass": "Per-class evaluation",
                "op.testSet": "Held-out test split",
                "op.class": "Class",
                "op.precision": "Precision",
                "op.recall": "Recall",
                "op.f1": "F1",
                "op.support": "Support",
                "op.confusion": "Confusion matrix",
                "op.actual": "Actual",
                "op.predicted": "Predicted",
                "op.lexicon": "Sentiment lexicon",
                "op.positiveTerms": "Positive evidence",
                "op.negativeTerms": "Negative evidence",
                "op.clusterParams": "Trained cluster parameters",
                "op.trainedParams": "Per-topic K-Means / GMM",
                "op.component": "Component",
                "op.kmeans": "K-Means",
                "op.gmm": "GMM",
                "op.size": "size",
                "op.terms": "Terms",
                "op.inertia": "Inertia",
                "op.logLikelihood": "Log-likelihood",
                "op.iterations": "EM iterations",
                "op.trainedAt": "Trained",
                "op.modelMissing": "Model file not found",
                "op.modelMissingText": "The dashboard falls back to a rule-based sentiment lexicon. Run ml/train_opinion.py and restart to enable the SVM.",
                "op.alertThresholds": "Alert thresholds",
            },
            zh: {
                "op.title": "网络舆情监测仪表盘",
                "op.subtitle": "实时观察三个校园热点：声量、情感、注意力关键词与预警阈值。",
                "op.topic": "事件",
                "op.window": "时间窗",
                "op.window24": "近 24 小时",
                "op.window7": "近 7 天",
                "op.windowAll": "近 14 天",
                "op.posts": "条",
                "op.kpiPosts": "窗口内帖子",
                "op.kpiNegative": "负面占比",
                "op.kpiSentiment": "平均情感",
                "op.kpiAlerts": "未确认预警",
                "op.footSentiment": "-1 非常负面 · +1 非常正面",
                "op.footAlerts": "基于你设置的阈值",
                "op.live": "实时流",
                "op.liveOn": "正在推送",
                "op.liveOff": "已暂停",
                "op.liveHint": "每 3 秒拉取一批新帖子，并用本地模型重新推理。",
                "op.pullBatch": "推送一批",
                "op.feedEmpty": "打开实时流开关，观察帖子流入。",
                "op.alertBanner": "预警",
                "op.openAlerts": "条未确认预警",
                "op.openAlertCenter": "打开预警中心",
                "op.noAlerts": "暂无预警",
                "op.loadingClusters": "正在计算话题簇…",
                "op.exploreAll": "浏览全部",
                "op.sentimentTrend": "情感趋势",
                "op.volumeTrend": "声量趋势",
                "op.avgScore": "平均情感",
                "op.movingAvg": "3 点移动平均",
                "op.negative": "负面",
                "op.neutral": "中性",
                "op.positive": "正面",
                "op.platformBreakdown": "平台分布",
                "op.regionBreakdown": "区域分布",
                "op.attention": "注意力关键词",
                "op.attentionHint": "TF-IDF 相关度 × 情感显著度",
                "op.clusters": "话题簇",
                "op.clusterHint": "K-Means 硬聚类 · GMM 软质量",
                "op.topPosts": "热门帖子",
                "op.engagement": "互动量",
                "op.empty": "该时间窗内没有帖子",
                "op.emptyText": "可以切换事件/时间窗、推送一批模拟流，或导入帖子。",
                "op.loadFailed": "仪表盘加载失败",
                "op.retry": "重试",
                "op.explorerTitle": "帖子浏览",
                "op.explorerSub": "按事件、情感、平台、区域、来源或话题簇筛选，点开帖子查看模型输出。",
                "op.filters": "筛选条件",
                "op.all": "全部",
                "op.sentiment": "情感",
                "op.platform": "平台",
                "op.region": "区域",
                "op.source": "来源",
                "op.cluster": "话题簇",
                "op.sourceSeed": "演示数据",
                "op.sourceStream": "实时流",
                "op.sourceImport": "导入",
                "op.search": "搜索",
                "op.searchPlaceholder": "搜索正文或作者…",
                "op.apply": "应用筛选",
                "op.reset": "重置",
                "op.results": "结果",
                "op.noResults": "没有匹配的帖子",
                "op.noResultsText": "试试减少筛选条件或扩大搜索范围。",
                "op.tableText": "帖子",
                "op.tablePlatform": "平台",
                "op.tableRegion": "区域",
                "op.tableSentiment": "情感",
                "op.tableScore": "分数",
                "op.tableTime": "时间",
                "op.view": "查看",
                "op.page": "第",
                "op.of": "页，共",
                "op.previous": "上一页",
                "op.next": "下一页",
                "op.importTitle": "导入帖子",
                "op.importHint": "文本或 CSV · 由本地模型逐条判定",
                "op.importTarget": "导入到事件",
                "op.importFormat": "格式",
                "op.importAuto": "自动识别",
                "op.importText": "纯文本",
                "op.importCsv": "CSV",
                "op.importFile": "从文件读取",
                "op.importPlaceholder": "一行一条帖子。可选前缀：平台|区域|正文；CSV 表头：platform,region,text",
                "op.importNote": "最多 500 行；每一行都会先经过 SVM 情感推理再入库。",
                "op.importBtn": "导入并分析",
                "op.importing": "正在导入…",
                "op.importDone": "已导入 {n} 条帖子。",
                "op.detail": "帖子详情",
                "op.noSelection": "选择一条帖子",
                "op.noSelectionText": "点击表格行，查看情感概率、关键词与互动数据。",
                "op.author": "作者",
                "op.confidence": "置信度",
                "op.keywords": "关键词",
                "op.likes": "点赞",
                "op.comments": "评论",
                "op.shares": "转发",
                "op.briefTitle": "每日简报与预警",
                "op.briefSub": "用真实聚合数据生成 Markdown 简报，并集中处理预警。",
                "op.generate": "生成简报",
                "op.generating": "正在生成…",
                "op.briefHistory": "历史简报",
                "op.noBriefs": "还没有简报",
                "op.noBriefsText": "为当前事件生成第一份简报。",
                "op.briefPreview": "简报",
                "op.briefEmpty": "尚未选择简报",
                "op.briefEmptyText": "生成一份新简报，或从左侧历史中选择。",
                "op.briefReady": "简报已生成",
                "op.alertCenter": "预警中心",
                "op.alertCenterSub": "规则分别检查负面占比、声量突增与 6 小时平均情感；同一事件同一规则每天只提醒一次。",
                "op.openOnly": "仅未确认",
                "op.allAlerts": "全部预警",
                "op.statusOpen": "未确认",
                "op.statusAck": "已确认",
                "op.ack": "确认",
                "op.acked": "预警已确认",
                "op.noAlertsText": "当前各项指标都在阈值范围内。",
                "op.thresholds": "预警阈值",
                "op.thresholdHint": "按用户保存",
                "op.negRatio": "负面占比",
                "op.negRatioHint": "默认 0.35（近 24 小时负面比例）",
                "op.volumeSpike": "声量倍数",
                "op.volumeSpikeHint": "默认 1.6 倍近 7 日日均",
                "op.avgScoreThreshold": "情感下限",
                "op.avgScoreHint": "默认 -0.20（近 6 小时平均）",
                "op.thresholdNote": "修改后会在下一次仪表盘、实时流或简报刷新时生效。",
                "op.saveThresholds": "保存阈值",
                "op.thresholdSaved": "阈值已保存",
                "op.window1d": "1 天",
                "op.window3d": "3 天",
                "op.window7d": "7 天",
                "op.window14d": "14 天",
                "op.methodTitle": "方法与指标",
                "op.methodSub": "仪表盘如何把帖子变成情感、话题簇与注意力加权简报。",
                "op.pipeline": "处理流程",
                "op.stepIngest": "数据进入",
                "op.stepIngestText": "演示数据、模拟实时流，或导入的文本/CSV。",
                "op.stepVector": "向量化",
                "op.stepVectorText": "中文字符二元组 + 英文单词，2500 维 TF-IDF。",
                "op.stepSVM": "情感分类",
                "op.stepSVMText": "一对多线性 SVM + 合页损失，softmax 转置信度。",
                "op.stepCluster": "话题聚类",
                "op.stepClusterText": "子议题关注度向量 → 每个事件分别跑 K-Means 与 GMM/EM。",
                "op.stepAttention": "注意力池化",
                "op.stepAttentionText": "TF-IDF 相关度与情感显著度做 softmax 加权。",
                "op.stepBrief": "简报与预警",
                "op.stepBriefText": "阈值规则触发预警，并生成、保存 Markdown 简报。",
                "op.svmAccuracy": "SVM 准确率",
                "op.nbAccuracy": "朴素贝叶斯准确率",
                "op.macroF1": "宏平均 F1",
                "op.vocab": "词表大小",
                "op.ngramHint": "单字 + 二元组",
                "op.seedPosts": "演示帖子",
                "op.maxMargin": "最大间隔分类器",
                "op.svmText": "线性 SVM 为每个类别学习一个权重向量，最大化正负证据之间的间隔。合页损失允许少量难分样本，L2 正则约束权重；推理时用带温度的 softmax 把判别得分转成概率。",
                "op.clusterText": "每条帖子先投影为四个子议题关键词的关注度分布（价格、卫生、服务、替代）。K-Means 在这些分布上交替“分配—更新中心”；没有命中任何子议题词的帖子单独组成“综合讨论”簇。",
                "op.gmmText": "高斯混合模型把同样的关注度向量看作若干高斯分量的加权和。EM 交替计算责任度（E 步）与更新参数（M 步），每轮对数似然都会上升。簇旁显示的软质量就是该分量责任度之和。",
                "op.attentionText": "在每条帖子内部，词典词按 TF-IDF 相关度与情感分数绝对值获得 softmax 注意力权重；跨帖子聚合后得到仪表盘关键词榜，并写入简报。",
                "op.formulaAttention": "logit(t) = tf(t,d) · idf(t) · (1 + |score(d)|)；α(t) = softmax(logit)",
                "op.limitations": "局限说明",
                "op.limitationText": "演示语料是模板合成的，准确率相比真实噪声社交数据偏乐观；话题簇依赖人工子议题词典，并会随新帖子重新估计。",
                "op.dataNote": "全部推理都在本机离线完成，数据只写入本地 SQLite，不会离开这台电脑。",
                "op.perClass": "分类别评估",
                "op.testSet": "留出测试集",
                "op.class": "类别",
                "op.precision": "精确率",
                "op.recall": "召回率",
                "op.f1": "F1",
                "op.support": "样本数",
                "op.confusion": "混淆矩阵",
                "op.actual": "真实",
                "op.predicted": "预测",
                "op.lexicon": "情感证据词",
                "op.positiveTerms": "正向证据",
                "op.negativeTerms": "负向证据",
                "op.clusterParams": "训练得到的聚类参数",
                "op.trainedParams": "按事件 K-Means / GMM",
                "op.component": "分量",
                "op.kmeans": "K-Means",
                "op.gmm": "GMM",
                "op.size": "规模",
                "op.terms": "代表词",
                "op.inertia": "惯性",
                "op.logLikelihood": "对数似然",
                "op.iterations": "EM 轮数",
                "op.trainedAt": "训练时间",
                "op.modelMissing": "未找到模型文件",
                "op.modelMissingText": "系统会退回词典情感规则。运行 ml/train_opinion.py 后重启即可启用 SVM。",
                "op.alertThresholds": "预警阈值",
            },
        },
    };
})();
