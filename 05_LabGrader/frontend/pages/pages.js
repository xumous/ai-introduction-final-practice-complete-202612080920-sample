/* ==========================================================================
   pages.js —— 智能实验报告批改系统的业务页面

   四个视图：
   - Grader workspace：提交报告 + 代码，展示总分、仪表盘、六维分解、建议与证据；
   - Batch grading：上传/粘贴 CSV，预览名单，批量评分并画成绩分布；
   - Rubric guide：量规维度、权重、等级阈值、章节模式与模型卡片；
   - History：历史提交列表、详情弹窗、删除，管理员可查看全部。

   平台能力统一通过 window.AIP 使用（该对象在 shell.js 中创建，组件运行时才访问，
   因此加载阶段不会解构它）。所有文案走 i18n，默认英文，可切换中文。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误与隐式全局变量变成可发现的异常。

    /* ------------------------------------------------------------------
       零、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 等级对应的徽标样式：A 绿色、B 品牌色、C 琥珀、D 红色。
    function bandBadge(key) {
        // ↓ 用对象映射避免长串三元表达式。
        const map = {A: "badge-success", B: "badge-accent", C: "badge-warning", D: "badge-danger"};
        // ↓ 找不到时用默认徽标。
        return map[key] || "badge";
    }

    // ↓ 等级对应的进度条颜色，与徽标保持一致，图表与文字不会“两套色”。
    function scoreColor(score) {
        // ↓ 85 分以上优秀。
        if (score >= 85) return "#0F766E";
        // ↓ 70 分以上良好。
        if (score >= 70) return "#4338CA";
        // ↓ 55 分以上合格。
        if (score >= 55) return "#B45309";
        // ↓ 其余需要改进。
        return "#B91C1C";
    }

    // ↓ 严重度对应的徽标样式，与后端 findings.severity 一一对应。
    function severityBadge(severity) {
        // ↓ 高危红、中危黄、低危蓝、提示灰。
        if (severity === "high") return "badge-danger";
        // ↓ 中危。
        if (severity === "medium") return "badge-warning";
        // ↓ 低危。
        if (severity === "low") return "badge-info";
        // ↓ 其它。
        return "badge";
    }

    // ↓ 把 CSV 文本解析成二维数组：支持双引号包裹、字段内换行、双引号转义。
    function parseCsv(text) {
        // ↓ 结果行。
        const rows = [];
        // ↓ 当前行。
        let row = [];
        // ↓ 当前字段。
        let field = "";
        // ↓ 是否处于引号内。
        let quoted = false;
        // ↓ 逐字符扫描；手写状态机可以正确跨行读取被引号包裹的代码字段。
        for (let i = 0; i < text.length; i += 1) {
            // ↓ 当前字符。
            const ch = text.charAt(i);
            // ↓ 引号内的字符按字面处理。
            if (quoted) {
                // ↓ 遇到引号：可能是结束，也可能是转义。
                if (ch === '"') {
                    // ↓ 连续两个引号表示一个字面引号。
                    if (text.charAt(i + 1) === '"') {
                        // ↓ 追加引号。
                        field += '"';
                        // ↓ 跳过下一个引号。
                        i += 1;
                    } else {
                        // ↓ 单个引号表示字段结束。
                        quoted = false;
                    }
                } else {
                    // ↓ 普通字符直接追加（包括换行）。
                    field += ch;
                }
            } else if (ch === '"') {
                // ↓ 进入引号字段。
                quoted = true;
            } else if (ch === ",") {
                // ↓ 逗号分隔字段。
                row.push(field);
                // ↓ 重置字段。
                field = "";
            } else if (ch === "\n") {
                // ↓ 换行结束一行。
                row.push(field);
                // ↓ 保存行。
                rows.push(row);
                // ↓ 重置。
                row = [];
                field = "";
            } else if (ch !== "\r") {
                // ↓ 忽略 Windows 换行的 \r，其余字符追加。
                field += ch;
            }
        }
        // ↓ 处理最后一行（文件末尾没有换行时）。
        if (field.length > 0 || row.length > 0) {
            // ↓ 补最后一个字段。
            row.push(field);
            // ↓ 保存。
            rows.push(row);
        }
        // ↓ 过滤全空行，避免预览表出现空白记录。
        return rows.filter(function (cells) {
            // ↓ 任一单元格非空即保留。
            return cells.some(function (cell) {
                return String(cell).trim() !== "";
            });
        });
    }

    /* ------------------------------------------------------------------
       一、批改工作台
       ------------------------------------------------------------------ */
    const GraderWorkspace = {
        // ↓ 组件名，便于 Vue Devtools 调试。
        name: "LabGraderWorkspace",
        // ↓ 模板：左右分栏，左侧输入，右侧结果。
        template: `
      <div class="page">
        <!-- ↓ 页面标题与快捷操作 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('lg.title') }}</h1>
            <p class="page-sub">{{ t('lg.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadSample" :disabled="loading">
              <Icon name="file" :size="15" /> {{ t('lg.loadSample') }}
            </button>
            <button class="btn btn-ghost" @click="reset">
              <Icon name="refresh" :size="15" /> {{ t('lg.reset') }}
            </button>
          </div>
        </div>

        <!-- ↓ 错误提示：任何请求失败都会显示在这里，并提供重试按钮 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="justify-content:space-between;">
            <div class="row"><Icon name="alert" :size="18" /><span class="small">{{ error }}</span></div>
            <button class="btn btn-sm btn-ghost" @click="analyze">{{ t('lg.retry') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：提交表单 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('lg.inputTitle') }}</div>
                <span class="badge badge-accent">{{ t('lg.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="field">
                  <label class="label">{{ t('lg.studentName') }}</label>
                  <input class="input" v-model="student" :placeholder="t('lg.studentPlaceholder')" maxlength="80" />
                </div>
                <div class="field">
                  <label class="label">{{ t('lg.report') }}</label>
                  <textarea class="textarea" v-model="report" rows="11" :placeholder="t('lg.reportPlaceholder')"></textarea>
                  <div class="hint">{{ report.length }} {{ t('lg.chars') }} · {{ t('lg.reportHint') }}</div>
                </div>
                <div class="field">
                  <label class="label">{{ t('lg.code') }}</label>
                  <textarea class="textarea mono" v-model="code" rows="9" spellcheck="false" :placeholder="t('lg.codePlaceholder')"></textarea>
                  <div class="hint">{{ code.length }} {{ t('lg.chars') }} · {{ t('lg.codeHint') }}</div>
                </div>
                <div class="row between">
                  <span class="hint">{{ t('lg.privacy') }}</span>
                  <button class="btn btn-primary" :disabled="loading || !canAnalyze" @click="analyze">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ loading ? t('lg.analyzing') : t('lg.analyze') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 评分流程说明，帮助第一次使用的学生理解依据 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('lg.howTitle') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('lg.step1') }}</li>
                  <li>{{ t('lg.step2') }}</li>
                  <li>{{ t('lg.step3') }}</li>
                  <li>{{ t('lg.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果区域 -->
          <div class="stack">
            <!-- ↓ 初始空状态：解释这个工具会做什么 -->
            <div v-if="!result && !loading" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="chart" :size="26" /></div>
                <div class="empty-title">{{ t('lg.emptyTitle') }}</div>
                <div class="empty-text">{{ t('lg.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap;">
                  <span class="badge">AST checks</span>
                  <span class="badge">Ridge regression</span>
                  <span class="badge">LSA similarity</span>
                  <span class="badge">AdaBoost</span>
                </div>
              </div>
            </div>

            <!-- ↓ 加载状态 -->
            <div v-if="loading" class="card">
              <div class="card-body center" style="padding:48px 20px;">
                <span class="btn-spinner"></span>
                <p class="muted small mt-8">{{ t('lg.loadingTitle') }}</p>
              </div>
            </div>

            <!-- ↓ 结果：总分卡 + 仪表盘 -->
            <template v-if="result">
              <section class="card">
                <div class="card-body">
                  <div class="grid grid-2">
                    <div>
                      <div class="stat-label">{{ t('lg.score') }} · {{ result.student_name }}</div>
                      <div class="row" style="gap:10px;align-items:baseline;margin-top:4px;">
                        <span style="font-size:46px;font-weight:700;line-height:1;">{{ result.score }}</span>
                        <span class="badge" :class="bandBadge(result.band.key)" style="font-size:12.5px;padding:4px 10px;">{{ result.band[locale] || result.band.en }}</span>
                      </div>
                      <div class="bar mt-8">
                        <div class="bar-fill" :style="{ width: result.score + '%', background: scoreColor(result.score) }"></div>
                      </div>
                      <div class="kv mt-8"><span class="faint">{{ t('lg.confidence') }}</span><span class="mono">{{ Math.round(result.confidence * 100) }}%</span></div>
                    </div>
                    <!-- ↓ ECharts 仪表盘容器：渲染在 renderGauge() 中 -->
                    <div ref="gauge" class="chart sm" style="height:180px;"></div>
                  </div>
                  <div class="divider"></div>
                  <!-- ↓ 集成模型的三个组成部分：Ridge、量规、树等级、及格概率 -->
                  <div class="grid grid-4">
                    <div>
                      <div class="stat-label">{{ t('lg.ridge') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ result.components.ridge === null ? '—' : result.components.ridge }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('lg.rubricScore') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ result.components.rubric }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('lg.treeBand') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ result.components.tree_band || '—' }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('lg.passProb') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ Math.round(result.components.pass_probability * 100) }}%</div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 六维量规分解 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('lg.criteria') }}</div>
                  <span class="badge">{{ result.criteria.length }}</span>
                </div>
                <div class="card-body">
                  <div v-for="criterion in result.criteria" :key="criterion.key" style="margin-bottom:12px;">
                    <div class="between">
                      <span class="small">
                        <span class="strong">{{ criterion[locale] || criterion.en }}</span>
                        <span class="faint"> · {{ t('lg.weight') }} {{ Math.round(criterion.weight * 100) }}%</span>
                      </span>
                      <span class="mono small">{{ criterion.score }}</span>
                    </div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: criterion.score + '%', background: scoreColor(criterion.score) }"></div></div>
                    <div class="small muted" style="margin-top:4px;">{{ locale === 'zh' ? criterion.comment_zh : criterion.comment_en }}</div>
                  </div>
                </div>
              </section>

              <!-- ↓ 个性化建议：每条都带证据 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('lg.advice') }}</div>
                  <span class="badge badge-accent">{{ t('lg.personalized') }}</span>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="(item, index) in result.advice" :key="index" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="row" style="margin-bottom:4px;"><Icon name="spark" :size="14" /><span class="strong small">{{ locale === 'zh' ? item.title_zh : item.title_en }}</span></div>
                        <p class="small" style="margin:0 0 6px;">{{ locale === 'zh' ? item.text_zh : item.text_en }}</p>
                        <div v-for="(evidence, evidenceIndex) in item.evidence" :key="evidenceIndex" class="faint small">• {{ locale === 'zh' ? evidence.zh : evidence.en }}</div>
                      </div>
                    </div>
                  </div>
                  <!-- ↓ 离线语料检索到的参考提示 -->
                  <div v-if="result.reference_tip" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="row" style="margin-bottom:4px;"><Icon name="book" :size="14" /><span class="strong small">{{ t('lg.referenceTip') }}</span></div>
                      <p class="small muted" style="margin:0;">{{ result.reference_tip[locale] || result.reference_tip.en }}</p>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 静态检查发现 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('lg.findings') }}</div>
                  <span class="badge">{{ result.findings.length }}</span>
                </div>
                <div class="card-body">
                  <div v-if="result.findings.length === 0" class="muted small">{{ t('lg.noFindings') }}</div>
                  <div v-else class="stack">
                    <div v-for="(finding, index) in result.findings" :key="index" class="row" style="align-items:flex-start;">
                      <span class="badge" :class="severityBadge(finding.severity)">{{ finding.severity }}</span>
                      <div>
                        <div class="small">{{ locale === 'zh' ? finding.message_zh : finding.message_en }}</div>
                        <div class="faint small mono" v-if="finding.line">line {{ finding.line }} · {{ finding.rule }}</div>
                        <div class="faint small mono" v-else>{{ finding.rule }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 章节切分与元信息 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('lg.sections') }}</div></div>
                <div class="card-body">
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="section in result.sections" :key="section.key" class="badge badge-accent">{{ section[locale] || section.en }} · {{ section.chars }}</span>
                    <span v-if="result.sections.length === 0" class="muted small">{{ t('lg.noSections') }}</span>
                  </div>
                  <div class="divider"></div>
                  <div class="grid grid-3">
                    <div class="kv"><span class="faint">{{ t('lg.reportChars') }}</span><span class="mono">{{ result.meta.report_chars }}</span></div>
                    <div class="kv"><span class="faint">{{ t('lg.codeLines') }}</span><span class="mono">{{ result.meta.code_lines }}</span></div>
                    <div class="kv"><span class="faint">{{ t('lg.similarity') }}</span><span class="mono">{{ Math.round(result.meta.similarity * 100) }}%</span></div>
                    <div class="kv"><span class="faint">{{ t('lg.numbers') }}</span><span class="mono">{{ result.meta.numbers }}</span></div>
                    <div class="kv"><span class="faint">{{ t('lg.methodHits') }}</span><span class="mono">{{ result.meta.method_hits }}</span></div>
                    <div class="kv"><span class="faint">{{ t('lg.reflectionHits') }}</span><span class="mono">{{ result.meta.reflection_hits }}</span></div>
                  </div>
                </div>
              </section>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,      // ↑ 平台 API 引用，模板里用它调用 toast 等。
                student: "",          // ↑ 学生姓名。
                report: "",           // ↑ 报告文本。
                code: "",             // ↑ Python 代码。
                loading: false,       // ↑ 请求进行中。
                result: null,         // ↑ 最近一次评分结果。
                error: "",            // ↑ 错误信息。
                sampleReport: "",     // ↑ 示例报告缓存。
                sampleCode: "",       // ↑ 示例代码缓存。
                chart: null,          // ↑ ECharts 实例。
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
            // ↓ 至少有一项输入才能点击“分析”。
            canAnalyze() {
                return this.report.trim().length > 0 || this.code.trim().length > 0;
            },
        },
        // ↓ 挂载：预加载示例，避免第一次点击时等待网络。
        mounted() {
            this.fetchSamples();
        },
        // ↓ 卸载：销毁图表，释放 ECharts 内部定时器与画布。
        beforeUnmount() {
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板的小工具。
            bandBadge: bandBadge,
            // ↓ 分数颜色。
            scoreColor: scoreColor,
            // ↓ 严重度徽标。
            severityBadge: severityBadge,
            // ↓ 拉取示例报告与代码。
            fetchSamples() {
                // ↓ 已缓存则跳过。
                if (this.sampleReport) return;
                window.AIP.api.get("/api/domain/samples").then((data) => {
                    // ↓ 保存示例。
                    this.sampleReport = data.report || "";
                    this.sampleCode = data.code || "";
                }).catch(() => {
                    // ↓ 示例失败不影响主流程，静默处理。
                });
            },
            // ↓ 载入示例。
            loadSample() {
                // ↓ 先确保缓存存在。
                this.fetchSamples();
                // ↓ 填充表单。
                this.report = this.sampleReport;
                this.code = this.sampleCode;
                // ↓ 给出反馈。
                window.AIP.toast(window.AIP.t("lg.sampleLoaded"), "info");
            },
            // ↓ 重置表单与结果。
            reset() {
                // ↓ 清空输入。
                this.student = "";
                this.report = "";
                this.code = "";
                // ↓ 清空结果与错误。
                this.result = null;
                this.error = "";
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 提交评分。
            async analyze() {
                // ↓ 输入校验：两项都空直接提示。
                if (!this.canAnalyze) {
                    window.AIP.toast(window.AIP.t("lg.needInput"), "error");
                    return;
                }
                // ↓ 防重复点击。
                if (this.loading) return;
                // ↓ 进入加载态。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 调用后端分析接口。
                    const data = await window.AIP.api.post("/api/domain/analyze", {
                        report: this.report,
                        code: this.code,
                        student_name: this.student || "Anonymous",
                    });
                    // ↓ 补上姓名，模板直接展示。
                    data.result.student_name = data.student_name;
                    // ↓ 保存结果。
                    this.result = data.result;
                    // ↓ 渲染仪表盘。
                    this.$nextTick(this.renderGauge);
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("lg.analyzed"), "success");
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 退出加载态。
                    this.loading = false;
                }
            },
            // ↓ 渲染总分仪表盘。
            renderGauge() {
                // ↓ 没有结果或容器就直接返回。
                if (!this.result || !this.$refs.gauge) return;
                // ↓ 分数与颜色。
                const score = Number(this.result.score) || 0;
                const color = scoreColor(score);
                // ↓ ECharts 仪表盘配置：隐藏指针，用进度环 + 中心数字表达分数。
                const option = {
                    backgroundColor: "transparent",
                    series: [{
                        type: "gauge",
                        startAngle: 210,
                        endAngle: -30,
                        min: 0,
                        max: 100,
                        radius: "92%",
                        progress: {show: true, width: 10, itemStyle: {color: color}},
                        axisLine: {lineStyle: {width: 10, color: [[1, "#e2e8f0"]]}},
                        axisTick: {show: false},
                        splitLine: {show: false},
                        axisLabel: {show: false},
                        pointer: {show: false},
                        anchor: {show: false},
                        title: {show: false},
                        detail: {
                            valueAnimation: true,
                            formatter: "{value}",
                            fontSize: 30,
                            fontWeight: 700,
                            offsetCenter: [0, "6%"],
                            color: color,
                        },
                        data: [{value: score}],
                    }],
                };
                // ↓ 重建实例，避免重复绑定事件导致内存泄漏。
                if (this.chart) this.chart.dispose();
                this.chart = window.AIP.chart(this.$refs.gauge, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       二、批量批改
       ------------------------------------------------------------------ */
    const BatchView = {
        // ↓ 组件名。
        name: "LabGraderBatch",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 标题与操作 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('lg.batchTitle') }}</h1>
            <p class="page-sub">{{ t('lg.batchSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="clearAll"><Icon name="refresh" :size="15" /> {{ t('lg.clear') }}</button>
          </div>
        </div>

        <!-- ↓ 错误提示 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="justify-content:space-between;">
            <div class="row"><Icon name="alert" :size="18" /><span class="small">{{ error }}</span></div>
            <button class="btn btn-sm btn-ghost" @click="grade">{{ t('lg.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 数据来源：上传 CSV / 粘贴 CSV / 载入演示班级 -->
        <section class="card">
          <div class="card-head">
            <div class="card-title">{{ t('lg.addTitle') }}</div>
            <span class="badge badge-accent">{{ t('lg.csvFormat') }}</span>
          </div>
          <div class="card-body">
            <div class="grid grid-2">
              <div class="field">
                <label class="label">{{ t('lg.csvFile') }}</label>
                <input class="input" type="file" accept=".csv,text/csv" @change="onFile" ref="fileInput" />
                <div class="hint">{{ t('lg.csvHint') }}</div>
              </div>
              <div class="field">
                <label class="label">{{ t('lg.csvPaste') }}</label>
                <textarea class="textarea mono" v-model="csvText" rows="6" :placeholder="t('lg.csvPlaceholder')"></textarea>
                <div class="row" style="justify-content:flex-end;gap:6px;">
                  <button class="btn btn-sm btn-ghost" @click="loadDemo" :disabled="loading">
                    <Icon name="users" :size="14" /> {{ t('lg.loadDemo') }}
                  </button>
                  <button class="btn btn-sm btn-primary" @click="parseText" :disabled="!csvText.trim()">
                    <Icon name="plus" :size="14" /> {{ t('lg.parse') }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 待批改名单预览 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('lg.preview') }}</div>
            <span class="badge">{{ items.length }} {{ t('lg.submissions') }}</span>
          </div>
          <div class="card-body flush">
            <div v-if="items.length === 0" class="empty" style="padding:36px 20px;">
              <div class="empty-icon"><Icon name="users" /></div>
              <div class="empty-title">{{ t('lg.noItems') }}</div>
              <div class="empty-text">{{ t('lg.noItemsText') }}</div>
            </div>
            <template v-else>
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('lg.student') }}</th>
                      <th>{{ t('lg.reportChars') }}</th>
                      <th>{{ t('lg.codeLines') }}</th>
                      <th class="right">{{ t('lg.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(item, index) in items" :key="index">
                      <td class="strong">{{ item.name }}</td>
                      <td class="mono">{{ item.report.length }}</td>
                      <td class="mono">{{ countLines(item.code) }}</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-danger" @click="removeItem(index)">{{ t('lg.remove') }}</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="card-body row between">
                <span class="hint">{{ t('lg.batchHint') }}</span>
                <button class="btn btn-primary" :disabled="loading" @click="grade">
                  <span v-if="loading" class="btn-spinner"></span>
                  <Icon v-else name="play" :size="15" />
                  <span>{{ loading ? t('lg.grading') : t('lg.gradeAll') }}</span>
                </button>
              </div>
            </template>
          </div>
        </section>

        <!-- ↓ 批量结果：统计卡 + 分布图 + 明细表 -->
        <template v-if="summary">
          <div class="grid grid-4 mt-16">
            <div class="card stat-card">
              <div class="stat-label">{{ t('lg.totalStudents') }}</div>
              <div class="stat-value">{{ summary.count }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('lg.averageScore') }}</div>
              <div class="stat-value">{{ summary.average }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('lg.passRate') }}</div>
              <div class="stat-value">{{ Math.round(summary.pass_rate * 100) }}%</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('lg.highest') }}</div>
              <div class="stat-value">{{ highestScore }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('lg.distribution') }}</div></div>
              <div class="card-body"><div ref="chart" class="chart"></div></div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('lg.bands') }}</div></div>
              <div class="card-body">
                <div v-for="band in summary.bands" :key="band.key" class="kv" style="padding:6px 0;">
                  <span class="row"><span class="badge" :class="bandBadge(band.key)">{{ band.key }}</span><span class="small">{{ band[locale] || band.en }}</span></span>
                  <span class="mono">{{ band.count }}</span>
                </div>
              </div>
            </section>
          </div>

          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('lg.results') }}</div></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('lg.student') }}</th>
                      <th>{{ t('lg.score') }}</th>
                      <th>{{ t('lg.band') }}</th>
                      <th>{{ t('lg.confidence') }}</th>
                      <th class="right">{{ t('lg.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in summary.items" :key="row.id">
                      <td class="strong">{{ row.name }}</td>
                      <td class="mono">{{ row.score }}</td>
                      <td><span class="badge" :class="bandBadge(row.band.key)">{{ row.band[locale] || row.band.en }}</span></td>
                      <td class="mono">{{ Math.round(row.confidence * 100) }}%</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-ghost" @click="openDetail(row)">{{ t('lg.view') }}</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </template>

        <!-- ↓ 明细弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail.submission.student_name }} · {{ detail.submission.score }} · {{ detail.result.band[locale] || detail.result.band.en }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('lg.criteria') }}</div>
                  <div v-for="criterion in detail.result.criteria" :key="criterion.key" style="margin-bottom:10px;">
                    <div class="between"><span class="small">{{ criterion[locale] || criterion.en }}</span><span class="mono small">{{ criterion.score }}</span></div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: criterion.score + '%', background: scoreColor(criterion.score) }"></div></div>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('lg.findings') }}</div>
                  <div v-if="detail.result.findings.length === 0" class="muted small">{{ t('lg.noFindings') }}</div>
                  <div v-for="(finding, index) in detail.result.findings" :key="index" class="small" style="margin-bottom:6px;">
                    <span class="badge" :class="severityBadge(finding.severity)">{{ finding.severity }}</span>
                    <span class="muted">{{ locale === 'zh' ? finding.message_zh : finding.message_en }}</span>
                  </div>
                  <div class="label mt-16">{{ t('lg.advice') }}</div>
                  <div v-for="(item, index) in detail.result.advice" :key="index" class="small" style="margin-bottom:6px;">
                    <span class="strong">{{ locale === 'zh' ? item.title_zh : item.title_en }}：</span>
                    <span class="muted">{{ locale === 'zh' ? item.text_zh : item.text_en }}</span>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('lg.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,     // ↑ 平台 API。
                csvText: "",         // ↑ 粘贴的 CSV 文本。
                items: [],           // ↑ 待批改名单。
                loading: false,      // ↑ 批量批改进行中。
                summary: null,       // ↑ 批量结果（含统计、分布、明细）。
                error: "",           // ↑ 错误信息。
                detail: null,        // ↑ 明细弹窗数据。
                chart: null,         // ↑ 分布图实例。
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
            // ↓ 结果中的最高分。
            highestScore() {
                // ↓ 没有结果返回 0。
                if (!this.summary || !this.summary.items.length) return 0;
                // ↓ 取最大分数。
                return Math.max.apply(null, this.summary.items.map(function (row) {
                    return row.score;
                }));
            },
        },
        // ↓ 卸载时销毁图表。
        beforeUnmount() {
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板工具。
            bandBadge: bandBadge,
            // ↓ 分数颜色。
            scoreColor: scoreColor,
            // ↓ 严重度徽标。
            severityBadge: severityBadge,
            // ↓ 统计代码行数（去掉末尾空行干扰）。
            countLines(code) {
                // ↓ 空代码为 0 行。
                if (!code) return 0;
                // ↓ 按换行拆分并去掉末尾空串。
                return code.replace(/\s+$/, "").split("\n").length;
            },
            // ↓ 选择 CSV 文件后本地读取，不经过上传接口，避免额外存储。
            onFile(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 没有文件就返回。
                if (!file) return;
                // ↓ FileReader 是浏览器内置的文件读取器。
                const reader = new FileReader();
                // ↓ 读取完成后写入文本框并解析。
                reader.onload = () => {
                    // ↓ 结果可能是字符串。
                    this.csvText = String(reader.result || "");
                    // ↓ 立即解析。
                    this.parseText();
                };
                // ↓ 以 UTF-8 读取，兼容中文姓名。
                reader.readAsText(file, "utf-8");
                // ↓ 清空 input，保证同一个文件可以再次选择。
                event.target.value = "";
            },
            // ↓ 解析 CSV 文本为待批改条目。
            parseText() {
                // ↓ 清空旧错误。
                this.error = "";
                // ↓ 解析二维数组。
                const rows = parseCsv(this.csvText || "");
                // ↓ 空内容提示。
                if (rows.length === 0) {
                    window.AIP.toast(window.AIP.t("lg.parseEmpty"), "error");
                    return;
                }
                // ↓ 表头小写化。
                const header = rows[0].map(function (cell) {
                    return String(cell).trim().toLowerCase();
                });
                // ↓ 查找列下标的小工具。
                const indexOf = function (candidates) {
                    for (let i = 0; i < candidates.length; i += 1) {
                        const position = header.indexOf(candidates[i]);
                        if (position >= 0) return position;
                    }
                    return -1;
                };
                // ↓ 识别姓名、报告、代码三列，兼容中文表头。
                let nameIndex = indexOf(["name", "student", "student_name", "姓名", "学生"]);
                let reportIndex = indexOf(["report", "text", "report_text", "报告", "正文"]);
                let codeIndex = indexOf(["code", "python", "code_text", "代码"]);
                // ↓ 是否识别到表头。
                const hasHeader = nameIndex >= 0 || reportIndex >= 0 || codeIndex >= 0;
                // ↓ 没有表头时按固定顺序。
                if (!hasHeader) {
                    nameIndex = 0;
                    reportIndex = 1;
                    codeIndex = 2;
                }
                // ↓ 起始行。
                const start = hasHeader ? 1 : 0;
                // ↓ 解析出的条目。
                const parsed = [];
                // ↓ 逐行处理。
                for (let i = start; i < rows.length && parsed.length < 60; i += 1) {
                    // ↓ 当前行。
                    const row = rows[i];
                    // ↓ 安全取单元格。
                    const cell = function (index) {
                        // ↓ 越界或未识别返回空串。
                        return index >= 0 && index < row.length ? String(row[index]).trim() : "";
                    };
                    // ↓ 字段。
                    const name = cell(nameIndex) || ("Student " + (parsed.length + 1));
                    const report = cell(reportIndex);
                    const code = cell(codeIndex);
                    // ↓ 两项都空则跳过。
                    if (!report && !code) continue;
                    // ↓ 追加。
                    parsed.push({name: name.slice(0, 80), report: report.slice(0, 20000), code: code.slice(0, 20000)});
                }
                // ↓ 与已有名单合并。
                this.items = this.items.concat(parsed);
                // ↓ 提示数量。
                window.AIP.toast(window.AIP.t("lg.parsed") + " " + parsed.length, "success");
            },
            // ↓ 载入 8 份演示班级提交。
            async loadDemo() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 加载。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 请求演示数据。
                    const data = await window.AIP.api.get("/api/domain/batch/samples");
                    // ↓ 转成前端条目结构。
                    this.items = (data.items || []).map(function (item) {
                        return {name: item.name || "Student", report: item.report || "", code: item.code || ""};
                    });
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("lg.demoLoaded"), "info");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 删除一个待批改条目。
            removeItem(index) {
                // ↓ splice 原地删除。
                this.items.splice(index, 1);
            },
            // ↓ 清空所有状态。
            clearAll() {
                // ↓ 清空名单与结果。
                this.items = [];
                this.summary = null;
                this.csvText = "";
                this.error = "";
                this.detail = null;
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 批量评分。
            async grade() {
                // ↓ 没有条目就提示。
                if (this.items.length === 0) {
                    window.AIP.toast(window.AIP.t("lg.needItems"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 进入加载态。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 调用批量接口。
                    const data = await window.AIP.api.post("/api/domain/batch", {items: this.items});
                    // ↓ 保存汇总。
                    this.summary = data;
                    // ↓ 渲染分布图。
                    this.$nextTick(this.renderChart);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("lg.batchDone"), "success");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 渲染成绩分布柱状图。
            renderChart() {
                // ↓ 无数据或容器则返回。
                if (!this.summary || !this.$refs.chart) return;
                // ↓ 区间标签。
                const bins = this.summary.distribution.map(function (row) {
                    return row.bin;
                });
                // ↓ 每个区间的数量。
                const counts = this.summary.distribution.map(function (row) {
                    return row.count;
                });
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ ECharts 配置：柱状图比饼图更容易比较各分数段人数。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 40, right: 16, top: 24, bottom: 28},
                    tooltip: {trigger: "axis"},
                    xAxis: {type: "category", data: bins, axisLine: {lineStyle: {color: "#cbd5e1"}}},
                    yAxis: {type: "value", minInterval: 1, splitLine: {lineStyle: {color: "#e2e8f0"}}},
                    series: [{
                        type: "bar",
                        data: counts,
                        barWidth: "46%",
                        itemStyle: {color: accent, borderRadius: [6, 6, 0, 0]},
                        label: {show: true, position: "top", color: "#64748b", fontSize: 11},
                    }],
                };
                // ↓ 重建实例。
                if (this.chart) this.chart.dispose();
                this.chart = window.AIP.chart(this.$refs.chart, option);
            },
            // ↓ 打开某位学生的明细。
            async openDetail(row) {
                try {
                    // ↓ 详情接口。
                    this.detail = await window.AIP.api.get("/api/domain/submissions/" + row.id);
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭弹窗。
            closeDetail() {
                this.detail = null;
            },
        },
    };

    /* ------------------------------------------------------------------
       三、量规指南
       ------------------------------------------------------------------ */
    const RubricView = {
        // ↓ 组件名。
        name: "LabGraderRubric",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 标题与刷新 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('lg.rubricTitle') }}</h1>
            <p class="page-sub">{{ t('lg.rubricSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load" :disabled="loading"><Icon name="refresh" :size="15" /> {{ t('lg.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误状态 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="justify-content:space-between;">
            <div class="row"><Icon name="alert" :size="18" /><span class="small">{{ error }}</span></div>
            <button class="btn btn-sm btn-ghost" @click="load">{{ t('lg.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading && !rubric" class="card">
          <div class="card-body center" style="padding:48px 20px;"><span class="btn-spinner"></span></div>
        </div>

        <!-- ↓ 量规内容 -->
        <template v-if="rubric">
          <div class="grid grid-2">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('lg.criteriaTitle') }}</div>
                <span class="badge badge-accent">{{ rubric.criteria.length }} {{ t('lg.dimensions') }}</span>
              </div>
              <div class="card-body flush">
                <div class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('lg.criterion') }}</th>
                        <th>{{ t('lg.weight') }}</th>
                        <th>{{ t('lg.desc') }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="criterion in rubric.criteria" :key="criterion.key">
                        <td>
                          <div class="strong small">{{ criterion[locale] || criterion.en }}</div>
                          <div class="faint mono">{{ criterion.key }}</div>
                        </td>
                        <td class="mono">{{ Math.round(criterion.weight * 100) }}%</td>
                        <td class="small muted">{{ locale === 'zh' ? criterion.desc_zh : criterion.desc_en }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>

            <div class="stack">
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('lg.bands') }}</div></div>
                <div class="card-body">
                  <div v-for="band in rubric.bands" :key="band.key" class="kv" style="padding:6px 0;">
                    <span class="row"><span class="badge" :class="bandBadge(band.key)">{{ band.key }}</span><span class="small">{{ band[locale] || band.en }}</span></span>
                    <span class="mono">≥ {{ band.min }}</span>
                  </div>
                </div>
              </section>

              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('lg.requiredSections') }}</div></div>
                <div class="card-body">
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="section in rubric.required_sections" :key="section.key" class="badge">{{ section[locale] || section.en }}</span>
                  </div>
                  <div class="label mt-16">{{ t('lg.methodKeywords') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="word in rubric.method_keywords.slice(0, 16)" :key="word" class="chip">{{ word }}</span>
                  </div>
                </div>
              </section>
            </div>
          </div>
        </template>

        <!-- ↓ 模型卡片 -->
        <section v-if="model" class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('lg.modelCard') }}</div>
            <span class="badge">{{ model.version }}</span>
          </div>
          <div class="card-body">
            <div class="grid grid-4">
              <div class="stat-card" style="box-shadow:none;">
                <div class="stat-label">{{ t('lg.mae') }}</div>
                <div class="stat-value">{{ model.metrics.mae }}</div>
                <div class="stat-foot">{{ t('lg.testSet') }} {{ model.metrics.test_size }}</div>
              </div>
              <div class="stat-card" style="box-shadow:none;">
                <div class="stat-label">R²</div>
                <div class="stat-value">{{ model.metrics.r2 }}</div>
                <div class="stat-foot">{{ t('lg.trainR2') }} {{ model.metrics.train_r2 }}</div>
              </div>
              <div class="stat-card" style="box-shadow:none;">
                <div class="stat-label">{{ t('lg.bandAcc') }}</div>
                <div class="stat-value">{{ Math.round(model.metrics.band_accuracy * 100) }}%</div>
                <div class="stat-foot">{{ t('lg.decisionTree') }}</div>
              </div>
              <div class="stat-card" style="box-shadow:none;">
                <div class="stat-label">{{ t('lg.passAcc') }}</div>
                <div class="stat-value">{{ Math.round(model.metrics.pass_accuracy * 100) }}%</div>
                <div class="stat-foot">AdaBoost</div>
              </div>
            </div>
            <p class="hint mt-16">{{ t('lg.modelNote') }}</p>
            <div class="divider"></div>
            <div class="label">{{ t('lg.features') }} · {{ model.features.length }}</div>
            <div class="grid grid-3">
              <div v-for="feature in model.features" :key="feature.key">
                <div class="mono small">{{ feature.key }}</div>
                <div class="faint small">{{ feature[locale] || feature.en }}</div>
              </div>
            </div>
            <div class="hint mt-16">{{ t('lg.trainedAt') }} {{ model.trained_at }}</div>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,   // ↑ 平台 API。
                rubric: null,      // ↑ 量规对象。
                model: null,       // ↑ 模型卡片。
                loading: false,    // ↑ 加载中。
                error: "",         // ↑ 错误信息。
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
        // ↓ 挂载时加载。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            bandBadge: bandBadge,
            // ↓ 并行加载量规与模型信息。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 进入加载。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ Promise.all 并行请求，缩短等待时间。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/rubric"),
                        window.AIP.api.get("/api/domain/model"),
                    ]);
                    // ↓ 保存。
                    this.rubric = results[0].rubric;
                    this.model = results[1];
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、历史记录
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "LabGraderHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 标题与刷新 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('lg.historyTitle') }}</h1>
            <p class="page-sub">{{ t('lg.historySub') }}</p>
          </div>
          <div class="page-actions">
            <!-- ↓ 管理员可切换查看全部用户 -->
            <label v-if="isAdmin" class="row small" style="gap:6px;cursor:pointer;">
              <input type="checkbox" v-model="showAll" @change="load" />
              <span>{{ t('lg.showAll') }}</span>
            </label>
            <button class="btn btn-ghost" @click="load" :disabled="loading"><Icon name="refresh" :size="15" /> {{ t('lg.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误状态 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="justify-content:space-between;">
            <div class="row"><Icon name="alert" :size="18" /><span class="small">{{ error }}</span></div>
            <button class="btn btn-sm btn-ghost" @click="load">{{ t('lg.retry') }}</button>
          </div>
        </div>

        <section class="card">
          <div class="card-body flush">
            <!-- ↓ 加载状态 -->
            <div v-if="loading" class="table-empty">{{ t('lg.loading') }}</div>
            <!-- ↓ 空状态 -->
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('lg.noHistory') }}</div>
              <div class="empty-text">{{ t('lg.noHistoryText') }}</div>
            </div>
            <!-- ↓ 数据表 -->
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('lg.student') }}</th>
                    <th>{{ t('lg.score') }}</th>
                    <th>{{ t('lg.band') }}</th>
                    <th>{{ t('lg.confidence') }}</th>
                    <th>{{ t('lg.source') }}</th>
                    <th>{{ t('lg.created') }}</th>
                    <th class="right">{{ t('lg.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td class="strong">{{ item.student_name }}</td>
                    <td class="mono">{{ item.score }}</td>
                    <td><span class="badge" :class="bandBadge(item.band.key)">{{ item.band[locale] || item.band.en }}</span></td>
                    <td class="mono">{{ Math.round(item.confidence * 100) }}%</td>
                    <td><span class="badge" :class="item.source === 'batch' ? 'badge-info' : ''">{{ item.source }}</span></td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('lg.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('lg.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="close">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail.submission.student_name }} · {{ detail.submission.score }} · {{ detail.result.band[locale] || detail.result.band.en }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('lg.criteria') }}</div>
                  <div v-for="criterion in detail.result.criteria" :key="criterion.key" style="margin-bottom:10px;">
                    <div class="between"><span class="small">{{ criterion[locale] || criterion.en }}</span><span class="mono small">{{ criterion.score }}</span></div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: criterion.score + '%', background: scoreColor(criterion.score) }"></div></div>
                  </div>
                  <div class="label mt-16">{{ t('lg.sections') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="section in detail.result.sections" :key="section.key" class="badge badge-accent">{{ section[locale] || section.en }}</span>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('lg.advice') }}</div>
                  <div v-for="(item, index) in detail.result.advice" :key="index" class="small" style="margin-bottom:8px;">
                    <div class="strong">{{ locale === 'zh' ? item.title_zh : item.title_en }}</div>
                    <div class="muted">{{ locale === 'zh' ? item.text_zh : item.text_en }}</div>
                  </div>
                  <div class="label mt-16">{{ t('lg.findings') }}</div>
                  <div v-if="detail.result.findings.length === 0" class="muted small">{{ t('lg.noFindings') }}</div>
                  <div v-for="(finding, index) in detail.result.findings" :key="index" class="small" style="margin-bottom:6px;">
                    <span class="badge" :class="severityBadge(finding.severity)">{{ finding.severity }}</span>
                    <span class="muted">{{ locale === 'zh' ? finding.message_zh : finding.message_en }}</span>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('lg.close') }}</button>
              <button class="btn btn-danger" @click="remove(detail.submission)">{{ t('lg.delete') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,   // ↑ 平台 API。
                items: [],         // ↑ 历史列表。
                loading: false,    // ↑ 加载中。
                error: "",         // ↑ 错误信息。
                detail: null,      // ↑ 详情数据。
                showAll: false,    // ↑ 管理员是否查看全部。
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
            // ↓ 是否管理员。
            isAdmin() {
                return !!(window.AIP.state.user && window.AIP.state.user.role === "admin");
            },
        },
        // ↓ 挂载时加载。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            bandBadge: bandBadge,
            scoreColor: scoreColor,
            severityBadge: severityBadge,
            // ↓ 复用平台的日期格式化函数。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 加载历史。
            async load() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 进入加载。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 管理员且勾选“全部”时附加参数。
                    const path = this.isAdmin && this.showAll ? "/api/domain/history?all=1" : "/api/domain/history";
                    // ↓ 请求。
                    const data = await window.AIP.api.get(path);
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                try {
                    // ↓ 请求详情。
                    this.detail = await window.AIP.api.get("/api/domain/submissions/" + item.id);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            close() {
                this.detail = null;
            },
            // ↓ 删除提交。
            async remove(item) {
                // ↓ 二次确认，删除不可恢复。
                const ok = await window.AIP.confirm(window.AIP.t("lg.delete"), window.AIP.t("lg.deleteConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 删除接口。
                    await window.AIP.api.del("/api/domain/submissions/" + item.id);
                    // ↓ 关闭弹窗（如果正在展示被删记录）。
                    this.detail = null;
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("lg.deleted"), "success");
                    // ↓ 刷新列表。
                    this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入批改工作台。
        home: "grader",
        // ↓ 四个业务视图，按顺序显示在侧边栏。
        views: [
            {
                key: "grader",
                icon: "spark",
                label: {en: "Grader workspace", zh: "批改工作台"},
                roles: ["user", "admin"],
                component: GraderWorkspace
            },
            {
                key: "batch",
                icon: "users",
                label: {en: "Batch grading", zh: "批量批改"},
                roles: ["user", "admin"],
                component: BatchView
            },
            {
                key: "rubric",
                icon: "book",
                label: {en: "Rubric guide", zh: "量规指南"},
                roles: ["user", "admin"],
                component: RubricView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
        ],
        // ↓ 中英文案：键名统一以 lg. 开头，避免与平台内置文案冲突。
        i18n: {
            en: {
                "lg.title": "Lab report grader",
                "lg.subtitle": "Submit a report and Python code. Static AST checks, rubric features and a trained ensemble produce a score with evidence and advice.",
                "lg.loadSample": "Load sample",
                "lg.reset": "New grading",
                "lg.inputTitle": "Submission",
                "lg.studentName": "Student name",
                "lg.studentPlaceholder": "Optional, shown in history and batch tables",
                "lg.report": "Lab report",
                "lg.reportPlaceholder": "Paste the report. Use headings such as Objective, Method, Results, Analysis and Conclusion.",
                "lg.code": "Python code",
                "lg.codePlaceholder": "Paste the Python source file here…",
                "lg.reportHint": "Headings and numbers are detected automatically.",
                "lg.codeHint": "AST checks look for functions, loops, try/except and a main guard.",
                "lg.chars": "characters",
                "lg.privacy": "Everything stays on this machine.",
                "lg.offline": "Offline",
                "lg.analyze": "Grade submission",
                "lg.analyzing": "Grading…",
                "lg.needInput": "Please provide a report or some code.",
                "lg.sampleLoaded": "Sample report and code loaded.",
                "lg.analyzed": "Grading complete.",
                "lg.howTitle": "How the score is produced",
                "lg.step1": "Parse the report into the five required sections and extract rubric features.",
                "lg.step2": "Run AST-based checks for syntax, functions, loops, exceptions, naming and complexity.",
                "lg.step3": "Predict a score with Ridge regression and route the band with a decision tree.",
                "lg.step4": "Blend the rubric total, generate advice and cite evidence for every point.",
                "lg.emptyTitle": "Ready when you are",
                "lg.emptyText": "Load the sample to see a full breakdown, or paste your own report and code.",
                "lg.loadingTitle": "Running static checks and the grading ensemble…",
                "lg.retry": "Retry",
                "lg.score": "Score",
                "lg.confidence": "Confidence",
                "lg.band": "Band",
                "lg.ridge": "Ridge score",
                "lg.rubricScore": "Rubric total",
                "lg.treeBand": "Tree band",
                "lg.passProb": "Pass probability",
                "lg.criteria": "Rubric breakdown",
                "lg.weight": "weight",
                "lg.advice": "Personalized advice",
                "lg.personalized": "Evidence-based",
                "lg.referenceTip": "Reference tip from the offline corpus",
                "lg.findings": "Static findings",
                "lg.noFindings": "No static issues were found.",
                "lg.sections": "Detected sections",
                "lg.noSections": "No section headings were detected.",
                "lg.reportChars": "Report characters",
                "lg.codeLines": "Code lines",
                "lg.similarity": "Reference similarity",
                "lg.numbers": "Numeric values",
                "lg.methodHits": "Method terms",
                "lg.reflectionHits": "Reflection terms",
                "lg.batchTitle": "Batch grading",
                "lg.batchSub": "Paste or upload a CSV of class submissions, preview the roster, grade all reports and inspect the distribution.",
                "lg.addTitle": "Add submissions",
                "lg.csvFormat": "CSV: name, report, code",
                "lg.csvFile": "Upload CSV",
                "lg.csvHint": "A header row with name/report/code is detected automatically. Up to 60 rows.",
                "lg.csvPaste": "Paste CSV",
                "lg.csvPlaceholder": "name,report,code\nAlice,\"Objective...\",\"def main(): ...\"",
                "lg.parse": "Parse and add",
                "lg.loadDemo": "Load demo class",
                "lg.clear": "Clear",
                "lg.preview": "Roster",
                "lg.submissions": "submissions",
                "lg.noItems": "No submissions yet",
                "lg.noItemsText": "Upload a CSV, paste rows, or load the eight-student demo class.",
                "lg.actions": "Actions",
                "lg.remove": "Remove",
                "lg.batchHint": "Each submission is graded independently and saved to history.",
                "lg.gradeAll": "Grade all",
                "lg.grading": "Grading…",
                "lg.batchDone": "Batch grading complete.",
                "lg.needItems": "Please add at least one submission.",
                "lg.parseEmpty": "The CSV text is empty.",
                "lg.parsed": "Rows added:",
                "lg.demoLoaded": "Demo class loaded.",
                "lg.totalStudents": "Students",
                "lg.averageScore": "Average score",
                "lg.passRate": "Pass rate",
                "lg.highest": "Highest score",
                "lg.distribution": "Grade distribution",
                "lg.bands": "Bands",
                "lg.results": "Results",
                "lg.view": "View",
                "lg.close": "Close",
                "lg.rubricTitle": "Rubric guide",
                "lg.rubricSub": "Every score is the weighted sum of six criteria. The same rubric is used online and in the training data.",
                "lg.criteriaTitle": "Criteria and weights",
                "lg.dimensions": "dimensions",
                "lg.criterion": "Criterion",
                "lg.desc": "What it measures",
                "lg.requiredSections": "Required sections",
                "lg.methodKeywords": "Method vocabulary",
                "lg.modelCard": "Model card",
                "lg.mae": "MAE",
                "lg.testSet": "test samples",
                "lg.trainR2": "train R²",
                "lg.bandAcc": "Band accuracy",
                "lg.passAcc": "Pass accuracy",
                "lg.decisionTree": "decision tree",
                "lg.modelNote": "Ridge handles the continuous score, the decision tree routes the band, AdaBoost provides a pass probability, and the final score blends the model with the rubric total. Metrics are measured on a held-out 20% split.",
                "lg.features": "Features",
                "lg.trainedAt": "Trained at",
                "lg.refresh": "Refresh",
                "lg.historyTitle": "Submission history",
                "lg.historySub": "Every grading run is stored locally with its full breakdown, so you can compare revisions.",
                "lg.noHistory": "No submissions yet",
                "lg.noHistoryText": "Grade a report in the workspace or run a batch to see it here.",
                "lg.student": "Student",
                "lg.source": "Source",
                "lg.created": "Created",
                "lg.delete": "Delete",
                "lg.deleteConfirm": "Delete this submission and its section and criterion rows?",
                "lg.deleted": "Submission deleted.",
                "lg.showAll": "Show all users",
                "lg.loading": "Loading…",
            },
            zh: {
                "lg.title": "智能实验报告批改",
                "lg.subtitle": "提交实验报告与 Python 代码；系统执行 AST 静态检查、量规特征提取与集成模型预测，并给出分数、依据和改进建议。",
                "lg.loadSample": "载入示例",
                "lg.reset": "新建批改",
                "lg.inputTitle": "提交内容",
                "lg.studentName": "学生姓名",
                "lg.studentPlaceholder": "选填，会显示在历史与批量表格中",
                "lg.report": "实验报告",
                "lg.reportPlaceholder": "粘贴报告正文，建议使用实验目的、实验方法、实验结果、结果分析、结论等标题。",
                "lg.code": "Python 代码",
                "lg.codePlaceholder": "在这里粘贴 Python 源文件…",
                "lg.reportHint": "系统会自动识别章节标题与数字证据。",
                "lg.codeHint": "AST 检查会关注函数、循环、try/except 与主入口。",
                "lg.chars": "字符",
                "lg.privacy": "所有内容只保存在本机。",
                "lg.offline": "离线运行",
                "lg.analyze": "开始评分",
                "lg.analyzing": "评分中…",
                "lg.needInput": "请至少提供报告或代码。",
                "lg.sampleLoaded": "示例报告与代码已载入。",
                "lg.analyzed": "评分完成。",
                "lg.howTitle": "分数是如何产生的",
                "lg.step1": "把报告切分为五个标准章节，并提取量规特征。",
                "lg.step2": "用 AST 检查语法、函数、循环、异常、命名和复杂度。",
                "lg.step3": "Ridge 回归预测分数，决策树负责等级路由。",
                "lg.step4": "融合量规总分，生成建议并为每条结论附上证据。",
                "lg.emptyTitle": "随时开始",
                "lg.emptyText": "载入示例查看完整分解，或粘贴自己的报告与代码。",
                "lg.loadingTitle": "正在执行静态检查与集成评分…",
                "lg.retry": "重试",
                "lg.score": "得分",
                "lg.confidence": "置信度",
                "lg.band": "等级",
                "lg.ridge": "Ridge 分数",
                "lg.rubricScore": "量规总分",
                "lg.treeBand": "树预测等级",
                "lg.passProb": "及格概率",
                "lg.criteria": "量规分解",
                "lg.weight": "权重",
                "lg.advice": "个性化建议",
                "lg.personalized": "有据可查",
                "lg.referenceTip": "来自离线语料的参考提示",
                "lg.findings": "静态检查发现",
                "lg.noFindings": "没有发现静态问题。",
                "lg.sections": "识别到的章节",
                "lg.noSections": "没有识别到章节标题。",
                "lg.reportChars": "报告字符数",
                "lg.codeLines": "代码行数",
                "lg.similarity": "与参考报告相似度",
                "lg.numbers": "数字/指标数量",
                "lg.methodHits": "方法术语数",
                "lg.reflectionHits": "反思术语数",
                "lg.batchTitle": "批量批改",
                "lg.batchSub": "粘贴或上传班级 CSV，预览名单后一次性评分，并查看成绩分布。",
                "lg.addTitle": "添加提交",
                "lg.csvFormat": "CSV：姓名, 报告, 代码",
                "lg.csvFile": "上传 CSV",
                "lg.csvHint": "自动识别 name/report/code 表头，最多 60 行。",
                "lg.csvPaste": "粘贴 CSV",
                "lg.csvPlaceholder": "姓名,报告,代码\n张三,\"实验目的…\",\"def main(): …\"",
                "lg.parse": "解析并添加",
                "lg.loadDemo": "载入演示班级",
                "lg.clear": "清空",
                "lg.preview": "待批改名单",
                "lg.submissions": "份提交",
                "lg.noItems": "还没有待批改提交",
                "lg.noItemsText": "上传 CSV、粘贴行，或载入 8 人的演示班级。",
                "lg.actions": "操作",
                "lg.remove": "移除",
                "lg.batchHint": "每个提交独立评分，并写入历史记录。",
                "lg.gradeAll": "全部评分",
                "lg.grading": "评分中…",
                "lg.batchDone": "批量评分完成。",
                "lg.needItems": "请至少添加一份提交。",
                "lg.parseEmpty": "CSV 内容为空。",
                "lg.parsed": "已添加行数：",
                "lg.demoLoaded": "演示班级已载入。",
                "lg.totalStudents": "学生数",
                "lg.averageScore": "平均分",
                "lg.passRate": "及格率",
                "lg.highest": "最高分",
                "lg.distribution": "成绩分布",
                "lg.bands": "等级分布",
                "lg.results": "评分结果",
                "lg.view": "查看",
                "lg.close": "关闭",
                "lg.rubricTitle": "量规指南",
                "lg.rubricSub": "总分是六个维度的加权和；线上评分与训练数据使用同一套量规。",
                "lg.criteriaTitle": "评分维度与权重",
                "lg.dimensions": "个维度",
                "lg.criterion": "维度",
                "lg.desc": "衡量内容",
                "lg.requiredSections": "必需章节",
                "lg.methodKeywords": "方法术语",
                "lg.modelCard": "模型卡片",
                "lg.mae": "平均绝对误差",
                "lg.testSet": "测试样本",
                "lg.trainR2": "训练集 R²",
                "lg.bandAcc": "等级准确率",
                "lg.passAcc": "及格准确率",
                "lg.decisionTree": "决策树",
                "lg.modelNote": "Ridge 负责连续分数，决策树负责等级路由，AdaBoost 提供及格概率，最终分数再与量规总分融合。指标在留出的 20% 测试集上计算。",
                "lg.features": "特征",
                "lg.trainedAt": "训练时间",
                "lg.refresh": "刷新",
                "lg.historyTitle": "提交历史",
                "lg.historySub": "每次评分都会连同完整分解保存在本地，便于对比不同版本。",
                "lg.noHistory": "还没有提交",
                "lg.noHistoryText": "先去工作台评分，或运行一次批量批改。",
                "lg.student": "学生",
                "lg.source": "来源",
                "lg.created": "创建时间",
                "lg.delete": "删除",
                "lg.deleteConfirm": "确定删除该提交及其章节、维度得分吗？",
                "lg.deleted": "提交已删除。",
                "lg.showAll": "显示所有用户",
                "lg.loading": "加载中…",
            },
        },
    };
})();
