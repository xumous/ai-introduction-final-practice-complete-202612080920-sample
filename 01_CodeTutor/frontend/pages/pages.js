/* ==========================================================================
   pages.js —— 代码导师智能体的业务页面

   页面结构：
   - Tutor workspace：提交代码/错误日志，展示分类、判断路径、三级提示、静态发现、
     概念图谱与追问对话；
   - History：历史会话列表与详情；
   - Knowledge：Python 概念知识图谱；
   - Insights：个人学习统计与模型信息。

   平台能力通过 window.AIP 访问（该对象在 shell.js 中创建，组件运行时才使用，
   因此这里不会在文件加载阶段解构它）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式，尽早暴露拼写错误。

    // ↓ 把分类代码转成可读文案的辅助函数。
    function categoryLabel(category, locale) {
        // ↓ 词典。
        const map = {
            syntax: {en: "Syntax error", zh: "语法错误"},
            indentation: {en: "Indentation", zh: "缩进错误"},
            name: {en: "Undefined name", zh: "名字未定义"},
            type: {en: "Type mismatch", zh: "类型不匹配"},
            index: {en: "Index out of range", zh: "下标越界"},
            key: {en: "Missing key", zh: "字典键缺失"},
            attribute: {en: "Missing attribute", zh: "属性不存在"},
            value: {en: "Invalid value", zh: "取值非法"},
            import: {en: "Import problem", zh: "导入问题"},
            zero_division: {en: "Division by zero", zh: "除以零"},
            logic: {en: "Logic error", zh: "逻辑错误"},
        };
        // ↓ 取对应语言。
        return (map[category] || {en: category, zh: category})[locale] || category;
    }

    // ↓ 严重度对应的徽标样式。
    function severityBadge(severity) {
        // ↓ 映射。
        return severity === "high" ? "badge-danger" : (severity === "medium" ? "badge-warning" : "badge-info");
    }

    /* ------------------------------------------------------------------
       一、导师工作台
       ------------------------------------------------------------------ */
    const TutorWorkspace = {
        // ↓ 组件名。
        name: "TutorWorkspace",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ct.title') }}</h1>
            <p class="page-sub">{{ t('ct.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('ct.newAnalysis') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：输入 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ct.yourAttempt') }}</div>
                <span class="badge badge-accent">{{ t('ct.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('ct.language') }}</label>
                    <select class="select" v-model="language">
                      <option value="python">Python</option>
                      <option value="java">Java</option>
                      <option value="cpp">C / C++</option>
                      <option value="other">Other</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ct.samples') }}</label>
                    <div class="row" style="flex-wrap:wrap;">
                      <button v-for="s in samples" :key="s.key" class="chip" @click="loadSample(s)">{{ s.label[locale] || s.label.en }}</button>
                    </div>
                  </div>
                </div>
                <div class="field">
                  <label class="label">{{ t('ct.code') }}</label>
                  <textarea class="textarea mono" v-model="code" rows="10" spellcheck="false" :placeholder="t('ct.codePlaceholder')"></textarea>
                </div>
                <div class="field">
                  <label class="label">{{ t('ct.errorLog') }}</label>
                  <textarea class="textarea mono" v-model="errorLog" rows="6" spellcheck="false" :placeholder="t('ct.errorPlaceholder')"></textarea>
                </div>
                <div class="row between">
                  <span class="hint">{{ t('ct.privacy') }}</span>
                  <button class="btn btn-primary" :disabled="loading" @click="analyze">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ t('ct.analyze') }}</span>
                  </button>
                </div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ct.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('ct.step1') }}</li>
                  <li>{{ t('ct.step2') }}</li>
                  <li>{{ t('ct.step3') }}</li>
                  <li>{{ t('ct.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果 -->
          <div class="stack">
            <div v-if="!analysis" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="book" :size="26" /></div>
                <div class="empty-title">{{ t('ct.emptyTitle') }}</div>
                <div class="empty-text">{{ t('ct.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">Decision tree</span>
                  <span class="badge">Knowledge graph</span>
                  <span class="badge">Socratic hints</span>
                </div>
              </div>
            </div>

            <template v-else>
              <!-- ↓ 判定卡 -->
              <section class="card">
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('ct.verdict') }}</div>
                      <div class="row" style="gap:10px;margin-top:4px;">
                        <span class="badge badge-danger" style="font-size:12.5px;padding:4px 10px;">{{ analysis.category_label[locale] || analysis.category_label.en }}</span>
                        <span class="mono small faint">{{ t('ct.confidence') }} {{ Math.round(analysis.confidence * 100) }}%</span>
                      </div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('ct.line') }}</div>
                      <div class="stat-value" style="font-size:24px;">{{ analysis.line_no || '—' }}</div>
                    </div>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: Math.round(analysis.confidence * 100) + '%', background: 'var(--danger)' }"></div></div>
                  <p class="muted small mt-16" style="margin-bottom:0;" v-if="analysis.exception || analysis.message">
                    <span class="mono">{{ analysis.exception }}</span>
                    <span v-if="analysis.message"> · {{ analysis.message }}</span>
                  </p>
                </div>
              </section>

              <!-- ↓ 判断路径 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ct.decisionPath') }}</div>
                  <span class="badge">{{ t('ct.explainable') }}</span>
                </div>
                <div class="card-body">
                  <div v-if="!analysis.tree_path || analysis.tree_path.length === 0" class="muted small">{{ t('ct.pathFallback') }}</div>
                  <div v-else class="stack" style="gap:6px;">
                    <div v-for="(step, i) in analysis.tree_path" :key="i" class="row" style="align-items:flex-start;">
                      <span class="badge" style="font-family:var(--font-mono);">{{ i + 1 }}</span>
                      <span class="small muted">
                        <span class="mono strong">{{ step.feature }}</span> = {{ step.value }}
                        <span class="faint"> vs {{ step.threshold }} → {{ step.direction === 'left' ? '≤' : '>' }}</span>
                        <span class="faint"> (n={{ step.samples }})</span>
                      </span>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 三级提示 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ct.hints') }}</div>
                  <button class="btn btn-sm btn-ghost" :disabled="revealed >= 3" @click="revealNext">
                    <Icon name="spark" :size="14" /> {{ revealed >= 3 ? t('ct.allRevealed') : t('ct.revealNext') }}
                  </button>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="(hint, i) in analysis.hints" :key="i" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between" style="margin-bottom:4px;">
                          <span class="badge" :class="i < revealed ? 'badge-accent' : ''">{{ t('ct.hint') }} {{ i + 1 }}</span>
                          <span v-if="i >= revealed" class="faint small">{{ t('ct.locked') }}</span>
                        </div>
                        <p v-if="i < revealed" class="small" style="margin:0;">{{ hint[locale] || hint.en }}</p>
                        <p v-else class="small faint" style="margin:0;">{{ t('ct.lockedText') }}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 静态发现 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('ct.findings') }}</div></div>
                <div class="card-body">
                  <div v-if="!analysis.findings || analysis.findings.length === 0" class="muted small">{{ t('ct.noFindings') }}</div>
                  <div v-else class="stack">
                    <div v-for="(f, i) in analysis.findings" :key="i" class="row" style="align-items:flex-start;">
                      <span class="badge" :class="severityBadge(f.severity)">{{ f.severity }}</span>
                      <div>
                        <div class="small">{{ f[locale === 'zh' ? 'message_zh' : 'message_en'] || f.message_en }}</div>
                        <div class="faint small mono" v-if="f.line">line {{ f.line }} · {{ f.rule }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 概念图谱 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ct.concepts') }}</div>
                  <span class="badge badge-accent">{{ t('ct.clickNode') }}</span>
                </div>
                <div class="card-body">
                  <div ref="graph" class="chart sm"></div>
                  <div v-if="selectedConcept" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="strong">{{ selectedConcept.label_en }} / {{ selectedConcept.label_zh }}</div>
                      <p class="small muted" style="margin:6px 0 0;">{{ locale === 'zh' ? selectedConcept.explain_zh : selectedConcept.explain_en }}</p>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 追问对话 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ct.chat') }}</div>
                  <div class="row">
                    <button class="btn btn-sm btn-ghost" @click="resolve" :disabled="resolved">
                      <Icon name="check" :size="14" /> {{ resolved ? t('ct.resolved') : t('ct.markResolved') }}
                    </button>
                  </div>
                </div>
                <div class="card-body">
                  <div class="chat" ref="chatBox">
                    <div v-for="(m, i) in messages" :key="i" class="bubble" :class="m.role === 'user' ? 'user' : 'bot'">
                      {{ m.content }}
                      <div class="bubble-meta">{{ m.role === 'user' ? t('ct.you') : t('ct.tutor') }}</div>
                    </div>
                    <div v-if="messages.length === 0" class="faint small center">{{ t('ct.chatEmpty') }}</div>
                  </div>
                  <div class="composer">
                    <textarea class="textarea" v-model="chatInput" rows="2" :placeholder="t('ct.chatPlaceholder')" @keydown.ctrl.enter="sendMessage"></textarea>
                    <button class="btn btn-primary" :disabled="sending || !chatInput.trim()" @click="sendMessage">
                      <span v-if="sending" class="btn-spinner"></span>
                      <Icon v-else name="send" :size="15" />
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('ct.chatHint') }}</div>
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
                AIP: window.AIP,
                language: "python",
                code: "",
                errorLog: "",
                loading: false,
                analysis: null,
                sessionId: 0,
                messages: [],
                samples: [],
                revealed: 1,
                chatInput: "",
                sending: false,
                resolved: false,
                selectedConcept: null,
                chart: null,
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
        },
        // ↓ 挂载：加载示例。
        mounted() {
            // ↓ 请求示例。
            window.AIP.api.get("/api/domain/tutor/samples").then((data) => {
                // ↓ 保存。
                this.samples = data.items || [];
            }).catch(() => {
            });
        },
        // ↓ 卸载：释放图表。
        beforeUnmount() {
            // ↓ 销毁 ECharts 实例。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 严重度徽标。
            severityBadge: severityBadge,
            // ↓ 载入示例。
            loadSample(sample) {
                // ↓ 填充。
                this.language = "python";
                this.code = sample.code;
                this.errorLog = sample.error_log;
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("ct.sampleLoaded"), "info");
            },
            // ↓ 重置。
            reset() {
                // ↓ 清空状态。
                this.analysis = null;
                this.sessionId = 0;
                this.messages = [];
                this.code = "";
                this.errorLog = "";
                this.revealed = 1;
                this.resolved = false;
                this.selectedConcept = null;
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 分析。
            async analyze() {
                // ↓ 至少一个输入。
                if (!this.code.trim() && !this.errorLog.trim()) {
                    window.AIP.toast(window.AIP.t("ct.needInput"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 加载。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/tutor/analyze", {
                        code: this.code,
                        error_log: this.errorLog,
                        language: this.language,
                        locale: window.AIP.state.locale,
                    });
                    // ↓ 保存。
                    this.analysis = data.analysis;
                    this.sessionId = data.session_id;
                    this.revealed = 1;
                    this.resolved = false;
                    this.selectedConcept = null;
                    // ↓ 拉取消息。
                    await this.loadMessages();
                    // ↓ 渲染图谱。
                    this.$nextTick(this.renderGraph);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ct.analyzed"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 加载消息。
            async loadMessages() {
                // ↓ 没会话则跳过。
                if (!this.sessionId) return;
                // ↓ 请求详情。
                const data = await window.AIP.api.get("/api/domain/tutor/sessions/" + this.sessionId);
                // ↓ 保存。
                this.messages = data.messages || [];
                // ↓ 滚动到底部。
                this.$nextTick(() => {
                    // ↓ 取容器。
                    const box = this.$refs.chatBox;
                    // ↓ 滚动。
                    if (box) box.scrollTop = box.scrollHeight;
                });
            },
            // ↓ 展示下一级提示。
            revealNext() {
                // ↓ 最多 3 级。
                if (this.revealed < 3) this.revealed += 1;
            },
            // ↓ 发送消息。
            async sendMessage() {
                // ↓ 校验。
                if (!this.chatInput.trim() || !this.sessionId || this.sending) return;
                // ↓ 内容。
                const content = this.chatInput.trim();
                // ↓ 清空输入。
                this.chatInput = "";
                // ↓ 本地追加。
                this.messages.push({role: "user", content: content});
                // ↓ 加载。
                this.sending = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/tutor/sessions/" + this.sessionId + "/messages", {
                        content: content,
                        locale: window.AIP.state.locale,
                    });
                    // ↓ 追加回复。
                    this.messages.push({role: "tutor", content: data.reply});
                    // ↓ 根据级别推进提示展示。
                    this.revealed = Math.min(3, Math.max(this.revealed, data.level || 1));
                    // ↓ 滚动。
                    this.$nextTick(() => {
                        const box = this.$refs.chatBox;
                        if (box) box.scrollTop = box.scrollHeight;
                    });
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sending = false;
                }
            },
            // ↓ 标记已解决。
            async resolve() {
                // ↓ 请求。
                try {
                    await window.AIP.api.post("/api/domain/tutor/sessions/" + this.sessionId + "/resolve", {});
                    // ↓ 状态。
                    this.resolved = true;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ct.resolveDone"), "success");
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 渲染概念图谱。
            renderGraph() {
                // ↓ 无分析或无容器则返回。
                if (!this.analysis || !this.$refs.graph) return;
                // ↓ 数据。
                const nodes = this.analysis.concepts.nodes || [];
                const edges = this.analysis.concepts.edges || [];
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 名称映射。
                const nameMap = {};
                // ↓ 节点数据。
                const data = nodes.map((node) => {
                    // ↓ 名称。
                    const name = locale === "zh" ? (node.label_zh || node.id) : (node.label_en || node.id);
                    // ↓ 记录。
                    nameMap[node.id] = name;
                    // ↓ 返回。
                    return {
                        id: node.id,
                        name: name,
                        symbolSize: node.id && (this.analysis.concepts.focus || []).indexOf(node.id) >= 0 ? 30 : 20,
                        itemStyle: {color: (this.analysis.concepts.focus || []).indexOf(node.id) >= 0 ? window.AIP.accent() : "#94a3b8"},
                        raw: node,
                    };
                });
                // ↓ 边数据。
                const links = edges.map((edge) => ({
                    source: edge.source,
                    target: edge.target,
                    value: edge.relation,
                    lineStyle: {color: "#cbd5e1", width: 1.2, curveness: 0.08},
                }));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {formatter: (params) => params.dataType === "edge" ? params.data.value : params.name},
                    series: [{
                        type: "graph",
                        layout: "force",
                        roam: true,
                        draggable: true,
                        data: data,
                        links: links,
                        label: {show: true, fontSize: 10, color: "#64748b"},
                        force: {repulsion: 210, edgeLength: [70, 130], gravity: 0.08},
                        emphasis: {focus: "adjacency", lineStyle: {width: 2}},
                    }],
                };
                // ↓ 初始化。
                if (this.chart) this.chart.dispose();
                this.chart = window.AIP.chart(this.$refs.graph, option);
                // ↓ 点击节点。
                if (this.chart) {
                    this.chart.on("click", (params) => {
                        // ↓ 只处理节点。
                        if (params.dataType !== "node") return;
                        // ↓ 找到原始节点。
                        const node = nodes.find((n) => n.id === params.data.id);
                        // ↓ 保存。
                        this.selectedConcept = node || null;
                    });
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       二、历史会话
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "CodeTutorHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ct.history') }}</h1>
            <p class="page-sub">{{ t('ct.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>
        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('ct.noHistory') }}</div>
              <div class="empty-text">{{ t('ct.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('ct.category') }}</th>
                    <th>{{ t('ct.confidence') }}</th>
                    <th>{{ t('common.status') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td><span class="badge badge-accent">{{ categoryLabel(item.category, locale) }}</span></td>
                    <td class="mono">{{ Math.round(item.confidence * 100) }}%</td>
                    <td><span class="badge" :class="item.resolved ? 'badge-success' : 'badge-warning'">{{ item.resolved ? t('ct.resolved') : t('ct.open') }}</span></td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('ct.view') }}</button>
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
              <div class="modal-title">{{ categoryLabel(detail.session.category, locale) }} · {{ detail.session.analysis?.line_no ? ('line ' + detail.session.analysis.line_no) : '' }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('ct.code') }}</div>
                  <pre class="code">{{ detail.session.code || '—' }}</pre>
                  <div class="label mt-16">{{ t('ct.errorLog') }}</div>
                  <pre class="code" style="max-height:180px;">{{ detail.session.error_log || '—' }}</pre>
                </div>
                <div>
                  <div class="label">{{ t('ct.hints') }}</div>
                  <div class="stack">
                    <div v-for="(h, i) in (detail.session.analysis?.hints || [])" :key="i" class="card" style="box-shadow:none;">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="badge badge-accent" style="margin-bottom:4px;">{{ t('ct.hint') }} {{ i + 1 }}</div>
                        <div class="small">{{ h[locale] || h.en }}</div>
                      </div>
                    </div>
                  </div>
                  <div class="label mt-16">{{ t('ct.chat') }}</div>
                  <div class="stack" style="max-height:220px;overflow-y:auto;">
                    <div v-for="(m, i) in detail.messages" :key="i" class="small">
                      <span class="badge" :class="m.role === 'user' ? 'badge-info' : 'badge-accent'">{{ m.role }}</span>
                      <span class="muted">{{ m.content }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
              <button class="btn btn-primary" v-if="!detail.session.resolved" @click="resolveOne">{{ t('ct.markResolved') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {AIP: window.AIP, items: [], loading: false, detail: null};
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
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            categoryLabel: categoryLabel,
            fmtDate() {
                // ↓ 复用平台格式化。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            async load() {
                // ↓ 加载。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/tutor/sessions");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            async open(item) {
                // ↓ 详情。
                try {
                    this.detail = await window.AIP.api.get("/api/domain/tutor/sessions/" + item.id);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            close() {
                // ↓ 关闭。
                this.detail = null;
            },
            async remove(item) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("ct.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/tutor/sessions/" + item.id);
                    // ↓ 提示并刷新。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    this.load();
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            async resolveOne() {
                // ↓ 标记。
                try {
                    await window.AIP.api.post("/api/domain/tutor/sessions/" + this.detail.session.id + "/resolve", {});
                    // ↓ 更新本地。
                    this.detail.session.resolved = true;
                    // ↓ 刷新列表。
                    this.load();
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ct.resolveDone"), "success");
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、概念知识图谱
       ------------------------------------------------------------------ */
    const KnowledgeView = {
        // ↓ 组件名。
        name: "CodeTutorKnowledge",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ct.knowledge') }}</h1>
            <p class="page-sub">{{ t('ct.knowledgeSub') }}</p>
          </div>
        </div>
        <div class="split">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('ct.conceptMap') }}</div><span class="badge">{{ nodes.length }} {{ t('ct.nodes') }}</span></div>
            <div class="card-body">
              <div ref="graph" class="chart lg"></div>
            </div>
          </section>
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ct.conceptDetail') }}</div></div>
              <div class="card-body">
                <div v-if="!selected" class="muted small">{{ t('ct.clickNode') }}</div>
                <template v-else>
                  <div class="strong">{{ selected.label_en }} / {{ selected.label_zh }}</div>
                  <p class="small muted mt-8">{{ locale === 'zh' ? selected.explain_zh : selected.explain_en }}</p>
                  <div class="row mt-8">
                    <span class="badge badge-accent">{{ selected.group }}</span>
                  </div>
                </template>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ct.allConcepts') }}</div></div>
              <div class="card-body" style="max-height:420px;overflow-y:auto;">
                <div class="stack" style="gap:6px;">
                  <button v-for="node in nodes" :key="node.id" class="nav-item" style="color:var(--muted);background:var(--surface-2);" @click="select(node)">
                    <Icon name="book" :size="15" />
                    <span>{{ locale === 'zh' ? node.label_zh : node.label_en }}</span>
                  </button>
                </div>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {AIP: window.AIP, nodes: [], edges: [], selected: null, chart: null};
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
            // ↓ 加载图。
            this.load();
        },
        // ↓ 卸载。
        beforeUnmount() {
            // ↓ 销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            async load() {
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.get("/api/domain/tutor/knowledge");
                    // ↓ 保存。
                    this.nodes = data.nodes || [];
                    this.edges = data.edges || [];
                    // ↓ 默认选中第一个。
                    this.selected = this.nodes[0] || null;
                    // ↓ 渲染。
                    this.$nextTick(this.renderGraph);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            select(node) {
                // ↓ 选中。
                this.selected = node;
            },
            renderGraph() {
                // ↓ 容器。
                if (!this.$refs.graph) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 节点。
                const data = this.nodes.map((node) => ({
                    id: node.id,
                    name: locale === "zh" ? node.label_zh : node.label_en,
                    symbolSize: 18 + (this.edges.filter((e) => e.source === node.id || e.target === node.id).length * 2),
                    itemStyle: {color: node.group === "foundation" ? "#4F46E5" : (node.group === "data" ? "#0F766E" : (node.group === "control" ? "#B45309" : "#6D28D9"))},
                }));
                // ↓ 边。
                const links = this.edges.map((e) => ({source: e.source, target: e.target, value: e.relation}));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {},
                    series: [{
                        type: "graph",
                        layout: "force",
                        roam: true,
                        draggable: true,
                        data: data,
                        links: links,
                        label: {show: true, fontSize: 10, color: "#64748b"},
                        force: {repulsion: 240, edgeLength: [80, 140], gravity: 0.06},
                        emphasis: {focus: "adjacency", lineStyle: {width: 2}},
                    }],
                };
                // ↓ 初始化。
                if (this.chart) this.chart.dispose();
                this.chart = window.AIP.chart(this.$refs.graph, option);
                // ↓ 点击。
                if (this.chart) {
                    this.chart.on("click", (params) => {
                        if (params.dataType !== "node") return;
                        const node = this.nodes.find((n) => n.id === params.data.id);
                        if (node) this.selected = node;
                    });
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、学习统计
       ------------------------------------------------------------------ */
    const InsightsView = {
        // ↓ 组件名。
        name: "CodeTutorInsights",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ct.insights') }}</h1>
            <p class="page-sub">{{ t('ct.insightsSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>
        <div class="grid grid-3" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('ct.totalSessions') }}</div>
            <div class="stat-value">{{ stats.total }}</div>
            <div class="stat-foot">{{ t('ct.solved') }} {{ stats.solved }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ct.modelAccuracy') }}</div>
            <div class="stat-value">{{ Math.round(stats.model.accuracy * 100) }}%</div>
            <div class="stat-foot">{{ stats.model.features }} features · {{ stats.model.labels }} classes</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ct.topCategory') }}</div>
            <div class="stat-value" style="font-size:20px;">{{ stats.by_category.length ? categoryLabel(stats.by_category[0].category, locale) : '—' }}</div>
            <div class="stat-foot">{{ stats.by_category.length ? stats.by_category[0].count : 0 }} {{ t('ct.sessions') }}</div>
          </div>
        </div>
        <div class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('ct.byCategory') }}</div></div>
            <div class="card-body"><div ref="pie" class="chart"></div></div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('ct.modelInfo') }}</div></div>
            <div class="card-body">
              <div class="kv"><span class="faint">{{ t('ct.algorithm') }}</span><span class="mono">CART decision tree</span></div>
              <div class="kv"><span class="faint">{{ t('ct.accuracy') }}</span><span class="mono">{{ Math.round((stats?.model.accuracy || 0) * 100) }}%</span></div>
              <div class="kv"><span class="faint">{{ t('ct.features') }}</span><span class="mono">{{ stats?.model.features }}</span></div>
              <div class="kv"><span class="faint">{{ t('ct.classes') }}</span><span class="mono">{{ stats?.model.labels }}</span></div>
              <div class="divider"></div>
              <p class="hint" style="margin:0;">{{ t('ct.modelNote') }}</p>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {AIP: window.AIP, stats: null, chart: null};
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
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载。
        beforeUnmount() {
            // ↓ 销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            categoryLabel: categoryLabel,
            async load() {
                // ↓ 请求。
                try {
                    this.stats = await window.AIP.api.get("/api/domain/tutor/insights");
                    // ↓ 渲染。
                    this.$nextTick(this.renderPie);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            renderPie() {
                // ↓ 容器。
                if (!this.$refs.pie || !this.stats) return;
                // ↓ 数据。
                const rows = this.stats.by_category.map((row) => ({
                    name: categoryLabel(row.category, this.locale),
                    value: row.count
                }));
                // ↓ 空数据提示。
                if (rows.length === 0) return;
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "item"},
                    series: [{
                        type: "pie",
                        radius: ["46%", "72%"],
                        itemStyle: {borderColor: "transparent", borderWidth: 2},
                        label: {fontSize: 11, color: "#64748b"},
                        data: rows,
                    }],
                };
                // ↓ 初始化。
                if (this.chart) this.chart.dispose();
                this.chart = window.AIP.chart(this.$refs.pie, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入导师工作台。
        home: "tutor",
        // ↓ 视图列表。
        views: [
            {
                key: "tutor",
                icon: "spark",
                label: {en: "Tutor workspace", zh: "导师工作台"},
                roles: ["user", "admin"],
                component: TutorWorkspace
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史会话"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "knowledge",
                icon: "book",
                label: {en: "Knowledge graph", zh: "概念图谱"},
                roles: ["user", "admin"],
                component: KnowledgeView
            },
            {
                key: "insights",
                icon: "chart",
                label: {en: "Insights", zh: "学习统计"},
                roles: ["user", "admin"],
                component: InsightsView
            },
        ],
        // ↓ 项目文案。
        i18n: {
            en: {
                "ct.title": "Code Tutor Agent",
                "ct.subtitle": "Paste your code and the error log. The agent locates the problem and teaches you to fix it, without handing over the answer.",
                "ct.yourAttempt": "Your attempt",
                "ct.language": "Language",
                "ct.samples": "Load a sample",
                "ct.code": "Code",
                "ct.codePlaceholder": "Paste your code here…",
                "ct.errorLog": "Error log / traceback",
                "ct.errorPlaceholder": "Paste the compiler or runtime output here…",
                "ct.analyze": "Analyze with the tutor",
                "ct.newAnalysis": "New analysis",
                "ct.offline": "Offline model",
                "ct.privacy": "Everything stays on this machine.",
                "ct.howItWorks": "How the tutor thinks",
                "ct.step1": "Parse the traceback and locate the failing line.",
                "ct.step2": "Classify the error with a trained decision tree.",
                "ct.step3": "Check the code with AST-based static analysis.",
                "ct.step4": "Guide you with three escalating hints, never the full answer.",
                "ct.emptyTitle": "Ready when you are",
                "ct.emptyText": "Submit an attempt and an error log. If you only have code, the static analyzer will still find suspicious lines.",
                "ct.verdict": "Diagnosis",
                "ct.confidence": "confidence",
                "ct.line": "Line",
                "ct.decisionPath": "Why this diagnosis",
                "ct.explainable": "Explainable path",
                "ct.pathFallback": "The rule layer produced this diagnosis directly.",
                "ct.hints": "Hint ladder",
                "ct.revealNext": "Reveal next hint",
                "ct.allRevealed": "All hints revealed",
                "ct.hint": "Hint",
                "ct.locked": "Locked",
                "ct.lockedText": "Reveal the previous hint first. Thinking before seeing is the point.",
                "ct.findings": "Static findings",
                "ct.noFindings": "No additional issues found by static analysis.",
                "ct.concepts": "Related concepts",
                "ct.clickNode": "Click a node",
                "ct.chat": "Ask a follow-up",
                "ct.you": "You",
                "ct.tutor": "Tutor",
                "ct.chatEmpty": "No follow-up messages yet.",
                "ct.chatPlaceholder": "What did you try? What do you expect? (Ctrl+Enter to send)",
                "ct.chatHint": "The tutor replies with questions and hints, not final code.",
                "ct.markResolved": "Mark resolved",
                "ct.resolved": "Resolved",
                "ct.open": "Open",
                "ct.history": "Session history",
                "ct.historySub": "Every analysis is stored locally so you can review your own thinking.",
                "ct.noHistory": "No sessions yet",
                "ct.noHistoryText": "Run your first analysis in the tutor workspace.",
                "ct.category": "Category",
                "ct.view": "View",
                "ct.deleteConfirm": "Delete this session and its messages?",
                "ct.knowledge": "Python concept graph",
                "ct.knowledgeSub": "Concepts are connected by prerequisites and dependencies. Click a node to read the explanation.",
                "ct.conceptMap": "Concept map",
                "ct.nodes": "nodes",
                "ct.conceptDetail": "Concept detail",
                "ct.allConcepts": "All concepts",
                "ct.insights": "Learning insights",
                "ct.insightsSub": "See which error types you meet most and how many you have resolved.",
                "ct.totalSessions": "Total sessions",
                "ct.solved": "resolved",
                "ct.modelAccuracy": "Model accuracy",
                "ct.topCategory": "Most frequent",
                "ct.sessions": "sessions",
                "ct.byCategory": "Sessions by category",
                "ct.modelInfo": "Model card",
                "ct.algorithm": "Algorithm",
                "ct.accuracy": "Training accuracy",
                "ct.features": "Features",
                "ct.classes": "Classes",
                "ct.modelNote": "The tree is trained from 660 synthetic error samples with a fixed seed. Its full decision path is visible above each diagnosis, so the result is auditable.",
                "ct.needInput": "Please provide code or an error log.",
                "ct.sampleLoaded": "Sample loaded. Press Analyze when ready.",
                "ct.analyzed": "Analysis complete.",
                "ct.resolveDone": "Marked as resolved.",
            },
            zh: {
                "ct.title": "代码导师智能体",
                "ct.subtitle": "粘贴代码与错误日志，智能体定位问题并以教学口吻引导你修改，而不是直接给答案。",
                "ct.yourAttempt": "你的尝试",
                "ct.language": "语言",
                "ct.samples": "载入示例",
                "ct.code": "代码",
                "ct.codePlaceholder": "在这里粘贴代码…",
                "ct.errorLog": "错误日志 / 回溯信息",
                "ct.errorPlaceholder": "在这里粘贴编译器或运行时报错…",
                "ct.analyze": "让导师分析",
                "ct.newAnalysis": "新建分析",
                "ct.offline": "离线模型",
                "ct.privacy": "所有内容只保存在本机。",
                "ct.howItWorks": "导师如何思考",
                "ct.step1": "解析错误日志，定位出错行。",
                "ct.step2": "用训练好的决策树判断错误类型。",
                "ct.step3": "用基于 AST 的静态分析检查代码。",
                "ct.step4": "用三级递进提示引导你，绝不直接给完整答案。",
                "ct.emptyTitle": "随时开始",
                "ct.emptyText": "提交代码与错误日志；即使只有代码，静态分析也能找出可疑行。",
                "ct.verdict": "诊断结果",
                "ct.confidence": "置信度",
                "ct.line": "行号",
                "ct.decisionPath": "为什么这样判断",
                "ct.explainable": "可解释路径",
                "ct.pathFallback": "本次由规则层直接给出诊断。",
                "ct.hints": "提示阶梯",
                "ct.revealNext": "显示下一级提示",
                "ct.allRevealed": "已显示全部提示",
                "ct.hint": "提示",
                "ct.locked": "未解锁",
                "ct.lockedText": "先看上一级提示；先思考再看答案才有意义。",
                "ct.findings": "静态检查发现",
                "ct.noFindings": "静态分析没有发现其它问题。",
                "ct.concepts": "相关概念",
                "ct.clickNode": "点击节点查看",
                "ct.chat": "继续追问",
                "ct.you": "你",
                "ct.tutor": "导师",
                "ct.chatEmpty": "还没有追问消息。",
                "ct.chatPlaceholder": "你尝试了什么？期望是什么？（Ctrl+Enter 发送）",
                "ct.chatHint": "导师会用问题和提示回复，不会直接给最终代码。",
                "ct.markResolved": "标记为已解决",
                "ct.resolved": "已解决",
                "ct.open": "进行中",
                "ct.history": "会话历史",
                "ct.historySub": "每次分析都会保存在本地，方便回顾自己的思路。",
                "ct.noHistory": "还没有会话",
                "ct.noHistoryText": "先去导师工作台完成第一次分析。",
                "ct.category": "类别",
                "ct.view": "查看",
                "ct.deleteConfirm": "确定删除该会话及其消息？",
                "ct.knowledge": "Python 概念图谱",
                "ct.knowledgeSub": "概念之间用先修与依赖关系连接；点击节点查看解释。",
                "ct.conceptMap": "概念地图",
                "ct.nodes": "个节点",
                "ct.conceptDetail": "概念详情",
                "ct.allConcepts": "全部概念",
                "ct.insights": "学习统计",
                "ct.insightsSub": "看看你最常遇到哪类错误，以及已经解决了多少。",
                "ct.totalSessions": "总会话",
                "ct.solved": "已解决",
                "ct.modelAccuracy": "模型准确率",
                "ct.topCategory": "最常见类别",
                "ct.sessions": "次会话",
                "ct.byCategory": "按类别统计",
                "ct.modelInfo": "模型卡片",
                "ct.algorithm": "算法",
                "ct.accuracy": "训练准确率",
                "ct.features": "特征数",
                "ct.classes": "类别数",
                "ct.modelNote": "决策树由 660 条合成错误样本以固定随机种子训练；每次诊断都能看到完整判断路径，结果可审计。",
                "ct.needInput": "请至少提供代码或错误日志。",
                "ct.sampleLoaded": "示例已载入，准备好后点击分析。",
                "ct.analyzed": "分析完成。",
                "ct.resolveDone": "已标记为解决。",
            },
        },
    };
})();
