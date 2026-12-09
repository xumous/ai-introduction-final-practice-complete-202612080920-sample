/* ==========================================================================
   pages.js —— AI 辩论队队友（DebateMate）的业务页面

   页面结构：
   - Debate room：选择辩题与立场，生成立论稿，查看攻击地图，与 AI 对练并查看评分卡；
   - Argument library：搜索、按类型/立场/辩题筛选论点，展开证据与攻击关系；
   - Strategy lab：解释极小极大 + α-β 与 MCTS，运行攻击推演并展示搜索树；
   - History：历史会话列表、详情与删除。

   平台能力通过 window.AIP 访问；该对象在 shell.js 中创建，组件运行时才使用，
   因此文件加载阶段不会解构它。所有文案均提供中英文。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与隐式全局变量。

    // ↓ 取辩题标题：优先当前语言，缺失时回退英文。
    function motionTitle(motion, locale) {
        // ↓ 防御空对象。
        if (!motion) {
            // ↓ 返回占位。
            return "—";
        }
        // ↓ 中文取 title_zh，否则 title_en。
        return locale === "zh" ? (motion.title_zh || motion.title_en) : (motion.title_en || motion.title_zh);
    }

    // ↓ 取立场标签。
    function sideLabel(side, locale) {
        // ↓ pro / con 映射。
        if (side === "pro") {
            // ↓ 正方。
            return locale === "zh" ? "正方" : "Proposition";
        }
        // ↓ 反方。
        if (side === "con") {
            // ↓ 反方。
            return locale === "zh" ? "反方" : "Opposition";
        }
        // ↓ 其它。
        return side || "—";
    }

    // ↓ 取论点类型标签。
    function typeLabel(type, locale) {
        // ↓ 词典。
        const map = {
            fact: {en: "Fact", zh: "事实"},
            value: {en: "Value", zh: "价值"},
            policy: {en: "Policy", zh: "政策"},
            evidence: {en: "Evidence", zh: "证据"},
        };
        // ↓ 取对应语言。
        return (map[type] || {en: type, zh: type})[locale] || type;
    }

    // ↓ 评级对应的徽标样式。
    function verdictClass(verdict) {
        // ↓ 强。
        if (verdict === "strong") {
            // ↓ 绿色。
            return "badge-success";
        }
        // ↓ 稳。
        if (verdict === "solid") {
            // ↓ 主题色。
            return "badge-accent";
        }
        // ↓ 待改进。
        if (verdict === "developing") {
            // ↓ 黄色。
            return "badge-warning";
        }
        // ↓ 弱或空。
        return "badge-danger";
    }

    // ↓ 把 0-1 分数转成整数百分比。
    function pct(value) {
        // ↓ NaN 防御。
        if (value === null || value === undefined || isNaN(Number(value))) {
            // ↓ 返回 0。
            return 0;
        }
        // ↓ 四舍五入。
        return Math.round(Number(value) * 100);
    }

    // ↓ 把博弈分数 [-1,1] 转成“威胁度” 0-100：我方分数越低，威胁越高。
    function threatPct(ourScore) {
        // ↓ 分数截断。
        const score = Math.max(-1, Math.min(1, Number(ourScore) || 0));
        // ↓ 线性映射。
        return Math.round((1 - (score + 1) / 2) * 100);
    }

    // ↓ 把搜索树节点转成 ECharts tree 数据；限制深度与分支，避免图过密。
    function toChartNode(node, locale, depth, maxDepth) {
        // ↓ 防御空节点。
        if (!node) {
            // ↓ 返回空。
            return null;
        }
        // ↓ 当前层是否还有子节点。
        const children = (depth < maxDepth ? (node.children || []) : []).slice(0, 4);
        // ↑ 每层最多四个子节点，保证可读性。
        // ↓ 根据立场选择颜色：我方用主题色，对手用灰色，证据用青色。
        let color = "#94a3b8";
        // ↓ 我方。
        if (node.side === "pro" || node.side === "con") {
            // ↓ 用主题色与灰色区分双方。
            color = node.side === "pro" ? "#4338CA" : "#94a3b8";
        }
        // ↓ 组装。
        return {
            name: locale === "zh" ? (node.name_zh || node.name) : (node.name || node.name_zh),
            node_id: node.id,
            side: node.side,
            score: node.score,
            our_score: node.our_score,
            itemStyle: {color: color},
            symbolSize: depth === 0 ? 16 : (depth === 1 ? 12 : 9),
            children: children.map(function (child) {
                // ↓ 递归转换。
                return toChartNode(child, locale, depth + 1, maxDepth);
            }).filter(function (item) {
                // ↓ 过滤空节点。
                return !!item;
            }),
        };
    }

    // ↓ 构造 ECharts 攻击树配置。
    function treeOption(rootNode, locale) {
        // ↓ 数据。
        const data = toChartNode(rootNode, locale, 0, 3);
        // ↓ 返回配置。
        return {
            backgroundColor: "transparent", // ↑ 透明背景，跟随主题。
            tooltip: {
                formatter: function (params) {
                    // ↓ 自绘提示：显示名称、立场与分数。
                    const d = params.data || {};
                    // ↓ 分数文本。
                    const score = d.our_score === undefined || d.our_score === null ? "—" : Number(d.our_score).toFixed(3);
                    // ↓ 返回 HTML。
                    return String(d.name || "") + "<br/>" + (locale === "zh" ? "我方分数" : "Our score") + ": " + score;
                },
            },
            series: [{
                type: "tree",
                data: data ? [data] : [],
                orient: "LR", // ↑ 从左到右展开。
                top: "2%",
                left: "8%",
                bottom: "2%",
                right: "20%",
                roam: true, // ↑ 允许缩放与拖动。
                symbol: "circle",
                edgeShape: "curve", // ↑ 曲线更柔和。
                initialTreeDepth: 4,
                label: {
                    position: "left",
                    verticalAlign: "middle",
                    align: "right",
                    fontSize: 10,
                    color: "#64748b",
                    width: 160,
                    overflow: "truncate",
                },
                leaves: {
                    label: {
                        position: "right",
                        verticalAlign: "middle",
                        align: "left",
                    },
                },
                emphasis: {focus: "descendant"}, // ↑ 悬停高亮整条线。
                lineStyle: {color: "#cbd5e1", width: 1.2},
                animationDuration: 400,
            }],
        };
    }

    /* ------------------------------------------------------------------
       一、辩论室
       ------------------------------------------------------------------ */
    const DebateRoom = {
        // ↓ 组件名。
        name: "DebateRoom",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、副标题与离线标记。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dm.title') }}</h1>
            <p class="page-sub">{{ t('dm.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('dm.offline') }}</span>
          </div>
        </div>

        <!-- ↓ 设置卡：辩题、立场与两个核心动作。 -->
        <section class="card">
          <div class="card-body">
            <div class="grid grid-3">
              <div class="field">
                <label class="label">{{ t('dm.motion') }}</label>
                <select class="select" v-model="motionId" :disabled="busy" @change="onSetupChange">
                  <option v-for="m in motions" :key="m.id" :value="m.id">{{ motionTitle(m, locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('dm.side') }}</label>
                <div class="row" style="gap:6px;">
                  <button class="btn" :class="side === 'pro' ? 'btn-primary' : 'btn-ghost'" :disabled="busy" @click="setSide('pro')">{{ t('dm.pro') }}</button>
                  <button class="btn" :class="side === 'con' ? 'btn-primary' : 'btn-ghost'" :disabled="busy" @click="setSide('con')">{{ t('dm.con') }}</button>
                </div>
              </div>
              <div class="field">
                <label class="label">&nbsp;</label>
                <div class="row" style="gap:6px;">
                  <button class="btn btn-primary" :disabled="busy || !motionId" @click="buildCase">
                    <span v-if="building" class="btn-spinner"></span>
                    <Icon v-else name="file" :size="15" />
                    <span>{{ t('dm.build') }}</span>
                  </button>
                  <button class="btn btn-ghost" :disabled="busy || !motionId" @click="runPlan">
                    <span v-if="planning" class="btn-spinner"></span>
                    <Icon v-else name="activity" :size="15" />
                    <span>{{ t('dm.plan') }}</span>
                  </button>
                </div>
              </div>
            </div>
            <div class="row between mt-8">
              <span class="hint">{{ t('dm.setupHint') }}</span>
              <button v-if="speech || plan || sessionId" class="btn btn-sm btn-ghost" @click="reset">
                <Icon name="refresh" :size="14" /> {{ t('dm.reset') }}
              </button>
            </div>
          </div>
        </section>

        <!-- ↓ 错误提示。 -->
        <section v-if="error" class="card mt-16">
          <div class="card-body">
            <div class="error-text">{{ error }}</div>
          </div>
        </section>

        <div class="split mt-16">
          <div class="stack">
            <!-- ↓ 立论稿。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dm.speech') }}</div>
                <div class="row" v-if="speech">
                  <span class="badge">{{ speech.evidence_count }} {{ t('dm.evidence') }}</span>
                  <span class="badge">{{ speech.word_count }} {{ t('dm.words') }}</span>
                  <button class="btn btn-sm btn-ghost" @click="copySpeech"><Icon name="copy" :size="14" /> {{ t('dm.copy') }}</button>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 加载态。 -->
                <div v-if="building" class="table-empty">{{ t('common.loading') }}</div>
                <!-- ↓ 空态。 -->
                <div v-else-if="!speech" class="empty">
                  <div class="empty-icon"><Icon name="file" :size="22" /></div>
                  <div class="empty-title">{{ t('dm.speechEmptyTitle') }}</div>
                  <div class="empty-text">{{ t('dm.speechEmptyText') }}</div>
                </div>
                <!-- ↓ 内容。 -->
                <div v-else class="stack" style="gap:14px;">
                  <div v-for="section in speech.sections" :key="section.key" class="stack" style="gap:6px;">
                    <div class="row" style="gap:8px;">
                      <span class="badge badge-accent">{{ section.heading_en }}</span>
                      <span class="strong small">{{ locale === 'zh' ? section.heading_zh : section.heading_en }}</span>
                    </div>
                    <p v-for="(p, pi) in section.paragraphs" :key="pi" class="small" style="margin:0;line-height:1.7;">
                      {{ locale === 'zh' ? p.zh : p.en }}
                    </p>
                    <div v-if="section.citations && section.citations.length" class="stack" style="gap:4px;">
                      <a v-for="c in section.citations" :key="c.id" :href="c.url" target="_blank" rel="noopener" class="small" style="color:var(--accent);text-decoration:none;">
                        [{{ c.id }}] {{ c.source }} · {{ c.year }} — {{ locale === 'zh' ? c.title_zh : c.title_en }}
                      </a>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 攻击地图与最强攻击线。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dm.attackMap') }}</div>
                <div class="row" v-if="plan">
                  <span class="badge">{{ t('dm.nodes') }} {{ plan.minimax.nodes }}</span>
                  <span class="badge">{{ t('dm.pruned') }} {{ plan.minimax.pruned }}</span>
                  <span class="badge badge-warning">{{ t('dm.threat') }} {{ threatPct(plan.minimax.root_score) }}%</span>
                </div>
              </div>
              <div class="card-body">
                <div v-if="planning" class="table-empty">{{ t('common.loading') }}</div>
                <div v-else-if="!plan" class="empty">
                  <div class="empty-icon"><Icon name="activity" :size="22" /></div>
                  <div class="empty-title">{{ t('dm.attackEmptyTitle') }}</div>
                  <div class="empty-text">{{ t('dm.attackEmptyText') }}</div>
                </div>
                <template v-else>
                  <div ref="treeChart" class="chart lg"></div>
                  <div class="hint mt-8">{{ t('dm.lineHint') }}</div>
                  <div class="stack mt-8" style="gap:6px;">
                    <button v-for="(line, i) in plan.minimax.lines" :key="line.attack.id + '_' + i" class="nav-item" :style="{ background: selectedLine === i ? 'var(--surface-2)' : 'transparent', textAlign: 'left' }" @click="selectLine(i)">
                      <span class="badge" :class="line.attack.side === 'pro' ? 'badge-accent' : 'badge-warning'">{{ sideLabel(line.attack.side, locale) }}</span>
                      <span class="small" style="flex:1;">{{ locale === 'zh' ? line.attack.label_zh : line.attack.label_en }}</span>
                      <span class="mono small faint">{{ t('dm.threat') }} {{ threatPct(line.our_score) }}%</span>
                    </button>
                  </div>
                  <div v-if="selectedAttack" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <div class="strong small">{{ locale === 'zh' ? selectedAttack.attack.label_zh : selectedAttack.attack.label_en }}</div>
                        <span class="badge">{{ typeLabel(selectedAttack.attack.type, locale) }}</span>
                      </div>
                      <p class="small muted mt-8" style="margin-bottom:0;">{{ locale === 'zh' ? selectedAttack.warrant_zh : selectedAttack.warrant_en }}</p>
                      <div v-if="selectedAttack.best_response" class="mt-8">
                        <div class="label">{{ t('dm.bestResponse') }}</div>
                        <div class="small">{{ locale === 'zh' ? selectedAttack.best_response.claim_zh : selectedAttack.best_response.claim_en }}</div>
                      </div>
                      <div v-if="selectedAttack.evidence && selectedAttack.evidence.length" class="mt-8">
                        <div class="label">{{ t('dm.evidence') }}</div>
                        <div v-for="c in selectedAttack.evidence" :key="c.id" class="small muted">{{ c.source }} · {{ c.year }} · “{{ locale === 'zh' ? c.quote_zh : c.quote_en }}”</div>
                      </div>
                      <div v-if="selectedAttack.fallacies && selectedAttack.fallacies.length" class="row mt-8" style="flex-wrap:wrap;">
                        <span v-for="f in selectedAttack.fallacies" :key="f.id" class="badge badge-danger">{{ locale === 'zh' ? f.name_zh : f.name_en }}</span>
                      </div>
                    </div>
                  </div>
                  <div v-if="plan.mcts && plan.mcts.strategy && plan.mcts.strategy.length" class="mt-16">
                    <div class="label">{{ t('dm.strategy') }}</div>
                    <div class="stack" style="gap:4px;">
                      <div v-for="(step, si) in plan.mcts.strategy" :key="si" class="row small" style="align-items:flex-start;">
                        <span class="badge" :class="step.player === 'ours' ? 'badge-accent' : 'badge-warning'">{{ step.player === 'ours' ? t('dm.you') : t('dm.ai') }}</span>
                        <span class="muted" style="flex:1;">{{ locale === 'zh' ? step.label_zh : step.label_en }}</span>
                        <span class="mono faint">{{ step.visits }} v</span>
                      </div>
                    </div>
                  </div>
                </template>
              </div>
            </section>
          </div>

          <div class="stack">
            <!-- ↓ 对练聊天。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dm.spar') }}</div>
                <span v-if="sessionId" class="badge badge-accent">#{{ sessionId }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 没有会话时提示先构建立论。 -->
                <div v-if="!sessionId" class="empty" style="padding:28px 16px;">
                  <div class="empty-icon"><Icon name="message" :size="20" /></div>
                  <div class="empty-title">{{ t('dm.sparEmpty') }}</div>
                  <div class="empty-text">{{ t('dm.startFirst') }}</div>
                  <button class="btn btn-primary btn-sm mt-8" :disabled="building" @click="buildCase">{{ t('dm.build') }}</button>
                </div>
                <!-- ↓ 有会话时显示聊天。 -->
                <template v-else>
                  <div class="chat" ref="chatBox">
                    <div v-if="chat.length === 0" class="faint small center">{{ t('dm.sparHint') }}</div>
                    <div v-for="(message, mi) in chat" :key="mi" class="bubble" :class="message.role === 'user' ? 'user' : 'bot'">
                      {{ message.content }}
                      <div class="bubble-meta">
                        <span>{{ message.role === 'user' ? t('dm.you') : t('dm.ai') }}</span>
                        <span v-if="message.grade" class="badge" :class="verdictClass(message.grade.verdict)" style="margin-left:6px;">{{ pct(message.grade.overall) }}%</span>
                      </div>
                    </div>
                  </div>
                  <div class="composer">
                    <textarea class="textarea" v-model="chatInput" rows="2" :placeholder="t('dm.sparPlaceholder')" @keydown.ctrl.enter="send"></textarea>
                    <button class="btn btn-primary" :disabled="sending || !chatInput.trim()" @click="send">
                      <span v-if="sending" class="btn-spinner"></span>
                      <Icon v-else name="send" :size="15" />
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('dm.sparHint') }}</div>
                </template>
              </div>
            </section>

            <!-- ↓ 评分卡。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dm.scorecard') }}</div>
                <span v-if="scorecard && !scorecard.empty" class="badge" :class="verdictClass(scorecard.verdict)">{{ verdictText(scorecard.verdict) }}</span>
              </div>
              <div class="card-body">
                <div v-if="!scorecard || scorecard.empty" class="empty" style="padding:28px 16px;">
                  <div class="empty-icon"><Icon name="chart" :size="20" /></div>
                  <div class="empty-title">{{ t('dm.noScoreTitle') }}</div>
                  <div class="empty-text">{{ t('dm.noScoreText') }}</div>
                </div>
                <template v-else>
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('dm.overall') }}</div>
                      <div class="stat-value">{{ pct(scorecard.overall) }}%</div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('dm.rounds') }}</div>
                      <div class="stat-value" style="font-size:24px;">{{ scorecard.rounds }}</div>
                    </div>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(scorecard.overall) + '%', background: 'var(--accent)' }"></div></div>
                  <div class="stack mt-16" style="gap:8px;">
                    <div v-for="dim in dimensions" :key="dim.key">
                      <div class="between small"><span class="muted">{{ t(dim.label) }}</span><span class="mono">{{ pct(scorecard.dimensions[dim.key]) }}%</span></div>
                      <div class="bar"><div class="bar-fill" :style="{ width: pct(scorecard.dimensions[dim.key]) + '%', background: dim.key === 'fallacy_risk' ? 'var(--danger)' : 'var(--accent)' }"></div></div>
                    </div>
                  </div>
                  <div v-if="scorecard.tips && scorecard.tips.length" class="mt-16">
                    <div class="label">{{ t('dm.tips') }}</div>
                    <ul class="small muted" style="padding-left:18px;margin:0;">
                      <li v-for="(tip, ti) in scorecard.tips" :key="ti">{{ locale === 'zh' ? (scorecard.tips_zh && scorecard.tips_zh[ti]) : tip }}</li>
                    </ul>
                  </div>
                  <div v-if="scorecard.fallacies && scorecard.fallacies.length" class="mt-16">
                    <div class="label">{{ t('dm.fallacies') }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:6px;">
                      <span v-for="f in scorecard.fallacies" :key="f.id" class="badge badge-danger">{{ locale === 'zh' ? f.name_zh : f.name_en }} × {{ f.count }}</span>
                    </div>
                  </div>
                </template>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,        // ↑ 平台 API 引用。
                motions: [],            // ↑ 辩题列表。
                motionId: "ai_good",    // ↑ 当前辩题。
                side: "pro",            // ↑ 当前立场。
                speech: null,           // ↑ 立论稿。
                plan: null,             // ↑ 攻击推演结果。
                scorecard: null,        // ↑ 评分卡。
                sessionId: 0,           // ↑ 当前会话。
                chat: [],               // ↑ 对练消息。
                chatInput: "",          // ↑ 输入框。
                building: false,        // ↑ 立论加载态。
                planning: false,        // ↑ 推演加载态。
                sending: false,         // ↑ 发送加载态。
                error: "",              // ↑ 错误信息。
                selectedLine: 0,        // ↑ 选中的攻击线。
                chart: null,            // ↑ ECharts 实例。
                dimensions: [           // ↑ 评分维度配置。
                    {key: "relevance", label: "dm.relevance"},
                    {key: "evidence", label: "dm.evidenceScore"},
                    {key: "clarity", label: "dm.clarity"},
                    {key: "clash", label: "dm.clash"},
                    {key: "fallacy_risk", label: "dm.fallacyRisk"},
                ],
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                // ↓ 读取平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↓ 绑定平台翻译。
                return window.AIP.t;
            },
            // ↓ 当前是否忙碌。
            busy() {
                // ↓ 任一请求进行中都视为忙碌，避免重复点击。
                return this.building || this.planning || this.sending;
            },
            // ↓ 选中的攻击线对象。
            selectedAttack() {
                // ↓ 无推演返回空。
                if (!this.plan || !this.plan.minimax || !this.plan.minimax.lines) {
                    // ↓ 返回空。
                    return null;
                }
                // ↓ 返回当前下标。
                return this.plan.minimax.lines[this.selectedLine] || this.plan.minimax.lines[0] || null;
            },
        },
        // ↓ 挂载：加载辩题并自动构建一次示例立论，降低首次使用门槛。
        mounted() {
            // ↓ 加载辩题。
            this.loadMotions();
        },
        // ↓ 卸载：销毁图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 实例存在则销毁。
            if (this.chart) {
                // ↓ 销毁。
                this.chart.dispose();
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露模板辅助函数。
            motionTitle: motionTitle,
            sideLabel: sideLabel,
            typeLabel: typeLabel,
            verdictClass: verdictClass,
            pct: pct,
            threatPct: threatPct,
            // ↓ 评级文案。
            verdictText(verdict) {
                // ↓ 映射。
                const map = {
                    strong: "dm.verdictStrong",
                    solid: "dm.verdictSolid",
                    developing: "dm.verdictDeveloping",
                    weak: "dm.verdictWeak",
                    empty: "dm.verdictEmpty",
                };
                // ↓ 翻译。
                return this.t(map[verdict] || "dm.verdictEmpty");
            },
            // ↓ 加载辩题。
            async loadMotions() {
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/motions");
                    // ↓ 保存。
                    this.motions = data.items || [];
                    // ↓ 默认选中第一条。
                    if (this.motions.length) {
                        // ↓ 设置。
                        this.motionId = this.motions[0].id;
                    }
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                }
            },
            // ↓ 切换立场。
            setSide(nextSide) {
                // ↓ 相同则忽略。
                if (this.side === nextSide) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 设置。
                this.side = nextSide;
                // ↓ 清空旧结果，避免立场与内容不一致。
                this.onSetupChange();
            },
            // ↓ 辩题或立场变化：清空立论、推演、聊天与评分卡。
            onSetupChange() {
                // ↓ 清空立论。
                this.speech = null;
                // ↓ 清空推演。
                this.plan = null;
                // ↓ 清空评分卡。
                this.scorecard = null;
                // ↓ 清空会话。
                this.sessionId = 0;
                // ↓ 清空聊天。
                this.chat = [];
                // ↓ 清空选择。
                this.selectedLine = 0;
                // ↓ 销毁图表。
                if (this.chart) {
                    // ↓ 销毁。
                    this.chart.dispose();
                    // ↓ 置空。
                    this.chart = null;
                }
            },
            // ↓ 重置全部。
            reset() {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 调用统一清理。
                this.onSetupChange();
                // ↓ 清空输入。
                this.chatInput = "";
            },
            // ↓ 构建立论稿。
            async buildCase() {
                // ↓ 防重复。
                if (this.building || !this.motionId) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 清空错误。
                this.error = "";
                // ↓ 进入加载。
                this.building = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/build-case", {
                        motion_id: this.motionId,
                        side: this.side,
                    });
                    // ↓ 保存立论。
                    this.speech = data.speech;
                    // ↓ 保存会话。
                    this.sessionId = data.session_id;
                    // ↓ 清空聊天与评分卡。
                    this.chat = [];
                    this.scorecard = data.scorecard || null;
                    // ↓ 提示。
                    window.AIP.toast(this.t("dm.built"), "success");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.building = false;
                }
            },
            // ↓ 运行攻击推演。
            async runPlan() {
                // ↓ 防重复。
                if (this.planning || !this.motionId) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 清空错误。
                this.error = "";
                // ↓ 进入加载。
                this.planning = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求：固定深度 4、220 次 MCTS 迭代，兼顾速度与质量。
                    const data = await window.AIP.api.post("/api/domain/attack-plan", {
                        motion_id: this.motionId,
                        side: this.side,
                        depth: 4,
                        iterations: 220,
                    });
                    // ↓ 保存。
                    this.plan = data;
                    // ↓ 默认选中第一条。
                    this.selectedLine = 0;
                    // ↓ 下一帧渲染图表。
                    this.$nextTick(this.renderChart);
                    // ↓ 提示。
                    window.AIP.toast(this.t("dm.planned"), "success");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.planning = false;
                }
            },
            // ↓ 选择攻击线。
            selectLine(index) {
                // ↓ 设置。
                this.selectedLine = index;
            },
            // ↓ 渲染攻击树。
            renderChart() {
                // ↓ 防御。
                if (!this.plan || !this.plan.tree || !this.$refs.treeChart) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 销毁旧图。
                if (this.chart) {
                    // ↓ 销毁。
                    this.chart.dispose();
                }
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.treeChart, treeOption(this.plan.tree, this.locale));
            },
            // ↓ 复制立论稿全文。
            async copySpeech() {
                // ↓ 防御。
                if (!this.speech) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 按语言取全文。
                const text = this.locale === "zh" ? this.speech.full_text_zh : this.speech.full_text_en;
                // ↓ 调用平台复制（该函数内部会给出复制提示）。
                window.AIP.copy(text);
                // ↓ 追加一条业务提示，明确复制的是立论稿。
                window.AIP.toast(this.t("dm.copied"), "success");
            },
            // ↓ 发送对练消息。
            async send() {
                // ↓ 校验。
                if (!this.chatInput.trim() || !this.sessionId || this.sending) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 内容。
                const content = this.chatInput.trim();
                // ↓ 清空输入。
                this.chatInput = "";
                // ↓ 本地追加用户消息。
                this.chat.push({role: "user", content: content});
                // ↓ 进入发送态。
                this.sending = true;
                // ↓ 滚动到底部。
                this.scrollChat();
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/spar", {
                        session_id: this.sessionId,
                        message: content,
                        locale: this.locale,
                    });
                    // ↓ 给最后一条用户消息附加评分。
                    const lastUser = this.chat[this.chat.length - 1];
                    // ↓ 存在则赋值。
                    if (lastUser) {
                        // ↓ 附加。
                        lastUser.grade = data.grade;
                    }
                    // ↓ 追加 AI 回复。
                    this.chat.push({role: "ai", content: data.reply});
                    // ↓ 更新评分卡。
                    this.scorecard = data.scorecard || this.scorecard;
                    // ↓ 滚动。
                    this.scrollChat();
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sending = false;
                }
            },
            // ↓ 滚动聊天到底部。
            scrollChat() {
                // ↓ 下一帧执行，确保 DOM 已更新。
                this.$nextTick(() => {
                    // ↓ 容器。
                    const box = this.$refs.chatBox;
                    // ↓ 存在则滚动。
                    if (box) {
                        // ↓ 设置滚动位置。
                        box.scrollTop = box.scrollHeight;
                    }
                });
            },
        },
    };

    /* ------------------------------------------------------------------
       二、论点库
       ------------------------------------------------------------------ */
    const ArgumentLibrary = {
        // ↓ 组件名。
        name: "ArgumentLibrary",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dm.library') }}</h1>
            <p class="page-sub">{{ t('dm.librarySub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ items.length }} / {{ allTotal }}</span>
          </div>
        </div>

        <!-- ↓ 筛选卡。 -->
        <section class="card">
          <div class="card-body">
            <div class="grid grid-4">
              <div class="field">
                <label class="label">{{ t('dm.search') }}</label>
                <input class="input" v-model="query" :placeholder="t('dm.searchPlaceholder')" @keyup.enter="load" />
              </div>
              <div class="field">
                <label class="label">{{ t('dm.motion') }}</label>
                <select class="select" v-model="motionId">
                  <option value="">{{ t('dm.allMotions') }}</option>
                  <option v-for="m in motions" :key="m.id" :value="m.id">{{ motionTitle(m, locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('dm.side') }}</label>
                <select class="select" v-model="side">
                  <option value="">{{ t('dm.allSides') }}</option>
                  <option value="pro">{{ t('dm.pro') }}</option>
                  <option value="con">{{ t('dm.con') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('dm.type') }}</label>
                <select class="select" v-model="argType">
                  <option value="">{{ t('dm.allTypes') }}</option>
                  <option value="fact">{{ t('dm.typeFact') }}</option>
                  <option value="value">{{ t('dm.typeValue') }}</option>
                  <option value="policy">{{ t('dm.typePolicy') }}</option>
                </select>
              </div>
            </div>
            <div class="row between mt-8">
              <span class="hint">{{ t('dm.libraryHint') }}</span>
              <div class="row" style="gap:6px;">
                <button class="btn btn-sm btn-ghost" @click="resetFilters">{{ t('dm.reset') }}</button>
                <button class="btn btn-sm btn-primary" :disabled="loading" @click="load">
                  <span v-if="loading" class="btn-spinner"></span>
                  <Icon v-else name="search" :size="14" />
                  <span>{{ t('dm.search') }}</span>
                </button>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 错误。 -->
        <section v-if="error" class="card mt-16"><div class="card-body"><div class="error-text">{{ error }}</div></div></section>

        <!-- ↓ 加载态。 -->
        <section v-if="loading" class="card mt-16"><div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div></section>

        <!-- ↓ 空态。 -->
        <section v-else-if="items.length === 0" class="card mt-16">
          <div class="card-body">
            <div class="empty">
              <div class="empty-icon"><Icon name="book" :size="22" /></div>
              <div class="empty-title">{{ t('dm.noResults') }}</div>
              <div class="empty-text">{{ t('dm.noResultsText') }}</div>
            </div>
          </div>
        </section>

        <!-- ↓ 论点卡片列表。 -->
        <div v-else class="stack mt-16" style="gap:12px;">
          <section v-for="item in items" :key="item.id" class="card">
            <div class="card-head">
              <div class="row" style="flex-wrap:wrap;gap:6px;">
                <span class="badge badge-accent">{{ sideLabel(item.side, locale) }}</span>
                <span class="badge">{{ typeLabel(item.type, locale) }}</span>
                <span v-if="item.core" class="badge badge-success">{{ t('dm.core') }}</span>
                <span v-for="tag in item.tags" :key="tag" class="badge">{{ tag }}</span>
              </div>
              <div class="row" style="gap:8px;">
                <span class="mono small">{{ t('dm.strength') }} {{ pct(item.strength) }}%</span>
              </div>
            </div>
            <div class="card-body">
              <div class="bar"><div class="bar-fill" :style="{ width: pct(item.strength) + '%', background: 'var(--accent)' }"></div></div>
              <p class="strong mt-8" style="margin-bottom:4px;">{{ locale === 'zh' ? item.claim_zh : item.claim_en }}</p>
              <p class="small muted" style="margin:0 0 8px;">{{ locale === 'zh' ? item.warrant_zh : item.warrant_en }}</p>
              <div v-if="item.citations && item.citations.length" class="stack" style="gap:4px;">
                <div v-for="c in item.citations" :key="c.id" class="small">
                  <a :href="c.url" target="_blank" rel="noopener" style="color:var(--accent);text-decoration:none;">[{{ c.id }}] {{ c.source }} · {{ c.year }}</a>
                  <span class="muted"> — “{{ locale === 'zh' ? c.quote_zh : c.quote_en }}”</span>
                </div>
              </div>
              <div v-if="item.attacks && item.attacks.length" class="mt-8">
                <span class="label">{{ t('dm.attacks') }}: </span>
                <span class="small muted">{{ attackText(item) }}</span>
              </div>
              <div v-if="item.fallacies && item.fallacies.length" class="row mt-8" style="flex-wrap:wrap;">
                <span v-for="f in item.fallacies" :key="f" class="badge badge-danger">{{ f }}</span>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,     // ↑ 平台 API。
                items: [],           // ↑ 论点列表。
                motions: [],         // ↑ 辩题。
                allTotal: 0,         // ↑ 全部论点数量。
                query: "",           // ↑ 搜索词。
                motionId: "",        // ↑ 辩题过滤。
                side: "",            // ↑ 立场过滤。
                argType: "",         // ↑ 类型过滤。
                loading: false,      // ↑ 加载态。
                error: "",           // ↑ 错误。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 读取平台。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 绑定。
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载数据。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板辅助。
            motionTitle: motionTitle,
            sideLabel: sideLabel,
            typeLabel: typeLabel,
            pct: pct,
            // ↓ 把攻击目标拼成一句可读文本，避免在模板里写函数表达式。
            attackText(item) {
                // ↓ 防御空列表。
                const list = item.attacks || [];
                // ↓ 逐条取当前语言标题。
                return list.map((entry) => this.locale === "zh" ? entry.label_zh : entry.label_en).join(" · ");
            },
            // ↓ 加载论点。
            async load() {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 进入加载。
                this.loading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 拼接查询参数。
                    const params = "?q=" + encodeURIComponent(this.query) + "&motion=" + encodeURIComponent(this.motionId) + "&side=" + encodeURIComponent(this.side) + "&type=" + encodeURIComponent(this.argType);
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/arguments" + params);
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 总数。
                    this.allTotal = data.all_total || this.items.length;
                    // ↓ 辩题列表。
                    this.motions = data.motions || [];
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 重置筛选。
            resetFilters() {
                // ↓ 清空。
                this.query = "";
                this.motionId = "";
                this.side = "";
                this.argType = "";
                // ↓ 重新加载。
                this.load();
            },
        },
    };

    /* ------------------------------------------------------------------
       三、策略实验室
       ------------------------------------------------------------------ */
    const StrategyLab = {
        // ↓ 组件名。
        name: "StrategyLab",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dm.lab') }}</h1>
            <p class="page-sub">{{ t('dm.labSub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('dm.offline') }}</span>
          </div>
        </div>

        <!-- ↓ 算法解释。 -->
        <div class="grid grid-3">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('dm.minimax') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('dm.minimaxExplain') }}</p>
              <div class="code small">{{ t('dm.minimaxFormula') }}</div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('dm.mcts') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('dm.mctsExplain') }}</p>
              <div class="code small">{{ t('dm.mctsFormula') }}</div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('dm.evalTitle') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('dm.evalExplain') }}</p>
              <div v-if="model && model.game_eval" class="stack" style="gap:4px;">
                <div v-for="(value, key) in model.game_eval" :key="key" class="kv">
                  <span class="faint small">{{ key }}</span>
                  <span class="mono small">{{ value }}</span>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- ↓ 控制台。 -->
        <section class="card mt-16">
          <div class="card-body">
            <div class="grid grid-4">
              <div class="field">
                <label class="label">{{ t('dm.motion') }}</label>
                <select class="select" v-model="motionId">
                  <option v-for="m in motions" :key="m.id" :value="m.id">{{ motionTitle(m, locale) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('dm.side') }}</label>
                <select class="select" v-model="side">
                  <option value="pro">{{ t('dm.pro') }}</option>
                  <option value="con">{{ t('dm.con') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('dm.depth') }}</label>
                <select class="select" v-model.number="depth">
                  <option :value="2">2</option>
                  <option :value="3">3</option>
                  <option :value="4">4</option>
                  <option :value="5">5</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('dm.iterations') }}</label>
                <input class="input" type="number" min="40" max="600" step="20" v-model.number="iterations" />
              </div>
            </div>
            <div class="row between mt-8">
              <span class="hint">{{ t('dm.labHint') }}</span>
              <button class="btn btn-primary" :disabled="loading" @click="run">
                <span v-if="loading" class="btn-spinner"></span>
                <Icon v-else name="play" :size="15" />
                <span>{{ t('dm.runPlan') }}</span>
              </button>
            </div>
          </div>
        </section>

        <!-- ↓ 错误。 -->
        <section v-if="error" class="card mt-16"><div class="card-body"><div class="error-text">{{ error }}</div></div></section>

        <!-- ↓ 加载态。 -->
        <section v-if="loading" class="card mt-16"><div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div></section>

        <!-- ↓ 空态。 -->
        <section v-else-if="!plan" class="card mt-16">
          <div class="card-body">
            <div class="empty">
              <div class="empty-icon"><Icon name="activity" :size="22" /></div>
              <div class="empty-title">{{ t('dm.labEmptyTitle') }}</div>
              <div class="empty-text">{{ t('dm.labEmptyText') }}</div>
            </div>
          </div>
        </section>

        <!-- ↓ 结果。 -->
        <template v-else>
          <div class="grid grid-4 mt-16">
            <div class="card stat-card"><div class="stat-label">{{ t('dm.nodes') }}</div><div class="stat-value">{{ plan.minimax.nodes }}</div><div class="stat-foot">{{ t('dm.depth') }} {{ plan.minimax.depth }}</div></div>
            <div class="card stat-card"><div class="stat-label">{{ t('dm.pruned') }}</div><div class="stat-value">{{ plan.minimax.pruned }}</div><div class="stat-foot">{{ t('dm.alphaBeta') }}</div></div>
            <div class="card stat-card"><div class="stat-label">{{ t('dm.threat') }}</div><div class="stat-value">{{ threatPct(plan.minimax.root_score) }}%</div><div class="stat-foot">{{ t('dm.rootScore') }} {{ Number(plan.minimax.root_score).toFixed(3) }}</div></div>
            <div class="card stat-card"><div class="stat-label">{{ t('dm.mctsVisits') }}</div><div class="stat-value">{{ plan.mcts.visits }}</div><div class="stat-foot">{{ plan.mcts.iterations }} {{ t('dm.iterations') }}</div></div>
          </div>

          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dm.attackTree') }}</div><span class="badge">{{ plan.root.id }} · {{ t('dm.rootsAnalyzed') }} {{ plan.minimax.roots_analyzed.length }}</span></div>
              <div class="card-body"><div ref="labChart" class="chart lg"></div></div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dm.attackLines') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:6px;">
                  <button v-for="(line, i) in plan.minimax.lines" :key="line.attack.id + '_' + i" class="nav-item" :style="{ background: selected === i ? 'var(--surface-2)' : 'transparent', textAlign: 'left' }" @click="selected = i">
                    <span class="badge" :class="line.attack.side === 'pro' ? 'badge-accent' : 'badge-warning'">{{ sideLabel(line.attack.side, locale) }}</span>
                    <span class="small" style="flex:1;">{{ locale === 'zh' ? line.attack.label_zh : line.attack.label_en }}</span>
                    <span class="mono small faint">{{ t('dm.threat') }} {{ threatPct(line.our_score) }}%</span>
                  </button>
                </div>
                <div v-if="currentLine" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="small muted">{{ t('dm.attackFrom') }}: {{ locale === 'zh' ? currentLine.root.label_zh : currentLine.root.label_en }}</div>
                    <div class="small muted mt-8">{{ locale === 'zh' ? currentLine.warrant_zh : currentLine.warrant_en }}</div>
                    <div v-if="currentLine.best_response" class="mt-8">
                      <div class="label">{{ t('dm.bestResponse') }}</div>
                      <div class="small">{{ locale === 'zh' ? currentLine.best_response.claim_zh : currentLine.best_response.claim_en }}</div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('dm.strategy') }}</div><span class="badge">{{ plan.mcts.strategy_visits }} {{ t('dm.mctsVisits') }}</span></div>
            <div class="card-body">
              <div v-if="!plan.mcts.strategy || plan.mcts.strategy.length === 0" class="muted small">{{ t('dm.strategyEmpty') }}</div>
              <div v-else class="stack" style="gap:6px;">
                <div v-for="(step, si) in plan.mcts.strategy" :key="si" class="row" style="align-items:flex-start;">
                  <span class="badge" :class="step.player === 'ours' ? 'badge-accent' : 'badge-warning'">{{ step.player === 'ours' ? t('dm.you') : t('dm.ai') }}</span>
                  <div style="flex:1;">
                    <div class="small">{{ locale === 'zh' ? step.label_zh : step.label_en }}</div>
                    <div class="faint small mono">{{ step.arg_id }} · {{ step.visits }} visits · value {{ step.value }}</div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <section class="card mt-16" v-if="model">
            <div class="card-head"><div class="card-title">{{ t('dm.modelWeights') }}</div></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div class="stack" style="gap:4px;">
                  <div v-for="row in model.coefficients" :key="row.feature" class="kv">
                    <span class="faint small">{{ row.feature }}</span>
                    <span class="mono small">{{ row.weight }}</span>
                  </div>
                </div>
                <div class="stack" style="gap:4px;">
                  <div class="kv"><span class="faint">{{ t('dm.accuracy') }}</span><span class="mono">{{ pct(model.metrics.logistic_accuracy) }}%</span></div>
                  <div class="kv"><span class="faint">{{ t('dm.f1') }}</span><span class="mono">{{ model.metrics.logistic_f1 }}</span></div>
                  <div class="kv"><span class="faint">{{ t('dm.r2') }}</span><span class="mono">{{ model.metrics.ridge_r2 }}</span></div>
                  <div class="kv"><span class="faint">{{ t('dm.features') }}</span><span class="mono">{{ model.features.length }}</span></div>
                  <div class="kv"><span class="faint">{{ t('dm.tfidf') }}</span><span class="mono">{{ model.tfidf.vocabulary }}</span></div>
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
                AIP: window.AIP,     // ↑ 平台 API。
                motions: [],         // ↑ 辩题。
                motionId: "ai_good", // ↑ 当前辩题。
                side: "pro",         // ↑ 当前立场。
                depth: 4,            // ↑ 搜索深度。
                iterations: 220,     // ↑ MCTS 迭代。
                plan: null,          // ↑ 推演结果。
                model: null,         // ↑ 模型信息。
                loading: false,      // ↑ 加载态。
                error: "",           // ↑ 错误。
                selected: 0,         // ↑ 选中的攻击线。
                chart: null,         // ↑ 图表。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 读取。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 绑定。
                return window.AIP.t;
            },
            // ↓ 当前攻击线。
            currentLine() {
                // ↓ 防御。
                if (!this.plan || !this.plan.minimax || !this.plan.minimax.lines) {
                    // ↓ 返回空。
                    return null;
                }
                // ↓ 返回。
                return this.plan.minimax.lines[this.selected] || this.plan.minimax.lines[0] || null;
            },
        },
        // ↓ 挂载：加载辩题与模型信息。
        mounted() {
            // ↓ 加载。
            this.loadSetup();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 销毁。
            if (this.chart) {
                // ↓ 销毁。
                this.chart.dispose();
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板辅助。
            motionTitle: motionTitle,
            sideLabel: sideLabel,
            threatPct: threatPct,
            pct: pct,
            // ↓ 加载初始化数据。
            async loadSetup() {
                // ↓ try 包裹。
                try {
                    // ↓ 并行请求辩题与模型。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/motions"),
                        window.AIP.api.get("/api/domain/model"),
                    ]);
                    // ↓ 辩题。
                    this.motions = results[0].items || [];
                    // ↓ 默认。
                    if (this.motions.length) {
                        // ↓ 设置。
                        this.motionId = this.motions[0].id;
                    }
                    // ↓ 模型。
                    this.model = results[1];
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                }
            },
            // ↓ 运行推演。
            async run() {
                // ↓ 防重复。
                if (this.loading) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 清空错误。
                this.error = "";
                // ↓ 加载。
                this.loading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/attack-plan", {
                        motion_id: this.motionId,
                        side: this.side,
                        depth: this.depth,
                        iterations: this.iterations,
                    });
                    // ↓ 保存。
                    this.plan = data;
                    // ↓ 重置选择。
                    this.selected = 0;
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderChart);
                    // ↓ 提示。
                    window.AIP.toast(this.t("dm.planned"), "success");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 渲染图表。
            renderChart() {
                // ↓ 防御。
                if (!this.plan || !this.plan.tree || !this.$refs.labChart) {
                    // ↓ 返回。
                    return;
                }
                // ↓ 销毁旧图。
                if (this.chart) {
                    // ↓ 销毁。
                    this.chart.dispose();
                }
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.labChart, treeOption(this.plan.tree, this.locale));
            },
        },
    };

    /* ------------------------------------------------------------------
       四、历史会话
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "DebateHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dm.history') }}</h1>
            <p class="page-sub">{{ t('dm.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误。 -->
        <section v-if="error" class="card"><div class="card-body"><div class="error-text">{{ error }}</div></div></section>

        <!-- ↓ 列表。 -->
        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" :size="22" /></div>
              <div class="empty-title">{{ t('dm.noHistory') }}</div>
              <div class="empty-text">{{ t('dm.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('dm.motion') }}</th>
                    <th>{{ t('dm.side') }}</th>
                    <th>{{ t('dm.mode') }}</th>
                    <th>{{ t('dm.turns') }}</th>
                    <th>{{ t('dm.avgScore') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="small strong">{{ locale === 'zh' ? item.motion_title.zh : item.motion_title.en }}</div>
                      <div class="faint small">{{ item.title }}</div>
                    </td>
                    <td><span class="badge" :class="item.side === 'pro' ? 'badge-accent' : 'badge-warning'">{{ sideLabel(item.side, locale) }}</span></td>
                    <td><span class="badge">{{ item.mode }}</span></td>
                    <td class="mono">{{ item.turns }}</td>
                    <td class="mono">{{ pct(item.avg_score) }}%</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('dm.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 详情弹窗。 -->
        <div v-if="detail" class="modal-mask" @click.self="close">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ locale === 'zh' ? detail.session.motion_title.zh : detail.session.motion_title.en }} · {{ sideLabel(detail.session.side, locale) }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <template v-else>
                <div class="grid grid-2">
                  <div>
                    <div class="label">{{ t('dm.speech') }}</div>
                    <div v-if="!detail.session.speech || !detail.session.speech.sections" class="muted small">{{ t('dm.noSpeech') }}</div>
                    <div v-else class="stack" style="gap:8px;max-height:320px;overflow-y:auto;">
                      <div v-for="section in detail.session.speech.sections" :key="section.key">
                        <div class="badge badge-accent" style="margin-bottom:4px;">{{ locale === 'zh' ? section.heading_zh : section.heading_en }}</div>
                        <p v-for="(p, pi) in section.paragraphs" :key="pi" class="small muted" style="margin:0 0 4px;">{{ locale === 'zh' ? p.zh : p.en }}</p>
                      </div>
                    </div>
                  </div>
                  <div>
                    <div class="label">{{ t('dm.messages') }}</div>
                    <div class="stack" style="gap:6px;max-height:320px;overflow-y:auto;">
                      <div v-for="(turn, ti) in detail.turns" :key="ti" class="small">
                        <span class="badge" :class="turn.role === 'user' ? 'badge-info' : 'badge-accent'">{{ turn.role === 'user' ? t('dm.you') : t('dm.ai') }}</span>
                        <span class="muted">{{ turn.content }}</span>
                        <span v-if="turn.score && turn.score.overall" class="badge" :class="verdictClass(turn.score.verdict)" style="margin-left:4px;">{{ pct(turn.score.overall) }}%</span>
                      </div>
                      <div v-if="detail.turns.length === 0" class="muted small">{{ t('dm.noSpeech') }}</div>
                    </div>
                  </div>
                </div>
                <div class="divider"></div>
                <div class="grid grid-3">
                  <div class="stat-card"><div class="stat-label">{{ t('dm.overall') }}</div><div class="stat-value">{{ pct(detail.session.avg_score) }}%</div></div>
                  <div class="stat-card"><div class="stat-label">{{ t('dm.turns') }}</div><div class="stat-value">{{ detail.session.turns }}</div></div>
                  <div class="stat-card"><div class="stat-label">{{ t('dm.rounds') }}</div><div class="stat-value">{{ detail.session.scorecard.rounds || 0 }}</div></div>
                </div>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,  // ↑ 平台 API。
                items: [],        // ↑ 历史列表。
                loading: false,   // ↑ 加载态。
                error: "",        // ↑ 错误。
                detail: null,     // ↑ 详情。
                detailLoading: false, // ↑ 详情加载态。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 读取。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 绑定。
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载列表。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板辅助。
            sideLabel: sideLabel,
            verdictClass: verdictClass,
            pct: pct,
            // ↓ 复用平台时间格式化。
            fmtDate() {
                // ↓ 透传参数。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载列表。
            async load() {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 加载态。
                this.loading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/sessions");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 显示弹窗骨架。
                this.detail = {
                    session: {
                        motion_title: item.motion_title,
                        side: item.side,
                        speech: null,
                        scorecard: {},
                        avg_score: item.avg_score,
                        turns: item.turns
                    }, turns: []
                };
                // ↓ 详情加载态。
                this.detailLoading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/sessions/" + item.id);
                    // ↓ 保存。
                    this.detail = data;
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                    // ↓ 关闭。
                    this.detail = null;
                } finally {
                    // ↓ 结束。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭弹窗。
            close() {
                // ↓ 清空。
                this.detail = null;
            },
            // ↓ 删除会话。
            async remove(item) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("dm.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) {
                    // ↓ 返回。
                    return;
                }
                // ↓ try 包裹。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/sessions/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册视图与文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入辩论室。
        home: "debate",
        // ↓ 视图列表。
        views: [
            {
                key: "debate",
                icon: "message",
                label: {en: "Debate room", zh: "辩论室"},
                roles: ["user", "admin"],
                component: DebateRoom
            },
            {
                key: "library",
                icon: "book",
                label: {en: "Argument library", zh: "论点库"},
                roles: ["user", "admin"],
                component: ArgumentLibrary
            },
            {
                key: "lab",
                icon: "activity",
                label: {en: "Strategy lab", zh: "策略实验室"},
                roles: ["user", "admin"],
                component: StrategyLab
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史会话"},
                roles: ["user", "admin"],
                component: HistoryView
            },
        ],
        // ↓ 双语文案。
        i18n: {
            en: {
                "dm.title": "AI Debate Partner",
                "dm.subtitle": "Build a case, anticipate the opponent's strongest attack, and drill your defense against an argument graph.",
                "dm.offline": "Offline argument engine",
                "dm.motion": "Motion",
                "dm.side": "Side",
                "dm.pro": "Proposition",
                "dm.con": "Opposition",
                "dm.build": "Build constructive case",
                "dm.plan": "Plan attacks",
                "dm.reset": "Reset",
                "dm.setupHint": "The case builder cites an offline corpus; the attack planner runs minimax + MCTS on the argument graph.",
                "dm.speech": "Constructive speech",
                "dm.speechEmptyTitle": "No case yet",
                "dm.speechEmptyText": "Choose a motion and side, then build a speech with claims, evidence and pre-emptive rebuttals.",
                "dm.evidence": "evidence",
                "dm.words": "words",
                "dm.copy": "Copy",
                "dm.copied": "Speech copied.",
                "dm.attackMap": "Attack map",
                "dm.attackEmptyTitle": "No attack plan yet",
                "dm.attackEmptyText": "Run the planner to see the opponent's strongest lines and your best response.",
                "dm.threat": "Threat",
                "dm.nodes": "nodes",
                "dm.pruned": "pruned",
                "dm.depth": "Depth",
                "dm.iterations": "iterations",
                "dm.bestResponse": "Your best response",
                "dm.lineHint": "Click a line to inspect the attack, evidence and fallacy warnings.",
                "dm.strategy": "MCTS strategy line",
                "dm.strategyEmpty": "No strategy line for this position.",
                "dm.spar": "Sparring",
                "dm.sparEmpty": "Start a session",
                "dm.startFirst": "Build a constructive case first; the sparring partner will attack it.",
                "dm.sparHint": "Answer the specific mechanism. Ctrl+Enter sends.",
                "dm.sparPlaceholder": "Type your rebuttal…",
                "dm.send": "Send",
                "dm.you": "You",
                "dm.ai": "Opponent",
                "dm.grade": "Grade",
                "dm.scorecard": "Scorecard",
                "dm.overall": "Overall",
                "dm.rounds": "Graded rounds",
                "dm.relevance": "Relevance",
                "dm.evidenceScore": "Evidence",
                "dm.clarity": "Clarity",
                "dm.clash": "Clash",
                "dm.fallacyRisk": "Fallacy risk",
                "dm.tips": "Improvement tips",
                "dm.fallacies": "Fallacy signals",
                "dm.noScoreTitle": "No scorecard yet",
                "dm.noScoreText": "Send a rebuttal in the sparring panel to receive dimension scores and tips.",
                "dm.verdictStrong": "Strong",
                "dm.verdictSolid": "Solid",
                "dm.verdictDeveloping": "Developing",
                "dm.verdictWeak": "Weak",
                "dm.verdictEmpty": "No data",
                "dm.library": "Argument library",
                "dm.librarySub": "Search 48 claims, filter by motion, side and argument type, and open the cited evidence.",
                "dm.search": "Search",
                "dm.searchPlaceholder": "Search claim, warrant, tag or source…",
                "dm.allMotions": "All motions",
                "dm.allSides": "All sides",
                "dm.allTypes": "All types",
                "dm.type": "Type",
                "dm.typeFact": "Fact",
                "dm.typeValue": "Value",
                "dm.typePolicy": "Policy",
                "dm.libraryHint": "Strength comes from the trained Ridge model; badges show type and side.",
                "dm.noResults": "No matching arguments",
                "dm.noResultsText": "Try a shorter keyword or clear the filters.",
                "dm.core": "Core",
                "dm.attacks": "Attacks",
                "dm.strength": "Strength",
                "dm.lab": "Strategy lab",
                "dm.labSub": "See how minimax with alpha-beta pruning and MCTS explore the argument graph.",
                "dm.minimax": "Minimax + α-β",
                "dm.minimaxExplain": "The opponent minimizes our score; we maximize it. Alpha-beta skips branches that cannot change the result.",
                "dm.minimaxFormula": "V(s) = max_a V(child) if our turn, min_a V(child) if opponent turn; prune when β ≤ α.",
                "dm.mcts": "Monte Carlo Tree Search",
                "dm.mctsExplain": "MCTS samples random playouts and balances exploration with exploitation using UCT.",
                "dm.mctsFormula": "UCT = Q/N + c × sqrt(ln(N_parent) / N), c = 1.414.",
                "dm.evalTitle": "Leaf evaluation",
                "dm.evalExplain": "Leaf value combines argument strength, evidence coverage, fallacy penalty, depth decay and initiative.",
                "dm.labHint": "Depth 4-5 is slower but explores more lines; 220 iterations is a good default.",
                "dm.labEmptyTitle": "Run a simulation",
                "dm.labEmptyText": "Pick a motion, side and search budget, then run the planner.",
                "dm.runPlan": "Run planner",
                "dm.alphaBeta": "α-β pruning",
                "dm.rootScore": "root score",
                "dm.mctsVisits": "MCTS visits",
                "dm.attackTree": "Attack tree",
                "dm.rootsAnalyzed": "roots",
                "dm.attackLines": "Strongest attack lines",
                "dm.attackFrom": "Attacking claim",
                "dm.modelWeights": "Model and game-evaluation weights",
                "dm.accuracy": "Logistic accuracy",
                "dm.f1": "Logistic F1",
                "dm.r2": "Ridge R²",
                "dm.features": "features",
                "dm.tfidf": "TF-IDF vocabulary",
                "dm.history": "History",
                "dm.historySub": "Every constructive case, defense drill and sparring session is stored locally.",
                "dm.mode": "Mode",
                "dm.turns": "Turns",
                "dm.avgScore": "Avg score",
                "dm.view": "View",
                "dm.noHistory": "No sessions yet",
                "dm.noHistoryText": "Build a case in the debate room; it will appear here.",
                "dm.messages": "Transcript",
                "dm.noSpeech": "No stored speech for this session.",
                "dm.deleteConfirm": "Delete this session and all its turns? This cannot be undone.",
                "dm.built": "Constructive case built.",
                "dm.planned": "Attack plan ready.",
                "dm.created": "Created",
                "dm.threatLevel": "Threat level",
                "dm.ourScore": "Our score",
            },
            zh: {
                "dm.title": "AI 辩论队队友",
                "dm.subtitle": "围绕论点知识图谱构建立论、预判对手最强攻击，并陪你还击演练。",
                "dm.offline": "离线论点引擎",
                "dm.motion": "辩题",
                "dm.side": "立场",
                "dm.pro": "正方",
                "dm.con": "反方",
                "dm.build": "构建立论稿",
                "dm.plan": "推演攻击",
                "dm.reset": "重置",
                "dm.setupHint": "立论稿从离线语料中引用证据；攻击推演在论点图上运行极小极大 + MCTS。",
                "dm.speech": "立论稿",
                "dm.speechEmptyTitle": "尚未构建立论",
                "dm.speechEmptyText": "选择辩题与立场，然后生成立论稿，包含主张、证据与预防性反驳。",
                "dm.evidence": "条证据",
                "dm.words": "词",
                "dm.copy": "复制",
                "dm.copied": "立论稿已复制。",
                "dm.attackMap": "攻击地图",
                "dm.attackEmptyTitle": "尚未推演",
                "dm.attackEmptyText": "运行推演，查看对手最强攻击线与你的最佳回应。",
                "dm.threat": "威胁",
                "dm.nodes": "节点",
                "dm.pruned": "剪枝",
                "dm.depth": "深度",
                "dm.iterations": "次迭代",
                "dm.bestResponse": "你的最佳回应",
                "dm.lineHint": "点击攻击线可查看论点、证据与谬误警告。",
                "dm.strategy": "MCTS 策略线",
                "dm.strategyEmpty": "当前局面没有可用策略线。",
                "dm.spar": "对练",
                "dm.sparEmpty": "开始一场对练",
                "dm.startFirst": "先构建立论稿，陪练会针对它发起攻击。",
                "dm.sparHint": "正面回应具体机制。Ctrl+Enter 发送。",
                "dm.sparPlaceholder": "输入你的反驳…",
                "dm.send": "发送",
                "dm.you": "你",
                "dm.ai": "对手",
                "dm.grade": "评分",
                "dm.scorecard": "评分卡",
                "dm.overall": "总分",
                "dm.rounds": "已评分轮次",
                "dm.relevance": "相关性",
                "dm.evidenceScore": "证据",
                "dm.clarity": "清晰度",
                "dm.clash": "交锋度",
                "dm.fallacyRisk": "谬误风险",
                "dm.tips": "提升建议",
                "dm.fallacies": "谬误信号",
                "dm.noScoreTitle": "尚无评分卡",
                "dm.noScoreText": "在对练面板发送一条反驳，即可获得维度评分与建议。",
                "dm.verdictStrong": "强",
                "dm.verdictSolid": "稳",
                "dm.verdictDeveloping": "待改进",
                "dm.verdictWeak": "弱",
                "dm.verdictEmpty": "暂无数据",
                "dm.library": "论点库",
                "dm.librarySub": "检索 48 条主张，按辩题、立场与类型筛选，并展开引用证据。",
                "dm.search": "检索",
                "dm.searchPlaceholder": "搜索主张、理由、标签或来源…",
                "dm.allMotions": "全部辩题",
                "dm.allSides": "全部立场",
                "dm.allTypes": "全部类型",
                "dm.type": "类型",
                "dm.typeFact": "事实",
                "dm.typeValue": "价值",
                "dm.typePolicy": "政策",
                "dm.libraryHint": "强度来自训练好的 Ridge 模型；徽标显示类型与立场。",
                "dm.noResults": "没有匹配的论点",
                "dm.noResultsText": "尝试更短的关键词，或清空筛选条件。",
                "dm.core": "核心",
                "dm.attacks": "攻击",
                "dm.strength": "强度",
                "dm.lab": "策略实验室",
                "dm.labSub": "观察极小极大 + α-β 剪枝与 MCTS 如何探索论点图。",
                "dm.minimax": "极小极大 + α-β",
                "dm.minimaxExplain": "对手最小化我方分数，我方最大化；α-β 剪枝跳过不影响结果的分支。",
                "dm.minimaxFormula": "我方回合取 max，对手回合取 min；当 β ≤ α 时剪枝。",
                "dm.mcts": "蒙特卡洛树搜索",
                "dm.mctsExplain": "MCTS 通过随机模拟采样，并用 UCT 平衡探索与利用。",
                "dm.mctsFormula": "UCT = Q/N + c × sqrt(ln(N_parent) / N)，c = 1.414。",
                "dm.evalTitle": "叶子评估",
                "dm.evalExplain": "叶子分数综合论点强度、证据覆盖、谬误惩罚、深度衰减与主动权。",
                "dm.labHint": "深度 4-5 更慢但覆盖更多线路；220 次迭代是较好的默认值。",
                "dm.labEmptyTitle": "运行一次推演",
                "dm.labEmptyText": "选择辩题、立场与搜索预算，然后运行规划器。",
                "dm.runPlan": "运行规划器",
                "dm.alphaBeta": "α-β 剪枝",
                "dm.rootScore": "根分数",
                "dm.mctsVisits": "MCTS 访问",
                "dm.attackTree": "攻击树",
                "dm.rootsAnalyzed": "个根论点",
                "dm.attackLines": "最强攻击线",
                "dm.attackFrom": "攻击对象",
                "dm.modelWeights": "模型与博弈评估权重",
                "dm.accuracy": "逻辑回归准确率",
                "dm.f1": "逻辑回归 F1",
                "dm.r2": "岭回归 R²",
                "dm.features": "特征",
                "dm.tfidf": "TF-IDF 词表",
                "dm.history": "历史会话",
                "dm.historySub": "每次立论、防守演练与对练都保存在本地。",
                "dm.mode": "模式",
                "dm.turns": "轮次",
                "dm.avgScore": "平均分",
                "dm.view": "查看",
                "dm.noHistory": "还没有会话",
                "dm.noHistoryText": "在辩论室构建立论后，会话会出现在这里。",
                "dm.messages": "对话记录",
                "dm.noSpeech": "该会话没有保存立论稿。",
                "dm.deleteConfirm": "删除该会话及其所有轮次？此操作不可撤销。",
                "dm.built": "立论稿已生成。",
                "dm.planned": "攻击推演完成。",
                "dm.created": "创建于",
                "dm.threatLevel": "威胁程度",
                "dm.ourScore": "我方分数",
            },
        },
    };
})();
