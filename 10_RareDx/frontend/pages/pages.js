/* ==========================================================================
   pages.js —— RareDx 罕见病辅助鉴别诊断的四个业务页面

   页面列表：
   1. Diagnosis console：症状选择、患者信息、排序假设、证据、相似病例；
   2. Disease library：疾病检索与详情；
   3. Phenotype map：EM/GMM 聚类散点图与簇画像；
   4. History：历史会话列表、详情、删除与笔记导出。

   平台能力全部通过 window.AIP 访问；文件加载阶段只注册组件，不调用平台对象，
   因为 shell.js 在 pages.js 之后执行。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    /* ------------------------------------------------------------------
       一、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 按当前语言取症状名。
    function symptomName(symptom, locale) {
        // ↓ 中文优先中文名，英文优先英文名，缺失时回退 id。
        return locale === "zh" ? (symptom.name_zh || symptom.name_en || symptom.id) : (symptom.name_en || symptom.name_zh || symptom.id);
    }

    // ↓ 按当前语言取疾病名。
    function diseaseName(disease, locale) {
        // ↓ 与症状相同的回退策略。
        return locale === "zh" ? (disease.name_zh || disease.name_en || disease.id) : (disease.name_en || disease.name_zh || disease.id);
    }

    // ↓ 证据强度标签对应的徽标样式。
    function bandBadge(band) {
        // ↓ 较强证据用成功色。
        if (band === "stronger") return "badge-success";
        // ↓ 中等证据用警告色。
        if (band === "moderate") return "badge-warning";
        // ↓ 弱证据用危险色，提醒医生不要过度解读。
        return "badge-danger";
    }

    // ↓ 把 0-1 概率格式化为一位小数百分比。
    function percent(value) {
        // ↓ 先转数字，再四舍五入到 0.1。
        return (Math.round(Number(value || 0) * 1000) / 10).toFixed(1);
    }

    // ↓ 安全读取嵌套字段：避免模板里出现过长的可选链。
    function pick(object, path, fallback) {
        // ↓ 当前值。
        let value = object;
        // ↓ 逐段下钻。
        for (let i = 0; i < path.length; i += 1) {
            // ↓ 中途为空则返回兜底值。
            if (value === null || value === undefined) return fallback;
            // ↓ 取下一层。
            value = value[path[i]];
        }
        // ↓ 最终为空时兜底。
        return value === null || value === undefined ? fallback : value;
    }

    /* ------------------------------------------------------------------
       二、诊断控制台
       ------------------------------------------------------------------ */
    const DiagnosisConsole = {
        // ↓ 组件名，便于 Vue 调试。
        name: "RareDxDiagnosis",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rd.title') }}</h1>
            <p class="page-sub">{{ t('rd.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-warning">{{ t('rd.decisionOnly') }}</span>
            <button v-if="analysis" class="btn btn-ghost" @click="exportNote">
              <Icon name="download" :size="15" /> {{ t('rd.exportNote') }}
            </button>
            <button class="btn btn-ghost" @click="reset">
              <Icon name="refresh" :size="15" /> {{ t('rd.reset') }}
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：患者信息与症状选择 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('rd.patient') }}</div>
                <span class="badge badge-accent">{{ t('rd.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('rd.age') }}</label>
                    <input class="input" type="number" min="0" max="120" v-model.number="age" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('rd.sex') }}</label>
                    <select class="select" v-model="sex">
                      <option value="F">{{ t('rd.sexF') }}</option>
                      <option value="M">{{ t('rd.sexM') }}</option>
                      <option value="O">{{ t('rd.sexO') }}</option>
                    </select>
                  </div>
                </div>
                <div class="field">
                  <label class="label">{{ t('rd.freeText') }}</label>
                  <textarea class="textarea" rows="3" v-model="freeText" :placeholder="t('rd.freeTextPlaceholder')"></textarea>
                  <div class="hint">{{ t('rd.freeTextHint') }}</div>
                </div>
                <div class="row between">
                  <span class="hint">{{ t('rd.samples') }}</span>
                  <div class="row" style="flex-wrap:wrap;">
                    <button v-for="sample in samples" :key="sample.case_id" class="chip" @click="loadSample(sample)">
                      {{ locale === 'zh' ? sample.label_zh : sample.label_en }}
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('rd.symptoms') }}</div>
                <span class="badge" v-if="!catalogLoading">{{ selectedSymptoms.length }} / {{ catalog.length }}</span>
                <span class="badge badge-accent" v-if="catalogLoading">{{ t('common.loading') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('rd.searchSymptoms') }}</label>
                    <input class="input" v-model="search" :placeholder="t('rd.searchHint')" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('rd.category') }}</label>
                    <select class="select" v-model="category">
                      <option value="all">{{ t('rd.allCategories') }}</option>
                      <option v-for="cat in categories" :key="cat.key" :value="cat.key">{{ locale === 'zh' ? cat.name_zh : cat.name_en }} ({{ cat.count }})</option>
                    </select>
                  </div>
                </div>
                <div v-if="catalogError" class="empty" style="padding:20px;">
                  <div class="empty-title">{{ t('rd.loadError') }}</div>
                  <button class="btn btn-sm btn-primary" @click="loadCatalog">{{ t('common.refresh') }}</button>
                </div>
                <div v-else class="stack" style="max-height:260px;overflow-y:auto;gap:4px;margin-top:8px;">
                  <button v-for="symptom in filteredSymptoms" :key="symptom.id" class="nav-item" :style="symptomRowStyle(symptom)" @click="toggleSymptom(symptom)">
                    <Icon :name="isSelected(symptom.id) ? 'check' : 'plus'" :size="14" />
                    <span style="text-align:left;">{{ symptomName(symptom) }}</span>
                    <span class="faint small" style="margin-left:auto;">{{ locale === 'zh' ? symptom.category_zh : symptom.category_en }}</span>
                  </button>
                  <div v-if="filteredSymptoms.length === 0" class="muted small" style="padding:12px;">{{ t('rd.noMatch') }}</div>
                </div>
                <div class="divider"></div>
                <div class="label">{{ t('rd.selected') }}</div>
                <div class="row" style="flex-wrap:wrap;gap:6px;">
                  <button v-for="symptom in selectedSymptoms" :key="symptom.id" class="chip" style="border-color:var(--accent);color:var(--accent);" @click="removeSymptom(symptom.id)">
                    {{ symptomName(symptom) }} <Icon name="x" :size="11" />
                  </button>
                  <span v-if="selectedSymptoms.length === 0" class="muted small">{{ t('rd.noSymptoms') }}</span>
                </div>
                <div class="row between" style="margin-top:14px;">
                  <span class="hint">{{ t('rd.inferHint') }}</span>
                  <button class="btn btn-primary" :disabled="analyzing || (!selectedIds.length && !freeText.trim())" @click="analyze">
                    <span v-if="analyzing" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ analyzing ? t('rd.analyzing') : t('rd.analyze') }}</span>
                  </button>
                </div>
                <div class="hint" v-if="!selectedIds.length && !freeText.trim()">{{ t('rd.noSelection') }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('rd.modelCard') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('rd.kbSymptoms') }}</span><span class="mono">{{ kb.symptoms || catalog.length }}</span></div>
                <div class="kv"><span class="faint">{{ t('rd.kbDiseases') }}</span><span class="mono">{{ kb.diseases || 30 }}</span></div>
                <div class="kv"><span class="faint">{{ t('rd.kbCases') }}</span><span class="mono">{{ kb.cases || 20 }}</span></div>
                <div class="kv"><span class="faint">{{ t('rd.kbRules') }}</span><span class="mono">{{ kb.rules || 42 }}</span></div>
                <p class="hint" style="margin:10px 0 0;">{{ t('rd.disclaimerShort') }}</p>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：分析结果 -->
          <div class="stack">
            <div v-if="!analysis" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="activity" :size="26" /></div>
                <div class="empty-title">{{ t('rd.emptyTitle') }}</div>
                <div class="empty-text">{{ t('rd.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap;justify-content:center;">
                  <span class="badge">Bayesian network</span>
                  <span class="badge">EM / GMM</span>
                  <span class="badge">LSA cases</span>
                  <span class="badge">Predicate rules</span>
                </div>
              </div>
            </div>

            <template v-else>
              <!-- ↓ 最高假设卡 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('rd.topHypothesis') }}</div>
                  <span class="badge" :class="bandBadge(analysis.uncertainty.band)">{{ t('rd.band_' + analysis.uncertainty.band) }}</span>
                </div>
                <div class="card-body">
                  <div class="row" style="align-items:flex-start;gap:20px;flex-wrap:wrap;">
                    <div ref="donut" class="chart sm" style="width:180px;height:180px;min-height:180px;"></div>
                    <div style="flex:1;min-width:220px;">
                      <div class="stat-label">{{ t('rd.activeHypothesis') }}</div>
                      <div style="font-size:20px;font-weight:600;margin:2px 0 6px;">{{ diseaseLabel(activeHypothesis) }}</div>
                      <div class="row" style="gap:6px;flex-wrap:wrap;">
                        <span class="badge badge-accent">{{ activeHypothesis.gene }}</span>
                        <span class="badge">{{ activeHypothesis.inheritance }}</span>
                        <span class="badge">{{ activeHypothesis.prevalence }}</span>
                      </div>
                      <div class="row mt-16" style="gap:20px;flex-wrap:wrap;">
                        <div>
                          <div class="stat-label">{{ t('rd.posterior') }}</div>
                          <div class="mono strong">{{ percent(activeHypothesis.probability) }}%</div>
                        </div>
                        <div>
                          <div class="stat-label">{{ t('rd.bayesPosterior') }}</div>
                          <div class="mono">{{ percent(activeHypothesis.bayes_posterior) }}%</div>
                        </div>
                        <div>
                          <div class="stat-label">{{ t('rd.ranker') }}</div>
                          <div class="mono">{{ activeHypothesis.ranker_probability === null ? '—' : percent(activeHypothesis.ranker_probability) + '%' }}</div>
                        </div>
                        <div>
                          <div class="stat-label">{{ t('rd.prior') }}</div>
                          <div class="mono">{{ percent(activeHypothesis.prior) }}%</div>
                        </div>
                      </div>
                      <div class="bar mt-16" style="height:7px;">
                        <div class="bar-fill" :style="{ width: activeHypothesis.probability_percent + '%', background: 'var(--accent)' }"></div>
                      </div>
                      <p class="small muted" style="margin:10px 0 0;">{{ locale === 'zh' ? activeHypothesis.notes_zh : activeHypothesis.notes_en }}</p>
                    </div>
                  </div>
                  <div class="divider"></div>
                  <div class="row" style="gap:24px;flex-wrap:wrap;">
                    <div>
                      <div class="stat-label">{{ t('rd.entropy') }}</div>
                      <div class="mono">{{ analysis.uncertainty.entropy }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('rd.margin') }}</div>
                      <div class="mono">{{ analysis.uncertainty.margin }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('rd.rulesFired') }}</div>
                      <div class="mono">{{ analysis.rule_summary.fired }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('rd.inferredFromText') }}</div>
                      <div class="mono">{{ analysis.inferred_symptoms.length }}</div>
                    </div>
                  </div>
                  <p class="hint mt-8" style="margin-bottom:0;">{{ locale === 'zh' ? analysis.uncertainty.explanation_zh : analysis.uncertainty.explanation_en }}</p>
                </div>
              </section>

              <!-- ↓ 排序假设列表 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('rd.hypotheses') }}</div>
                  <span class="badge">{{ analysis.hypotheses.length }} {{ t('rd.candidates') }}</span>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:8px;">
                    <button v-for="hypothesis in analysis.hypotheses" :key="hypothesis.id" class="card" :style="hypothesisRowStyle(hypothesis)" @click="selectHypothesis(hypothesis)">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="row between" style="gap:10px;">
                          <div class="row" style="gap:8px;min-width:0;">
                            <span class="badge" :class="hypothesis.id === activeId ? 'badge-accent' : ''">{{ hypothesis.rank }}</span>
                            <span class="strong" style="text-align:left;">{{ diseaseLabel(hypothesis) }}</span>
                          </div>
                          <span class="mono">{{ percent(hypothesis.probability) }}%</span>
                        </div>
                        <div class="bar mt-8" style="height:5px;">
                          <div class="bar-fill" :style="{ width: hypothesis.probability_percent + '%', background: hypothesis.id === activeId ? 'var(--accent)' : '#cbd5e1' }"></div>
                        </div>
                        <div class="row between mt-8">
                          <span class="faint small">{{ hypothesis.gene }} · {{ hypothesis.inheritance }}</span>
                          <span class="faint small">{{ hypothesis.support.length }} {{ t('rd.for') }} / {{ hypothesis.oppose.length }} {{ t('rd.against') }}</span>
                        </div>
                      </div>
                    </button>
                  </div>
                </div>
              </section>

              <!-- ↓ 证据两栏 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('rd.evidence') }} · {{ diseaseLabel(activeHypothesis) }}</div>
                  <span class="badge badge-accent">{{ t('rd.ruleLayer') }}</span>
                </div>
                <div class="card-body">
                  <div class="grid grid-2">
                    <div>
                      <div class="label" style="color:var(--success);">{{ t('rd.support') }}</div>
                      <div v-if="activeHypothesis.support.length === 0" class="muted small">{{ t('rd.noSupport') }}</div>
                      <div v-else class="stack" style="gap:6px;">
                        <div v-for="(item, index) in activeHypothesis.support" :key="'s' + index" class="card" style="box-shadow:none;background:var(--surface-2);">
                          <div class="card-body" style="padding:8px 10px;">
                            <div class="row" style="gap:6px;flex-wrap:wrap;">
                              <span class="badge badge-success">{{ item.type === 'rule' ? t('rd.rule') : (locale === 'zh' ? item.frequency_zh : item.frequency_en) }}</span>
                              <span v-if="item.type === 'symptom'" class="faint small mono">P={{ item.p }} · LR={{ item.likelihood_ratio }}</span>
                            </div>
                            <div class="small" style="margin-top:4px;">{{ locale === 'zh' ? item.text_zh : item.text_en }}</div>
                          </div>
                        </div>
                      </div>
                    </div>
                    <div>
                      <div class="label" style="color:var(--danger);">{{ t('rd.against') }}</div>
                      <div v-if="activeHypothesis.oppose.length === 0" class="muted small">{{ t('rd.noOppose') }}</div>
                      <div v-else class="stack" style="gap:6px;">
                        <div v-for="(item, index) in activeHypothesis.oppose" :key="'o' + index" class="card" style="box-shadow:none;background:var(--surface-2);">
                          <div class="card-body" style="padding:8px 10px;">
                            <div class="row" style="gap:6px;flex-wrap:wrap;">
                              <span class="badge badge-danger">{{ item.type === 'rule' ? t('rd.rule') : t('rd.missing') }}</span>
                              <span v-if="item.type === 'missing'" class="faint small mono">P={{ item.p }}</span>
                            </div>
                            <div class="small" style="margin-top:4px;">{{ locale === 'zh' ? item.text_zh : item.text_en }}</div>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 红旗 -->
              <section class="card" v-if="analysis.red_flags.length">
                <div class="card-head">
                  <div class="card-title" style="color:var(--danger);">{{ t('rd.redFlags') }}</div>
                  <span class="badge badge-danger">{{ analysis.red_flags.length }}</span>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:6px;">
                    <div v-for="flag in analysis.red_flags" :key="flag.id" class="row" style="align-items:flex-start;">
                      <Icon name="alert" :size="16" />
                      <span class="small">{{ locale === 'zh' ? flag.text_zh : flag.text_en }}</span>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 表型聚类 -->
              <section class="card" v-if="analysis.cluster">
                <div class="card-head">
                  <div class="card-title">{{ t('rd.cluster') }}</div>
                  <span class="badge badge-accent">{{ analysis.cluster.id }}</span>
                </div>
                <div class="card-body">
                  <div class="strong">{{ locale === 'zh' ? analysis.cluster.label_zh : analysis.cluster.label_en }}</div>
                  <div class="row mt-8" style="gap:20px;">
                    <div>
                      <div class="stat-label">{{ t('rd.clusterWeight') }}</div>
                      <div class="mono">{{ percent(analysis.cluster.weight) }}%</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('rd.clusterMembers') }}</div>
                      <div class="mono">{{ analysis.cluster.diseases.length }}</div>
                    </div>
                  </div>
                  <div class="label mt-16">{{ t('rd.clusterSymptoms') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="symptom in analysis.cluster.top_symptoms" :key="symptom.id" class="chip">{{ locale === 'zh' ? symptom.name_zh : symptom.name_en }}</span>
                  </div>
                  <div class="label mt-16">{{ t('rd.clusterDiseases') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="item in analysis.cluster.disease_items" :key="item.id" class="badge">{{ diseaseLabel(item) }}</span>
                  </div>
                  <p class="hint mt-8" style="margin-bottom:0;">{{ t('rd.clusterHint') }}</p>
                </div>
              </section>

              <!-- ↓ 相似病例 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('rd.similarCases') }}</div>
                  <span class="badge">{{ analysis.similar_cases.length }}</span>
                </div>
                <div class="card-body">
                  <div v-if="analysis.similar_cases.length === 0" class="muted small">{{ t('rd.noCases') }}</div>
                  <div v-else class="stack" style="gap:8px;">
                    <div v-for="item in analysis.similar_cases" :key="item.case_id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="row between">
                          <span class="mono small">{{ item.code }}</span>
                          <span class="badge badge-accent">{{ percent(item.similarity) }}%</span>
                        </div>
                        <div class="small" style="margin-top:4px;">{{ locale === 'zh' ? item.summary_zh : item.summary_en }}</div>
                        <div class="row between mt-8">
                          <span class="faint small">{{ item.age }} / {{ item.sex }} · {{ t('rd.reference') }}: {{ locale === 'zh' ? item.disease_name_zh : item.disease_name_en }}</span>
                          <span class="faint small">{{ item.shared_symptoms.length }} {{ t('rd.shared') }}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 知识片段 -->
              <section class="card" v-if="analysis.knowledge.length">
                <div class="card-head"><div class="card-title">{{ t('rd.knowledge') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:6px;">
                    <p v-for="(item, index) in analysis.knowledge" :key="index" class="small muted" style="margin:0;">
                      {{ item.text }} <span class="faint mono">[{{ item.score }}]</span>
                    </p>
                  </div>
                </div>
              </section>

              <p class="hint" style="margin:0;">{{ locale === 'zh' ? analysis.disclaimer.zh : analysis.disclaimer.en }}</p>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,
                catalog: [],
                categories: [],
                catalogLoading: true,
                catalogError: false,
                selectedIds: [],
                inferredIds: [],
                age: 34,
                sex: "F",
                freeText: "",
                search: "",
                category: "all",
                samples: [],
                analyzing: false,
                analysis: null,
                sessionId: 0,
                activeId: "",
                donut: null,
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
            // ↓ 知识库规模。
            kb() {
                return pick(this.analysis, ["kb"], {}) || {};
            },
            // ↓ 按分类与搜索词过滤后的症状。
            filteredSymptoms() {
                // ↓ 搜索词小写。
                const query = this.search.trim().toLowerCase();
                // ↓ 过滤。
                return this.catalog.filter((symptom) => {
                    // ↓ 分类条件。
                    const categoryOk = this.category === "all" || symptom.category === this.category;
                    // ↓ 分类不匹配直接排除。
                    if (!categoryOk) return false;
                    // ↓ 无搜索词时全部保留。
                    if (!query) return true;
                    // ↓ 拼接可搜索文本：英文名、中文名、同义词。
                    const haystack = [symptom.name_en, symptom.name_zh, symptom.id].concat(symptom.synonyms || []).join(" ").toLowerCase();
                    // ↓ 子串匹配。
                    return haystack.indexOf(query) >= 0;
                });
            },
            // ↓ 已选症状对象。
            selectedSymptoms() {
                // ↓ 用 id 在目录中查找，保持选择顺序。
                return this.selectedIds.map((id) => this.catalog.find((item) => item.id === id)).filter(Boolean);
            },
            // ↓ 当前高亮假设。
            activeHypothesis() {
                // ↓ 没有分析时返回空对象。
                if (!this.analysis) return {};
                // ↓ 优先按 activeId 查找。
                const found = (this.analysis.hypotheses || []).find((item) => item.id === this.activeId);
                // ↓ 找不到则回退最高假设。
                return found || this.analysis.top || {};
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载目录后再应用跨页面预填。
            this.loadCatalog().then(() => this.applyPrefill());
            // ↓ 加载示例。
            this.loadSamples();
        },
        // ↓ 卸载时释放图表。
        beforeUnmount() {
            // ↓ 销毁 ECharts 实例。
            if (this.donut) {
                this.donut.dispose();
                this.donut = null;
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板的辅助函数。
            bandBadge: bandBadge,
            percent: percent,
            symptomName(symptom) {
                return symptomName(symptom, this.locale);
            },
            diseaseLabel(disease) {
                return diseaseName(disease || {}, this.locale);
            },
            // ↓ 加载症状目录。
            async loadCatalog() {
                // ↓ 进入加载状态。
                this.catalogLoading = true;
                // ↓ 清空错误。
                this.catalogError = false;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/symptoms");
                    // ↓ 保存。
                    this.catalog = data.items || [];
                    this.categories = data.categories || [];
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.catalogError = true;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.catalogLoading = false;
                }
            },
            // ↓ 加载教学病例。
            async loadSamples() {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/samples");
                    // ↓ 保存。
                    this.samples = data.items || [];
                } catch (err) {
                    // ↓ 示例失败不阻塞主流程。
                    this.samples = [];
                }
            },
            // ↓ 读取跨页面预填（从疾病库“用于诊断”跳转而来）。
            applyPrefill() {
                // ↓ 读取字符串。
                const raw = sessionStorage.getItem("raredx_prefill");
                // ↓ 没有则返回。
                if (!raw) return;
                // ↓ 读取后立即删除，避免下次进入重复填充。
                sessionStorage.removeItem("raredx_prefill");
                try {
                    // ↓ 解析。
                    const data = JSON.parse(raw);
                    // ↓ 只保留目录中存在的症状。
                    this.selectedIds = (data.symptoms || []).filter((id) => this.catalog.some((item) => item.id === id));
                    // ↓ 患者信息。
                    this.age = data.age || this.age;
                    this.sex = data.sex || this.sex;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("rd.prefillLoaded"), "info");
                } catch (err) {
                    // ↓ 坏数据静默忽略。
                }
            },
            // ↓ 是否已选。
            isSelected(id) {
                return this.selectedIds.indexOf(id) >= 0;
            },
            // ↓ 症状行样式：选中时高亮。
            symptomRowStyle(symptom) {
                // ↓ 选中态。
                if (this.isSelected(symptom.id)) {
                    return "color:var(--accent);background:var(--accent-soft);";
                }
                // ↓ 默认态。
                return "color:var(--muted);background:var(--surface-2);";
            },
            // ↓ 切换选择。
            toggleSymptom(symptom) {
                // ↓ 已选则移除。
                if (this.isSelected(symptom.id)) {
                    this.removeSymptom(symptom.id);
                    return;
                }
                // ↓ 最多 30 个，避免请求过大。
                if (this.selectedIds.length >= 30) {
                    window.AIP.toast(window.AIP.t("rd.tooMany"), "info");
                    return;
                }
                // ↓ 追加。
                this.selectedIds.push(symptom.id);
            },
            // ↓ 移除症状。
            removeSymptom(id) {
                // ↓ 过滤。
                this.selectedIds = this.selectedIds.filter((item) => item !== id);
            },
            // ↓ 载入示例病例。
            loadSample(sample) {
                // ↓ 覆盖患者信息。
                this.age = sample.age;
                this.sex = sample.sex;
                // ↓ 覆盖症状。
                this.selectedIds = (sample.symptoms || []).filter((id) => this.catalog.some((item) => item.id === id));
                // ↓ 清空自由文本。
                this.freeText = "";
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("rd.sampleLoaded"), "success");
            },
            // ↓ 执行分析。
            async analyze() {
                // ↓ 至少一个输入。
                if (!this.selectedIds.length && !this.freeText.trim()) {
                    window.AIP.toast(window.AIP.t("rd.needSymptom"), "error");
                    return;
                }
                // ↓ 防重复提交。
                if (this.analyzing) return;
                // ↓ 进入加载。
                this.analyzing = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/raredx/analyze", {
                        age: this.age,
                        sex: this.sex,
                        free_text: this.freeText,
                        symptom_ids: this.selectedIds,
                    });
                    // ↓ 保存分析。
                    this.analysis = data.analysis;
                    // ↓ 会话 id。
                    this.sessionId = data.session_id;
                    // ↓ 高亮最高假设。
                    this.activeId = data.analysis.top ? data.analysis.top.id : "";
                    // ↓ 记录推断症状。
                    this.inferredIds = (data.analysis.inferred_symptoms || []).map((item) => item.id);
                    // ↓ 等 DOM 更新后画图。
                    this.$nextTick(this.renderDonut);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("rd.analysisDone"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.analyzing = false;
                }
            },
            // ↓ 选择假设。
            selectHypothesis(hypothesis) {
                // ↓ 更新高亮。
                this.activeId = hypothesis.id;
                // ↓ 重画圆环。
                this.$nextTick(this.renderDonut);
            },
            // ↓ 假设卡样式。
            hypothesisRowStyle(hypothesis) {
                // ↓ 高亮当前假设。
                if (hypothesis.id === this.activeId) {
                    return "box-shadow:0 0 0 1px var(--accent);background:var(--accent-soft);";
                }
                // ↓ 默认背景。
                return "box-shadow:none;background:var(--surface-2);";
            },
            // ↓ 重置工作台。
            reset() {
                // ↓ 清空结果。
                this.analysis = null;
                this.sessionId = 0;
                this.activeId = "";
                this.inferredIds = [];
                // ↓ 清空输入。
                this.selectedIds = [];
                this.freeText = "";
                this.search = "";
                this.category = "all";
                // ↓ 销毁图表。
                if (this.donut) {
                    this.donut.dispose();
                    this.donut = null;
                }
            },
            // ↓ 绘制后验圆环。
            renderDonut() {
                // ↓ 没有数据或容器则返回。
                if (!this.analysis || !this.$refs.donut) return;
                // ↓ 当前假设概率。
                const value = Number(this.activeHypothesis.probability || 0) * 100;
                // ↓ 剩余部分。
                const rest = Math.max(0, 100 - value);
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    title: {
                        text: value.toFixed(1) + "%",
                        subtext: window.AIP.t("rd.posterior"),
                        left: "center",
                        top: "38%",
                        textStyle: {fontSize: 20, fontWeight: 600, color: accent},
                        subtextStyle: {fontSize: 10, color: "#94a3b8"},
                    },
                    series: [{
                        type: "pie",
                        radius: ["66%", "84%"],
                        silent: true,
                        label: {show: false},
                        itemStyle: {borderWidth: 0},
                        data: [
                            {value: value, itemStyle: {color: accent}},
                            {value: rest, itemStyle: {color: "rgba(148,163,184,0.18)"}},
                        ],
                    }],
                };
                // ↓ 销毁旧图。
                if (this.donut) {
                    this.donut.dispose();
                    this.donut = null;
                }
                // ↓ 初始化。
                this.donut = window.AIP.chart(this.$refs.donut, option);
            },
            // ↓ 导出医生笔记。
            async exportNote() {
                // ↓ 没有会话则返回。
                if (!this.sessionId) return;
                try {
                    // ↓ 下载文本。
                    await window.AIP.api.download("/api/domain/raredx/sessions/" + this.sessionId + "/export?locale=" + this.locale, "raredx-note-" + this.sessionId + ".txt");
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("rd.exported"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、疾病库
       ------------------------------------------------------------------ */
    const DiseaseLibrary = {
        // ↓ 组件名。
        name: "RareDxLibrary",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rd.libraryTitle') }}</h1>
            <p class="page-sub">{{ t('rd.librarySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>
        <div class="split" style="grid-template-columns:340px 1fr;">
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('rd.diseases') }}</div>
              <span class="badge">{{ filteredItems.length }}</span>
            </div>
            <div class="card-body">
              <input class="input" v-model="search" :placeholder="t('rd.searchDiseases')" />
              <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="error" class="empty" style="padding:20px;">
                <div class="empty-title">{{ t('rd.loadError') }}</div>
                <button class="btn btn-sm btn-primary" @click="load">{{ t('common.refresh') }}</button>
              </div>
              <div v-else class="stack" style="max-height:620px;overflow-y:auto;gap:4px;margin-top:10px;">
                <button v-for="disease in filteredItems" :key="disease.id" class="nav-item" :style="rowStyle(disease)" @click="select(disease.id)">
                  <Icon name="activity" :size="14" />
                  <span style="text-align:left;">{{ diseaseLabel(disease) }}</span>
                  <span class="faint small" style="margin-left:auto;">{{ disease.symptom_count }}</span>
                </button>
                <div v-if="filteredItems.length === 0" class="muted small" style="padding:12px;">{{ t('rd.noDisease') }}</div>
              </div>
            </div>
          </section>

          <section class="card">
            <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="!detail" class="empty" style="padding:52px 24px;">
              <div class="empty-icon"><Icon name="book" /></div>
              <div class="empty-title">{{ t('rd.selectDisease') }}</div>
              <div class="empty-text">{{ t('rd.selectDiseaseText') }}</div>
            </div>
            <template v-else>
              <div class="card-head">
                <div>
                  <div class="card-title">{{ diseaseLabel(detail) }}</div>
                  <div class="faint small mono">{{ detail.id }} · {{ detail.gene }}</div>
                </div>
                <div class="row" style="gap:6px;">
                  <span class="badge badge-accent">{{ detail.inheritance }}</span>
                  <span class="badge">{{ detail.prevalence }}</span>
                </div>
              </div>
              <div class="card-body">
                <p class="muted" style="margin-top:0;">{{ locale === 'zh' ? detail.notes_zh : detail.notes_en }}</p>
                <div class="row" style="gap:8px;flex-wrap:wrap;">
                  <span class="badge">{{ t('rd.onset') }}: {{ detail.onset }}</span>
                  <span class="badge">{{ detail.symptoms.length }} {{ t('rd.symptoms') }}</span>
                  <button class="btn btn-sm btn-primary" @click="useInDiagnosis">
                    <Icon name="spark" :size="14" /> {{ t('rd.useInDiagnosis') }}
                  </button>
                </div>
                <div class="divider"></div>
                <div class="card-title" style="font-size:13px;">{{ t('rd.symptomProfile') }}</div>
                <div class="table-wrap" style="max-height:300px;overflow-y:auto;margin-top:6px;">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('rd.symptom') }}</th>
                        <th>{{ t('rd.frequency') }}</th>
                        <th>{{ t('rd.probabilityShort') }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="symptom in detail.symptoms" :key="symptom.id">
                        <td>{{ locale === 'zh' ? symptom.name_zh : symptom.name_en }}</td>
                        <td><span class="badge" :class="frequencyBadge(symptom.frequency)">{{ locale === 'zh' ? symptom.frequency_zh : symptom.frequency_en }}</span></td>
                        <td class="mono">{{ symptom.p }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div class="divider"></div>
                <div class="grid grid-2">
                  <div>
                    <div class="label">{{ t('rd.similarDiseases') }}</div>
                    <div class="stack" style="gap:4px;">
                      <button v-for="item in detail.similar_diseases" :key="item.id" class="nav-item" style="color:var(--muted);background:var(--surface-2);" @click="select(item.id)">
                        <span style="text-align:left;">{{ diseaseLabel(item) }}</span>
                        <span class="faint small" style="margin-left:auto;">{{ percent(item.score) }}%</span>
                      </button>
                    </div>
                  </div>
                  <div>
                    <div class="label">{{ t('rd.relatedCases') }}</div>
                    <div class="stack" style="gap:4px;">
                      <div v-for="item in detail.related_cases" :key="item.case_id" class="card" style="box-shadow:none;background:var(--surface-2);">
                        <div class="card-body" style="padding:8px 10px;">
                          <div class="mono small">{{ item.code }}</div>
                          <div class="faint small">{{ locale === 'zh' ? item.summary_zh : item.summary_en }}</div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],
                loading: true,
                error: false,
                search: "",
                selectedId: "",
                detail: null,
                detailLoading: false,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                return window.AIP.t;
            },
            // ↓ 本地过滤后的疾病列表。
            filteredItems() {
                // ↓ 搜索词。
                const query = this.search.trim().toLowerCase();
                // ↓ 无搜索词返回全部。
                if (!query) return this.items;
                // ↓ 过滤名称、基因、遗传方式。
                return this.items.filter((item) => [item.name_en, item.name_zh, item.gene, item.inheritance].join(" ").toLowerCase().indexOf(query) >= 0);
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载列表。
            this.load();
        },
        // ↓ 方法。
        methods: {
            percent: percent,
            diseaseLabel(disease) {
                return diseaseName(disease || {}, this.locale);
            },
            // ↓ 频率徽标颜色。
            frequencyBadge(frequency) {
                // ↓ 很常见用强调色。
                if (frequency === "very_common") return "badge-accent";
                // ↓ 常见用成功色。
                if (frequency === "common") return "badge-success";
                // ↓ 偶见用警告色。
                if (frequency === "occasional") return "badge-warning";
                // ↓ 罕见用默认灰色。
                return "";
            },
            // ↓ 行样式。
            rowStyle(disease) {
                // ↓ 选中态。
                if (disease.id === this.selectedId) {
                    return "color:var(--accent);background:var(--accent-soft);";
                }
                // ↓ 默认态。
                return "color:var(--muted);background:var(--surface-2);";
            },
            // ↓ 加载疾病列表。
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清错误。
                this.error = false;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/diseases");
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 默认选中第一个。
                    if (!this.selectedId && this.items.length) {
                        this.select(this.items[0].id);
                    }
                } catch (err) {
                    // ↓ 错误。
                    this.error = true;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 选择疾病并加载详情。
            async select(id) {
                // ↓ 记录。
                this.selectedId = id;
                // ↓ 进入加载。
                this.detailLoading = true;
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/raredx/diseases/" + encodeURIComponent(id));
                    // ↓ 保存。
                    this.detail = data.disease;
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.detailLoading = false;
                }
            },
            // ↓ 把疾病症状带入诊断控制台。
            useInDiagnosis() {
                // ↓ 防护。
                if (!this.detail) return;
                // ↓ 只保留高频症状，避免一次塞满 30 个。
                const symptoms = this.detail.symptoms.filter((item) => item.p >= 0.55).map((item) => item.id);
                // ↓ 写入会话存储。
                sessionStorage.setItem("raredx_prefill", JSON.stringify({symptoms: symptoms, age: 34, sex: "F"}));
                // ↓ 跳转。
                window.AIP.go("diagnosis");
            },
        },
    };

    /* ------------------------------------------------------------------
       四、表型地图
       ------------------------------------------------------------------ */
    const PhenotypeMap = {
        // ↓ 组件名。
        name: "RareDxPhenotypeMap",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rd.mapTitle') }}</h1>
            <p class="page-sub">{{ t('rd.mapSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('rd.loadError') }}</div>
            <button class="btn btn-primary btn-sm" @click="load">{{ t('common.refresh') }}</button>
          </div>
        </div>
        <div v-else class="split">
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('rd.phenotypeSpace') }}</div>
              <span class="badge badge-accent">{{ points.length }} {{ t('rd.diseases') }}</span>
            </div>
            <div class="card-body">
              <div ref="mapChart" class="chart lg"></div>
              <div class="hint">{{ t('rd.mapHint') }}</div>
            </div>
          </section>
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('rd.clusterList') }}</div>
                <button class="btn btn-sm btn-ghost" @click="selectCluster(-1)">{{ t('rd.allClusters') }}</button>
              </div>
              <div class="card-body">
                <div class="stack" style="gap:6px;">
                  <button v-for="(cluster, index) in clusters" :key="cluster.id" class="card" :style="clusterStyle(index)" @click="selectCluster(index)">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="row between">
                        <span class="badge badge-accent">{{ cluster.id }}</span>
                        <span class="mono small">{{ percent(cluster.weight) }}%</span>
                      </div>
                      <div class="strong" style="margin-top:4px;">{{ locale === 'zh' ? cluster.label_zh : cluster.label_en }}</div>
                      <div class="row" style="flex-wrap:wrap;gap:4px;margin-top:6px;">
                        <span v-for="symptom in cluster.top_symptoms" :key="symptom.id" class="chip">{{ locale === 'zh' ? symptom.name_zh : symptom.name_en }}</span>
                      </div>
                      <div class="faint small" style="margin-top:4px;">{{ cluster.diseases.length }} {{ t('rd.diseases') }}</div>
                    </div>
                  </button>
                </div>
              </div>
            </section>

            <section class="card" v-if="detail">
              <div class="card-head">
                <div class="card-title">{{ diseaseLabel(detail) }}</div>
                <button class="icon-btn" @click="detail = null"><Icon name="x" /></button>
              </div>
              <div class="card-body">
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <span class="badge badge-accent">{{ detail.gene }}</span>
                  <span class="badge">{{ detail.inheritance }}</span>
                  <span class="badge">{{ detail.prevalence }}</span>
                </div>
                <p class="small muted mt-8">{{ locale === 'zh' ? detail.notes_zh : detail.notes_en }}</p>
                <div class="label">{{ t('rd.cluster') }}</div>
                <div class="small">{{ detail.cluster ? (locale === 'zh' ? detail.cluster.label_zh : detail.cluster.label_en) : '—' }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('rd.gmmCard') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('rd.gmmComponents') }}</span><span class="mono">{{ metrics.components }}</span></div>
                <div class="kv"><span class="faint">{{ t('rd.gmmIterations') }}</span><span class="mono">{{ metrics.gmm_iterations }}</span></div>
                <div class="kv"><span class="faint">{{ t('rd.gmmLoglik') }}</span><span class="mono">{{ metrics.gmm_final_loglik }}</span></div>
                <div class="kv"><span class="faint">{{ t('rd.pcaVariance') }}</span><span class="mono">{{ pcaText }}</span></div>
                <p class="hint" style="margin:10px 0 0;">{{ t('rd.gmmNote') }}</p>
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
                loading: true,
                error: false,
                points: [],
                clusters: [],
                metrics: {},
                selectedCluster: -1,
                detail: null,
                chart: null,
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
            // ↓ PCA 解释方差文本。
            pcaText() {
                // ↓ 取前两维。
                const values = (this.metrics.pca_explained || []).slice(0, 2);
                // ↓ 转百分比。
                return values.map((value) => (Math.round(value * 1000) / 10) + "%").join(" + ");
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载数据。
            this.load();
        },
        // ↓ 卸载。
        beforeUnmount() {
            // ↓ 销毁图表。
            if (this.chart) {
                this.chart.dispose();
                this.chart = null;
            }
        },
        // ↓ 方法。
        methods: {
            percent: percent,
            diseaseLabel(disease) {
                return diseaseName(disease || {}, this.locale);
            },
            // ↓ 加载地图。
            async load() {
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清错误。
                this.error = false;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/phenotype-map");
                    // ↓ 保存。
                    this.points = data.points || [];
                    this.clusters = data.clusters || [];
                    this.metrics = data.metrics || {};
                    // ↓ DOM 更新后渲染。
                    this.$nextTick(this.renderChart);
                } catch (err) {
                    // ↓ 错误。
                    this.error = true;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 簇卡片样式。
            clusterStyle(index) {
                // ↓ 选中簇高亮。
                if (this.selectedCluster === index) {
                    return "box-shadow:0 0 0 1px var(--accent);background:var(--accent-soft);";
                }
                // ↓ 默认。
                return "box-shadow:none;background:var(--surface-2);";
            },
            // ↓ 选择簇：-1 表示全部。
            selectCluster(index) {
                // ↓ 切换。
                this.selectedCluster = index;
                // ↓ 重画。
                this.$nextTick(this.renderChart);
            },
            // ↓ 绘制散点图。
            renderChart() {
                // ↓ 容器不存在则返回。
                if (!this.$refs.mapChart) return;
                // ↓ 系列列表。
                const series = [];
                // ↓ 逐簇生成一个系列，便于图例显示。
                this.clusters.forEach((cluster, index) => {
                    // ↓ 属于该簇的疾病点。
                    const data = this.points.filter((point) => point.cluster_index === index).map((point) => ({
                        value: [point.x, point.y],
                        name: this.locale === "zh" ? point.name_zh : point.name_en,
                        diseaseId: point.id,
                        symptomCount: point.symptom_count,
                    }));
                    // ↓ 是否被过滤。
                    const dimmed = this.selectedCluster >= 0 && this.selectedCluster !== index;
                    // ↓ 系列。
                    series.push({
                        name: cluster.label_en || cluster.id,
                        type: "scatter",
                        data: data,
                        symbolSize: (value, params) => 12 + Math.sqrt(params.data.symptomCount || 1) * 3,
                        itemStyle: {opacity: dimmed ? 0.16 : 0.92},
                        emphasis: {focus: "series"},
                    });
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {
                        formatter: (params) => params.data ? (params.data.name + " · " + params.data.symptomCount + " symptoms") : params.name,
                    },
                    legend: {type: "scroll", bottom: 0, textStyle: {fontSize: 10, color: "#64748b"}},
                    grid: {left: 24, right: 20, top: 20, bottom: 48},
                    xAxis: {
                        type: "value",
                        axisLabel: {show: false},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.15)"}}
                    },
                    yAxis: {
                        type: "value",
                        axisLabel: {show: false},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.15)"}}
                    },
                    series: series,
                };
                // ↓ 销毁旧图。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.mapChart, option);
                // ↓ 点击疾病点。
                this.chart.on("click", (params) => {
                    // ↓ 只处理带疾病 id 的点。
                    if (params.data && params.data.diseaseId) this.openDisease(params.data.diseaseId);
                });
            },
            // ↓ 打开疾病详情。
            async openDisease(id) {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/diseases/" + encodeURIComponent(id));
                    // ↓ 保存。
                    this.detail = data.disease;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、历史会话
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "RareDxHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rd.historyTitle') }}</h1>
            <p class="page-sub">{{ t('rd.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>
        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="empty">
              <div class="empty-icon"><Icon name="alert" /></div>
              <div class="empty-title">{{ t('rd.loadError') }}</div>
              <button class="btn btn-primary btn-sm" @click="load">{{ t('common.refresh') }}</button>
            </div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('rd.noHistory') }}</div>
              <div class="empty-text">{{ t('rd.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('rd.patientCol') }}</th>
                    <th>{{ t('rd.topHypothesis') }}</th>
                    <th>{{ t('rd.posterior') }}</th>
                    <th>{{ t('rd.uncertainty') }}</th>
                    <th>{{ t('rd.status') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="strong">{{ item.age }} / {{ item.sex }}</div>
                      <div class="faint small">{{ item.symptom_count }} {{ t('rd.symptoms') }}</div>
                    </td>
                    <td>
                      <div>{{ locale === 'zh' ? item.top_disease_name_zh : item.top_disease_name_en }}</div>
                      <div class="faint small mono">{{ item.top_disease }}</div>
                    </td>
                    <td class="mono">{{ percent(item.top_probability) }}%</td>
                    <td class="mono">{{ item.uncertainty }}</td>
                    <td><span class="badge" :class="item.red_flag ? 'badge-danger' : 'badge-success'">{{ item.red_flag ? t('rd.redFlagCol') : t('rd.normal') }}</span></td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('rd.view') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="exportNote(item)">{{ t('rd.exportNote') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <div v-if="detail" class="modal-mask" @click.self="close">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('rd.detailTitle') }} · {{ detail.session.age }} / {{ detail.session.sex }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('rd.symptoms') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="symptom in detail.session.analysis.selected_symptoms" :key="symptom.id" class="chip">{{ locale === 'zh' ? symptom.name_zh : symptom.name_en }}</span>
                    <span v-for="symptom in detail.session.analysis.inferred_symptoms" :key="'i' + symptom.id" class="chip" style="border-style:dashed;">{{ locale === 'zh' ? symptom.name_zh : symptom.name_en }}</span>
                  </div>
                  <div class="label mt-16">{{ t('rd.freeText') }}</div>
                  <p class="small muted">{{ detail.session.free_text || '—' }}</p>
                  <div class="label mt-16">{{ t('rd.uncertainty') }}</div>
                  <div class="kv"><span class="faint">{{ t('rd.entropy') }}</span><span class="mono">{{ detail.session.analysis.uncertainty.entropy }}</span></div>
                  <div class="kv"><span class="faint">{{ t('rd.margin') }}</span><span class="mono">{{ detail.session.analysis.uncertainty.margin }}</span></div>
                  <div class="kv"><span class="faint">{{ t('rd.band') }}</span><span class="badge" :class="bandBadge(detail.session.analysis.uncertainty.band)">{{ t('rd.band_' + detail.session.analysis.uncertainty.band) }}</span></div>
                  <div v-if="detail.session.analysis.red_flags.length" class="mt-16">
                    <div class="label" style="color:var(--danger);">{{ t('rd.redFlags') }}</div>
                    <div v-for="flag in detail.session.analysis.red_flags" :key="flag.id" class="small">{{ locale === 'zh' ? flag.text_zh : flag.text_en }}</div>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('rd.hypotheses') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="hypothesis in detail.session.analysis.hypotheses.slice(0, 5)" :key="hypothesis.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:8px 10px;">
                        <div class="row between">
                          <span class="small strong">{{ hypothesis.rank }}. {{ locale === 'zh' ? hypothesis.name_zh : hypothesis.name_en }}</span>
                          <span class="mono small">{{ percent(hypothesis.probability) }}%</span>
                        </div>
                        <div class="bar mt-8" style="height:4px;">
                          <div class="bar-fill" :style="{ width: hypothesis.probability_percent + '%', background: 'var(--accent)' }"></div>
                        </div>
                        <div class="faint small mt-8">{{ hypothesis.gene }} · {{ hypothesis.support.length }} / {{ hypothesis.oppose.length }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
              <p class="hint mt-16" style="margin-bottom:0;">{{ locale === 'zh' ? detail.session.analysis.disclaimer.zh : detail.session.analysis.disclaimer.en }}</p>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
              <button class="btn btn-primary" @click="exportNote(detail.session)">{{ t('rd.exportNote') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],
                loading: true,
                error: false,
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
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            percent: percent,
            bandBadge: bandBadge,
            // ↓ 日期格式化：直接复用平台实现。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 加载历史。
            async load() {
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清错误。
                this.error = false;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/sessions");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 错误。
                    this.error = true;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/raredx/sessions/" + item.id);
                    // ↓ 保存。
                    this.detail = data;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭弹窗。
            close() {
                this.detail = null;
            },
            // ↓ 删除会话。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("rd.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/raredx/sessions/" + item.id);
                    // ↓ 提示并刷新。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    this.load();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 导出笔记。
            async exportNote(item) {
                try {
                    // ↓ 下载。
                    await window.AIP.api.download("/api/domain/raredx/sessions/" + item.id + "/export?locale=" + this.locale, "raredx-note-" + item.id + ".txt");
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("rd.exported"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册页面与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入诊断控制台。
        home: "diagnosis",
        // ↓ 四个业务视图。
        views: [
            {
                key: "diagnosis",
                icon: "activity",
                label: {en: "Diagnosis console", zh: "诊断控制台"},
                roles: ["user", "admin"],
                component: DiagnosisConsole
            },
            {
                key: "library",
                icon: "book",
                label: {en: "Disease library", zh: "疾病库"},
                roles: ["user", "admin"],
                component: DiseaseLibrary
            },
            {
                key: "phenotypes",
                icon: "chart",
                label: {en: "Phenotype map", zh: "表型地图"},
                roles: ["user", "admin"],
                component: PhenotypeMap
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
        ],
        // ↓ 文案：英文为默认，中文一一对应。
        i18n: {
            en: {
                // ↓ 通用与诊断控制台。
                "rd.title": "Rare disease diagnosis console",
                "rd.subtitle": "Select HPO-style symptoms and a patient profile. The knowledge graph retrieves candidates, Bayesian inference ranks hypotheses, and a predicate-logic layer explains supporting and conflicting evidence.",
                "rd.decisionOnly": "Decision support only · not a diagnosis",
                "rd.offline": "Offline knowledge base",
                "rd.patient": "Patient profile",
                "rd.age": "Age",
                "rd.sex": "Sex",
                "rd.sexF": "Female",
                "rd.sexM": "Male",
                "rd.sexO": "Other / unknown",
                "rd.freeText": "Clinical note",
                "rd.freeTextPlaceholder": "e.g. Progressive ataxia with cardiomyopathy since childhood, no lens dislocation…",
                "rd.freeTextHint": "Symptom synonyms are matched automatically and marked as inferred.",
                "rd.samples": "Load a teaching case",
                "rd.symptoms": "Symptoms",
                "rd.searchSymptoms": "Search symptoms",
                "rd.searchHint": "Name, synonym or HP code…",
                "rd.category": "Category",
                "rd.allCategories": "All categories",
                "rd.selected": "Selected symptoms",
                "rd.noSymptoms": "No symptoms selected yet.",
                "rd.noMatch": "No symptom matches this filter.",
                "rd.inferHint": "Free text is keyword-matched against a curated synonym table; inferred terms stay visible.",
                "rd.analyze": "Rank hypotheses",
                "rd.analyzing": "Analyzing…",
                "rd.reset": "New session",
                "rd.exportNote": "Export note",
                "rd.exported": "Clinician note downloaded.",
                "rd.noSelection": "Select at least one symptom or describe one in the note.",
                "rd.tooMany": "You can select up to 30 symptoms.",
                "rd.sampleLoaded": "Teaching case loaded. You can adjust or analyze.",
                "rd.prefillLoaded": "Symptoms from the disease library were loaded.",
                "rd.analysisDone": "Analysis complete. Review uncertainty and evidence before acting.",
                "rd.emptyTitle": "Ready for a differential",
                "rd.emptyText": "The assistant will rank rare-disease hypotheses, show supporting and conflicting evidence, find similar teaching cases, and place the phenotype in a cluster.",
                "rd.modelCard": "Knowledge base",
                "rd.kbSymptoms": "Symptom terms",
                "rd.kbDiseases": "Rare diseases",
                "rd.kbCases": "Teaching cases",
                "rd.kbRules": "Logic rules",
                "rd.disclaimerShort": "Probabilities are relative evidence support within this session, not disease prevalence.",
                "rd.topHypothesis": "Top hypothesis",
                "rd.activeHypothesis": "Currently highlighted hypothesis",
                "rd.posterior": "Posterior",
                "rd.prior": "Prior",
                "rd.bayesPosterior": "Naive Bayes",
                "rd.ranker": "Ranker",
                "rd.entropy": "Normalized entropy",
                "rd.margin": "Top-2 margin",
                "rd.rulesFired": "Rules fired",
                "rd.inferredFromText": "Inferred terms",
                "rd.hypotheses": "Ranked hypotheses",
                "rd.candidates": "candidates",
                "rd.uncertainty": "Uncertainty",
                "rd.for": "for",
                "rd.against": "against",
                "rd.evidence": "Evidence",
                "rd.support": "Supporting evidence",
                "rd.oppose": "Conflicting evidence",
                "rd.noSupport": "No supporting item reached the display threshold.",
                "rd.noOppose": "No conflicting item reached the display threshold.",
                "rd.rule": "Rule",
                "rd.missing": "Missing feature",
                "rd.ruleLayer": "Predicate-logic layer",
                "rd.redFlags": "Red flags",
                "rd.cluster": "Phenotype cluster",
                "rd.clusterWeight": "Case responsibility",
                "rd.clusterMembers": "Member diseases",
                "rd.clusterSymptoms": "Cluster-defining symptoms",
                "rd.clusterDiseases": "Diseases in this cluster",
                "rd.clusterHint": "Clusters are descriptive. They explain why several hypotheses can remain plausible; they are not a taxonomy.",
                "rd.similarCases": "Similar teaching cases",
                "rd.similarity": "Similarity",
                "rd.shared": "shared symptoms",
                "rd.reference": "Reference label",
                "rd.noCases": "No similar case found in the local case bank.",
                "rd.knowledge": "Retrieved knowledge snippets",
                "rd.candidatesShort": "candidates",
                "rd.band": "Evidence band",
                "rd.band_stronger": "Stronger relative support",
                "rd.band_moderate": "Moderate support",
                "rd.band_weak": "Weak / ambiguous",
                "rd.needSymptom": "Please select a symptom or describe one first.",
                "rd.loadError": "The request failed. Check the backend and try again.",
                // ↓ 疾病库。
                "rd.libraryTitle": "Rare disease library",
                "rd.librarySub": "Search the curated rare-disease knowledge base. Each entry lists inheritance, prevalence, symptom frequencies, similar diseases and related teaching cases.",
                "rd.diseases": "Diseases",
                "rd.searchDiseases": "Search name, gene or inheritance…",
                "rd.noDisease": "No disease matches this search.",
                "rd.selectDisease": "Select a disease",
                "rd.selectDiseaseText": "Pick an entry on the left to inspect its phenotype profile and supporting cases.",
                "rd.onset": "Onset",
                "rd.symptomProfile": "Symptom profile",
                "rd.symptom": "Symptom",
                "rd.frequency": "Frequency",
                "rd.probabilityShort": "P(symptom | disease)",
                "rd.similarDiseases": "Similar diseases",
                "rd.relatedCases": "Related teaching cases",
                "rd.useInDiagnosis": "Use in diagnosis console",
                // ↓ 表型地图。
                "rd.mapTitle": "Phenotype map",
                "rd.mapSub": "EM / Gaussian mixture clustering of disease phenotype vectors, projected to two dimensions with PCA. Use it to see which diseases share symptom patterns.",
                "rd.phenotypeSpace": "Phenotype space",
                "rd.mapHint": "Click a disease point to inspect it. Select a cluster card to highlight its members.",
                "rd.clusterList": "Clusters",
                "rd.allClusters": "Show all",
                "rd.gmmCard": "GMM model card",
                "rd.gmmComponents": "Components",
                "rd.gmmIterations": "EM iterations",
                "rd.gmmLoglik": "Final log-likelihood",
                "rd.pcaVariance": "PC1 + PC2 variance",
                "rd.gmmNote": "Clusters describe shared symptom patterns in the teaching knowledge base. They are not clinical categories and do not imply shared mechanism.",
                // ↓ 历史。
                "rd.historyTitle": "Analysis history",
                "rd.historySub": "Every analysis is stored locally. Open a record to review the ranked hypotheses, uncertainty and red flags, or export a clinician note.",
                "rd.noHistory": "No analysis yet",
                "rd.noHistoryText": "Run your first differential in the diagnosis console.",
                "rd.patientCol": "Patient",
                "rd.status": "Status",
                "rd.normal": "No red flag",
                "rd.redFlagCol": "Red flag",
                "rd.view": "View",
                "rd.deleteConfirm": "Delete this analysis session? This cannot be undone.",
                "rd.detailTitle": "Analysis detail",
            },
            zh: {
                // ↓ 通用与诊断控制台。
                "rd.title": "罕见病辅助诊断控制台",
                "rd.subtitle": "选择 HPO 风格症状并填写患者信息。知识图谱召回候选疾病，贝叶斯推理排序假设，谓词逻辑层解释支持与冲突证据。",
                "rd.decisionOnly": "仅决策支持 · 不是诊断",
                "rd.offline": "离线知识库",
                "rd.patient": "患者信息",
                "rd.age": "年龄",
                "rd.sex": "性别",
                "rd.sexF": "女",
                "rd.sexM": "男",
                "rd.sexO": "其他 / 未知",
                "rd.freeText": "临床描述",
                "rd.freeTextPlaceholder": "例如：儿童期起病的进行性共济失调伴心肌病，无晶状体脱位……",
                "rd.freeTextHint": "系统会自动匹配症状同义词，并把匹配到的术语标记为“文本推断”。",
                "rd.samples": "载入教学病例",
                "rd.symptoms": "症状",
                "rd.searchSymptoms": "搜索症状",
                "rd.searchHint": "名称、同义词或 HP 编码……",
                "rd.category": "分类",
                "rd.allCategories": "全部分类",
                "rd.selected": "已选症状",
                "rd.noSymptoms": "还没有选择症状。",
                "rd.noMatch": "没有符合筛选条件的症状。",
                "rd.inferHint": "自由文本会和整理好的同义词表做关键词匹配；推断出的术语会一直显示，便于核对。",
                "rd.analyze": "排序假设",
                "rd.analyzing": "分析中……",
                "rd.reset": "新建会话",
                "rd.exportNote": "导出笔记",
                "rd.exported": "医生笔记已下载。",
                "rd.noSelection": "请至少选择一个症状，或在描述中写出一个症状。",
                "rd.tooMany": "最多选择 30 个症状。",
                "rd.sampleLoaded": "教学病例已载入，可继续调整或直接分析。",
                "rd.prefillLoaded": "已从疾病库载入症状。",
                "rd.analysisDone": "分析完成。请先阅读不确定性与证据，再决定下一步。",
                "rd.emptyTitle": "开始一次鉴别分析",
                "rd.emptyText": "系统会排序罕见病假设、展示支持与冲突证据、检索相似教学病例，并把表型放入聚类。",
                "rd.modelCard": "知识库规模",
                "rd.kbSymptoms": "症状术语",
                "rd.kbDiseases": "罕见病",
                "rd.kbCases": "教学病例",
                "rd.kbRules": "逻辑规则",
                "rd.disclaimerShort": "概率只表示本次会话内的相对证据支持度，不代表人群患病率。",
                "rd.topHypothesis": "最高假设",
                "rd.activeHypothesis": "当前高亮假设",
                "rd.posterior": "后验概率",
                "rd.prior": "先验",
                "rd.bayesPosterior": "朴素贝叶斯",
                "rd.ranker": "排序器",
                "rd.entropy": "归一化熵",
                "rd.margin": "前二差距",
                "rd.rulesFired": "触发规则",
                "rd.inferredFromText": "文本推断",
                "rd.hypotheses": "排序假设",
                "rd.candidates": "个候选",
                "rd.uncertainty": "不确定性",
                "rd.for": "条支持",
                "rd.against": "条反对",
                "rd.evidence": "证据",
                "rd.support": "支持证据",
                "rd.oppose": "冲突证据",
                "rd.noSupport": "没有支持项达到展示阈值。",
                "rd.noOppose": "没有冲突项达到展示阈值。",
                "rd.rule": "规则",
                "rd.missing": "缺失特征",
                "rd.ruleLayer": "谓词逻辑层",
                "rd.redFlags": "红旗提示",
                "rd.cluster": "表型聚类",
                "rd.clusterWeight": "病例责任度",
                "rd.clusterMembers": "成员疾病",
                "rd.clusterSymptoms": "簇代表症状",
                "rd.clusterDiseases": "同簇疾病",
                "rd.clusterHint": "聚类是描述性的：它解释为什么多个假设同时合理，并不是疾病分类学。",
                "rd.similarCases": "相似教学病例",
                "rd.similarity": "相似度",
                "rd.shared": "个共同症状",
                "rd.reference": "参考标签",
                "rd.noCases": "本地病例库中没有找到相似病例。",
                "rd.knowledge": "检索到的知识片段",
                "rd.candidatesShort": "个候选",
                "rd.band": "证据强度",
                "rd.band_stronger": "相对支持较强",
                "rd.band_moderate": "中等支持",
                "rd.band_weak": "较弱 / 不确定",
                "rd.needSymptom": "请先选择或描述一个症状。",
                "rd.loadError": "请求失败，请检查后端后重试。",
                // ↓ 疾病库。
                "rd.libraryTitle": "罕见病知识库",
                "rd.librarySub": "检索整理好的罕见病知识库。每个条目列出遗传方式、患病率、症状频率、相似疾病与相关教学病例。",
                "rd.diseases": "疾病",
                "rd.searchDiseases": "搜索名称、基因或遗传方式……",
                "rd.noDisease": "没有匹配的疾病。",
                "rd.selectDisease": "选择疾病",
                "rd.selectDiseaseText": "点击左侧条目查看表型画像与相关病例。",
                "rd.onset": "起病",
                "rd.symptomProfile": "症状画像",
                "rd.symptom": "症状",
                "rd.frequency": "频率",
                "rd.probabilityShort": "P(症状 | 疾病)",
                "rd.similarDiseases": "相似疾病",
                "rd.relatedCases": "相关教学病例",
                "rd.useInDiagnosis": "带入诊断控制台",
                // ↓ 表型地图。
                "rd.mapTitle": "表型地图",
                "rd.mapSub": "对疾病表型向量做 EM / 高斯混合聚类，并用 PCA 投影到二维。可以观察哪些疾病共享症状模式。",
                "rd.phenotypeSpace": "表型空间",
                "rd.mapHint": "点击疾病点查看详情；点击簇卡片可以高亮该簇成员。",
                "rd.clusterList": "聚类列表",
                "rd.allClusters": "显示全部",
                "rd.gmmCard": "GMM 模型卡片",
                "rd.gmmComponents": "分量数",
                "rd.gmmIterations": "EM 迭代次数",
                "rd.gmmLoglik": "最终对数似然",
                "rd.pcaVariance": "前两主成分方差",
                "rd.gmmNote": "聚类描述的是教学知识库中的症状模式，不是临床分类，也不代表共同机制。",
                // ↓ 历史。
                "rd.historyTitle": "分析历史",
                "rd.historySub": "每次分析都保存在本机。打开记录可复查排序假设、不确定性与红旗，或导出医生笔记。",
                "rd.noHistory": "还没有分析记录",
                "rd.noHistoryText": "先去诊断控制台完成第一次鉴别分析。",
                "rd.patientCol": "患者",
                "rd.status": "状态",
                "rd.normal": "无红旗",
                "rd.redFlagCol": "红旗",
                "rd.view": "查看",
                "rd.deleteConfirm": "确定删除该分析会话？删除后无法恢复。",
                "rd.detailTitle": "分析详情",
            },
        },
    };
})();
