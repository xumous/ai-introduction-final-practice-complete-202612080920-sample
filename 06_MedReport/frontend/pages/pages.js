/* ==========================================================================
   pages.js —— 医疗报告解读助手（MedReport）的业务页面

   视图结构（与 PROJECT_INFO.json 的 default_view=interpreter 对应）：
   1. Interpreter：文本/图片两种输入，图片先由 CNN 判断版式，再让用户修正识别文本，
      最终展示指标表、风险卡、通俗解释、生活方式建议、防幻觉检查与免责声明；
   2. History：历史记录列表、详情弹窗、删除与打印友好视图；
   3. Indicators：指标词典（范围、单位、解释与建议）；
   4. Model：CNN 与逻辑回归的模型卡片、混淆矩阵、损失曲线、系数与完整免责声明。

   平台能力通过 window.AIP 访问；该对象在 shell.js 中创建，本文件只注册组件与文案。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与隐式全局变量。

    /* ------------------------------------------------------------------
       零、通用工具函数
       ------------------------------------------------------------------ */

    // ↓ 把指标状态码转换为徽标样式：危急用红色，异常用橙色，正常用绿色。
    function flagBadge(flag) {
        // ↓ 危急高/低都使用危险色。
        if (flag === "critical_high" || flag === "critical_low") return "badge-danger";
        // ↓ 普通异常使用警告色。
        if (flag === "high" || flag === "low") return "badge-warning";
        // ↓ 正常使用成功色。
        if (flag === "normal") return "badge-success";
        // ↓ 未知状态使用普通灰色。
        return "";
    }

    // ↓ 把风险等级转换为徽标样式，供风险卡与历史列表复用。
    function bandBadge(band) {
        // ↓ 高风险红色。
        if (band === "high") return "badge-danger";
        // ↓ 中风险橙色。
        if (band === "moderate") return "badge-warning";
        // ↓ 低风险绿色。
        if (band === "low") return "badge-success";
        // ↓ 数据不足灰色。
        return "";
    }

    // ↓ 把风险等级转换为柱状图颜色。
    function bandColor(band) {
        // ↓ 高风险。
        if (band === "high") return "#dc2626";
        // ↓ 中风险。
        if (band === "moderate") return "#d97706";
        // ↓ 低风险。
        if (band === "low") return "#059669";
        // ↓ 未知。
        return "#64748b";
    }

    // ↓ 把 0-1 的概率转成百分比整数文本。
    function pct(value) {
        // ↓ 防御非数字。
        const num = Number(value || 0);
        // ↓ 四舍五入。
        return Math.round(num * 100) + "%";
    }

    // ↓ HTML 转义：打印窗口会用字符串拼 HTML，必须防止报告文本破坏结构。
    function esc(value) {
        // ↓ 空值统一为空串。
        const text = value === undefined || value === null ? "" : String(value);
        // ↓ 依次替换五个危险字符。
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }

    // ↓ 打开一个干净的打印窗口：只包含报告内容，不包含导航与按钮。
    function openPrintWindow(report, locale, t) {
        // ↓ 取出分析结果；缺失时用空对象兜底。
        const analysis = (report && report.analysis) || {};
        // ↓ 风险对象。
        const risk = analysis.risk || {};
        // ↓ 根据当前语言选择字段的小工具。
        const pick = function (en, zh) {
            return locale === "zh" ? zh : en;
        };
        // ↓ 指标表格行。
        const rows = (analysis.indicators || []).map(function (item) {
            // ↓ 每行包含名称、数值、参考范围、状态。
            return "<tr><td>" + esc(pick(item.name_en, item.name_zh)) + "</td><td>" +
                esc(item.display_value) + " " + esc(pick(item.unit_en, item.unit_zh)) + "</td><td>" +
                esc(pick(item.reference_en, item.reference_zh)) + "</td><td>" +
                esc(pick(item.flag_en, item.flag_zh)) + "</td></tr>";
        }).join("");
        // ↓ 红标列表。
        const redFlags = (risk.red_flags || []).map(function (item) {
            // ↓ 每个红标显示名称、数值与原因。
            return "<li><strong>" + esc(pick(item.name_en, item.name_zh)) + "</strong> " +
                esc(item.display_value) + " " + esc(pick(item.unit_en, item.unit_zh)) + " - " +
                esc(pick(item.reason_en, item.reason_zh)) + "</li>";
        }).join("");
        // ↓ 生活方式列表。
        const lifestyle = (pick(analysis.lifestyle && analysis.lifestyle.items_en, analysis.lifestyle && analysis.lifestyle.items_zh) || []).map(function (text) {
            // ↓ 每条建议一个列表项。
            return "<li>" + esc(text) + "</li>";
        }).join("");
        // ↓ 指标解释列表。
        const notes = (analysis.explanation && analysis.explanation.indicator_notes || []).map(function (note) {
            // ↓ 每条解释显示名称与正文。
            return "<li><strong>" + esc(pick(note.name_en, note.name_zh)) + "</strong>: " +
                esc(pick(note.note_en, note.note_zh)) + "</li>";
        }).join("");
        // ↓ 免责声明。
        const disclaimer = analysis.disclaimer ? pick(analysis.disclaimer.en, analysis.disclaimer.zh) : "";
        // ↓ 标题与时间。
        const title = (report && report.title) || pick("Medical report", "医疗报告");
        // ↓ 创建时间。
        const created = report && report.created_at ? window.AIP.fmtDate(report.created_at) : "";
        // ↓ 样式：打印用 A4 单栏，去掉阴影，字号适合纸质阅读。
        const style = [
            "/* 页面设置：A4 边距 16mm，正文使用系统字体 */",
            "@page { margin: 16mm; }",
            "/* 正文：深色文字、白色背景、1.5 倍行距 */",
            "body { font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif; color: #1f2937; background: #ffffff; line-height: 1.5; font-size: 12px; }",
            "/* 标题：底部细线，区分页眉 */",
            "h1 { font-size: 20px; margin: 0 0 4px; border-bottom: 1px solid #cbd5e1; padding-bottom: 6px; }",
            "/* 二级标题：段前留白 */",
            "h2 { font-size: 14px; margin: 18px 0 6px; color: #0e7490; }",
            "/* 表格：合并边框，避免打印出双线 */",
            "table { width: 100%; border-collapse: collapse; margin-top: 6px; }",
            "/* 单元格：细边框与内边距 */",
            "th, td { border: 1px solid #cbd5e1; padding: 4px 6px; text-align: left; }",
            "/* 表头：浅灰底，便于快速定位 */",
            "th { background: #f1f5f9; }",
            "/* 风险提示：红色左边框，提醒先读 */",
            ".risk { border-left: 4px solid #dc2626; padding: 8px 10px; background: #fef2f2; }",
            "/* 免责声明：浅黄底，强调不能用于诊断 */",
            ".disclaimer { border: 1px solid #f59e0b; background: #fffbeb; padding: 8px 10px; margin-top: 18px; }",
            "/* 页脚：灰色小字 */",
            ".foot { margin-top: 18px; color: #64748b; font-size: 10px; }",
        ].join("\n");
        // ↓ 拼装完整 HTML；所有动态内容都经过 esc 转义。
        const html = "<!DOCTYPE html><html><head><meta charset=\"UTF-8\"><title>" + esc(title) +
            "</title><style>" + style + "</style></head><body>" +
            "<h1>" + esc(title) + "</h1>" +
            "<div>" + esc(created) + " · " + esc(pick("MedReport teaching demo", "MedReport 教学演示")) + "</div>" +
            "<div class=\"risk\"><strong>" + esc(t("mr.riskBand")) + ": " +
            esc(risk.band_label ? pick(risk.band_label.en, risk.band_label.zh) : "") +
            "</strong> · " + esc(t("mr.riskScore")) + ": " + esc(risk.score) + " / 100</div>" +
            "<p>" + esc(pick(risk.action_en, risk.action_zh)) + "</p>" +
            (redFlags ? "<h2>" + esc(t("mr.redFlags")) + "</h2><ul>" + redFlags + "</ul>" : "") +
            "<h2>" + esc(t("mr.indicators")) + "</h2>" +
            (rows ? "<table><thead><tr><th>" + esc(t("mr.name")) + "</th><th>" + esc(t("mr.value")) +
                "</th><th>" + esc(t("mr.reference")) + "</th><th>" + esc(t("mr.flag")) + "</th></tr></thead><tbody>" +
                rows + "</tbody></table>" : "<p>" + esc(t("mr.noIndicators")) + "</p>") +
            "<h2>" + esc(t("mr.explanation")) + "</h2>" +
            "<p>" + esc(pick(analysis.explanation && analysis.explanation.summary_en, analysis.explanation && analysis.explanation.summary_zh)) + "</p>" +
            (notes ? "<ul>" + notes + "</ul>" : "") +
            "<h2>" + esc(t("mr.lifestyle")) + "</h2>" +
            (lifestyle ? "<ul>" + lifestyle + "</ul>" : "") +
            "<div class=\"disclaimer\">" + esc(disclaimer) + "</div>" +
            "<div class=\"foot\">" + esc(pick("Generated offline by MedReport. Not a medical device.", "由 MedReport 离线生成，不是医疗器械。")) + "</div>" +
            "</body></html>";
        // ↓ 打开空白窗口。
        const win = window.open("", "_blank");
        // ↓ 浏览器可能拦截弹窗。
        if (!win) {
            // ↓ 提示用户允许弹窗。
            window.AIP.toast(t("mr.printBlocked"), "error");
            // ↓ 结束。
            return;
        }
        // ↓ 写入 HTML。
        win.document.write(html);
        // ↓ 结束文档写入。
        win.document.close();
        // ↓ 聚焦新窗口。
        win.focus();
        // ↓ 延迟调用打印，等待样式与字体就绪。
        setTimeout(function () {
            win.print();
        }, 400);
    }

    /* ------------------------------------------------------------------
       一、可复用小组件：指标表、风险卡、防幻觉卡
       ------------------------------------------------------------------ */

    // ↓ 指标表：名称、数值、参考范围、异常标记；Interpreter 与 History 共用。
    const MRIndicatorTable = {
        // ↓ 组件名。
        name: "MrIndicatorTable",
        // ↓ 属性：指标数组、当前语言、翻译函数。
        props: {
            items: {
                type: Array, default: function () {
                    return [];
                }
            },
            locale: {type: String, default: "en"},
            t: {type: Function, required: true},
        },
        // ↓ 模板。
        template: `
      <!-- ↓ 空状态：没有解析到指标 -->
      <div v-if="!items || items.length === 0" class="muted small">{{ t('mr.noIndicators') }}</div>
      <!-- ↓ 有指标时渲染表格 -->
      <div v-else class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>{{ t('mr.name') }}</th>
              <th>{{ t('mr.value') }}</th>
              <th>{{ t('mr.reference') }}</th>
              <th>{{ t('mr.flag') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.key">
              <td>
                <div class="strong small">{{ name(item) }}</div>
                <div class="faint small mono">{{ item.key }}</div>
              </td>
              <td class="mono nowrap">{{ item.display_value }} <span class="faint small">{{ unit(item) }}</span></td>
              <td class="small muted">{{ reference(item) }}</td>
              <td><span class="badge" :class="flagClass(item)">{{ flag(item) }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    `,
        // ↓ 方法。
        methods: {
            // ↓ 指标名称：根据语言选择中英文字段。
            name: function (item) {
                return this.locale === "zh" ? item.name_zh : item.name_en;
            },
            // ↓ 单位：根据语言选择。
            unit: function (item) {
                return this.locale === "zh" ? item.unit_zh : item.unit_en;
            },
            // ↓ 参考范围：优先使用报告中写出的范围，后端已合并到字段里。
            reference: function (item) {
                return this.locale === "zh" ? item.reference_zh : item.reference_en;
            },
            // ↓ 状态文案。
            flag: function (item) {
                return this.locale === "zh" ? item.flag_zh : item.flag_en;
            },
            // ↓ 状态徽标样式。
            flagClass: function (item) {
                return flagBadge(item.flag);
            },
        },
    };

    // ↓ 风险卡：等级、分数、规则/模型一致性、红标、行动建议与三类概率。
    const MRRiskCard = {
        // ↓ 组件名。
        name: "MrRiskCard",
        // ↓ 属性：风险对象、语言、翻译函数。
        props: {
            risk: {type: Object, required: true},
            locale: {type: String, default: "en"},
            t: {type: Function, required: true},
        },
        // ↓ 模板。
        template: `
      <section class="card">
        <div class="card-head">
          <div class="card-title">{{ t('mr.riskBand') }}</div>
          <span class="badge" :class="bandClass">{{ bandName }}</span>
        </div>
        <div class="card-body">
          <!-- ↓ 分数与置信度 -->
          <div class="between">
            <div>
              <div class="stat-label">{{ t('mr.riskScore') }}</div>
              <div class="stat-value">{{ risk.score }}<span class="small faint"> / 100</span></div>
            </div>
            <div class="right">
              <div class="stat-label">{{ t('mr.confidenceLabel') }}</div>
              <div class="stat-value" style="font-size:22px;">{{ pct(risk.confidence) }}</div>
            </div>
          </div>
          <!-- ↓ 分数条：颜色跟随风险等级 -->
          <div class="bar mt-8"><div class="bar-fill" :style="{ width: risk.score + '%', background: color }"></div></div>
          <!-- ↓ 规则层与模型层的对照，体现“规则 + 模型”的双通道设计 -->
          <div class="row mt-8" style="gap:8px;flex-wrap:wrap;">
            <span class="badge">{{ t('mr.ruleBand') }}: {{ bandByKey(risk.rule_band) }}</span>
            <span class="badge">{{ t('mr.modelBand') }}: {{ bandByKey(risk.model_band) }}</span>
            <span class="badge badge-info">{{ overrideText }}</span>
          </div>
          <!-- ↓ 红标优先展示：这是“高风险信息优先”的核心交互 -->
          <div v-if="hasRedFlags" class="card mt-16" style="box-shadow:none;border-color:var(--danger);">
            <div class="card-body" style="padding:12px 14px;">
              <div class="strong" style="color:var(--danger);">{{ t('mr.redFlags') }}</div>
              <div v-for="item in risk.red_flags" :key="item.key" class="small mt-8">
                <span class="badge badge-danger">{{ name(item) }}</span>
                <span class="mono">{{ item.display_value }} {{ unit(item) }}</span>
                <div class="faint small">{{ reason(item) }}</div>
              </div>
            </div>
          </div>
          <!-- ↓ 没有红标时给出中性说明，避免用户误以为“完全没事” -->
          <div v-else class="muted small mt-8">{{ t('mr.noRedFlags') }}</div>
          <!-- ↓ 行动建议：高风险会明确提示尽快就医 -->
          <div class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
            <div class="card-body" style="padding:12px 14px;">
              <div class="strong" :style="{ color: risk.see_doctor ? 'var(--danger)' : 'var(--muted)' }">{{ risk.see_doctor ? t('mr.seeDoctor') : t('mr.action') }}</div>
              <p class="small" style="margin:6px 0 0;">{{ action }}</p>
            </div>
          </div>
          <!-- ↓ 模型三类概率 -->
          <div v-if="probRows.length" class="mt-16">
            <div class="stat-label">{{ t('mr.modelProb') }}</div>
            <div v-for="row in probRows" :key="row.key" class="mt-8">
              <div class="between small"><span>{{ row.label }}</span><span class="mono">{{ pct(row.value) }}</span></div>
              <div class="bar"><div class="bar-fill" :style="{ width: pct(row.value), background: row.color }"></div></div>
            </div>
          </div>
        </div>
      </section>
    `,
        // ↓ 计算属性。
        computed: {
            // ↓ 等级名称。
            bandName: function () {
                return this.risk.band_label ? (this.risk.band_label[this.locale] || this.risk.band_label.en) : this.t("mr.band.unknown");
            },
            // ↓ 徽标样式。
            bandClass: function () {
                return bandBadge(this.risk.band);
            },
            // ↓ 颜色。
            color: function () {
                return bandColor(this.risk.band);
            },
            // ↓ 覆盖原因：把后端返回的技术代码翻译成当前语言。
            overrideText: function () {
                return this.t("mr.override." + (this.risk.override || "agreement"));
            },
            // ↓ 行动建议。
            action: function () {
                return this.locale === "zh" ? this.risk.action_zh : this.risk.action_en;
            },
            // ↓ 是否有红标：把数组长度判断放在计算属性里，模板更简洁。
            hasRedFlags: function () {
                return !!(this.risk.red_flags && this.risk.red_flags.length);
            },
            // ↓ 概率行：固定按 low → moderate → high 顺序。
            probRows: function () {
                // ↓ 类别顺序。
                const order = ["low", "moderate", "high"];
                // ↓ 概率字典。
                const probs = this.risk.probabilities || {};
                // ↓ 逐类组装。
                return order.map(function (key) {
                    // ↓ 返回一行。
                    return {
                        key: key,
                        label: this.t("mr.band." + key),
                        value: Number(probs[key] || 0),
                        color: bandColor(key)
                    };
                }, this);
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            pct: pct,
            // ↓ 等级名称。
            bandByKey: function (key) {
                return this.t("mr.band." + (key || "unknown"));
            },
            // ↓ 红标名称。
            name: function (item) {
                return this.locale === "zh" ? item.name_zh : item.name_en;
            },
            // ↓ 红标单位。
            unit: function (item) {
                return this.locale === "zh" ? item.unit_zh : item.unit_en;
            },
            // ↓ 红标原因。
            reason: function (item) {
                return this.locale === "zh" ? item.reason_zh : item.reason_en;
            },
        },
    };

    // ↓ 防幻觉检查卡：展示检查是否通过、数字与证据数量、未溯源项。
    const MRGuardCard = {
        // ↓ 组件名。
        name: "MrGuardCard",
        // ↓ 属性：guard 对象、语言、翻译函数。
        props: {
            guard: {type: Object, required: true},
            locale: {type: String, default: "en"},
            t: {type: Function, required: true},
        },
        // ↓ 模板。
        template: `
      <section class="card">
        <div class="card-head">
          <div class="card-title">{{ t('mr.guard') }}</div>
          <span class="badge" :class="guard.passed ? 'badge-success' : 'badge-danger'">{{ guard.passed ? t('mr.guardPassed') : t('mr.guardFailed') }}</span>
        </div>
        <div class="card-body">
          <p class="small" style="margin:0;">{{ statement }}</p>
          <div class="row mt-8" style="gap:8px;flex-wrap:wrap;">
            <span class="badge">{{ t('mr.checkedNumbers') }}: {{ guard.checked_numbers }}</span>
            <span class="badge">{{ t('mr.evidenceCount') }}: {{ guard.evidence_count }}</span>
          </div>
          <div v-if="hasUnverified" class="small mt-8" style="color:var(--danger);">
            {{ t('mr.unverified') }}: <span class="mono">{{ guard.unverified_numbers.join(', ') }}</span>
          </div>
          <div v-if="hasForbidden" class="small mt-8" style="color:var(--danger);">
            {{ t('mr.forbidden') }}: <span class="mono">{{ guard.forbidden_terms.join(', ') }}</span>
          </div>
          <p class="hint mt-8" style="margin-bottom:0;">{{ t('mr.guardNote') }}</p>
        </div>
      </section>
    `,
        // ↓ 计算属性。
        computed: {
            // ↓ 检查说明：按语言选择。
            statement: function () {
                return this.locale === "zh" ? this.guard.statement_zh : this.guard.statement_en;
            },
            // ↓ 是否存在未溯源数字。
            hasUnverified: function () {
                return !!(this.guard.unverified_numbers && this.guard.unverified_numbers.length);
            },
            // ↓ 是否存在禁用措辞。
            hasForbidden: function () {
                return !!(this.guard.forbidden_terms && this.guard.forbidden_terms.length);
            },
        },
    };

    /* ------------------------------------------------------------------
       二、解释工作台（文本 + 图片）
       ------------------------------------------------------------------ */

    // ↓ 解释工作台组件。
    const InterpreterView = {
        // ↓ 组件名。
        name: "MedReportInterpreter",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、副标题与重置按钮 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mr.title') }}</h1>
            <p class="page-sub">{{ t('mr.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('mr.offline') }}</span>
            <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('mr.newAnalysis') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：输入面板 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mr.input') }}</div>
                <!-- ↓ 文本/图片切换：两个按钮都可用 -->
                <div class="row">
                  <button class="btn btn-sm" :class="tab === 'text' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'text'">
                    <Icon name="file" :size="14" /> {{ t('mr.tabText') }}
                  </button>
                  <button class="btn btn-sm" :class="tab === 'image' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'image'">
                    <Icon name="upload" :size="14" /> {{ t('mr.tabImage') }}
                  </button>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 文本输入模式 -->
                <template v-if="tab === 'text'">
                  <div class="field">
                    <label class="label">{{ t('mr.samples') }}</label>
                    <div class="row" style="flex-wrap:wrap;gap:6px;">
                      <button v-for="sample in samples" :key="sample.key" class="chip" @click="loadSample(sample)">
                        {{ sample[locale === 'zh' ? 'label_zh' : 'label_en'] || sample.key }}
                      </button>
                      <span v-if="samples.length === 0" class="faint small">{{ t('mr.noSamples') }}</span>
                    </div>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('mr.reportText') }}</label>
                    <textarea class="textarea mono" v-model="text" rows="12" spellcheck="false" :placeholder="t('mr.textPlaceholder')"></textarea>
                  </div>
                  <div class="row between">
                    <span class="hint">{{ t('mr.textHint') }}</span>
                    <div class="row">
                      <button class="btn btn-ghost" :disabled="analyzing" @click="clearText">{{ t('mr.clear') }}</button>
                      <button class="btn btn-primary" :disabled="analyzing || !text.trim()" @click="analyzeText">
                        <span v-if="analyzing" class="btn-spinner"></span>
                        <Icon v-else name="spark" :size="15" />
                        <span>{{ analyzing ? t('mr.analyzing') : t('mr.analyze') }}</span>
                      </button>
                    </div>
                  </div>
                </template>

                <!-- ↓ 图片输入模式 -->
                <template v-else>
                  <div class="field">
                    <label class="label">{{ t('mr.chooseImage') }}</label>
                    <input class="input" type="file" accept="image/png,image/jpeg" @change="onFileChange" />
                    <div class="hint">{{ t('mr.uploadHint') }}</div>
                  </div>
                  <div v-if="imagePreview" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:10px;">
                      <img :src="imagePreview" alt="report preview" style="max-width:100%;border-radius:8px;display:block;margin:0 auto;" />
                    </div>
                  </div>
                  <div class="row between mt-8">
                    <span class="hint">{{ imageFile ? imageFile.name : t('mr.noFile') }}</span>
                    <button class="btn btn-primary" :disabled="!imageFile || imageAnalyzing" @click="classifyImage">
                      <span v-if="imageAnalyzing" class="btn-spinner"></span>
                      <Icon v-else name="activity" :size="15" />
                      <span>{{ imageAnalyzing ? t('mr.classifying') : t('mr.classify') }}</span>
                    </button>
                  </div>

                  <!-- ↓ CNN 分类结果 -->
                  <section v-if="imageResult" class="card mt-16" style="box-shadow:none;">
                    <div class="card-body">
                      <div class="between">
                        <div>
                          <div class="stat-label">{{ t('mr.detectedLayout') }}</div>
                          <div class="strong" style="font-size:15px;">{{ imageTypeLabel }}</div>
                        </div>
                        <div class="right">
                          <div class="stat-label">{{ t('mr.confidence') }}</div>
                          <div class="mono">{{ pct(imageResult.confidence) }}</div>
                        </div>
                      </div>
                      <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(imageResult.confidence), background: 'var(--accent)' }"></div></div>
                      <div v-if="imageProbRows.length" class="mt-16">
                        <div class="stat-label">{{ t('mr.probabilities') }}</div>
                        <div v-for="row in imageProbRows" :key="row.key" class="mt-8">
                          <div class="between small"><span>{{ row.label }}</span><span class="mono">{{ pct(row.value) }}</span></div>
                          <div class="bar"><div class="bar-fill" :style="{ width: pct(row.value), background: 'var(--accent)' }"></div></div>
                        </div>
                      </div>
                      <div v-if="imageNotice" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                        <div class="card-body small" style="padding:10px 12px;">{{ imageNotice }}</div>
                      </div>
                      <!-- ↓ 识别文本修正框：用户可以修改后重新解析 -->
                      <div class="field mt-16">
                        <label class="label">{{ t('mr.recognizedText') }}</label>
                        <textarea class="textarea mono" v-model="recognizedText" rows="12" spellcheck="false" :placeholder="t('mr.recognizedPlaceholder')"></textarea>
                      </div>
                      <div class="row between">
                        <span class="hint">{{ t('mr.recognizedHint') }}</span>
                        <button class="btn btn-primary" :disabled="analyzing || !recognizedText.trim()" @click="interpretRecognized">
                          <span v-if="analyzing" class="btn-spinner"></span>
                          <Icon v-else name="spark" :size="15" />
                          <span>{{ analyzing ? t('mr.analyzing') : t('mr.interpret') }}</span>
                        </button>
                      </div>
                    </div>
                  </section>
                </template>
              </div>
            </section>

            <!-- ↓ 方法说明：让老师一眼看到流水线 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mr.pipeline') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('mr.step1') }}</li>
                  <li>{{ t('mr.step2') }}</li>
                  <li>{{ t('mr.step3') }}</li>
                  <li>{{ t('mr.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果 -->
          <div class="stack">
            <!-- ↓ 空状态 -->
            <div v-if="!analysis" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="file" :size="26" /></div>
                <div class="empty-title">{{ t('mr.emptyTitle') }}</div>
                <div class="empty-text">{{ t('mr.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">CNN</span>
                  <span class="badge">Logistic regression</span>
                  <span class="badge">Rule extraction</span>
                </div>
              </div>
            </div>

            <!-- ↓ 有结果时按“免责声明 → 风险 → 指标 → 解释 → 建议 → 防幻觉”顺序展示 -->
            <template v-else>
              <div class="card" style="border-color:var(--warning);background:#fffbeb;">
                <div class="card-body" style="padding:12px 14px;">
                  <div class="strong small">{{ t('mr.disclaimer') }}</div>
                  <p class="small" style="margin:6px 0 0;">{{ analysis.disclaimer[locale] || analysis.disclaimer.en }}</p>
                </div>
              </div>

              <MRRiskCard :risk="analysis.risk" :locale="locale" :t="t" />

              <!-- ↓ 指标表 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('mr.indicators') }}</div>
                  <div class="row" style="gap:6px;">
                    <span class="badge">{{ t('mr.indicatorCount') }}: {{ analysis.stats.indicator_count }}</span>
                    <span class="badge badge-warning">{{ t('mr.abnormalCount') }}: {{ analysis.stats.abnormal_count }}</span>
                    <span class="badge badge-danger">{{ t('mr.criticalCount') }}: {{ analysis.stats.critical_count }}</span>
                  </div>
                </div>
                <div class="card-body">
                  <MRIndicatorTable :items="analysis.indicators" :locale="locale" :t="t" />
                </div>
              </section>

              <!-- ↓ 通俗解释 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('mr.explanation') }}</div>
                  <span class="badge badge-accent">{{ t('mr.plainLanguage') }}</span>
                </div>
                <div class="card-body">
                  <p class="small" style="margin:0;white-space:pre-wrap;">{{ summary }}</p>
                  <div class="divider"></div>
                  <div class="stack">
                    <div v-for="note in analysis.explanation.indicator_notes" :key="note.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="between">
                          <span class="strong small">{{ noteName(note) }}</span>
                          <span class="badge" :class="flagBadge(note.flag)">{{ noteFlag(note) }}</span>
                        </div>
                        <p class="small muted" style="margin:6px 0 0;">{{ noteText(note) }}</p>
                      </div>
                    </div>
                  </div>
                  <div class="divider"></div>
                  <div class="stat-label">{{ t('mr.evidence') }}</div>
                  <div v-if="analysis.evidence.length === 0" class="muted small">{{ t('mr.noEvidence') }}</div>
                  <ul v-else class="small muted" style="padding-left:18px;margin:6px 0 0;">
                    <li v-for="(item, index) in analysis.evidence" :key="index">
                      {{ item.text }} <span class="faint mono">({{ item.score }})</span>
                    </li>
                  </ul>
                </div>
              </section>

              <!-- ↓ 生活方式建议 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('mr.lifestyle') }}</div>
                  <span class="badge badge-info">{{ lifestyleTitle }}</span>
                </div>
                <div class="card-body">
                  <ul class="small muted" style="padding-left:18px;margin:0;">
                    <li v-for="(item, index) in lifestyleItems" :key="index" style="margin-bottom:6px;">{{ item }}</li>
                  </ul>
                </div>
              </section>

              <MRGuardCard :guard="analysis.guard" :locale="locale" :t="t" />

              <!-- ↓ 底部操作：重置与打印 -->
              <div class="row between">
                <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('mr.newAnalysis') }}</button>
                <button class="btn btn-primary" @click="printCurrent"><Icon name="download" :size="15" /> {{ t('mr.print') }}</button>
              </div>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 局部组件：模板里直接使用 MRRiskCard / MRIndicatorTable / MRGuardCard。
        components: {MRRiskCard: MRRiskCard, MRIndicatorTable: MRIndicatorTable, MRGuardCard: MRGuardCard},
        // ↓ 数据。
        data: function () {
            return {
                AIP: window.AIP,
                tab: "text",
                text: "",
                samples: [],
                analyzing: false,
                analysis: null,
                reportTitle: "",
                imageFile: null,
                imagePreview: "",
                imageResult: null,
                imageAnalyzing: false,
                recognizedText: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t: function () {
                return window.AIP.t;
            },
            // ↓ 通俗解释：按语言选择。
            summary: function () {
                // ↓ 防御空值。
                if (!this.analysis || !this.analysis.explanation) return "";
                // ↓ 中文或英文。
                return this.locale === "zh" ? this.analysis.explanation.summary_zh : this.analysis.explanation.summary_en;
            },
            // ↓ 生活方式标题。
            lifestyleTitle: function () {
                // ↓ 防御。
                if (!this.analysis || !this.analysis.lifestyle) return "";
                // ↓ 按语言。
                return this.locale === "zh" ? this.analysis.lifestyle.title_zh : this.analysis.lifestyle.title_en;
            },
            // ↓ 生活方式列表。
            lifestyleItems: function () {
                // ↓ 防御。
                if (!this.analysis || !this.analysis.lifestyle) return [];
                // ↓ 按语言。
                return this.locale === "zh" ? this.analysis.lifestyle.items_zh : this.analysis.lifestyle.items_en;
            },
            // ↓ 图片版式的名称。
            imageTypeLabel: function () {
                // ↓ 没有结果。
                if (!this.imageResult) return "";
                // ↓ 后端返回的 report_type_label 是 {en, zh}。
                const label = this.imageResult.report_type_label || {};
                // ↓ 按语言选择。
                return label[this.locale] || label.en || this.imageResult.report_type;
            },
            // ↓ 图片草稿提示：按语言选择。
            imageNotice: function () {
                // ↓ 没有结果。
                if (!this.imageResult) return "";
                // ↓ 中文或英文。
                return this.locale === "zh" ? this.imageResult.draft_notice_zh : this.imageResult.draft_notice_en;
            },
            // ↓ 图片分类概率行。
            imageProbRows: function () {
                // ↓ 没有结果或没有概率。
                if (!this.imageResult || !this.imageResult.probabilities) return [];
                // ↓ 类别顺序来自后端，保证与 CNN 标签一致。
                const keys = Object.keys(this.imageResult.probabilities);
                // ↓ 逐类组装。
                return keys.map(function (key) {
                    // ↓ 取出该类的双语标签；缺失时回退为 key。
                    const labels = (this.imageResult.labels && this.imageResult.labels[key]) || null;
                    // ↓ 按当前语言选择标签。
                    const label = labels ? (labels[this.locale] || labels.en) : key;
                    // ↓ 返回一行。
                    return {key: key, label: label, value: Number(this.imageResult.probabilities[key] || 0)};
                }, this);
            },
        },
        // ↓ 挂载：加载示例列表。
        mounted: function () {
            // ↓ 请求示例。
            window.AIP.api.get("/api/domain/samples").then(function (data) {
                // ↓ 保存。
                this.samples = data.items || [];
            }.bind(this)).catch(function (err) {
                // ↓ 示例加载失败不影响主功能，只提示。
                window.AIP.toast(err.message, "error");
            });
        },
        // ↓ 卸载：释放预览图的 Object URL，避免内存泄漏。
        beforeUnmount: function () {
            // ↓ 有预览时撤销。
            if (this.imagePreview) {
                // ↓ 释放。
                URL.revokeObjectURL(this.imagePreview);
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 工具方法：徽标与百分比。
            flagBadge: flagBadge,
            pct: pct,
            // ↓ 指标名称。
            noteName: function (note) {
                return this.locale === "zh" ? note.name_zh : note.name_en;
            },
            // ↓ 指标解释。
            noteText: function (note) {
                return this.locale === "zh" ? note.note_zh : note.note_en;
            },
            // ↓ 指标状态。
            noteFlag: function (note) {
                // ↓ 从状态码生成中英文。
                if (note.flag === "normal") return this.t("mr.flagNormal");
                // ↓ 危急。
                if (note.flag === "critical_high" || note.flag === "critical_low") return this.t("mr.flagCritical");
                // ↓ 异常。
                return this.t("mr.flagAbnormal");
            },
            // ↓ 载入示例。
            loadSample: function (sample) {
                // ↓ 切到文本标签页。
                this.tab = "text";
                // ↓ 按语言填入示例文本。
                this.text = this.locale === "zh" ? sample.text_zh : sample.text_en;
                // ↓ 清空旧结果，避免用户误以为新文本已经分析过。
                this.analysis = null;
                // ↓ 提示。
                window.AIP.toast(this.t("mr.sampleLoaded"), "info");
            },
            // ↓ 清空文本。
            clearText: function () {
                // ↓ 清空。
                this.text = "";
                // ↓ 清空结果。
                this.analysis = null;
            },
            // ↓ 分析文本。
            analyzeText: function () {
                // ↓ 空文本校验。
                if (!this.text.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.needText"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 防重复提交。
                if (this.analyzing) return;
                // ↓ 进入加载状态。
                this.analyzing = true;
                // ↓ 请求后端。
                window.AIP.api.post("/api/domain/analyze_text", {
                    text: this.text,
                    locale: this.locale
                }).then(function (data) {
                    // ↓ 保存分析结果。
                    this.analysis = data.analysis;
                    // ↓ 保存标题，供打印使用。
                    this.reportTitle = data.title;
                    // ↓ 成功提示。
                    window.AIP.toast(this.t("mr.analyzed"), "success");
                }.bind(this)).catch(function (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束加载。
                    this.analyzing = false;
                }.bind(this));
            },
            // ↓ 选择图片：校验类型与大小，生成本地预览。
            onFileChange: function (event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 没有文件则返回。
                if (!file) return;
                // ↓ 只接受 PNG/JPG。
                if (!/^image\/(png|jpeg)$/.test(file.type)) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.badImage"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 限制 20MB，与平台上传限制一致。
                if (file.size > 20 * 1024 * 1024) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.tooLarge"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 释放旧预览。
                if (this.imagePreview) URL.revokeObjectURL(this.imagePreview);
                // ↓ 保存文件。
                this.imageFile = file;
                // ↓ 生成预览 URL。
                this.imagePreview = URL.createObjectURL(file);
                // ↓ 清空旧的分类与解析结果。
                this.imageResult = null;
                this.recognizedText = "";
                this.analysis = null;
            },
            // ↓ 上传并分类图片。
            classifyImage: function () {
                // ↓ 没有文件。
                if (!this.imageFile) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.needImage"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 防重复。
                if (this.imageAnalyzing) return;
                // ↓ 加载状态。
                this.imageAnalyzing = true;
                // ↓ 先上传到平台，再调用分类接口。
                window.AIP.api.upload(this.imageFile).then(function (upload) {
                    // ↓ 调用 analyze_image，传入 stored_name。
                    return window.AIP.api.post("/api/domain/analyze_image", {
                        stored_name: upload.stored_name,
                        locale: this.locale
                    });
                }.bind(this)).then(function (data) {
                    // ↓ 保存分类结果。
                    this.imageResult = data;
                    // ↓ 把草稿填入可编辑文本框。
                    this.recognizedText = data.recognized_text || "";
                    // ↓ 成功提示。
                    window.AIP.toast(this.t("mr.classified"), "success");
                }.bind(this)).catch(function (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束加载。
                    this.imageAnalyzing = false;
                }.bind(this));
            },
            // ↓ 用修正后的识别文本做分析。
            interpretRecognized: function () {
                // ↓ 文本校验。
                if (!this.recognizedText.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.needText"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 防重复。
                if (this.analyzing) return;
                // ↓ 加载状态。
                this.analyzing = true;
                // ↓ 组装请求：带上图片文件名、版式与置信度，保证历史记录能关联图片。
                const body = {
                    text: this.recognizedText,
                    locale: this.locale,
                    image_stored_name: this.imageResult ? this.imageResult.stored_name : "",
                    report_type: this.imageResult ? this.imageResult.report_type : "",
                    type_confidence: this.imageResult ? this.imageResult.confidence : 0,
                };
                // ↓ 请求。
                window.AIP.api.post("/api/domain/analyze_text", body).then(function (data) {
                    // ↓ 保存结果。
                    this.analysis = data.analysis;
                    // ↓ 标题。
                    this.reportTitle = data.title;
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.analyzed"), "success");
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束。
                    this.analyzing = false;
                }.bind(this));
            },
            // ↓ 重置工作台。
            reset: function () {
                // ↓ 清空文本。
                this.text = "";
                // ↓ 清空结果。
                this.analysis = null;
                // ↓ 清空标题。
                this.reportTitle = "";
                // ↓ 清空图片文件。
                this.imageFile = null;
                // ↓ 释放预览。
                if (this.imagePreview) URL.revokeObjectURL(this.imagePreview);
                // ↓ 清空预览。
                this.imagePreview = "";
                // ↓ 清空分类结果。
                this.imageResult = null;
                // ↓ 清空识别文本。
                this.recognizedText = "";
                // ↓ 回到文本标签页。
                this.tab = "text";
            },
            // ↓ 打印当前分析。
            printCurrent: function () {
                // ↓ 没有结果则提示。
                if (!this.analysis) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.needText"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 组装打印对象。
                const report = {
                    title: this.reportTitle || this.t("mr.results"),
                    created_at: new Date().toISOString(),
                    analysis: this.analysis
                };
                // ↓ 调用打印窗口。
                openPrintWindow(report, this.locale, this.t);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、历史记录
       ------------------------------------------------------------------ */

    // ↓ 历史组件。
    const HistoryView = {
        // ↓ 组件名。
        name: "MedReportHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mr.history') }}</h1>
            <p class="page-sub">{{ t('mr.historySub') }}</p>
          </div>
          <div class="page-actions">
            <select class="select" v-model="bandFilter" style="width:150px;">
              <option value="">{{ t('mr.allBands') }}</option>
              <option value="low">{{ t('mr.band.low') }}</option>
              <option value="moderate">{{ t('mr.band.moderate') }}</option>
              <option value="high">{{ t('mr.band.high') }}</option>
              <option value="unknown">{{ t('mr.band.unknown') }}</option>
            </select>
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <section class="card">
          <div class="card-body flush">
            <!-- ↓ 加载状态 -->
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <!-- ↓ 空状态 -->
            <div v-else-if="filteredItems.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('mr.noHistory') }}</div>
              <div class="empty-text">{{ t('mr.noHistoryText') }}</div>
            </div>
            <!-- ↓ 列表 -->
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('mr.titleColumn') }}</th>
                    <th>{{ t('mr.type') }}</th>
                    <th>{{ t('mr.riskBand') }}</th>
                    <th>{{ t('mr.indicatorCount') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in filteredItems" :key="item.id">
                    <td>
                      <div class="strong small">{{ item.title }}</div>
                      <div class="faint small" v-if="item.source === 'image'">{{ t('mr.sourceImage') }}</div>
                      <div class="faint small" v-else>{{ t('mr.sourceText') }}</div>
                    </td>
                    <td class="small">{{ typeLabel(item) }}</td>
                    <td><span class="badge" :class="bandBadge(item.risk_band)">{{ bandLabel(item) }}</span></td>
                    <td class="mono">{{ item.indicator_count }} / {{ item.abnormal_count }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('mr.view') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="print(item)">{{ t('mr.print') }}</button>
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
        <div v-if="detail" class="modal-mask" @click.self="close">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail.report.title }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <template v-else>
                <!-- ↓ 图片预览：只有图片记录才有 -->
                <div v-if="detail.report.image_stored_name" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px;">
                    <img :src="imageUrl(detail.report.image_stored_name)" alt="report" style="max-width:100%;max-height:320px;display:block;margin:0 auto;border-radius:8px;" />
                  </div>
                </div>
                <div class="grid grid-2 mt-16">
                  <!-- ↓ 左栏：元信息与指标 -->
                  <div>
                    <div class="kv"><span class="faint">{{ t('mr.type') }}</span><span>{{ typeLabel(detail.report) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('mr.riskBand') }}</span><span class="badge" :class="bandBadge(detail.report.risk_band)">{{ bandLabel(detail.report) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('mr.riskScore') }}</span><span class="mono">{{ detail.report.risk_score }} / 100</span></div>
                    <div class="kv"><span class="faint">{{ t('common.createdAt') }}</span><span class="faint">{{ fmtDate(detail.report.created_at) }}</span></div>
                    <div class="divider"></div>
                    <div class="stat-label">{{ t('mr.indicators') }}</div>
                    <MRIndicatorTable :items="detail.report.analysis.indicators" :locale="locale" :t="t" />
                  </div>
                  <!-- ↓ 右栏：风险卡、解释与防幻觉 -->
                  <div class="stack">
                    <MRRiskCard :risk="detail.report.analysis.risk" :locale="locale" :t="t" />
                    <section class="card">
                      <div class="card-head"><div class="card-title">{{ t('mr.explanation') }}</div></div>
                      <div class="card-body">
                        <p class="small" style="margin:0;white-space:pre-wrap;">{{ detailSummary }}</p>
                      </div>
                    </section>
                    <MRGuardCard :guard="detail.report.analysis.guard" :locale="locale" :t="t" />
                  </div>
                </div>
                <div class="card mt-16" style="border-color:var(--warning);background:#fffbeb;">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="strong small">{{ t('mr.disclaimer') }}</div>
                    <p class="small" style="margin:4px 0 0;">{{ detail.report.analysis.disclaimer[locale] || detail.report.analysis.disclaimer.en }}</p>
                  </div>
                </div>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
              <button class="btn btn-primary" :disabled="detailLoading" @click="printDetail">{{ t('mr.print') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 局部组件。
        components: {MRRiskCard: MRRiskCard, MRIndicatorTable: MRIndicatorTable, MRGuardCard: MRGuardCard},
        // ↓ 数据。
        data: function () {
            return {
                AIP: window.AIP,
                items: [],
                loading: false,
                bandFilter: "",
                detail: null,
                detailLoading: false,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                return window.AIP.t;
            },
            // ↓ 过滤后的列表。
            filteredItems: function () {
                // ↓ 未选择等级则返回全部。
                if (!this.bandFilter) return this.items;
                // ↓ 过滤。
                return this.items.filter(function (item) {
                    return item.risk_band === this.bandFilter;
                }, this);
            },
            // ↓ 详情摘要。
            detailSummary: function () {
                // ↓ 防御。
                if (!this.detail || !this.detail.report.analysis.explanation) return "";
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.report.analysis.explanation.summary_zh : this.detail.report.analysis.explanation.summary_en;
            },
        },
        // ↓ 挂载时加载列表。
        mounted: function () {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 徽标与格式化工具。
            bandBadge: bandBadge,
            fmtDate: function () {
                // ↓ 复用平台日期格式化。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 图片地址：带令牌的 URL。
            imageUrl: function (stored) {
                // ↓ 调用平台 helper。
                return window.AIP.fileUrl(stored);
            },
            // ↓ 类型标签。
            typeLabel: function (item) {
                // ↓ 后端返回 {en, zh}。
                const label = item.report_type_label || {};
                // ↓ 按语言。
                return label[this.locale] || label.en || item.report_type;
            },
            // ↓ 风险标签。
            bandLabel: function (item) {
                // ↓ 后端返回 {en, zh}。
                const label = item.risk_band_label || {};
                // ↓ 按语言。
                return label[this.locale] || label.en || item.risk_band;
            },
            // ↓ 加载历史。
            load: function () {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 请求。
                window.AIP.api.get("/api/domain/history").then(function (data) {
                    // ↓ 保存。
                    this.items = data.items || [];
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束。
                    this.loading = false;
                }.bind(this));
            },
            // ↓ 打开详情。
            open: function (item) {
                // ↓ 先放入占位，弹窗立即出现。
                this.detail = {
                    report: {
                        title: item.title,
                        analysis: {indicators: [], risk: {}, guard: {}, disclaimer: {}}
                    }
                };
                // ↓ 详情加载状态。
                this.detailLoading = true;
                // ↓ 请求完整记录。
                window.AIP.api.get("/api/domain/history/" + item.id).then(function (data) {
                    // ↓ 替换。
                    this.detail = data;
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                    // ↓ 关闭弹窗。
                    this.detail = null;
                }.bind(this)).finally(function () {
                    // ↓ 结束。
                    this.detailLoading = false;
                }.bind(this));
            },
            // ↓ 关闭弹窗。
            close: function () {
                // ↓ 清空。
                this.detail = null;
            },
            // ↓ 删除记录。
            remove: function (item) {
                // ↓ 二次确认。
                window.AIP.confirm(this.t("common.delete"), this.t("mr.deleteConfirm"), true).then(function (ok) {
                    // ↓ 用户取消：返回 false，后续步骤据此跳过。
                    if (!ok) return false;
                    // ↓ 请求删除，成功后返回 true。
                    return window.AIP.api.del("/api/domain/history/" + item.id).then(function () {
                        return true;
                    });
                }.bind(this)).then(function (done) {
                    // ↓ 取消或失败时不刷新。
                    if (!done) return;
                    // ↓ 删除后如果详情正打开同一条记录，则关闭弹窗。
                    if (this.detail && this.detail.report && this.detail.report.id === item.id) this.detail = null;
                    // ↓ 提示。
                    window.AIP.toast(this.t("mr.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    if (err) window.AIP.toast(err.message, "error");
                }.bind(this));
            },
            // ↓ 打印列表项：先确保有完整分析。
            print: function (item) {
                // ↓ 有完整分析则直接打印。
                if (item.analysis) {
                    // ↓ 打印。
                    openPrintWindow(item, this.locale, this.t);
                    // ↓ 结束。
                    return;
                }
                // ↓ 没有则请求详情。
                window.AIP.api.get("/api/domain/history/" + item.id).then(function (data) {
                    // ↓ 打印。
                    openPrintWindow(data.report, this.locale, this.t);
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }.bind(this));
            },
            // ↓ 打印详情。
            printDetail: function () {
                // ↓ 没有详情。
                if (!this.detail) return;
                // ↓ 打印。
                openPrintWindow(this.detail.report, this.locale, this.t);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、指标词典
       ------------------------------------------------------------------ */

    // ↓ 指标词典组件。
    const IndicatorsView = {
        // ↓ 组件名。
        name: "MedReportIndicators",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mr.guide') }}</h1>
            <p class="page-sub">{{ t('mr.guideSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div class="card">
          <div class="card-body">
            <div class="field" style="margin-bottom:0;">
              <input class="input" v-model="query" :placeholder="t('mr.searchPlaceholder')" />
            </div>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <!-- ↓ 空状态 -->
        <div v-else-if="filtered.length === 0" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="book" /></div>
            <div class="empty-title">{{ t('mr.noResults') }}</div>
            <div class="empty-text">{{ t('mr.guideNote') }}</div>
          </div>
        </div>
        <!-- ↓ 指标卡片 -->
        <div v-else class="grid grid-3">
          <div v-for="item in filtered" :key="item.key" class="card" :style="cardStyle(item)" @click="select(item)">
            <div class="card-body">
              <div class="between">
                <div class="strong">{{ name(item) }}</div>
                <span class="badge badge-accent">{{ categoryLabel(item) }}</span>
              </div>
              <div class="mono small mt-8">{{ reference(item) }}</div>
              <div class="faint small mt-8">{{ item.key }}</div>
            </div>
          </div>
        </div>

        <!-- ↓ 选中指标的详情 -->
        <section v-if="selected" class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ name(selected) }}</div>
            <span class="badge">{{ t('mr.unit') }}: {{ unit(selected) }}</span>
          </div>
          <div class="card-body">
            <div class="kv"><span class="faint">{{ t('mr.range') }}</span><span class="mono">{{ reference(selected) }}</span></div>
            <div class="kv"><span class="faint">{{ t('mr.unit') }}</span><span class="mono">{{ unit(selected) }}</span></div>
            <div class="kv"><span class="faint">{{ t('mr.direction') }}</span><span>{{ directionLabel(selected) }}</span></div>
            <div class="divider"></div>
            <div class="stat-label">{{ t('mr.explain') }}</div>
            <p class="small muted" style="margin:6px 0 0;">{{ explain(selected) }}</p>
            <div class="stat-label mt-16">{{ t('mr.advice') }}</div>
            <p class="small muted" style="margin:6px 0 0;">{{ advice(selected) }}</p>
            <p class="hint mt-16" style="margin-bottom:0;">{{ note }}</p>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            return {AIP: window.AIP, items: [], loading: false, query: "", selected: null, note: ""};
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                return window.AIP.t;
            },
            // ↓ 搜索结果。
            filtered: function () {
                // ↓ 关键词。
                const query = this.query.trim().toLowerCase();
                // ↓ 空关键词返回全部。
                if (!query) return this.items;
                // ↓ 按 key、中英文名匹配。
                return this.items.filter(function (item) {
                    // ↓ 拼接可搜索字段。
                    const haystack = (item.key + " " + item.name_en + " " + item.name_zh + " " + item.category).toLowerCase();
                    // ↓ 是否包含。
                    return haystack.indexOf(query) >= 0;
                });
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 名称。
            name: function (item) {
                return this.locale === "zh" ? item.name_zh : item.name_en;
            },
            // ↓ 单位。
            unit: function (item) {
                return this.locale === "zh" ? item.unit_zh : item.unit_en;
            },
            // ↓ 参考范围。
            reference: function (item) {
                return this.locale === "zh" ? item.reference_zh : item.reference_en;
            },
            // ↓ 解释。
            explain: function (item) {
                return this.locale === "zh" ? item.explain_zh : item.explain_en;
            },
            // ↓ 建议。
            advice: function (item) {
                return this.locale === "zh" ? item.advice_zh : item.advice_en;
            },
            // ↓ 分类标签：把技术类别翻译成中英文。
            categoryLabel: function (item) {
                // ↓ 类别词典。
                const map = {
                    chest: {en: "Chest", zh: "胸部"}, abdomen: {en: "Abdomen", zh: "腹部"},
                    bone: {en: "Bone", zh: "骨骼"}, heart: {en: "Heart", zh: "心脏"},
                    lab: {en: "Laboratory", zh: "化验"}, other: {en: "Other", zh: "其他"},
                };
                // ↓ 取对应语言。
                const label = map[item.category] || map.other;
                // ↓ 返回。
                return label[this.locale] || label.en;
            },
            // ↓ 异常方向标签：解释“高值异常 / 低值异常 / 双侧异常”。
            directionLabel: function (item) {
                // ↓ 方向词典。
                const map = {
                    high_bad: {en: "Higher values need more attention", zh: "数值越高越需关注"},
                    low_bad: {en: "Lower values need more attention", zh: "数值越低越需关注"},
                    two_sided: {en: "Both very low and very high values matter", zh: "过高或过低都需关注"},
                };
                // ↓ 取对应语言。
                const label = map[item.direction] || map.high_bad;
                // ↓ 返回。
                return label[this.locale] || label.en;
            },
            // ↓ 选中。
            select: function (item) {
                // ↓ 保存。
                this.selected = item;
            },
            // ↓ 卡片样式：选中项用强调色描边，其余用普通边框。
            cardStyle: function (item) {
                // ↓ 是否选中。
                const active = this.selected && this.selected.key === item.key;
                // ↓ 返回样式对象。
                return {borderColor: active ? "var(--accent)" : "var(--border)", cursor: "pointer"};
            },
            // ↓ 加载词典。
            load: function () {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 请求。
                window.AIP.api.get("/api/domain/indicators").then(function (data) {
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 默认选中第一个。
                    this.selected = this.items[0] || null;
                    // ↓ 保存教学范围说明。
                    this.note = this.locale === "zh" ? data.note_zh : data.note_en;
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束。
                    this.loading = false;
                }.bind(this));
            },
        },
    };

    /* ------------------------------------------------------------------
       五、模型与免责声明
       ------------------------------------------------------------------ */

    // ↓ 模型页组件。
    const ModelView = {
        // ↓ 组件名。
        name: "MedReportModel",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('mr.modelTitle') }}</h1>
            <p class="page-sub">{{ t('mr.modelSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <!-- ↓ 错误状态 -->
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('mr.loadFailed') }}</div>
            <div class="empty-text">{{ error }}</div>
          </div>
        </div>
        <!-- ↓ 模型信息 -->
        <template v-else-if="model">
          <!-- ↓ 顶部统计卡 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('mr.cnnAccuracy') }}</div>
              <div class="stat-value">{{ pct(model.cnn.accuracy) }}</div>
              <div class="stat-foot">{{ model.cnn.samples }} {{ t('mr.samplesCount') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('mr.riskAccuracy') }}</div>
              <div class="stat-value">{{ pct(model.risk.accuracy) }}</div>
              <div class="stat-foot">{{ model.risk.samples }} {{ t('mr.samplesCount') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('mr.totalReports') }}</div>
              <div class="stat-value">{{ stats ? stats.total : 0 }}</div>
              <div class="stat-foot">{{ t('mr.recent30') }} {{ stats ? stats.recent_30d : 0 }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('mr.avgIndicators') }}</div>
              <div class="stat-value">{{ stats ? stats.avg_indicators : 0 }}</div>
              <div class="stat-foot">{{ t('mr.avgAbnormal') }} {{ stats ? stats.avg_abnormal : 0 }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ CNN 卡片 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mr.cnnModel') }}</div>
                <span class="badge" :class="model.cnn.ready ? 'badge-success' : 'badge-danger'">{{ model.cnn.ready ? t('mr.ready') : t('mr.notReady') }}</span>
              </div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('mr.accuracy') }}</span><span class="mono">{{ pct(model.cnn.accuracy) }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.trainAccuracy') }}</span><span class="mono">{{ pct(model.cnn.train_accuracy) }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.samplesCount') }}</span><span class="mono">{{ model.cnn.samples }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.classes') }}</span><span class="mono">{{ model.cnn.classes.length }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.weights') }}</span><span class="mono">{{ model.cnn.weights_bytes }} B</span></div>
                <div class="kv"><span class="faint">{{ t('mr.trainedAt') }}</span><span class="faint small">{{ model.cnn.trained_at }}</span></div>
                <p class="hint mt-8" style="margin-bottom:0;">{{ model.cnn.method }}</p>
              </div>
            </section>
            <!-- ↓ 风险模型卡片 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('mr.riskModel') }}</div>
                <span class="badge" :class="model.risk.ready ? 'badge-success' : 'badge-danger'">{{ model.risk.ready ? t('mr.ready') : t('mr.notReady') }}</span>
              </div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('mr.accuracy') }}</span><span class="mono">{{ pct(model.risk.accuracy) }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.samplesCount') }}</span><span class="mono">{{ model.risk.samples }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.features') }}</span><span class="mono">{{ model.risk.features.length }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.classes') }}</span><span class="mono">{{ model.risk.classes.join(' / ') }}</span></div>
                <div class="kv"><span class="faint">{{ t('mr.trainedAt') }}</span><span class="faint small">{{ model.risk.trained_at }}</span></div>
                <p class="hint mt-8" style="margin-bottom:0;">{{ model.risk.method }}</p>
              </div>
            </section>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 损失曲线 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mr.lossCurve') }}</div></div>
              <div class="card-body"><div ref="lossChart" class="chart"></div></div>
            </section>
            <!-- ↓ 风险系数图 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mr.coefTitle') }}</div></div>
              <div class="card-body"><div ref="coefChart" class="chart"></div></div>
            </section>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ CNN 混淆矩阵 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mr.confusion') }}</div><span class="badge">{{ t('mr.cnnModel') }}</span></div>
              <div class="card-body">
                <div class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('mr.trueLabel') }}</th>
                        <th v-for="cls in model.cnn.classes" :key="cls">{{ classLabel(cls) }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(row, i) in model.cnn.confusion" :key="i">
                        <td class="strong small">{{ classLabel(model.cnn.classes[i]) }}</td>
                        <td v-for="(value, j) in row" :key="j" class="mono" :style="cellStyle(value, i, j)">{{ value }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
            <!-- ↓ 风险分布 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('mr.byBand') }}</div><span class="badge">{{ t('mr.statsTitle') }}</span></div>
              <div class="card-body"><div ref="bandChart" class="chart"></div></div>
            </section>
          </div>

          <!-- ↓ 风险系数表 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('mr.coefficients') }}</div><span class="badge">{{ t('mr.riskModel') }}</span></div>
            <div class="card-body">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr><th>{{ t('mr.features') }}</th><th>{{ t('mr.band.low') }}</th><th>{{ t('mr.band.moderate') }}</th><th>{{ t('mr.band.high') }}</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in model.risk.coefficients" :key="row.feature">
                      <td class="mono small">{{ row.feature }}</td>
                      <td class="mono">{{ row.low }}</td>
                      <td class="mono">{{ row.moderate }}</td>
                      <td class="mono">{{ row.high }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 规则权重与阈值 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('mr.ruleWeights') }}</div><span class="badge">{{ t('mr.thresholds') }}: {{ model.risk.rule_thresholds.moderate }} / {{ model.risk.rule_thresholds.high }}</span></div>
            <div class="card-body">
              <div class="row" style="flex-wrap:wrap;gap:8px;">
                <span v-for="(value, key) in model.risk.rule_weights" :key="key" class="badge">{{ key }}: {{ value }}</span>
              </div>
            </div>
          </section>

          <!-- ↓ 边界说明：这是课程报告里最需要强调的部分 -->
          <div class="grid grid-2 mt-16">
            <section class="card" style="border-color:var(--warning);">
              <div class="card-head"><div class="card-title">{{ t('mr.noDiagnosisTitle') }}</div></div>
              <div class="card-body"><p class="small muted" style="margin:0;">{{ t('mr.noDiagnosisText') }}</p></div>
            </section>
            <section class="card" style="border-color:var(--warning);">
              <div class="card-head"><div class="card-title">{{ t('mr.ocrTitle') }}</div></div>
              <div class="card-body"><p class="small muted" style="margin:0;">{{ t('mr.ocrText') }}</p></div>
            </section>
          </div>

          <section class="card mt-16" style="border-color:var(--warning);background:#fffbeb;">
            <div class="card-head"><div class="card-title">{{ t('mr.boundary') }}</div></div>
            <div class="card-body">
              <p class="small" style="margin:0;">{{ model.disclaimer[locale] || model.disclaimer.en }}</p>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            return {AIP: window.AIP, model: null, stats: null, loading: false, error: "", charts: []};
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载模型与统计。
        mounted: function () {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载：释放 ECharts 实例。
        beforeUnmount: function () {
            // ↓ 逐个释放。
            this.charts.forEach(function (chart) {
                if (chart) chart.dispose();
            });
            // ↓ 清空。
            this.charts = [];
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            pct: pct,
            // ↓ 类别标签：优先使用元数据中的中英文名。
            classLabel: function (key) {
                // ↓ 取标签。
                const labels = this.model && this.model.cnn.labels ? this.model.cnn.labels[key] : null;
                // ↓ 按语言。
                return labels ? (labels[this.locale] || labels.en) : key;
            },
            // ↓ 混淆矩阵单元格样式：对角线上的非零值用浅色底突出正确预测。
            cellStyle: function (value, rowIndex, colIndex) {
                // ↓ 是否对角线且数值大于 0。
                const correct = value > 0 && rowIndex === colIndex;
                // ↓ 返回样式对象。
                return {background: correct ? "var(--surface-2)" : "transparent"};
            },
            // ↓ 加载数据。
            load: function () {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 并行请求模型与统计。
                Promise.all([
                    window.AIP.api.get("/api/domain/model"),
                    window.AIP.api.get("/api/domain/stats"),
                ]).then(function (results) {
                    // ↓ 保存模型。
                    this.model = results[0];
                    // ↓ 保存统计。
                    this.stats = results[1];
                    // ↓ 下一帧渲染图表。
                    this.$nextTick(this.renderCharts);
                }.bind(this)).catch(function (err) {
                    // ↓ 错误信息。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束。
                    this.loading = false;
                }.bind(this));
            },
            // ↓ 渲染三个图表。
            renderCharts: function () {
                // ↓ 防御。
                if (!this.model) return;
                // ↓ 先释放旧图。
                this.charts.forEach(function (chart) {
                    if (chart) chart.dispose();
                });
                // ↓ 清空。
                this.charts = [];
                // ↓ 损失曲线。
                if (this.$refs.lossChart) {
                    // ↓ 损失数组。
                    const losses = this.model.cnn.loss_history || [];
                    // ↓ X 轴标签。
                    const labels = losses.map(function (_, index) {
                        return "E" + (index + 1);
                    });
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "axis"},
                        grid: {left: 40, right: 16, top: 20, bottom: 30},
                        xAxis: {type: "category", data: labels, axisLabel: {fontSize: 10}},
                        yAxis: {type: "value", axisLabel: {fontSize: 10}},
                        series: [{
                            type: "line",
                            smooth: true,
                            data: losses,
                            symbolSize: 4,
                            lineStyle: {width: 2},
                            areaStyle: {opacity: 0.12},
                            itemStyle: {color: window.AIP.accent()}
                        }],
                    };
                    // ↓ 创建。
                    this.charts.push(window.AIP.chart(this.$refs.lossChart, option));
                }
                // ↓ 风险系数图：展示 high 类的系数，便于解释哪些指标推高风险。
                if (this.$refs.coefChart) {
                    // ↓ 系数行。
                    const rows = this.model.risk.coefficients || [];
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "axis"},
                        grid: {left: 120, right: 20, top: 16, bottom: 24},
                        xAxis: {type: "value", axisLabel: {fontSize: 10}},
                        yAxis: {
                            type: "category", data: rows.map(function (row) {
                                return row.feature;
                            }), axisLabel: {fontSize: 9}
                        },
                        series: [{
                            type: "bar", data: rows.map(function (row) {
                                return row.high;
                            }), itemStyle: {color: window.AIP.accent()}
                        }],
                    };
                    // ↓ 创建。
                    this.charts.push(window.AIP.chart(this.$refs.coefChart, option));
                }
                // ↓ 风险分布饼图。
                if (this.$refs.bandChart && this.stats) {
                    // ↓ 数据。
                    const data = (this.stats.by_band || []).map(function (row) {
                        // ↓ 标签按语言。
                        const label = row.label || {};
                        // ↓ 返回。
                        return {
                            name: label[this.locale] || label.en || row.band,
                            value: row.count,
                            itemStyle: {color: bandColor(row.band)}
                        };
                    }, this);
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "item"},
                        series: [{type: "pie", radius: ["45%", "70%"], data: data, label: {fontSize: 10}}],
                    };
                    // ↓ 创建。
                    this.charts.push(window.AIP.chart(this.$refs.bandChart, option));
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册页面与文案
       ------------------------------------------------------------------ */

    // ↓ 注册到平台。
    window.ProjectPages = {
        // ↓ 默认进入解释工作台。
        home: "interpreter",
        // ↓ 四个视图。
        views: [
            {
                key: "interpreter",
                icon: "activity",
                label: {en: "Interpreter", zh: "报告解读"},
                roles: ["user", "admin"],
                component: InterpreterView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "indicators",
                icon: "book",
                label: {en: "Indicator guide", zh: "指标词典"},
                roles: ["user", "admin"],
                component: IndicatorsView
            },
            {
                key: "model",
                icon: "shield",
                label: {en: "Model & disclaimer", zh: "模型与免责"},
                roles: ["user", "admin"],
                component: ModelView
            },
        ],
        // ↓ 中英文文案。
        i18n: {
            en: {
                "mr.title": "Medical Report Interpreter",
                "mr.subtitle": "Explain CT report indicators in plain language. The CNN reads the layout, rules extract values, and logistic regression estimates a risk band. This is a teaching demo, never a diagnosis.",
                "mr.input": "Report input",
                "mr.tabText": "Paste text",
                "mr.tabImage": "Upload image",
                "mr.offline": "Offline models",
                "mr.newAnalysis": "New analysis",
                "mr.samples": "Load a sample report",
                "mr.noSamples": "Samples are not available.",
                "mr.reportText": "Report text",
                "mr.textPlaceholder": "Paste the findings section of your CT report here. Include indicator names and values, for example: Largest pulmonary nodule: 7 mm.",
                "mr.textHint": "Only the text you paste is parsed. Nothing is sent to the internet.",
                "mr.analyze": "Analyze text",
                "mr.analyzing": "Analyzing…",
                "mr.clear": "Clear",
                "mr.chooseImage": "Choose a report image",
                "mr.uploadHint": "PNG or JPG, up to 20 MB. The CNN classifies the layout; it does not perform character-level OCR.",
                "mr.noFile": "No image selected.",
                "mr.classify": "Classify layout",
                "mr.classifying": "Classifying…",
                "mr.detectedLayout": "Detected layout",
                "mr.confidence": "Confidence",
                "mr.probabilities": "Class probabilities",
                "mr.recognizedText": "Recognized text (editable)",
                "mr.recognizedPlaceholder": "The layout-based draft appears here. Replace the sample values with the values printed on your report.",
                "mr.recognizedHint": "Correct the text before analysis. The draft is not OCR output.",
                "mr.interpret": "Interpret corrected text",
                "mr.emptyTitle": "Ready when you are",
                "mr.emptyText": "Paste a report or upload an image. The result shows indicators, a risk band, a plain-language explanation, lifestyle suggestions and a guardrail check.",
                "mr.results": "Analysis result",
                "mr.print": "Print",
                "mr.riskBand": "Risk band",
                "mr.riskScore": "Risk score",
                "mr.confidenceLabel": "Confidence",
                "mr.ruleBand": "Rule band",
                "mr.modelBand": "Model band",
                "mr.redFlags": "Critical red flags",
                "mr.noRedFlags": "No critical red flag was found in the extracted indicators.",
                "mr.seeDoctor": "Please see a doctor",
                "mr.action": "Suggested action",
                "mr.modelProb": "Model probabilities",
                "mr.indicators": "Indicators",
                "mr.noIndicators": "No numeric indicator was extracted. Please paste or correct the report text.",
                "mr.indicatorCount": "Indicators",
                "mr.abnormalCount": "Abnormal",
                "mr.criticalCount": "Critical",
                "mr.name": "Indicator",
                "mr.value": "Value",
                "mr.reference": "Reference range",
                "mr.flag": "Status",
                "mr.explanation": "Plain-language explanation",
                "mr.plainLanguage": "Bilingual",
                "mr.evidence": "Knowledge-base evidence",
                "mr.noEvidence": "No matching knowledge passage was found.",
                "mr.lifestyle": "Cautious lifestyle advice",
                "mr.guard": "Hallucination guard",
                "mr.guardPassed": "Passed",
                "mr.guardFailed": "Needs review",
                "mr.checkedNumbers": "Numbers checked",
                "mr.evidenceCount": "Evidence items",
                "mr.unverified": "Unverified numbers",
                "mr.forbidden": "Forbidden phrases",
                "mr.guardNote": "The guard only allows values that were extracted from the text or fixed rule ranges. It also blocks diagnostic claims such as “you have” or “confirmed”.",
                "mr.disclaimer": "Disclaimer",
                "mr.pipeline": "How the pipeline works",
                "mr.step1": "Parse the report text with rule and lexicon matching to extract name, value, unit and reference range.",
                "mr.step2": "Run the trained SmallCNN on the image to classify the report layout.",
                "mr.step3": "Combine rule scores with a trained logistic regression to estimate low, moderate or high risk.",
                "mr.step4": "Generate a guarded bilingual explanation with lifestyle advice and an explicit no-diagnosis disclaimer.",
                "mr.history": "Report history",
                "mr.historySub": "Every analysis is stored locally. Open a record to review the values, risk band and guardrail result.",
                "mr.noHistory": "No report yet",
                "mr.noHistoryText": "Analyze a pasted report or upload an image in the interpreter.",
                "mr.allBands": "All risk bands",
                "mr.titleColumn": "Report",
                "mr.type": "Type",
                "mr.sourceText": "Pasted text",
                "mr.sourceImage": "Uploaded image",
                "mr.view": "Open",
                "mr.deleteConfirm": "Delete this report and its analysis?",
                "mr.deleted": "Report deleted.",
                "mr.guide": "Indicator guide",
                "mr.guideSub": "Teaching reference ranges, units, explanations and cautious advice for each indicator the parser understands.",
                "mr.searchPlaceholder": "Search by name or key…",
                "mr.noResults": "No matching indicator",
                "mr.guideNote": "These ranges are simplified teaching references, not clinical guidelines. Always use the range printed on your own report.",
                "mr.range": "Reference range",
                "mr.unit": "Unit",
                "mr.direction": "Direction",
                "mr.explain": "What it means",
                "mr.advice": "Cautious advice",
                "mr.modelTitle": "Model card and disclaimer",
                "mr.modelSub": "Training metrics, confusion matrices, coefficients and the boundary of this teaching demo.",
                "mr.cnnModel": "CNN layout classifier",
                "mr.riskModel": "Logistic risk model",
                "mr.cnnAccuracy": "CNN test accuracy",
                "mr.riskAccuracy": "Risk test accuracy",
                "mr.accuracy": "Test accuracy",
                "mr.trainAccuracy": "Train accuracy",
                "mr.samplesCount": "samples",
                "mr.classes": "Classes",
                "mr.features": "Features",
                "mr.weights": "Weights",
                "mr.trainedAt": "Trained at",
                "mr.method": "Method",
                "mr.confusion": "Confusion matrix",
                "mr.trueLabel": "True \\ predicted",
                "mr.lossCurve": "Training loss curve",
                "mr.coefTitle": "Risk coefficients (high band)",
                "mr.coefficients": "Coefficient table",
                "mr.ruleWeights": "Rule weights",
                "mr.thresholds": "Thresholds",
                "mr.statsTitle": "Usage statistics",
                "mr.totalReports": "Total reports",
                "mr.recent30": "Last 30 days",
                "mr.byBand": "Reports by risk band",
                "mr.byType": "Reports by layout",
                "mr.avgIndicators": "Average indicators",
                "mr.avgAbnormal": "Average abnormal",
                "mr.ready": "Loaded",
                "mr.notReady": "Not loaded",
                "mr.loadFailed": "Could not load model information",
                "mr.boundary": "No-diagnosis boundary",
                "mr.boundaryText": "This application is a teaching demo. It does not diagnose disease, does not replace a radiologist or clinician, and must not be used to start, stop or change treatment.",
                "mr.noDiagnosisTitle": "Never a diagnosis",
                "mr.noDiagnosisText": "A low band does not prove that nothing is wrong. A high band is not a diagnosis. Always discuss the original images and the full report with a qualified clinician.",
                "mr.ocrTitle": "OCR limitation",
                "mr.ocrText": "The CNN classifies the report layout, not the characters. The recognized text is a layout-based template that you must correct manually. There is no character-level OCR in this offline demo.",
                "mr.printBlocked": "The print window was blocked. Please allow pop-ups and try again.",
                "mr.needText": "Please paste or correct the report text first.",
                "mr.needImage": "Please choose an image first.",
                "mr.badImage": "Only PNG or JPG images are supported.",
                "mr.tooLarge": "The image must be smaller than 20 MB.",
                "mr.sampleLoaded": "Sample loaded. Press Analyze text when ready.",
                "mr.analyzed": "Analysis complete.",
                "mr.classified": "Layout classified. Please review the recognized text.",
                "mr.flagNormal": "Within range",
                "mr.flagAbnormal": "Outside range",
                "mr.flagCritical": "Critical",
                "mr.band.low": "Low",
                "mr.band.moderate": "Moderate",
                "mr.band.high": "High",
                "mr.band.unknown": "Insufficient data",
                "mr.override.agreement": "Rule and model agree",
                "mr.override.rule_more_conservative": "Rules are more conservative",
                "mr.override.model_more_conservative": "Model is more conservative",
                "mr.override.critical_red_flag": "Critical red flag overrides",
                "mr.override.no_indicators": "No indicators",
            },
            zh: {
                "mr.title": "医疗报告解读助手",
                "mr.subtitle": "用通俗语言解释 CT 报告关键指标：CNN 识别版式，规则抽取数值，逻辑回归估计风险区间。本应用是教学演示，绝不提供诊断。",
                "mr.input": "报告输入",
                "mr.tabText": "粘贴文本",
                "mr.tabImage": "上传图片",
                "mr.offline": "离线模型",
                "mr.newAnalysis": "新建分析",
                "mr.samples": "载入示例报告",
                "mr.noSamples": "示例暂不可用。",
                "mr.reportText": "报告文本",
                "mr.textPlaceholder": "把 CT 报告的“影像所见”部分粘贴到这里，包含指标名称与数值，例如：最大肺结节直径 7 mm。",
                "mr.textHint": "只解析你粘贴的文本，不会发送到互联网。",
                "mr.analyze": "分析文本",
                "mr.analyzing": "分析中…",
                "mr.clear": "清空",
                "mr.chooseImage": "选择报告图片",
                "mr.uploadHint": "支持 PNG 或 JPG，最大 20 MB。CNN 只判断版式，不做字符级 OCR。",
                "mr.noFile": "尚未选择图片。",
                "mr.classify": "识别版式",
                "mr.classifying": "识别中…",
                "mr.detectedLayout": "检测到的版式",
                "mr.confidence": "置信度",
                "mr.probabilities": "各类别概率",
                "mr.recognizedText": "识别文本（可编辑）",
                "mr.recognizedPlaceholder": "这里会出现按版式生成的草稿。请把示例数值替换成你报告上的真实数值。",
                "mr.recognizedHint": "分析前请先修正文本；草稿不是 OCR 结果。",
                "mr.interpret": "解读修正后的文本",
                "mr.emptyTitle": "随时开始",
                "mr.emptyText": "粘贴报告或上传图片。结果会展示指标、风险区间、通俗解释、生活方式建议与防幻觉检查。",
                "mr.results": "分析结果",
                "mr.print": "打印",
                "mr.riskBand": "风险区间",
                "mr.riskScore": "风险分数",
                "mr.confidenceLabel": "置信度",
                "mr.ruleBand": "规则区间",
                "mr.modelBand": "模型区间",
                "mr.redFlags": "危急红标",
                "mr.noRedFlags": "已提取指标中没有发现危急红标。",
                "mr.seeDoctor": "请尽快就医",
                "mr.action": "建议行动",
                "mr.modelProb": "模型概率",
                "mr.indicators": "指标",
                "mr.noIndicators": "没有提取到数值指标，请粘贴或修正报告文本。",
                "mr.indicatorCount": "指标数",
                "mr.abnormalCount": "异常",
                "mr.criticalCount": "危急",
                "mr.name": "指标",
                "mr.value": "数值",
                "mr.reference": "参考范围",
                "mr.flag": "状态",
                "mr.explanation": "通俗语言解释",
                "mr.plainLanguage": "中英双语",
                "mr.evidence": "知识库依据",
                "mr.noEvidence": "没有检索到匹配的知识片段。",
                "mr.lifestyle": "谨慎的生活方式建议",
                "mr.guard": "防幻觉检查",
                "mr.guardPassed": "通过",
                "mr.guardFailed": "需要复核",
                "mr.checkedNumbers": "已检查数字",
                "mr.evidenceCount": "证据条数",
                "mr.unverified": "未溯源数字",
                "mr.forbidden": "禁用措辞",
                "mr.guardNote": "防幻觉检查只允许使用从文本中提取的数值或固定规则范围，并拦截“你患有”“确诊”等诊断性断言。",
                "mr.disclaimer": "免责声明",
                "mr.pipeline": "流水线如何工作",
                "mr.step1": "用规则与词典解析报告文本，抽取名称、数值、单位与参考范围。",
                "mr.step2": "对图片运行训练好的 SmallCNN，判断报告版式。",
                "mr.step3": "把规则分数与训练好的逻辑回归结合，估计低/中/高风险。",
                "mr.step4": "生成受约束的中英文解释、生活方式建议与明确的“不诊断”声明。",
                "mr.history": "报告历史",
                "mr.historySub": "每次分析都保存在本地。打开记录可复查数值、风险区间与防幻觉结果。",
                "mr.noHistory": "还没有报告",
                "mr.noHistoryText": "请先在“报告解读”中粘贴文本或上传图片。",
                "mr.allBands": "全部风险区间",
                "mr.titleColumn": "报告",
                "mr.type": "类型",
                "mr.sourceText": "粘贴文本",
                "mr.sourceImage": "上传图片",
                "mr.view": "打开",
                "mr.deleteConfirm": "确定删除这条报告及其分析结果？",
                "mr.deleted": "报告已删除。",
                "mr.guide": "指标词典",
                "mr.guideSub": "解析器支持的每项指标：教学参考范围、单位、解释与谨慎建议。",
                "mr.searchPlaceholder": "按名称或 key 搜索…",
                "mr.noResults": "没有匹配的指标",
                "mr.guideNote": "这些范围是简化的教学参考，不是临床指南。请始终以你自己报告上印出的范围为准。",
                "mr.range": "参考范围",
                "mr.unit": "单位",
                "mr.direction": "异常方向",
                "mr.explain": "指标含义",
                "mr.advice": "谨慎建议",
                "mr.modelTitle": "模型卡片与免责声明",
                "mr.modelSub": "训练指标、混淆矩阵、系数，以及本教学演示的能力边界。",
                "mr.cnnModel": "CNN 版式分类器",
                "mr.riskModel": "逻辑回归风险模型",
                "mr.cnnAccuracy": "CNN 测试准确率",
                "mr.riskAccuracy": "风险模型测试准确率",
                "mr.accuracy": "测试准确率",
                "mr.trainAccuracy": "训练准确率",
                "mr.samplesCount": "样本",
                "mr.classes": "类别",
                "mr.features": "特征",
                "mr.weights": "权重",
                "mr.trainedAt": "训练时间",
                "mr.method": "方法",
                "mr.confusion": "混淆矩阵",
                "mr.trueLabel": "真实 \\\\ 预测",
                "mr.lossCurve": "训练损失曲线",
                "mr.coefTitle": "风险系数（高风险类）",
                "mr.coefficients": "系数表",
                "mr.ruleWeights": "规则权重",
                "mr.thresholds": "阈值",
                "mr.statsTitle": "使用统计",
                "mr.totalReports": "报告总数",
                "mr.recent30": "最近 30 天",
                "mr.byBand": "按风险区间统计",
                "mr.byType": "按版式统计",
                "mr.avgIndicators": "平均指标数",
                "mr.avgAbnormal": "平均异常数",
                "mr.ready": "已加载",
                "mr.notReady": "未加载",
                "mr.loadFailed": "无法加载模型信息",
                "mr.boundary": "不诊断边界",
                "mr.boundaryText": "本应用是教学演示，不诊断疾病，不替代放射科医生或临床医生，也不能用于开始、停止或更改治疗。",
                "mr.noDiagnosisTitle": "永远不是诊断",
                "mr.noDiagnosisText": "低风险不代表一定没有问题，高风险也不是诊断。请务必携带原始影像与完整报告，与合格的医生讨论。",
                "mr.ocrTitle": "OCR 能力限制",
                "mr.ocrText": "CNN 只判断报告版式，不识别字符。识别文本是按版式生成的模板，必须由你手动修正；这个离线演示没有字符级 OCR。",
                "mr.printBlocked": "打印窗口被拦截，请允许弹窗后重试。",
                "mr.needText": "请先粘贴或修正报告文本。",
                "mr.needImage": "请先选择图片。",
                "mr.badImage": "只支持 PNG 或 JPG 图片。",
                "mr.tooLarge": "图片必须小于 20 MB。",
                "mr.sampleLoaded": "示例已载入，准备好后点击“分析文本”。",
                "mr.analyzed": "分析完成。",
                "mr.classified": "版式识别完成，请检查识别文本。",
                "mr.flagNormal": "范围内",
                "mr.flagAbnormal": "超出范围",
                "mr.flagCritical": "危急",
                "mr.band.low": "低",
                "mr.band.moderate": "中",
                "mr.band.high": "高",
                "mr.band.unknown": "数据不足",
                "mr.override.agreement": "规则与模型一致",
                "mr.override.rule_more_conservative": "规则层更保守",
                "mr.override.model_more_conservative": "模型层更保守",
                "mr.override.critical_red_flag": "危急红标直接覆盖",
                "mr.override.no_indicators": "没有指标",
            },
        },
    };
})();
