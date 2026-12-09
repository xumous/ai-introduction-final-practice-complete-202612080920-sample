/* ==========================================================================
   pages.js —— 智能文档问答系统（RAG）的业务页面

   页面结构：
   - Ask：输入问题，展示抽取式答案、置信度、段落引用与高亮证据；
   - Documents：知识库文档列表、粘贴/上传新增、块统计、查看与删除；
   - History：问答历史列表、详情与删除；
   - Method：BM25 / TF-IDF / LSA / RAG 流程、训练指标与局限性。

   平台能力通过 window.AIP 访问；AIP 在 shell.js 中创建，组件运行时才读取，
   因此文件加载阶段不解构它，避免出现 undefined。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误与未声明变量会尽早暴露。

    // ↓ 把置信度转成“高/中/低”的徽标样式，供答案卡与历史表共用。
    function confidenceTone(value) {
        // ↓ 0.75 以上算高置信度。
        if (value >= 0.75) return "badge-success";
        // ↓ 0.5 到 0.75 算中等。
        if (value >= 0.5) return "badge-warning";
        // ↓ 其余算低置信度。
        return "badge-danger";
    }

    // ↓ 把 0~1 的分数转成百分比整数，避免模板里反复写 Math.round。
    function percent(value) {
        // ↓ 先转数字，再乘 100 并四舍五入。
        return Math.round((Number(value) || 0) * 100);
    }

    // ↓ 根据文档行返回当前语言下的标题。
    function docTitle(doc, locale) {
        // ↓ 中文界面优先中文标题。
        if (locale === "zh") return doc.title_zh || doc.title || "—";
        // ↓ 英文界面使用英文标题。
        return doc.title || doc.title_zh || "—";
    }

    // ↓ 根据章节对象返回当前语言下的标题。
    function sectionTitle(item, locale) {
        // ↓ 中文优先。
        if (locale === "zh") return item.title_zh || item.title_en || "—";
        // ↓ 英文优先。
        return item.title_en || item.title_zh || "—";
    }

    /* ------------------------------------------------------------------
       一、问答工作台
       ------------------------------------------------------------------ */
    const AskView = {
        // ↓ 组件名：Vue 调试工具中显示的名称。
        name: "RagAskView",
        // ↓ 模板：所有交互控件都绑定到 data / methods。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rag.title') }}</h1>
            <p class="page-sub">{{ t('rag.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ kbBadge }}</span>
            <button class="btn btn-ghost" @click="reset">
              <Icon name="refresh" :size="15" />
              <span>{{ t('rag.clear') }}</span>
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：提问区与方法提示 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('rag.askCard') }}</div>
                <span class="badge">{{ t('rag.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="field">
                  <label class="label">{{ t('rag.question') }}</label>
                  <textarea class="textarea" v-model="question" rows="4"
                    :placeholder="t('rag.questionPlaceholder')"
                    @keydown.ctrl.enter.prevent="ask"
                    @keydown.meta.enter.prevent="ask"></textarea>
                  <div class="hint">{{ t('rag.askHint') }}</div>
                </div>

                <div class="field">
                  <label class="label">{{ t('rag.samples') }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <button v-for="s in samples" :key="s.id" class="chip" @click="pickSample(s)">
                      {{ locale === 'zh' ? (s.question_zh || s.question) : s.question }}
                    </button>
                    <span v-if="samples.length === 0" class="faint small">{{ t('rag.noSamples') }}</span>
                  </div>
                </div>

                <div class="row between">
                  <span class="hint">{{ t('rag.groundedHint') }}</span>
                  <button class="btn btn-primary" :disabled="loading || !question.trim()" @click="ask">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="search" :size="15" />
                    <span>{{ loading ? t('rag.asking') : t('rag.ask') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('rag.how') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.9;">
                  <li>{{ t('rag.step1') }}</li>
                  <li>{{ t('rag.step2') }}</li>
                  <li>{{ t('rag.step3') }}</li>
                  <li>{{ t('rag.step4') }}</li>
                  <li>{{ t('rag.step5') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：答案与证据 -->
          <div class="stack">
            <!-- ↓ 加载状态 -->
            <section v-if="loading" class="card">
              <div class="card-body">
                <div class="skeleton" style="height:18px;width:55%;"></div>
                <div class="skeleton mt-16" style="height:12px;width:100%;"></div>
                <div class="skeleton mt-8" style="height:12px;width:88%;"></div>
                <div class="skeleton mt-8" style="height:12px;width:72%;"></div>
              </div>
            </section>

            <!-- ↓ 错误状态 -->
            <section v-else-if="error" class="card">
              <div class="card-body">
                <div class="row" style="align-items:flex-start;">
                  <span class="badge badge-danger">{{ t('rag.error') }}</span>
                  <div class="grow">
                    <p class="small" style="margin:0 0 8px;">{{ error }}</p>
                    <button class="btn btn-sm btn-ghost" @click="ask">
                      <Icon name="refresh" :size="14" /> {{ t('rag.retry') }}
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 初始空状态 -->
            <section v-else-if="!result" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="book" :size="26" /></div>
                <div class="empty-title">{{ t('rag.emptyTitle') }}</div>
                <div class="empty-text">{{ t('rag.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:8px;flex-wrap:wrap;justify-content:center;">
                  <span class="badge">BM25</span>
                  <span class="badge">TF-IDF</span>
                  <span class="badge">LSA</span>
                  <span class="badge badge-success">{{ t('rag.guard') }}</span>
                </div>
              </div>
            </section>

            <template v-else>
              <!-- ↓ 答案卡 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('rag.answer') }}</div>
                  <span class="badge" :class="result.refused ? 'badge-warning' : 'badge-success'">
                    {{ result.refused ? t('rag.refused') : t('rag.grounded') }}
                  </span>
                </div>
                <div class="card-body">
                  <!-- ↓ 拒答状态：解释原因并给出可执行建议 -->
                  <div v-if="result.refused" class="row" style="align-items:flex-start;">
                    <div class="empty-icon" style="width:40px;height:40px;flex:none;"><Icon name="alert" :size="20" /></div>
                    <div class="grow">
                      <p class="small strong" style="margin:0 0 6px;">{{ t('rag.refusedTitle') }}</p>
                      <p class="small" style="margin:0 0 6px;">{{ displayAnswer }}</p>
                      <p class="faint small" style="margin:0 0 8px;">{{ t('rag.refusedHint') }}</p>
                      <div class="row" style="flex-wrap:wrap;gap:6px;">
                        <button v-for="s in samples.slice(0, 3)" :key="s.id" class="chip" @click="pickSample(s)">
                          {{ locale === 'zh' ? (s.question_zh || s.question) : s.question }}
                        </button>
                      </div>
                    </div>
                  </div>

                  <!-- ↓ 正常回答 -->
                  <div v-else>
                    <p class="small" style="margin:0;font-size:13.5px;line-height:1.75;">{{ displayAnswer }}</p>
                    <p v-if="secondaryAnswer" class="muted small mt-8" style="margin-bottom:0;line-height:1.7;">
                      <span class="badge" style="margin-right:6px;">{{ t('rag.secondary') }}</span>{{ secondaryAnswer }}
                    </p>
                  </div>

                  <!-- ↓ 置信度与耗时 -->
                  <div class="mt-16">
                    <div class="between">
                      <span class="stat-label">{{ t('rag.confidence') }}</span>
                      <span class="mono small">{{ confidencePct }}% · {{ confidenceLabel }}</span>
                    </div>
                    <div class="bar mt-8">
                      <div class="bar-fill" :style="{ width: confidencePct + '%', background: confidenceColor }"></div>
                    </div>
                    <div class="row between mt-8" style="flex-wrap:wrap;gap:6px;">
                      <span class="faint small">{{ t('rag.latency') }} {{ result.latency_ms }} ms · {{ t('rag.coverage') }} {{ percent(result.coverage) }}%</span>
                      <span class="faint small" v-if="!result.refused">{{ result.citations.length }} {{ t('rag.citationCount') }}</span>
                    </div>
                  </div>

                  <!-- ↓ 复制答案 -->
                  <div class="row mt-8" v-if="!result.refused">
                    <button class="btn btn-sm btn-ghost" @click="copyAnswer">
                      <Icon name="copy" :size="14" /> {{ t('rag.copy') }}
                    </button>
                  </div>
                </div>
              </section>

              <!-- ↓ 引用列表 -->
              <section class="card" v-if="!result.refused">
                <div class="card-head">
                  <div class="card-title">{{ t('rag.citations') }}</div>
                  <span class="badge">{{ result.citations.length }}</span>
                </div>
                <div class="card-body">
                  <div v-if="result.citations.length === 0" class="muted small">{{ t('rag.noCitations') }}</div>
                  <div v-else class="stack">
                    <button v-for="c in result.citations" :key="c.index" class="card" style="text-align:left;box-shadow:none;background:var(--surface-2);cursor:pointer;" @click="openChunk(c.chunk_id)">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between" style="margin-bottom:6px;">
                          <span class="badge badge-accent">[{{ c.index }}] {{ sectionTitle(c, locale) }}</span>
                          <span class="faint small mono">#{{ c.paragraph }} · {{ percent(c.score) }}%</span>
                        </div>
                        <p class="small" style="margin:0;line-height:1.7;">
                          <span :style="highlightStyle">{{ c.sentence }}</span>
                        </p>
                        <div class="faint small mt-8">
                          {{ c.document_title }} · {{ t('rag.section') }} {{ c.section_index }} · {{ t('rag.paragraph') }} {{ c.paragraph }}
                        </div>
                      </div>
                    </button>
                  </div>
                </div>
              </section>

              <!-- ↓ 召回证据块：逐句高亮被引用句子 -->
              <section class="card" v-if="result.evidence.length > 0">
                <div class="card-head">
                  <div class="card-title">{{ t('rag.evidence') }}</div>
                  <span class="badge">{{ result.evidence.length }} {{ t('rag.chunks') }}</span>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="e in result.evidence" :key="e.chunk_id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between" style="margin-bottom:6px;gap:8px;">
                          <div class="strong small">{{ sectionTitle(e, locale) }}</div>
                          <button class="btn btn-sm btn-ghost" @click="toggleChunk(e.chunk_id)">
                            {{ isExpanded(e.chunk_id) ? t('rag.hide') : t('rag.show') }}
                          </button>
                        </div>
                        <div class="small" style="line-height:1.75;" v-show="isExpanded(e.chunk_id)">
                          <span v-for="(s, i) in e.sentences" :key="i"
                            :style="s.selected ? highlightStyle : null">{{ s.text }} </span>
                        </div>
                        <div class="row mt-8" style="flex-wrap:wrap;gap:6px;">
                          <span class="badge badge-accent">{{ t('rag.hybrid') }} {{ percent(e.score) }}%</span>
                          <span class="badge">{{ t('rag.tfidf') }} {{ percent(e.tfidf) }}%</span>
                          <span class="badge">{{ t('rag.bm25') }} {{ percent(e.bm25) }}%</span>
                          <span class="badge">{{ t('rag.lsa') }} {{ percent(e.lsa) }}%</span>
                          <span class="faint small mono">#{{ e.paragraph }}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </template>
          </div>
        </div>

        <!-- ↓ 块详情弹窗：从引用跳转查看完整段落 -->
        <div v-if="chunkModal" class="modal-mask" @click.self="closeChunk">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('rag.chunkDetail') }}</div>
              <button class="icon-btn" @click="closeChunk"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="chunkLoading" class="table-empty">{{ t('common.loading') }}</div>
              <template v-else-if="chunkModal">
                <div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:10px;">
                  <span class="badge badge-accent">{{ sectionTitle(chunkModal, locale) }}</span>
                  <span class="badge">{{ chunkModal.document_title }}</span>
                  <span class="badge">{{ t('rag.paragraph') }} {{ chunkModal.paragraph }}</span>
                </div>
                <p class="small" style="line-height:1.8;">{{ chunkModal.text }}</p>
                <p v-if="chunkModal.summary_zh" class="muted small mt-8">{{ chunkModal.summary_zh }}</p>
                <div class="faint small mt-16 mono">chunk #{{ chunkModal.id }} · {{ chunkModal.token_count }} tokens</div>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeChunk">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据：问题、加载状态、答案、示例与知识库统计。
        data() {
            return {
                AIP: window.AIP,          // ↑ 平台对象，模板里可直接用。
                question: "",             // ↑ 当前问题。
                loading: false,           // ↑ 是否正在请求答案。
                error: "",                // ↑ 错误信息。
                result: null,             // ↑ 后端返回的完整问答结果。
                samples: [],              // ↑ 示例问题。
                stats: null,              // ↑ 知识库统计。
                expanded: {},             // ↑ 每个证据块是否展开。
                chunkModal: null,         // ↑ 块详情弹窗数据。
                chunkLoading: false,      // ↑ 块详情加载状态。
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
            // ↓ 知识库摘要徽标。
            kbBadge() {
                // ↓ 统计尚未加载时显示占位。
                if (!this.stats) return "KB";
                // ↓ 文档数与块数。
                return this.stats.kb.documents + " docs · " + this.stats.kb.chunks + " chunks";
            },
            // ↓ 主答案：拒答时按语言选择提示语。
            displayAnswer() {
                // ↓ 无结果返回空。
                if (!this.result) return "";
                // ↓ 拒答：中文界面显示中文提示。
                if (this.result.refused) return this.locale === "zh" ? this.result.answer_zh : this.result.answer_en;
                // ↓ 正常回答使用后端已按提问语言选择的主答案。
                return this.result.answer || "";
            },
            // ↓ 次要答案：英文问题显示中文要点，中文问题显示英文原文。
            secondaryAnswer() {
                // ↓ 无结果或拒答时不显示。
                if (!this.result || this.result.refused) return "";
                // ↓ 另一语言的文本。
                const other = this.locale === "zh" ? this.result.answer_en : this.result.answer_zh;
                // ↓ 与主答案相同则不重复。
                return other && other !== this.displayAnswer ? other : "";
            },
            // ↓ 置信度百分比。
            confidencePct() {
                return this.result ? percent(this.result.confidence) : 0;
            },
            // ↓ 置信度文字标签。
            confidenceLabel() {
                // ↓ 无结果返回空。
                if (!this.result) return "";
                // ↓ 高。
                if (this.result.confidence >= 0.75) return this.t("rag.high");
                // ↓ 中。
                if (this.result.confidence >= 0.5) return this.t("rag.medium");
                // ↓ 低。
                return this.t("rag.low");
            },
            // ↓ 置信度进度条颜色。
            confidenceColor() {
                // ↓ 低置信度用危险色。
                if (!this.result || this.result.confidence < 0.5) return "var(--danger)";
                // ↓ 中置信度用警告色。
                if (this.result.confidence < 0.75) return "var(--warning)";
                // ↓ 高置信度用主题色。
                return "var(--accent)";
            },
            // ↓ 高亮样式：背景用主题浅色，左侧加一条强调线。
            highlightStyle() {
                return {
                    background: "var(--accent-soft)",
                    boxShadow: "inset 3px 0 0 var(--accent)",
                    padding: "1px 5px",
                    borderRadius: "4px",
                };
            },
        },
        // ↓ 挂载：同时加载示例问题与知识库统计。
        mounted() {
            this.loadSamples();
            this.loadStats();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用章节标题函数。
            sectionTitle: sectionTitle,
            // ↓ 复用百分比函数。
            percent: percent,
            // ↓ 加载示例问题。
            async loadSamples() {
                try {
                    // ↓ 请求示例。
                    const data = await window.AIP.api.get("/api/domain/samples");
                    // ↓ 只展示前 10 个，避免按钮过多。
                    this.samples = (data.items || []).slice(0, 10);
                } catch (err) {
                    // ↓ 示例失败不阻塞问答，仅提示。
                    this.samples = [];
                }
            },
            // ↓ 加载知识库统计。
            async loadStats() {
                try {
                    // ↓ 请求统计。
                    this.stats = await window.AIP.api.get("/api/domain/stats");
                } catch (err) {
                    // ↓ 统计失败不影响问答。
                    this.stats = null;
                }
            },
            // ↓ 点击示例：填入问题并立即提问。
            pickSample(sample) {
                // ↓ 使用当前语言的问题文本。
                this.question = this.locale === "zh" ? (sample.question_zh || sample.question) : sample.question;
                // ↓ 立即提问。
                this.ask();
            },
            // ↓ 提问。
            async ask() {
                // ↓ 去掉首尾空白。
                const value = (this.question || "").trim();
                // ↓ 空问题提示。
                if (!value) {
                    window.AIP.toast(window.AIP.t("rag.needQuestion"), "error");
                    return;
                }
                // ↓ 防重复提交。
                if (this.loading) return;
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求后端。
                    const data = await window.AIP.api.post("/api/domain/ask", {question: value, k: 6});
                    // ↓ 保存结果。
                    this.result = data;
                    // ↓ 清空展开状态：默认全部展开。
                    this.expanded = {};
                    // ↓ 刷新统计（问题数增加）。
                    this.loadStats();
                    // ↓ 拒答时给出提示，正常回答不打扰。
                    if (data.refused) window.AIP.toast(window.AIP.t("rag.refusedToast"), "info");
                } catch (err) {
                    // ↓ 保存错误并提示。
                    this.error = err.message || window.AIP.t("rag.error");
                    window.AIP.toast(this.error, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 判断证据块是否展开：默认 true。
            isExpanded(chunkId) {
                return this.expanded[chunkId] !== false;
            },
            // ↓ 切换展开状态。
            toggleChunk(chunkId) {
                this.expanded[chunkId] = !this.isExpanded(chunkId);
            },
            // ↓ 打开块详情。
            async openChunk(chunkId) {
                // ↓ 显示弹窗与加载状态。
                this.chunkModal = null;
                this.chunkLoading = true;
                // ↓ 用一个占位对象让弹窗立即出现。
                this.chunkModal = {id: chunkId};
                try {
                    // ↓ 请求块详情。
                    const data = await window.AIP.api.get("/api/domain/chunks/" + chunkId);
                    // ↓ 保存。
                    this.chunkModal = data.chunk;
                } catch (err) {
                    // ↓ 失败提示并关闭弹窗。
                    window.AIP.toast(err.message, "error");
                    this.chunkModal = null;
                } finally {
                    // ↓ 结束加载。
                    this.chunkLoading = false;
                }
            },
            // ↓ 关闭块详情。
            closeChunk() {
                this.chunkModal = null;
                this.chunkLoading = false;
            },
            // ↓ 复制答案。
            async copyAnswer() {
                // ↓ 需要浏览器剪贴板权限。
                try {
                    // ↓ 写入剪贴板。
                    await navigator.clipboard.writeText(this.displayAnswer);
                    // ↓ 提示成功。
                    window.AIP.toast(window.AIP.t("rag.copied"), "success");
                } catch (err) {
                    // ↓ 失败提示。
                    window.AIP.toast(window.AIP.t("rag.copyFailed"), "error");
                }
            },
            // ↓ 清空结果。
            reset() {
                // ↓ 清空问题与结果。
                this.question = "";
                this.result = null;
                this.error = "";
                this.expanded = {};
                // ↓ 关闭弹窗。
                this.closeChunk();
            },
        },
    };

    /* ------------------------------------------------------------------
       二、知识库文档管理
       ------------------------------------------------------------------ */
    const DocumentsView = {
        // ↓ 组件名。
        name: "RagDocumentsView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rag.documents') }}</h1>
            <p class="page-sub">{{ t('rag.documentsSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 知识库统计卡 -->
        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('rag.statsDocs') }}</div>
            <div class="stat-value">{{ stats.kb.documents }}</div>
            <div class="stat-foot">{{ stats.kb.seed_documents }} seed · {{ stats.kb.user_documents }} user</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('rag.statsChunks') }}</div>
            <div class="stat-value">{{ stats.kb.chunks }}</div>
            <div class="stat-foot">{{ t('rag.avgChunk') }} {{ stats.kb.avg_chars_per_chunk }} chars</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('rag.statsSections') }}</div>
            <div class="stat-value">{{ stats.kb.sections }}</div>
            <div class="stat-foot">{{ stats.kb.tokens }} tokens indexed</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('rag.statsVocab') }}</div>
            <div class="stat-value">{{ stats.kb.vocabulary || 0 }}</div>
            <div class="stat-foot">TF-IDF vocabulary</div>
          </div>
        </div>

        <div class="split mt-16">
          <!-- ↓ 左栏：新增文档 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('rag.addDoc') }}</div>
              <span class="badge badge-accent">{{ t('rag.offline') }}</span>
            </div>
            <div class="card-body">
              <div class="field">
                <label class="label">{{ t('rag.docTitle') }}</label>
                <input class="input" v-model="form.title" :placeholder="t('rag.docTitlePlaceholder')" maxlength="160" />
              </div>
              <div class="field">
                <label class="label">{{ t('rag.docContent') }}</label>
                <textarea class="textarea" v-model="form.content" rows="11"
                  :placeholder="t('rag.docContentPlaceholder')"></textarea>
                <div class="between mt-8">
                  <span class="hint">{{ t('rag.charCount') }} {{ form.content.length }}</span>
                  <span class="hint">{{ t('rag.minChars') }}</span>
                </div>
              </div>
              <div class="field">
                <label class="label">{{ t('rag.chooseFile') }}</label>
                <input class="input" type="file" accept=".txt,.md,.markdown,.log,.csv,.json" @change="onFile" />
                <div class="hint">{{ t('rag.fileHint') }}</div>
                <div class="error-text" v-if="fileError">{{ fileError }}</div>
              </div>
              <div class="row between">
                <span class="hint">{{ t('rag.privacy') }}</span>
                <button class="btn btn-primary" :disabled="adding || form.content.trim().length < 120" @click="add">
                  <span v-if="adding" class="btn-spinner"></span>
                  <Icon v-else name="plus" :size="15" />
                  <span>{{ adding ? t('rag.adding') : t('rag.add') }}</span>
                </button>
              </div>
            </div>
          </section>

          <!-- ↓ 右栏：文档列表 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('rag.docList') }}</div>
              <span class="badge">{{ documents.length }}</span>
            </div>
            <div class="card-body flush">
              <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="documents.length === 0" class="empty">
                <div class="empty-icon"><Icon name="database" /></div>
                <div class="empty-title">{{ t('rag.noDocs') }}</div>
                <div class="empty-text">{{ t('rag.noDocsText') }}</div>
              </div>
              <div v-else class="table-wrap" style="max-height:560px;overflow-y:auto;">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('rag.docTitle') }}</th>
                      <th>{{ t('rag.chunks') }}</th>
                      <th>{{ t('rag.chars') }}</th>
                      <th>{{ t('rag.owner') }}</th>
                      <th class="right">{{ t('common.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="doc in documents" :key="doc.id">
                      <td>
                        <div class="row" style="gap:6px;flex-wrap:wrap;">
                          <span class="badge" :class="doc.is_seed ? 'badge-accent' : 'badge-info'">{{ sourceLabel(doc) }}</span>
                          <span class="small strong">{{ docTitle(doc, locale) }}</span>
                        </div>
                        <div class="faint small mt-8">{{ fmtDate(doc.created_at) }}<span v-if="doc.source_name"> · {{ doc.source_name }}</span></div>
                      </td>
                      <td class="mono">{{ doc.chunk_count }}</td>
                      <td class="mono">{{ doc.char_count }}</td>
                      <td class="small muted">{{ doc.owner }}</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-ghost" @click="openDetail(doc)">{{ t('rag.view') }}</button>
                          <button class="btn btn-sm btn-danger" :disabled="!doc.can_delete" @click="remove(doc)">{{ t('common.delete') }}</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </div>

        <!-- ↓ 文档详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ docTitle(detail.document, locale) }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <template v-else>
                <div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:10px;">
                  <span class="badge badge-accent">{{ sourceLabel(detail.document) }}</span>
                  <span class="badge">{{ detail.document.chunk_count }} {{ t('rag.chunks') }}</span>
                  <span class="badge">{{ detail.document.char_count }} {{ t('rag.chars') }}</span>
                </div>
                <div class="stack" style="max-height:520px;overflow-y:auto;">
                  <div v-for="c in detail.chunks" :key="c.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between" style="margin-bottom:6px;">
                        <span class="small strong">{{ sectionTitle(c, locale) }}</span>
                        <span class="faint small mono">#{{ c.paragraph }}</span>
                      </div>
                      <p class="small" style="margin:0;line-height:1.7;">{{ c.text }}</p>
                      <p v-if="c.summary_zh" class="muted small mt-8" style="margin-bottom:0;">{{ c.summary_zh }}</p>
                    </div>
                  </div>
                </div>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,                                  // ↑ 平台对象。
                documents: [],                                   // ↑ 文档列表。
                stats: null,                                     // ↑ 知识库统计。
                loading: false,                                  // ↑ 列表加载状态。
                adding: false,                                   // ↑ 新增状态。
                fileError: "",                                   // ↑ 文件读取错误。
                form: {title: "", content: "", source_name: "", source_type: "paste"}, // ↑ 新增表单。
                detail: null,                                    // ↑ 详情弹窗数据。
                detailLoading: false,                            // ↑ 详情加载状态。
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
        // ↓ 挂载：加载列表与统计。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用标题与日期函数。
            docTitle: docTitle,
            sectionTitle: sectionTitle,
            // ↓ 日期格式化。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 来源标签。
            sourceLabel(doc) {
                // ↓ 内置手册。
                if (doc.is_seed) return this.t("rag.seed");
                // ↓ 上传。
                if (doc.source_type === "upload") return this.t("rag.upload");
                // ↓ 粘贴。
                return this.t("rag.paste");
            },
            // ↓ 加载文档与统计。
            async load() {
                // ↓ 进入加载状态。
                this.loading = true;
                try {
                    // ↓ 并行请求列表与统计。
                    const [list, stats] = await Promise.all([
                        window.AIP.api.get("/api/domain/documents"),
                        window.AIP.api.get("/api/domain/stats"),
                    ]);
                    // ↓ 保存。
                    this.documents = list.items || [];
                    this.stats = stats;
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 选择本地文本文件。
            onFile(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 没有文件直接返回。
                if (!file) return;
                // ↓ 重置错误。
                this.fileError = "";
                // ↓ 扩展名白名单。
                const name = file.name || "";
                const ext = name.slice(name.lastIndexOf(".")).toLowerCase();
                // ↓ 不在白名单。
                if ([".txt", ".md", ".markdown", ".log", ".csv", ".json"].indexOf(ext) < 0) {
                    this.fileError = this.t("rag.badFileType");
                    // ↓ 清空 input，允许重新选择同一文件。
                    event.target.value = "";
                    return;
                }
                // ↓ 体积限制 400KB。
                if (file.size > 400 * 1024) {
                    this.fileError = this.t("rag.fileTooLarge");
                    event.target.value = "";
                    return;
                }
                // ↓ 用 FileReader 读取文本，兼容性比 file.text() 更好。
                const reader = new FileReader();
                // ↓ 读取成功。
                reader.onload = () => {
                    // ↓ 填入正文。
                    this.form.content = String(reader.result || "");
                    // ↓ 记录来源名。
                    this.form.source_name = name;
                    // ↓ 来源类型。
                    this.form.source_type = "upload";
                    // ↓ 标题为空时用文件名。
                    if (!this.form.title.trim()) this.form.title = name.replace(/\.[^.]+$/, "");
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("rag.fileLoaded"), "success");
                };
                // ↓ 读取失败。
                reader.onerror = () => {
                    this.fileError = this.t("rag.fileReadError");
                };
                // ↓ 以 UTF-8 读取。
                reader.readAsText(file, "utf-8");
                // ↓ 清空 input，允许重复选择。
                event.target.value = "";
            },
            // ↓ 新增文档。
            async add() {
                // ↓ 正文长度校验。
                if (this.form.content.trim().length < 120) {
                    window.AIP.toast(window.AIP.t("rag.tooShort"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.adding) return;
                // ↓ 进入状态。
                this.adding = true;
                try {
                    // ↓ 提交。
                    const data = await window.AIP.api.post("/api/domain/documents", {
                        title: this.form.title.trim(),
                        content: this.form.content,
                        source_type: this.form.source_type,
                        source_name: this.form.source_name,
                    });
                    // ↓ 提示块数。
                    window.AIP.toast(window.AIP.t("rag.addedToast") + " (" + data.chunks + ")", "success");
                    // ↓ 清空表单。
                    this.form = {title: "", content: "", source_name: "", source_type: "paste"};
                    this.fileError = "";
                    // ↓ 重新加载。
                    await this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束状态。
                    this.adding = false;
                }
            },
            // ↓ 打开详情。
            async openDetail(doc) {
                // ↓ 先显示弹窗占位。
                this.detail = {document: doc, chunks: []};
                this.detailLoading = true;
                try {
                    // ↓ 请求详情。
                    this.detail = await window.AIP.api.get("/api/domain/documents/" + doc.id);
                } catch (err) {
                    // ↓ 错误提示并关闭。
                    window.AIP.toast(err.message, "error");
                    this.detail = null;
                } finally {
                    // ↓ 结束加载。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                this.detail = null;
                this.detailLoading = false;
            },
            // ↓ 删除文档。
            async remove(doc) {
                // ↓ 内置文档不可删。
                if (!doc.can_delete) {
                    window.AIP.toast(window.AIP.t("rag.seedProtected"), "error");
                    return;
                }
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("rag.deleteDocConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/documents/" + doc.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 刷新。
                    await this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、问答历史
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "RagHistoryView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rag.history') }}</h1>
            <p class="page-sub">{{ t('rag.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="table-empty">{{ error }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('rag.noHistory') }}</div>
              <div class="empty-text">{{ t('rag.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('rag.questionCol') }}</th>
                    <th>{{ t('rag.result') }}</th>
                    <th>{{ t('rag.confidence') }}</th>
                    <th>{{ t('rag.citations') }}</th>
                    <th>{{ t('rag.latency') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td style="max-width:340px;">
                      <div class="small strong">{{ item.question }}</div>
                      <div class="faint small mt-8">{{ item.answer }}</div>
                    </td>
                    <td>
                      <span class="badge" :class="item.refused ? 'badge-warning' : 'badge-success'">
                        {{ item.refused ? t('rag.refused') : t('rag.grounded') }}
                      </span>
                    </td>
                    <td>
                      <span class="badge" :class="tone(item.confidence)">{{ percent(item.confidence) }}%</span>
                    </td>
                    <td class="mono">{{ item.citations }}</td>
                    <td class="mono">{{ item.latency_ms }} ms</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('rag.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 历史详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="close">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('rag.historyDetail') }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <template v-else>
                <p class="strong small" style="margin:0 0 8px;">{{ detail.item.question }}</p>
                <div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:10px;">
                  <span class="badge" :class="detail.item.refused ? 'badge-warning' : 'badge-success'">
                    {{ detail.item.refused ? t('rag.refused') : t('rag.grounded') }}
                  </span>
                  <span class="badge" :class="tone(detail.item.confidence)">{{ percent(detail.item.confidence) }}%</span>
                  <span class="badge">{{ detail.item.latency_ms }} ms</span>
                  <span class="badge" v-if="detail.item.refused">{{ detail.item.refusal_reason }}</span>
                </div>
                <p class="small" style="margin:0;line-height:1.75;">{{ detail.item.answer }}</p>
                <p v-if="detail.item.answer_zh && detail.item.answer_zh !== detail.item.answer" class="muted small mt-8">
                  {{ detail.item.answer_zh }}
                </p>
                <div class="divider"></div>
                <div class="label">{{ t('rag.citations') }}</div>
                <div v-if="detail.item.citations.length === 0" class="muted small">{{ t('rag.noCitations') }}</div>
                <div v-else class="stack">
                  <div v-for="c in detail.item.citations" :key="c.index" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="between" style="margin-bottom:4px;">
                        <span class="badge badge-accent">[{{ c.index }}] {{ sectionTitle(c, locale) }}</span>
                        <span class="faint small mono">#{{ c.paragraph }}</span>
                      </div>
                      <p class="small" style="margin:0;">{{ c.sentence }}</p>
                    </div>
                  </div>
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
                AIP: window.AIP,       // ↑ 平台对象。
                items: [],             // ↑ 历史列表。
                loading: false,        // ↑ 加载状态。
                error: "",             // ↑ 错误信息。
                detail: null,          // ↑ 详情。
                detailLoading: false,  // ↑ 详情加载状态。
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
        // ↓ 挂载：加载列表。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用函数。
            sectionTitle: sectionTitle,
            percent: percent,
            tone: confidenceTone,
            // ↓ 日期格式化。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 加载历史。
            async load() {
                // ↓ 进入状态。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/history");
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
                // ↓ 占位与加载状态。
                this.detail = {item: item};
                this.detailLoading = true;
                try {
                    // ↓ 请求详情。
                    this.detail = await window.AIP.api.get("/api/domain/history/" + item.id);
                } catch (err) {
                    // ↓ 提示并关闭。
                    window.AIP.toast(err.message, "error");
                    this.detail = null;
                } finally {
                    // ↓ 结束。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭详情。
            close() {
                this.detail = null;
                this.detailLoading = false;
            },
            // ↓ 删除记录。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("rag.deleteHistoryConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + item.id);
                    // ↓ 提示与刷新。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    await this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、方法说明与模型指标
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "RagMethodView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('rag.method') }}</h1>
            <p class="page-sub">{{ t('rag.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="card-body"><div class="skeleton" style="height:14px;"></div></div></div>
        <div v-else-if="error" class="card"><div class="card-body"><div class="error-text">{{ error }}</div></div></div>

        <template v-else>
          <!-- ↓ 指标卡 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">Recall@1</div>
              <div class="stat-value">{{ percent(metrics.recall_at_1) }}%</div>
              <div class="stat-foot">{{ t('rag.recallFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">MRR</div>
              <div class="stat-value">{{ percent(metrics.mrr) }}%</div>
              <div class="stat-foot">{{ t('rag.mrrFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('rag.refusalAccuracy') }}</div>
              <div class="stat-value">{{ percent(refusalAccuracy) }}%</div>
              <div class="stat-foot">{{ t('rag.refusalFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('rag.statsChunks') }}</div>
              <div class="stat-value">{{ model.stats.chunks || 0 }}</div>
              <div class="stat-foot">{{ model.stats.vocabulary || 0 }} words · {{ model.stats.lsa_components || 0 }} LSA dims</div>
            </div>
          </div>

          <!-- ↓ RAG 流程 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('rag.pipeline') }}</div>
              <span class="badge badge-accent">offline</span>
            </div>
            <div class="card-body">
              <div class="grid grid-2" style="gap:12px;">
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px;">
                    <div class="row" style="align-items:flex-start;">
                      <span class="badge badge-accent">1</span>
                      <div>
                        <div class="strong small">{{ t('rag.stepChunk') }}</div>
                        <p class="muted small" style="margin:4px 0 0;">{{ t('rag.stepChunkDesc') }}</p>
                      </div>
                    </div>
                  </div>
                </div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px;">
                    <div class="row" style="align-items:flex-start;">
                      <span class="badge badge-accent">2</span>
                      <div>
                        <div class="strong small">{{ t('rag.stepRecall') }}</div>
                        <p class="muted small" style="margin:4px 0 0;">{{ t('rag.stepRecallDesc') }}</p>
                      </div>
                    </div>
                  </div>
                </div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px;">
                    <div class="row" style="align-items:flex-start;">
                      <span class="badge badge-accent">3</span>
                      <div>
                        <div class="strong small">{{ t('rag.stepRerank') }}</div>
                        <p class="muted small" style="margin:4px 0 0;">{{ t('rag.stepRerankDesc') }}</p>
                      </div>
                    </div>
                  </div>
                </div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:14px;">
                    <div class="row" style="align-items:flex-start;">
                      <span class="badge badge-accent">4</span>
                      <div>
                        <div class="strong small">{{ t('rag.stepExtract') }}</div>
                        <p class="muted small" style="margin:4px 0 0;">{{ t('rag.stepExtractDesc') }}</p>
                      </div>
                    </div>
                  </div>
                </div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);grid-column:1 / -1;">
                  <div class="card-body" style="padding:14px;">
                    <div class="row" style="align-items:flex-start;">
                      <span class="badge badge-accent">5</span>
                      <div>
                        <div class="strong small">{{ t('rag.stepGuard') }}</div>
                        <p class="muted small" style="margin:4px 0 0;">{{ t('rag.stepGuardDesc') }}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 算法卡片 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('rag.algorithms') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="strong small">BM25</span><span class="faint small">k1={{ config.bm25.k1 || 1.5 }} · b={{ config.bm25.b || 0.75 }}</span></div>
                <p class="muted small">{{ t('rag.bm25Desc') }}</p>
                <div class="divider"></div>
                <div class="kv"><span class="strong small">TF-IDF</span><span class="faint small">L2 · cosine</span></div>
                <p class="muted small">{{ t('rag.tfidfDesc') }}</p>
                <div class="divider"></div>
                <div class="kv"><span class="strong small">LSA (SVD)</span><span class="faint small">{{ config.lsa_weight || 0.38 }} weight</span></div>
                <p class="muted small">{{ t('rag.lsaDesc') }}</p>
                <div class="divider"></div>
                <div class="kv"><span class="strong small">{{ t('rag.extract') }}</span><span class="faint small">sentence scoring</span></div>
                <p class="muted small" style="margin-bottom:0;">{{ t('rag.extractDesc') }}</p>
              </div>
            </section>

            <div class="stack">
              <!-- ↓ 融合权重 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('rag.weights') }}</div></div>
                <div class="card-body">
                  <div class="between"><span class="small">TF-IDF</span><span class="mono small">{{ percent(config.tfidf_weight || 0.45) }}%</span></div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(config.tfidf_weight || 0.45) + '%' }"></div></div>
                  <div class="between mt-16"><span class="small">BM25</span><span class="mono small">{{ percent(config.bm25_weight || 0.55) }}%</span></div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(config.bm25_weight || 0.55) + '%' }"></div></div>
                  <div class="divider"></div>
                  <div class="between"><span class="small">{{ t('rag.hybrid') }}</span><span class="mono small">{{ percent(config.hybrid_weight || 0.62) }}%</span></div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(config.hybrid_weight || 0.62) + '%' }"></div></div>
                  <div class="between mt-16"><span class="small">LSA</span><span class="mono small">{{ percent(config.lsa_weight || 0.38) }}%</span></div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(config.lsa_weight || 0.38) + '%' }"></div></div>
                  <p class="hint mt-16" style="margin-bottom:0;">{{ t('rag.weightHint') }}</p>
                </div>
              </section>

              <!-- ↓ 模型卡片 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('rag.modelCard') }}</div></div>
                <div class="card-body">
                  <div class="kv"><span class="faint">{{ t('rag.trainedAt') }}</span><span class="mono small">{{ model.trained_at || '—' }}</span></div>
                  <div class="kv"><span class="faint">{{ t('rag.chunkSize') }}</span><span class="mono small">{{ config.chunk_size }} / {{ config.chunk_overlap }}</span></div>
                  <div class="kv"><span class="faint">{{ t('rag.candidateK') }}</span><span class="mono small">{{ config.candidate_k }}</span></div>
                  <div class="kv"><span class="faint">{{ t('rag.minScore') }}</span><span class="mono small">{{ config.min_answer_score }}</span></div>
                  <div class="kv"><span class="faint">{{ t('rag.answerHit') }}</span><span class="mono small">{{ percent(metrics.answer_term_hit_rate) }}%</span></div>
                  <div class="kv"><span class="faint">Recall@3 / @5</span><span class="mono small">{{ percent(metrics.recall_at_3) }}% / {{ percent(metrics.recall_at_5) }}%</span></div>
                </div>
              </section>
            </div>
          </div>

          <!-- ↓ 逐题评估 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('rag.perQuestion') }}</div>
              <span class="badge">{{ perQuestion.length }}</span>
            </div>
            <div class="card-body flush">
              <div v-if="perQuestion.length === 0" class="table-empty">{{ t('rag.noEvaluation') }}</div>
              <div v-else class="table-wrap" style="max-height:380px;overflow-y:auto;">
                <table class="table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>{{ t('rag.questionCol') }}</th>
                      <th>{{ t('rag.section') }}</th>
                      <th>{{ t('rag.rank') }}</th>
                      <th>{{ t('rag.confidence') }}</th>
                      <th>{{ t('rag.termRate') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in perQuestion" :key="row.id">
                      <td class="mono">{{ row.id }}</td>
                      <td class="small">{{ row.question }}</td>
                      <td class="mono small">{{ row.expected_section }}</td>
                      <td>
                        <span class="badge" :class="row.recall_rank === 1 ? 'badge-success' : (row.recall_rank > 0 ? 'badge-warning' : 'badge-danger')">
                          {{ row.recall_rank || '—' }}
                        </span>
                      </td>
                      <td class="mono">{{ percent(row.confidence) }}%</td>
                      <td class="mono">{{ percent(row.answer_term_rate) }}%</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 局限性 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('rag.limitations') }}</div></div>
            <div class="card-body">
              <ul class="muted small" style="padding-left:18px;margin:0;line-height:1.9;">
                <li>{{ t('rag.limit1') }}</li>
                <li>{{ t('rag.limit2') }}</li>
                <li>{{ t('rag.limit3') }}</li>
                <li>{{ t('rag.limit4') }}</li>
                <li>{{ t('rag.limit5') }}</li>
              </ul>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,  // ↑ 平台对象。
                model: null,      // ↑ 模型卡片。
                stats: null,      // ↑ 知识库统计。
                loading: false,   // ↑ 加载状态。
                error: "",        // ↑ 错误信息。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 模型指标：缺少训练产物时返回空对象。
            metrics() {
                return (this.model && this.model.metrics) || {};
            },
            // ↓ 模型参数：给 BM25 提供默认值，避免训练产物缺失时模板访问 undefined。
            config() {
                // ↓ 原始配置。
                const source = (this.model && this.model.config) || {};
                // ↓ 合并默认值，并保证 bm25 子对象一定存在。
                return Object.assign({bm25: {k1: 1.5, b: 0.75}}, source, {
                    bm25: Object.assign({k1: 1.5, b: 0.75}, source.bm25 || {}),
                });
            },
            // ↓ 拒答准确率。
            refusalAccuracy() {
                return (this.model && this.model.refusal && this.model.refusal.refusal_accuracy) || 0;
            },
            // ↓ 逐题评估结果。
            perQuestion() {
                return (this.metrics.per_question || []);
            },
        },
        // ↓ 挂载：加载模型与统计。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            percent: percent,
            // ↓ 加载数据。
            async load() {
                // ↓ 进入加载状态。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 并行请求模型与统计。
                    const [model, stats] = await Promise.all([
                        window.AIP.api.get("/api/domain/model"),
                        window.AIP.api.get("/api/domain/stats"),
                    ]);
                    // ↓ 保存。
                    this.model = model;
                    this.stats = stats;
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
       五、注册页面与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入问答页。
        home: "qa",
        // ↓ 四个业务视图。
        views: [
            {
                key: "qa",
                icon: "search",
                label: {en: "Ask the handbook", zh: "文档问答"},
                roles: ["user", "admin"],
                component: AskView
            },
            {
                key: "documents",
                icon: "database",
                label: {en: "Knowledge base", zh: "知识库"},
                roles: ["user", "admin"],
                component: DocumentsView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "问答历史"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & metrics", zh: "方法与指标"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：所有可见文字都提供中英文。
        i18n: {
            en: {
                "rag.title": "Document Q&A with citations",
                "rag.subtitle": "Ask the networking handbook. Every answer is extracted from a retrieved paragraph, with section and paragraph citations, or refused when the evidence is too weak.",
                "rag.askCard": "Ask a question",
                "rag.offline": "Offline RAG",
                "rag.question": "Question",
                "rag.questionPlaceholder": "e.g. How does the TCP three-way handshake work?",
                "rag.askHint": "Ctrl+Enter to ask. Questions outside the handbook are refused instead of guessed.",
                "rag.samples": "Sample questions",
                "rag.noSamples": "No sample questions available.",
                "rag.groundedHint": "Answers are grounded in retrieved text only.",
                "rag.ask": "Ask",
                "rag.asking": "Retrieving…",
                "rag.clear": "Clear",
                "rag.how": "How the answer is produced",
                "rag.step1": "Split documents into overlapping sentence chunks.",
                "rag.step2": "Recall candidates with BM25 and TF-IDF cosine.",
                "rag.step3": "Re-rank candidates with LSA semantic similarity.",
                "rag.step4": "Score sentences and extract the answer span.",
                "rag.step5": "Attach paragraph citations, confidence, or refuse.",
                "rag.emptyTitle": "Ready for a grounded answer",
                "rag.emptyText": "Pick a sample question or type your own. The system will only answer from the current knowledge base.",
                "rag.guard": "Hallucination guard",
                "rag.answer": "Answer",
                "rag.refused": "Refused",
                "rag.grounded": "Grounded",
                "rag.refusedTitle": "The evidence is not strong enough",
                "rag.refusedHint": "Try a protocol covered by the handbook, or add a document that contains the answer.",
                "rag.confidence": "Confidence",
                "rag.high": "High",
                "rag.medium": "Medium",
                "rag.low": "Low",
                "rag.latency": "Latency",
                "rag.coverage": "term coverage",
                "rag.citationCount": "citations",
                "rag.secondary": "Chinese gist",
                "rag.copy": "Copy answer",
                "rag.copied": "Answer copied.",
                "rag.copyFailed": "Could not copy the answer.",
                "rag.citations": "Citations",
                "rag.noCitations": "No citation was produced.",
                "rag.section": "Section",
                "rag.paragraph": "Paragraph",
                "rag.evidence": "Retrieved chunks",
                "rag.chunks": "chunks",
                "rag.show": "Show",
                "rag.hide": "Hide",
                "rag.hybrid": "Hybrid",
                "rag.tfidf": "TF-IDF",
                "rag.bm25": "BM25",
                "rag.lsa": "LSA",
                "rag.chunkDetail": "Source paragraph",
                "rag.error": "Request failed",
                "rag.retry": "Try again",
                "rag.needQuestion": "Please type a question first.",
                "rag.refusedToast": "Insufficient evidence: the answer was refused on purpose.",
                "rag.documents": "Knowledge base",
                "rag.documentsSub": "Every document is chunked, indexed, and searchable by the same hybrid retriever.",
                "rag.statsDocs": "Documents",
                "rag.statsChunks": "Chunks",
                "rag.statsSections": "Sections",
                "rag.statsVocab": "Vocabulary",
                "rag.avgChunk": "Avg.",
                "rag.addDoc": "Add a document",
                "rag.docTitle": "Title",
                "rag.docTitlePlaceholder": "A short descriptive title",
                "rag.docContent": "Document text",
                "rag.docContentPlaceholder": "Paste at least 120 characters. Markdown headings become sections and citations.",
                "rag.chooseFile": "Or choose a text file",
                "rag.fileHint": "Accepted: .txt, .md, .log, .csv, .json up to 400 KB. PDF/DOCX should be pasted as text.",
                "rag.badFileType": "Unsupported file type.",
                "rag.fileTooLarge": "The file is larger than 400 KB.",
                "rag.fileReadError": "Could not read the file.",
                "rag.fileLoaded": "File loaded into the editor.",
                "rag.charCount": "Characters:",
                "rag.minChars": "Minimum 120 characters",
                "rag.privacy": "Everything stays on this machine.",
                "rag.add": "Add to knowledge base",
                "rag.adding": "Indexing…",
                "rag.addedToast": "Document added and indexed.",
                "rag.tooShort": "Please provide at least 120 characters.",
                "rag.docList": "Documents",
                "rag.noDocs": "No documents yet",
                "rag.noDocsText": "Paste a document on the left to extend the knowledge base.",
                "rag.chars": "chars",
                "rag.owner": "Owner",
                "rag.seed": "Seed",
                "rag.upload": "Upload",
                "rag.paste": "Paste",
                "rag.view": "View",
                "rag.seedProtected": "The seeded handbook cannot be deleted.",
                "rag.deleteDocConfirm": "Delete this document and all of its chunks?",
                "rag.history": "Question history",
                "rag.historySub": "Every question, answer, confidence, and refusal is stored locally for review.",
                "rag.noHistory": "No questions yet",
                "rag.noHistoryText": "Ask a question in the document Q&A view.",
                "rag.questionCol": "Question",
                "rag.result": "Result",
                "rag.refusedCol": "Refused",
                "rag.deleteHistoryConfirm": "Delete this history record?",
                "rag.historyDetail": "Answer detail",
                "rag.method": "Method and metrics",
                "rag.methodSub": "The complete offline pipeline, the fusion weights, the seeded evaluation, and the honest limitations.",
                "rag.pipeline": "RAG pipeline",
                "rag.stepChunk": "1. Chunking",
                "rag.stepChunkDesc": "Sections are split into 420-character sentence windows with 80 characters of overlap, so definitions are never cut in half.",
                "rag.stepRecall": "2. Hybrid recall",
                "rag.stepRecallDesc": "BM25 and TF-IDF cosine each rank chunks; their normalized scores are fused 55% / 45%.",
                "rag.stepRerank": "3. LSA re-ranking",
                "rag.stepRerankDesc": "TF-IDF vectors are projected by truncated SVD; semantic similarity re-ranks the top 12 candidates.",
                "rag.stepExtract": "4. Extractive answer",
                "rag.stepExtractDesc": "Each sentence is scored by question-word overlap and semantic similarity; the best two or three sentences form the answer.",
                "rag.stepGuard": "5. Hallucination guard",
                "rag.stepGuardDesc": "If retrieval is weak, coverage is low, or no sentence supports the question, the system refuses explicitly instead of guessing.",
                "rag.algorithms": "Algorithms",
                "rag.bm25Desc": "BM25 saturates term frequency and normalizes by document length, making it robust for short protocol definitions.",
                "rag.tfidfDesc": "TF measures term frequency inside a chunk; IDF down-weights common words. L2 normalization makes cosine similarity a dot product.",
                "rag.lsaDesc": "Truncated SVD keeps the strongest 32 latent directions, pulling synonyms and paraphrases closer in semantic space.",
                "rag.extract": "Extractive QA",
                "rag.extractDesc": "The answer is copied from cited sentences, never generated, so every claim can be checked in the original paragraph.",
                "rag.weights": "Score fusion",
                "rag.weightHint": "Weights are fixed after evaluation, not tuned per question, so the same behaviour can be reproduced offline.",
                "rag.modelCard": "Model card",
                "rag.trainedAt": "Trained at",
                "rag.chunkSize": "Chunk / overlap",
                "rag.candidateK": "Candidates",
                "rag.minScore": "Min retrieval score",
                "rag.answerHit": "Answer term hit",
                "rag.perQuestion": "Seeded evaluation",
                "rag.noEvaluation": "No evaluation data.",
                "rag.rank": "Recall rank",
                "rag.termRate": "Term hit",
                "rag.recallFoot": "expected section ranked first",
                "rag.mrrFoot": "mean reciprocal rank",
                "rag.refusalAccuracy": "Refusal accuracy",
                "rag.refusalFoot": "out-of-domain probes refused",
                "rag.recall1": "Recall@1",
                "rag.limitations": "Limitations",
                "rag.limit1": "Lexical retrieval can miss a question that uses entirely different wording and has no shared vocabulary.",
                "rag.limit2": "Answers are extractive: the system quotes existing sentences and cannot synthesize a new explanation.",
                "rag.limit3": "Chinese summaries are authored for the seeded handbook; user documents without summaries may answer in their source language only.",
                "rag.limit4": "PDF and DOCX are not parsed at runtime; paste the text or upload a plain-text file.",
                "rag.limit5": "Evaluation is on 20 seeded questions for the built-in handbook; user-added documents change the index but not these reported metrics.",
                "rag.usage": "Usage",
                "rag.queries": "Questions",
                "rag.refusalRate": "Refusal rate",
                "rag.avgLatency": "Average latency",
                "rag.englishSource": "English source",
            },
            zh: {
                "rag.title": "带引用的文档问答",
                "rag.subtitle": "向网络协议手册提问。每个答案都从召回的段落中抽取，并标注章节与段落；证据不足时会明确拒答。",
                "rag.askCard": "提出问题",
                "rag.offline": "离线 RAG",
                "rag.question": "问题",
                "rag.questionPlaceholder": "例如：TCP 三次握手是怎样进行的？",
                "rag.askHint": "Ctrl+Enter 发送。手册之外的问题会被拒答，而不是猜测。",
                "rag.samples": "示例问题",
                "rag.noSamples": "暂无示例问题。",
                "rag.groundedHint": "答案只依据检索到的原文。",
                "rag.ask": "提问",
                "rag.asking": "检索中…",
                "rag.clear": "清空",
                "rag.how": "答案是如何产生的",
                "rag.step1": "把文档切成带重叠的句子块。",
                "rag.step2": "用 BM25 与 TF-IDF 余弦混合召回候选。",
                "rag.step3": "用 LSA 语义相似度对候选重排。",
                "rag.step4": "对句子打分并抽取答案片段。",
                "rag.step5": "附上段落引用与置信度，或明确拒答。",
                "rag.emptyTitle": "随时开始有据可查的问答",
                "rag.emptyText": "选择示例问题或输入自己的问题；系统只根据当前知识库回答。",
                "rag.guard": "幻觉防护",
                "rag.answer": "答案",
                "rag.refused": "已拒答",
                "rag.grounded": "有据回答",
                "rag.refusedTitle": "证据强度不足",
                "rag.refusedHint": "请尝试手册覆盖的协议，或先添加包含答案的文档。",
                "rag.confidence": "置信度",
                "rag.high": "高",
                "rag.medium": "中",
                "rag.low": "低",
                "rag.latency": "耗时",
                "rag.coverage": "关键词覆盖率",
                "rag.citationCount": "条引用",
                "rag.secondary": "中文要点",
                "rag.copy": "复制答案",
                "rag.copied": "答案已复制。",
                "rag.copyFailed": "复制失败。",
                "rag.citations": "引用",
                "rag.noCitations": "没有生成引用。",
                "rag.section": "章节",
                "rag.paragraph": "段落",
                "rag.evidence": "召回的证据块",
                "rag.chunks": "块",
                "rag.show": "展开",
                "rag.hide": "收起",
                "rag.hybrid": "混合分",
                "rag.tfidf": "TF-IDF",
                "rag.bm25": "BM25",
                "rag.lsa": "LSA",
                "rag.chunkDetail": "原文段落",
                "rag.error": "请求失败",
                "rag.retry": "重试",
                "rag.needQuestion": "请先输入问题。",
                "rag.refusedToast": "证据不足：系统按设计拒答。",
                "rag.documents": "知识库",
                "rag.documentsSub": "所有文档都会被切块、建索引，并由同一套混合检索器检索。",
                "rag.statsDocs": "文档数",
                "rag.statsChunks": "块数",
                "rag.statsSections": "章节数",
                "rag.statsVocab": "词表规模",
                "rag.avgChunk": "平均",
                "rag.addDoc": "添加文档",
                "rag.docTitle": "标题",
                "rag.docTitlePlaceholder": "一个简短、可识别的标题",
                "rag.docContent": "文档正文",
                "rag.docContentPlaceholder": "至少粘贴 120 个字符。Markdown 标题会被识别为章节并用于引用。",
                "rag.chooseFile": "或选择文本文件",
                "rag.fileHint": "支持 .txt、.md、.log、.csv、.json，最大 400 KB。PDF/DOCX 请先转成文本再粘贴。",
                "rag.badFileType": "不支持该文件类型。",
                "rag.fileTooLarge": "文件超过 400 KB。",
                "rag.fileReadError": "文件读取失败。",
                "rag.fileLoaded": "文件已读入编辑框。",
                "rag.charCount": "字符数：",
                "rag.minChars": "至少 120 个字符",
                "rag.privacy": "所有内容只保存在本机。",
                "rag.add": "加入知识库",
                "rag.adding": "正在建索引…",
                "rag.addedToast": "文档已加入并完成索引。",
                "rag.tooShort": "请至少输入 120 个字符。",
                "rag.docList": "文档列表",
                "rag.noDocs": "还没有文档",
                "rag.noDocsText": "在左侧粘贴文档即可扩展知识库。",
                "rag.chars": "字符",
                "rag.owner": "归属",
                "rag.seed": "内置",
                "rag.upload": "上传",
                "rag.paste": "粘贴",
                "rag.view": "查看",
                "rag.seedProtected": "内置手册不允许删除。",
                "rag.deleteDocConfirm": "确定删除该文档及其全部块？",
                "rag.history": "问答历史",
                "rag.historySub": "每次提问的答案、置信度与拒答原因都会保存在本地，便于回顾。",
                "rag.noHistory": "还没有提问记录",
                "rag.noHistoryText": "先到文档问答页提一个问题。",
                "rag.questionCol": "问题",
                "rag.result": "结果",
                "rag.refusedCol": "拒答",
                "rag.deleteHistoryConfirm": "确定删除这条历史记录？",
                "rag.historyDetail": "答案详情",
                "rag.method": "方法与指标",
                "rag.methodSub": "完整的离线流水线、融合权重、种子评估与诚实的局限性说明。",
                "rag.pipeline": "RAG 流水线",
                "rag.stepChunk": "1. 文档切分",
                "rag.stepChunkDesc": "章节按 420 字符的句子窗口切块，块间重叠 80 字符，保证定义不会被截断。",
                "rag.stepRecall": "2. 混合召回",
                "rag.stepRecallDesc": "BM25 与 TF-IDF 余弦分别排序，再按 55% / 45% 融合归一化分数。",
                "rag.stepRerank": "3. LSA 重排",
                "rag.stepRerankDesc": "用截断 SVD 把 TF-IDF 向量投影到语义空间，对前 12 个候选重新排序。",
                "rag.stepExtract": "4. 抽取式回答",
                "rag.stepExtractDesc": "逐句计算问题词覆盖与语义相似度，取最好的两三句组成答案。",
                "rag.stepGuard": "5. 幻觉防护",
                "rag.stepGuardDesc": "检索分过低、覆盖率不足或没有句子支撑时，系统明确拒答而不是猜测。",
                "rag.algorithms": "算法",
                "rag.bm25Desc": "BM25 对词频做饱和处理并按文档长度归一，适合短小的协议定义。",
                "rag.tfidfDesc": "TF 衡量块内词频，IDF 降低常见词权重；L2 归一化后余弦相似度等价于点积。",
                "rag.lsaDesc": "截断 SVD 保留 32 个最强潜在语义方向，把同义与近义表达拉近。",
                "rag.extract": "抽取式问答",
                "rag.extractDesc": "答案直接取自引用句，不生成新句子，因此每条结论都能回到原文核对。",
                "rag.weights": "分数融合",
                "rag.weightHint": "权重在评估后固定，不按问题动态调整，保证离线指标可复现。",
                "rag.modelCard": "模型卡片",
                "rag.trainedAt": "训练时间",
                "rag.chunkSize": "块长 / 重叠",
                "rag.candidateK": "候选数",
                "rag.minScore": "最低检索分",
                "rag.answerHit": "答案术语命中",
                "rag.perQuestion": "种子评估明细",
                "rag.noEvaluation": "暂无评估数据。",
                "rag.rank": "召回名次",
                "rag.termRate": "术语命中",
                "rag.recallFoot": "期望章节排在第一",
                "rag.mrrFoot": "平均倒数排名",
                "rag.refusalAccuracy": "拒答准确率",
                "rag.refusalFoot": "领域外问题被拒答",
                "rag.recall1": "Recall@1",
                "rag.limitations": "局限性",
                "rag.limit1": "纯词面检索可能漏掉用词完全不同、且没有共享词表的问题。",
                "rag.limit2": "答案是抽取式的：系统引用已有句子，不能合成全新的解释。",
                "rag.limit3": "中文摘要只为内置手册编写；没有摘要的用户文档可能只能用原文语言回答。",
                "rag.limit4": "运行时不解析 PDF/DOCX，请粘贴文本或上传纯文本文件。",
                "rag.limit5": "评估基于内置手册的 20 道种子问题；新增文档会改变索引，但不会改变这里报告的指标。",
                "rag.usage": "使用情况",
                "rag.queries": "提问数",
                "rag.refusalRate": "拒答率",
                "rag.avgLatency": "平均耗时",
                "rag.englishSource": "英文原文",
            },
        },
    };
})();
