/* ==========================================================================
   pages.js —— 法律援助与咨询助手的业务页面

   四个视图：
   1. consult    ：引导式案情录入 + 分析结果（引用、理由、行动方案、证据清单、时间轴、催告函）；
   2. statutes   ：法条检索、详情、知识图谱与相关条文；
   3. procedures ：劳动仲裁、劳动诉讼、租赁协商与租赁诉讼的步骤和期限；
   4. history    ：历史咨询列表、详情、删除与个人统计。

   平台能力全部通过 window.AIP 访问；pages.js 在 shell.js 之前加载，
   因此文件加载阶段不能解构 AIP，只能在组件运行时读取。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误会尽早抛出，而不是静默失败。

    /* ------------------------------------------------------------------
       通用小工具
       ------------------------------------------------------------------ */

    // ↓ 从 {en, zh} 结构中按当前语言取文案；缺失时回退英文再回退中文。
    function pick(value, locale) {
        // ↓ 非对象直接返回原值。
        if (!value || typeof value !== "object") return value || "";
        // ↓ 按语言取，失败回退。
        return value[locale] || value.en || value.zh || "";
    }

    // ↓ 把 0-1 的分数转成百分比文本。
    function pct(value) {
        // ↓ 非法值按 0 处理。
        const num = Number(value || 0);
        // ↓ 四舍五入到整数百分比。
        return Math.round(num * 100) + "%";
    }

    // ↓ 时间轴/行动步骤状态对应徽标样式。
    function statusBadge(status) {
        // ↓ 映射表。
        const map = {
            past: "badge",
            today: "badge-warning",
            urgent: "badge-warning",
            overdue: "badge-danger",
            upcoming: "badge-info",
            done: "badge-success",
        };
        // ↓ 返回对应样式。
        return map[status] || "badge";
    }

    // ↓ 把状态代码翻译成当前语言。
    function statusText(status, t) {
        // ↓ 映射到 i18n key。
        const map = {
            past: "la.statusPast",
            today: "la.statusToday",
            urgent: "la.statusUrgent",
            overdue: "la.statusOverdue",
            upcoming: "la.statusUpcoming",
            done: "la.statusDone",
        };
        // ↓ 取文案。
        return t(map[status] || "la.statusUpcoming");
    }

    // ↓ 法条引用拼接：输入 [{zh,en}] 数组。
    function citationsText(list, locale) {
        // ↓ 非数组返回空串。
        if (!Array.isArray(list)) return "";
        // ↓ 逐项取当前语言。
        return list.map(function (item) {
            return pick(item, locale);
        }).filter(Boolean).join(locale === "zh" ? "、" : "; ");
    }

    // ↓ HTML 转义：打印催告函时需要把文本放进新窗口。
    function escapeHtml(text) {
        // ↑ 如果不转义，用户输入里的 <script> 会被当成标签执行。
        return String(text || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    // ↓ 金额显示：保留两位小数并加千分位。
    function money(value) {
        // ↓ 转数字。
        const num = Number(value || 0);
        // ↓ 使用本地化格式。
        return "¥" + num.toLocaleString(undefined, {maximumFractionDigits: 0});
    }

    /* ------------------------------------------------------------------
       一、咨询工作台
       ------------------------------------------------------------------ */
    const ConsultView = {
        // ↓ 组件名，便于调试。
        name: "LegalConsult",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、副标题与模型徽标。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('la.title') }}</h1>
            <p class="page-sub">{{ t('la.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent" v-if="model">
              TF-IDF + LSA · Tree {{ pct(model.rule_model.accuracy) }}
            </span>
            <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('la.reset') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：引导式表单。 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('la.guided') }}</div>
                <span class="badge">{{ t('la.offline') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 步骤 1：争议类型。 -->
                <div class="field">
                  <label class="label">{{ t('la.disputeType') }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:8px;">
                    <button v-for="ct in caseTypes" :key="ct.key" class="btn" :class="type === ct.key ? 'btn-primary' : 'btn-ghost'" @click="chooseType(ct)">
                      <Icon :name="ct.icon || 'file'" :size="15" />
                      <span>{{ pick(ct.label, locale) }}</span>
                    </button>
                  </div>
                  <div class="hint mt-8" v-if="currentType">{{ pick(currentType.intro, locale) }}</div>
                </div>

                <!-- ↓ 步骤 2：议题。 -->
                <div class="field">
                  <label class="label">{{ t('la.issue') }}</label>
                  <select class="select" v-model="issue" @change="onIssueChange">
                    <option v-for="item in issues" :key="item.key" :value="item.key">{{ pick(item.label, locale) }}</option>
                  </select>
                </div>

                <!-- ↓ 步骤 3：事实勾选。 -->
                <div class="field">
                  <div class="between">
                    <label class="label" style="margin:0;">{{ t('la.facts') }}</label>
                    <button class="btn btn-sm btn-ghost" @click="useSuggested" :disabled="!selectedIssue">
                      <Icon name="check" :size="13" /> {{ t('la.useSuggested') }}
                    </button>
                  </div>
                  <div class="hint">{{ t('la.factsHint') }}</div>
                  <div class="grid grid-2" style="gap:6px 14px;margin-top:8px;">
                    <label v-for="f in factOptions" :key="f.key" class="row small" style="gap:7px;align-items:flex-start;cursor:pointer;">
                      <input type="checkbox" v-model="facts" :value="f.key" />
                      <span>{{ pick(f.label, locale) }}</span>
                      <span v-if="f.suggested" class="badge badge-accent" style="font-size:10px;padding:1px 6px;">{{ t('la.suggested') }}</span>
                    </label>
                  </div>
                </div>

                <!-- ↓ 步骤 4：自由描述。 -->
                <div class="field">
                  <label class="label">{{ t('la.description') }}</label>
                  <textarea class="textarea" v-model="description" rows="5" :placeholder="t('la.descPlaceholder')"></textarea>
                  <div class="hint">{{ t('la.descHint') }}</div>
                </div>

                <!-- ↓ 步骤 5：已有证据。 -->
                <div class="field">
                  <label class="label">{{ t('la.evidence') }}</label>
                  <div class="hint">{{ t('la.evidenceHint') }}</div>
                  <div class="grid grid-2" style="gap:6px 14px;margin-top:8px;">
                    <label v-for="e in evidenceOptions" :key="e.key" class="row small" style="gap:7px;align-items:flex-start;cursor:pointer;">
                      <input type="checkbox" v-model="evidence" :value="e.key" />
                      <span>{{ pick(e.label, locale) }}</span>
                      <span v-if="e.suggested" class="badge badge-info" style="font-size:10px;padding:1px 6px;">{{ t('la.recommended') }}</span>
                    </label>
                  </div>
                </div>

                <!-- ↓ 步骤 6：日期。 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('la.startDate') }}</label>
                    <input class="input" type="date" v-model="dates.start_date" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('la.endDate') }}</label>
                    <input class="input" type="date" v-model="dates.end_date" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('la.incidentDate') }}</label>
                    <input class="input" type="date" v-model="dates.incident_date" />
                  </div>
                </div>

                <!-- ↓ 步骤 7：金额。 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('la.claimAmount') }}</label>
                    <input class="input" type="number" min="0" step="100" v-model="amounts.claim_amount" />
                  </div>
                  <div class="field" v-if="type === 'labor'">
                    <label class="label">{{ t('la.monthlyWage') }}</label>
                    <input class="input" type="number" min="0" step="100" v-model="amounts.monthly_wage" />
                  </div>
                  <div class="field" v-if="type === 'rental'">
                    <label class="label">{{ t('la.depositAmount') }}</label>
                    <input class="input" type="number" min="0" step="100" v-model="amounts.deposit_amount" />
                  </div>
                  <div class="field" v-if="type === 'rental'">
                    <label class="label">{{ t('la.rentAmount') }}</label>
                    <input class="input" type="number" min="0" step="100" v-model="amounts.rent_amount" />
                  </div>
                </div>

                <!-- ↓ 步骤 8：函件当事人。 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('la.claimant') }}</label>
                    <input class="input" v-model="claimant" :placeholder="t('la.claimantPlaceholder')" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('la.respondent') }}</label>
                    <input class="input" v-model="respondent" :placeholder="t('la.respondentPlaceholder')" />
                  </div>
                </div>

                <!-- ↓ 提交按钮与隐私提示。 -->
                <div class="row between mt-8">
                  <span class="hint">{{ t('la.privacy') }}</span>
                  <button class="btn btn-primary" :disabled="loading || !canSubmit" @click="analyze">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ loading ? t('la.analyzing') : t('la.analyze') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 示例与免责声明。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('la.samples') }}</div>
                <span class="badge">{{ t('la.oneClick') }}</span>
              </div>
              <div class="card-body">
                <div class="row" style="flex-wrap:wrap;gap:8px;">
                  <button v-for="s in samples" :key="s.key" class="chip" @click="loadSample(s)">{{ pick(s.label, locale) }}</button>
                </div>
                <div class="divider"></div>
                <div class="row" style="align-items:flex-start;gap:8px;">
                  <Icon name="alert" :size="16" />
                  <span class="small muted">{{ disclaimer }}</span>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：分析结果。 -->
          <div class="stack">
            <!-- ↓ 未分析时的空状态。 -->
            <div v-if="!result && !loading" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="shield" :size="26" /></div>
                <div class="empty-title">{{ t('la.emptyTitle') }}</div>
                <div class="empty-text">{{ t('la.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap;justify-content:center;">
                  <span class="badge">TF-IDF + LSA</span>
                  <span class="badge">Predicate rules</span>
                  <span class="badge">Knowledge graph</span>
                  <span class="badge">Decision tree</span>
                </div>
              </div>
            </div>

            <!-- ↓ 分析中骨架。 -->
            <div v-if="loading" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="btn-spinner" style="width:24px;height:24px;"></div>
                <div class="empty-title mt-16">{{ t('la.analyzing') }}</div>
                <div class="empty-text">{{ t('la.analyzingHint') }}</div>
              </div>
            </div>

            <!-- ↓ 错误提示。 -->
            <div v-if="error" class="card">
              <div class="card-body">
                <span class="badge badge-danger">{{ t('la.error') }}</span>
                <p class="small muted mt-8" style="margin-bottom:0;">{{ error }}</p>
              </div>
            </div>

            <!-- ↓ 分析结果。 -->
            <template v-if="result && !loading">
              <!-- ↓ 免责声明：始终显示在最上方。 -->
              <section class="card" style="border-color:var(--warning);">
                <div class="card-body">
                  <div class="row" style="align-items:flex-start;gap:10px;">
                    <Icon name="alert" :size="20" />
                    <div>
                      <div class="strong">{{ t('la.disclaimerTitle') }}</div>
                      <p class="small muted" style="margin:6px 0 0;">{{ pick(result.disclaimer, locale) }}</p>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 结果摘要。 -->
              <section class="card">
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('la.result') }}</div>
                      <div class="row" style="gap:8px;margin-top:4px;flex-wrap:wrap;">
                        <span class="badge badge-accent">{{ pick(result.case.issue_label, locale) }}</span>
                        <span class="badge badge-success">{{ result.applicable_count }} {{ t('la.applicableCount') }}</span>
                        <span class="badge" v-if="result.model.source === 'tree'">{{ t('la.treePrediction') }}: {{ result.model.issue_prediction }}</span>
                      </div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('la.confidence') }}</div>
                      <div class="stat-value" style="font-size:26px;">{{ pct(result.confidence) }}</div>
                    </div>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(result.confidence), background: 'var(--accent)' }"></div></div>
                  <div class="kv mt-16" v-if="result.case.summary && result.case.summary.length">
                    <span class="faint">{{ t('la.summary') }}</span>
                    <span class="small">{{ result.case.summary.join(' ') }}</span>
                  </div>
                  <div class="row mt-8" style="flex-wrap:wrap;gap:6px;" v-if="result.case.keywords.length">
                    <span class="badge" v-for="k in result.case.keywords" :key="k">{{ k }}</span>
                  </div>
                </div>
              </section>

              <!-- ↓ 命中的法条。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('la.matches') }}</div>
                  <span class="badge badge-accent">{{ result.matches.length }}</span>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <!-- ↓ 每条法条用 details 折叠，默认展开第一条。 -->
                    <details v-for="(m, i) in result.matches" :key="m.id" class="card" style="box-shadow:none;background:var(--surface-2);" :open="i === 0">
                      <summary style="cursor:pointer;padding:12px 14px;list-style:none;">
                        <div class="between">
                          <div class="row" style="gap:8px;flex-wrap:wrap;">
                            <span class="badge" :class="m.applicable ? 'badge-success' : 'badge-warning'">{{ m.applicable ? t('la.applicableYes') : t('la.applicableNo') }}</span>
                            <span class="strong small">{{ pick(m.citation, locale) }}</span>
                          </div>
                          <span class="mono small faint">{{ pct(m.score) }}</span>
                        </div>
                        <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(m.score), background: m.applicable ? 'var(--success)' : 'var(--warning)' }"></div></div>
                        <div class="small muted mt-8">{{ pick(m.heading, locale) }}</div>
                      </summary>
                      <div class="card-body" style="padding:0 14px 14px;">
                        <p class="small" style="margin:0 0 8px;">{{ pick(m.text, locale) }}</p>
                        <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:8px;">
                          <span class="badge" v-for="tag in m.tags" :key="tag">{{ tag }}</span>
                        </div>
                        <div class="label">{{ t('la.whyApplicable') }}</div>
                        <div class="stack" style="gap:4px;">
                          <div class="row small" style="align-items:flex-start;gap:6px;" v-for="(r, ri) in m.reasoning" :key="ri">
                            <span :class="r.ok ? 'badge badge-success' : 'badge badge-warning'" style="font-size:10px;">{{ r.ok ? '✓' : '×' }}</span>
                            <span class="muted">{{ pick(r, locale) }}</span>
                          </div>
                        </div>
                        <div class="hint mt-8" v-if="m.derivation">{{ t('la.derivation') }}{{ m.derivation }}</div>
                        <div class="label mt-8" v-if="m.related.length">{{ t('la.related') }}</div>
                        <div class="row" style="gap:6px;flex-wrap:wrap;" v-if="m.related.length">
                          <span class="badge" v-for="r in m.related" :key="r.id">{{ pick(r.citation, locale) }}</span>
                        </div>
                      </div>
                    </details>
                  </div>
                </div>
              </section>

              <!-- ↓ 行动方案（按日期排列）。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('la.actionPlan') }}</div>
                  <span class="badge">{{ result.action_plan.length }} {{ t('la.steps') }}</span>
                </div>
                <div class="card-body" style="max-height:520px;overflow-y:auto;">
                  <div class="stack">
                    <div v-for="step in result.action_plan" :key="step.procedure + step.order" class="row" style="align-items:flex-start;gap:10px;">
                      <span class="badge badge-accent" style="min-width:26px;justify-content:center;">{{ step.order }}</span>
                      <div style="flex:1;">
                        <div class="between" style="gap:8px;flex-wrap:wrap;">
                          <span class="strong small">{{ pick(step.title, locale) }}</span>
                          <span class="row" style="gap:6px;">
                            <span class="badge" :class="statusBadge(step.status)">{{ statusText(step.status, t) }}</span>
                            <span class="mono small faint">{{ step.date || ('+' + step.offset_days + 'd') }}</span>
                          </span>
                        </div>
                        <div class="small muted mt-8">{{ pick(step.desc, locale) }}</div>
                        <div class="row mt-8" style="gap:6px;flex-wrap:wrap;" v-if="step.articles.length">
                          <span class="badge" v-for="(a, ai) in step.articles" :key="ai">{{ pick(a, locale) }}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 关键期限。 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('la.timeline') }}</div></div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="(item, i) in deadlines" :key="i" class="row" style="align-items:flex-start;gap:10px;">
                      <span class="badge" :class="statusBadge(item.status)">{{ statusText(item.status, t) }}</span>
                      <div>
                        <div class="small strong">{{ pick(item.title, locale) }}</div>
                        <div class="mono small faint">{{ item.date }}</div>
                        <div class="small muted" v-if="item.desc">{{ pick(item.desc, locale) }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 证据清单。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('la.checklist') }}</div>
                  <span class="badge">{{ haveCount }} / {{ result.evidence_checklist.length }}</span>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:6px;">
                    <label v-for="item in result.evidence_checklist" :key="item.key" class="row small" style="gap:8px;align-items:flex-start;">
                      <input type="checkbox" :checked="item.have" disabled />
                      <span style="flex:1;">{{ pick(item.label, locale) }}</span>
                      <span class="badge" :class="item.have ? 'badge-success' : 'badge-warning'">{{ item.have ? t('la.have') : t('la.missing') }}</span>
                      <span class="faint small" style="max-width:150px;text-align:right;">{{ pick(item.source, locale) }}</span>
                    </label>
                  </div>
                </div>
              </section>

              <!-- ↓ 催告函草稿。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('la.letter') }}</div>
                  <div class="row" style="gap:6px;">
                    <button class="btn btn-sm btn-ghost" @click="copyLetter"><Icon name="copy" :size="14" /> {{ t('common.copy') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="printLetter"><Icon name="file" :size="14" /> {{ t('la.print') }}</button>
                  </div>
                </div>
                <div class="card-body">
                  <div class="hint" style="margin-bottom:8px;">{{ t('la.letterHint') }}</div>
                  <pre class="code" style="white-space:pre-wrap;max-height:360px;overflow:auto;">{{ letterText }}</pre>
                </div>
              </section>

              <!-- ↓ 实务要点与转人工提示。 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('la.notes') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:8px;">
                    <div v-for="(n, i) in result.notes" :key="i" class="small muted">• {{ n.text }}</div>
                  </div>
                  <div class="divider"></div>
                  <div class="row" style="align-items:flex-start;gap:8px;">
                    <Icon name="message" :size="16" />
                    <span class="small muted">{{ pick(result.escalation, locale) }}</span>
                  </div>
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
                caseTypes: [],          // 争议类型定义。
                samples: [],            // 示例案情。
                model: null,            // 模型卡片。
                disclaimer: "",         // 免责声明文本。
                type: "labor",          // 当前争议类型。
                issue: "",              // 当前议题。
                facts: [],              // 勾选事实。
                evidence: [],           // 已持有证据。
                description: "",        // 自由描述。
                dates: {start_date: "", end_date: "", incident_date: ""}, // 日期。
                amounts: {claim_amount: "", monthly_wage: "", deposit_amount: "", rent_amount: ""}, // 金额。
                claimant: "",           // 催告人。
                respondent: "",         // 对方。
                loading: false,         // 分析中。
                result: null,           // 分析结果。
                error: "",              // 错误信息。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t;
            },
            currentType() {
                // ↓ 当前争议类型定义。
                return this.caseTypes.find((ct) => ct.key === this.type) || null;
            },
            issues() {
                // ↓ 当前类型的议题。
                return this.currentType ? this.currentType.issues : [];
            },
            selectedIssue() {
                // ↓ 当前选中的议题对象。
                return this.issues.find((i) => i.key === this.issue) || null;
            },
            factOptions() {
                // ↓ 没有任何类型时返回空。
                if (!this.currentType) return [];
                // ↓ 当前议题建议的事实集合。
                const suggested = new Set((this.selectedIssue || {}).fact_keys || []);
                // ↓ 组合并标记建议项。
                const list = this.currentType.facts.map((f) => ({...f, suggested: suggested.has(f.key)}));
                // ↓ 建议项排在前面。
                return list.sort((a, b) => (b.suggested ? 1 : 0) - (a.suggested ? 1 : 0));
            },
            evidenceOptions() {
                // ↓ 没有任何类型时返回空。
                if (!this.currentType) return [];
                // ↓ 当前议题建议的证据集合。
                const suggested = new Set((this.selectedIssue || {}).evidence_keys || []);
                // ↓ 组合并标记。
                const list = this.currentType.evidence.map((e) => ({...e, suggested: suggested.has(e.key)}));
                // ↓ 建议项排在前面。
                return list.sort((a, b) => (b.suggested ? 1 : 0) - (a.suggested ? 1 : 0));
            },
            canSubmit() {
                // ↓ 至少要有描述或勾选事实。
                return !!(this.description.trim() || this.facts.length);
            },
            letterText() {
                // ↓ 没结果返回空。
                if (!this.result || !this.result.letter) return "";
                // ↓ 按当前语言取函件。
                return this.result.letter[this.locale] || this.result.letter.en || "";
            },
            deadlines() {
                // ↓ 没结果返回空。
                if (!this.result) return [];
                // ↓ 时间轴里的事件与时效项。
                return this.result.timeline.filter((item) => item.kind !== "step");
            },
            haveCount() {
                // ↓ 统计已持有证据。
                if (!this.result) return 0;
                // ↓ 过滤计数。
                return this.result.evidence_checklist.filter((item) => item.have).length;
            },
        },
        // ↓ 挂载后加载元数据。
        mounted() {
            // ↓ 并行加载案件类型、示例与模型卡片。
            this.loadMeta();
        },
        // ↓ 方法。
        methods: {
            // ↓ 把工具函数暴露给模板。
            pick: pick,
            pct: pct,
            statusBadge: statusBadge,
            statusText: statusText,
            async loadMeta() {
                // ↓ 并行请求三个接口。
                try {
                    // ↓ 案件类型。
                    const types = await window.AIP.api.get("/api/domain/case-types");
                    // ↓ 保存。
                    this.caseTypes = types.items || [];
                    // ↓ 免责声明：按当前语言取，语言切换时在切换类型时刷新。
                    this.disclaimer = pick(types.disclaimer, this.locale);
                    // ↓ 默认选择第一个类型与其第一个议题。
                    if (this.caseTypes.length) {
                        // ↓ 设置类型。
                        this.type = this.caseTypes[0].key;
                        // ↓ 设置议题。
                        this.issue = (this.caseTypes[0].issues[0] || {}).key || "";
                    }
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
                // ↓ 示例。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/samples");
                    // ↓ 保存。
                    this.samples = data.items || [];
                } catch (err) {
                    // ↓ 忽略示例加载失败，不影响主流程。
                }
                // ↓ 模型卡片。
                try {
                    // ↓ 请求。
                    this.model = await window.AIP.api.get("/api/domain/model");
                } catch (err) {
                    // ↓ 忽略模型加载失败。
                }
            },
            chooseType(ct) {
                // ↓ 切换类型。
                this.type = ct.key;
                // ↓ 议题重置为该类型第一个。
                this.issue = (ct.issues[0] || {}).key || "";
                // ↓ 清空事实与证据，避免跨类型脏数据。
                this.facts = [];
                this.evidence = [];
                // ↓ 清空旧结果。
                this.result = null;
                // ↓ 错误清空。
                this.error = "";
            },
            onIssueChange() {
                // ↓ 切换议题时保留已勾选事实，但清空旧结果避免误导。
                this.result = null;
                this.error = "";
            },
            useSuggested() {
                // ↓ 没有议题直接返回。
                if (!this.selectedIssue) return;
                // ↓ 把建议事实并入已选集合。
                const merged = new Set(this.facts);
                // ↓ 逐个加入。
                (this.selectedIssue.fact_keys || []).forEach((key) => merged.add(key));
                // ↓ 回写数组。
                this.facts = Array.from(merged);
                // ↓ 同时把建议证据并入。
                const ev = new Set(this.evidence);
                // ↓ 逐个加入。
                (this.selectedIssue.evidence_keys || []).forEach((key) => ev.add(key));
                // ↓ 回写。
                this.evidence = Array.from(ev);
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("la.suggestedApplied"), "info");
            },
            loadSample(sample) {
                // ↓ 切换类型。
                this.type = sample.dispute_type;
                // ↓ 议题。
                this.issue = sample.issue;
                // ↓ 事实与证据复制，避免修改示例原数组。
                this.facts = [...(sample.facts || [])];
                this.evidence = [...(sample.evidence || [])];
                // ↓ 描述按界面语言选择。
                this.description = (this.locale === "zh" ? sample.description_zh : sample.description_en) || sample.description_zh || "";
                // ↓ 日期与金额。
                this.dates = {start_date: "", end_date: "", incident_date: "", ...(sample.dates || {})};
                this.amounts = {
                    claim_amount: "",
                    monthly_wage: "",
                    deposit_amount: "",
                    rent_amount: "", ...(sample.amounts || {})
                };
                // ↓ 清空旧结果。
                this.result = null;
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("la.sampleLoaded"), "info");
            },
            async analyze() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 校验。
                if (!this.canSubmit) {
                    window.AIP.toast(window.AIP.t("la.needInput"), "error");
                    return;
                }
                // ↓ 进入加载态。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 提交。
                    const data = await window.AIP.api.post("/api/domain/analyze", {
                        dispute_type: this.type,
                        issue: this.issue,
                        facts: this.facts,
                        evidence: this.evidence,
                        description: this.description,
                        dates: this.dates,
                        amounts: this.amounts,
                        claimant: this.claimant,
                        respondent: this.respondent,
                        locale: this.locale,
                    });
                    // ↓ 保存结果。
                    this.result = data.result;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("la.analyzed"), "success");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            copyLetter() {
                // ↓ 复制当前语言函件。
                window.AIP.copy(this.letterText);
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("common.copied"), "success");
            },
            printLetter() {
                // ↓ 没内容直接返回。
                if (!this.letterText) return;
                // ↓ 打开新窗口；由用户点击触发，浏览器通常允许。
                const win = window.open("", "_blank", "width=820,height=900");
                // ↓ 弹窗被拦截时提示。
                if (!win) {
                    window.AIP.toast(window.AIP.t("la.popupBlocked"), "error");
                    return;
                }
                // ↓ 写入最小可打印文档；使用等宽/宋体风格，避免依赖外部资源。
                win.document.write(
                    "<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + escapeHtml(window.AIP.t("la.letter")) + "</title>" +
                    "<style>body{font-family: Georgia, 'Songti SC', serif; line-height:1.9; padding:48px; max-width:760px; margin:0 auto;} pre{white-space:pre-wrap; font-family:inherit; font-size:14px;}</style>" +
                    "</head><body><pre>" + escapeHtml(this.letterText) + "</pre></body></html>"
                );
                // ↓ 关闭文档写入。
                win.document.close();
                // ↓ 延迟打印，等待布局完成。
                setTimeout(function () {
                    win.focus();
                    win.print();
                }, 250);
            },
            reset() {
                // ↓ 清空结果与输入。
                this.result = null;
                this.error = "";
                this.facts = [];
                this.evidence = [];
                this.description = "";
                this.dates = {start_date: "", end_date: "", incident_date: ""};
                this.amounts = {claim_amount: "", monthly_wage: "", deposit_amount: "", rent_amount: ""};
                this.claimant = "";
                this.respondent = "";
                // ↓ 议题回到第一个。
                this.issue = (this.issues[0] || {}).key || "";
            },
        },
        // ↓ 语言切换时刷新免责声明。
        watch: {
            locale() {
                // ↓ 重新取案件类型接口里的免责声明。
                window.AIP.api.get("/api/domain/case-types").then((data) => {
                    // ↓ 更新文本。
                    this.disclaimer = pick(data.disclaimer, this.locale);
                }).catch(function () {
                });
            },
        },
    };

    /* ------------------------------------------------------------------
       二、法条库
       ------------------------------------------------------------------ */
    const StatutesView = {
        // ↓ 组件名。
        name: "LegalStatutes",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('la.statutes') }}</h1>
            <p class="page-sub">{{ t('la.statutesSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 搜索栏。 -->
        <section class="card">
          <div class="card-body">
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('common.search') }}</label>
                <input class="input" v-model="q" :placeholder="t('la.searchPlaceholder')" @keydown.enter="load" />
              </div>
              <div class="field">
                <label class="label">{{ t('la.law') }}</label>
                <select class="select" v-model="law" @change="load">
                  <option value="">{{ t('la.allLaws') }}</option>
                  <option v-for="item in laws" :key="item" :value="item">{{ item }}</option>
                </select>
              </div>
              <div class="field" style="align-self:flex-end;">
                <button class="btn btn-primary" @click="load"><Icon name="search" :size="15" /> {{ t('common.search') }}</button>
              </div>
            </div>
            <div class="hint" v-if="q">{{ t('la.results') }}: {{ items.length }}</div>
          </div>
        </section>

        <div class="split">
          <!-- ↓ 左侧：结果列表。 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('la.results') }}</div>
              <span class="badge">{{ items.length }}</span>
            </div>
            <div class="card-body" style="max-height:640px;overflow-y:auto;">
              <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="items.length === 0" class="empty">
                <div class="empty-icon"><Icon name="book" /></div>
                <div class="empty-title">{{ t('la.noStatutes') }}</div>
                <div class="empty-text">{{ t('la.noStatutesText') }}</div>
              </div>
              <div v-else class="stack" style="gap:6px;">
                <button v-for="s in items" :key="s.id" class="nav-item" style="align-items:flex-start;text-align:left;background:var(--surface-2);color:var(--text);" :style="detail && detail.statute.id === s.id ? 'border-color:var(--accent);' : ''" @click="open(s.id)">
                  <Icon name="book" :size="15" />
                  <span style="flex:1;">
                    <span class="strong small">{{ pick(s.heading, locale) }}</span>
                    <span class="faint small mono" style="display:block;">{{ s.law }} · {{ s.article }}</span>
                    <span class="muted small" style="display:block;">{{ s.snippet }}</span>
                    <span class="badge badge-accent" v-if="s.score" style="margin-top:4px;">{{ pct(s.score) }}</span>
                  </span>
                </button>
              </div>
            </div>
          </section>

          <!-- ↓ 右侧：详情。 -->
          <div class="stack">
            <div v-if="!detail" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon"><Icon name="book" /></div>
                <div class="empty-title">{{ t('la.selectStatute') }}</div>
                <div class="empty-text">{{ t('la.selectStatuteText') }}</div>
              </div>
            </div>
            <template v-else>
              <!-- ↓ 条文正文。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ pick(detail.statute.heading, locale) }}</div>
                  <span class="badge badge-accent">{{ detail.statute.law }} · {{ detail.statute.article }}</span>
                </div>
                <div class="card-body">
                  <p class="small" style="margin:0;">{{ pick(detail.statute.text, locale) }}</p>
                  <div class="row mt-8" style="gap:6px;flex-wrap:wrap;">
                    <span class="badge" v-for="tag in detail.statute.tags" :key="tag">{{ tag }}</span>
                  </div>
                  <div class="divider"></div>
                  <div class="kv"><span class="faint">{{ t('la.conditions') }}</span><span class="small">{{ conditionText }}</span></div>
                  <div class="kv" v-if="detail.statute.remedies.length"><span class="faint">{{ t('la.remedies') }}</span><span class="small">{{ remediesText }}</span></div>
                </div>
              </section>

              <!-- ↓ 证据要求。 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('la.evidenceNeeded') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:4px;">
                    <div class="small" v-for="(e, i) in detail.statute.evidence" :key="i">• {{ pick(e, locale) }}</div>
                  </div>
                </div>
              </section>

              <!-- ↓ 知识图谱。 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('la.graph') }}</div>
                  <span class="badge">{{ detail.graph.nodes.length }}</span>
                </div>
                <div class="card-body">
                  <div ref="graph" class="chart sm"></div>
                </div>
              </section>

              <!-- ↓ 相关法条。 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('la.relatedStatutes') }}</div></div>
                <div class="card-body">
                  <div class="row" style="gap:6px;flex-wrap:wrap;">
                    <button v-for="r in detail.related" :key="r.id" class="chip" @click="open(r.id)">{{ pick(r.citation, locale) }}</button>
                  </div>
                </div>
              </section>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                q: "",            // 搜索词。
                law: "",          // 法律过滤。
                laws: [],         // 可选法律列表。
                items: [],        // 列表。
                loading: false,   // 加载中。
                detail: null,     // 详情。
                chart: null,      // 图表实例。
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
            conditionText() {
                // ↓ 没有详情返回空。
                if (!this.detail) return "";
                // ↓ 条件。
                const p = this.detail.statute.pattern;
                // ↓ 片段。
                const parts = [];
                // ↓ 争议类型。
                if (p.dispute_types.length) parts.push((this.locale === "zh" ? "争议类型：" : "Dispute types: ") + p.dispute_types.join(", "));
                // ↓ 必须事实。
                if (p.facts_all.length) parts.push((this.locale === "zh" ? "必须事实：" : "Required facts: ") + p.facts_all.map((f) => pick(f.label, this.locale)).join("、"));
                // ↓ 任一事实。
                if (p.facts_any.length) parts.push((this.locale === "zh" ? "触发事实（任一）：" : "Any one of: ") + p.facts_any.map((f) => pick(f.label, this.locale)).join("、"));
                // ↓ 连接。
                return parts.join("；") || (this.locale === "zh" ? "无特殊前置条件" : "No special preconditions");
            },
            remediesText() {
                // ↓ 没有详情返回空。
                if (!this.detail) return "";
                // ↓ 拼接救济方式。
                return this.detail.statute.remedies.map((r) => pick(r, this.locale)).join("；");
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 首次加载。
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 释放实例。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            pick: pick,
            pct: pct,
            async load() {
                // ↓ 加载态。
                this.loading = true;
                try {
                    // ↓ 构造查询串。
                    const params = new URLSearchParams();
                    // ↓ 关键词。
                    if (this.q.trim()) params.set("q", this.q.trim());
                    // ↓ 法律。
                    if (this.law) params.set("law", this.law);
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/statutes?" + params.toString());
                    // ↓ 保存。
                    this.items = data.items || [];
                    this.laws = data.laws || [];
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            async open(id) {
                // ↓ 请求详情。
                try {
                    // ↓ 拉取。
                    const data = await window.AIP.api.get("/api/domain/statutes/" + encodeURIComponent(id));
                    // ↓ 保存。
                    this.detail = data;
                    // ↓ 渲染图谱。
                    this.$nextTick(this.renderGraph);
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            renderGraph() {
                // ↓ 没有详情或容器则返回。
                if (!this.detail || !this.$refs.graph) return;
                // ↓ 节点。
                const nodes = this.detail.graph.nodes || [];
                // ↓ 边。
                const edges = this.detail.graph.edges || [];
                // ↓ 中心。
                const focus = this.detail.graph.focus;
                // ↓ 类型颜色。
                const colors = {
                    statute: window.AIP.accent(),
                    concept: "#0f766e",
                    evidence: "#b45309",
                    procedure: "#6d28d9"
                };
                // ↓ 节点数据。
                const data = nodes.map(function (node) {
                    // ↓ 名称。
                    const name = node.label_zh && window.AIP.state.locale === "zh" ? node.label_zh : (node.label_en || node.label_zh || node.id);
                    // ↓ 返回。
                    return {
                        id: node.id,
                        name: name,
                        symbolSize: node.id === focus ? 30 : (node.type === "statute" ? 22 : 16),
                        itemStyle: {color: node.id === focus ? colors.statute : (colors[node.type] || "#94a3b8")},
                    };
                });
                // ↓ 边数据。
                const links = edges.map(function (edge) {
                    // ↓ 返回。
                    return {
                        source: edge.source,
                        target: edge.target,
                        value: edge.relation,
                        lineStyle: {color: "#cbd5e1", width: 1, curveness: 0.08}
                    };
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {
                        formatter: function (params) {
                            return params.dataType === "edge" ? params.data.value : params.name;
                        }
                    },
                    series: [{
                        type: "graph",
                        layout: "force",
                        roam: true,
                        draggable: true,
                        data: data,
                        links: links,
                        label: {show: true, fontSize: 10, color: "#64748b"},
                        force: {repulsion: 200, edgeLength: [60, 120], gravity: 0.08},
                        emphasis: {focus: "adjacency", lineStyle: {width: 2}},
                    }],
                };
                // ↓ 先销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.graph, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、程序指南
       ------------------------------------------------------------------ */
    const ProceduresView = {
        // ↓ 组件名。
        name: "LegalProcedures",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('la.procedures') }}</h1>
            <p class="page-sub">{{ t('la.proceduresSub') }}</p>
          </div>
        </div>

        <!-- ↓ 程序切换。 -->
        <div class="row" style="flex-wrap:wrap;gap:8px;margin-bottom:16px;">
          <button v-for="p in procedures" :key="p.key" class="btn" :class="active === p.key ? 'btn-primary' : 'btn-ghost'" @click="active = p.key">
            <Icon name="clock" :size="15" />
            <span>{{ pick(p.label, locale) }}</span>
          </button>
        </div>

        <!-- ↓ 加载与空状态。 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="!selected" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="clock" /></div>
            <div class="empty-title">{{ t('la.noProcedures') }}</div>
          </div>
        </div>

        <div v-else class="split">
          <!-- ↓ 时效与步骤。 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ pick(selected.label, locale) }}</div>
              <span class="badge badge-warning">{{ selected.limitation.days }} {{ t('la.days') }}</span>
            </div>
            <div class="card-body">
              <div class="row" style="align-items:flex-start;gap:10px;">
                <Icon name="alert" :size="18" />
                <div>
                  <div class="strong small">{{ t('la.limitation') }}</div>
                  <p class="small muted" style="margin:4px 0 0;">{{ pick(selected.limitation.text, locale) }}</p>
                  <div class="mono small faint mt-8" v-if="selected.limitation.statute">{{ citationOf(selected.limitation.statute) }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <!-- ↓ 步骤列表。 -->
              <div class="stack">
                <div v-for="step in selected.steps" :key="step.order" class="row" style="align-items:flex-start;gap:10px;">
                  <span class="badge badge-accent" style="min-width:26px;justify-content:center;">{{ step.order }}</span>
                  <div style="flex:1;">
                    <div class="between" style="gap:8px;flex-wrap:wrap;">
                      <span class="strong small">{{ pick(step.title, locale) }}</span>
                      <span class="badge">+{{ step.offset_days }} {{ t('la.days') }}</span>
                    </div>
                    <div class="small muted mt-8">{{ pick(step.desc, locale) }}</div>
                    <div class="row mt-8" style="gap:6px;flex-wrap:wrap;" v-if="step.article_ids && step.article_ids.length">
                      <span class="badge" v-for="aid in step.article_ids" :key="aid">{{ citationOf(aid) }}</span>
                    </div>
                    <div class="row mt-8" style="gap:6px;flex-wrap:wrap;" v-if="step.documents && step.documents.length">
                      <span class="badge badge-info" v-for="d in step.documents" :key="d">{{ documentLabel(d) }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 说明与升级提示。 -->
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('la.howToUse') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('la.procTip1') }}</li>
                  <li>{{ t('la.procTip2') }}</li>
                  <li>{{ t('la.procTip3') }}</li>
                  <li>{{ t('la.procTip4') }}</li>
                </ol>
              </div>
            </section>
            <section class="card" style="border-color:var(--danger);">
              <div class="card-head"><div class="card-title">{{ t('la.escalation') }}</div></div>
              <div class="card-body">
                <p class="small muted" style="margin:0;">{{ pick(escalation, locale) }}</p>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                procedures: [],   // 程序列表。
                escalation: {},   // 升级提示。
                active: "",       // 当前程序 key。
                loading: false,   // 加载中。
                citations: {},    // 法条 id → 引用文本。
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
            selected() {
                // ↓ 当前程序。
                return this.procedures.find((p) => p.key === this.active) || null;
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载程序。
            this.load();
        },
        // ↓ 方法。
        methods: {
            pick: pick,
            async load() {
                // ↓ 加载态。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/procedures");
                    // ↓ 保存。
                    this.procedures = data.procedures || [];
                    this.escalation = data.escalation || {};
                    // ↓ 默认选中第一个。
                    this.active = this.active || (this.procedures[0] || {}).key || "";
                    // ↓ 预取法条引用：逐个程序里的条文 id。
                    await this.loadCitations();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            async loadCitations() {
                // ↓ 收集所有条文 id。
                const ids = new Set();
                // ↓ 遍历程序。
                this.procedures.forEach((p) => {
                    // ↓ 时效条文。
                    if (p.limitation && p.limitation.statute) ids.add(p.limitation.statute);
                    // ↓ 步骤条文。
                    (p.steps || []).forEach((s) => (s.article_ids || []).forEach((id) => ids.add(id)));
                });
                // ↓ 逐个请求详情；数据量很小，串行即可，避免并发过多。
                for (const id of ids) {
                    try {
                        // ↓ 请求。
                        const data = await window.AIP.api.get("/api/domain/statutes/" + encodeURIComponent(id));
                        // ↓ 记录引用。
                        this.citations[id] = pick(data.statute.citation, this.locale);
                    } catch (err) {
                        // ↓ 失败时退回 id。
                        this.citations[id] = id;
                    }
                }
            },
            citationOf(id) {
                // ↓ 返回引用文本。
                return this.citations[id] || id;
            },
            documentLabel(key) {
                // ↓ 证据 key 到名称的映射，避免额外请求。
                const map = {
                    notice_letter: {en: "Demand letter", zh: "催告函"},
                    chat_records: {en: "Chat records", zh: "聊天记录"},
                    contract: {en: "Contract", zh: "合同"},
                    payslip: {en: "Payslips", zh: "工资条"},
                    attendance: {en: "Attendance records", zh: "考勤记录"},
                    work_chat: {en: "Work chats", zh: "工作聊天"},
                    arbitration_award: {en: "Arbitration documents", zh: "仲裁文书"},
                    lease_contract: {en: "Lease contract", zh: "租赁合同"},
                    payment_record: {en: "Payment records", zh: "付款记录"},
                    photos: {en: "Photos", zh: "照片"},
                    repair_invoice: {en: "Repair invoices", zh: "维修发票"},
                    handover_list: {en: "Handover list", zh: "交接清单"},
                };
                // ↓ 取名称。
                const label = map[key];
                // ↓ 没有则返回原 key。
                return label ? pick(label, this.locale) : key;
            },
        },
        // ↓ 语言切换时重新取引用文本。
        watch: {
            locale() {
                // ↓ 清空缓存并重新加载。
                this.citations = {};
                this.loadCitations();
            },
        },
    };

    /* ------------------------------------------------------------------
       四、历史与统计
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "LegalHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('la.history') }}</h1>
            <p class="page-sub">{{ t('la.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 统计卡片。 -->
        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('la.total') }}</div>
            <div class="stat-value">{{ stats.total }}</div>
            <div class="stat-foot">{{ t('la.consultations') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('la.avgConfidence') }}</div>
            <div class="stat-value">{{ pct(stats.avg_confidence) }}</div>
            <div class="stat-foot">{{ t('la.allTime') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('la.topIssue') }}</div>
            <div class="stat-value" style="font-size:18px;">{{ stats.by_issue.length ? pick(stats.by_issue[0].label, locale) : '—' }}</div>
            <div class="stat-foot">{{ stats.by_issue.length ? stats.by_issue[0].count : 0 }} {{ t('la.times') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('la.modelAccuracy') }}</div>
            <div class="stat-value">{{ pct(stats.model.rule_accuracy) }}</div>
            <div class="stat-foot">{{ stats.model.rule_samples }} {{ t('la.samplesShort') }} · {{ stats.model.documents }} {{ t('la.statutesShort') }}</div>
          </div>
        </div>

        <!-- ↓ 历史列表。 -->
        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('la.noHistory') }}</div>
              <div class="empty-text">{{ t('la.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('la.dispute') }}</th>
                    <th>{{ t('la.issueLabel') }}</th>
                    <th>{{ t('la.topStatute') }}</th>
                    <th>{{ t('la.confidence') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td><span class="badge badge-accent">{{ pick(item.dispute_label, locale) }}</span></td>
                    <td class="small">{{ pick(item.issue_label, locale) }}</td>
                    <td class="small mono">{{ pick(item.top_citation, locale) }}</td>
                    <td class="mono">{{ pct(item.confidence) }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('la.view') }}</button>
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
              <div class="modal-title">{{ pick(detail.item.dispute_label, locale) }} · {{ pick(detail.item.issue_label, locale) }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="!detail.result || !detail.result.matches" class="muted small">{{ t('la.detailMissing') }}</div>
              <template v-else>
                <!-- ↓ 结果摘要。 -->
                <div class="row between" style="flex-wrap:wrap;gap:8px;">
                  <div class="row" style="gap:6px;flex-wrap:wrap;">
                    <span class="badge badge-accent">{{ detail.result.case.issue_label[locale] || detail.result.case.issue_label.en }}</span>
                    <span class="badge badge-success">{{ detail.result.applicable_count }} {{ t('la.applicableCount') }}</span>
                  </div>
                  <span class="mono small faint">{{ t('la.confidence') }} {{ pct(detail.result.confidence) }}</span>
                </div>
                <!-- ↓ 命中法条。 -->
                <div class="label mt-16">{{ t('la.matches') }}</div>
                <div class="stack" style="gap:4px;">
                  <div class="row small" style="align-items:flex-start;gap:8px;" v-for="m in detail.result.matches.slice(0, 6)" :key="m.id">
                    <span class="badge" :class="m.applicable ? 'badge-success' : 'badge-warning'">{{ pct(m.score) }}</span>
                    <span class="muted">{{ pick(m.citation, locale) }} · {{ pick(m.heading, locale) }}</span>
                  </div>
                </div>
                <!-- ↓ 行动方案。 -->
                <div class="label mt-16">{{ t('la.actionPlan') }}</div>
                <div class="stack" style="gap:4px;max-height:180px;overflow:auto;">
                  <div class="small" v-for="step in detail.result.action_plan.slice(0, 8)" :key="step.procedure + step.order">
                    <span class="badge" :class="statusBadge(step.status)">{{ step.date }}</span>
                    <span class="muted">{{ pick(step.title, locale) }}</span>
                  </div>
                </div>
                <!-- ↓ 催告函。 -->
                <div class="label mt-16">{{ t('la.letter') }}</div>
                <pre class="code" style="white-space:pre-wrap;max-height:260px;overflow:auto;">{{ detail.result.letter[locale] || detail.result.letter.en }}</pre>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
              <button class="btn btn-primary" @click="copyDetail"><Icon name="copy" :size="14" /> {{ t('common.copy') }} {{ t('la.letter') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                items: [],      // 历史列表。
                stats: null,    // 统计数据。
                detail: null,   // 详情。
                loading: false, // 加载中。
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
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载列表与统计。
            this.load();
        },
        // ↓ 方法。
        methods: {
            pick: pick,
            pct: pct,
            statusBadge: statusBadge,
            fmtDate() {
                // ↓ 复用平台的日期格式化。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            async load() {
                // ↓ 加载态。
                this.loading = true;
                // ↓ 并行请求列表与统计。
                try {
                    // ↓ 列表。
                    const list = await window.AIP.api.get("/api/domain/history");
                    // ↓ 保存。
                    this.items = list.items || [];
                    // ↓ 统计。
                    this.stats = await window.AIP.api.get("/api/domain/stats");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            async open(item) {
                // ↓ 拉取详情。
                try {
                    // ↓ 请求。
                    this.detail = await window.AIP.api.get("/api/domain/history/" + item.id);
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            close() {
                // ↓ 关闭弹窗。
                this.detail = null;
            },
            copyDetail() {
                // ↓ 没有函件则返回。
                if (!this.detail || !this.detail.result || !this.detail.result.letter) return;
                // ↓ 取当前语言。
                const text = this.detail.result.letter[this.locale] || this.detail.result.letter.en;
                // ↓ 复制。
                window.AIP.copy(text);
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("common.copied"), "success");
            },
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("la.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + item.id);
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
        // ↓ 登录后默认进入咨询工作台。
        home: "consult",
        // ↓ 四个视图。
        views: [
            {
                key: "consult",
                icon: "shield",
                label: {en: "Consult", zh: "咨询工作台"},
                roles: ["user", "admin"],
                component: ConsultView
            },
            {
                key: "statutes",
                icon: "book",
                label: {en: "Statute library", zh: "法条库"},
                roles: ["user", "admin"],
                component: StatutesView
            },
            {
                key: "procedures",
                icon: "clock",
                label: {en: "Procedure guide", zh: "程序指南"},
                roles: ["user", "admin"],
                component: ProceduresView
            },
            {
                key: "history",
                icon: "file",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
        ],
        // ↓ 中英文文案，键名统一以 la. 开头，避免与平台冲突。
        i18n: {
            en: {
                "la.title": "Legal aid assistant",
                "la.subtitle": "Describe a labor or rental dispute. The assistant retrieves statutes, tests applicability, and lays out the steps, evidence, and a draft demand letter.",
                "la.guided": "Guided case intake",
                "la.disputeType": "1. Dispute type",
                "la.issue": "2. What is the main issue?",
                "la.facts": "3. Which facts apply?",
                "la.factsHint": "Tick what is true. Your free-text description is also scanned for these facts.",
                "la.suggested": "suggested",
                "la.recommended": "recommended",
                "la.useSuggested": "Use suggested facts",
                "la.description": "4. Tell us what happened",
                "la.descPlaceholder": "Dates, amounts, what the other side did, and what you want…",
                "la.descHint": "Plain language is fine. Do not include ID numbers or bank passwords.",
                "la.evidence": "5. Evidence you already have",
                "la.evidenceHint": "This only marks your checklist; no file is uploaded.",
                "la.startDate": "Start date",
                "la.endDate": "End date",
                "la.incidentDate": "Incident date",
                "la.amounts": "Amounts",
                "la.claimAmount": "Claim amount (CNY)",
                "la.monthlyWage": "Monthly wage",
                "la.depositAmount": "Deposit",
                "la.rentAmount": "Monthly rent",
                "la.claimant": "Your name (for the letter)",
                "la.respondent": "Other party (for the letter)",
                "la.claimantPlaceholder": "e.g. Zhang San",
                "la.respondentPlaceholder": "e.g. XX Restaurant Co., Ltd.",
                "la.privacy": "Everything stays on this machine.",
                "la.analyze": "Analyze the case",
                "la.analyzing": "Analyzing…",
                "la.analyzingHint": "Retrieving statutes, running the predicate rules, and drafting the plan.",
                "la.reset": "Reset",
                "la.offline": "Offline",
                "la.samples": "Demo cases",
                "la.oneClick": "One click",
                "la.sampleLoaded": "Sample loaded. Press Analyze when ready.",
                "la.suggestedApplied": "Suggested facts and evidence were added.",
                "la.needInput": "Please describe the case or tick at least one fact.",
                "la.emptyTitle": "Start with the facts",
                "la.emptyText": "Choose a dispute type, tick the facts that apply, and add a short description. The assistant will cite the exact articles.",
                "la.error": "Analysis error",
                "la.result": "Assessment",
                "la.confidence": "Confidence",
                "la.applicableCount": "applicable",
                "la.treePrediction": "Tree prediction",
                "la.summary": "Case summary",
                "la.matches": "Matched statutes",
                "la.applicableYes": "Applicable",
                "la.applicableNo": "Related",
                "la.whyApplicable": "Why it applies",
                "la.derivation": "Logical derivation: ",
                "la.related": "Related provisions",
                "la.actionPlan": "Step-by-step action plan",
                "la.steps": "steps",
                "la.timeline": "Key dates and deadlines",
                "la.checklist": "Evidence checklist",
                "la.have": "Have",
                "la.missing": "Missing",
                "la.letter": "Demand letter draft",
                "la.letterHint": "Review every fact and figure before sending. Replace the contact placeholder.",
                "la.print": "Print",
                "la.popupBlocked": "The print window was blocked. Allow pop-ups for this page.",
                "la.notes": "Practical notes",
                "la.disclaimerTitle": "Educational use only — not legal advice",
                "la.privacyNote": "This is an educational demo, not a lawyer.",
                "la.statusPast": "Date passed",
                "la.statusToday": "Today",
                "la.statusUrgent": "Urgent",
                "la.statusOverdue": "Overdue",
                "la.statusUpcoming": "Upcoming",
                "la.statusDone": "Done",
                "la.statutes": "Statute library",
                "la.statutesSub": "Search 48 articles from the Labor Contract Law, Labor Law, Labor Dispute Mediation and Arbitration Law, and the Civil Code lease chapter.",
                "la.searchPlaceholder": "Try: double wages, deposit, repair, limitation…",
                "la.law": "Law",
                "la.allLaws": "All laws",
                "la.results": "Results",
                "la.noStatutes": "No matching articles",
                "la.noStatutesText": "Try a shorter keyword or remove the law filter.",
                "la.selectStatute": "Select an article",
                "la.selectStatuteText": "Pick an article on the left to read the text, conditions, evidence, and related provisions.",
                "la.conditions": "Applicability pattern",
                "la.remedies": "Remedies",
                "la.evidenceNeeded": "Evidence to prepare",
                "la.graph": "Knowledge graph",
                "la.relatedStatutes": "Related articles",
                "la.procedures": "Procedure guide",
                "la.proceduresSub": "Timelines for labor arbitration, labor litigation, rental negotiation, and civil litigation.",
                "la.noProcedures": "No procedures available",
                "la.limitation": "Limitation period",
                "la.days": "days",
                "la.howToUse": "How to use this guide",
                "la.procTip1": "Start with a written demand and keep proof of delivery.",
                "la.procTip2": "Assemble the evidence listed in each step before the deadline.",
                "la.procTip3": "Labor arbitration is generally required before litigation.",
                "la.procTip4": "If a deadline is close or safety is at risk, seek human help immediately.",
                "la.escalation": "When to seek human help",
                "la.history": "Consultation history",
                "la.historySub": "Every analysis is stored locally. Review, reprint the letter, or delete a record.",
                "la.total": "Total consultations",
                "la.consultations": "records",
                "la.avgConfidence": "Average confidence",
                "la.allTime": "all time",
                "la.topIssue": "Most frequent issue",
                "la.times": "times",
                "la.modelAccuracy": "Rule model accuracy",
                "la.samplesShort": "samples",
                "la.statutesShort": "articles",
                "la.dispute": "Dispute",
                "la.issueLabel": "Issue",
                "la.topStatute": "Top statute",
                "la.view": "View",
                "la.noHistory": "No consultations yet",
                "la.noHistoryText": "Run your first analysis in the Consult view.",
                "la.deleteConfirm": "Delete this consultation? The record cannot be recovered.",
                "la.detailMissing": "The stored detail is unavailable for this older record.",
            },
            zh: {
                "la.title": "法律援助与咨询助手",
                "la.subtitle": "描述劳动或租赁争议，助手检索法条、判断适用性，并给出维权步骤、证据清单与催告函草稿。",
                "la.guided": "引导式案情录入",
                "la.disputeType": "1. 争议类型",
                "la.issue": "2. 主要争议是什么？",
                "la.facts": "3. 勾选符合的事实",
                "la.factsHint": "只勾选真实发生的事实；自由描述中出现的关键词也会被自动识别。",
                "la.suggested": "建议",
                "la.recommended": "推荐",
                "la.useSuggested": "使用建议事实",
                "la.description": "4. 描述事情经过",
                "la.descPlaceholder": "时间、金额、对方做了什么、你希望怎样解决……",
                "la.descHint": "用日常语言即可。请勿填写身份证号、银行卡密码等敏感信息。",
                "la.evidence": "5. 你已经有的证据",
                "la.evidenceHint": "这里只做清单标记，不会上传文件。",
                "la.startDate": "开始日期",
                "la.endDate": "结束日期",
                "la.incidentDate": "事件日期",
                "la.amounts": "金额",
                "la.claimAmount": "主张金额（元）",
                "la.monthlyWage": "月工资",
                "la.depositAmount": "押金",
                "la.rentAmount": "月租金",
                "la.claimant": "你的姓名（用于函件）",
                "la.respondent": "对方名称（用于函件）",
                "la.claimantPlaceholder": "例如：张三",
                "la.respondentPlaceholder": "例如：某某餐饮有限公司",
                "la.privacy": "所有内容只保存在本机。",
                "la.analyze": "开始分析",
                "la.analyzing": "正在分析…",
                "la.analyzingHint": "正在检索法条、执行谓词规则并起草方案。",
                "la.reset": "重置",
                "la.offline": "离线",
                "la.samples": "示例案情",
                "la.oneClick": "一键载入",
                "la.sampleLoaded": "示例已载入，确认后点击分析。",
                "la.suggestedApplied": "已加入建议事实与证据。",
                "la.needInput": "请描述案情或至少勾选一项事实。",
                "la.emptyTitle": "从事实开始",
                "la.emptyText": "选择争议类型、勾选事实并写一段描述，助手会给出精确的条文引用。",
                "la.error": "分析出错",
                "la.result": "评估结果",
                "la.confidence": "置信度",
                "la.applicableCount": "条适用",
                "la.treePrediction": "决策树预测",
                "la.summary": "案情摘要",
                "la.matches": "匹配法条",
                "la.applicableYes": "适用",
                "la.applicableNo": "相关",
                "la.whyApplicable": "为什么适用",
                "la.derivation": "逻辑推导：",
                "la.related": "相关条文",
                "la.actionPlan": "逐步行动方案",
                "la.steps": "步",
                "la.timeline": "关键日期与期限",
                "la.checklist": "证据清单",
                "la.have": "已有",
                "la.missing": "缺少",
                "la.letter": "催告函草稿",
                "la.letterHint": "发送前逐项核对事实与金额，并把联系方式占位符替换成真实信息。",
                "la.print": "打印",
                "la.popupBlocked": "打印窗口被浏览器拦截，请允许本站弹出窗口。",
                "la.notes": "实务要点",
                "la.disclaimerTitle": "仅用于教学，不构成法律意见",
                "la.privacyNote": "这是教学演示，不是律师。",
                "la.statusPast": "日期已过",
                "la.statusToday": "今天",
                "la.statusUrgent": "紧急",
                "la.statusOverdue": "已逾期",
                "la.statusUpcoming": "待办",
                "la.statusDone": "已完成",
                "la.statutes": "法条库",
                "la.statutesSub": "检索劳动合同法、劳动法、劳动争议调解仲裁法与民法典租赁合同章的 48 条条文。",
                "la.searchPlaceholder": "试试：二倍工资、押金、维修、时效……",
                "la.law": "法律",
                "la.allLaws": "全部法律",
                "la.results": "检索结果",
                "la.noStatutes": "没有匹配条文",
                "la.noStatutesText": "换一个更短的关键词，或取消法律筛选。",
                "la.selectStatute": "选择一条法条",
                "la.selectStatuteText": "点击左侧条文，查看正文、适用条件、证据要求与相关条文。",
                "la.conditions": "适用条件",
                "la.remedies": "救济方式",
                "la.evidenceNeeded": "需要准备的证据",
                "la.graph": "知识图谱",
                "la.relatedStatutes": "相关法条",
                "la.procedures": "程序指南",
                "la.proceduresSub": "劳动仲裁、劳动诉讼、租赁协商与民事诉讼的步骤和期限。",
                "la.noProcedures": "暂无程序数据",
                "la.limitation": "时效期间",
                "la.days": "天",
                "la.howToUse": "使用说明",
                "la.procTip1": "先发书面催告，并保留送达凭证。",
                "la.procTip2": "在期限前按步骤准备对应证据。",
                "la.procTip3": "劳动争议一般必须先仲裁，再诉讼。",
                "la.procTip4": "期限临近或人身安全受威胁时，立即寻求人工帮助。",
                "la.escalation": "何时应转人工",
                "la.history": "咨询历史",
                "la.historySub": "每次分析都会保存在本地，可查看、复制催告函或删除记录。",
                "la.total": "总咨询数",
                "la.consultations": "条记录",
                "la.avgConfidence": "平均置信度",
                "la.allTime": "全部时间",
                "la.topIssue": "最常见议题",
                "la.times": "次",
                "la.modelAccuracy": "规则模型准确率",
                "la.samplesShort": "样本",
                "la.statutesShort": "法条",
                "la.dispute": "争议类型",
                "la.issueLabel": "议题",
                "la.topStatute": "最高分法条",
                "la.view": "查看",
                "la.noHistory": "还没有咨询记录",
                "la.noHistoryText": "先去咨询工作台完成第一次分析。",
                "la.deleteConfirm": "确定删除这条咨询记录？删除后无法恢复。",
                "la.detailMissing": "这条较早的记录没有保存完整详情。",
            },
        },
    };
})();
