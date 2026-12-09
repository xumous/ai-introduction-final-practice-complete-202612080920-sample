/* ==========================================================================
   pages.js —— 智能投顾（Robo-Advisor Studio）的业务页面

   页面结构：
   - Advisor：多步风险问卷 → 风险画像、配置权重、有效前沿、蒙特卡洛扇形图、
     宏观摘要与完整理由；
   - Rebalance lab：拖动 6 类资产滑块，实时计算收益/波动/夏普，并可运行模拟；
   - History：历史建议列表、统计卡片、详情弹窗与删除；
   - Method/About：Markowitz、蒙特卡洛、逻辑回归、决策树的公式与模型指标。

   平台能力全部通过 window.AIP 访问；pages.js 在 shell.js 之前加载，
   因此文件顶层不能直接解构 AIP，只能在组件生命周期或事件回调中使用。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误、隐式全局变量变成可发现的异常。

    /* ------------------------------------------------------------------
       一、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 把 0..1 的小数格式化为百分比字符串，默认保留一位小数。
    function pct(value, digits) {
        // ↓ 转数字，空值当 0，避免 NaN 出现在界面。
        const num = Number(value || 0);
        // ↓ 小数位数：未传时用 1。
        const d = digits === undefined ? 1 : digits;
        // ↓ 乘 100 后保留小数并加百分号。
        return (num * 100).toFixed(d) + "%";
    }

    // ↓ 金额格式化：复用平台的千分位函数，四舍五入到整数。
    function money(value) {
        // ↓ 转数字。
        const num = Number(value || 0);
        // ↓ 调用平台格式化；运行时 AIP 已存在。
        return window.AIP.fmtNum(Math.round(num));
    }

    // ↓ 画像名称：从后端返回的画像列表里找对应语言。
    function profileLabel(profiles, id, locale) {
        // ↓ 在列表中查找。
        const found = (profiles || []).find(function (p) {
            return p.id === id;
        });
        // ↓ 找到则按语言返回，找不到回退 id。
        return found ? (found.label[locale] || found.label.en || id) : id;
    }

    // ↓ 情绪对应的徽标样式。
    function toneClass(tone) {
        // ↓ 正面用成功色。
        if (tone === "constructive") return "badge-success";
        // ↓ 负面用警告色。
        if (tone === "cautious") return "badge-danger";
        // ↓ 其余中性。
        return "badge-info";
    }

    // ↓ 销毁图表实例，避免内存泄漏与重复初始化。
    function disposeChart(chart) {
        // ↓ 有实例才销毁。
        if (chart) chart.dispose();
    }

    /* ------------------------------------------------------------------
       二、Advisor：多步问卷 + 结果
       ------------------------------------------------------------------ */
    const AdvisorView = {
        // ↓ 组件名，便于 Vue 调试工具识别。
        name: "WealthAdvisorView",
        // ↓ 模板：左问卷、右结果，所有状态都有对应分支。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('wa.title') }}</h1>
            <p class="page-sub">{{ t('wa.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('wa.reset') }}</button>
          </div>
        </div>

        <!-- ↓ 免责声明横幅：每个页面都必须出现。 -->
        <div class="card" style="border-color:var(--warning);background:var(--surface-2);margin-bottom:16px;">
          <div class="card-body" style="padding:10px 14px;display:flex;gap:10px;align-items:flex-start;">
            <Icon name="alert" :size="16" style="color:var(--warning);flex:none;margin-top:1px;" />
            <div class="small" style="margin:0;">{{ t('wa.simOnly') }} <span class="faint">{{ t('wa.disclaimer') }}</span></div>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：问卷与参数。 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('wa.questionnaire') }}</div>
                <span class="badge badge-accent" v-if="questions.length">{{ stepLabel }}</span>
              </div>
              <div class="card-body">
                <div v-if="loadingMeta" class="muted small">{{ t('common.loading') }}</div>
                <div v-else-if="metaError" class="empty" style="padding:28px 16px;">
                  <div class="empty-icon"><Icon name="alert" :size="22" /></div>
                  <div class="empty-title">{{ t('wa.loadError') }}</div>
                  <div class="empty-text">{{ metaError }}</div>
                  <button class="btn btn-sm btn-primary" @click="loadMeta">{{ t('wa.retry') }}</button>
                </div>
                <template v-else>
                  <!-- ↓ 进度条：显示当前步骤占全部步骤的比例。 -->
                  <div class="bar" style="margin-bottom:14px;"><div class="bar-fill" :style="{ width: progress + '%', background: 'var(--accent)' }"></div></div>

                  <!-- ↓ 问题步骤：逐题展示选项卡片。 -->
                  <template v-if="!onSettings">
                    <div class="stat-label">{{ t('wa.question') }} {{ step + 1 }} {{ t('wa.of') }} {{ questions.length }}</div>
                    <h2 class="card-title" style="font-size:17px;margin:6px 0 4px;">{{ currentQuestion.title[locale] }}</h2>
                    <p class="hint" style="margin:0 0 14px;">{{ currentQuestion.help[locale] }}</p>
                    <div class="grid grid-2" style="gap:8px;">
                      <button
                        v-for="(opt, oi) in currentQuestion.options"
                        :key="oi"
                        type="button"
                        :style="choiceStyle(opt)"
                        @click="choose(opt)"
                      >
                        <div class="strong small" style="text-align:left;">{{ opt.label[locale] }}</div>
                        <div class="faint" style="font-size:11px;text-align:left;margin-top:2px;">{{ opt.hint[locale] }}</div>
                      </button>
                    </div>
                    <div class="row between mt-16">
                      <button class="btn btn-ghost" :disabled="step === 0" @click="back"><Icon name="refresh" :size="14" /> {{ t('wa.back') }}</button>
                      <button class="btn btn-primary" :disabled="!currentAnswer" @click="next">{{ t('wa.next') }} <Icon name="send" :size="14" /></button>
                    </div>
                  </template>

                  <!-- ↓ 参数步骤：期限、金额与答案摘要。 -->
                  <template v-else>
                    <div class="stat-label">{{ t('wa.settings') }}</div>
                    <h2 class="card-title" style="font-size:17px;margin:6px 0 12px;">{{ t('wa.settingsTitle') }}</h2>
                    <div class="field">
                      <label class="label">{{ t('wa.horizon') }}: <span class="mono">{{ horizon }} {{ t('wa.years') }}</span></label>
                      <input type="range" min="1" max="30" step="1" v-model.number="horizon" style="width:100%;accent-color:var(--accent);" />
                      <div class="hint">{{ t('wa.horizonHint') }}</div>
                    </div>
                    <div class="field">
                      <label class="label">{{ t('wa.amount') }}</label>
                      <input class="input" type="number" min="10000" max="100000000" step="10000" v-model.number="amount" />
                      <div class="hint">{{ t('wa.amountHint') }}</div>
                    </div>
                    <div class="divider"></div>
                    <div class="stat-label" style="margin-bottom:6px;">{{ t('wa.summary') }}</div>
                    <div class="stack" style="gap:4px;">
                      <div v-for="row in answerSummary" :key="row.id" class="row between" style="gap:10px;">
                        <span class="faint small">{{ row.name }}</span>
                        <span class="small" style="text-align:right;">{{ row.value }}</span>
                      </div>
                    </div>
                    <div class="row between mt-16">
                      <button class="btn btn-ghost" @click="back"><Icon name="refresh" :size="14" /> {{ t('wa.back') }}</button>
                      <button class="btn btn-primary" :disabled="generating || !allAnswered" @click="generate">
                        <span v-if="generating" class="btn-spinner"></span>
                        <Icon v-else name="spark" :size="15" />
                        <span>{{ generating ? t('wa.generating') : t('wa.generate') }}</span>
                      </button>
                    </div>
                  </template>
                </template>
              </div>
            </section>

            <!-- ↓ 方法提示卡：告诉用户后台做了什么。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.7;">
                  <li>{{ t('wa.step1') }}</li>
                  <li>{{ t('wa.step2') }}</li>
                  <li>{{ t('wa.step3') }}</li>
                  <li>{{ t('wa.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果或空状态。 -->
          <div class="stack" ref="resultTop">
            <div v-if="showEmpty" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="chart" :size="26" /></div>
                <div class="empty-title">{{ t('wa.emptyTitle') }}</div>
                <div class="empty-text">{{ t('wa.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">Logistic regression</span>
                  <span class="badge">CART tree</span>
                  <span class="badge">Markowitz</span>
                  <span class="badge">Monte Carlo</span>
                </div>
              </div>
            </div>

            <div v-if="generating" class="card">
              <div class="card-body" style="padding:52px 24px;text-align:center;">
                <div class="boot-spinner" style="margin:0 auto 14px;"></div>
                <div class="muted small">{{ t('wa.generatingHint') }}</div>
              </div>
            </div>

            <template v-if="result">
              <!-- ↓ 画像卡：结论、置信度、概率与驱动因素。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('wa.profile') }}</div>
                  <span class="badge badge-accent">{{ t('wa.confidence') }} {{ pct(result.profile.confidence) }}</span>
                </div>
                <div class="card-body">
                  <div class="row between" style="align-items:flex-start;">
                    <div>
                      <div class="row" style="gap:8px;">
                        <span class="badge" style="font-size:13px;padding:5px 10px;background:var(--accent);color:#fff;">{{ result.profile.label[locale] }}</span>
                        <span class="mono small faint">{{ t('wa.riskScore') }} {{ result.profile.score.toFixed(2) }}</span>
                      </div>
                      <p class="small muted mt-8" style="margin-bottom:0;max-width:520px;">{{ result.profile.description[locale] }}</p>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('wa.votes') }}</div>
                      <div class="small mono">{{ t('wa.lr') }}: {{ voteLabel(result.profile.votes.logreg) }}</div>
                      <div class="small mono">{{ t('wa.tree') }}: {{ voteLabel(result.profile.votes.tree) }}</div>
                      <span class="badge" :class="result.profile.agreement ? 'badge-success' : 'badge-warning'" style="margin-top:4px;">
                        {{ result.profile.agreement ? t('wa.agree') : t('wa.disagree') }}
                      </span>
                    </div>
                  </div>

                  <!-- ↓ 四个画像的概率条。 -->
                  <div class="mt-16 stack" style="gap:6px;">
                    <div v-for="row in probabilityRows" :key="row.id">
                      <div class="row between" style="margin-bottom:2px;">
                        <span class="small" :class="row.id === result.profile.id ? 'strong' : 'muted'">{{ row.label }}</span>
                        <span class="mono small faint">{{ pct(row.value) }}</span>
                      </div>
                      <div class="bar"><div class="bar-fill" :style="{ width: (row.value * 100).toFixed(1) + '%', background: row.id === result.profile.id ? 'var(--accent)' : 'var(--faint-2)' }"></div></div>
                    </div>
                  </div>

                  <!-- ↓ 主要驱动因素。 -->
                  <div class="mt-16">
                    <div class="stat-label" style="margin-bottom:6px;">{{ t('wa.drivers') }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:6px;">
                      <span v-for="d in result.rationale.drivers" :key="d.feature" class="badge" style="background:var(--surface-2);">
                        {{ d.label[locale] }} · {{ pct(d.contribution, 2) }}
                      </span>
                    </div>
                  </div>

                  <!-- ↓ 决策树判断路径。 -->
                  <div class="mt-16">
                    <div class="stat-label" style="margin-bottom:6px;">{{ t('wa.treePath') }}</div>
                    <div v-if="!result.profile.tree_path.length" class="muted small">{{ t('wa.pathFallback') }}</div>
                    <div v-else class="stack" style="gap:4px;">
                      <div v-for="(s, si) in result.profile.tree_path" :key="si" class="row" style="align-items:flex-start;gap:8px;">
                        <span class="badge" style="font-family:var(--font-mono);">{{ si + 1 }}</span>
                        <span class="small muted">
                          <span class="mono strong">{{ s.label[locale] }}</span> = {{ s.value }}
                          <span class="faint"> {{ s.direction === 'left' ? '≤' : '>' }} {{ s.threshold }}</span>
                          <span class="faint"> (n={{ s.samples }})</span>
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 配置结果：环形图 + 资产表。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('wa.allocation') }}</div>
                  <span class="badge">{{ t('wa.expectedReturn') }} {{ pct(result.metrics.expected_return) }}</span>
                </div>
                <div class="card-body">
                  <div ref="donut" class="chart"></div>
                  <div class="stack mt-8" style="gap:6px;">
                    <div v-for="a in result.allocation" :key="a.id" class="row between" style="gap:10px;">
                      <div class="row" style="gap:8px;">
                        <span :style="{ width: '9px', height: '9px', borderRadius: '50%', background: a.color, display: 'inline-block' }"></span>
                        <span class="small">{{ a.name[locale] }}</span>
                      </div>
                      <div class="row" style="gap:12px;">
                        <span class="faint small mono">{{ t('wa.expRet') }} {{ pct(a.expected_return) }}</span>
                        <span class="mono small strong" style="min-width:52px;text-align:right;">{{ pct(a.weight) }}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 指标卡：收益、波动、夏普与终值区间。 -->
              <div class="grid grid-2">
                <div class="card stat-card">
                  <div class="stat-label">{{ t('wa.expectedReturn') }}</div>
                  <div class="stat-value">{{ pct(result.metrics.expected_return) }}</div>
                  <div class="stat-foot">{{ t('wa.annualized') }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('wa.volatility') }}</div>
                  <div class="stat-value">{{ pct(result.metrics.volatility) }}</div>
                  <div class="stat-foot">{{ t('wa.sharpe') }} {{ result.metrics.sharpe.toFixed(2) }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('wa.medianTerminal') }}</div>
                  <div class="stat-value" style="font-size:20px;">{{ money(result.monte_carlo.terminal.p50) }}</div>
                  <div class="stat-foot">{{ result.metrics.horizon_years }} {{ t('wa.years') }} · {{ t('wa.initial') }} {{ money(result.metrics.initial_amount) }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('wa.range') }}</div>
                  <div class="stat-value" style="font-size:17px;">{{ money(result.monte_carlo.terminal.p5) }} – {{ money(result.monte_carlo.terminal.p95) }}</div>
                  <div class="stat-foot">{{ t('wa.probLoss') }} {{ pct(result.monte_carlo.prob_loss) }}</div>
                </div>
              </div>

              <!-- ↓ 有效前沿散点。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('wa.frontier') }}</div>
                  <span class="badge">{{ t('wa.current') }} {{ pct(result.frontier.current.expected_return) }} / {{ pct(result.frontier.current.volatility) }}</span>
                </div>
                <div class="card-body">
                  <div ref="frontier" class="chart"></div>
                  <div class="hint">{{ t('wa.frontierHint') }}</div>
                </div>
              </section>

              <!-- ↓ 蒙特卡洛扇形图。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('wa.fan') }}</div>
                  <span class="badge badge-accent">{{ result.monte_carlo.n_paths }} {{ t('wa.paths') }}</span>
                </div>
                <div class="card-body">
                  <div ref="fan" class="chart"></div>
                  <div class="grid grid-3 mt-8">
                    <div class="kv"><span class="faint">{{ t('wa.p5') }}</span><span class="mono">{{ money(result.monte_carlo.terminal.p5) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.p50') }}</span><span class="mono">{{ money(result.monte_carlo.terminal.p50) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.p95') }}</span><span class="mono">{{ money(result.monte_carlo.terminal.p95) }}</span></div>
                  </div>
                  <div class="hint">{{ t('wa.fanHint') }}</div>
                </div>
              </section>

              <!-- ↓ 宏观摘要。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('wa.macro') }}</div>
                  <span class="badge" :class="toneClass(result.macro.tone)">{{ t('wa.tone') }}: {{ result.macro.tone }}</span>
                </div>
                <div class="card-body">
                  <p class="small muted" style="margin-top:0;">{{ result.macro['summary_' + locale] }}</p>
                  <div class="stack" style="gap:8px;">
                    <div v-for="item in result.macro.items" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="row between" style="align-items:flex-start;gap:10px;">
                          <div class="small strong">{{ item.title[locale] }}</div>
                          <span class="badge" :class="toneClass(item.tone)">{{ item.tone }}</span>
                        </div>
                        <div class="small muted" style="margin-top:4px;">{{ item.summary[locale] }}</div>
                        <div class="faint" style="font-size:10.5px;margin-top:4px;">{{ item.date }} · {{ item.source }}</div>
                      </div>
                    </div>
                  </div>
                  <div class="hint" style="margin-top:8px;">{{ result.macro.note }}</div>
                </div>
              </section>

              <!-- ↓ 文字理由与检索证据。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('wa.rationale') }}</div>
                  <span class="badge">{{ t('wa.evidence') }}</span>
                </div>
                <div class="card-body">
                  <p class="small" style="margin-top:0;line-height:1.7;">{{ result.rationale[locale] }}</p>
                  <div class="mono faint" style="font-size:10.5px;margin-bottom:8px;">{{ result.rationale.formula }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="(ev, ei) in result.rationale.evidence" :key="ei" class="small muted" style="border-left:2px solid var(--accent);padding-left:8px;">
                      {{ ev.text }}
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 结果页脚：推荐下一步操作与免责声明。 -->
              <section class="card" style="border-color:var(--warning);">
                <div class="card-body" style="display:flex;gap:10px;align-items:flex-start;">
                  <Icon name="shield" :size="18" style="color:var(--warning);flex:none;margin-top:1px;" />
                  <div class="small">{{ t('wa.notAdvice') }}</div>
                </div>
              </section>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件状态。
        data() {
            return {
                // ↓ 平台对象引用，模板与事件里使用。
                AIP: window.AIP,
                // ↓ 问卷、资产、画像等元数据。
                meta: null,
                // ↓ 元数据加载状态。
                loadingMeta: false,
                // ↓ 元数据错误文本。
                metaError: "",
                // ↓ 当前步骤：0..5 是问题，6 是参数。
                step: 0,
                // ↓ 已选答案：question_id -> 0..1。
                answers: {},
                // ↓ 投资期限（年）。
                horizon: 10,
                // ↓ 初始金额（元）。
                amount: 100000,
                // ↓ 生成中状态。
                generating: false,
                // ↓ 生成结果。
                result: null,
                // ↓ 三个图表实例。
                charts: {donut: null, frontier: null, fan: null},
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 是否展示空状态：用计算属性避免在模板属性中写 &&，保持模板可移植。
            showEmpty() {
                // ↓ 没有结果且不在生成中。
                return !this.result && !this.generating;
            },
            // ↓ 当前界面语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 题目列表，并做中英文字段适配。
            questions() {
                // ↓ 没有元数据时返回空数组。
                if (!this.meta) return [];
                // ↓ 逐题把 title_en/title_zh 等字段整理成 title/help/options。
                return (this.meta.questions || []).map(function (q) {
                    // ↓ 选项同样整理。
                    const options = (q.options || []).map(function (o) {
                        // ↓ 返回统一结构。
                        return {
                            value: o.value,
                            label: {en: o.label_en, zh: o.label_zh},
                            hint: {en: o.hint_en, zh: o.hint_zh},
                        };
                    });
                    // ↓ 返回题目。
                    return {
                        id: q.id,
                        title: {en: q.title_en, zh: q.title_zh},
                        help: {en: q.help_en, zh: q.help_zh},
                        name: {en: q.name_en || q.title_en, zh: q.name_zh || q.title_zh},
                        options: options,
                    };
                });
            },
            // ↓ 是否处于参数步骤。
            onSettings() {
                return this.step >= this.questions.length;
            },
            // ↓ 当前题目；参数步骤时返回最后一题作为占位。
            currentQuestion() {
                // ↓ 下标裁剪，避免越界。
                const index = Math.min(this.step, Math.max(0, this.questions.length - 1));
                // ↓ 返回题目或空对象。
                return this.questions[index] || {title: {en: "", zh: ""}, help: {en: "", zh: ""}, options: []};
            },
            // ↓ 当前题是否已作答。
            currentAnswer() {
                // ↓ 参数步骤不需要题目答案。
                if (this.onSettings) return true;
                // ↓ 取当前题目。
                const q = this.currentQuestion;
                // ↓ 判断答案是否为数字。
                return q.id && typeof this.answers[q.id] === "number";
            },
            // ↓ 是否六题全部作答。
            allAnswered() {
                // ↓ 逐题检查。
                return this.questions.length > 0 && this.questions.every(function (q) {
                    // ↓ 数字即视为已答。
                    return typeof this.answers[q.id] === "number";
                }, this);
            },
            // ↓ 进度百分比。
            progress() {
                // ↓ 分母：问题数 + 1 个参数步骤。
                const total = this.questions.length + 1 || 1;
                // ↓ 当前步骤 + 1 表示已完成数量。
                return Math.min(100, Math.round(((this.step + 1) / total) * 100));
            },
            // ↓ 步骤文案。
            stepLabel() {
                // ↓ 参数步骤。
                if (this.onSettings) return this.t("wa.stepSettings");
                // ↓ 问题步骤。
                return this.t("wa.step") + " " + (this.step + 1) + " / " + this.questions.length;
            },
            // ↓ 答案摘要：题目名称与所选标签。
            answerSummary() {
                // ↓ 逐题构造。
                return this.questions.map(function (q) {
                    // ↓ 当前答案。
                    const value = this.answers[q.id];
                    // ↓ 找到对应选项。
                    const opt = q.options.find(function (o) {
                        return o.value === value;
                    });
                    // ↓ 返回一行。
                    return {
                        id: q.id,
                        name: q.name[this.locale],
                        value: opt ? opt.label[this.locale] : this.t("wa.noAnswer"),
                    };
                }, this);
            },
            // ↓ 画像概率行。
            probabilityRows() {
                // ↓ 没有结果返回空。
                if (!this.result) return [];
                // ↓ 逐画像。
                return (this.meta ? this.meta.profiles : []).map(function (p) {
                    // ↓ 返回一行。
                    return {
                        id: p.id,
                        label: p.label[this.locale],
                        value: Number((this.result.profile.probabilities || {})[p.id] || 0),
                    };
                }, this);
            },
        },
        // ↓ 挂载时加载元数据。
        mounted() {
            // ↓ 请求问卷。
            this.loadMeta();
        },
        // ↓ 卸载时销毁图表。
        beforeUnmount() {
            // ↓ 逐个销毁。
            disposeChart(this.charts.donut);
            disposeChart(this.charts.frontier);
            disposeChart(this.charts.fan);
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露格式化函数给模板。
            pct: pct,
            money: money,
            toneClass: toneClass,
            // ↓ 加载问卷与默认值。
            async loadMeta() {
                // ↓ 防重复。
                if (this.loadingMeta) return;
                // ↓ 进入加载。
                this.loadingMeta = true;
                // ↓ 清空错误。
                this.metaError = "";
                // ↓ 请求。
                try {
                    // ↓ 获取元数据。
                    const data = await window.AIP.api.get("/api/domain/advisor/questionnaire");
                    // ↓ 保存。
                    this.meta = data;
                    // ↓ 默认期限。
                    this.horizon = data.defaults.horizon_years || 10;
                    // ↓ 默认金额。
                    this.amount = data.defaults.initial_amount || 100000;
                } catch (err) {
                    // ↓ 记录错误。
                    this.metaError = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loadingMeta = false;
                }
            },
            // ↓ 选项按钮的动态样式。
            choiceStyle(opt) {
                // ↓ 当前题目 id。
                const q = this.currentQuestion;
                // ↓ 是否选中。
                const selected = q.id && this.answers[q.id] === opt.value;
                // ↓ 返回样式对象。
                return {
                    textAlign: "left",
                    padding: "12px 12px",
                    borderRadius: "10px",
                    border: "1px solid " + (selected ? "var(--accent)" : "var(--border)"),
                    background: selected ? "var(--surface-2)" : "var(--surface)",
                    cursor: "pointer",
                    boxShadow: selected ? "0 0 0 2px var(--accent-soft, rgba(21,128,61,0.14))" : "none",
                };
            },
            // ↓ 选择选项。
            choose(opt) {
                // ↓ 当前题目。
                const q = this.currentQuestion;
                // ↓ 未取到题目则忽略。
                if (!q || !q.id) return;
                // ↓ 写入答案；Vue 3 对对象新增属性是响应式的。
                this.answers[q.id] = opt.value;
            },
            // ↓ 下一步。
            next() {
                // ↓ 未作答不允许前进。
                if (!this.currentAnswer) return;
                // ↓ 最多到参数步骤。
                if (this.step < this.questions.length) this.step += 1;
            },
            // ↓ 上一步。
            back() {
                // ↓ 不能小于 0。
                if (this.step > 0) this.step -= 1;
            },
            // ↓ 重置问卷与结果。
            reset() {
                // ↓ 回到第一题。
                this.step = 0;
                // ↓ 清空答案。
                this.answers = {};
                // ↓ 清空结果。
                this.result = null;
                // ↓ 销毁图表。
                disposeChart(this.charts.donut);
                disposeChart(this.charts.frontier);
                disposeChart(this.charts.fan);
                // ↓ 实例置空。
                this.charts = {donut: null, frontier: null, fan: null};
                // ↓ 移除上次结果缓存。
                try {
                    localStorage.removeItem("wa_last_advice");
                } catch (e) { /* 忽略隐私模式异常 */
                }
                // ↓ 提示。
                window.AIP.toast(this.t("wa.resetDone"), "info");
            },
            // ↓ 生成建议。
            async generate() {
                // ↓ 校验。
                if (!this.allAnswered || this.generating) return;
                // ↓ 防重复。
                this.generating = true;
                // ↓ 清空旧结果，避免图表引用失效。
                this.result = null;
                // ↓ 请求。
                try {
                    // ↓ 提交问卷。
                    const data = await window.AIP.api.post("/api/domain/advisor/advise", {
                        answers: this.answers,
                        horizon_years: this.horizon,
                        initial_amount: this.amount,
                        locale: this.locale,
                    });
                    // ↓ 保存结果。
                    this.result = data;
                    // ↓ 缓存最近一次建议，供再平衡实验室使用。
                    try {
                        localStorage.setItem("wa_last_advice", JSON.stringify(data));
                    } catch (e) { /* 忽略 */
                    }
                    // ↓ 等 DOM 更新后渲染图表。
                    this.$nextTick(this.renderAll);
                    // ↓ 滚动到结果顶部。
                    this.$nextTick(this.scrollToResult);
                    // ↓ 提示。
                    window.AIP.toast(this.t("wa.saved"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.generating = false;
                }
            },
            // ↓ 滚动到结果区。
            scrollToResult() {
                // ↓ 取容器。
                const el = this.$refs.resultTop;
                // ↓ 存在才滚动。
                if (el && el.scrollIntoView) el.scrollIntoView({behavior: "smooth", block: "start"});
            },
            // ↓ 把画像 id 转成标签。
            voteLabel(id) {
                // ↓ 空值提示。
                if (!id) return "—";
                // ↓ 查画像列表。
                return profileLabel(this.meta ? this.meta.profiles : [], id, this.locale);
            },
            // ↓ 渲染全部图表。
            renderAll() {
                // ↓ 环形图。
                this.renderDonut();
                // ↓ 有效前沿。
                this.renderFrontier();
                // ↓ 扇形图。
                this.renderFan();
            },
            // ↓ 环形配置图。
            renderDonut() {
                // ↓ 缺数据或容器则跳过。
                if (!this.result || !this.$refs.donut) return;
                // ↓ 资产列表。
                const items = this.result.allocation || [];
                // ↓ 转换成分片数据；value 使用百分数便于提示。
                const rows = items.map(function (a) {
                    // ↓ 返回分片。
                    return {
                        name: a.name[this.locale] || a.name.en,
                        value: Math.round(a.weight * 1000) / 10,
                        itemStyle: {color: a.color},
                    };
                }, this);
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {
                        trigger: "item", formatter: function (p) {
                            return p.name + ": " + p.value + "%";
                        }
                    },
                    title: {
                        text: this.result.profile.label[this.locale],
                        subtext: this.t("wa.confidence") + " " + pct(this.result.profile.confidence),
                        left: "center",
                        top: "43%",
                        textStyle: {fontSize: 13, fontWeight: 600, color: "#475569"},
                        subtextStyle: {fontSize: 10, color: "#94a3b8"},
                    },
                    series: [{
                        type: "pie",
                        radius: ["52%", "74%"],
                        center: ["50%", "50%"],
                        avoidLabelOverlap: true,
                        itemStyle: {borderColor: "transparent", borderWidth: 2},
                        label: {show: false},
                        emphasis: {scale: true, scaleSize: 4},
                        data: rows,
                    }],
                };
                // ↓ 销毁旧实例。
                disposeChart(this.charts.donut);
                // ↓ 创建新实例。
                this.charts.donut = window.AIP.chart(this.$refs.donut, option);
            },
            // ↓ 有效前沿散点图。
            renderFrontier() {
                // ↓ 缺数据或容器则跳过。
                if (!this.result || !this.$refs.frontier) return;
                // ↓ 前沿点。
                const pts = this.result.frontier.points || [];
                // ↓ 散点数据：x=波动率%，y=收益%。
                const scatter = pts.map(function (p) {
                    return [Number((p.volatility * 100).toFixed(2)), Number((p.expected_return * 100).toFixed(2))];
                });
                // ↓ 当前组合。
                const current = [Number((this.result.frontier.current.volatility * 100).toFixed(2)), Number((this.result.frontier.current.expected_return * 100).toFixed(2))];
                // ↓ 战略配置点。
                const glide = [Number((this.result.frontier.glidepath.volatility * 100).toFixed(2)), Number((this.result.frontier.glidepath.expected_return * 100).toFixed(2))];
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 46, right: 18, top: 24, bottom: 42},
                    tooltip: {
                        trigger: "item",
                        formatter: function (p) {
                            // ↓ 数值为 [波动, 收益]。
                            const v = p.value || [0, 0];
                            return p.seriesName + "<br/>" + "Vol " + v[0] + "% · Ret " + v[1] + "%";
                        },
                    },
                    xAxis: {
                        type: "value",
                        name: this.t("wa.frontierX"),
                        nameLocation: "middle",
                        nameGap: 24,
                        axisLabel: {formatter: "{value}%", fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                    },
                    yAxis: {
                        type: "value",
                        name: this.t("wa.frontierY"),
                        axisLabel: {formatter: "{value}%", fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                    },
                    series: [
                        {
                            name: this.t("wa.frontier"),
                            type: "line",
                            data: scatter,
                            smooth: true,
                            showSymbol: false,
                            lineStyle: {width: 2, color: window.AIP.accent(), opacity: 0.5},
                        },
                        {
                            name: this.t("wa.frontier"),
                            type: "scatter",
                            data: scatter,
                            symbolSize: 7,
                            itemStyle: {color: "#94a3b8"},
                        },
                        {
                            name: this.t("wa.current"),
                            type: "scatter",
                            data: [current],
                            symbolSize: 18,
                            itemStyle: {color: window.AIP.accent()},
                            label: {
                                show: true,
                                formatter: this.t("wa.current"),
                                position: "top",
                                fontSize: 10,
                                color: window.AIP.accent()
                            },
                        },
                        {
                            name: this.t("wa.glidepath"),
                            type: "scatter",
                            data: [glide],
                            symbolSize: 12,
                            symbol: "diamond",
                            itemStyle: {color: "#B45309"},
                            label: {
                                show: true,
                                formatter: this.t("wa.glidepath"),
                                position: "bottom",
                                fontSize: 10,
                                color: "#B45309"
                            },
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                disposeChart(this.charts.frontier);
                // ↓ 创建新实例。
                this.charts.frontier = window.AIP.chart(this.$refs.frontier, option);
            },
            // ↓ 蒙特卡洛扇形图。
            renderFan() {
                // ↓ 缺数据或容器则跳过。
                if (!this.result || !this.$refs.fan) return;
                // ↓ 模拟结果。
                const mc = this.result.monte_carlo;
                // ↓ 年份轴转为字符串，避免类目轴自动合并。
                const years = (mc.years || []).map(function (y) {
                    return String(y);
                });
                // ↓ 5% 与 95% 之间的带宽。
                const band = (mc.p95 || []).map(function (v, i) {
                    return Number((v - mc.p5[i]).toFixed(2));
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 64, right: 18, top: 28, bottom: 38},
                    tooltip: {
                        trigger: "axis",
                        formatter: function (params) {
                            // ↓ 年份。
                            const idx = Number(params[0].axisValue);
                            // ↓ 从原始数据读取分位值，避免受堆叠差值影响。
                            return "Year " + idx + "<br/>" +
                                "P5: " + money(mc.p5[idx]) + "<br/>" +
                                "P25: " + money(mc.p25[idx]) + "<br/>" +
                                "P50: " + money(mc.p50[idx]) + "<br/>" +
                                "P75: " + money(mc.p75[idx]) + "<br/>" +
                                "P95: " + money(mc.p95[idx]);
                        },
                    },
                    xAxis: {
                        type: "category",
                        data: years,
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        axisLine: {lineStyle: {color: "#e2e8f0"}},
                        name: this.t("wa.years"),
                        nameLocation: "middle",
                        nameGap: 24,
                    },
                    yAxis: {
                        type: "value",
                        axisLabel: {
                            fontSize: 10, color: "#94a3b8", formatter: function (v) {
                                return money(v);
                            }
                        },
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                    },
                    series: [
                        {
                            name: "p5",
                            type: "line",
                            data: mc.p5,
                            stack: "band",
                            symbol: "none",
                            lineStyle: {opacity: 0},
                            areaStyle: {opacity: 0},
                            silent: true,
                        },
                        {
                            name: "band",
                            type: "line",
                            data: band,
                            stack: "band",
                            symbol: "none",
                            lineStyle: {opacity: 0},
                            areaStyle: {color: window.AIP.accent(), opacity: 0.12},
                            silent: true,
                        },
                        {
                            name: "p5",
                            type: "line",
                            data: mc.p5,
                            symbol: "none",
                            lineStyle: {width: 1, type: "dashed", color: "#94a3b8"},
                        },
                        {
                            name: "p25",
                            type: "line",
                            data: mc.p25,
                            symbol: "none",
                            lineStyle: {width: 1, color: "#64748b", opacity: 0.55},
                        },
                        {
                            name: "p50",
                            type: "line",
                            data: mc.p50,
                            symbol: "none",
                            lineStyle: {width: 2.4, color: window.AIP.accent()},
                        },
                        {
                            name: "p75",
                            type: "line",
                            data: mc.p75,
                            symbol: "none",
                            lineStyle: {width: 1, color: "#64748b", opacity: 0.55},
                        },
                        {
                            name: "p95",
                            type: "line",
                            data: mc.p95,
                            symbol: "none",
                            lineStyle: {width: 1, type: "dashed", color: "#94a3b8"},
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                disposeChart(this.charts.fan);
                // ↓ 创建新实例。
                this.charts.fan = window.AIP.chart(this.$refs.fan, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、Rebalance lab：滑块 + 实时指标 + 模拟
       ------------------------------------------------------------------ */
    const RebalanceView = {
        // ↓ 组件名。
        name: "WealthRebalanceView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('wa.rbTitle') }}</h1>
            <p class="page-sub">{{ t('wa.rbSubtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 免责声明。 -->
        <div class="card" style="border-color:var(--warning);background:var(--surface-2);margin-bottom:16px;">
          <div class="card-body" style="padding:10px 14px;display:flex;gap:10px;align-items:flex-start;">
            <Icon name="alert" :size="16" style="color:var(--warning);flex:none;margin-top:1px;" />
            <div class="small">{{ t('wa.simOnly') }} {{ t('wa.disclaimer') }}</div>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：滑块。 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('wa.rbSliders') }}</div>
                <span class="badge" :class="Math.abs(totalWeight - 100) < 0.01 ? 'badge-success' : 'badge-warning'">
                  {{ t('wa.rbSum') }} {{ totalWeight.toFixed(1) }}%
                </span>
              </div>
              <div class="card-body">
                <div v-if="loading" class="muted small">{{ t('common.loading') }}</div>
                <template v-else>
                  <div v-for="(a, i) in assets" :key="a.id" class="field" style="margin-bottom:14px;">
                    <div class="row between" style="margin-bottom:4px;">
                      <div class="row" style="gap:8px;">
                        <span :style="{ width: '9px', height: '9px', borderRadius: '50%', background: a.color, display: 'inline-block' }"></span>
                        <span class="small">{{ a.name[locale] }}</span>
                        <span class="faint" style="font-size:10px;">{{ a.min_weight * 100 }}–{{ a.max_weight * 100 }}%</span>
                      </div>
                      <span class="mono small strong">{{ Number(weights[a.id] || 0).toFixed(1) }}%</span>
                    </div>
                    <input
                      type="range"
                      :min="a.min_weight * 100"
                      :max="a.max_weight * 100"
                      step="1"
                      v-model.number="weights[a.id]"
                      style="width:100%;accent-color:var(--accent);"
                    />
                  </div>
                  <div class="row" style="gap:8px;flex-wrap:wrap;">
                    <button class="btn btn-sm btn-ghost" @click="normalize">{{ t('wa.rbNormalize') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="resetAdvice">{{ t('wa.rbResetAdvice') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="equalWeight">{{ t('wa.rbEqual') }}</button>
                  </div>
                  <div class="hint mt-8">{{ t('wa.rbHint') }}</div>
                </template>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.settings') }}</div></div>
              <div class="card-body">
                <div class="field">
                  <label class="label">{{ t('wa.horizon') }}: <span class="mono">{{ horizon }} {{ t('wa.years') }}</span></label>
                  <input type="range" min="1" max="30" step="1" v-model.number="horizon" style="width:100%;accent-color:var(--accent);" />
                </div>
                <div class="field" style="margin-bottom:0;">
                  <label class="label">{{ t('wa.amount') }}</label>
                  <input class="input" type="number" min="10000" max="100000000" step="10000" v-model.number="amount" />
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：实时指标与模拟结果。 -->
          <div class="stack">
            <div class="grid grid-2">
              <div class="card stat-card">
                <div class="stat-label">{{ t('wa.expectedReturn') }}</div>
                <div class="stat-value">{{ pct(liveMetrics.expected_return) }}</div>
                <div class="stat-foot">{{ t('wa.rbLive') }}</div>
              </div>
              <div class="card stat-card">
                <div class="stat-label">{{ t('wa.volatility') }}</div>
                <div class="stat-value">{{ pct(liveMetrics.volatility) }}</div>
                <div class="stat-foot">{{ t('wa.sharpe') }} {{ liveMetrics.sharpe.toFixed(2) }}</div>
              </div>
              <div class="card stat-card">
                <div class="stat-label">{{ t('wa.rbEquity') }}</div>
                <div class="stat-value">{{ pct(liveEquity) }}</div>
                <div class="stat-foot">{{ t('wa.rbEquityHint') }}</div>
              </div>
              <div class="card stat-card">
                <div class="stat-label">{{ t('wa.rbSource') }}</div>
                <div class="stat-value" style="font-size:16px;">{{ sourceLabel }}</div>
                <div class="stat-foot">{{ t('wa.rbSourceHint') }}</div>
              </div>
            </div>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('wa.rbRunTitle') }}</div>
                <button class="btn btn-primary" :disabled="running || totalWeight <= 0" @click="run">
                  <span v-if="running" class="btn-spinner"></span>
                  <Icon v-else name="play" :size="14" />
                  <span>{{ running ? t('wa.rbRunning') : t('wa.rbRun') }}</span>
                </button>
              </div>
              <div class="card-body">
                <div v-if="!sim" class="muted small">{{ t('wa.rbNoSim') }}</div>
                <template v-else>
                  <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:8px;">
                    <span class="badge" :class="sim.adjusted ? 'badge-warning' : 'badge-success'">
                      {{ sim.adjusted ? t('wa.rbAdjusted') : t('wa.rbValid') }}
                    </span>
                    <span class="badge">{{ t('wa.sharpe') }} {{ sim.metrics.sharpe.toFixed(2) }}</span>
                    <span class="badge">{{ t('wa.probLoss') }} {{ pct(sim.monte_carlo.prob_loss) }}</span>
                  </div>
                  <div ref="fan" class="chart"></div>
                  <div class="grid grid-3 mt-8">
                    <div class="kv"><span class="faint">{{ t('wa.p5') }}</span><span class="mono">{{ money(sim.monte_carlo.terminal.p5) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.p50') }}</span><span class="mono">{{ money(sim.monte_carlo.terminal.p50) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.p95') }}</span><span class="mono">{{ money(sim.monte_carlo.terminal.p95) }}</span></div>
                  </div>
                </template>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.rbContrib') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:6px;">
                  <div v-for="a in assets" :key="a.id">
                    <div class="row between" style="margin-bottom:2px;">
                      <span class="small">{{ a.name[locale] }}</span>
                      <span class="mono small faint">{{ pct(riskContrib[a.id] || 0) }}</span>
                    </div>
                    <div class="bar"><div class="bar-fill" :style="{ width: ((riskContrib[a.id] || 0) * 100).toFixed(1) + '%', background: a.color }"></div></div>
                  </div>
                </div>
                <div class="hint mt-8">{{ t('wa.rbContribHint') }}</div>
              </div>
            </section>

            <section class="card" style="border-color:var(--warning);">
              <div class="card-body" style="display:flex;gap:10px;align-items:flex-start;">
                <Icon name="shield" :size="18" style="color:var(--warning);flex:none;margin-top:1px;" />
                <div class="small">{{ t('wa.notAdvice') }}</div>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                // ↓ 平台引用。
                AIP: window.AIP,
                // ↓ 元数据（资产、协方差、画像）。
                meta: null,
                // ↓ 加载状态。
                loading: false,
                // ↓ 滑块权重：资产 id -> 百分数。
                weights: {},
                // ↓ 投资期限。
                horizon: 10,
                // ↓ 初始金额。
                amount: 100000,
                // ↓ 最近一次建议结果。
                lastAdvice: null,
                // ↓ 来源说明。
                source: "default",
                // ↓ 运行中。
                running: false,
                // ↓ 模拟结果。
                sim: null,
                // ↓ 扇形图实例。
                fanChart: null,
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
            // ↓ 资产列表。
            assets() {
                // ↓ 没有元数据时返回空。
                return this.meta ? (this.meta.assets || []) : [];
            },
            // ↓ 权重总和。
            totalWeight() {
                // ↓ 逐资产累加。
                return this.assets.reduce(function (sum, a) {
                    // ↓ 取数值。
                    return sum + Number(this.weights[a.id] || 0);
                }.bind(this), 0);
            },
            // ↓ 归一化权重（0..1），总和为 0 时返回全 0。
            normalizedWeights() {
                // ↓ 取资产。
                const assets = this.assets;
                // ↓ 总和。
                const total = this.totalWeight;
                // ↓ 结果。
                const out = {};
                // ↓ 逐个。
                assets.forEach(function (a) {
                    // ↓ 归一化。
                    out[a.id] = total > 0 ? Number(this.weights[a.id] || 0) / total : 0;
                }, this);
                // ↓ 返回。
                return out;
            },
            // ↓ 实时指标：用协方差矩阵即时计算。
            liveMetrics() {
                // ↓ 资产与协方差。
                const assets = this.assets;
                // ↓ 没有数据时返回 0。
                if (!assets.length || !this.meta || !this.meta.covariance) {
                    return {expected_return: 0, volatility: 0, sharpe: 0};
                }
                // ↓ 权重向量。
                const w = assets.map(function (a) {
                    return this.normalizedWeights[a.id] || 0;
                }, this);
                // ↓ 期望收益。
                let ret = 0;
                // ↓ 逐资产累加。
                assets.forEach(function (a, i) {
                    // ↓ w_i μ_i。
                    ret += w[i] * Number(a.expected_return || 0);
                });
                // ↓ 方差。
                let variance = 0;
                // ↓ 双重循环：w_i Σ_ij w_j。
                assets.forEach(function (a, i) {
                    // ↓ 内层。
                    assets.forEach(function (b, j) {
                        // ↓ 累加。
                        variance += w[i] * Number(this.meta.covariance[i][j] || 0) * w[j];
                    }, this);
                }, this);
                // ↓ 波动率。
                const vol = Math.sqrt(Math.max(variance, 0));
                // ↓ 夏普。
                const sharpe = vol > 1e-12 ? (ret - Number(this.meta.risk_free_rate || 0)) / vol : 0;
                // ↓ 返回。
                return {expected_return: ret, volatility: vol, sharpe: sharpe};
            },
            // ↓ 权益类占比。
            liveEquity() {
                // ↓ 权益 id。
                const ids = ["cn_equity", "global_equity", "reit"];
                // ↓ 累加。
                return ids.reduce(function (sum, id) {
                    // ↓ 取归一化权重。
                    return sum + Number(this.normalizedWeights[id] || 0);
                }.bind(this), 0);
            },
            // ↓ 风险贡献：优先使用后端结果，否则按权重粗估。
            riskContrib() {
                // ↓ 有模拟结果时使用后端计算。
                if (this.sim && this.sim.metrics && this.sim.metrics.risk_contributions) {
                    return this.sim.metrics.risk_contributions;
                }
                // ↓ 否则用权重本身作为粗略占比。
                return this.normalizedWeights;
            },
            // ↓ 来源文案。
            sourceLabel() {
                // ↓ 三种来源。
                if (this.source === "advice") return this.t("wa.rbFromAdvice");
                // ↓ 默认战略配置。
                if (this.source === "glidepath") return this.t("wa.rbFromGlide");
                // ↓ 等权。
                return this.t("wa.rbFromEqual");
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载元数据与最近建议。
            this.loadAll();
        },
        // ↓ 卸载。
        beforeUnmount() {
            // ↓ 销毁图表。
            disposeChart(this.fanChart);
        },
        // ↓ 方法。
        methods: {
            // ↓ 格式化。
            pct: pct,
            money: money,
            // ↓ 加载全部数据。
            async loadAll() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 加载中。
                this.loading = true;
                // ↓ 请求问卷元数据。
                try {
                    // ↓ 获取。
                    const data = await window.AIP.api.get("/api/domain/advisor/questionnaire");
                    // ↓ 保存。
                    this.meta = data;
                    // ↓ 默认期限。
                    this.horizon = data.defaults.horizon_years || 10;
                    // ↓ 默认金额。
                    this.amount = data.defaults.initial_amount || 100000;
                    // ↓ 用最近建议或战略配置初始化滑块。
                    await this.bootstrapWeights(data);
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 初始化权重：优先最近一次建议，其次历史，最后战略配置。
            async bootstrapWeights(meta) {
                // ↓ 尝试本地缓存。
                let advice = null;
                // ↓ 读取缓存。
                try {
                    // ↓ 解析。
                    const cached = localStorage.getItem("wa_last_advice");
                    // ↓ 有值才解析。
                    if (cached) advice = JSON.parse(cached);
                } catch (e) {
                    // ↓ 损坏缓存忽略。
                    advice = null;
                }
                // ↓ 缓存不存在则请求历史。
                if (!advice) {
                    // ↓ try 包裹网络错误。
                    try {
                        // ↓ 历史列表。
                        const hist = await window.AIP.api.get("/api/domain/advisor/history");
                        // ↓ 有记录则取第一条详情。
                        if (hist.items && hist.items.length) {
                            // ↓ 详情请求。
                            advice = await window.AIP.api.get("/api/domain/advisor/history/" + hist.items[0].id);
                        }
                    } catch (e) {
                        // ↓ 无历史时保持 advice 为空。
                        advice = null;
                    }
                }
                // ↓ 有建议且带权重则使用。
                if (advice && advice.allocation && advice.weights) {
                    // ↓ 保存。
                    this.lastAdvice = advice;
                    // ↓ 来源标记。
                    this.source = "advice";
                    // ↓ 权限重。
                    this.applyWeights(advice.weights);
                    // ↓ 期限与金额沿用。
                    this.horizon = (advice.metrics && advice.metrics.horizon_years) || this.horizon;
                    // ↓ 金额。
                    this.amount = (advice.metrics && advice.metrics.initial_amount) || this.amount;
                    // ↓ 结束。
                    return;
                }
                // ↓ 没有建议：用稳健型战略配置。
                const profile = (meta.profiles || []).find(function (p) {
                    return p.id === "balanced";
                }) || (meta.profiles || [])[0];
                // ↓ 有画像则套用。
                if (profile && profile.glidepath) {
                    // ↓ 来源。
                    this.source = "glidepath";
                    // ↓ 转换并应用。
                    this.applyWeights(profile.glidepath);
                    // ↓ 结束。
                    return;
                }
                // ↓ 最后退化为等权。
                this.source = "equal";
                // ↓ 等权。
                this.equalWeight();
            },
            // ↓ 把 0..1 权重字典转成百分数滑块。
            applyWeights(weights) {
                // ↓ 结果。
                const out = {};
                // ↓ 逐资产。
                this.assets.forEach(function (a) {
                    // ↓ 取权重并转百分数。
                    out[a.id] = Math.round(Number((weights || {})[a.id] || 0) * 1000) / 10;
                }, this);
                // ↓ 保存。
                this.weights = out;
            },
            // ↓ 归一化到 100%，同时遵守上下限。
            normalize() {
                // ↓ 总和。
                const total = this.totalWeight;
                // ↓ 为 0 时退化为等权。
                if (total <= 0) {
                    // ↓ 等权。
                    this.equalWeight();
                    // ↓ 结束。
                    return;
                }
                // ↓ 结果。
                const out = {};
                // ↓ 逐资产缩放并裁剪。
                this.assets.forEach(function (a) {
                    // ↓ 原始值。
                    const raw = Number(this.weights[a.id] || 0) / total * 100;
                    // ↓ 裁剪到上下限。
                    out[a.id] = Math.min(a.max_weight * 100, Math.max(a.min_weight * 100, raw));
                }, this);
                // ↓ 保存。
                this.weights = out;
                // ↓ 提示。
                window.AIP.toast(this.t("wa.rbNormalized"), "info");
            },
            // ↓ 恢复最近一次建议的权重。
            resetAdvice() {
                // ↓ 有建议直接用。
                if (this.lastAdvice) {
                    // ↓ 应用。
                    this.applyWeights(this.lastAdvice.weights);
                    // ↓ 来源。
                    this.source = "advice";
                    // ↓ 提示。
                    window.AIP.toast(this.t("wa.rbResetDone"), "info");
                    // ↓ 结束。
                    return;
                }
                // ↓ 没有建议则回到战略配置。
                const profile = (this.meta && this.meta.profiles ? this.meta.profiles : []).find(function (p) {
                    return p.id === "balanced";
                });
                // ↓ 套用。
                if (profile) this.applyWeights(profile.glidepath);
                // ↓ 来源。
                this.source = "glidepath";
            },
            // ↓ 等权分配。
            equalWeight() {
                // ↓ 结果。
                const out = {};
                // ↓ 每类资产平均。
                const share = this.assets.length ? 100 / this.assets.length : 0;
                // ↓ 逐个赋值并裁剪。
                this.assets.forEach(function (a) {
                    // ↓ 裁剪到上下限。
                    out[a.id] = Math.min(a.max_weight * 100, Math.max(a.min_weight * 100, Math.round(share * 10) / 10));
                }, this);
                // ↓ 保存。
                this.weights = out;
                // ↓ 来源。
                this.source = "equal";
            },
            // ↓ 运行后端模拟。
            async run() {
                // ↓ 防重复与空权重。
                if (this.running || this.totalWeight <= 0) return;
                // ↓ 进入运行。
                this.running = true;
                // ↓ 组装权重（0..1）。
                const payload = {};
                // ↓ 逐资产。
                this.assets.forEach(function (a) {
                    // ↓ 百分数转小数。
                    payload[a.id] = Number(this.weights[a.id] || 0) / 100;
                }, this);
                // ↓ 请求。
                try {
                    // ↓ 调用再平衡接口。
                    const data = await window.AIP.api.post("/api/domain/advisor/rebalance", {
                        weights: payload,
                        horizon_years: this.horizon,
                        initial_amount: this.amount,
                    });
                    // ↓ 保存结果。
                    this.sim = data;
                    // ↓ 用后端修正后的权重回写滑块。
                    this.applyWeights(data.weights);
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderFan);
                    // ↓ 提示。
                    window.AIP.toast(this.t("wa.rbDone"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.running = false;
                }
            },
            // ↓ 渲染扇形图。
            renderFan() {
                // ↓ 缺结果或容器则跳过。
                if (!this.sim || !this.$refs.fan) return;
                // ↓ 模拟数据。
                const mc = this.sim.monte_carlo;
                // ↓ 年份。
                const years = (mc.years || []).map(function (y) {
                    return String(y);
                });
                // ↓ 带宽。
                const band = (mc.p95 || []).map(function (v, i) {
                    return Number((v - mc.p5[i]).toFixed(2));
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 64, right: 18, top: 18, bottom: 34},
                    tooltip: {
                        trigger: "axis",
                        formatter: function (params) {
                            // ↓ 年份下标。
                            const idx = Number(params[0].axisValue);
                            // ↓ 只展示原始分位。
                            return "Year " + idx + "<br/>P5: " + money(mc.p5[idx]) + "<br/>P50: " + money(mc.p50[idx]) + "<br/>P95: " + money(mc.p95[idx]);
                        },
                    },
                    xAxis: {type: "category", data: years, axisLabel: {fontSize: 10, color: "#94a3b8"}},
                    yAxis: {
                        type: "value", axisLabel: {
                            fontSize: 10, color: "#94a3b8", formatter: function (v) {
                                return money(v);
                            }
                        }, splitLine: {lineStyle: {color: "#e2e8f0"}}
                    },
                    series: [
                        {
                            name: "p5",
                            type: "line",
                            data: mc.p5,
                            stack: "band",
                            symbol: "none",
                            lineStyle: {opacity: 0},
                            areaStyle: {opacity: 0},
                            silent: true
                        },
                        {
                            name: "band",
                            type: "line",
                            data: band,
                            stack: "band",
                            symbol: "none",
                            lineStyle: {opacity: 0},
                            areaStyle: {color: window.AIP.accent(), opacity: 0.12},
                            silent: true
                        },
                        {
                            name: "p5",
                            type: "line",
                            data: mc.p5,
                            symbol: "none",
                            lineStyle: {width: 1, type: "dashed", color: "#94a3b8"}
                        },
                        {
                            name: "p50",
                            type: "line",
                            data: mc.p50,
                            symbol: "none",
                            lineStyle: {width: 2.4, color: window.AIP.accent()}
                        },
                        {
                            name: "p95",
                            type: "line",
                            data: mc.p95,
                            symbol: "none",
                            lineStyle: {width: 1, type: "dashed", color: "#94a3b8"}
                        },
                    ],
                };
                // ↓ 销毁旧图。
                disposeChart(this.fanChart);
                // ↓ 创建新图。
                this.fanChart = window.AIP.chart(this.$refs.fan, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、History：统计 + 列表 + 详情
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "WealthHistoryView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('wa.histTitle') }}</h1>
            <p class="page-sub">{{ t('wa.histSubtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 统计卡片。 -->
        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('wa.total') }}</div>
            <div class="stat-value">{{ stats.total }}</div>
            <div class="stat-foot">{{ t('wa.sessions') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('wa.avgReturn') }}</div>
            <div class="stat-value">{{ pct(stats.averages.expected_return) }}</div>
            <div class="stat-foot">{{ t('wa.annualized') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('wa.avgVol') }}</div>
            <div class="stat-value">{{ pct(stats.averages.volatility) }}</div>
            <div class="stat-foot">σ</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('wa.topProfile') }}</div>
            <div class="stat-value" style="font-size:19px;">{{ topProfile }}</div>
            <div class="stat-foot">{{ t('wa.confidence') }} {{ pct(stats.averages.confidence) }}</div>
          </div>
        </div>

        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="empty">
              <div class="empty-icon"><Icon name="alert" :size="22" /></div>
              <div class="empty-title">{{ t('wa.loadError') }}</div>
              <div class="empty-text">{{ error }}</div>
              <button class="btn btn-sm btn-primary" @click="load">{{ t('wa.retry') }}</button>
            </div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" :size="22" /></div>
              <div class="empty-title">{{ t('wa.noHistory') }}</div>
              <div class="empty-text">{{ t('wa.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('wa.colProfile') }}</th>
                    <th>{{ t('wa.colReturn') }}</th>
                    <th>{{ t('wa.colVol') }}</th>
                    <th>{{ t('wa.horizon') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <span class="badge badge-accent">{{ item.label[locale] }}</span>
                      <span class="faint small mono" style="margin-left:6px;">{{ item.score.toFixed(2) }}</span>
                    </td>
                    <td class="mono">{{ pct(item.expected_return) }}</td>
                    <td class="mono">{{ pct(item.volatility) }}</td>
                    <td class="mono">{{ item.horizon_years }} {{ t('wa.years') }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('wa.view') }}</button>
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
              <div class="modal-title">{{ detail.profile.label[locale] }} · {{ fmtDate(detail.created_at) }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="grid grid-2">
                    <div class="kv"><span class="faint">{{ t('wa.expectedReturn') }}</span><span class="mono">{{ pct(detail.metrics.expected_return) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.volatility') }}</span><span class="mono">{{ pct(detail.metrics.volatility) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.sharpe') }}</span><span class="mono">{{ detail.metrics.sharpe.toFixed(2) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.confidence') }}</span><span class="mono">{{ pct(detail.profile.confidence) }}</span></div>
                  </div>
                  <div class="label mt-16">{{ t('wa.allocation') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="a in detail.allocation" :key="a.id">
                      <div class="row between" style="margin-bottom:2px;">
                        <span class="small">{{ a.name[locale] }}</span>
                        <span class="mono small">{{ pct(a.weight) }}</span>
                      </div>
                      <div class="bar"><div class="bar-fill" :style="{ width: (a.weight * 100).toFixed(1) + '%', background: a.color }"></div></div>
                    </div>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('wa.fan') }}</div>
                  <div class="grid grid-3">
                    <div class="kv"><span class="faint">{{ t('wa.p5') }}</span><span class="mono small">{{ money(detail.monte_carlo.terminal.p5) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.p50') }}</span><span class="mono small">{{ money(detail.monte_carlo.terminal.p50) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('wa.p95') }}</span><span class="mono small">{{ money(detail.monte_carlo.terminal.p95) }}</span></div>
                  </div>
                  <div class="kv mt-8"><span class="faint">{{ t('wa.probLoss') }}</span><span class="mono">{{ pct(detail.monte_carlo.prob_loss) }}</span></div>
                  <div class="label mt-16">{{ t('wa.macro') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="item in detail.macro.items" :key="item.id" class="small">
                      <span class="badge" :class="toneClass(item.tone)" style="margin-right:4px;">{{ item.tone }}</span>
                      <span class="muted">{{ item.title[locale] }}</span>
                    </div>
                  </div>
                  <div class="label mt-16">{{ t('wa.rationale') }}</div>
                  <p class="small muted" style="margin:0;">{{ detail.rationale[locale] }}</p>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
              <button class="btn btn-danger" @click="remove(detail)">{{ t('common.delete') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                // ↓ 平台引用。
                AIP: window.AIP,
                // ↓ 列表。
                items: [],
                // ↓ 统计。
                stats: null,
                // ↓ 加载中。
                loading: false,
                // ↓ 错误。
                error: "",
                // ↓ 详情。
                detail: null,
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
            // ↓ 出现最多的画像。
            topProfile() {
                // ↓ 无统计或空列表。
                if (!this.stats || !this.stats.by_profile.length) return "—";
                // ↓ 返回第一项标签。
                return this.stats.by_profile[0].label[this.locale];
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 格式化。
            pct: pct,
            money: money,
            toneClass: toneClass,
            // ↓ 时间格式化包装。
            fmtDate(value) {
                // ↓ 调用平台函数。
                return window.AIP.fmtDate(value);
            },
            // ↓ 加载统计与列表。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 并行请求。
                try {
                    // ↓ Promise.all 让两个请求同时发出。
                    const results = await Promise.all([
                        // ↓ 统计。
                        window.AIP.api.get("/api/domain/advisor/stats"),
                        // ↓ 列表。
                        window.AIP.api.get("/api/domain/advisor/history"),
                    ]);
                    // ↓ 保存统计。
                    this.stats = results[0];
                    // ↓ 保存列表。
                    this.items = results[1].items || [];
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 请求。
                try {
                    // ↓ 详情。
                    const data = await window.AIP.api.get("/api/domain/advisor/history/" + item.id);
                    // ↓ 补上列表项 id，供弹窗内删除使用（详情 payload 里只有 session_id）。
                    data.id = item.id;
                    // ↓ 保存。
                    this.detail = data;
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            close() {
                // ↓ 清空。
                this.detail = null;
            },
            // ↓ 删除。
            async remove(item) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("common.delete"), this.t("wa.deleteConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                // ↓ 请求。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/advisor/history/" + item.id);
                    // ↓ 关闭弹窗。
                    this.detail = null;
                    // ↓ 提示。
                    window.AIP.toast(this.t("wa.deleted"), "success");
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
       五、Method / About：公式与模型指标
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "WealthMethodView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('wa.methodTitle') }}</h1>
            <p class="page-sub">{{ t('wa.methodSubtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="card-body muted small">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card"><div class="card-body muted small">{{ error }}</div></div>
        <template v-else-if="model">
          <!-- ↓ 模型指标卡。 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('wa.ensemble') }}</div>
              <div class="stat-value">{{ pct(model.ensemble.test_accuracy || 0) }}</div>
              <div class="stat-foot">{{ t('wa.macroF1') }} {{ (model.ensemble.macro_f1 || 0).toFixed(3) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('wa.lr') }}</div>
              <div class="stat-value">{{ pct(model.logreg.test_accuracy || 0) }}</div>
              <div class="stat-foot">{{ t('wa.logLoss') }} {{ (model.logreg.log_loss || 0).toFixed(3) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('wa.tree') }}</div>
              <div class="stat-value">{{ pct(model.tree.test_accuracy || 0) }}</div>
              <div class="stat-foot">{{ t('wa.macroF1') }} {{ (model.tree.macro_f1 || 0).toFixed(3) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('wa.agreement') }}</div>
              <div class="stat-value">{{ pct(model.agreement || 0) }}</div>
              <div class="stat-foot">{{ t('wa.samples') }} {{ model.dataset.samples || 0 }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 方法说明。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.methods') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:12px;">
                  <div>
                    <div class="strong small">{{ t('wa.m1') }}</div>
                    <p class="muted small" style="margin:2px 0 0;">{{ t('wa.m1Text') }}</p>
                  </div>
                  <div>
                    <div class="strong small">{{ t('wa.m2') }}</div>
                    <p class="muted small" style="margin:2px 0 0;">{{ t('wa.m2Text') }}</p>
                  </div>
                  <div>
                    <div class="strong small">{{ t('wa.m3') }}</div>
                    <p class="muted small" style="margin:2px 0 0;">{{ t('wa.m3Text') }}</p>
                  </div>
                  <div>
                    <div class="strong small">{{ t('wa.m4') }}</div>
                    <p class="muted small" style="margin:2px 0 0;">{{ t('wa.m4Text') }}</p>
                  </div>
                  <div>
                    <div class="strong small">{{ t('wa.m5') }}</div>
                    <p class="muted small" style="margin:2px 0 0;">{{ t('wa.m5Text') }}</p>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 公式。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.formulas') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:10px;">
                  <div>
                    <div class="stat-label">{{ t('wa.fLogreg') }}</div>
                    <div class="mono small" style="background:var(--surface-2);padding:8px 10px;border-radius:8px;">{{ model.formulas.logreg }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('wa.fTree') }}</div>
                    <div class="mono small" style="background:var(--surface-2);padding:8px 10px;border-radius:8px;">{{ model.formulas.tree }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('wa.fMarkowitz') }}</div>
                    <div class="mono small" style="background:var(--surface-2);padding:8px 10px;border-radius:8px;">{{ model.formulas.markowitz }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('wa.fCov') }}</div>
                    <div class="mono small" style="background:var(--surface-2);padding:8px 10px;border-radius:8px;">{{ model.formulas.covariance }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('wa.fMonteCarlo') }}</div>
                    <div class="mono small" style="background:var(--surface-2);padding:8px 10px;border-radius:8px;">{{ model.formulas.monte_carlo }}</div>
                  </div>
                  <div>
                    <div class="stat-label">{{ t('wa.fSharpe') }}</div>
                    <div class="mono small" style="background:var(--surface-2);padding:8px 10px;border-radius:8px;">{{ model.formulas.sharpe }}</div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 资产假设。 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('wa.assets') }}</div>
              <span class="badge">{{ t('wa.riskFree') }} {{ pct(model.risk_free_rate) }}</span>
            </div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('wa.asset') }}</th>
                      <th class="right">{{ t('wa.expectedReturn') }}</th>
                      <th class="right">{{ t('wa.volatility') }}</th>
                      <th class="right">{{ t('wa.bounds') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="a in model.assets" :key="a.id">
                      <td>
                        <span :style="{ width: '9px', height: '9px', borderRadius: '50%', background: a.color, display: 'inline-block', marginRight: '6px' }"></span>
                        {{ a.name[locale] }}
                      </td>
                      <td class="right mono">{{ pct(a.expected_return) }}</td>
                      <td class="right mono">{{ pct(a.volatility) }}</td>
                      <td class="right mono faint">{{ pct(a.min_weight, 0) }}–{{ pct(a.max_weight, 0) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 画像战略配置。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.profiles') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:10px;">
                  <div v-for="p in model.profiles" :key="p.id">
                    <div class="row between" style="margin-bottom:3px;">
                      <span class="small strong">{{ p.label[locale] }}</span>
                      <span class="faint small mono">λ {{ p.risk_aversion }}</span>
                    </div>
                    <div class="row" style="gap:2px;height:8px;border-radius:99px;overflow:hidden;">
                      <div v-for="a in model.assets" :key="a.id" :style="{ width: ((p.glidepath[a.id] || 0) * 100) + '%', background: a.color }" :title="a.name[locale] + ' ' + pct(p.glidepath[a.id] || 0)"></div>
                    </div>
                  </div>
                </div>
                <div class="hint mt-8">{{ t('wa.glideHint') }}</div>
              </div>
            </section>

            <!-- ↓ 混淆矩阵。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('wa.confusion') }}</div></div>
              <div class="card-body">
                <div class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('wa.actual') }}</th>
                        <th v-for="l in model.labels" :key="l" class="right">{{ profileName(l) }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(row, ri) in matrix" :key="ri">
                        <td class="small strong">{{ profileName(model.labels[ri]) }}</td>
                        <td v-for="(cell, ci) in row" :key="ci" class="right mono">{{ cell }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div class="hint">{{ t('wa.confusionHint') }}</div>
              </div>
            </section>
          </div>

          <!-- ↓ 局限与免责声明。 -->
          <section class="card mt-16" style="border-color:var(--warning);">
            <div class="card-head"><div class="card-title">{{ t('wa.limits') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('wa.limitText') }}</p>
              <p class="small" style="margin-bottom:0;"><Icon name="shield" :size="14" /> {{ model.disclaimer[locale] }}</p>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                // ↓ 平台引用。
                AIP: window.AIP,
                // ↓ 模型数据。
                model: null,
                // ↓ 加载中。
                loading: false,
                // ↓ 错误。
                error: "",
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
            // ↓ 集成的混淆矩阵。
            matrix() {
                // ↓ 无模型返回空。
                if (!this.model) return [];
                // ↓ 取集成的混淆矩阵，缺失则空。
                return (this.model.ensemble && this.model.ensemble.confusion_matrix) || [];
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 格式化。
            pct: pct,
            // ↓ 加载模型信息。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 保存。
                    this.model = await window.AIP.api.get("/api/domain/advisor/model");
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 类别名称。
            profileName(id) {
                // ↓ 从模型中找画像。
                const found = this.model ? (this.model.profiles || []).find(function (p) {
                    return p.id === id;
                }) : null;
                // ↓ 返回名称。
                return found ? found.label[this.locale] : id;
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入问卷。
        home: "advisor",
        // ↓ 视图列表。
        views: [
            {
                key: "advisor",
                icon: "spark",
                label: {en: "Advisor", zh: "智能投顾"},
                roles: ["user", "admin"],
                component: AdvisorView
            },
            {
                key: "rebalance",
                icon: "activity",
                label: {en: "Rebalance lab", zh: "再平衡实验室"},
                roles: ["user", "admin"],
                component: RebalanceView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史建议"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & about", zh: "方法与说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 双语文案。
        i18n: {
            en: {
                // ↓ Advisor 页面。
                "wa.title": "Robo-Advisor Studio",
                "wa.subtitle": "Answer six questions. A trained classifier profiles your risk, Markowitz optimisation proposes weights, and Monte Carlo shows the range of outcomes.",
                "wa.simOnly": "Simulation only.",
                "wa.disclaimer": "Illustrative assumptions; not investment advice.",
                "wa.reset": "Start over",
                "wa.resetDone": "Questionnaire reset.",
                "wa.questionnaire": "Risk questionnaire",
                "wa.question": "Question",
                "wa.of": "of",
                "wa.step": "Step",
                "wa.stepSettings": "Final step",
                "wa.next": "Next",
                "wa.back": "Back",
                "wa.generate": "Generate plan",
                "wa.generating": "Generating…",
                "wa.generatingHint": "Profiling risk, optimising the portfolio, and running 2,000 Monte Carlo paths…",
                "wa.loading": "Loading…",
                "wa.loadError": "Could not load the questionnaire.",
                "wa.retry": "Retry",
                "wa.settings": "Portfolio settings",
                "wa.settingsTitle": "Time horizon and starting amount",
                "wa.horizon": "Horizon",
                "wa.years": "years",
                "wa.horizonHint": "Longer horizons allow more growth assets, but the simulation still shows the full range.",
                "wa.amount": "Initial amount (CNY)",
                "wa.amountHint": "Clamped between 10,000 and 100,000,000 for the simulation.",
                "wa.summary": "Your answers",
                "wa.noAnswer": "Not answered",
                "wa.emptyTitle": "Your plan appears here",
                "wa.emptyText": "Work through the six questions, choose a horizon, and press Generate plan. Everything runs locally.",
                "wa.howItWorks": "What happens under the hood",
                "wa.step1": "Six answers are normalised and combined into a weighted risk score.",
                "wa.step2": "Logistic regression and a CART tree vote on the risk profile.",
                "wa.step3": "Markowitz mean-variance optimisation proposes weights under sum and bound constraints.",
                "wa.step4": "2,000 correlated Monte Carlo paths show percentile bands, plus an offline macro digest.",
                "wa.profile": "Risk profile",
                "wa.confidence": "Confidence",
                "wa.riskScore": "Risk score",
                "wa.votes": "Model votes",
                "wa.lr": "Logistic regression",
                "wa.tree": "Decision tree",
                "wa.ensemble": "Ensemble",
                "wa.agree": "Models agree",
                "wa.disagree": "Models disagree",
                "wa.drivers": "Largest contributions",
                "wa.treePath": "Decision-tree path",
                "wa.pathFallback": "The rule layer produced this profile directly.",
                "wa.allocation": "Proposed allocation",
                "wa.expectedReturn": "Expected return",
                "wa.volatility": "Volatility",
                "wa.sharpe": "Sharpe",
                "wa.expRet": "E[r]",
                "wa.annualized": "annualised",
                "wa.medianTerminal": "Median terminal value",
                "wa.initial": "initial",
                "wa.range": "5–95% range",
                "wa.probLoss": "P(end below initial)",
                "wa.p5": "P5",
                "wa.p50": "P50",
                "wa.p95": "P95",
                "wa.paths": "paths",
                "wa.frontier": "Efficient frontier",
                "wa.frontierX": "Volatility",
                "wa.frontierY": "Expected return",
                "wa.current": "Current",
                "wa.glidepath": "Glidepath",
                "wa.frontierHint": "Each point solves the same constrained problem for a different risk-aversion λ. The diamond is the strategic glidepath; the large dot is your optimised portfolio.",
                "wa.fan": "Monte Carlo projection",
                "wa.fanHint": "Bands show 5/25/50/75/95 percentiles of simulated portfolio value. Annual rebalancing is assumed; returns are correlated across assets.",
                "wa.macro": "Macro digest",
                "wa.tone": "Tone",
                "wa.rationale": "Why this allocation",
                "wa.evidence": "Offline evidence",
                "wa.notAdvice": "This is a teaching simulation, not investment advice. Assumptions are illustrative, models can be wrong, and real markets may behave very differently.",
                "wa.saved": "Plan generated and saved to history.",
                // ↓ Rebalance 页面。
                "wa.rbTitle": "Rebalance lab",
                "wa.rbSubtitle": "Move the sliders and watch expected return, volatility, and the simulated range respond. Run the backend to enforce bounds and save nothing.",
                "wa.rbSliders": "Asset weights",
                "wa.rbSum": "Sum",
                "wa.rbNormalize": "Normalise to 100%",
                "wa.rbResetAdvice": "Use last plan",
                "wa.rbEqual": "Equal weight",
                "wa.rbHint": "Sliders respect each asset's policy bounds. The backend re-clips and renormalises before simulating.",
                "wa.rbLive": "live estimate",
                "wa.rbEquity": "Growth assets",
                "wa.rbEquityHint": "China equity + global equity + REIT",
                "wa.rbSource": "Starting point",
                "wa.rbSourceHint": "Where the sliders came from",
                "wa.rbFromAdvice": "Last plan",
                "wa.rbFromGlide": "Balanced glidepath",
                "wa.rbFromEqual": "Equal weight",
                "wa.rbRunTitle": "Run simulation",
                "wa.rbRun": "Run simulation",
                "wa.rbRunning": "Running…",
                "wa.rbNoSim": "Run the simulation to see percentile bands and exact risk contributions.",
                "wa.rbAdjusted": "Weights adjusted to bounds",
                "wa.rbValid": "Within bounds",
                "wa.rbContrib": "Risk contributions",
                "wa.rbContribHint": "Share of total portfolio variance contributed by each asset: w_i (Σw)_i / wᵀΣw.",
                "wa.rbNormalized": "Weights normalised and clipped to bounds.",
                "wa.rbResetDone": "Sliders restored to the last plan.",
                "wa.rbDone": "Simulation complete.",
                // ↓ History 页面。
                "wa.histTitle": "Advice history",
                "wa.histSubtitle": "Every generated plan is stored locally with its full simulation payload.",
                "wa.total": "Total plans",
                "wa.sessions": "saved sessions",
                "wa.avgReturn": "Average expected return",
                "wa.avgVol": "Average volatility",
                "wa.topProfile": "Most common profile",
                "wa.colProfile": "Profile",
                "wa.colReturn": "E[r]",
                "wa.colVol": "Volatility",
                "wa.view": "View",
                "wa.deleteConfirm": "Delete this advice session?",
                "wa.deleted": "Deleted.",
                "wa.noHistory": "No plans yet",
                "wa.noHistoryText": "Generate your first plan in the Advisor tab.",
                // ↓ Method 页面。
                "wa.methodTitle": "Method & about",
                "wa.methodSubtitle": "Formulas, training metrics, asset assumptions, and the limits of this teaching prototype.",
                "wa.macroF1": "Macro F1",
                "wa.logLoss": "Log loss",
                "wa.agreement": "Model agreement",
                "wa.samples": "Training samples",
                "wa.methods": "Pipeline",
                "wa.m1": "1 · Questionnaire and scoring",
                "wa.m1Text": "Six answers are normalised to 0..1. A weighted sum gives the risk score; the score is also a seventh model feature so that a tree does not need many axis-aligned splits to approximate a linear boundary.",
                "wa.m2": "2 · Logistic regression",
                "wa.m2Text": "Multinomial softmax trained by minimising cross-entropy with L2 regularisation. It provides smooth class probabilities and transparent linear log-odds.",
                "wa.m3": "3 · Decision tree",
                "wa.m3Text": "CART with Gini impurity builds readable if-then rules. The prediction can be traced as a path of thresholds, which is shown above each profile.",
                "wa.m4": "4 · Markowitz optimisation",
                "wa.m4Text": "Projected gradient ascent maximises w·μ − (λ/2)w·Σw with a glidepath anchor, subject to Σw=1 and per-asset bounds. The projection is a shifted clip solved by bisection.",
                "wa.m5": "5 · Monte Carlo and retrieval",
                "wa.m5Text": "Correlated annual returns are drawn from N(μ,Σ) via Cholesky, compounded over the horizon. The macro digest retrieves offline headlines by profile tags and recency; the rationale cites the offline corpus.",
                "wa.formulas": "Formulas",
                "wa.fLogreg": "Logistic regression",
                "wa.fTree": "Decision tree",
                "wa.fMarkowitz": "Markowitz utility",
                "wa.fCov": "Covariance",
                "wa.fMonteCarlo": "Monte Carlo",
                "wa.fSharpe": "Sharpe ratio",
                "wa.assets": "Asset assumptions",
                "wa.riskFree": "Risk-free",
                "wa.asset": "Asset",
                "wa.bounds": "Bounds",
                "wa.profiles": "Strategic glidepaths",
                "wa.glideHint": "Each row sums to 100% and respects all asset bounds. The optimiser is regularised toward these anchors.",
                "wa.confusion": "Ensemble confusion matrix",
                "wa.actual": "Actual",
                "wa.confusionHint": "Rows are actual classes, columns are predicted classes, computed on the 20% held-out test set.",
                "wa.limits": "Limitations",
                "wa.limitText": "Expected returns and correlations are fixed teaching assumptions, not forecasts. The model is trained on synthetic questionnaire combinations with 4% label noise, so its metrics describe that synthetic distribution. No taxes, fees, liquidity, currency hedging, or regime shifts are modelled. Monte Carlo assumes multivariate normality and constant annual rebalancing.",
            },
            zh: {
                // ↓ 智能投顾页面。
                "wa.title": "智能投顾理财助手",
                "wa.subtitle": "回答六个问题。训练好的分类器评估风险画像，Markowitz 优化给出配置权重，蒙特卡洛模拟展示结果区间。",
                "wa.simOnly": "仅用于模拟演示。",
                "wa.disclaimer": "假设仅为示意，不构成投资建议。",
                "wa.reset": "重新开始",
                "wa.resetDone": "问卷已重置。",
                "wa.questionnaire": "风险问卷",
                "wa.question": "第",
                "wa.of": "/",
                "wa.step": "步骤",
                "wa.stepSettings": "最后一步",
                "wa.next": "下一步",
                "wa.back": "上一步",
                "wa.generate": "生成方案",
                "wa.generating": "生成中…",
                "wa.generatingHint": "正在评估风险画像、优化组合并运行 2000 条蒙特卡洛路径…",
                "wa.loading": "加载中…",
                "wa.loadError": "无法加载问卷。",
                "wa.retry": "重试",
                "wa.settings": "组合参数",
                "wa.settingsTitle": "投资期限与初始金额",
                "wa.horizon": "投资期限",
                "wa.years": "年",
                "wa.horizonHint": "期限越长，可配置的成长资产越多，但模拟仍会展示完整区间。",
                "wa.amount": "初始金额（元）",
                "wa.amountHint": "模拟时限制在 1 万到 1 亿元之间。",
                "wa.summary": "你的答案",
                "wa.noAnswer": "未回答",
                "wa.emptyTitle": "方案会显示在这里",
                "wa.emptyText": "完成六个问题、选择期限后点击“生成方案”。所有计算都在本机完成。",
                "wa.howItWorks": "后台做了什么",
                "wa.step1": "六个答案归一化后加权成风险分数。",
                "wa.step2": "逻辑回归与 CART 决策树共同投票决定风险画像。",
                "wa.step3": "Markowitz 均值-方差优化在权重和为 1、上下限约束下求解权重。",
                "wa.step4": "2000 条相关蒙特卡洛路径给出分位带，并生成离线宏观摘要。",
                "wa.profile": "风险画像",
                "wa.confidence": "置信度",
                "wa.riskScore": "风险分数",
                "wa.votes": "模型投票",
                "wa.lr": "逻辑回归",
                "wa.tree": "决策树",
                "wa.ensemble": "集成",
                "wa.agree": "两模型一致",
                "wa.disagree": "两模型不一致",
                "wa.drivers": "主要贡献因素",
                "wa.treePath": "决策树判断路径",
                "wa.pathFallback": "本次由规则层直接给出画像。",
                "wa.allocation": "建议配置",
                "wa.expectedReturn": "期望收益",
                "wa.volatility": "波动率",
                "wa.sharpe": "夏普",
                "wa.expRet": "E[r]",
                "wa.annualized": "年化",
                "wa.medianTerminal": "终值中位数",
                "wa.initial": "初始",
                "wa.range": "5%–95% 区间",
                "wa.probLoss": "终值低于本金的概率",
                "wa.p5": "P5",
                "wa.p50": "P50",
                "wa.p95": "P95",
                "wa.paths": "条路径",
                "wa.frontier": "有效前沿",
                "wa.frontierX": "波动率",
                "wa.frontierY": "期望收益",
                "wa.current": "当前组合",
                "wa.glidepath": "战略配置",
                "wa.frontierHint": "每个点对应不同风险厌恶 λ 下的同约束最优解。菱形是战略配置，大圆点是你的优化组合。",
                "wa.fan": "蒙特卡洛模拟",
                "wa.fanHint": "色带展示模拟组合价值的 5/25/50/75/95 分位。假设每年再平衡，资产收益之间存在相关性。",
                "wa.macro": "宏观摘要",
                "wa.tone": "语气",
                "wa.rationale": "为什么这样配置",
                "wa.evidence": "离线依据",
                "wa.notAdvice": "这是教学模拟，不构成投资建议。假设仅为示意，模型可能出错，真实市场可能完全不同。",
                "wa.saved": "方案已生成并保存到历史。",
                // ↓ 再平衡页面。
                "wa.rbTitle": "再平衡实验室",
                "wa.rbSubtitle": "拖动滑块，实时观察期望收益、波动率与模拟区间的变化。运行后端会强制上下限约束，且不会保存。",
                "wa.rbSliders": "资产权重",
                "wa.rbSum": "合计",
                "wa.rbNormalize": "归一化到 100%",
                "wa.rbResetAdvice": "使用上一份方案",
                "wa.rbEqual": "等权",
                "wa.rbHint": "滑块遵守每类资产的上下限；后端在模拟前会再次裁剪并归一化。",
                "wa.rbLive": "实时估算",
                "wa.rbEquity": "成长资产",
                "wa.rbEquityHint": "中国权益 + 全球权益 + REIT",
                "wa.rbSource": "滑块来源",
                "wa.rbSourceHint": "当前滑块从哪里初始化",
                "wa.rbFromAdvice": "上一份方案",
                "wa.rbFromGlide": "稳健型战略配置",
                "wa.rbFromEqual": "等权",
                "wa.rbRunTitle": "运行模拟",
                "wa.rbRun": "运行模拟",
                "wa.rbRunning": "运行中…",
                "wa.rbNoSim": "运行模拟后可看到分位带与精确风险贡献。",
                "wa.rbAdjusted": "权重已按上下限调整",
                "wa.rbValid": "符合约束",
                "wa.rbContrib": "风险贡献",
                "wa.rbContribHint": "每类资产对组合方差的贡献占比：w_i (Σw)_i / wᵀΣw。",
                "wa.rbNormalized": "权重已归一化并裁剪到上下限。",
                "wa.rbResetDone": "已恢复上一份方案的权重。",
                "wa.rbDone": "模拟完成。",
                // ↓ 历史页面。
                "wa.histTitle": "历史建议",
                "wa.histSubtitle": "每次生成的方案都会保存在本地，并包含完整模拟结果。",
                "wa.total": "方案总数",
                "wa.sessions": "条已保存会话",
                "wa.avgReturn": "平均期望收益",
                "wa.avgVol": "平均波动率",
                "wa.topProfile": "最常见画像",
                "wa.colProfile": "画像",
                "wa.colReturn": "E[r]",
                "wa.colVol": "波动率",
                "wa.view": "查看",
                "wa.deleteConfirm": "确定删除这条建议会话？",
                "wa.deleted": "已删除。",
                "wa.noHistory": "还没有方案",
                "wa.noHistoryText": "先去智能投顾页面生成第一份方案。",
                // ↓ 方法页面。
                "wa.methodTitle": "方法与说明",
                "wa.methodSubtitle": "公式、训练指标、资产假设，以及这个教学原型的局限。",
                "wa.macroF1": "宏平均 F1",
                "wa.logLoss": "交叉熵",
                "wa.agreement": "模型一致率",
                "wa.samples": "训练样本",
                "wa.methods": "完整流程",
                "wa.m1": "1 · 问卷与评分",
                "wa.m1Text": "六个答案归一化到 0..1，加权求和得到风险分数；分数同时作为第七个模型特征，避免决策树用大量轴对齐切分去逼近线性边界。",
                "wa.m2": "2 · 逻辑回归",
                "wa.m2Text": "多分类 softmax，使用带 L2 正则的交叉熵训练，输出平滑的类别概率，线性 log-odds 便于解释。",
                "wa.m3": "3 · 决策树",
                "wa.m3Text": "CART 使用基尼不纯度生成可读的 if-then 规则；每次预测都能追踪成一条阈值路径，并展示在画像卡片中。",
                "wa.m4": "4 · Markowitz 优化",
                "wa.m4Text": "投影梯度上升最大化 w·μ − (λ/2)w·Σw，并加入战略配置锚定项；约束为权重和为 1、每类资产有上下限。投影通过整体平移加裁剪的二分法求解。",
                "wa.m5": "5 · 蒙特卡洛与检索",
                "wa.m5Text": "用 Cholesky 分解从 N(μ,Σ) 抽取相关年度收益，并逐年复利。宏观摘要按画像标签与新近度检索离线新闻；理由部分引用离线语料。",
                "wa.formulas": "公式",
                "wa.fLogreg": "逻辑回归",
                "wa.fTree": "决策树",
                "wa.fMarkowitz": "Markowitz 效用",
                "wa.fCov": "协方差",
                "wa.fMonteCarlo": "蒙特卡洛",
                "wa.fSharpe": "夏普比率",
                "wa.assets": "资产假设",
                "wa.riskFree": "无风险利率",
                "wa.asset": "资产",
                "wa.bounds": "上下限",
                "wa.profiles": "战略配置路径",
                "wa.glideHint": "每一行之和为 100%，并满足所有资产上下限。优化器会向这些锚点做正则化。",
                "wa.confusion": "集成混淆矩阵",
                "wa.actual": "真实类别",
                "wa.confusionHint": "行是真实类别，列是预测类别，基于 20% 留出测试集计算。",
                "wa.limits": "局限性",
                "wa.limitText": "期望收益与相关性是固定的教学假设，不是预测。模型在合成的问卷组合上训练，并加入 4% 标签噪声，因此指标描述的是该合成分布。未建模税费、费用、流动性、汇率对冲与市场状态切换。蒙特卡洛假设多元正态与每年再平衡。",
            },
        },
    };
})();
