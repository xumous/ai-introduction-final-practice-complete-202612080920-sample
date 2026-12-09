/* ==========================================================================
   pages.js —— HireLoop（简历筛选与面试模拟官）的业务页面

   四个视图：
   1. Screening：选择岗位 / 载入示例 / 上传简历 / 粘贴 JD → 解析技能、匹配分、理由、技能差距；
   2. Interview：根据匹配结果或已有候选人开始自适应面试，聊天式问答、能力表、逐题反馈与最终报告；
   3. Candidates：候选人表格、详情、删除与多候选人对比；
   4. Method：算法说明与模型卡片（TF-IDF、逻辑回归、IRT、决策树、LSA 与训练指标）。

   平台能力通过 window.AIP 访问；本文件在 shell.js 之前加载，因此只在组件运行时读取 window.AIP。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与意外的全局变量。

    /* ------------------------------------------------------------------
       零、共享状态与工具函数
       ------------------------------------------------------------------ */

    // ↓ 跨视图共享状态：筛选页开始面试后，把面试 id 交给面试页；Vue.reactive 保证响应式。
    const store = Vue.reactive({
        activeInterviewId: 0, // ↓ 当前要打开的面试 id，0 表示没有。
        lastCandidateId: 0,   // ↓ 刚筛选出的候选人 id，面试页可预选。
    });

    // ↓ 从双语对象中取当前语言文本；缺失时回退英文，再回退 fallback。
    function pick(value, locale, fallback) {
        // ↓ 空对象直接返回兜底。
        if (!value) return fallback || "";
        // ↓ 优先当前语言。
        return value[locale] || value.en || fallback || "";
    }

    // ↓ 把 0-1 的概率转成整数百分比文本。
    function pct(value) {
        // ↓ 非数字按 0 处理。
        const number = Number(value) || 0;
        // ↓ 四舍五入。
        return Math.round(number * 100) + "%";
    }

    // ↓ 匹配结论的徽标样式。
    function verdictClass(verdict) {
        // ↓ 高度匹配用绿色。
        if (verdict === "strong") return "badge-success";
        // ↓ 有潜力用黄色。
        if (verdict === "potential") return "badge-warning";
        // ↓ 其余用红色。
        return "badge-danger";
    }

    // ↓ 面试等级的徽标样式。
    function levelClass(level) {
        // ↓ 强烈推荐 / 推荐用绿色。
        if (level === "strong_hire" || level === "hire") return "badge-success";
        // ↓ 待定用黄色。
        if (level === "maybe") return "badge-warning";
        // ↓ 暂不推荐用红色。
        return "badge-danger";
    }

    // ↓ 主题覆盖率的进度条颜色。
    function coverageColor(level) {
        // ↓ 覆盖良好。
        if (level === "strong") return "var(--success)";
        // ↓ 部分覆盖。
        if (level === "partial") return "var(--warning)";
        // ↓ 缺口。
        return "var(--danger)";
    }

    // ↓ 把技能对象转成当前语言名称。
    function skillName(skill, locale) {
        // ↓ 空值兜底。
        if (!skill) return "";
        // ↓ 中文优先 zh，否则 en。
        return locale === "zh" ? (skill.zh || skill.en || skill.id) : (skill.en || skill.zh || skill.id);
    }

    /* ------------------------------------------------------------------
       一、简历筛选视图
       ------------------------------------------------------------------ */
    const ScreeningView = {
        // ↓ 组件名。
        name: "HireScreening",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hl.screeningTitle') }}</h1>
            <p class="page-sub">{{ t('hl.screeningSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('hl.reset') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：输入区 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('hl.intake') }}</div>
                <span class="badge badge-accent">{{ t('hl.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('hl.role') }}</label>
                    <select class="select" v-model="roleId">
                      <option v-for="role in roles" :key="role.id" :value="role.id">{{ roleName(role) }}</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('hl.candidateName') }}</label>
                    <input class="input" v-model="name" :placeholder="t('hl.optional')" />
                  </div>
                </div>

                <div class="field">
                  <div class="between">
                    <label class="label" style="margin:0;">{{ t('hl.sample') }}</label>
                    <button class="btn btn-sm btn-ghost" @click="loadSamples" :disabled="loadingSamples">
                      <Icon name="refresh" :size="13" /> {{ t('common.refresh') }}
                    </button>
                  </div>
                  <div class="row" style="flex-wrap:wrap;">
                    <button v-for="sample in samples" :key="sample.id" class="chip" @click="useSample(sample)">
                      {{ sampleLabel(sample) }}
                    </button>
                    <span v-if="samples.length === 0" class="faint small">{{ t('hl.noSamples') }}</span>
                  </div>
                </div>

                <div class="field">
                  <div class="between">
                    <label class="label" style="margin:0;">{{ t('hl.resume') }}</label>
                    <div class="row">
                      <input ref="fileInput" type="file" accept=".txt,.md,.pdf,.docx" style="display:none;" @change="onFile" />
                      <button class="btn btn-sm btn-ghost" @click="chooseFile" :disabled="uploading">
                        <span v-if="uploading" class="btn-spinner"></span>
                        <Icon v-else name="upload" :size="14" /> {{ uploading ? t('hl.uploading') : t('hl.upload') }}
                      </button>
                    </div>
                  </div>
                  <textarea class="textarea mono" v-model="resumeText" rows="11" spellcheck="false" :placeholder="t('hl.resumePlaceholder')"></textarea>
                  <div class="hint">{{ t('hl.uploadHint') }}</div>
                </div>

                <div class="field">
                  <label class="label">{{ t('hl.jd') }}</label>
                  <textarea class="textarea" v-model="jdText" rows="5" :placeholder="t('hl.jdPlaceholder')"></textarea>
                  <div class="hint">{{ t('hl.jdHint') }}</div>
                </div>

                <div v-if="error" class="badge badge-danger" style="display:block;padding:9px 12px;margin-bottom:10px;">{{ error }}</div>

                <div class="row between">
                  <button class="btn btn-ghost" @click="parse" :disabled="!resumeText.trim() || parsing">
                    <span v-if="parsing" class="btn-spinner"></span>
                    <Icon v-else name="search" :size="15" /> {{ parsing ? t('hl.parsing') : t('hl.parse') }}
                  </button>
                  <button class="btn btn-primary" @click="score" :disabled="!resumeText.trim() || scoring">
                    <span v-if="scoring" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" /> {{ scoring ? t('hl.scoring') : t('hl.score') }}
                  </button>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.parserNote') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('hl.parserStep1') }}</li>
                  <li>{{ t('hl.parserStep2') }}</li>
                  <li>{{ t('hl.parserStep3') }}</li>
                  <li>{{ t('hl.parserStep4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：解析与匹配结果 -->
          <div class="stack">
            <div v-if="scoring && !result" class="card">
              <div class="card-body center" style="padding:42px 20px;">
                <div class="btn-spinner" style="margin:0 auto 10px;"></div>
                <div class="muted small">{{ t('hl.scoring') }}</div>
              </div>
            </div>

            <div v-if="!parsedData && !result && !scoring" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="file" :size="26" /></div>
                <div class="empty-title">{{ t('hl.emptyTitle') }}</div>
                <div class="empty-text">{{ t('hl.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">TF-IDF</span>
                  <span class="badge">Logistic regression</span>
                  <span class="badge">IRT</span>
                </div>
              </div>
            </div>

            <!-- ↓ 解析结果卡 -->
            <section v-if="parsedData" class="card">
              <div class="card-head">
                <div class="card-title">{{ t('hl.parsedTitle') }}</div>
                <span class="badge">{{ parsedData.chars }} {{ t('hl.chars') }}</span>
              </div>
              <div class="card-body">
                <div class="grid grid-3" style="gap:10px;">
                  <div class="stat-card" style="padding:12px;">
                    <div class="stat-label">{{ t('hl.years') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ parsedData.years }}</div>
                  </div>
                  <div class="stat-card" style="padding:12px;">
                    <div class="stat-label">{{ t('hl.education') }}</div>
                    <div class="stat-value" style="font-size:16px;">{{ pick(parsedData.education, locale) }}</div>
                  </div>
                  <div class="stat-card" style="padding:12px;">
                    <div class="stat-label">{{ t('hl.skillsFound') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ (parsedData.skills || []).length }}</div>
                  </div>
                </div>
                <div class="row" style="flex-wrap:wrap;margin-top:12px;">
                  <span v-for="skill in (parsedData.skills || [])" :key="skill.id" class="chip">{{ skillName(skill) }}</span>
                  <span v-if="(parsedData.skills || []).length === 0" class="faint small">{{ t('hl.noSkills') }}</span>
                </div>
                <div v-if="(parsedData.warnings || []).length" class="stack mt-8" style="gap:6px;">
                  <div v-for="(warning, index) in parsedData.warnings" :key="index" class="row" style="align-items:flex-start;">
                    <span class="badge badge-warning">{{ t('hl.warning') }}</span>
                    <span class="small muted">{{ pick(warning, locale) }}</span>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 匹配结果卡 -->
            <template v-if="result">
              <section class="card">
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('hl.fitScore') }}</div>
                      <div class="row" style="gap:10px;margin-top:4px;align-items:baseline;">
                        <span class="stat-value" style="font-size:34px;">{{ result.fit.score }}%</span>
                        <span class="badge" :class="verdictClass(result.fit.verdict)">{{ pick(result.fit.verdict_label, locale) }}</span>
                      </div>
                      <div class="faint small">{{ t('hl.probability') }} {{ pct(result.fit.probability) }} · {{ t('hl.similarity') }} {{ pct(result.fit.tfidf_similarity) }}</div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('hl.candidate') }}</div>
                      <div class="strong">{{ result.candidate_name }}</div>
                      <div class="faint small">{{ roleName(result.role) }}</div>
                    </div>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: result.fit.score + '%', background: 'var(--accent)' }"></div></div>
                  <div class="row between mt-8">
                    <span class="faint small">{{ t('hl.jdUsed') }}: {{ result.jd_used ? t('common.yes') : t('common.no') }}</span>
                    <span class="badge badge-accent">{{ result.fit.model_ready ? t('hl.modelOn') : t('hl.modelFallback') }}</span>
                  </div>
                </div>
              </section>

              <!-- ↓ 匹配理由 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('hl.reasons') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:8px;">
                    <div v-for="(reason, index) in result.fit.reasons" :key="index" class="row" style="align-items:flex-start;">
                      <span class="badge" :class="reason.impact === 'positive' ? 'badge-success' : 'badge-danger'">
                        {{ reason.impact === 'positive' ? '+' : '−' }}
                      </span>
                      <span class="small">{{ pick(reason, locale) }}</span>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 技能差距 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('hl.gapsTitle') }}</div>
                  <span class="badge" :class="result.gaps.missing_count ? 'badge-warning' : 'badge-success'">
                    {{ t('hl.missingCount') }} {{ result.gaps.missing_count }}
                  </span>
                </div>
                <div class="card-body">
                  <div class="label">{{ t('hl.missingRequired') }}</div>
                  <div class="row" style="flex-wrap:wrap;margin-bottom:10px;">
                    <span v-for="skill in result.gaps.required_missing" :key="skill.id" class="badge badge-danger">{{ skillName(skill) }}</span>
                    <span v-if="result.gaps.required_missing.length === 0" class="badge badge-success">{{ t('hl.none') }}</span>
                  </div>
                  <div class="label">{{ t('hl.missingPreferred') }}</div>
                  <div class="row" style="flex-wrap:wrap;">
                    <span v-for="skill in result.gaps.preferred_missing" :key="skill.id" class="badge badge-warning">{{ skillName(skill) }}</span>
                    <span v-if="result.gaps.preferred_missing.length === 0" class="badge badge-success">{{ t('hl.none') }}</span>
                  </div>

                  <div class="divider"></div>
                  <div class="label">{{ t('hl.topicCoverage') }}</div>
                  <div class="stack" style="gap:8px;">
                    <div v-for="topic in result.gaps.topics" :key="topic.topic">
                      <div class="between small">
                        <span>{{ pick(topic.label, locale) }}</span>
                        <span class="mono faint">{{ topic.matched }}/{{ topic.required }} · {{ Math.round(topic.coverage * 100) }}%</span>
                      </div>
                      <div class="bar" style="height:6px;"><div class="bar-fill" :style="{ width: Math.round(topic.coverage * 100) + '%', background: coverageColor(topic.level) }"></div></div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 原文证据 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('hl.evidence') }}</div></div>
                <div class="card-body">
                  <div v-if="result.evidence.length === 0" class="muted small">{{ t('hl.noEvidence') }}</div>
                  <div v-else class="stack" style="gap:10px;">
                    <div v-for="item in result.evidence" :key="item.skill_id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="between">
                          <span class="badge" :class="item.kind === 'required' ? 'badge-success' : 'badge-info'">{{ skillName(item) }}</span>
                          <span class="faint small">{{ item.kind === 'required' ? t('hl.required') : t('hl.preferred') }}</span>
                        </div>
                        <p class="faint small mono" style="margin:6px 0 0;word-break:break-word;">…{{ item.snippet }}…</p>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 开始面试 -->
              <section class="card">
                <div class="card-body between">
                  <div>
                    <div class="strong">{{ t('hl.nextStep') }}</div>
                    <div class="small muted">{{ t('hl.nextStepText') }}</div>
                  </div>
                  <button class="btn btn-primary" @click="startInterview" :disabled="starting">
                    <span v-if="starting" class="btn-spinner"></span>
                    <Icon v-else name="play" :size="15" /> {{ starting ? t('hl.starting') : t('hl.startInterview') }}
                  </button>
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
                AIP: window.AIP,          // ↓ 平台 API 引用。
                roles: [],                // ↓ 三个岗位。
                samples: [],              // ↓ 示例简历。
                roleId: "python_backend", // ↓ 默认岗位。
                name: "",                 // ↓ HR 填写的候选人姓名。
                resumeText: "",           // ↓ 简历原文。
                jdText: "",               // ↓ 可选的 JD。
                parsed: null,             // ↓ 单独解析的结果。
                result: null,             // ↓ 匹配结果（内含 parsed）。
                candidateId: 0,           // ↓ 本次匹配生成的候选人 id。
                parsing: false,           // ↓ 解析中。
                scoring: false,           // ↓ 评分中。
                uploading: false,         // ↓ 上传中。
                starting: false,          // ↓ 开始面试中。
                loadingSamples: false,    // ↓ 示例加载中。
                error: "",                // ↓ 行内错误信息。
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
            // ↓ 解析结果优先取当前解析，其次取匹配结果内的解析。
            parsedData() {
                return this.parsed || (this.result ? this.result.parsed : null);
            },
        },
        // ↓ 挂载时加载岗位与示例。
        mounted() {
            this.loadRoles();
            this.loadSamples();
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露工具函数给模板。
            pct: pct,
            verdictClass: verdictClass,
            coverageColor: coverageColor,
            skillName: skillName,
            pick: function (value) {
                return pick(value, this.locale);
            },
            // ↓ 岗位名称。
            roleName(role) {
                if (!role) return "";
                return this.locale === "zh" ? (role.title_zh || role.title_en) : (role.title_en || role.title_zh);
            },
            // ↓ 示例名称。
            sampleLabel(sample) {
                return this.locale === "zh" ? (sample.label_zh || sample.label_en) : (sample.label_en || sample.label_zh);
            },
            // ↓ 加载岗位。
            async loadRoles() {
                try {
                    const data = await window.AIP.api.get("/api/domain/hire/roles");
                    this.roles = data.items || [];
                    // ↓ 默认岗位不存在时回退第一个。
                    if (this.roles.length && !this.roles.some((role) => role.id === this.roleId)) {
                        this.roleId = this.roles[0].id;
                    }
                } catch (err) {
                    this.error = err.message;
                }
            },
            // ↓ 加载示例简历。
            async loadSamples() {
                this.loadingSamples = true;
                try {
                    const data = await window.AIP.api.get("/api/domain/hire/samples");
                    this.samples = data.items || [];
                } catch (err) {
                    this.error = err.message;
                } finally {
                    this.loadingSamples = false;
                }
            },
            // ↓ 一键填入示例。
            useSample(sample) {
                this.resumeText = sample.text || "";
                this.roleId = sample.role_id || this.roleId;
                this.name = this.locale === "zh" ? (sample.name_zh || sample.name_en) : (sample.name_en || sample.name_zh);
                this.parsed = null;
                this.result = null;
                this.candidateId = 0;
                this.error = "";
                window.AIP.toast(window.AIP.t("hl.sampleLoaded"), "info");
            },
            // ↓ 触发文件选择。
            chooseFile() {
                if (this.$refs.fileInput) this.$refs.fileInput.click();
            },
            // ↓ 上传并解析文件。
            async onFile(event) {
                const file = event.target.files && event.target.files[0];
                if (!file) return;
                this.uploading = true;
                this.error = "";
                try {
                    const uploaded = await window.AIP.api.upload(file);
                    const data = await window.AIP.api.post("/api/domain/hire/parse-resume", {stored_name: uploaded.stored_name});
                    this.parsed = data.parsed;
                    this.result = null;
                    this.candidateId = 0;
                    // ↓ 文件解析成功后把完整抽取文本放进文本框，方便 HR 修改后再评分。
                    this.resumeText = data.text || data.text_preview || this.resumeText;
                    window.AIP.toast(window.AIP.t("hl.parsedToast"), "success");
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.uploading = false;
                    event.target.value = "";
                }
            },
            // ↓ 仅解析。
            async parse() {
                if (!this.resumeText.trim()) return;
                this.parsing = true;
                this.error = "";
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/parse-resume", {text: this.resumeText});
                    this.parsed = data.parsed;
                    this.result = null;
                    this.candidateId = 0;
                    window.AIP.toast(window.AIP.t("hl.parsedToast"), "success");
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.parsing = false;
                }
            },
            // ↓ 完整匹配评分。
            async score() {
                if (!this.resumeText.trim()) {
                    window.AIP.toast(window.AIP.t("hl.needResume"), "error");
                    return;
                }
                if (this.scoring) return;
                this.scoring = true;
                this.error = "";
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/score", {
                        role_id: this.roleId,
                        text: this.resumeText,
                        jd: this.jdText,
                        name: this.name,
                    });
                    this.result = data.result;
                    this.parsed = data.result.parsed;
                    this.candidateId = data.candidate_id;
                    store.lastCandidateId = data.candidate_id;
                    window.AIP.toast(window.AIP.t("hl.scored"), "success");
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.scoring = false;
                }
            },
            // ↓ 从筛选结果直接开始面试。
            async startInterview() {
                if (this.starting) return;
                this.starting = true;
                this.error = "";
                try {
                    // ↓ 还没有候选人 id 时先评分，保证面试有候选人记录。
                    let candidateId = this.candidateId;
                    if (!candidateId) {
                        const scored = await window.AIP.api.post("/api/domain/hire/score", {
                            role_id: this.roleId,
                            text: this.resumeText,
                            jd: this.jdText,
                            name: this.name,
                        });
                        candidateId = scored.candidate_id;
                        this.candidateId = candidateId;
                    }
                    const started = await window.AIP.api.post("/api/domain/hire/interviews/start", {
                        candidate_id: candidateId,
                        role_id: this.roleId,
                        rounds: 6,
                    });
                    store.activeInterviewId = started.interview_id;
                    window.AIP.toast(window.AIP.t("hl.interviewStarted"), "success");
                    window.AIP.go("interview");
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.starting = false;
                }
            },
            // ↓ 重置全部状态。
            reset() {
                this.resumeText = "";
                this.jdText = "";
                this.name = "";
                this.parsed = null;
                this.result = null;
                this.candidateId = 0;
                this.error = "";
                this.roleId = this.roles.length ? this.roles[0].id : "python_backend";
            },
        },
    };

    /* ------------------------------------------------------------------
       二、自适应面试视图
       ------------------------------------------------------------------ */
    const InterviewView = {
        // ↓ 组件名。
        name: "HireInterview",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hl.interviewTitle') }}</h1>
            <p class="page-sub">{{ t('hl.interviewSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="newInterview" v-if="detail">
              <Icon name="plus" :size="15" /> {{ t('hl.newInterview') }}
            </button>
          </div>
        </div>

        <!-- ↓ 面试设置：没有进行中的面试时显示 -->
        <section v-if="!detail && !loading" class="card" style="max-width:760px;">
          <div class="card-head"><div class="card-title">{{ t('hl.setup') }}</div></div>
          <div class="card-body">
            <p class="muted small">{{ t('hl.setupText') }}</p>
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('hl.candidate') }}</label>
                <select class="select" v-model.number="candidateId">
                  <option :value="0">{{ t('hl.chooseCandidate') }}</option>
                  <option v-for="candidate in candidates" :key="candidate.id" :value="candidate.id">
                    {{ candidate.name }} · {{ roleName(candidate.role) }} · {{ candidate.fit_score }}%
                  </option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('hl.rounds') }}</label>
                <select class="select" v-model.number="rounds">
                  <option :value="4">4</option>
                  <option :value="6">6</option>
                  <option :value="8">8</option>
                </select>
              </div>
            </div>
            <div v-if="error" class="badge badge-danger" style="display:block;padding:9px 12px;margin-bottom:10px;">{{ error }}</div>
            <div class="row between">
              <button class="btn btn-ghost" @click="goScreening">
                <Icon name="file" :size="15" /> {{ t('hl.screenFirst') }}
              </button>
              <button class="btn btn-primary" @click="start" :disabled="starting || !candidateId">
                <span v-if="starting" class="btn-spinner"></span>
                <Icon v-else name="play" :size="15" /> {{ starting ? t('hl.starting') : t('hl.start') }}
              </button>
            </div>
            <div v-if="candidates.length === 0" class="empty" style="padding:28px 12px;">
              <div class="empty-title">{{ t('hl.noCandidates') }}</div>
              <div class="empty-text">{{ t('hl.noCandidatesText') }}</div>
            </div>
          </div>
        </section>

        <!-- ↓ 加载中 -->
        <section v-if="loading" class="card">
          <div class="card-body center" style="padding:42px;">
            <div class="btn-spinner" style="margin:0 auto 10px;"></div>
            <div class="muted small">{{ t('common.loading') }}</div>
          </div>
        </section>

        <!-- ↓ 面试主界面 -->
        <template v-if="detail && !loading">
          <div class="grid grid-3" style="margin-bottom:16px;">
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.progress') }}</div>
              <div class="stat-value" style="font-size:24px;">{{ detail.interview.rounds_done }} / {{ detail.interview.rounds_planned }}</div>
              <div class="bar mt-8"><div class="bar-fill" :style="{ width: progressPct + '%' }"></div></div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.ability') }}</div>
              <div class="stat-value" style="font-size:24px;">{{ ability.toFixed(2) }}</div>
              <div class="bar mt-8"><div class="bar-fill" :style="{ width: abilityPct + '%', background: 'var(--accent)' }"></div></div>
              <div class="stat-foot">{{ t('hl.abilityScale') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.candidate') }}</div>
              <div class="stat-value" style="font-size:18px;">{{ detail.candidate ? detail.candidate.name : '—' }}</div>
              <div class="stat-foot">{{ roleName(detail.interview.role) }} · {{ t('hl.fit') }} {{ detail.candidate ? detail.candidate.fit_score : 0 }}%</div>
            </div>
          </div>

          <div class="split">
            <!-- ↓ 左栏：聊天式问答 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ detail.interview.status === 'finished' ? t('hl.report') : t('hl.liveInterview') }}</div>
                  <span class="badge" :class="detail.interview.status === 'finished' ? 'badge-success' : 'badge-accent'">
                    {{ detail.interview.status === 'finished' ? t('hl.finished') : t('hl.active') }}
                  </span>
                </div>
                <div class="card-body">
                  <div class="chat" ref="chatBox">
                    <div v-if="messages.length === 0 && !currentQuestion" class="faint small center">{{ t('hl.chatEmpty') }}</div>

                    <!-- ↓ 已完成的轮次 -->
                    <template v-for="item in messages" :key="item.round">
                      <div class="bubble bot">
                        <div class="row" style="gap:6px;margin-bottom:6px;">
                          <span class="badge badge-accent">{{ t('hl.round') }} {{ item.round }}</span>
                          <span class="badge">{{ pick(item.question.topic_label, locale) }}</span>
                          <span class="badge">{{ t('hl.difficulty') }} {{ item.question.difficulty }}</span>
                        </div>
                        {{ locale === 'zh' ? item.question.text_zh : item.question.text_en }}
                        <div class="bubble-meta">{{ t('hl.interviewer') }}</div>
                      </div>
                      <div class="bubble user">
                        {{ item.answer }}
                        <div class="bubble-meta">{{ t('hl.you') }} · {{ t('hl.score') }} {{ item.score_pct }}%</div>
                      </div>
                      <div class="card" style="align-self:flex-start;max-width:min(86%,760px);box-shadow:none;background:var(--surface-2);">
                        <div class="card-body" style="padding:12px 14px;">
                          <div class="between" style="margin-bottom:6px;">
                            <span class="badge" :class="item.correct ? 'badge-success' : 'badge-danger'">
                              {{ item.correct ? t('hl.correct') : t('hl.needsWork') }}
                            </span>
                            <span class="mono small faint">{{ t('hl.ability') }} → {{ Number(item.ability_after).toFixed(2) }}</span>
                          </div>
                          <p class="small" style="margin:0 0 6px;">{{ locale === 'zh' ? item.feedback_zh : item.feedback_en }}</p>
                          <div class="row" style="flex-wrap:wrap;gap:5px;" v-if="(item.matched || []).length">
                            <span class="badge badge-success">{{ t('hl.matched') }}: {{ (item.matched || []).join(', ') }}</span>
                          </div>
                          <div class="row" style="flex-wrap:wrap;gap:5px;" v-if="(item.missing || []).length">
                            <span class="badge badge-warning">{{ t('hl.missingPoints') }}: {{ (item.missing || []).join(', ') }}</span>
                          </div>
                        </div>
                      </div>
                    </template>

                    <!-- ↓ 当前题目 -->
                    <div v-if="currentQuestion" class="bubble bot">
                      <div class="row" style="gap:6px;margin-bottom:6px;">
                        <span class="badge badge-accent">{{ t('hl.round') }} {{ detail.interview.rounds_done + 1 }}</span>
                        <span class="badge">{{ pick(currentQuestion.topic_label, locale) }}</span>
                        <span class="badge">{{ t('hl.difficulty') }} {{ currentQuestion.difficulty }}</span>
                      </div>
                      {{ locale === 'zh' ? currentQuestion.text_zh : currentQuestion.text_en }}
                      <div class="bubble-meta">{{ t('hl.interviewer') }}</div>
                    </div>
                  </div>

                  <!-- ↓ 输入区 -->
                  <div v-if="currentQuestion && detail.interview.status !== 'finished'">
                    <div class="composer">
                      <textarea class="textarea" v-model="answerText" rows="3" :placeholder="t('hl.answerPlaceholder')" @keydown.ctrl.enter="submit"></textarea>
                      <button class="btn btn-primary" @click="submit" :disabled="answering || !answerText.trim()">
                        <span v-if="answering" class="btn-spinner"></span>
                        <Icon v-else name="send" :size="15" />
                      </button>
                    </div>
                    <div class="between mt-8">
                      <span class="hint">{{ t('hl.answerHint') }}</span>
                      <button class="btn btn-sm btn-ghost" @click="finish" :disabled="finishing || messages.length === 0">
                        <span v-if="finishing" class="btn-spinner"></span>
                        {{ finishing ? t('hl.finishing') : t('hl.finishEarly') }}
                      </button>
                    </div>
                  </div>

                  <!-- ↓ 全部答完、等待生成报告 -->
                  <div v-if="!currentQuestion && detail.interview.status !== 'finished' && messages.length > 0" class="center mt-16">
                    <div class="muted small" style="margin-bottom:10px;">{{ t('hl.allAnswered') }}</div>
                    <button class="btn btn-primary" @click="finish" :disabled="finishing">
                      <span v-if="finishing" class="btn-spinner"></span>
                      <Icon v-else name="check" :size="15" /> {{ finishing ? t('hl.finishing') : t('hl.finish') }}
                    </button>
                  </div>
                </div>
              </section>
            </div>

            <!-- ↓ 右栏：选题解释与最终报告摘要 -->
            <div class="stack">
              <section class="card" v-if="selection && !report">
                <div class="card-head"><div class="card-title">{{ t('hl.whyQuestion') }}</div></div>
                <div class="card-body">
                  <div class="kv"><span class="faint">{{ t('hl.ability') }}</span><span class="mono">{{ Number(selection.theta).toFixed(2) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hl.band') }}</span><span class="mono">{{ selection.band }} / 3</span></div>
                  <div class="kv"><span class="faint">{{ t('hl.information') }}</span><span class="mono">{{ Number(selection.info).toFixed(3) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hl.pool') }}</span><span class="mono">{{ selection.pool_size }}</span></div>
                  <div class="divider"></div>
                  <p class="hint" style="margin:0;">{{ locale === 'zh' ? selection.reason_zh : selection.reason_en }}</p>
                </div>
              </section>

              <section class="card" v-if="report">
                <div class="card-head">
                  <div class="card-title">{{ t('hl.report') }}</div>
                  <span class="badge" :class="levelClass(report.level)">{{ pick(report.level_label, locale) }}</span>
                </div>
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('hl.overall') }}</div>
                      <div class="stat-value" style="font-size:34px;">{{ report.score }}<span class="faint" style="font-size:16px;"> / 100</span></div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('hl.ability') }}</div>
                      <div class="stat-value" style="font-size:22px;">{{ report.ability }}</div>
                    </div>
                  </div>
                  <p class="small muted mt-8">{{ pick(report.summary, locale) }}</p>
                  <div class="grid grid-2 mt-8" style="gap:8px;">
                    <div class="stat-card" style="padding:10px;">
                      <div class="stat-label">{{ t('hl.answerAvg') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ pct(report.answer_avg) }}</div>
                    </div>
                    <div class="stat-card" style="padding:10px;">
                      <div class="stat-label">{{ t('hl.correctRate') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ pct(report.correct_rate) }}</div>
                    </div>
                  </div>
                  <div class="label mt-16">{{ t('hl.recommendation') }}</div>
                  <p class="small" style="margin:0;">{{ pick(report.recommendation, locale) }}</p>
                </div>
              </section>

              <section class="card" v-if="report">
                <div class="card-head"><div class="card-title">{{ t('hl.topicBreakdown') }}</div></div>
                <div class="card-body">
                  <div class="table-wrap">
                    <table class="table">
                      <thead>
                        <tr>
                          <th>{{ t('hl.topic') }}</th>
                          <th>{{ t('hl.asked') }}</th>
                          <th>{{ t('hl.correctCount') }}</th>
                          <th>{{ t('hl.avgScore') }}</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="topic in report.topics" :key="topic.topic">
                          <td>{{ pick(topic.label, locale) }}</td>
                          <td class="mono">{{ topic.asked }}</td>
                          <td class="mono">{{ topic.correct }}</td>
                          <td class="mono">{{ Math.round(topic.avg_score * 100) }}%</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div class="divider"></div>
                  <div class="label">{{ t('hl.strengths') }}</div>
                  <div class="row" style="flex-wrap:wrap;">
                    <span v-for="item in report.strengths" :key="item.topic" class="badge badge-success">{{ pick(item.label, locale) }}</span>
                    <span v-if="report.strengths.length === 0" class="faint small">{{ t('hl.none') }}</span>
                  </div>
                  <div class="label mt-8">{{ t('hl.weaknesses') }}</div>
                  <div class="row" style="flex-wrap:wrap;">
                    <span v-for="item in report.gaps" :key="item.topic" class="badge badge-warning">{{ pick(item.label, locale) }}</span>
                    <span v-if="report.gaps.length === 0" class="badge badge-success">{{ t('hl.noGaps') }}</span>
                  </div>
                  <div class="divider"></div>
                  <div class="label">{{ t('hl.studyNote') }}</div>
                  <p class="small muted" style="margin:0;">{{ pick(report.study_note, locale) }}</p>
                </div>
              </section>

              <section class="card" v-if="report && report.fit_reasons.length">
                <div class="card-head"><div class="card-title">{{ t('hl.fitReasons') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:6px;">
                    <div v-for="(reason, index) in report.fit_reasons" :key="index" class="small muted">• {{ pick(reason, locale) }}</div>
                  </div>
                </div>
              </section>
            </div>
          </div>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,       // ↓ 平台 API。
                detail: null,          // ↓ 面试详情。
                messages: [],          // ↓ 已答轮次。
                currentQuestion: null, // ↓ 当前题目。
                report: null,          // ↓ 最终报告。
                ability: 0,            // ↓ 当前能力 theta。
                abilityPct: 50,        // ↓ 能力条百分比。
                selection: null,       // ↓ 最近一次选题解释。
                answerText: "",        // ↓ 输入框内容。
                candidates: [],        // ↓ 候选人列表。
                candidateId: 0,        // ↓ 设置页选中的候选人。
                rounds: 6,             // ↓ 计划轮数。
                loading: false,        // ↓ 加载中。
                starting: false,       // ↓ 开始中。
                answering: false,      // ↓ 提交中。
                finishing: false,      // ↓ 生成报告中。
                error: "",             // ↓ 错误信息。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 进度百分比。
            progressPct() {
                if (!this.detail) return 0;
                const planned = this.detail.interview.rounds_planned || 1;
                return Math.min(100, Math.round((this.messages.length / planned) * 100));
            },
        },
        // ↓ 挂载：读取共享面试 id，没有则加载设置数据。
        mounted() {
            this.loadCandidates();
            if (store.activeInterviewId) {
                this.loadInterview(store.activeInterviewId);
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 工具函数。
            pct: pct,
            levelClass: levelClass,
            skillName: skillName,
            pick: function (value) {
                return pick(value, this.locale);
            },
            // ↓ 岗位名称。
            roleName(role) {
                if (!role) return "";
                return this.locale === "zh" ? (role.title_zh || role.title_en) : (role.title_en || role.title_zh);
            },
            // ↓ 加载候选人下拉。
            async loadCandidates() {
                try {
                    const data = await window.AIP.api.get("/api/domain/hire/candidates");
                    this.candidates = data.items || [];
                    // ↓ 有最近筛选的候选人时预选，减少重复操作。
                    if (!this.candidateId && store.lastCandidateId) {
                        if (this.candidates.some((item) => item.id === store.lastCandidateId)) {
                            this.candidateId = store.lastCandidateId;
                        }
                    }
                } catch (err) {
                    this.error = err.message;
                }
            },
            // ↓ 返回筛选页。
            goScreening() {
                window.AIP.go("screening");
            },
            // ↓ 新面试：清空当前。
            newInterview() {
                store.activeInterviewId = 0;
                this.detail = null;
                this.messages = [];
                this.currentQuestion = null;
                this.report = null;
                this.selection = null;
                this.answerText = "";
                this.error = "";
                this.loadCandidates();
            },
            // ↓ 开始面试。
            async start() {
                if (!this.candidateId || this.starting) return;
                this.starting = true;
                this.error = "";
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/interviews/start", {
                        candidate_id: this.candidateId,
                        rounds: this.rounds
                    });
                    store.activeInterviewId = data.interview_id;
                    await this.loadInterview(data.interview_id);
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.starting = false;
                }
            },
            // ↓ 加载面试详情：恢复问答记录，必要时自动取下一题。
            async loadInterview(interviewId) {
                this.loading = true;
                this.error = "";
                try {
                    const data = await window.AIP.api.get("/api/domain/hire/interviews/" + interviewId);
                    this.detail = data;
                    this.messages = data.rounds || [];
                    this.currentQuestion = data.current_question;
                    this.ability = Number(data.interview.ability) || 0;
                    this.abilityPct = Number(data.ability_pct) || 50;
                    this.report = data.interview.report && data.interview.report.score !== undefined ? data.interview.report : null;
                    this.selection = null;
                    // ↓ 面试仍在进行、当前没有题目时自动请求下一题。
                    if (!this.report && !this.currentQuestion && data.interview.rounds_done < data.interview.rounds_planned) {
                        await this.next();
                    }
                    this.scrollChat();
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.loading = false;
                }
            },
            // ↓ 请求下一题。
            async next() {
                if (!this.detail) return;
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/interviews/" + this.detail.interview.id + "/next", {});
                    if (data.done) {
                        this.currentQuestion = null;
                        if (!this.report && this.messages.length > 0) {
                            await this.finish();
                        }
                        return;
                    }
                    this.currentQuestion = data.question;
                    this.ability = Number(data.ability) || this.ability;
                    this.abilityPct = Number(data.ability_pct) || this.abilityPct;
                    this.selection = data.selection || null;
                    this.scrollChat();
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 提交回答。
            async submit() {
                if (!this.currentQuestion || !this.answerText.trim() || this.answering) return;
                this.answering = true;
                this.error = "";
                const answer = this.answerText.trim();
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/interviews/" + this.detail.interview.id + "/answer", {
                        question_id: this.currentQuestion.id,
                        answer: answer,
                    });
                    // ↓ 追加到聊天记录；结构与后端 rounds 保持一致。
                    this.messages.push({
                        round: data.round,
                        question: data.question,
                        answer: answer,
                        score: data.score.score,
                        score_pct: data.score.score_pct,
                        correct: data.score.correct,
                        matched: data.score.matched,
                        missing: data.score.missing,
                        feedback_en: data.score.feedback_en,
                        feedback_zh: data.score.feedback_zh,
                        ability_after: data.ability.theta,
                    });
                    this.answerText = "";
                    this.detail.interview.rounds_done = data.rounds_done;
                    this.ability = Number(data.ability.theta);
                    this.abilityPct = Number(data.ability.pct);
                    this.currentQuestion = null;
                    this.scrollChat();
                    // ↓ 达到计划轮数时自动生成报告。
                    if (data.done) {
                        await this.finish();
                    } else {
                        await this.next();
                    }
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.answering = false;
                }
            },
            // ↓ 生成最终报告。
            async finish() {
                if (!this.detail || this.finishing) return;
                this.finishing = true;
                this.error = "";
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/interviews/" + this.detail.interview.id + "/finish", {});
                    this.report = data.report;
                    this.detail.interview = data.interview;
                    this.detail.interview.status = "finished";
                    this.currentQuestion = null;
                    window.AIP.toast(window.AIP.t("hl.reportReady"), "success");
                    this.scrollChat();
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.finishing = false;
                }
            },
            // ↓ 聊天窗口滚动到底部。
            scrollChat() {
                this.$nextTick(() => {
                    const box = this.$refs.chatBox;
                    if (box) box.scrollTop = box.scrollHeight;
                });
            },
        },
    };

    /* ------------------------------------------------------------------
       三、候选人视图
       ------------------------------------------------------------------ */
    const CandidatesView = {
        // ↓ 组件名。
        name: "HireCandidates",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hl.candidatesTitle') }}</h1>
            <p class="page-sub">{{ t('hl.candidatesSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-primary" @click="compareSelected" :disabled="selected.length < 2 || comparing">
              <span v-if="comparing" class="btn-spinner"></span>
              <Icon v-else name="chart" :size="15" /> {{ t('hl.compare') }} ({{ selected.length }})
            </button>
          </div>
        </div>

        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('hl.totalCandidates') }}</div>
            <div class="stat-value">{{ stats.candidates }}</div>
            <div class="stat-foot">{{ t('hl.weak') }} / {{ t('hl.potential') }} / {{ t('hl.strong') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('hl.avgFit') }}</div>
            <div class="stat-value">{{ stats.avg_fit }}%</div>
            <div class="stat-foot">{{ t('hl.acrossRoles') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('hl.interviews') }}</div>
            <div class="stat-value">{{ stats.interviews }}</div>
            <div class="stat-foot">{{ stats.finished_interviews }} {{ t('hl.finished') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('hl.avgReport') }}</div>
            <div class="stat-value">{{ stats.avg_report }}</div>
            <div class="stat-foot">{{ t('hl.finalScore') }}</div>
          </div>
        </div>

        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="table-empty" style="color:var(--danger);">{{ error }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="users" /></div>
              <div class="empty-title">{{ t('hl.noCandidates') }}</div>
              <div class="empty-text">{{ t('hl.noCandidatesText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th style="width:36px;">
                      <input type="checkbox" :checked="allSelected" @change="toggleAll" />
                    </th>
                    <th>{{ t('hl.name') }}</th>
                    <th>{{ t('hl.role') }}</th>
                    <th>{{ t('hl.fit') }}</th>
                    <th>{{ t('hl.verdict') }}</th>
                    <th>{{ t('hl.interviewScore') }}</th>
                    <th>{{ t('hl.created') }}</th>
                    <th class="right">{{ t('hl.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td><input type="checkbox" :checked="selected.indexOf(item.id) >= 0" @change="toggle(item.id)" /></td>
                    <td class="strong">{{ item.name }}</td>
                    <td class="small">{{ roleName(item.role) }}</td>
                    <td>
                      <div class="row" style="gap:6px;">
                        <span class="mono small">{{ item.fit_score }}%</span>
                        <div class="bar" style="height:5px;width:64px;"><div class="bar-fill" :style="{ width: item.fit_score + '%' }"></div></div>
                      </div>
                    </td>
                    <td><span class="badge" :class="verdictClass(item.verdict)">{{ pick(item.verdict_label, locale) }}</span></td>
                    <td>
                      <span v-if="item.interview" class="row" style="gap:6px;">
                        <span class="mono small">{{ item.interview.score }}</span>
                        <span class="badge" :class="levelClass(item.interview.level)">{{ pick(item.interview.level_label, locale) }}</span>
                      </span>
                      <span v-else class="faint small">{{ t('hl.noInterview') }}</span>
                    </td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="openDetail(item)">{{ t('hl.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 对比面板 -->
        <section class="card mt-16" v-if="compare">
          <div class="card-head">
            <div class="card-title">{{ t('hl.compareTitle') }}</div>
            <button class="btn btn-sm btn-ghost" @click="closeCompare"><Icon name="x" :size="14" /> {{ t('common.close') }}</button>
          </div>
          <div class="card-body">
            <div class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('hl.metric') }}</th>
                    <th v-for="item in compare.items" :key="item.candidate_id">
                      <span>{{ item.name }}</span>
                      <span v-if="compare.best.overall === item.candidate_id" class="badge badge-success" style="margin-left:6px;">{{ t('hl.bestOverall') }}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>{{ t('hl.fitScore') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id" :class="compare.best.fit === item.candidate_id ? 'strong' : ''">{{ item.fit_score }}%</td>
                  </tr>
                  <tr>
                    <td>{{ t('hl.finalScore') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id" :class="compare.best.interview === item.candidate_id ? 'strong' : ''">
                      {{ item.final_score === null || item.final_score === undefined ? '—' : item.final_score }}
                    </td>
                  </tr>
                  <tr>
                    <td>{{ t('hl.ability') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id" :class="compare.best.ability === item.candidate_id ? 'strong' : ''">
                      {{ item.ability === null || item.ability === undefined ? '—' : item.ability }}
                    </td>
                  </tr>
                  <tr>
                    <td>{{ t('hl.answerAvg') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id">{{ item.answer_avg === null || item.answer_avg === undefined ? '—' : pct(item.answer_avg) }}</td>
                  </tr>
                  <tr>
                    <td>{{ t('hl.correctRate') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id">{{ item.correct_rate === null || item.correct_rate === undefined ? '—' : pct(item.correct_rate) }}</td>
                  </tr>
                  <tr>
                    <td>{{ t('hl.roundsDone') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id">{{ item.rounds }}</td>
                  </tr>
                  <tr>
                    <td>{{ t('hl.verdict') }}</td>
                    <td v-for="item in compare.items" :key="item.candidate_id">
                      <span class="badge" :class="verdictClass(item.verdict)">{{ pick(item.verdict_label, locale) }}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div ref="compareChart" class="chart mt-16"></div>
            <div v-if="compare.items.some((item) => item.gaps && item.gaps.length)" class="mt-16">
              <div class="label">{{ t('hl.gapsTitle') }}</div>
              <div class="stack" style="gap:6px;">
                <div v-for="item in compare.items" :key="item.candidate_id" class="row" style="flex-wrap:wrap;">
                  <span class="badge">{{ item.name }}</span>
                  <span v-for="skill in item.gaps" :key="skill.id" class="badge badge-danger">{{ skillName(skill) }}</span>
                  <span v-if="!item.gaps || item.gaps.length === 0" class="faint small">{{ t('hl.none') }}</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 候选人详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail.candidate.name }} · {{ roleName(detail.candidate.role) }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="grid grid-3" style="gap:8px;">
                    <div class="stat-card" style="padding:10px;">
                      <div class="stat-label">{{ t('hl.fit') }}</div>
                      <div class="stat-value" style="font-size:20px;">{{ detail.candidate.fit_score }}%</div>
                    </div>
                    <div class="stat-card" style="padding:10px;">
                      <div class="stat-label">{{ t('hl.years') }}</div>
                      <div class="stat-value" style="font-size:20px;">{{ detail.candidate.parsed.years }}</div>
                    </div>
                    <div class="stat-card" style="padding:10px;">
                      <div class="stat-label">{{ t('hl.education') }}</div>
                      <div class="stat-value" style="font-size:15px;">{{ pick(detail.candidate.parsed.education, locale) }}</div>
                    </div>
                  </div>
                  <div class="label mt-16">{{ t('hl.skillsFound') }}</div>
                  <div class="row" style="flex-wrap:wrap;">
                    <span v-for="skill in (detail.candidate.parsed.skills || [])" :key="skill.id" class="chip">{{ skillName(skill) }}</span>
                  </div>
                  <div class="label mt-16">{{ t('hl.gapsTitle') }}</div>
                  <div class="row" style="flex-wrap:wrap;">
                    <span v-for="skill in (detail.candidate.gaps.required_missing || [])" :key="skill.id" class="badge badge-danger">{{ skillName(skill) }}</span>
                    <span v-if="(detail.candidate.gaps.required_missing || []).length === 0" class="badge badge-success">{{ t('hl.none') }}</span>
                  </div>
                  <div class="label mt-16">{{ t('hl.resumePreview') }}</div>
                  <pre class="code" style="max-height:260px;overflow:auto;">{{ previewText }}</pre>
                </div>
                <div>
                  <div class="label">{{ t('hl.reasons') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="(reason, index) in (detail.candidate.fit.reasons || [])" :key="index" class="small muted">• {{ pick(reason, locale) }}</div>
                  </div>
                  <div class="label mt-16">{{ t('hl.interviewHistory') }}</div>
                  <div v-if="detail.interviews.length === 0" class="faint small">{{ t('hl.noInterview') }}</div>
                  <div v-else class="stack" style="gap:8px;">
                    <div v-for="item in detail.interviews" :key="item.id" class="card" style="box-shadow:none;">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="between">
                          <span class="badge" :class="item.status === 'finished' ? 'badge-success' : 'badge-warning'">{{ item.status }}</span>
                          <span class="mono small">{{ item.rounds_done }}/{{ item.rounds_planned }}</span>
                        </div>
                        <div class="row between mt-8">
                          <span class="faint small">{{ fmtDate(item.created_at) }}</span>
                          <span v-if="item.score !== null && item.score !== undefined" class="strong">{{ item.score }} · {{ pick(item.level_label, locale) }}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
              <button class="btn btn-primary" @click="interviewCandidate(detail.candidate)" :disabled="startingInterview">
                <span v-if="startingInterview" class="btn-spinner"></span>
                <Icon v-else name="play" :size="15" /> {{ t('hl.startInterview') }}
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,        // ↓ 平台 API。
                items: [],              // ↓ 候选人列表。
                stats: null,            // ↓ 顶部统计。
                loading: false,         // ↓ 加载中。
                error: "",              // ↓ 错误信息。
                selected: [],           // ↓ 勾选的候选人 id。
                detail: null,           // ↓ 详情弹窗数据。
                compare: null,          // ↓ 对比结果。
                comparing: false,       // ↓ 对比请求中。
                startingInterview: false, // ↓ 从详情开始面试中。
                chart: null,            // ↓ 对比图表实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 是否全选。
            allSelected() {
                return this.items.length > 0 && this.selected.length === this.items.length;
            },
            // ↓ 简历预览：截取前 1500 字，避免弹窗过长。
            previewText() {
                if (!this.detail) return "";
                return (this.detail.resume_text || "").slice(0, 1500);
            },
        },
        // ↓ 挂载：加载列表与统计。
        mounted() {
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            pct: pct,
            verdictClass: verdictClass,
            levelClass: levelClass,
            skillName: skillName,
            pick: function (value) {
                return pick(value, this.locale);
            },
            // ↓ 复用平台日期格式化。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 岗位名称。
            roleName(role) {
                if (!role) return "";
                return this.locale === "zh" ? (role.title_zh || role.title_en) : (role.title_en || role.title_zh);
            },
            // ↓ 加载列表与统计。
            async load() {
                this.loading = true;
                this.error = "";
                try {
                    const [list, stats] = await Promise.all([
                        window.AIP.api.get("/api/domain/hire/candidates"),
                        window.AIP.api.get("/api/domain/hire/stats"),
                    ]);
                    this.items = list.items || [];
                    this.stats = stats;
                    // ↓ 清理已经不在列表中的勾选 id。
                    this.selected = this.selected.filter((id) => this.items.some((item) => item.id === id));
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.loading = false;
                }
            },
            // ↓ 勾选 / 取消。
            toggle(id) {
                const index = this.selected.indexOf(id);
                if (index >= 0) this.selected.splice(index, 1);
                else this.selected.push(id);
            },
            // ↓ 全选 / 全不选。
            toggleAll() {
                this.selected = this.allSelected ? [] : this.items.map((item) => item.id);
            },
            // ↓ 打开详情。
            async openDetail(item) {
                try {
                    this.detail = await window.AIP.api.get("/api/domain/hire/candidates/" + item.id);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                this.detail = null;
            },
            // ↓ 从详情直接开始面试。
            async interviewCandidate(candidate) {
                if (this.startingInterview) return;
                this.startingInterview = true;
                try {
                    const data = await window.AIP.api.post("/api/domain/hire/interviews/start", {
                        candidate_id: candidate.id,
                        rounds: 6
                    });
                    store.activeInterviewId = data.interview_id;
                    this.detail = null;
                    window.AIP.go("interview");
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.startingInterview = false;
                }
            },
            // ↓ 删除候选人。
            async remove(item) {
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("hl.deleteConfirm"), true);
                if (!ok) return;
                try {
                    await window.AIP.api.del("/api/domain/hire/candidates/" + item.id);
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    this.load();
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 对比选中候选人。
            async compareSelected() {
                if (this.selected.length < 2) {
                    window.AIP.toast(window.AIP.t("hl.selectTwo"), "info");
                    return;
                }
                this.comparing = true;
                try {
                    this.compare = await window.AIP.api.post("/api/domain/hire/compare", {ids: this.selected.slice(0, 6)});
                    this.$nextTick(this.renderCompare);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.comparing = false;
                }
            },
            // ↓ 关闭对比。
            closeCompare() {
                this.compare = null;
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 渲染对比柱状图。
            renderCompare() {
                if (!this.compare || !this.$refs.compareChart) return;
                const items = this.compare.items;
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {
                        data: [this.t("hl.fitScore"), this.t("hl.finalScore"), this.t("hl.abilityPct")],
                        bottom: 0,
                        textStyle: {fontSize: 11}
                    },
                    grid: {left: 40, right: 16, top: 24, bottom: 46},
                    xAxis: {type: "category", data: items.map((item) => item.name), axisLabel: {fontSize: 11}},
                    yAxis: {type: "value", max: 100, axisLabel: {fontSize: 11}},
                    series: [
                        {
                            name: this.t("hl.fitScore"),
                            type: "bar",
                            data: items.map((item) => item.fit_score),
                            itemStyle: {color: window.AIP.accent()}
                        },
                        {
                            name: this.t("hl.finalScore"),
                            type: "bar",
                            data: items.map((item) => (item.final_score === null || item.final_score === undefined ? 0 : item.final_score)),
                            itemStyle: {color: "#0ea5e9"}
                        },
                        {
                            name: this.t("hl.abilityPct"),
                            type: "bar",
                            data: items.map((item) => (item.ability_pct === null || item.ability_pct === undefined ? 0 : item.ability_pct)),
                            itemStyle: {color: "#f59e0b"}
                        },
                    ],
                };
                if (this.chart) this.chart.dispose();
                this.chart = window.AIP.chart(this.$refs.compareChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、方法 / 关于视图
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "HireMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hl.methodTitle') }}</h1>
            <p class="page-sub">{{ t('hl.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="card-body center" style="padding:40px;"><div class="btn-spinner" style="margin:0 auto 10px;"></div>{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card"><div class="card-body"><span class="badge badge-danger">{{ error }}</span></div></div>

        <template v-if="model && !loading">
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.metricFitAcc') }}</div>
              <div class="stat-value">{{ pct(metrics.accuracy) }}</div>
              <div class="stat-foot">{{ model.fit.metrics.test_samples }} {{ t('hl.testSamples') }} · AUC {{ metrics.auc }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.metricIrt') }}</div>
              <div class="stat-value">{{ model.irt.metrics.b_rmse }}</div>
              <div class="stat-foot">RMSE · a {{ model.irt.metrics.a_rmse }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.metricAbility') }}</div>
              <div class="stat-value">{{ model.irt.metrics.correlation }}</div>
              <div class="stat-foot">{{ t('hl.correlation') }} · RMSE {{ model.irt.metrics.rmse }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('hl.metricRoute') }}</div>
              <div class="stat-value">{{ pct(model.routing.accuracy) }}</div>
              <div class="stat-foot">{{ t('hl.treeAccuracy') }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.cardTfidf') }}</div><span class="badge badge-accent">TF-IDF</span></div>
              <div class="card-body">
                <p class="small muted">{{ t('hl.tfidfText') }}</p>
                <div class="kv"><span class="faint">{{ t('hl.vocabulary') }}</span><span class="mono">{{ model.fit.tfidf_vocab }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.features') }}</span><span class="mono">{{ model.fit.features.length }}</span></div>
                <pre class="code mt-8">cos(q, d) = q · d / (|q| · |d|)</pre>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.cardLogistic') }}</div><span class="badge badge-accent">Logistic</span></div>
              <div class="card-body">
                <p class="small muted">{{ t('hl.logisticText') }}</p>
                <div class="kv"><span class="faint">{{ t('hl.samples') }}</span><span class="mono">{{ model.fit.samples }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.precision') }}</span><span class="mono">{{ pct(metrics.precision) }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.recall') }}</span><span class="mono">{{ pct(metrics.recall) }}</span></div>
                <pre class="code mt-8">p(y=1|x) = sigmoid(w · x + b)</pre>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.cardIrt') }}</div><span class="badge badge-accent">IRT</span></div>
              <div class="card-body">
                <p class="small muted">{{ t('hl.irtText') }}</p>
                <div class="kv"><span class="faint">{{ t('hl.questionsCalibrated') }}</span><span class="mono">{{ model.irt.questions_calibrated }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.gridPoints') }}</span><span class="mono">{{ model.irt.grid_points }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.prior') }}</span><span class="mono">N({{ t('hl.fitPrior') }}, {{ model.irt.prior_sd }})</span></div>
                <pre class="code mt-8">p = sigmoid(a (theta - b))</pre>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.cardRouting') }}</div><span class="badge badge-accent">CART + LSA</span></div>
              <div class="card-body">
                <p class="small muted">{{ t('hl.routingText') }}</p>
                <div class="kv"><span class="faint">{{ t('hl.treeAccuracy') }}</span><span class="mono">{{ pct(model.routing.accuracy) }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.lsaComponents') }}</span><span class="mono">{{ model.answer_scoring.lsa_components }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.referenceDocs') }}</span><span class="mono">{{ model.answer_scoring.reference_documents }}</span></div>
                <pre class="code mt-8">info(theta) = a² · p · (1 - p)</pre>
              </div>
            </section>
          </div>

          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.featureWeights') }}</div></div>
              <div class="card-body">
                <div ref="weightChart" class="chart"></div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hl.difficultyDist') }}</div></div>
              <div class="card-body">
                <div ref="difficultyChart" class="chart"></div>
                <div class="kv mt-8"><span class="faint">{{ t('hl.questionBank') }}</span><span class="mono">{{ model.questions.total }} {{ t('hl.questions') }}</span></div>
                <div class="kv"><span class="faint">{{ t('hl.corpus') }}</span><span class="mono">{{ model.corpus_documents }} {{ t('hl.documents') }}</span></div>
              </div>
            </section>
          </div>

          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('hl.limitations') }}</div></div>
            <div class="card-body">
              <ul class="muted small" style="padding-left:18px;margin:0;">
                <li>{{ t('hl.limit1') }}</li>
                <li>{{ t('hl.limit2') }}</li>
                <li>{{ t('hl.limit3') }}</li>
                <li>{{ t('hl.limit4') }}</li>
              </ul>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,   // ↓ 平台 API。
                model: null,       // ↓ 模型卡片。
                loading: false,    // ↓ 加载中。
                error: "",         // ↓ 错误信息。
                weightChart: null, // ↓ 特征权重图。
                difficultyChart: null, // ↓ 难度分布图。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 匹配模型指标兜底。
            metrics() {
                return (this.model && this.model.fit.metrics) || {};
            },
        },
        // ↓ 挂载。
        mounted() {
            this.load();
        },
        // ↓ 卸载时销毁图表。
        beforeUnmount() {
            if (this.weightChart) this.weightChart.dispose();
            if (this.difficultyChart) this.difficultyChart.dispose();
        },
        // ↓ 方法。
        methods: {
            pct: pct,
            // ↓ 加载模型卡片。
            async load() {
                this.loading = true;
                this.error = "";
                try {
                    this.model = await window.AIP.api.get("/api/domain/hire/model");
                    this.$nextTick(() => {
                        this.renderWeights();
                        this.renderDifficulty();
                    });
                } catch (err) {
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.loading = false;
                }
            },
            // ↓ 特征权重柱状图：逻辑回归类别 1 的系数。
            renderWeights() {
                if (!this.model || !this.$refs.weightChart) return;
                const features = this.model.fit.features || [];
                const coefs = this.model.fit.coefficients || [];
                const values = features.map((name, index) => (coefs[index] ? Number(coefs[index][1]) : 0));
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    grid: {left: 130, right: 24, top: 16, bottom: 24},
                    xAxis: {type: "value", axisLabel: {fontSize: 10}},
                    yAxis: {type: "category", data: features, axisLabel: {fontSize: 10}},
                    series: [{type: "bar", data: values, itemStyle: {color: window.AIP.accent()}}],
                };
                if (this.weightChart) this.weightChart.dispose();
                this.weightChart = window.AIP.chart(this.$refs.weightChart, option);
            },
            // ↓ 题目难度分布柱状图。
            renderDifficulty() {
                if (!this.model || !this.$refs.difficultyChart) return;
                const byDifficulty = this.model.questions.by_difficulty || {};
                const labels = ["1", "2", "3", "4", "5"];
                const values = labels.map((key) => Number(byDifficulty[key] || 0));
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    grid: {left: 40, right: 20, top: 16, bottom: 30},
                    xAxis: {type: "category", data: labels, axisLabel: {fontSize: 11}},
                    yAxis: {type: "value", minInterval: 1, axisLabel: {fontSize: 10}},
                    series: [{type: "bar", data: values, itemStyle: {color: "#f59e0b"}}],
                };
                if (this.difficultyChart) this.difficultyChart.dispose();
                this.difficultyChart = window.AIP.chart(this.$refs.difficultyChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入简历筛选。
        home: "screening",
        // ↓ 侧边栏视图。
        views: [
            {
                key: "screening",
                icon: "file",
                label: {en: "Screening", zh: "简历筛选"},
                roles: ["user", "admin"],
                component: ScreeningView
            },
            {
                key: "interview",
                icon: "message",
                label: {en: "Interview", zh: "模拟面试"},
                roles: ["user", "admin"],
                component: InterviewView
            },
            {
                key: "candidates",
                icon: "users",
                label: {en: "Candidates", zh: "候选人"},
                roles: ["user", "admin"],
                component: CandidatesView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & model", zh: "方法与模型"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案。
        i18n: {
            en: {
                "hl.screeningTitle": "Resume screening",
                "hl.screeningSub": "Paste a resume and an optional job description. The model parses skills, scores job fit and explains every gap.",
                "hl.screening": "Screening",
                "hl.interview": "Interview",
                "hl.candidates": "Candidates",
                "hl.method": "Method",
                "hl.intake": "Resume intake",
                "hl.offline": "Offline model",
                "hl.role": "Target role",
                "hl.candidateName": "Candidate name",
                "hl.optional": "Optional; the parser guesses it",
                "hl.sample": "Load a sample",
                "hl.noSamples": "No sample resumes available.",
                "hl.resume": "Resume text",
                "hl.resumePlaceholder": "Paste the full resume here. Skills, years, education and project bullets all help the parser.",
                "hl.upload": "Upload file",
                "hl.uploading": "Reading file…",
                "hl.uploadHint": "PDF, DOCX, TXT and Markdown are accepted. Scanned image-only PDFs cannot be read; paste the text instead.",
                "hl.jd": "Job description (optional)",
                "hl.jdPlaceholder": "Paste the JD to make the score follow this specific opening. Skills mentioned in the JD are added to the required list.",
                "hl.jdHint": "With a JD longer than 40 characters, TF-IDF compares the resume against the JD instead of the built-in role profile.",
                "hl.parse": "Parse resume",
                "hl.parsing": "Parsing…",
                "hl.score": "Score fit",
                "hl.scoring": "Scoring…",
                "hl.reset": "Reset",
                "hl.parserNote": "How parsing works",
                "hl.parserStep1": "Match a bilingual skill gazetteer against the resume text.",
                "hl.parserStep2": "Ignore negated or future mentions such as “no experience with” or “want to learn”.",
                "hl.parserStep3": "Extract years from explicit statements and dated experience ranges, skipping education dates.",
                "hl.parserStep4": "Detect the highest education level and keep a snippet of evidence for every skill.",
                "hl.emptyTitle": "Ready to screen",
                "hl.emptyText": "Paste a resume or load a sample, then score the fit. Every result shows reasons and evidence you can audit.",
                "hl.parsedTitle": "Parsed profile",
                "hl.chars": "characters",
                "hl.years": "Years",
                "hl.education": "Education",
                "hl.skillsFound": "Skills found",
                "hl.noSkills": "No known skill detected.",
                "hl.warning": "Check",
                "hl.fitScore": "Job fit",
                "hl.probability": "Probability",
                "hl.similarity": "TF-IDF similarity",
                "hl.candidate": "Candidate",
                "hl.jdUsed": "Custom JD used",
                "hl.modelOn": "Trained model",
                "hl.modelFallback": "Rule fallback",
                "hl.reasons": "Why this score",
                "hl.gapsTitle": "Skill gaps",
                "hl.missingCount": "missing required",
                "hl.missingRequired": "Missing required skills",
                "hl.missingPreferred": "Missing preferred skills",
                "hl.none": "None",
                "hl.topicCoverage": "Coverage by topic",
                "hl.evidence": "Evidence from the resume",
                "hl.noEvidence": "No relevant skill snippet found.",
                "hl.required": "Required",
                "hl.preferred": "Preferred",
                "hl.nextStep": "Next step",
                "hl.nextStepText": "Run a 6-round adaptive interview using this candidate profile.",
                "hl.startInterview": "Start interview",
                "hl.starting": "Starting…",
                "hl.sampleLoaded": "Sample loaded.",
                "hl.parsedToast": "Resume parsed.",
                "hl.scored": "Fit score ready.",
                "hl.needResume": "Please paste a resume first.",
                "hl.interviewStarted": "Interview created.",
                "hl.interviewTitle": "Adaptive interview",
                "hl.interviewSub": "Each answer updates an IRT ability estimate; the next question is chosen by information value and routed difficulty.",
                "hl.setup": "New interview",
                "hl.setupText": "Pick a screened candidate, choose the number of rounds and start. Difficulty adapts after every answer.",
                "hl.chooseCandidate": "Choose a candidate",
                "hl.rounds": "Rounds",
                "hl.start": "Start",
                "hl.screenFirst": "Screen a resume first",
                "hl.noCandidates": "No candidates yet",
                "hl.noCandidatesText": "Run a screening first; the candidate will appear here automatically.",
                "hl.newInterview": "New interview",
                "hl.progress": "Progress",
                "hl.ability": "Ability θ",
                "hl.abilityScale": "Scale −3 to +3; initialised from resume fit",
                "hl.fit": "Fit",
                "hl.report": "Final report",
                "hl.liveInterview": "Interview transcript",
                "hl.finished": "Finished",
                "hl.active": "Active",
                "hl.chatEmpty": "The first question will appear here.",
                "hl.round": "Round",
                "hl.difficulty": "Difficulty",
                "hl.interviewer": "Interviewer",
                "hl.you": "You",
                "hl.score": "Score",
                "hl.correct": "Good",
                "hl.needsWork": "Needs work",
                "hl.matched": "Matched",
                "hl.missingPoints": "Missing",
                "hl.answerPlaceholder": "Type your answer. Be specific; keywords and semantics are both scored. (Ctrl+Enter to send)",
                "hl.answerHint": "Scoring = 60% keyword coverage + 40% TF-IDF/LSA semantic similarity.",
                "hl.finishing": "Building report…",
                "hl.finishEarly": "Finish early",
                "hl.finish": "Generate report",
                "hl.allAnswered": "All planned rounds are complete.",
                "hl.whyQuestion": "Why this question",
                "hl.band": "Difficulty band",
                "hl.information": "Fisher information",
                "hl.pool": "Question pool",
                "hl.overall": "Overall score",
                "hl.answerAvg": "Average answer",
                "hl.correctRate": "Correct rate",
                "hl.recommendation": "Recommendation",
                "hl.topicBreakdown": "Performance by topic",
                "hl.topic": "Topic",
                "hl.asked": "Asked",
                "hl.correctCount": "Correct",
                "hl.avgScore": "Average",
                "hl.strengths": "Strengths",
                "hl.weaknesses": "Gaps",
                "hl.noGaps": "No major gap in the topics covered.",
                "hl.studyNote": "Study note",
                "hl.fitReasons": "Resume fit signals",
                "hl.reportReady": "Report generated.",
                "hl.candidatesTitle": "Candidates",
                "hl.candidatesSub": "Compare fit scores and interview outcomes, open a candidate, or delete demo records.",
                "hl.compare": "Compare",
                "hl.compareSelected": "Compare selected",
                "hl.selectTwo": "Select at least two candidates.",
                "hl.totalCandidates": "Candidates",
                "hl.avgFit": "Average fit",
                "hl.interviews": "Interviews",
                "hl.avgReport": "Average interview",
                "hl.acrossRoles": "Across all roles",
                "hl.finalScore": "Final score (0-100)",
                "hl.name": "Name",
                "hl.verdict": "Verdict",
                "hl.interviewScore": "Interview",
                "hl.created": "Created",
                "hl.actions": "Actions",
                "hl.view": "View",
                "hl.deleteConfirm": "Delete this candidate, all interviews and all answers?",
                "hl.noInterview": "No finished interview",
                "hl.compareTitle": "Side-by-side comparison",
                "hl.metric": "Metric",
                "hl.bestOverall": "Best overall",
                "hl.roundsDone": "Rounds answered",
                "hl.interviewHistory": "Interview history",
                "hl.resumePreview": "Resume preview",
                "hl.abilityPct": "Ability (0-100)",
                "hl.strong": "Strong",
                "hl.potential": "Potential",
                "hl.weak": "Weak",
                "hl.methodTitle": "Method & model card",
                "hl.methodSub": "The exact algorithms, training setup and measured errors behind every score and question.",
                "hl.metricFitAcc": "Fit accuracy",
                "hl.metricIrt": "IRT b RMSE",
                "hl.metricAbility": "Ability correlation",
                "hl.metricRoute": "Routing accuracy",
                "hl.testSamples": "test samples",
                "hl.correlation": "correlation",
                "hl.treeAccuracy": "tree accuracy",
                "hl.cardTfidf": "TF-IDF matching",
                "hl.tfidfText": "Term frequency × inverse document frequency turns the resume and the JD into L2-normalised vectors. Their dot product is the cosine similarity used as the first feature.",
                "hl.vocabulary": "Vocabulary",
                "hl.features": "Features",
                "hl.cardLogistic": "Logistic regression",
                "hl.logisticText": "Eight structured features are standardised and combined by a logistic regression trained on 900 synthetic, labelled resumes. Coefficients are shown below and drive the reasons on the screening page.",
                "hl.samples": "Training samples",
                "hl.precision": "Precision",
                "hl.recall": "Recall",
                "hl.cardIrt": "IRT ability model",
                "hl.irtText": "Each question has a discrimination a and difficulty b. After every answer the posterior over a 61-point ability grid is updated; its mean becomes the ability estimate that drives question selection.",
                "hl.questionsCalibrated": "Calibrated questions",
                "hl.gridPoints": "Ability grid points",
                "hl.prior": "Prior",
                "hl.fitPrior": "fit-based mean",
                "hl.cardRouting": "Question routing",
                "hl.routingText": "A depth-4 decision tree maps ability, last score, progress and skill-gap ratio to an easy / medium / hard band. Inside the band the question with the highest Fisher information is asked.",
                "hl.lsaComponents": "LSA components",
                "hl.referenceDocs": "Reference answers",
                "hl.featureWeights": "Logistic coefficients (class: advance)",
                "hl.difficultyDist": "Question difficulty distribution",
                "hl.questionBank": "Question bank",
                "hl.questions": "questions",
                "hl.corpus": "Coaching corpus",
                "hl.documents": "documents",
                "hl.limitations": "Limitations",
                "hl.limit1": "The fit model is trained on synthetic resumes, not a real hiring outcome dataset; treat scores as a screening aid, not a decision.",
                "hl.limit2": "Resume parsing is gazetteer-based. Unusual spellings, images and scanned PDFs may be missed, and the evidence snippet should be checked.",
                "hl.limit3": "Answer scoring rewards keywords and surface semantics; a correct answer phrased very differently can score lower than it deserves.",
                "hl.limit4": "IRT parameters are calibrated on simulated responses. Real interview data would be needed to validate the ability scale.",
            },
            zh: {
                "hl.screeningTitle": "简历筛选",
                "hl.screeningSub": "粘贴简历与可选岗位描述，模型解析技能、评估匹配度，并解释每一项差距。",
                "hl.screening": "简历筛选",
                "hl.interview": "模拟面试",
                "hl.candidates": "候选人",
                "hl.method": "方法",
                "hl.intake": "简历输入",
                "hl.offline": "离线模型",
                "hl.role": "目标岗位",
                "hl.candidateName": "候选人姓名",
                "hl.optional": "可选，解析器会自动猜测",
                "hl.sample": "载入示例",
                "hl.noSamples": "暂无示例简历。",
                "hl.resume": "简历正文",
                "hl.resumePlaceholder": "在这里粘贴完整简历。技能、年限、学历与项目条目都会帮助解析。",
                "hl.upload": "上传文件",
                "hl.uploading": "正在读取…",
                "hl.uploadHint": "支持 PDF、DOCX、TXT 与 Markdown。纯扫描图片型 PDF 无法读取，请改为粘贴文本。",
                "hl.jd": "岗位描述（可选）",
                "hl.jdPlaceholder": "粘贴 JD 后，匹配会针对这个具体岗位；JD 中出现的技能会加入必备技能列表。",
                "hl.jdHint": "JD 超过 40 个字符时，TF-IDF 会用 JD 而不是内置岗位画像做相似度比较。",
                "hl.parse": "解析简历",
                "hl.parsing": "解析中…",
                "hl.score": "计算匹配",
                "hl.scoring": "评分中…",
                "hl.reset": "重置",
                "hl.parserNote": "解析流程",
                "hl.parserStep1": "用中英双语技能词表匹配简历文本。",
                "hl.parserStep2": "忽略否定与未来表述，例如“没有经验”“想学习”。",
                "hl.parserStep3": "从显式年限与带日期的经历中提取工作年限，并跳过教育经历日期。",
                "hl.parserStep4": "识别最高学历，并为每项技能保留原文证据片段。",
                "hl.emptyTitle": "随时开始筛选",
                "hl.emptyText": "粘贴简历或载入示例后计算匹配。每个结果都带可核对的原因与原文证据。",
                "hl.parsedTitle": "解析结果",
                "hl.chars": "字符",
                "hl.years": "工作年限",
                "hl.education": "学历",
                "hl.skillsFound": "识别技能",
                "hl.noSkills": "没有识别到已知技能。",
                "hl.warning": "请核对",
                "hl.fitScore": "岗位匹配",
                "hl.probability": "概率",
                "hl.similarity": "TF-IDF 相似度",
                "hl.candidate": "候选人",
                "hl.jdUsed": "使用自定义 JD",
                "hl.modelOn": "训练模型",
                "hl.modelFallback": "规则降级",
                "hl.reasons": "评分理由",
                "hl.gapsTitle": "技能差距",
                "hl.missingCount": "缺失必备技能",
                "hl.missingRequired": "缺失的必备技能",
                "hl.missingPreferred": "缺失的加分技能",
                "hl.none": "无",
                "hl.topicCoverage": "各主题覆盖率",
                "hl.evidence": "简历原文证据",
                "hl.noEvidence": "没有找到相关技能片段。",
                "hl.required": "必备",
                "hl.preferred": "加分",
                "hl.nextStep": "下一步",
                "hl.nextStepText": "基于该候选人画像进行 6 轮自适应面试。",
                "hl.startInterview": "开始面试",
                "hl.starting": "启动中…",
                "hl.sampleLoaded": "示例已载入。",
                "hl.parsedToast": "简历解析完成。",
                "hl.scored": "匹配分已生成。",
                "hl.needResume": "请先粘贴简历。",
                "hl.interviewStarted": "面试已创建。",
                "hl.interviewTitle": "自适应面试",
                "hl.interviewSub": "每次回答都会更新 IRT 能力估计；下一题按信息量与难度档位选择。",
                "hl.setup": "新建面试",
                "hl.setupText": "选择一位已筛选的候选人、设定轮数后开始。难度会随每次回答自适应。",
                "hl.chooseCandidate": "选择候选人",
                "hl.rounds": "轮数",
                "hl.start": "开始",
                "hl.screenFirst": "先去筛选简历",
                "hl.noCandidates": "还没有候选人",
                "hl.noCandidatesText": "先完成一次简历筛选，候选人会自动出现在这里。",
                "hl.newInterview": "新建面试",
                "hl.progress": "进度",
                "hl.ability": "能力 θ",
                "hl.abilityScale": "范围 −3 到 +3，由简历匹配初始化",
                "hl.fit": "匹配",
                "hl.report": "最终报告",
                "hl.liveInterview": "面试记录",
                "hl.finished": "已结束",
                "hl.active": "进行中",
                "hl.chatEmpty": "第一道题会显示在这里。",
                "hl.round": "第",
                "hl.difficulty": "难度",
                "hl.interviewer": "面试官",
                "hl.you": "你",
                "hl.score": "得分",
                "hl.correct": "答得好",
                "hl.needsWork": "需要加强",
                "hl.matched": "命中",
                "hl.missingPoints": "缺少",
                "hl.answerPlaceholder": "输入你的回答。尽量具体；关键词与语义都会计分。（Ctrl+Enter 发送）",
                "hl.answerHint": "评分 = 60% 关键词覆盖 + 40% TF-IDF/LSA 语义相似度。",
                "hl.finishing": "生成报告中…",
                "hl.finishEarly": "提前结束",
                "hl.finish": "生成报告",
                "hl.allAnswered": "计划轮数已全部完成。",
                "hl.whyQuestion": "为什么问这一题",
                "hl.band": "难度档位",
                "hl.information": "Fisher 信息量",
                "hl.pool": "候选题数",
                "hl.overall": "综合得分",
                "hl.answerAvg": "平均回答",
                "hl.correctRate": "正确率",
                "hl.recommendation": "录用建议",
                "hl.topicBreakdown": "分主题表现",
                "hl.topic": "主题",
                "hl.asked": "题数",
                "hl.correctCount": "答对",
                "hl.avgScore": "平均分",
                "hl.strengths": "优势",
                "hl.weaknesses": "短板",
                "hl.noGaps": "已考察主题没有明显短板。",
                "hl.studyNote": "学习建议",
                "hl.fitReasons": "简历匹配信号",
                "hl.reportReady": "报告已生成。",
                "hl.candidatesTitle": "候选人",
                "hl.candidatesSub": "对比匹配分与面试结果，查看候选人详情或删除演示记录。",
                "hl.compare": "对比",
                "hl.compareSelected": "对比选中",
                "hl.selectTwo": "请至少选择两位候选人。",
                "hl.totalCandidates": "候选人",
                "hl.avgFit": "平均匹配",
                "hl.interviews": "面试场次",
                "hl.avgReport": "平均面试分",
                "hl.acrossRoles": "覆盖全部岗位",
                "hl.finalScore": "最终得分（0-100）",
                "hl.name": "姓名",
                "hl.verdict": "结论",
                "hl.interviewScore": "面试",
                "hl.created": "创建时间",
                "hl.actions": "操作",
                "hl.view": "查看",
                "hl.deleteConfirm": "确定删除该候选人及其所有面试与回答？",
                "hl.noInterview": "暂无已完成面试",
                "hl.compareTitle": "候选人对比",
                "hl.metric": "指标",
                "hl.bestOverall": "综合最佳",
                "hl.roundsDone": "已答题数",
                "hl.interviewHistory": "面试历史",
                "hl.resumePreview": "简历预览",
                "hl.abilityPct": "能力（0-100）",
                "hl.strong": "强匹配",
                "hl.potential": "有潜力",
                "hl.weak": "弱匹配",
                "hl.methodTitle": "方法与模型卡片",
                "hl.methodSub": "每个分数与选题背后的算法、训练方式与实测误差。",
                "hl.metricFitAcc": "匹配准确率",
                "hl.metricIrt": "IRT 难度 RMSE",
                "hl.metricAbility": "能力估计相关",
                "hl.metricRoute": "路由准确率",
                "hl.testSamples": "测试样本",
                "hl.correlation": "相关系数",
                "hl.treeAccuracy": "决策树准确率",
                "hl.cardTfidf": "TF-IDF 匹配",
                "hl.tfidfText": "词频 × 逆文档频率把简历与 JD 转成 L2 归一化向量；两者点积就是余弦相似度，作为第一个特征。",
                "hl.vocabulary": "词表规模",
                "hl.features": "特征数",
                "hl.cardLogistic": "逻辑回归",
                "hl.logisticText": "8 个结构化特征先标准化，再由 900 份合成带标签简历训练的逻辑回归组合。下方系数直接对应筛选页的理由。",
                "hl.samples": "训练样本",
                "hl.precision": "精确率",
                "hl.recall": "召回率",
                "hl.cardIrt": "IRT 能力模型",
                "hl.irtText": "每道题都有区分度 a 与难度 b。每次回答后，在 61 个能力网格点上更新后验，后验均值就是驱动选题的能力估计。",
                "hl.questionsCalibrated": "已校准题目",
                "hl.gridPoints": "能力网格点",
                "hl.prior": "先验",
                "hl.fitPrior": "匹配均值",
                "hl.cardRouting": "题目路由",
                "hl.routingText": "深度 4 的决策树把能力、上一题得分、进度与技能缺口映射到简单 / 中等 / 困难档；档内选择 Fisher 信息量最大的题。",
                "hl.lsaComponents": "LSA 主题数",
                "hl.referenceDocs": "参考答案数",
                "hl.featureWeights": "逻辑回归系数（类别：推进）",
                "hl.difficultyDist": "题目难度分布",
                "hl.questionBank": "题库",
                "hl.questions": "道题",
                "hl.corpus": "辅导语料",
                "hl.documents": "篇",
                "hl.limitations": "局限说明",
                "hl.limit1": "匹配模型基于合成简历训练，并非真实招聘结果数据；分数只应作为筛选辅助，而不是最终决定。",
                "hl.limit2": "简历解析基于技能词表；非常规写法、图片与扫描 PDF 可能漏检，应核对原文证据片段。",
                "hl.limit3": "回答评分偏好关键词与表层语义；表述方式差异很大的正确答案可能得分偏低。",
                "hl.limit4": "IRT 参数由模拟作答校准；要验证能力量表仍需真实面试数据。",
            },
        },
    };
})();
