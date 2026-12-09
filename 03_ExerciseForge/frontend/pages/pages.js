/* ==========================================================================
   pages.js —— 个性化习题生成器（ExerciseForge）的业务页面

   页面结构：
   - Practice（练习）：自适应出题、作答、即时判分、标准解析、难度计、掌握度图表；
   - Error book（错题本）：按状态筛选、重练、手动标记已解决；
   - Progress（学习进度）：统计卡片、掌握度曲线、主题正确率、模型卡片；
   - Question bank（管理端题库）：搜索/筛选、查看使用情况、新增题目。

   平台能力统一通过 window.AIP 访问；本文件在 shell.js 之前执行，因此不能在
   文件加载阶段解构 AIP，只能在组件的 data/computed/methods 中运行时访问。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误与隐式全局变量尽早暴露为异常。

    /* ------------------------------------------------------------------
       一、常量与展示辅助
       ------------------------------------------------------------------ */
    // ↓ 六个主题：顺序与后端 TOPICS 一致，label 直接用于下拉框与徽标。
    const TOPICS = [
        {value: "cnn", label: {en: "CNN", zh: "卷积网络"}},
        {value: "rnn", label: {en: "RNN", zh: "循环网络"}},
        {value: "attention", label: {en: "Attention", zh: "注意力"}},
        {value: "loss", label: {en: "Loss", zh: "损失函数"}},
        {value: "optimization", label: {en: "Optimization", zh: "优化"}},
        {value: "regularization", label: {en: "Regularization", zh: "正则化"}},
    ];

    // ↓ 题型的双语名称：后端只返回类型代码，显示文案由前端 i18n 负责。
    const TYPE_LABELS = {
        mcq: {en: "Multiple choice", zh: "选择题"},
        fill: {en: "Fill in the blank", zh: "填空题"},
        code: {en: "Coding task", zh: "编程题"},
    };

    // ↓ 三级难度的显示文案。
    const LEVEL_LABELS = {
        1: {en: "Foundation", zh: "基础"},
        2: {en: "Intermediate", zh: "进阶"},
        3: {en: "Challenge", zh: "挑战"},
    };

    // ↓ 掌握度四档的显示文案，下标对应 MLP 类别。
    const BAND_LABELS = [
        {en: "Beginner", zh: "入门"},
        {en: "Developing", zh: "发展中"},
        {en: "Proficient", zh: "熟练"},
        {en: "Advanced", zh: "拔高"},
    ];

    // ↓ 学习者画像的显示文案。
    const CLUSTER_LABELS = {
        support: {en: "Needs support", zh: "需帮扶"},
        steady: {en: "Steady progress", zh: "稳步提升"},
        advanced: {en: "Stretch learner", zh: "拔高型"},
    };

    // ↓ 取主题名称：找不到时回退为原始代码，保证界面不出现空白。
    function topicLabel(topic, locale) {
        // ↓ 在常量表中查找。
        const item = TOPICS.find(function (x) {
            return x.value === topic;
        });
        // ↓ 命中则返回对应语言，否则返回主题代码。
        return item ? (item.label[locale] || item.label.en) : topic;
    }

    // ↓ 取题型名称。
    function typeLabel(type, locale) {
        // ↓ 查表。
        const item = TYPE_LABELS[type];
        // ↓ 命中返回，否则回退类型代码。
        return item ? (item[locale] || item.en) : type;
    }

    // ↓ 取难度名称。
    function levelLabel(level, locale) {
        // ↓ 查表；未知等级按进阶显示。
        const item = LEVEL_LABELS[level] || LEVEL_LABELS[2];
        // ↓ 返回对应语言。
        return item[locale] || item.en;
    }

    // ↓ 取掌握度名称。
    function bandLabel(band, locale) {
        // ↓ 下标越界时回退到入门。
        const item = BAND_LABELS[band] || BAND_LABELS[0];
        // ↓ 返回对应语言。
        return item[locale] || item.en;
    }

    // ↓ 取画像名称。
    function clusterLabel(key, locale) {
        // ↓ 查表；未知画像按稳步提升显示。
        const item = CLUSTER_LABELS[key] || CLUSTER_LABELS.steady;
        // ↓ 返回对应语言。
        return item[locale] || item.en;
    }

    // ↓ 把 0..1 的比率格式化为百分比整数。
    function pct(value) {
        // ↓ 先转数字，非法值按 0 处理。
        const num = Number(value) || 0;
        // ↓ 四舍五入成整数百分比。
        return Math.round(num * 100) + "%";
    }

    // ↓ 把 UTC ISO 时间缩成“月-日”标签，避免图表横轴过长。
    function shortDate(iso) {
        // ↓ 空值直接返回占位符。
        if (!iso) return "—";
        // ↓ 解析时间。
        const date = new Date(iso);
        // ↓ 非法时间回退原字符串。
        if (isNaN(date.getTime())) return String(iso);
        // ↓ 取月与日，补零保证宽度一致。
        return String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
    }

    /* ------------------------------------------------------------------
       二、Practice：自适应练习
       ------------------------------------------------------------------ */
    const PracticeView = {
        // ↓ 组件名，便于 Vue 调试工具定位。
        name: "ExercisePractice",
        // ↓ 模板：左栏题目与反馈，右栏掌握度画像与曲线。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题 + 换一题 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ef.title') }}</h1>
            <p class="page-sub">{{ t('ef.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" :disabled="loading" @click="loadNext">
              <Icon name="refresh" :size="15" /> {{ t('ef.newQuestion') }}
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：题目卡片 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ef.practice') }}</div>
                <div class="row">
                  <select class="select" style="width:190px;" v-model="topic" @change="loadNext" :disabled="loading">
                    <option value="">{{ t('ef.autoTopic') }}</option>
                    <option v-for="item in topics" :key="item.value" :value="item.value">{{ item.label[locale] || item.label.en }}</option>
                  </select>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 加载状态 -->
                <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
                <!-- ↓ 错误状态：给出重试按钮 -->
                <div v-else-if="error" class="empty">
                  <div class="empty-icon"><Icon name="alert" /></div>
                  <div class="empty-title">{{ t('ef.loadError') }}</div>
                  <div class="empty-text">{{ error }}</div>
                  <button class="btn btn-primary btn-sm mt-8" @click="loadNext">{{ t('ef.retry') }}</button>
                </div>
                <!-- ↓ 空状态：题库被管理员清空时出现 -->
                <div v-else-if="!question" class="empty">
                  <div class="empty-icon"><Icon name="book" /></div>
                  <div class="empty-title">{{ t('ef.empty') }}</div>
                  <div class="empty-text">{{ t('ef.emptyHint') }}</div>
                </div>
                <!-- ↓ 正常题目 -->
                <template v-else>
                  <!-- ↓ 题型 / 主题 / 难度 / 预测成功率 -->
                  <div class="row" style="gap:8px;flex-wrap:wrap;">
                    <span class="badge badge-accent">{{ typeLabel(question.type, locale) }}</span>
                    <span class="badge">{{ topicLabel(question.topic, locale) }}</span>
                    <span class="badge badge-warning">{{ levelLabel(question.level, locale) }}</span>
                    <span class="badge badge-info">{{ t('ef.predicted') }} {{ pct(predicted) }}</span>
                  </div>

                  <!-- ↓ 难度计：三格 + 进度条，让难度可视化 -->
                  <div class="mt-16">
                    <div class="row between">
                      <span class="faint small">{{ t('ef.difficulty') }}</span>
                      <span class="small strong">{{ levelLabel(question.level, locale) }}</span>
                    </div>
                    <div class="bar mt-8" style="height:8px;">
                      <div class="bar-fill" :style="{ width: levelWidth + '%' }"></div>
                    </div>
                    <div class="row" style="gap:6px;margin-top:8px;">
                      <span v-for="n in 3" :key="n" class="badge" :class="n <= question.level ? 'badge-accent' : ''">{{ n }}</span>
                      <span class="faint small" style="margin-left:6px;">θ {{ masteryTheta }}</span>
                    </div>
                  </div>

                  <!-- ↓ 题干 -->
                  <p class="mt-16" style="font-size:15px;line-height:1.65;margin-bottom:0;">{{ stem }}</p>

                  <!-- ↓ 选择题：A/B/C/D 按钮，选中后高亮 -->
                  <div v-if="question.type === 'mcq'" class="stack mt-16" style="gap:8px;">
                    <button
                      v-for="(opt, index) in question.options"
                      :key="opt.key"
                      class="nav-item"
                      :class="{ active: selected === index }"
                      style="width:100%;justify-content:flex-start;text-align:left;"
                      @click="selectOption(index)">
                      <span class="badge" :class="selected === index ? 'badge-accent' : ''">{{ opt.key }}</span>
                      <span>{{ locale === 'zh' ? opt.text_zh : opt.text_en }}</span>
                    </button>
                  </div>

                  <!-- ↓ 填空题：单行输入，Enter 直接提交 -->
                  <div v-else-if="question.type === 'fill'" class="field mt-16">
                    <label class="label">{{ t('ef.yourAnswer') }}</label>
                    <input
                      class="input"
                      v-model="fillAnswer"
                      :placeholder="question.placeholder[locale] || question.placeholder.en"
                      :disabled="!!result"
                      @keydown.enter.prevent="submit">
                  </div>

                  <!-- ↓ 编程题：多行代码输入 + 评分提示 -->
                  <div v-else class="field mt-16">
                    <label class="label">{{ t('ef.yourCode') }}</label>
                    <textarea
                      class="textarea mono"
                      rows="8"
                      spellcheck="false"
                      v-model="codeAnswer"
                      :placeholder="question.placeholder[locale] || question.placeholder.en"
                      :disabled="!!result"></textarea>
                    <div class="hint">{{ t('ef.codeHint') }}</div>
                  </div>

                  <!-- ↓ 提示：按需展开，避免一上来就给答案 -->
                  <div v-if="showHint && question.hint.en" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="badge badge-warning" style="margin-bottom:6px;">{{ t('ef.hint') }}</div>
                      <p class="small" style="margin:0;">{{ locale === 'zh' ? question.hint.zh : question.hint.en }}</p>
                    </div>
                  </div>

                  <!-- ↓ 操作行：提示 / 提交 -->
                  <div class="row between mt-16">
                    <button class="btn btn-ghost btn-sm" :disabled="!question.hint.en" @click="showHint = !showHint">
                      <Icon name="spark" :size="14" /> {{ showHint ? t('ef.hideHint') : t('ef.showHint') }}
                    </button>
                    <button class="btn btn-primary" :disabled="!answerReady || submitting || !!result" @click="submit">
                      <span v-if="submitting" class="btn-spinner"></span>
                      <Icon v-else name="check" :size="15" />
                      <span>{{ result ? t('ef.submitted') : t('ef.submit') }}</span>
                    </button>
                  </div>

                  <!-- ↓ 判分反馈与标准解析 -->
                  <div v-if="result" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body">
                      <div class="row between">
                        <span class="badge" :class="result.correct ? 'badge-success' : 'badge-danger'">
                          {{ result.correct ? t('ef.correct') : t('ef.incorrect') }}
                        </span>
                        <span class="mono small">{{ t('ef.score') }} {{ pct(result.score) }}</span>
                      </div>
                      <!-- ↓ 答错时展示正确答案 -->
                      <p v-if="!result.correct" class="small mt-8" style="margin-bottom:0;">
                        <span class="faint">{{ t('ef.correctAnswer') }}: </span>
                        <span class="strong">{{ correctAnswerText }}</span>
                      </p>
                      <!-- ↓ 编程题评分要点逐项打勾 -->
                      <div v-if="result.rubric && result.rubric.length" class="mt-16">
                        <div class="label">{{ t('ef.rubric') }}</div>
                        <div v-for="(item, i) in result.rubric" :key="i" class="row" style="align-items:flex-start;gap:8px;">
                          <span class="badge" :class="item.matched ? 'badge-success' : 'badge-danger'">{{ item.matched ? '✓' : '×' }}</span>
                          <span class="small">{{ locale === 'zh' ? item.zh : item.en }}</span>
                        </div>
                      </div>
                      <!-- ↓ 标准解析 -->
                      <div class="label mt-16">{{ t('ef.explanation') }}</div>
                      <p class="small" style="margin:0;">{{ explanationText }}</p>
                      <!-- ↓ 编程题参考答案 -->
                      <div v-if="result.reference_code" class="mt-16">
                        <div class="label">{{ t('ef.reference') }}</div>
                        <pre class="code">{{ result.reference_code }}</pre>
                      </div>
                      <!-- ↓ 离线知识库证据 -->
                      <div v-if="result.knowledge && result.knowledge.length" class="mt-16">
                        <div class="label">{{ t('ef.knowledge') }}</div>
                        <ul class="small muted" style="padding-left:18px;margin:0;">
                          <li v-for="(k, i) in result.knowledge" :key="i">{{ k }}</li>
                        </ul>
                      </div>
                      <!-- ↓ 能力值变化 + 下一题 -->
                      <div class="row between mt-16">
                        <span class="faint small mono">θ {{ result.theta_before }} → {{ result.theta_after }}</span>
                        <button class="btn btn-primary" @click="nextQuestion">
                          <Icon name="play" :size="14" /> {{ t('ef.nextQuestion') }}
                        </button>
                      </div>
                    </div>
                  </div>
                </template>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：掌握度画像与曲线 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ef.mastery') }}</div>
                <span class="badge badge-accent">{{ t('ef.modelTag') }}</span>
              </div>
              <div class="card-body">
                <div class="stat-label">{{ t('ef.masteryScore') }}</div>
                <div class="stat-value">{{ pct(masteryScore) }}</div>
                <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(masteryScore), background: AIP.accent() }"></div></div>
                <div class="row mt-16" style="flex-wrap:wrap;">
                  <span class="badge badge-accent">{{ bandLabel(mastery.band, locale) }}</span>
                  <span class="badge">{{ clusterLabel(mastery.cluster, locale) }}</span>
                  <span class="badge badge-info">{{ t('ef.streak') }} {{ mastery.streak }}</span>
                </div>
                <!-- ↓ 四档概率条：展示 MLP 的软分类结果 -->
                <div class="mt-16">
                  <div v-for="(band, index) in bandLabels" :key="index" class="row between" style="margin-bottom:4px;">
                    <span class="faint small">{{ band[locale] || band.en }}</span>
                    <span class="mono small">{{ pct(probAt(index)) }}</span>
                  </div>
                </div>
                <div class="divider"></div>
                <div class="kv"><span class="faint">{{ t('ef.accuracy') }}</span><span class="mono">{{ pct(mastery.accuracy) }}</span></div>
                <div class="kv"><span class="faint">{{ t('ef.attempts') }}</span><span class="mono">{{ mastery.attempts }}</span></div>
                <div class="kv"><span class="faint">{{ t('ef.theta') }}</span><span class="mono">{{ masteryTheta }}</span></div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ef.masteryChart') }}</div>
                <span class="badge">{{ t('ef.last30') }}</span>
              </div>
              <div class="card-body">
                <div v-if="stats && stats.trend && stats.trend.length" ref="chart" class="chart"></div>
                <div v-else class="muted small center" style="padding:32px 0;">{{ t('ef.masteryChartEmpty') }}</div>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,
                topics: TOPICS,
                bandLabels: BAND_LABELS,
                topic: "",
                loading: false,
                error: "",
                question: null,
                selected: -1,
                fillAnswer: "",
                codeAnswer: "",
                submitting: false,
                result: null,
                showHint: false,
                stats: null,
                mastery: {
                    attempts: 0,
                    correct: 0,
                    accuracy: 0,
                    theta: 0,
                    band: 0,
                    streak: 0,
                    cluster: "steady",
                    probs: {},
                },
                predicted: 0,
                startedAt: 0,
                chart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前界面语言。
            locale() {
                // ↓ 从平台状态读取。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↓ 复用平台 t。
                return window.AIP.t;
            },
            // ↓ 当前题干：按语言取，缺失时回退英文。
            stem() {
                // ↓ 无题目时返回空串。
                if (!this.question) return "";
                // ↓ 按语言取。
                return this.question.stem[this.locale] || this.question.stem.en;
            },
            // ↓ 难度计宽度：等级 / 3。
            levelWidth() {
                // ↓ 无题目时为 0。
                if (!this.question) return 0;
                // ↓ 百分比。
                return Math.round((this.question.level / 3) * 100);
            },
            // ↓ 答案是否就绪：驱动提交按钮的禁用状态。
            answerReady() {
                // ↓ 无题目不可提交。
                if (!this.question || this.result) return false;
                // ↓ 选择题必须选中一项。
                if (this.question.type === "mcq") return this.selected >= 0;
                // ↓ 填空题非空。
                if (this.question.type === "fill") return this.fillAnswer.trim().length > 0;
                // ↓ 编程题非空。
                return this.codeAnswer.trim().length > 0;
            },
            // ↓ 掌握度分数（来自后端 MLP 的期望等级）。
            masteryScore() {
                // ↓ 画像中的 mastery_score 是 0..1。
                return Number(this.mastery.mastery_score) || 0;
            },
            // ↓ theta 展示保留两位小数。
            masteryTheta() {
                // ↓ 转数字后格式化。
                return (Number(this.mastery.theta) || 0).toFixed(2);
            },
            // ↓ 判分后的正确答案文本：按语言选择中英。
            correctAnswerText() {
                // ↓ 无结果时为空。
                if (!this.result) return "";
                // ↓ 中文优先使用中文字段。
                if (this.locale === "zh") return this.result.correct_answer_zh || this.result.correct_answer || "";
                // ↓ 英文。
                return this.result.correct_answer || "";
            },
            // ↓ 解析文本：按语言取。
            explanationText() {
                // ↓ 无结果为空。
                if (!this.result || !this.result.explanation) return "";
                // ↓ 按语言取，回退英文。
                return this.result.explanation[this.locale] || this.result.explanation.en || "";
            },
        },
        // ↓ 挂载：读取来自错题本的“重练主题”，加载统计与第一题。
        mounted() {
            // ↓ 重练主题由错题本写入全局变量。
            const pending = window.__efTopic || "";
            // ↓ 读取后立即清空，避免下次进入时误用。
            window.__efTopic = "";
            // ↓ 有主题则填入下拉框。
            if (pending) this.topic = pending;
            // ↓ 加载统计。
            this.loadStats();
            // ↓ 加载题目。
            this.loadNext();
        },
        // ↓ 卸载：释放 ECharts 实例，避免内存泄漏。
        beforeUnmount() {
            // ↓ 存在则销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 把辅助函数暴露给模板。
            typeLabel: typeLabel,
            // ↓ 主题名称。
            topicLabel: topicLabel,
            // ↓ 难度名称。
            levelLabel: levelLabel,
            // ↓ 掌握度名称。
            bandLabel: bandLabel,
            // ↓ 画像名称。
            clusterLabel: clusterLabel,
            // ↓ 百分比格式化。
            pct: pct,
            // ↓ 取某个等级的概率：后端以字符串键返回。
            probAt(index) {
                // ↓ 概率对象可能为空。
                const probs = this.mastery.probs || {};
                // ↓ 读取字符串键。
                return Number(probs[String(index)]) || 0;
            },
            // ↓ 加载学习统计（用于掌握度曲线）。
            async loadStats() {
                // ↓ try 包裹，统计失败不影响做题。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/exercise/stats");
                    // ↓ 保存统计。
                    this.stats = data;
                    // ↓ 保存最新画像。
                    if (data.mastery) this.mastery = data.mastery;
                    // ↓ 下一帧渲染图表。
                    this.$nextTick(this.renderChart);
                } catch (err) {
                    // ↓ 统计失败只提示，不阻断练习。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 加载下一题。
            async loadNext() {
                // ↓ 防重复点击。
                if (this.loading) return;
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 清空上一题状态。
                this.result = null;
                // ↓ 清空选择。
                this.selected = -1;
                // ↓ 清空填空。
                this.fillAnswer = "";
                // ↓ 清空代码。
                this.codeAnswer = "";
                // ↓ 收起提示。
                this.showHint = false;
                // ↓ try 包裹请求。
                try {
                    // ↓ 拼接主题查询参数。
                    const query = this.topic ? ("?topic=" + encodeURIComponent(this.topic)) : "";
                    // ↓ 请求下一题。
                    const data = await window.AIP.api.get("/api/domain/exercise/next" + query);
                    // ↓ 保存题目。
                    this.question = data.question;
                    // ↓ 保存预测成功率。
                    this.predicted = data.predicted_success;
                    // ↓ 保存画像。
                    this.mastery = data.mastery;
                    // ↓ 记录开始时间，用于计算作答耗时。
                    this.startedAt = Date.now();
                } catch (err) {
                    // ↓ 保存错误文案，模板显示重试按钮。
                    this.error = err.message;
                    // ↓ 清空题目。
                    this.question = null;
                } finally {
                    // ↓ 结束加载态。
                    this.loading = false;
                }
            },
            // ↓ 选择题选中某一项。
            selectOption(index) {
                // ↓ 已提交后锁定选项。
                if (this.result) return;
                // ↓ 记录下标。
                this.selected = index;
            },
            // ↓ 提交答案。
            async submit() {
                // ↓ 未就绪或正在提交时忽略。
                if (!this.answerReady || this.submitting || !this.question) return;
                // ↓ 进入提交态。
                this.submitting = true;
                // ↓ 计算耗时（秒）。
                const elapsed = Math.max(1, Math.round((Date.now() - this.startedAt) / 1000));
                // ↓ 根据题型组织答案：选择题传展示下标，其余传文本。
                let answer = this.codeAnswer;
                // ↓ 选择题。
                if (this.question.type === "mcq") answer = this.selected;
                // ↓ 填空题。
                else if (this.question.type === "fill") answer = this.fillAnswer;
                // ↓ try 包裹请求。
                try {
                    // ↓ 提交。
                    const data = await window.AIP.api.post("/api/domain/exercise/submit", {
                        question_id: this.question.id,
                        variant_seed: this.question.variant_seed,
                        answer: answer,
                        time_spent: elapsed,
                    });
                    // ↓ 保存判分结果。
                    this.result = data;
                    // ↓ 更新画像。
                    this.mastery = data.mastery;
                    // ↓ 刷新统计与曲线。
                    this.loadStats();
                    // ↓ 提示。
                    window.AIP.toast(data.correct ? window.AIP.t("ef.correctToast") : window.AIP.t("ef.incorrectToast"), data.correct ? "success" : "info");
                } catch (err) {
                    // ↓ 失败提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束提交态。
                    this.submitting = false;
                }
            },
            // ↓ 进入下一题。
            nextQuestion() {
                // ↓ 清空结果。
                this.result = null;
                // ↓ 重新出题。
                this.loadNext();
            },
            // ↓ 渲染掌握度折线图。
            renderChart() {
                // ↓ 需要容器与数据。
                if (!this.$refs.chart || !this.stats || !this.stats.trend || !this.stats.trend.length) return;
                // ↓ 趋势数据。
                const rows = this.stats.trend;
                // ↓ 横轴标签。
                const labels = rows.map(function (row) {
                    return shortDate(row.created_at);
                });
                // ↓ 掌握度百分比序列。
                const masterySeries = rows.map(function (row) {
                    return Math.round((Number(row.mastery) || 0) * 100);
                });
                // ↓ 难度序列（用于观察自适应难度是否上升）。
                const levelSeries = rows.map(function (row) {
                    return Number(row.level) || 1;
                });
                // ↓ 图表配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {show: true, top: 0, textStyle: {fontSize: 11, color: "#64748b"}},
                    grid: {left: 36, right: 14, top: 34, bottom: 24},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        axisLine: {lineStyle: {color: "#e2e8f0"}}
                    },
                    yAxis: [
                        {
                            type: "value",
                            min: 0,
                            max: 100,
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        {type: "value", min: 1, max: 3, show: false},
                    ],
                    series: [
                        {
                            name: window.AIP.t("ef.masteryLine"),
                            type: "line",
                            smooth: true,
                            symbolSize: 6,
                            data: masterySeries,
                            itemStyle: {color: window.AIP.accent()},
                            areaStyle: {color: window.AIP.accent(), opacity: 0.12},
                        },
                        {
                            name: window.AIP.t("ef.difficultyLine"),
                            type: "line",
                            step: "end",
                            yAxisIndex: 1,
                            symbolSize: 4,
                            data: levelSeries,
                            itemStyle: {color: "#94a3b8"},
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建新实例。
                this.chart = window.AIP.chart(this.$refs.chart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、Error book：错题本
       ------------------------------------------------------------------ */
    const ErrorBookView = {
        // ↓ 组件名。
        name: "ExerciseErrorBook",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ef.errorsTitle') }}</h1>
            <p class="page-sub">{{ t('ef.errorsSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 状态筛选 -->
        <div class="row mb-16" style="gap:8px;">
          <button class="btn btn-sm" :class="status === 'all' ? 'btn-primary' : 'btn-ghost'" @click="setStatus('all')">
            {{ t('ef.filterAll') }} ({{ counts.open + counts.resolved }})
          </button>
          <button class="btn btn-sm" :class="status === 'open' ? 'btn-primary' : 'btn-ghost'" @click="setStatus('open')">
            {{ t('ef.filterOpen') }} ({{ counts.open }})
          </button>
          <button class="btn btn-sm" :class="status === 'resolved' ? 'btn-primary' : 'btn-ghost'" @click="setStatus('resolved')">
            {{ t('ef.filterResolved') }} ({{ counts.resolved }})
          </button>
        </div>

        <section class="card">
          <div class="card-body flush">
            <!-- ↓ 加载状态 -->
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <!-- ↓ 空状态 -->
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="check" /></div>
              <div class="empty-title">{{ t('ef.errorsEmpty') }}</div>
              <div class="empty-text">{{ t('ef.errorsEmptyHint') }}</div>
            </div>
            <!-- ↓ 错题表格 -->
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('ef.question') }}</th>
                    <th>{{ t('ef.topic') }}</th>
                    <th>{{ t('ef.level') }}</th>
                    <th>{{ t('ef.timesWrong') }}</th>
                    <th>{{ t('ef.correctAnswer') }}</th>
                    <th>{{ t('common.status') }}</th>
                    <th>{{ t('ef.lastSeen') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="small" style="max-width:340px;">{{ locale === 'zh' ? item.stem_zh : item.stem_en }}</div>
                      <div class="faint small mono">{{ item.question_id }}</div>
                    </td>
                    <td><span class="badge">{{ topicLabel(item.topic, locale) }}</span></td>
                    <td><span class="badge badge-warning">{{ levelLabel(item.level, locale) }}</span></td>
                    <td class="mono">{{ item.times_wrong }}</td>
                    <td class="small">{{ locale === 'zh' ? (item.correct_answer_zh || item.correct_answer) : item.correct_answer }}</td>
                    <td>
                      <span class="badge" :class="item.resolved ? 'badge-success' : 'badge-danger'">
                        {{ item.resolved ? t('ef.resolved') : t('ef.open') }}
                      </span>
                    </td>
                    <td class="faint small nowrap">{{ fmtDate(item.last_seen_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-primary" @click="retry(item)">{{ t('ef.retry') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="toggle(item)">{{ item.resolved ? t('ef.reopen') : t('ef.resolve') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                status: "open",
                items: [],
                counts: {open: 0, resolved: 0},
                loading: false,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 读取平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台函数。
                return window.AIP.t;
            },
        },
        // ↓ 挂载即加载。
        mounted() {
            // ↓ 加载错题。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 辅助函数。
            topicLabel: topicLabel,
            // ↓ 难度名称。
            levelLabel: levelLabel,
            // ↓ 时间格式化。
            fmtDate() {
                // ↓ 复用平台实现。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 切换筛选状态。
            setStatus(status) {
                // ↓ 保存。
                this.status = status;
                // ↓ 重新加载。
                this.load();
            },
            // ↓ 加载错题本。
            async load() {
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求，带状态过滤。
                    const data = await window.AIP.api.get("/api/domain/exercise/errors?status=" + encodeURIComponent(this.status));
                    // ↓ 保存条目。
                    this.items = data.items || [];
                    // ↓ 保存计数。
                    this.counts = data.counts || {open: 0, resolved: 0};
                } catch (err) {
                    // ↓ 失败提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载态。
                    this.loading = false;
                }
            },
            // ↓ 重练：跳到练习页并带上主题。
            retry(item) {
                // ↓ 写入全局提示，PracticeView 挂载时读取。
                window.__efTopic = item.topic;
                // ↓ 跳转。
                window.AIP.go("generator");
            },
            // ↓ 切换解决状态。
            async toggle(item) {
                // ↓ 请求。
                try {
                    // ↓ 发送目标状态。
                    await window.AIP.api.post("/api/domain/exercise/errors/" + item.id + "/resolve", {resolved: !item.resolved});
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.saved"), "success");
                    // ↓ 刷新列表。
                    this.load();
                } catch (err) {
                    // ↓ 失败提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、Progress：学习进度
       ------------------------------------------------------------------ */
    const ProgressView = {
        // ↓ 组件名。
        name: "ExerciseProgress",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ef.progressTitle') }}</h1>
            <p class="page-sub">{{ t('ef.progressSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
        <!-- ↓ 错误状态 -->
        <div v-else-if="error" class="empty">
          <div class="empty-icon"><Icon name="alert" /></div>
          <div class="empty-title">{{ t('ef.loadError') }}</div>
          <div class="empty-text">{{ error }}</div>
        </div>
        <!-- ↓ 正常内容 -->
        <template v-else-if="stats">
          <!-- ↓ 四个统计卡片 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('ef.attempts') }}</div>
              <div class="stat-value">{{ stats.totals.attempts }}</div>
              <div class="stat-foot">{{ t('ef.correctCount') }} {{ stats.totals.correct }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ef.accuracy') }}</div>
              <div class="stat-value">{{ pct(stats.totals.accuracy) }}</div>
              <div class="stat-foot">{{ t('ef.streak') }} {{ stats.totals.streak }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ef.masteryScore') }}</div>
              <div class="stat-value">{{ pct(stats.mastery.mastery_score) }}</div>
              <div class="stat-foot">{{ bandLabel(stats.mastery.band, locale) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ef.timeSpent') }}</div>
              <div class="stat-value">{{ minutes }}</div>
              <div class="stat-foot">{{ t('ef.minutes') }}</div>
            </div>
          </div>

          <!-- ↓ 两张图表 -->
          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ef.trend') }}</div>
                <span class="badge">{{ t('ef.last30') }}</span>
              </div>
              <div class="card-body">
                <div v-if="stats.trend.length" ref="trend" class="chart"></div>
                <div v-else class="muted small center" style="padding:40px 0;">{{ t('ef.noData') }}</div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ef.byTopic') }}</div></div>
              <div class="card-body">
                <div v-if="stats.by_topic.length" ref="topics" class="chart"></div>
                <div v-else class="muted small center" style="padding:40px 0;">{{ t('ef.noData') }}</div>
              </div>
            </section>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 分难度表 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ef.byLevel') }}</div></div>
              <div class="card-body flush">
                <div v-if="stats.by_level.length === 0" class="empty">
                  <div class="empty-title">{{ t('ef.noData') }}</div>
                </div>
                <table v-else class="table">
                  <thead>
                    <tr><th>{{ t('ef.level') }}</th><th>{{ t('ef.attempts') }}</th><th>{{ t('ef.correctCount') }}</th><th>{{ t('ef.accuracy') }}</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in stats.by_level" :key="row.level">
                      <td><span class="badge badge-warning">{{ levelLabel(row.level, locale) }}</span></td>
                      <td class="mono">{{ row.attempts }}</td>
                      <td class="mono">{{ row.correct }}</td>
                      <td class="mono">{{ pct(row.accuracy) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
            <!-- ↓ 分题型表 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ef.byType') }}</div></div>
              <div class="card-body flush">
                <div v-if="stats.by_type.length === 0" class="empty">
                  <div class="empty-title">{{ t('ef.noData') }}</div>
                </div>
                <table v-else class="table">
                  <thead>
                    <tr><th>{{ t('ef.type') }}</th><th>{{ t('ef.attempts') }}</th><th>{{ t('ef.correctCount') }}</th><th>{{ t('ef.accuracy') }}</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in stats.by_type" :key="row.type">
                      <td><span class="badge">{{ typeLabel(row.type, locale) }}</span></td>
                      <td class="mono">{{ row.attempts }}</td>
                      <td class="mono">{{ row.correct }}</td>
                      <td class="mono">{{ pct(row.accuracy) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <!-- ↓ 模型卡片 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ef.modelCard') }}</div>
              <span class="badge badge-accent">{{ t('ef.offline') }}</span>
            </div>
            <div class="card-body">
              <div class="grid grid-4">
                <div class="stat-card">
                  <div class="stat-label">{{ t('ef.mlpAcc') }}</div>
                  <div class="stat-value" style="font-size:22px;">{{ pct(model.mastery ? model.mastery.accuracy : 0) }}</div>
                  <div class="stat-foot">{{ model.mastery ? model.mastery.samples : 0 }} {{ t('ef.samples') }}</div>
                </div>
                <div class="stat-card">
                  <div class="stat-label">{{ t('ef.irtBrier') }}</div>
                  <div class="stat-value" style="font-size:22px;">{{ model.irt ? model.irt.brier : 0 }}</div>
                  <div class="stat-foot">{{ t('ef.lowerBetter') }}</div>
                </div>
                <div class="stat-card">
                  <div class="stat-label">{{ t('ef.treeAcc') }}</div>
                  <div class="stat-value" style="font-size:22px;">{{ pct(model.routing ? model.routing.accuracy : 0) }}</div>
                  <div class="stat-foot">{{ model.routing ? model.routing.samples : 0 }} {{ t('ef.samples') }}</div>
                </div>
                <div class="stat-card">
                  <div class="stat-label">{{ t('ef.kmeansInertia') }}</div>
                  <div class="stat-value" style="font-size:22px;">{{ model.clusters ? model.clusters.inertia : 0 }}</div>
                  <div class="stat-foot">{{ clusterSizes }}</div>
                </div>
              </div>
              <p class="hint mt-16" style="margin-bottom:0;">{{ t('ef.modelNote') }}</p>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                loading: true,
                error: "",
                stats: null,
                model: {},
                trendChart: null,
                topicChart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台函数。
                return window.AIP.t;
            },
            // ↓ 学习时长（分钟）。
            minutes() {
                // ↓ 无统计时为 0。
                if (!this.stats) return 0;
                // ↓ 秒转分钟并四舍五入。
                return Math.max(0, Math.round((Number(this.stats.totals.time_spent) || 0) / 60));
            },
            // ↓ 聚类规模文本。
            clusterSizes() {
                // ↓ 取得聚类指标。
                const clusters = this.model.clusters || {};
                // ↓ 没有规模数据时返回占位。
                if (!clusters.sizes) return "—";
                // ↓ 拼接成 631 / 659 / 1110。
                return clusters.sizes.join(" / ");
            },
        },
        // ↓ 挂载即加载。
        mounted() {
            // ↓ 加载统计。
            this.load();
        },
        // ↓ 卸载：释放图表。
        beforeUnmount() {
            // ↓ 趋势图。
            if (this.trendChart) this.trendChart.dispose();
            // ↓ 主题图。
            if (this.topicChart) this.topicChart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 辅助函数。
            pct: pct,
            // ↓ 难度名称。
            levelLabel: levelLabel,
            // ↓ 题型名称。
            typeLabel: typeLabel,
            // ↓ 掌握度名称。
            bandLabel: bandLabel,
            // ↓ 加载统计。
            async load() {
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/exercise/stats");
                    // ↓ 保存统计。
                    this.stats = data;
                    // ↓ 保存模型指标。
                    this.model = data.model || {};
                    // ↓ 下一帧绘制图表。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 保存错误并提示。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载态。
                    this.loading = false;
                }
            },
            // ↓ 绘制两张图表。
            renderCharts() {
                // ↓ 没有统计直接返回。
                if (!this.stats) return;
                // ↓ 趋势图容器存在且有数据时才绘制。
                if (this.$refs.trend && this.stats.trend.length) {
                    // ↓ 行数据。
                    const rows = this.stats.trend;
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "axis"},
                        legend: {top: 0, textStyle: {fontSize: 11, color: "#64748b"}},
                        grid: {left: 36, right: 14, top: 34, bottom: 24},
                        xAxis: {
                            type: "category", data: rows.map(function (r) {
                                return shortDate(r.created_at);
                            }), axisLabel: {fontSize: 10, color: "#94a3b8"}
                        },
                        yAxis: {
                            type: "value",
                            min: 0,
                            max: 100,
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        series: [
                            {
                                name: window.AIP.t("ef.masteryLine"),
                                type: "line",
                                smooth: true,
                                data: rows.map(function (r) {
                                    return Math.round((Number(r.mastery) || 0) * 100);
                                }),
                                itemStyle: {color: window.AIP.accent()},
                                areaStyle: {color: window.AIP.accent(), opacity: 0.12},
                            },
                            {
                                name: window.AIP.t("ef.accuracyLine"),
                                type: "line",
                                smooth: true,
                                data: rows.map(function (r) {
                                    return r.correct ? 100 : 0;
                                }),
                                itemStyle: {color: "#10b981"},
                            },
                        ],
                    };
                    // ↓ 销毁旧实例。
                    if (this.trendChart) this.trendChart.dispose();
                    // ↓ 创建。
                    this.trendChart = window.AIP.chart(this.$refs.trend, option);
                }
                // ↓ 主题正确率柱状图。
                if (this.$refs.topics && this.stats.by_topic.length) {
                    // ↓ 行数据。
                    const rows = this.stats.by_topic;
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "axis"},
                        grid: {left: 36, right: 14, top: 20, bottom: 40},
                        xAxis: {
                            type: "category", data: rows.map(function (r) {
                                return topicLabel(r.topic, window.AIP.state.locale);
                            }), axisLabel: {fontSize: 10, color: "#94a3b8", interval: 0, rotate: 18}
                        },
                        yAxis: {
                            type: "value",
                            min: 0,
                            max: 100,
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        series: [{
                            type: "bar",
                            barMaxWidth: 26,
                            data: rows.map(function (r) {
                                return Math.round((Number(r.accuracy) || 0) * 100);
                            }),
                            itemStyle: {color: window.AIP.accent(), borderRadius: [4, 4, 0, 0]},
                        }],
                    };
                    // ↓ 销毁旧实例。
                    if (this.topicChart) this.topicChart.dispose();
                    // ↓ 创建。
                    this.topicChart = window.AIP.chart(this.$refs.topics, option);
                }
            },
        },
    };

    // ↓ 空白表单：集中初始化，避免每次手写字段遗漏（放在组件外，避免 data 阶段依赖 methods）。
    function blankForm() {
        // ↓ 返回初始对象。
        return {
            type: "mcq",
            topic: "cnn",
            level: 2,
            stem_en: "",
            stem_zh: "",
            options_en: "",
            options_zh: "",
            answer_letter: "A",
            fill_answer: "",
            reference_code: "",
            rubric_keywords: "",
            rubric_en: "",
            rubric_zh: "",
            explanation_en: "",
            explanation_zh: "",
            hint_en: "",
            hint_zh: "",
        };
    }

    /* ------------------------------------------------------------------
       五、Question bank：管理端题库
       ------------------------------------------------------------------ */
    const BankView = {
        // ↓ 组件名。
        name: "ExerciseBank",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ef.bankTitle') }}</h1>
            <p class="page-sub">{{ t('ef.bankSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-primary" @click="openAdd"><Icon name="plus" :size="15" /> {{ t('ef.addQuestion') }}</button>
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 概览卡片 -->
        <div class="grid grid-4" v-if="summary">
          <div class="card stat-card">
            <div class="stat-label">{{ t('ef.totalQuestions') }}</div>
            <div class="stat-value">{{ summary.total }}</div>
            <div class="stat-foot">{{ t('ef.seedAndAdmin') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ef.byType') }}</div>
            <div class="stat-value" style="font-size:18px;">{{ typeCounts }}</div>
            <div class="stat-foot">{{ t('ef.mcqFillCode') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ef.byLevel') }}</div>
            <div class="stat-value" style="font-size:18px;">{{ levelCounts }}</div>
            <div class="stat-foot">1 / 2 / 3</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ef.attempts') }}</div>
            <div class="stat-value">{{ summary.attempts }}</div>
            <div class="stat-foot">{{ t('ef.acrossStudents') }}</div>
          </div>
        </div>

        <!-- ↓ 搜索与筛选 -->
        <section class="card mt-16">
          <div class="card-body">
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('ef.search') }}</label>
                <input class="input" v-model="q" :placeholder="t('ef.searchPlaceholder')" @keydown.enter="load">
              </div>
              <div class="field">
                <label class="label">{{ t('ef.type') }}</label>
                <select class="select" v-model="type" @change="load">
                  <option value="">{{ t('ef.allTypes') }}</option>
                  <option v-for="item in typeOptions" :key="item.value" :value="item.value">{{ item.label[locale] || item.label.en }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('ef.topic') }}</label>
                <select class="select" v-model="topic" @change="load">
                  <option value="">{{ t('ef.allTopics') }}</option>
                  <option v-for="item in topics" :key="item.value" :value="item.value">{{ item.label[locale] || item.label.en }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">&nbsp;</label>
                <div class="row">
                  <button class="btn btn-primary" @click="load">{{ t('common.search') }}</button>
                  <button class="btn btn-ghost" @click="resetFilters">{{ t('ef.reset') }}</button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 题库表格 -->
        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="database" /></div>
              <div class="empty-title">{{ t('ef.bankEmpty') }}</div>
              <div class="empty-text">{{ t('ef.bankEmptyHint') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('ef.question') }}</th>
                    <th>{{ t('ef.type') }}</th>
                    <th>{{ t('ef.topic') }}</th>
                    <th>{{ t('ef.level') }}</th>
                    <th>{{ t('ef.answer') }}</th>
                    <th>{{ t('ef.usage') }}</th>
                    <th>{{ t('ef.source') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="small" style="max-width:320px;">{{ locale === 'zh' ? item.stem_zh : item.stem_en }}</div>
                      <div class="faint small mono">{{ item.id }}</div>
                    </td>
                    <td><span class="badge badge-accent">{{ typeLabel(item.type, locale) }}</span></td>
                    <td><span class="badge">{{ topicLabel(item.topic, locale) }}</span></td>
                    <td><span class="badge badge-warning">{{ levelLabel(item.level, locale) }}</span></td>
                    <td class="small" style="max-width:180px;">{{ locale === 'zh' ? (item.answer_zh || item.answer) : item.answer }}</td>
                    <td class="mono small">{{ item.attempts }} · {{ pct(item.accuracy) }}</td>
                    <td><span class="badge" :class="item.source === 'admin' ? 'badge-info' : ''">{{ item.source === 'admin' ? t('ef.adminSource') : t('ef.seedSource') }}</span></td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="openDetail(item)">{{ t('ef.detail') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="detail = null">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ locale === 'zh' ? detail.stem_zh : detail.stem_en }}</div>
              <button class="icon-btn" @click="detail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="kv"><span class="faint">{{ t('ef.id') }}</span><span class="mono">{{ detail.id }}</span></div>
              <div class="kv"><span class="faint">{{ t('ef.type') }}</span><span>{{ typeLabel(detail.type, locale) }}</span></div>
              <div class="kv"><span class="faint">{{ t('ef.topic') }}</span><span>{{ topicLabel(detail.topic, locale) }}</span></div>
              <div class="kv"><span class="faint">{{ t('ef.level') }}</span><span>{{ levelLabel(detail.level, locale) }} (b={{ detail.b }})</span></div>
              <div class="kv"><span class="faint">{{ t('ef.answer') }}</span><span>{{ locale === 'zh' ? (detail.answer_zh || detail.answer) : detail.answer }}</span></div>
              <div class="kv"><span class="faint">{{ t('ef.usage') }}</span><span>{{ detail.attempts }} · {{ pct(detail.accuracy) }}</span></div>
              <div class="kv"><span class="faint">{{ t('common.createdAt') }}</span><span>{{ fmtDate(detail.created_at) }}</span></div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="detail = null">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>

        <!-- ↓ 新增题目弹窗 -->
        <div v-if="formOpen" class="modal-mask" @click.self="closeAdd">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('ef.addTitle') }}</div>
              <button class="icon-btn" @click="closeAdd"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="form-row">
                <div class="field">
                  <label class="label">{{ t('ef.type') }}</label>
                  <select class="select" v-model="form.type">
                    <option v-for="item in typeOptions" :key="item.value" :value="item.value">{{ item.label[locale] || item.label.en }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.topic') }}</label>
                  <select class="select" v-model="form.topic">
                    <option v-for="item in topics" :key="item.value" :value="item.value">{{ item.label[locale] || item.label.en }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.level') }}</label>
                  <select class="select" v-model.number="form.level">
                    <option :value="1">{{ levelLabel(1, locale) }}</option>
                    <option :value="2">{{ levelLabel(2, locale) }}</option>
                    <option :value="3">{{ levelLabel(3, locale) }}</option>
                  </select>
                </div>
              </div>
              <div class="field">
                <label class="label">{{ t('ef.stemEn') }}</label>
                <textarea class="textarea" rows="2" v-model="form.stem_en"></textarea>
              </div>
              <div class="field">
                <label class="label">{{ t('ef.stemZh') }}</label>
                <textarea class="textarea" rows="2" v-model="form.stem_zh"></textarea>
              </div>

              <!-- ↓ 选择题专属字段 -->
              <template v-if="form.type === 'mcq'">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('ef.optionsEn') }}</label>
                    <textarea class="textarea" rows="4" v-model="form.options_en" :placeholder="t('ef.optionsHint')"></textarea>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ef.optionsZh') }}</label>
                    <textarea class="textarea" rows="4" v-model="form.options_zh" :placeholder="t('ef.optionsHint')"></textarea>
                  </div>
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.answerLetter') }}</label>
                  <input class="input" v-model="form.answer_letter" maxlength="1" placeholder="A">
                </div>
              </template>

              <!-- ↓ 填空题专属字段 -->
              <div v-else-if="form.type === 'fill'" class="field">
                <label class="label">{{ t('ef.answersHint') }}</label>
                <input class="input" v-model="form.fill_answer" placeholder="hidden | hidden state">
              </div>

              <!-- ↓ 编程题专属字段 -->
              <template v-else>
                <div class="field">
                  <label class="label">{{ t('ef.referenceCode') }}</label>
                  <textarea class="textarea mono" rows="5" v-model="form.reference_code"></textarea>
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.rubricKeywords') }}</label>
                  <input class="input" v-model="form.rubric_keywords" placeholder="Conv2d | ReLU | MaxPool2d">
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.rubricEn') }}</label>
                  <input class="input" v-model="form.rubric_en" placeholder="Uses Conv2d | Applies ReLU | Pools">
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.rubricZh') }}</label>
                  <input class="input" v-model="form.rubric_zh" placeholder="使用 Conv2d | 使用 ReLU | 池化">
                </div>
              </template>

              <div class="form-row">
                <div class="field">
                  <label class="label">{{ t('ef.explanationEn') }}</label>
                  <textarea class="textarea" rows="3" v-model="form.explanation_en"></textarea>
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.explanationZh') }}</label>
                  <textarea class="textarea" rows="3" v-model="form.explanation_zh"></textarea>
                </div>
              </div>
              <div class="form-row">
                <div class="field">
                  <label class="label">{{ t('ef.hintEn') }}</label>
                  <input class="input" v-model="form.hint_en">
                </div>
                <div class="field">
                  <label class="label">{{ t('ef.hintZh') }}</label>
                  <input class="input" v-model="form.hint_zh">
                </div>
              </div>
              <p class="hint">{{ t('ef.addHint') }}</p>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" :disabled="saving" @click="closeAdd">{{ t('common.cancel') }}</button>
              <button class="btn btn-primary" :disabled="saving" @click="save">
                <span v-if="saving" class="btn-spinner"></span>
                <span>{{ t('common.save') }}</span>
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
                topics: TOPICS,
                typeOptions: [
                    {value: "mcq", label: TYPE_LABELS.mcq},
                    {value: "fill", label: TYPE_LABELS.fill},
                    {value: "code", label: TYPE_LABELS.code},
                ],
                q: "",
                type: "",
                topic: "",
                items: [],
                summary: null,
                loading: false,
                detail: null,
                formOpen: false,
                saving: false,
                form: blankForm(),
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台函数。
                return window.AIP.t;
            },
            // ↓ 各题型数量文本。
            typeCounts() {
                // ↓ 无概览时占位。
                if (!this.summary) return "—";
                // ↓ 取值，缺失补 0。
                const data = this.summary.by_type || {};
                // ↓ 拼接。
                return (data.mcq || 0) + " / " + (data.fill || 0) + " / " + (data.code || 0);
            },
            // ↓ 各难度数量文本。
            levelCounts() {
                // ↓ 无概览时占位。
                if (!this.summary) return "—";
                // ↓ 取值。
                const data = this.summary.by_level || {};
                // ↓ 拼接。
                return (data["1"] || 0) + " / " + (data["2"] || 0) + " / " + (data["3"] || 0);
            },
        },
        // ↓ 挂载即加载。
        mounted() {
            // ↓ 加载题库。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 辅助函数。
            pct: pct,
            // ↓ 题型名称。
            typeLabel: typeLabel,
            // ↓ 主题名称。
            topicLabel: topicLabel,
            // ↓ 难度名称。
            levelLabel: levelLabel,
            // ↓ 时间格式化。
            fmtDate() {
                // ↓ 复用平台实现。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 空白表单：复用模块级函数，保证 data 与重置时字段一致。
            emptyForm() {
                // ↓ 返回新对象，避免多次编辑共享同一引用。
                return blankForm();
            },
            // ↓ 加载题库。
            async load() {
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 构造查询参数。
                    const params = [];
                    // ↓ 关键词。
                    if (this.q.trim()) params.push("q=" + encodeURIComponent(this.q.trim()));
                    // ↓ 题型。
                    if (this.type) params.push("type=" + encodeURIComponent(this.type));
                    // ↓ 主题。
                    if (this.topic) params.push("topic=" + encodeURIComponent(this.topic));
                    // ↓ 拼接。
                    const query = params.length ? ("?" + params.join("&")) : "";
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/exercise/bank" + query);
                    // ↓ 保存条目。
                    this.items = data.items || [];
                    // ↓ 保存概览。
                    this.summary = data.summary || null;
                } catch (err) {
                    // ↓ 失败提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载态。
                    this.loading = false;
                }
            },
            // ↓ 重置筛选。
            resetFilters() {
                // ↓ 清空关键词。
                this.q = "";
                // ↓ 清空题型。
                this.type = "";
                // ↓ 清空主题。
                this.topic = "";
                // ↓ 重新加载。
                this.load();
            },
            // ↓ 打开详情。
            openDetail(item) {
                // ↓ 保存条目，模板渲染弹窗。
                this.detail = item;
            },
            // ↓ 打开新增表单。
            openAdd() {
                // ↓ 重置表单。
                this.form = this.emptyForm();
                // ↓ 打开弹窗。
                this.formOpen = true;
            },
            // ↓ 关闭新增表单。
            closeAdd() {
                // ↓ 保存中禁止关闭，避免请求被中断后状态不一致。
                if (this.saving) return;
                // ↓ 关闭。
                this.formOpen = false;
            },
            // ↓ 提交新增。
            async save() {
                // ↓ 防重复。
                if (this.saving) return;
                // ↓ 本地校验必填项。
                if (!this.form.stem_en.trim() || !this.form.explanation_en.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ef.required"), "error");
                    // ↓ 中止。
                    return;
                }
                // ↓ 进入保存态。
                this.saving = true;
                // ↓ 组装请求体。
                const body = {
                    type: this.form.type,
                    topic: this.form.topic,
                    level: this.form.level,
                    stem_en: this.form.stem_en,
                    stem_zh: this.form.stem_zh,
                    explanation_en: this.form.explanation_en,
                    explanation_zh: this.form.explanation_zh,
                    hint_en: this.form.hint_en,
                    hint_zh: this.form.hint_zh,
                };
                // ↓ 选择题：选项按行拆分，答案取字母。
                if (this.form.type === "mcq") {
                    // ↓ 英文选项。
                    body.options_en = this.form.options_en.split("\n").map(function (s) {
                        return s.trim();
                    }).filter(Boolean);
                    // ↓ 中文选项。
                    body.options_zh = this.form.options_zh.split("\n").map(function (s) {
                        return s.trim();
                    }).filter(Boolean);
                    // ↓ 答案字母转大写。
                    body.answer = this.form.answer_letter.trim().toUpperCase();
                    // ↓ 填空题：多个答案用竖线分隔。
                } else if (this.form.type === "fill") {
                    // ↓ 答案。
                    body.answer = this.form.fill_answer;
                    // ↓ 编程题：参考答案与评分关键词。
                } else {
                    // ↓ 参考答案。
                    body.reference_code = this.form.reference_code;
                    // ↓ 关键词。
                    body.rubric_keywords = this.form.rubric_keywords;
                    // ↓ 英文要点。
                    body.rubric_en = this.form.rubric_en;
                    // ↓ 中文要点。
                    body.rubric_zh = this.form.rubric_zh;
                }
                // ↓ try 包裹请求。
                try {
                    // ↓ 提交。
                    await window.AIP.api.post("/api/domain/exercise/bank", body);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ef.saved"), "success");
                    // ↓ 关闭弹窗。
                    this.formOpen = false;
                    // ↓ 刷新列表。
                    this.load();
                } catch (err) {
                    // ↓ 失败提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束保存态。
                    this.saving = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入练习页。
        home: "generator",
        // ↓ 视图列表；管理端题库只对 admin 显示。
        views: [
            {
                key: "generator",
                icon: "spark",
                label: {en: "Practice", zh: "自适应练习"},
                roles: ["user", "admin"],
                component: PracticeView
            },
            {
                key: "errors",
                icon: "alert",
                label: {en: "Error book", zh: "错题本"},
                roles: ["user", "admin"],
                component: ErrorBookView
            },
            {
                key: "progress",
                icon: "chart",
                label: {en: "Progress", zh: "学习进度"},
                roles: ["user", "admin"],
                component: ProgressView
            },
            {
                key: "bank",
                icon: "database",
                label: {en: "Question bank", zh: "题库管理"},
                roles: ["admin"],
                component: BankView
            },
        ],
        // ↓ 项目文案：英文为默认，中文逐条对应。
        i18n: {
            en: {
                "ef.title": "Adaptive exercise practice",
                "ef.subtitle": "A small neural network estimates your mastery, an IRT model picks the difficulty, and every answer comes with a standard explanation.",
                "ef.practice": "Today's question",
                "ef.autoTopic": "Auto (all topics)",
                "ef.newQuestion": "New question",
                "ef.loadError": "Could not load the question",
                "ef.retry": "Try again",
                "ef.empty": "No question available",
                "ef.emptyHint": "The question bank is empty. An administrator can add questions in the bank page.",
                "ef.difficulty": "Difficulty",
                "ef.predicted": "Predicted success",
                "ef.mastery": "Mastery profile",
                "ef.modelTag": "MLP + IRT",
                "ef.masteryScore": "Mastery score",
                "ef.band": "Level",
                "ef.cluster": "Learner type",
                "ef.theta": "Ability theta",
                "ef.streak": "Streak",
                "ef.accuracy": "Accuracy",
                "ef.attempts": "Attempts",
                "ef.masteryChart": "Mastery over time",
                "ef.masteryChartEmpty": "Answer a few questions to see your mastery curve.",
                "ef.last30": "Last 30 attempts",
                "ef.masteryLine": "Mastery",
                "ef.difficultyLine": "Difficulty",
                "ef.accuracyLine": "Correct",
                "ef.type": "Type",
                "ef.topic": "Topic",
                "ef.level": "Level",
                "ef.yourAnswer": "Your answer",
                "ef.yourCode": "Your code",
                "ef.codeHint": "The rubric checks key concepts; partial credit is possible.",
                "ef.hint": "Hint",
                "ef.showHint": "Show hint",
                "ef.hideHint": "Hide hint",
                "ef.submit": "Submit answer",
                "ef.submitted": "Answer submitted",
                "ef.correct": "Correct",
                "ef.incorrect": "Incorrect",
                "ef.score": "Score",
                "ef.correctAnswer": "Correct answer",
                "ef.explanation": "Explanation",
                "ef.reference": "Reference solution",
                "ef.rubric": "Grading rubric",
                "ef.knowledge": "Related notes",
                "ef.nextQuestion": "Next question",
                "ef.correctToast": "Correct. The next question will be slightly harder.",
                "ef.incorrectToast": "Not correct yet. Read the explanation, then try the next one.",
                "ef.errorsTitle": "Error book",
                "ef.errorsSub": "Every wrong answer is collected here. Retry a topic or mark an item resolved once you understand it.",
                "ef.filterAll": "All",
                "ef.filterOpen": "Open",
                "ef.filterResolved": "Resolved",
                "ef.question": "Question",
                "ef.timesWrong": "Wrong",
                "ef.status": "Status",
                "ef.lastSeen": "Last seen",
                "ef.resolve": "Mark resolved",
                "ef.reopen": "Reopen",
                "ef.resolved": "Resolved",
                "ef.open": "Open",
                "ef.errorsEmpty": "The error book is empty",
                "ef.errorsEmptyHint": "Wrong answers appear here automatically. Keep going.",
                "ef.progressTitle": "Learning progress",
                "ef.progressSub": "Mastery, accuracy and topic coverage from your own practice history.",
                "ef.correctCount": "Correct",
                "ef.timeSpent": "Time spent",
                "ef.minutes": "minutes",
                "ef.trend": "Mastery and correctness trend",
                "ef.byTopic": "Accuracy by topic",
                "ef.byLevel": "By difficulty",
                "ef.byType": "By question type",
                "ef.noData": "No data yet",
                "ef.modelCard": "Model card",
                "ef.offline": "Offline",
                "ef.mlpAcc": "Mastery MLP accuracy",
                "ef.irtBrier": "IRT Brier score",
                "ef.treeAcc": "Routing tree accuracy",
                "ef.kmeansInertia": "K-Means inertia",
                "ef.samples": "samples",
                "ef.lowerBetter": "Lower is better",
                "ef.modelNote": "All four models are trained offline with fixed seeds from synthetic IRT data. The mastery network classifies four ability bands, the logistic model predicts item success, the decision tree routes difficulty, and K-Means clusters learner profiles.",
                "ef.bankTitle": "Question bank",
                "ef.bankSub": "Inspect the deep-learning question bank, its usage and add new items for students.",
                "ef.totalQuestions": "Questions",
                "ef.seedAndAdmin": "Seeded and admin items",
                "ef.mcqFillCode": "MCQ / fill / code",
                "ef.acrossStudents": "Across all students",
                "ef.search": "Search",
                "ef.searchPlaceholder": "Search the English or Chinese stem…",
                "ef.allTypes": "All types",
                "ef.allTopics": "All topics",
                "ef.reset": "Reset",
                "ef.addQuestion": "Add question",
                "ef.addTitle": "Add a question",
                "ef.bankEmpty": "No questions found",
                "ef.bankEmptyHint": "Change the filters or add a new question.",
                "ef.answer": "Answer",
                "ef.usage": "Usage",
                "ef.source": "Source",
                "ef.seedSource": "Seed",
                "ef.adminSource": "Admin",
                "ef.detail": "Details",
                "ef.id": "ID",
                "ef.stemEn": "Stem (English)",
                "ef.stemZh": "Stem (Chinese)",
                "ef.optionsEn": "Options (English, one per line)",
                "ef.optionsZh": "Options (Chinese, one per line)",
                "ef.optionsHint": "One option per line",
                "ef.answerLetter": "Correct option letter",
                "ef.answersHint": "Accepted answers, separated by |",
                "ef.referenceCode": "Reference code",
                "ef.rubricKeywords": "Rubric keywords (separated by |)",
                "ef.rubricEn": "Rubric checks (English, separated by |)",
                "ef.rubricZh": "Rubric checks (Chinese, separated by |)",
                "ef.explanationEn": "Explanation (English)",
                "ef.explanationZh": "Explanation (Chinese)",
                "ef.hintEn": "Hint (English)",
                "ef.hintZh": "Hint (Chinese)",
                "ef.addHint": "Difficulty is mapped to the IRT parameter b (-1 / 0 / +1). The new question joins the adaptive pool immediately.",
                "ef.required": "English stem and explanation are required.",
                "ef.saved": "Question added to the bank.",
            },
            zh: {
                "ef.title": "自适应习题练习",
                "ef.subtitle": "小型神经网络估计你的掌握度，IRT 模型选择难度，每道题都附带标准解析。",
                "ef.practice": "当前题目",
                "ef.autoTopic": "自动（全部主题）",
                "ef.newQuestion": "换一题",
                "ef.loadError": "题目加载失败",
                "ef.retry": "重试",
                "ef.empty": "暂时没有可用题目",
                "ef.emptyHint": "题库为空，管理员可以在题库管理页新增题目。",
                "ef.difficulty": "难度",
                "ef.predicted": "预测成功率",
                "ef.mastery": "掌握度画像",
                "ef.modelTag": "MLP + IRT",
                "ef.masteryScore": "掌握度分数",
                "ef.band": "水平",
                "ef.cluster": "学习画像",
                "ef.theta": "能力值 theta",
                "ef.streak": "连对",
                "ef.accuracy": "正确率",
                "ef.attempts": "练习次数",
                "ef.masteryChart": "掌握度曲线",
                "ef.masteryChartEmpty": "先做几道题，这里会出现掌握度曲线。",
                "ef.last30": "最近 30 次",
                "ef.masteryLine": "掌握度",
                "ef.difficultyLine": "难度",
                "ef.accuracyLine": "是否答对",
                "ef.type": "题型",
                "ef.topic": "主题",
                "ef.level": "难度",
                "ef.yourAnswer": "你的答案",
                "ef.yourCode": "你的代码",
                "ef.codeHint": "评分要点检查关键概念，可以拿到部分分。",
                "ef.hint": "提示",
                "ef.showHint": "显示提示",
                "ef.hideHint": "收起提示",
                "ef.submit": "提交答案",
                "ef.submitted": "已提交",
                "ef.correct": "回答正确",
                "ef.incorrect": "回答错误",
                "ef.score": "得分",
                "ef.correctAnswer": "正确答案",
                "ef.explanation": "标准解析",
                "ef.reference": "参考答案",
                "ef.rubric": "评分要点",
                "ef.knowledge": "相关知识",
                "ef.nextQuestion": "下一题",
                "ef.correctToast": "答对了，下一题会稍微提高难度。",
                "ef.incorrectToast": "还没答对，读完解析再试下一题。",
                "ef.errorsTitle": "错题本",
                "ef.errorsSub": "所有答错的题都会自动收集到这里；可以重练同一主题，理解后标记为已解决。",
                "ef.filterAll": "全部",
                "ef.filterOpen": "未解决",
                "ef.filterResolved": "已解决",
                "ef.question": "题目",
                "ef.timesWrong": "答错次数",
                "ef.status": "状态",
                "ef.lastSeen": "最近答错",
                "ef.resolve": "标记已解决",
                "ef.reopen": "重新打开",
                "ef.resolved": "已解决",
                "ef.open": "未解决",
                "ef.errorsEmpty": "错题本是空的",
                "ef.errorsEmptyHint": "答错的题会自动出现在这里，继续练习吧。",
                "ef.progressTitle": "学习进度",
                "ef.progressSub": "根据你自己的练习记录，展示掌握度、正确率与主题覆盖情况。",
                "ef.correctCount": "正确数",
                "ef.timeSpent": "学习时长",
                "ef.minutes": "分钟",
                "ef.trend": "掌握度与正确率趋势",
                "ef.byTopic": "各主题正确率",
                "ef.byLevel": "按难度统计",
                "ef.byType": "按题型统计",
                "ef.noData": "暂无数据",
                "ef.modelCard": "模型卡片",
                "ef.offline": "离线运行",
                "ef.mlpAcc": "掌握度 MLP 准确率",
                "ef.irtBrier": "IRT Brier 分数",
                "ef.treeAcc": "难度路由树准确率",
                "ef.kmeansInertia": "K-Means 惯性",
                "ef.samples": "条样本",
                "ef.lowerBetter": "越低越好",
                "ef.modelNote": "四个模型都在构建阶段用固定随机种子从合成 IRT 数据训练：MLP 区分四档能力，逻辑回归预测题目成功率，决策树路由难度，K-Means 聚类学习画像。",
                "ef.bankTitle": "题库管理",
                "ef.bankSub": "查看深度学习题库的规模与使用情况，并为学生新增题目。",
                "ef.totalQuestions": "题目总数",
                "ef.seedAndAdmin": "种子题与管理端新增",
                "ef.mcqFillCode": "选择 / 填空 / 编程",
                "ef.acrossStudents": "全体学生累计作答",
                "ef.search": "搜索",
                "ef.searchPlaceholder": "搜索英文或中文题干…",
                "ef.allTypes": "全部题型",
                "ef.allTopics": "全部主题",
                "ef.reset": "重置",
                "ef.addQuestion": "新增题目",
                "ef.addTitle": "新增题目",
                "ef.bankEmpty": "没有找到题目",
                "ef.bankEmptyHint": "调整筛选条件，或新增一道题目。",
                "ef.answer": "答案",
                "ef.usage": "使用情况",
                "ef.source": "来源",
                "ef.seedSource": "种子",
                "ef.adminSource": "管理端",
                "ef.detail": "详情",
                "ef.id": "编号",
                "ef.stemEn": "题干（英文）",
                "ef.stemZh": "题干（中文）",
                "ef.optionsEn": "选项（英文，每行一个）",
                "ef.optionsZh": "选项（中文，每行一个）",
                "ef.optionsHint": "每行一个选项",
                "ef.answerLetter": "正确选项字母",
                "ef.answersHint": "可接受答案，用 | 分隔",
                "ef.referenceCode": "参考答案代码",
                "ef.rubricKeywords": "评分关键词（用 | 分隔）",
                "ef.rubricEn": "评分要点（英文，用 | 分隔）",
                "ef.rubricZh": "评分要点（中文，用 | 分隔）",
                "ef.explanationEn": "标准解析（英文）",
                "ef.explanationZh": "标准解析（中文）",
                "ef.hintEn": "提示（英文）",
                "ef.hintZh": "提示（中文）",
                "ef.addHint": "难度会映射为 IRT 参数 b（-1 / 0 / +1），新题会立即进入自适应出题池。",
                "ef.required": "英文题干与英文解析为必填项。",
                "ef.saved": "题目已加入题库。",
            },
        },
    };
})();
