/* ==========================================================================
   pages.js —— 智能分诊导诊系统（TriageGo）的业务页面

   四个视图：
   1. TriageView      分诊台：症状表单、红旗警示、带置信度的科室卡片、排队估计；
   2. DepartmentBoard 科室负载看板：负载条、候诊时间、刷新；
   3. VisitGuide      就诊指南：可勾选清单、科室说明、红旗速查；
   4. HistoryView     历史记录：列表、筛选、详情弹窗、删除。

   平台能力通过 window.AIP 访问；该对象由 shell.js 在运行时创建。
   所有文案走 i18n（en / zh），默认英文；日期与数字复用平台格式化函数。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误、未声明变量会尽早暴露。

    /* ------------------------------------------------------------------
       一、通用辅助
       ------------------------------------------------------------------ */

    // ↓ 按当前语言取科室名。
    function deptName(item, locale) {
        // ↓ 中文取 name_zh，英文取 name_en；缺失时退回 id。
        return locale === "zh" ? (item.name_zh || item.name || item.id) : (item.name_en || item.name || item.id);
    }

    // ↓ 红旗严重度 → 平台徽标样式。
    function flagBadge(severity) {
        // ↓ critical 用危险色，其余用警告色。
        return severity === "critical" ? "badge-danger" : "badge-warning";
    }

    // ↓ 排队状态 → 平台徽标样式。
    function queueBadge(status) {
        // ↓ 低负载绿色。
        if (status === "low") return "badge-success";
        // ↓ 中等用强调色。
        if (status === "moderate") return "badge-info";
        // ↓ 高负载橙色。
        if (status === "high") return "badge-warning";
        // ↓ 饱和红色。
        return "badge-danger";
    }

    // ↓ 排队状态 → i18n key。
    function queueKey(status) {
        // ↓ 映射表。
        const map = {
            low: "tg.statusLow",
            moderate: "tg.statusModerate",
            high: "tg.statusHigh",
            saturated: "tg.statusSaturated"
        };
        // ↓ 未知状态按中等处理。
        return map[status] || "tg.statusModerate";
    }

    // ↓ 严重度 → i18n key。
    function severityKey(severity) {
        // ↓ 映射表。
        const map = {mild: "tg.sevMild", moderate: "tg.sevModerate", severe: "tg.sevSevere"};
        // ↓ 返回。
        return map[severity] || "tg.sevModerate";
    }

    // ↓ 年龄组 → i18n key。
    function ageKey(age) {
        // ↓ 映射表。
        const map = {child: "tg.ageChild", teen: "tg.ageTeen", adult: "tg.ageAdult", senior: "tg.ageSenior"};
        // ↓ 返回。
        return map[age] || "tg.ageAdult";
    }

    // ↓ 把概率转成整数百分比。
    function pct(value) {
        // ↓ 防御空值。
        if (value === null || value === undefined) return 0;
        // ↓ 四舍五入。
        return Math.round(Number(value) * 100);
    }

    /* ------------------------------------------------------------------
       二、分诊台
       ------------------------------------------------------------------ */
    const TriageView = {
        // ↓ 组件名，便于 Vue 调试工具识别。
        name: "TriageView",
        // ↓ 模板：左表单、右结果。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、离线徽标、模型准确率 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tg.title') }}</h1>
            <p class="page-sub">{{ t('tg.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('tg.offline') }}</span>
            <span class="badge" v-if="model">{{ t('tg.modelAcc') }} {{ pct(model.accuracy) }}%</span>
            <button class="btn btn-ghost" @click="reset" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('tg.newTriage') }}
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：输入表单 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tg.formTitle') }}</div>
                <span class="badge">{{ t('tg.privacy') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 症状输入 -->
                <div class="field">
                  <label class="label">{{ t('tg.symptoms') }}</label>
                  <textarea class="textarea" v-model="symptoms" rows="7" :placeholder="t('tg.symptomsPlaceholder')" :disabled="loading"></textarea>
                  <div class="hint">{{ t('tg.symptomsHint') }}</div>
                </div>

                <!-- ↓ 三个结构化输入：病程 / 严重度 / 年龄组 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('tg.duration') }}</label>
                    <select class="select" v-model.number="durationDays" :disabled="loading">
                      <option v-for="opt in durationOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('tg.severity') }}</label>
                    <select class="select" v-model="severity" :disabled="loading">
                      <option value="mild">{{ t('tg.sevMild') }}</option>
                      <option value="moderate">{{ t('tg.sevModerate') }}</option>
                      <option value="severe">{{ t('tg.sevSevere') }}</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('tg.ageGroup') }}</label>
                    <select class="select" v-model="ageGroup" :disabled="loading">
                      <option value="child">{{ t('tg.ageChild') }}</option>
                      <option value="teen">{{ t('tg.ageTeen') }}</option>
                      <option value="adult">{{ t('tg.ageAdult') }}</option>
                      <option value="senior">{{ t('tg.ageSenior') }}</option>
                    </select>
                  </div>
                </div>

                <!-- ↓ 示例病例：一键填充，便于演示 -->
                <div class="field">
                  <label class="label">{{ t('tg.samples') }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <button v-for="sample in samples" :key="sample.key" class="chip" :style="sampleStyle(sample)" @click="loadSample(sample)" :disabled="loading">
                      {{ locale === 'zh' ? sample.label_zh : sample.label_en }}
                    </button>
                    <span v-if="samples.length === 0" class="faint small">{{ t('tg.noSamples') }}</span>
                  </div>
                </div>

                <!-- ↓ 提交 / 清空 -->
                <div class="row between" style="margin-top:6px;">
                  <span class="hint">{{ t('tg.disclaimerShort') }}</span>
                  <div class="row">
                    <button class="btn btn-ghost" @click="clearForm" :disabled="loading">{{ t('tg.clear') }}</button>
                    <button class="btn btn-primary" @click="submit" :disabled="loading || !symptoms.trim()">
                      <span v-if="loading" class="btn-spinner"></span>
                      <Icon v-else name="spark" :size="15" />
                      <span>{{ loading ? t('tg.analyzing') : t('tg.submit') }}</span>
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 算法说明卡：让老师快速理解系统如何工作 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tg.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.9;">
                  <li>{{ t('tg.step1') }}</li>
                  <li>{{ t('tg.step2') }}</li>
                  <li>{{ t('tg.step3') }}</li>
                  <li>{{ t('tg.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果 -->
          <div class="stack">
            <!-- ↓ 加载状态 -->
            <div v-if="loading" class="card">
              <div class="card-body" style="padding:48px 24px;">
                <div class="center">
                  <div class="btn-spinner" style="margin:0 auto 12px;"></div>
                  <div class="muted small">{{ t('tg.analyzing') }}</div>
                </div>
              </div>
            </div>

            <!-- ↓ 错误状态 -->
            <div v-else-if="error" class="card">
              <div class="card-body" style="padding:36px 24px;">
                <div class="empty">
                  <div class="empty-icon"><Icon name="alert" /></div>
                  <div class="empty-title">{{ t('tg.errorTitle') }}</div>
                  <div class="empty-text">{{ error }}</div>
                  <button class="btn btn-primary" @click="submit">{{ t('tg.retry') }}</button>
                </div>
              </div>
            </div>

            <!-- ↓ 空状态 -->
            <div v-else-if="!result" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="activity" :size="26" /></div>
                <div class="empty-title">{{ t('tg.emptyTitle') }}</div>
                <div class="empty-text">{{ t('tg.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap;">
                  <span class="badge">TF-IDF</span>
                  <span class="badge">MLP</span>
                  <span class="badge">M/M/c queue</span>
                  <span class="badge">Red-flag rules</span>
                </div>
              </div>
            </div>

            <!-- ↓ 有结果 -->
            <template v-else>
              <!-- ↓ 红旗警示：危重红色，需尽快处理黄色 -->
              <section v-if="result.emergency.active || result.emergency.urgent_count > 0" class="card" :style="emergencyStyle">
                <div class="card-body">
                  <div class="row" style="align-items:flex-start;">
                    <div class="empty-icon" style="width:38px;height:38px;background:rgba(255,255,255,0.18);color:#fff;flex-shrink:0;">
                      <Icon name="alert" :size="20" />
                    </div>
                    <div style="flex:1;">
                      <div class="strong" style="color:#fff;font-size:15px;">
                        {{ result.emergency.active ? t('tg.emergencyTitle') : t('tg.urgentTitle') }}
                      </div>
                      <p class="small" style="color:rgba(255,255,255,0.92);margin:4px 0 0;">
                        {{ locale === 'zh' ? result.emergency.message_zh : result.emergency.message_en }}
                      </p>
                      <div class="stack" style="gap:8px;margin-top:10px;">
                        <div v-for="flag in result.red_flags" :key="flag.id" style="background:rgba(255,255,255,0.14);border-radius:10px;padding:9px 11px;">
                          <div class="row" style="gap:6px;align-items:center;">
                            <span class="badge" style="background:rgba(255,255,255,0.22);color:#fff;">{{ flag.severity }}</span>
                            <span class="small strong" style="color:#fff;">{{ locale === 'zh' ? flag.label_zh : flag.label_en }}</span>
                          </div>
                          <div class="small" style="color:rgba(255,255,255,0.88);margin-top:4px;">{{ locale === 'zh' ? flag.advice_zh : flag.advice_en }}</div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 首推科室：置信度、解释、排队 -->
              <section class="card" v-if="result.recommended">
                <div class="card-head">
                  <div class="card-title">{{ t('tg.recommended') }}</div>
                  <div class="row" style="gap:6px;">
                    <span class="badge badge-accent">{{ t('tg.confidence') }} {{ pct(result.recommended.probability) }}%</span>
                    <span v-if="result.recommended.override" class="badge badge-danger">{{ t('tg.override') }}</span>
                  </div>
                </div>
                <div class="card-body">
                  <div class="between" style="align-items:flex-start;">
                    <div>
                      <div style="font-size:24px;font-weight:650;letter-spacing:-0.01em;">{{ deptName(result.recommended) }}</div>
                      <div class="muted small" style="margin-top:4px;">{{ locale === 'zh' ? result.recommended.description_zh : result.recommended.description_en }}</div>
                      <div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap;">
                        <span class="badge">{{ t('tg.floorLabel') }} {{ locale === 'zh' ? result.recommended.floor_zh : result.recommended.floor_en }}</span>
                        <span class="badge">{{ t('tg.hoursLabel') }} {{ result.recommended.hours }}</span>
                      </div>
                    </div>
                    <div class="right" style="min-width:120px;">
                      <div class="stat-label">{{ t('tg.queueEstimate') }}</div>
                      <div class="stat-value" style="font-size:30px;">{{ Math.round(result.recommended.queue.wait_minutes) }}<span class="small faint"> {{ t('tg.min') }}</span></div>
                      <div class="faint small">{{ t('tg.p90') }} {{ Math.round(result.recommended.queue.wait_p90_minutes) }} {{ t('tg.min') }}</div>
                    </div>
                  </div>

                  <!-- ↓ 置信度条 -->
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(result.recommended.probability) + '%' }"></div></div>

                  <!-- ↓ 命中词解释 -->
                  <div style="margin-top:14px;">
                    <div class="label">{{ t('tg.matchedTerms') }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:6px;" v-if="result.recommended.matched_terms.length">
                      <span v-for="term in result.recommended.matched_terms" :key="term" class="chip" style="border-color:var(--accent);color:var(--accent);">{{ term }}</span>
                    </div>
                    <div v-else class="muted small">{{ t('tg.noMatch') }}</div>
                  </div>

                  <!-- ↓ 排队细节 -->
                  <div class="grid grid-4 mt-16" style="gap:10px;">
                    <div class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="stat-label">{{ t('tg.waitingNow') }}</div>
                        <div class="strong">{{ result.recommended.queue.waiting }}</div>
                      </div>
                    </div>
                    <div class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="stat-label">{{ t('tg.utilization') }}</div>
                        <div class="strong">{{ pct(result.recommended.queue.utilization) }}%</div>
                      </div>
                    </div>
                    <div class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="stat-label">{{ t('tg.doctors') }}</div>
                        <div class="strong">{{ result.recommended.queue.doctors }}</div>
                      </div>
                    </div>
                    <div class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="stat-label">{{ t('tg.status') }}</div>
                        <div><span class="badge" :class="queueBadge(result.recommended.queue.status)">{{ t(queueKey(result.recommended.queue.status)) }}</span></div>
                      </div>
                    </div>
                  </div>

                  <!-- ↓ 解释文案 -->
                  <p class="muted small mt-16" style="margin-bottom:0;">{{ locale === 'zh' ? result.recommended.explanation_zh : result.recommended.explanation_en }}</p>
                  <p v-if="result.recommended.override" class="small mt-8" style="margin-bottom:0;color:var(--danger);">{{ t('tg.overrideNote') }}</p>
                </div>
              </section>

              <!-- ↓ 概率图 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tg.probChart') }}</div>
                  <span class="badge">{{ t('tg.topSix') }}</span>
                </div>
                <div class="card-body">
                  <div ref="probChart" class="chart sm"></div>
                </div>
              </section>

              <!-- ↓ 完整排序 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tg.ranked') }}</div>
                  <button class="btn btn-sm btn-ghost" @click="showAll = !showAll">
                    <Icon :name="showAll ? 'x' : 'grid'" :size="14" /> {{ showAll ? t('tg.showLess') : t('tg.showAll') }}
                  </button>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:10px;">
                    <div v-for="(item, index) in visibleRanked" :key="item.department" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between" style="align-items:flex-start;">
                          <div class="row" style="align-items:flex-start;">
                            <span class="badge" style="font-family:var(--font-mono);">{{ index + 1 }}</span>
                            <div>
                              <div class="strong">{{ deptName(item) }}</div>
                              <div class="faint small">{{ locale === 'zh' ? item.floor_zh : item.floor_en }} · {{ item.hours }}</div>
                            </div>
                          </div>
                          <div class="right">
                            <div class="mono small">{{ pct(item.probability) }}%</div>
                            <div class="faint small">{{ Math.round(item.queue.wait_minutes) }} {{ t('tg.min') }}</div>
                          </div>
                        </div>
                        <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(item.probability) + '%', background: index === 0 ? 'var(--accent)' : 'var(--faint)' }"></div></div>
                        <div class="row" style="flex-wrap:wrap;gap:5px;margin-top:8px;" v-if="item.matched_terms.length">
                          <span v-for="term in item.matched_terms.slice(0, 6)" :key="term" class="chip" style="font-size:11px;">{{ term }}</span>
                        </div>
                        <div v-else class="faint small" style="margin-top:6px;">{{ t('tg.noMatch') }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 知识库检索依据 -->
              <section class="card" v-if="result.evidence.length">
                <div class="card-head">
                  <div class="card-title">{{ t('tg.evidence') }}</div>
                  <span class="badge">{{ result.model.kind }}</span>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:8px;">
                    <div v-for="(hit, index) in result.evidence" :key="index" class="row" style="align-items:flex-start;">
                      <span class="badge" style="font-family:var(--font-mono);">{{ hit.score }}</span>
                      <p class="small muted" style="margin:0;">{{ hit.text }}</p>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 模型假设与免责声明 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('tg.assumptions') }}</div></div>
                <div class="card-body">
                  <p class="muted small" style="margin:0;">{{ locale === 'zh' ? result.assumptions.zh : result.assumptions.en }}</p>
                  <div class="divider"></div>
                  <p class="small" style="margin:0;color:var(--danger);">{{ locale === 'zh' ? result.disclaimer.zh : result.disclaimer.en }}</p>
                  <p class="faint small mt-8" style="margin-bottom:0;">{{ t('tg.disclaimer') }}</p>
                </div>
              </section>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,          // ↑ 平台门面，模板与脚本都通过它访问能力。
                symptoms: "",             // ↑ 症状自由文本。
                durationDays: 3,          // ↑ 病程天数，默认 3 天。
                severity: "moderate",     // ↑ 严重度。
                ageGroup: "adult",        // ↑ 年龄组。
                samples: [],              // ↑ 示例病例。
                model: null,              // ↑ 模型指标。
                result: null,             // ↑ 最近一次分诊结果。
                loading: false,           // ↑ 请求进行中。
                error: "",                // ↑ 错误信息。
                showAll: false,           // ↑ 是否展示全部 12 个科室。
                chart: null,              // ↑ ECharts 实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言（响应式）。
            locale() {
                // ↑ 从平台状态读取。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↑ 返回平台翻译函数。
                return window.AIP.t;
            },
            // ↓ 病程下拉选项：值是天数，文案随语言变化。
            durationOptions() {
                // ↓ 选项定义。
                return [
                    {value: 0, label: window.AIP.t("tg.durationToday")},
                    {value: 1, label: window.AIP.t("tg.duration1")},
                    {value: 2, label: window.AIP.t("tg.duration2")},
                    {value: 3, label: window.AIP.t("tg.duration3")},
                    {value: 7, label: window.AIP.t("tg.duration7")},
                    {value: 14, label: window.AIP.t("tg.duration14")},
                    {value: 30, label: window.AIP.t("tg.duration30")},
                ];
            },
            // ↓ 当前展示的科室数量。
            visibleRanked() {
                // ↓ 没有结果返回空数组。
                if (!this.result || !this.result.ranked) return [];
                // ↓ 全部或前 5。
                return this.showAll ? this.result.ranked : this.result.ranked.slice(0, 5);
            },
            // ↓ 红旗卡的背景样式。
            emergencyStyle() {
                // ↓ 危重用红色渐变，需尽快用琥珀色。
                const critical = this.result && this.result.emergency && this.result.emergency.active;
                // ↓ 返回内联样式。
                return critical
                    ? {background: "linear-gradient(135deg, #b91c1c, #991b1b)", border: "1px solid #7f1d1d"}
                    : {background: "linear-gradient(135deg, #b45309, #92400e)", border: "1px solid #78350f"};
            },
        },
        // ↓ 挂载：预加载示例与模型信息。
        mounted() {
            // ↓ 示例病例。
            window.AIP.api.get("/api/domain/samples").then((data) => {
                // ↑ 保存列表。
                this.samples = data.items || [];
            }).catch(() => {
            });
            // ↓ 模型指标（用于页头徽标）。
            window.AIP.api.get("/api/domain/model").then((data) => {
                // ↑ 保存。
                this.model = data;
            }).catch(() => {
            });
        },
        // ↓ 语言切换后重绘图表，保证轴标签同步。
        watch: {
            locale() {
                // ↓ 有结果时重绘。
                if (this.result) this.$nextTick(this.renderChart);
            },
        },
        // ↓ 卸载时释放图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 销毁 ECharts。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板中使用的辅助函数。
            deptName(item) {
                // ↑ 调用全局函数并传入当前语言。
                return deptName(item, this.locale);
            },
            // ↓ 百分比。
            pct: pct,
            // ↓ 徽标。
            queueBadge: queueBadge,
            // ↓ i18n key。
            queueKey: queueKey,
            // ↓ 示例 chip 的选中样式。
            sampleStyle(sample) {
                // ↓ 当症状文本与示例一致时高亮。
                const text = this.locale === "zh" ? sample.symptoms_zh : sample.symptoms_en;
                // ↓ 返回样式对象。
                return this.symptoms === text ? {borderColor: "var(--accent)", color: "var(--accent)"} : {};
            },
            // ↓ 载入示例。
            loadSample(sample) {
                // ↓ 按当前语言填充。
                this.symptoms = this.locale === "zh" ? sample.symptoms_zh : sample.symptoms_en;
                // ↓ 结构化字段同步。
                this.durationDays = Number(sample.duration_days);
                // ↓ 严重度。
                this.severity = sample.severity;
                // ↓ 年龄组。
                this.ageGroup = sample.age_group;
                // ↓ 清空旧结果与错误。
                this.result = null;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("tg.sampleLoaded"), "info");
            },
            // ↓ 清空表单。
            clearForm() {
                // ↓ 清空症状。
                this.symptoms = "";
                // ↓ 恢复默认病程。
                this.durationDays = 3;
                // ↓ 恢复默认严重度。
                this.severity = "moderate";
                // ↓ 恢复默认年龄组。
                this.ageGroup = "adult";
            },
            // ↓ 重置整个工作台。
            reset() {
                // ↓ 清空表单。
                this.clearForm();
                // ↓ 清空结果。
                this.result = null;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 收起全部列表。
                this.showAll = false;
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 提交分诊。
            async submit() {
                // ↓ 防空提交。
                if (!this.symptoms.trim()) {
                    // ↑ 提示。
                    window.AIP.toast(window.AIP.t("tg.needSymptoms"), "error");
                    // ↑ 结束。
                    return;
                }
                // ↓ 防重复点击。
                if (this.loading) return;
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空旧错误。
                this.error = "";
                // ↓ try 包裹请求。
                try {
                    // ↓ 调用后端。
                    const data = await window.AIP.api.post("/api/domain/triage", {
                        symptoms: this.symptoms,
                        duration_days: this.durationDays,
                        severity: this.severity,
                        age_group: this.ageGroup,
                        locale: this.locale,
                    });
                    // ↓ 保存结果。
                    this.result = data;
                    // ↓ 默认展示前 5。
                    this.showAll = false;
                    // ↓ 等待 DOM 更新后绘图。
                    this.$nextTick(this.renderChart);
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("tg.saved"), "success");
                } catch (err) {
                    // ↓ 记录错误文案。
                    this.error = err.message || window.AIP.t("tg.errorTitle");
                    // ↓ 弹出提示。
                    window.AIP.toast(this.error, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 绘制概率条形图。
            renderChart() {
                // ↓ 没有结果或容器则跳过。
                if (!this.result || !this.$refs.probChart) return;
                // ↓ 取概率最高的 6 个科室。
                const items = this.result.ranked.slice(0, 6).slice().reverse();
                // ↓ 类别名。
                const names = items.map((item) => deptName(item, this.locale));
                // ↓ 概率百分比。
                const values = items.map((item) => pct(item.probability));
                // ↓ 图表配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 8, right: 42, top: 8, bottom: 8, containLabel: true},
                    tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                    xAxis: {
                        type: "value",
                        max: 100,
                        axisLabel: {formatter: "{value}%", fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.18)"}},
                    },
                    yAxis: {
                        type: "category",
                        data: names,
                        axisTick: {show: false},
                        axisLine: {show: false},
                        axisLabel: {fontSize: 11, color: "#64748b"},
                    },
                    series: [{
                        type: "bar",
                        data: values,
                        barWidth: 12,
                        itemStyle: {color: window.AIP.accent(), borderRadius: [0, 6, 6, 0]},
                        label: {show: true, position: "right", formatter: "{c}%", fontSize: 10, color: "#64748b"},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.probChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、科室负载看板
       ------------------------------------------------------------------ */
    const DepartmentBoard = {
        // ↓ 组件名。
        name: "DepartmentBoard",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头与刷新 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tg.boardTitle') }}</h1>
            <p class="page-sub">{{ t('tg.boardSub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-warning">{{ t('tg.simulated') }}</span>
            <button class="btn btn-ghost" @click="load" :disabled="loading">
              <span v-if="loading" class="btn-spinner"></span>
              <Icon v-else name="refresh" :size="15" />
              <span>{{ t('tg.refresh') }}</span>
            </button>
          </div>
        </div>

        <!-- ↓ 汇总统计 -->
        <div class="grid grid-4" v-if="summary">
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.totalWaiting') }}</div>
            <div class="stat-value">{{ summary.total_waiting }}</div>
            <div class="stat-foot">{{ t('tg.departmentCount') }} {{ summary.department_count }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.avgWait') }}</div>
            <div class="stat-value">{{ summary.avg_wait_minutes }}<span class="small faint"> {{ t('tg.min') }}</span></div>
            <div class="stat-foot">{{ t('tg.maxWait') }} {{ summary.max_wait_minutes }} {{ t('tg.min') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.busiest') }}</div>
            <div class="stat-value" style="font-size:19px;">{{ locale === 'zh' ? summary.busiest_name_zh : summary.busiest_name_en }}</div>
            <div class="stat-foot">{{ t('tg.byWait') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.updated') }}</div>
            <div class="stat-value" style="font-size:16px;">{{ fmtTime(updatedAt) }}</div>
            <div class="stat-foot">{{ t('tg.loadNote') }}</div>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card mt-16">
          <div class="table-empty">{{ t('common.loading') }}</div>
        </div>

        <!-- ↓ 错误状态 -->
        <div v-else-if="error" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('tg.boardError') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="load">{{ t('tg.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 空状态 -->
        <div v-else-if="items.length === 0" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="grid" /></div>
            <div class="empty-title">{{ t('tg.noDepartments') }}</div>
            <div class="empty-text">{{ t('tg.boardSub') }}</div>
          </div>
        </div>

        <!-- ↓ 科室卡片 -->
        <template v-else>
          <div class="grid grid-2 mt-16">
            <section v-for="item in items" :key="item.id" class="card">
              <div class="card-body">
                <div class="between" style="align-items:flex-start;">
                  <div>
                    <div class="strong">{{ deptName(item) }}</div>
                    <div class="faint small">{{ locale === 'zh' ? item.floor_zh : item.floor_en }} · {{ item.hours }}</div>
                  </div>
                  <div class="right">
                    <span class="badge" :class="queueBadge(item.queue.status)">{{ t(queueKey(item.queue.status)) }}</span>
                    <div class="strong" style="margin-top:6px;">{{ Math.round(item.queue.wait_minutes) }}<span class="small faint"> {{ t('tg.min') }}</span></div>
                  </div>
                </div>
                <!-- ↓ 负载条：长度按当前候诊人数占最大值的比例 -->
                <div class="bar" style="height:10px;"><div class="bar-fill" :style="{ width: loadWidth(item) + '%', background: barColor(item.queue.status) }"></div></div>
                <div class="between small mt-8">
                  <span class="muted">{{ t('tg.loadLabel') }} {{ item.load }} / {{ maxLoad }}</span>
                  <span class="muted">{{ t('tg.utilLabel') }} {{ pct(item.queue.utilization) }}%</span>
                  <span class="muted">{{ t('tg.doctorsLabel') }} {{ item.doctors }}</span>
                </div>
                <div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap;">
                  <span class="badge">{{ t('tg.p90') }} {{ Math.round(item.queue.wait_p90_minutes) }} {{ t('tg.min') }}</span>
                  <span class="badge">{{ t('tg.service') }} {{ item.queue.service_minutes }} {{ t('tg.min') }}</span>
                  <span class="badge" v-if="!item.queue.stable">{{ t('tg.saturated') }}</span>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 候诊时间对比图 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('tg.byWaitChart') }}</div></div>
            <div class="card-body"><div ref="waitChart" class="chart"></div></div>
          </section>
        </template>

        <!-- ↓ 排队假设 -->
        <section class="card mt-16" v-if="assumptions">
          <div class="card-head"><div class="card-title">{{ t('tg.assumptions') }}</div></div>
          <div class="card-body">
            <p class="muted small" style="margin:0;">{{ locale === 'zh' ? assumptions.zh : assumptions.en }}</p>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,     // ↑ 平台门面。
                items: [],           // ↑ 科室列表。
                summary: null,       // ↑ 汇总统计。
                assumptions: null,   // ↑ 排队假设。
                updatedAt: "",       // ↑ 更新时间。
                loading: false,      // ↑ 加载中。
                error: "",           // ↑ 错误信息。
                chart: null,         // ↑ ECharts 实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↑ 平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↑ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 当前最大候诊人数，用于计算负载条比例。
            maxLoad() {
                // ↓ 至少为 1，避免除零。
                return Math.max(1, ...this.items.map((item) => item.load));
            },
        },
        // ↓ 挂载时加载。
        mounted() {
            // ↑ 拉取看板。
            this.load();
        },
        // ↓ 语言切换后重绘。
        watch: {
            locale() {
                // ↓ 有数据时重绘。
                if (this.items.length) this.$nextTick(this.renderChart);
            },
        },
        // ↓ 卸载时销毁图表。
        beforeUnmount() {
            // ↑ 释放。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 科室名。
            deptName(item) {
                // ↑ 传入当前语言。
                return deptName(item, this.locale);
            },
            // ↓ 百分比。
            pct: pct,
            // ↓ 状态徽标。
            queueBadge: queueBadge,
            // ↓ 状态文案 key。
            queueKey: queueKey,
            // ↓ 时间格式化。
            fmtTime(value) {
                // ↑ 复用平台格式化；空值返回占位符。
                return value ? window.AIP.fmtDate(value) : "—";
            },
            // ↓ 负载条宽度百分比。
            loadWidth(item) {
                // ↑ 当前人数 / 最大人数 × 100。
                return Math.round((item.load / this.maxLoad) * 100);
            },
            // ↓ 负载条颜色。
            barColor(status) {
                // ↑ 低负载使用强调色，高负载/饱和使用危险色。
                if (status === "low") return "var(--accent)";
                if (status === "moderate") return "#0ea5e9";
                if (status === "high") return "#f59e0b";
                return "#dc2626";
            },
            // ↓ 拉取看板。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/departments");
                    // ↓ 保存列表。
                    this.items = data.items || [];
                    // ↓ 保存汇总。
                    this.summary = data.summary || null;
                    // ↓ 保存假设。
                    this.assumptions = data.assumptions || null;
                    // ↓ 保存更新时间。
                    this.updatedAt = data.updated_at || "";
                    // ↓ 绘制图表。
                    this.$nextTick(this.renderChart);
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message || window.AIP.t("tg.boardError");
                    // ↓ 提示。
                    window.AIP.toast(this.error, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 绘制候诊时间柱状图。
            renderChart() {
                // ↓ 容器校验。
                if (!this.$refs.waitChart || !this.items.length) return;
                // ↓ 类别名（按当前排序）。
                const names = this.items.map((item) => deptName(item, this.locale));
                // ↓ 等待时间。
                const values = this.items.map((item) => Math.round(item.queue.wait_minutes));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 8, right: 18, top: 18, bottom: 10, containLabel: true},
                    tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                    xAxis: {
                        type: "category",
                        data: names,
                        axisLabel: {interval: 0, rotate: 28, fontSize: 10, color: "#64748b"},
                        axisTick: {show: false},
                        axisLine: {lineStyle: {color: "rgba(148,163,184,0.4)"}},
                    },
                    yAxis: {
                        type: "value",
                        name: window.AIP.t("tg.min"),
                        nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.18)"}},
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                    },
                    series: [{
                        type: "bar",
                        data: values,
                        barMaxWidth: 26,
                        itemStyle: {color: window.AIP.accent(), borderRadius: [6, 6, 0, 0]},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.waitChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、就诊指南
       ------------------------------------------------------------------ */
    const VisitGuide = {
        // ↓ 组件名。
        name: "VisitGuide",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tg.guideTitle') }}</h1>
            <p class="page-sub">{{ t('tg.guideSub') }}</p>
          </div>
        </div>

        <!-- ↓ 加载 / 错误 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('tg.guideError') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="load">{{ t('tg.retry') }}</button>
          </div>
        </div>

        <template v-else>
          <!-- ↓ 就诊清单：可勾选、带进度 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('tg.checklist') }}</div>
              <div class="row" style="gap:6px;">
                <span class="badge badge-accent">{{ checkedCount }} / {{ checklist.length }}</span>
                <button class="btn btn-sm btn-ghost" @click="resetChecklist">{{ t('tg.reset') }}</button>
              </div>
            </div>
            <div class="card-body">
              <div class="bar"><div class="bar-fill" :style="{ width: progress + '%' }"></div></div>
              <div class="hint mt-8">{{ t('tg.checklistHint') }}</div>
              <div class="grid grid-2 mt-16" style="gap:10px;">
                <button v-for="item in checklist" :key="item.id" class="nav-item" :style="checklistStyle(item)" @click="toggle(item.id)">
                  <span class="badge" :class="checked[item.id] ? 'badge-success' : ''" style="width:22px;height:22px;justify-content:center;padding:0;"><Icon v-if="checked[item.id]" name="check" :size="13" /></span>
                  <span style="flex:1;">{{ locale === 'zh' ? item.zh : item.en }}</span>
                </button>
              </div>
              <div class="faint small mt-8">{{ t('tg.packedNote') }}</div>
            </div>
          </section>

          <!-- ↓ 科室说明 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('tg.departments') }}</div>
              <span class="badge">{{ departments.length }}</span>
            </div>
            <div class="card-body">
              <div class="grid grid-2" style="gap:12px;">
                <div v-for="dept in departments" :key="dept.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:13px 15px;">
                    <div class="between">
                      <div class="strong">{{ locale === 'zh' ? dept.name_zh : dept.name_en }}</div>
                      <span class="badge">{{ dept.hours }}</span>
                    </div>
                    <p class="muted small" style="margin:5px 0 0;">{{ locale === 'zh' ? dept.description_zh : dept.description_en }}</p>
                    <div class="faint small" style="margin-top:5px;">{{ t('tg.floorLabel') }} {{ locale === 'zh' ? dept.floor_zh : dept.floor_en }}</div>
                    <div class="label" style="margin-top:9px;">{{ t('tg.typicalSymptoms') }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:5px;">
                      <span v-for="sym in (locale === 'zh' ? dept.symptoms_zh : dept.symptoms_en).slice(0, 6)" :key="sym" class="chip" style="font-size:11px;">{{ sym }}</span>
                    </div>
                    <div class="label" style="margin-top:9px;">{{ t('tg.prepare') }}</div>
                    <ul class="small muted" style="margin:0;padding-left:16px;line-height:1.75;">
                      <li v-for="(tip, index) in (locale === 'zh' ? dept.prep_zh : dept.prep_en)" :key="index">{{ tip }}</li>
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 红旗速查 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('tg.redFlagGuide') }}</div>
              <span class="badge badge-danger">{{ t('tg.emergencyOnly') }}</span>
            </div>
            <div class="card-body">
              <p class="muted small" style="margin-top:0;">{{ t('tg.redFlagGuideSub') }}</p>
              <div class="stack" style="gap:8px;">
                <div v-for="flag in redFlags" :key="flag.id" class="row" style="align-items:flex-start;">
                  <span class="badge" :class="flagBadge(flag.severity)">{{ flag.severity }}</span>
                  <div>
                    <div class="small strong">{{ locale === 'zh' ? flag.label_zh : flag.label_en }}</div>
                    <div class="faint small">{{ locale === 'zh' ? flag.advice_zh : flag.advice_en }}</div>
                  </div>
                </div>
              </div>
              <div class="divider"></div>
              <p class="small" style="margin:0;color:var(--danger);">{{ locale === 'zh' ? disclaimer.zh : disclaimer.en }}</p>
            </div>
          </section>

          <!-- ↓ 排队假设 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('tg.assumptions') }}</div></div>
            <div class="card-body">
              <p class="muted small" style="margin:0;">{{ locale === 'zh' ? assumptions.zh : assumptions.en }}</p>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,      // ↑ 平台门面。
                checklist: [],        // ↑ 清单项。
                departments: [],      // ↑ 科室说明。
                redFlags: [],         // ↑ 红旗规则。
                assumptions: {en: "", zh: ""},  // ↑ 排队假设。
                disclaimer: {en: "", zh: ""},   // ↑ 免责声明。
                checked: {},          // ↑ 勾选状态，键为清单 id。
                loading: false,       // ↑ 加载中。
                error: "",            // ↑ 错误信息。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↑ 平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↑ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 已勾选数量。
            checkedCount() {
                // ↑ 统计 checked 中为 true 的项。
                return this.checklist.filter((item) => this.checked[item.id]).length;
            },
            // ↓ 进度百分比。
            progress() {
                // ↑ 空清单返回 0。
                if (this.checklist.length === 0) return 0;
                // ↑ 已勾选 / 总数。
                return Math.round((this.checkedCount / this.checklist.length) * 100);
            },
        },
        // ↓ 挂载时加载。
        mounted() {
            // ↑ 拉取指南与红旗。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 红旗徽标。
            flagBadge: flagBadge,
            // ↓ 清单按钮样式：未勾选用浅色卡片，勾选后用强调色。
            checklistStyle(item) {
                // ↑ 勾选状态。
                const on = !!this.checked[item.id];
                // ↑ 返回内联样式。
                return {
                    color: on ? "#ffffff" : "var(--muted)",
                    background: on ? "var(--accent)" : "var(--surface-2)",
                    whiteSpace: "normal",
                    justifyContent: "flex-start",
                    textAlign: "left",
                };
            },
            // ↓ 切换勾选。
            toggle(id) {
                // ↑ 取反；Vue 3 会追踪新增键。
                this.checked[id] = !this.checked[id];
            },
            // ↓ 重置清单。
            resetChecklist() {
                // ↑ 新建空对象，触发响应式更新。
                this.checked = {};
                // ↑ 提示。
                window.AIP.toast(window.AIP.t("tg.checklistReset"), "info");
            },
            // ↓ 加载指南。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 并行请求指南与红旗清单。
                    const responses = await Promise.all([
                        window.AIP.api.get("/api/domain/guide"),
                        window.AIP.api.get("/api/domain/red-flags"),
                    ]);
                    // ↓ 指南数据。
                    const guide = responses[0];
                    // ↓ 红旗数据。
                    const flags = responses[1];
                    // ↓ 保存清单。
                    this.checklist = guide.checklist || [];
                    // ↓ 保存科室。
                    this.departments = guide.departments || [];
                    // ↓ 保存假设。
                    this.assumptions = guide.assumptions || {en: "", zh: ""};
                    // ↓ 保存免责声明。
                    this.disclaimer = guide.disclaimer || {en: "", zh: ""};
                    // ↓ 保存红旗。
                    this.redFlags = flags.items || [];
                    // ↓ 初始化勾选对象（保留已有状态，防止刷新丢失）。
                    const next = {};
                    // ↓ 逐项保留。
                    this.checklist.forEach((item) => {
                        next[item.id] = !!this.checked[item.id];
                    });
                    // ↓ 替换。
                    this.checked = next;
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message || window.AIP.t("tg.guideError");
                    // ↓ 提示。
                    window.AIP.toast(this.error, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、历史记录
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "TriageHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头与刷新 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tg.historyTitle') }}</h1>
            <p class="page-sub">{{ t('tg.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 个人统计 -->
        <div class="grid grid-3" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.total') }}</div>
            <div class="stat-value">{{ stats.total }}</div>
            <div class="stat-foot">{{ t('tg.avgConfidence') }} {{ pct(stats.avg_confidence) }}%</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.emergencies') }}</div>
            <div class="stat-value">{{ stats.emergencies }}</div>
            <div class="stat-foot">{{ t('tg.emergencyFoot') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('tg.modelAcc') }}</div>
            <div class="stat-value">{{ pct(stats.model.accuracy) }}%</div>
            <div class="stat-foot">{{ stats.model.labels }} {{ t('tg.classes') }} · {{ stats.model.vocab_size }} {{ t('tg.terms') }}</div>
          </div>
        </div>

        <!-- ↓ 筛选按钮 -->
        <div class="row mt-16" style="gap:6px;flex-wrap:wrap;">
          <button class="chip" :style="filterStyle('all')" @click="filterMode = 'all'">{{ t('tg.all') }}</button>
          <button class="chip" :style="filterStyle('emergency')" @click="filterMode = 'emergency'">{{ t('tg.emergencyOnly') }}</button>
          <button class="chip" :style="filterStyle('routine')" @click="filterMode = 'routine'">{{ t('tg.routineOnly') }}</button>
        </div>

        <!-- ↓ 历史表格 -->
        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="empty">
              <div class="empty-icon"><Icon name="alert" /></div>
              <div class="empty-title">{{ t('tg.historyError') }}</div>
              <div class="empty-text">{{ error }}</div>
              <button class="btn btn-primary" @click="load">{{ t('tg.retry') }}</button>
            </div>
            <div v-else-if="filteredItems.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ items.length === 0 ? t('tg.noHistory') : t('tg.emptyFilter') }}</div>
              <div class="empty-text">{{ items.length === 0 ? t('tg.noHistoryText') : t('tg.emptyFilterText') }}</div>
              <button v-if="items.length === 0" class="btn btn-primary" @click="goTriage">{{ t('tg.goTriage') }}</button>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('tg.date') }}</th>
                    <th>{{ t('tg.department') }}</th>
                    <th>{{ t('tg.confidence') }}</th>
                    <th>{{ t('tg.severityLabel') }}</th>
                    <th>{{ t('common.status') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in filteredItems" :key="item.id">
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td><span class="badge badge-accent">{{ deptName(item) }}</span></td>
                    <td class="mono">{{ pct(item.confidence) }}%</td>
                    <td class="small">{{ t(severityKey(item.severity)) }} · {{ t(ageKey(item.age_group)) }}</td>
                    <td>
                      <span v-if="item.emergency" class="badge badge-danger">{{ t('tg.emergencyBadge') }}</span>
                      <span v-else class="badge badge-success">{{ t('tg.routineBadge') }}</span>
                    </td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('tg.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 详情弹窗 -->
        <div v-if="detail || detailLoading" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail ? deptName(detail) + ' · ' + fmtDate(detail.created_at) : t('common.loading') }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="detailError" class="empty">
                <div class="empty-icon"><Icon name="alert" /></div>
                <div class="empty-title">{{ t('tg.historyError') }}</div>
                <div class="empty-text">{{ detailError }}</div>
              </div>
              <template v-else-if="detail">
                <div class="label">{{ t('tg.symptomsLabel') }}</div>
                <p class="small" style="margin:4px 0 12px;">{{ detail.symptoms }}</p>
                <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:12px;">
                  <span class="badge">{{ t(severityKey(detail.severity)) }}</span>
                  <span class="badge">{{ t(ageKey(detail.age_group)) }}</span>
                  <span class="badge">{{ detail.duration_days }} {{ t('tg.days') }}</span>
                  <span class="badge" :class="detail.emergency ? 'badge-danger' : 'badge-success'">{{ detail.emergency ? t('tg.emergencyBadge') : t('tg.routineBadge') }}</span>
                </div>

                <div class="label">{{ t('tg.rankedShort') }}</div>
                <div class="stack" style="gap:8px;">
                  <div v-for="(item, index) in (detail.results.ranked || []).slice(0, 5)" :key="item.department" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="between">
                        <span class="small strong">{{ index + 1 }}. {{ deptName(item) }}</span>
                        <span class="mono small">{{ pct(item.probability) }}% · {{ Math.round(item.queue.wait_minutes) }} {{ t('tg.min') }}</span>
                      </div>
                      <div class="bar" style="margin-top:6px;"><div class="bar-fill" :style="{ width: pct(item.probability) + '%' }"></div></div>
                      <div class="row" style="flex-wrap:wrap;gap:5px;margin-top:6px;" v-if="item.matched_terms.length">
                        <span v-for="term in item.matched_terms.slice(0, 6)" :key="term" class="chip" style="font-size:11px;">{{ term }}</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div v-if="(detail.results.red_flags || []).length" class="mt-16">
                  <div class="label">{{ t('tg.redFlagGuide') }}</div>
                  <div class="stack" style="gap:8px;">
                    <div v-for="flag in detail.results.red_flags" :key="flag.id" class="card" style="box-shadow:none;border-color:var(--danger);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="row" style="align-items:flex-start;">
                          <span class="badge" :class="flagBadge(flag.severity)">{{ flag.severity }}</span>
                          <div>
                            <div class="small strong">{{ locale === 'zh' ? flag.label_zh : flag.label_en }}</div>
                            <div class="faint small">{{ locale === 'zh' ? flag.advice_zh : flag.advice_en }}</div>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                <div class="mt-16" v-if="detail.results.recommended">
                  <div class="label">{{ t('tg.queueSnapshot') }}</div>
                  <div class="row" style="gap:6px;flex-wrap:wrap;">
                    <span class="badge">{{ t('tg.wait') }} {{ Math.round(detail.results.recommended.queue.wait_minutes) }} {{ t('tg.min') }}</span>
                    <span class="badge">{{ t('tg.p90') }} {{ Math.round(detail.results.recommended.queue.wait_p90_minutes) }} {{ t('tg.min') }}</span>
                    <span class="badge">{{ t('tg.utilization') }} {{ pct(detail.results.recommended.queue.utilization) }}%</span>
                    <span class="badge">{{ t('tg.doctors') }} {{ detail.results.recommended.queue.doctors }}</span>
                  </div>
                </div>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
              <button class="btn btn-danger" v-if="detail" @click="remove(detail)">{{ t('common.delete') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,          // ↑ 平台门面。
                items: [],                // ↑ 历史列表。
                stats: null,              // ↑ 个人统计。
                loading: false,           // ↑ 加载中。
                error: "",                // ↑ 列表错误。
                filterMode: "all",        // ↑ 筛选：all / emergency / routine。
                detail: null,             // ↑ 详情数据。
                detailLoading: false,     // ↑ 详情加载中。
                detailError: "",          // ↑ 详情错误。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↑ 平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↑ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 按筛选条件过滤后的列表。
            filteredItems() {
                // ↑ 全部。
                if (this.filterMode === "all") return this.items;
                // ↑ 只看急症。
                if (this.filterMode === "emergency") return this.items.filter((item) => item.emergency);
                // ↑ 只看普通。
                return this.items.filter((item) => !item.emergency);
            },
        },
        // ↓ 挂载时加载。
        mounted() {
            // ↑ 拉取历史与统计。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 科室名。
            deptName(item) {
                // ↑ 传入当前语言。
                return deptName(item, this.locale);
            },
            // ↓ 百分比。
            pct: pct,
            // ↓ 红旗徽标。
            flagBadge: flagBadge,
            // ↓ 严重度 key。
            severityKey: severityKey,
            // ↓ 年龄 key。
            ageKey: ageKey,
            // ↓ 日期格式化。
            fmtDate(value) {
                // ↑ 复用平台格式化。
                return value ? window.AIP.fmtDate(value) : "—";
            },
            // ↓ 筛选按钮样式。
            filterStyle(mode) {
                // ↑ 选中的按钮高亮。
                return this.filterMode === mode ? {borderColor: "var(--accent)", color: "var(--accent)"} : {};
            },
            // ↓ 跳转到分诊台。
            goTriage() {
                // ↑ 调用平台导航。
                window.AIP.go("triage");
            },
            // ↓ 加载列表与统计。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ try 包裹。
                try {
                    // ↓ 并行请求历史与统计。
                    const responses = await Promise.all([
                        window.AIP.api.get("/api/domain/history"),
                        window.AIP.api.get("/api/domain/stats"),
                    ]);
                    // ↓ 保存历史。
                    this.items = responses[0].items || [];
                    // ↓ 保存统计。
                    this.stats = responses[1];
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message || window.AIP.t("tg.historyError");
                    // ↓ 提示。
                    window.AIP.toast(this.error, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 清空旧详情。
                this.detail = null;
                // ↓ 清空错误。
                this.detailError = "";
                // ↓ 进入加载状态。
                this.detailLoading = true;
                // ↓ try 包裹。
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/history/" + item.id);
                    // ↓ 保存。
                    this.detail = data.record;
                } catch (err) {
                    // ↓ 记录错误。
                    this.detailError = err.message || window.AIP.t("tg.historyError");
                } finally {
                    // ↓ 结束加载。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                // ↑ 清空详情。
                this.detail = null;
                // ↑ 清空错误。
                this.detailError = "";
            },
            // ↓ 删除记录。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("tg.deleteConfirm"), true);
                // ↓ 用户取消。
                if (!ok) return;
                // ↓ try 包裹。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + item.id);
                    // ↓ 关闭详情。
                    this.closeDetail();
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("tg.deleted"), "success");
                    // ↓ 刷新列表与统计。
                    this.load();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入分诊台。
        home: "triage",
        // ↓ 视图列表：顺序即侧边栏顺序。
        views: [
            {
                key: "triage",
                icon: "activity",
                label: {en: "Triage console", zh: "分诊台"},
                roles: ["user", "admin"],
                component: TriageView
            },
            {
                key: "board",
                icon: "grid",
                label: {en: "Department board", zh: "科室看板"},
                roles: ["user", "admin"],
                component: DepartmentBoard
            },
            {
                key: "guide",
                icon: "book",
                label: {en: "Visit guide", zh: "就诊指南"},
                roles: ["user", "admin"],
                component: VisitGuide
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
        ],
        // ↓ 项目文案。
        i18n: {
            en: {
                "tg.title": "Smart Triage Guide",
                "tg.subtitle": "Describe your symptoms. The model ranks departments, the knowledge base explains the match, and an M/M/c queue estimates the wait.",
                "tg.offline": "Offline model",
                "tg.modelAcc": "Model accuracy",
                "tg.newTriage": "New triage",
                "tg.formTitle": "Describe your symptoms",
                "tg.symptoms": "Symptoms",
                "tg.symptomsPlaceholder": "For example: I have had a cough with yellow phlegm and a fever of 38.2 C for three days, and my chest feels tight when I climb stairs.",
                "tg.symptomsHint": "Free text, Chinese or English. Mention the main symptom, how long it has lasted, and what makes it better or worse.",
                "tg.duration": "How long",
                "tg.severity": "Severity",
                "tg.ageGroup": "Age group",
                "tg.floorLabel": "Location",
                "tg.hoursLabel": "Hours",
                "tg.samples": "Load a sample",
                "tg.noSamples": "Samples are still loading.",
                "tg.sampleLoaded": "Sample loaded. Press Run triage when ready.",
                "tg.clear": "Clear",
                "tg.submit": "Run triage",
                "tg.analyzing": "Analysing symptoms…",
                "tg.privacy": "All analysis stays on this machine",
                "tg.disclaimerShort": "Decision support only — not a diagnosis.",
                "tg.durationToday": "Less than a day",
                "tg.duration1": "1 day",
                "tg.duration2": "2 days",
                "tg.duration3": "3 days",
                "tg.duration7": "About a week",
                "tg.duration14": "About two weeks",
                "tg.duration30": "About a month",
                "tg.sevMild": "Mild",
                "tg.sevModerate": "Moderate",
                "tg.sevSevere": "Severe",
                "tg.ageChild": "Child (0-12)",
                "tg.ageTeen": "Teen (13-17)",
                "tg.ageAdult": "Adult (18-59)",
                "tg.ageSenior": "Senior (60+)",
                "tg.howItWorks": "How the triage works",
                "tg.step1": "Red-flag rules scan for emergencies before any statistical model runs.",
                "tg.step2": "TF-IDF turns the symptom text into weighted terms; age, severity and duration are added as dense features.",
                "tg.step3": "A trained MLP scores all 12 departments; the knowledge base highlights the matching terms.",
                "tg.step4": "An M/M/c queue estimates the current wait from the department load and staffing.",
                "tg.emptyTitle": "Ready when you are",
                "tg.emptyText": "Describe the symptoms and press Run triage. You will get a ranked department list, an explanation, and a queue estimate.",
                "tg.errorTitle": "The triage request failed",
                "tg.retry": "Try again",
                "tg.needSymptoms": "Please describe your symptoms first.",
                "tg.saved": "Triage saved to your history.",
                "tg.recommended": "Recommended department",
                "tg.confidence": "Confidence",
                "tg.override": "Red-flag override",
                "tg.overrideNote": "A critical red-flag rule fired. The emergency department is placed first even if the classifier score is lower.",
                "tg.queueEstimate": "Estimated wait",
                "tg.min": "min",
                "tg.p90": "P90",
                "tg.waitingNow": "Waiting now",
                "tg.utilization": "Utilisation",
                "tg.doctors": "Doctors",
                "tg.status": "Load",
                "tg.statusLow": "Low",
                "tg.statusModerate": "Moderate",
                "tg.statusHigh": "High",
                "tg.statusSaturated": "Saturated",
                "tg.matchedTerms": "Matched knowledge-base terms",
                "tg.noMatch": "No direct keyword match; the rank comes from the classifier.",
                "tg.probChart": "Department probabilities",
                "tg.topSix": "Top 6",
                "tg.ranked": "All departments by match",
                "tg.showAll": "Show all 12",
                "tg.showLess": "Show top 5",
                "tg.evidence": "Knowledge-base excerpts",
                "tg.assumptions": "Queue model assumptions",
                "tg.disclaimer": "This is a teaching prototype. It cannot diagnose disease and must not replace a clinician. If you feel very unwell, seek urgent help.",
                "tg.emergencyTitle": "Emergency warning",
                "tg.urgentTitle": "Urgent review recommended",
                "tg.topWait": "Longest wait",
                "tg.maxWait": "max",
                "tg.boardTitle": "Department load board",
                "tg.boardSub": "Live simulated load, utilisation and waiting-time estimates for every department.",
                "tg.simulated": "Simulated loads",
                "tg.refresh": "Refresh",
                "tg.totalWaiting": "Patients waiting",
                "tg.avgWait": "Average wait",
                "tg.busiest": "Busiest department",
                "tg.byWait": "Sorted by estimated wait",
                "tg.updated": "Updated",
                "tg.loadNote": "Refresh to update the simulated snapshot.",
                "tg.departmentCount": "Departments",
                "tg.loadLabel": "Waiting",
                "tg.utilLabel": "Utilisation",
                "tg.doctorsLabel": "Doctors",
                "tg.service": "Service",
                "tg.saturated": "Saturated",
                "tg.byWaitChart": "Estimated wait by department",
                "tg.boardError": "The department board could not be loaded.",
                "tg.noDepartments": "No departments configured",
                "tg.guideTitle": "Visit guide",
                "tg.guideSub": "Pack the right documents, understand each department, and know the red flags before you go.",
                "tg.checklist": "Visit checklist",
                "tg.checklistHint": "Tick items as you pack. The progress bar is only stored in this browser session.",
                "tg.packedNote": "A short written symptom timeline saves consultation time.",
                "tg.reset": "Reset",
                "tg.checklistReset": "Checklist reset.",
                "tg.departments": "Department guide",
                "tg.typicalSymptoms": "Typical symptoms",
                "tg.prepare": "Prepare",
                "tg.redFlagGuide": "Red flags — go to emergency",
                "tg.redFlagGuideSub": "These rules run before the classifier and always take priority.",
                "tg.guideError": "The visit guide could not be loaded.",
                "tg.historyTitle": "Triage history",
                "tg.historySub": "Review your previous triage results, the matched terms and the queue snapshot at that time.",
                "tg.total": "Total triages",
                "tg.emergencies": "Emergency flags",
                "tg.avgConfidence": "Average confidence",
                "tg.emergencyFoot": "Records with a critical red flag",
                "tg.classes": "departments",
                "tg.terms": "terms",
                "tg.all": "All",
                "tg.emergencyOnly": "Emergency only",
                "tg.routineOnly": "Routine only",
                "tg.date": "Date",
                "tg.department": "Department",
                "tg.severityLabel": "Severity / age",
                "tg.emergencyBadge": "Emergency",
                "tg.routineBadge": "Routine",
                "tg.view": "View",
                "tg.noHistory": "No triage records yet",
                "tg.noHistoryText": "Run your first triage on the triage console.",
                "tg.emptyFilter": "No records match this filter",
                "tg.emptyFilterText": "Switch back to All to see every record.",
                "tg.goTriage": "Go to triage console",
                "tg.historyError": "History could not be loaded.",
                "tg.symptomsLabel": "Symptoms at that time",
                "tg.rankedShort": "Department ranking",
                "tg.queueSnapshot": "Queue snapshot",
                "tg.days": "days",
                "tg.wait": "Wait",
                "tg.deleteConfirm": "Delete this triage record? This cannot be undone.",
                "tg.deleted": "Record deleted.",
            },
            zh: {
                "tg.title": "智能分诊导诊",
                "tg.subtitle": "描述症状后，模型给出科室排序，知识库解释匹配依据，M/M/c 排队模型估算当前候诊时间。",
                "tg.offline": "离线模型",
                "tg.modelAcc": "模型准确率",
                "tg.newTriage": "新建分诊",
                "tg.formTitle": "描述你的症状",
                "tg.symptoms": "症状",
                "tg.symptomsPlaceholder": "例如：我咳嗽三天了，有黄痰，体温大约 38.2 度，上楼梯时觉得胸口发闷。",
                "tg.symptomsHint": "支持中英文自由文本。请说明主要症状、持续多久，以及什么情况下加重或缓解。",
                "tg.duration": "病程",
                "tg.severity": "严重度",
                "tg.ageGroup": "年龄组",
                "tg.floorLabel": "位置",
                "tg.hoursLabel": "时间",
                "tg.samples": "载入示例",
                "tg.noSamples": "示例正在加载。",
                "tg.sampleLoaded": "示例已载入，准备好后点击开始分诊。",
                "tg.clear": "清空",
                "tg.submit": "开始分诊",
                "tg.analyzing": "正在分析症状…",
                "tg.privacy": "全部分析都在本机完成",
                "tg.disclaimerShort": "仅作决策辅助，不是诊断。",
                "tg.durationToday": "不到一天",
                "tg.duration1": "1 天",
                "tg.duration2": "2 天",
                "tg.duration3": "3 天",
                "tg.duration7": "约一周",
                "tg.duration14": "约两周",
                "tg.duration30": "约一个月",
                "tg.sevMild": "轻微",
                "tg.sevModerate": "中等",
                "tg.sevSevere": "严重",
                "tg.ageChild": "儿童（0-12 岁）",
                "tg.ageTeen": "青少年（13-17 岁）",
                "tg.ageAdult": "成人（18-59 岁）",
                "tg.ageSenior": "老年（60 岁以上）",
                "tg.howItWorks": "分诊如何工作",
                "tg.step1": "红旗规则先于统计模型执行，优先识别急症。",
                "tg.step2": "TF-IDF 把症状文本转成加权词向量，再拼接年龄、严重度与病程特征。",
                "tg.step3": "训练好的 MLP 为 12 个科室打分，知识库高亮命中的解释词。",
                "tg.step4": "M/M/c 排队模型结合科室负载与医生数量估算当前等待时间。",
                "tg.emptyTitle": "随时开始",
                "tg.emptyText": "描述症状后点击开始分诊，你会得到科室排序、匹配解释与排队估计。",
                "tg.errorTitle": "分诊请求失败",
                "tg.retry": "重试",
                "tg.needSymptoms": "请先描述症状。",
                "tg.saved": "分诊结果已保存到历史记录。",
                "tg.recommended": "推荐科室",
                "tg.confidence": "置信度",
                "tg.override": "红旗规则置顶",
                "tg.overrideNote": "命中危重红旗规则，急诊被强制置顶，即使分类器分数更低。",
                "tg.queueEstimate": "预计候诊",
                "tg.min": "分钟",
                "tg.p90": "P90",
                "tg.waitingNow": "当前候诊",
                "tg.utilization": "利用率",
                "tg.doctors": "医生数",
                "tg.status": "负载",
                "tg.statusLow": "低",
                "tg.statusModerate": "中等",
                "tg.statusHigh": "高",
                "tg.statusSaturated": "饱和",
                "tg.matchedTerms": "命中的知识库词",
                "tg.noMatch": "没有直接命中关键词，排序来自分类器。",
                "tg.probChart": "科室概率分布",
                "tg.topSix": "前 6 名",
                "tg.ranked": "全部科室排序",
                "tg.showAll": "显示全部 12 个",
                "tg.showLess": "只看前 5 个",
                "tg.evidence": "知识库检索依据",
                "tg.assumptions": "排队模型假设",
                "tg.disclaimer": "本项目为教学原型，不能诊断疾病，也不能替代医生。如明显不适，请及时寻求紧急医疗帮助。",
                "tg.emergencyTitle": "急症警示",
                "tg.urgentTitle": "建议尽快就医",
                "tg.topWait": "最长等待",
                "tg.maxWait": "最长",
                "tg.boardTitle": "科室负载看板",
                "tg.boardSub": "查看每个科室的模拟负载、利用率与候诊时间估计。",
                "tg.simulated": "模拟负载",
                "tg.refresh": "刷新",
                "tg.totalWaiting": "候诊人数",
                "tg.avgWait": "平均等待",
                "tg.busiest": "最忙科室",
                "tg.byWait": "按预计等待排序",
                "tg.updated": "更新时间",
                "tg.loadNote": "点击刷新可更新模拟快照。",
                "tg.departmentCount": "科室数",
                "tg.loadLabel": "候诊",
                "tg.utilLabel": "利用率",
                "tg.doctorsLabel": "医生",
                "tg.service": "单人服务",
                "tg.saturated": "已饱和",
                "tg.byWaitChart": "各科室预计候诊时间",
                "tg.boardError": "科室看板加载失败。",
                "tg.noDepartments": "没有配置科室",
                "tg.guideTitle": "就诊指南",
                "tg.guideSub": "出发前带齐材料、了解科室分工，并记住必须走急诊的红旗症状。",
                "tg.checklist": "就诊清单",
                "tg.checklistHint": "边收拾边勾选；进度只保存在当前浏览器会话中。",
                "tg.packedNote": "写一份简短的症状时间线，能明显节省问诊时间。",
                "tg.reset": "重置",
                "tg.checklistReset": "清单已重置。",
                "tg.departments": "科室说明",
                "tg.typicalSymptoms": "典型症状",
                "tg.prepare": "就诊准备",
                "tg.redFlagGuide": "红旗症状 —— 直接急诊",
                "tg.redFlagGuideSub": "这些规则先于分类器执行，永远优先。",
                "tg.guideError": "就诊指南加载失败。",
                "tg.historyTitle": "分诊历史",
                "tg.historySub": "回顾此前的分诊结果、命中词与当时的排队快照。",
                "tg.total": "分诊总数",
                "tg.emergencies": "急症记录",
                "tg.avgConfidence": "平均置信度",
                "tg.emergencyFoot": "命中危重红旗的记录数",
                "tg.classes": "个科室",
                "tg.terms": "个词",
                "tg.all": "全部",
                "tg.emergencyOnly": "仅急症",
                "tg.routineOnly": "仅普通",
                "tg.date": "时间",
                "tg.department": "科室",
                "tg.severityLabel": "严重度 / 年龄",
                "tg.emergencyBadge": "急症",
                "tg.routineBadge": "普通",
                "tg.view": "查看",
                "tg.noHistory": "还没有分诊记录",
                "tg.noHistoryText": "先去分诊台完成第一次分诊。",
                "tg.emptyFilter": "没有符合筛选条件的记录",
                "tg.emptyFilterText": "切换回“全部”即可查看所有记录。",
                "tg.goTriage": "前往分诊台",
                "tg.historyError": "历史记录加载失败。",
                "tg.symptomsLabel": "当时的症状描述",
                "tg.rankedShort": "科室排序",
                "tg.queueSnapshot": "排队快照",
                "tg.days": "天",
                "tg.wait": "等待",
                "tg.deleteConfirm": "确定删除这条分诊记录？删除后无法恢复。",
                "tg.deleted": "记录已删除。",
            },
        },
    };
})();
