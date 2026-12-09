/* ==========================================================================
   pages.js —— TravelLingo（多语言旅游翻译官）前端页面

   页面结构：
   - Interpreter：文本/语音两种输入、中英方向切换、结果卡（拼音、场景、置信度、
      N-gram 流畅度、TTS 朗读、复制）、最近对话；
   - Phrasebook：按场景筛选与全文搜索，逐句朗读中/英/日/韩；
   - History：历史列表、详情弹窗（含 ASR 候选）与删除；
   - Method：ASR 流水线、MFCC/DTW 原理、模型指标、限制说明。

   约定：
   - 页面在 shell.js 之前加载，只注册 window.ProjectPages；
   - 所有平台能力都通过 window.AIP 在运行时访问；
   - 模板中不使用 JS 模板字符串展开（避免 ${} 与 Vue 插值冲突）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露未声明变量等拼写错误。

    /* ------------------------------------------------------------------
       一、通用辅助函数
       ------------------------------------------------------------------ */

    // ↓ 把语言代码映射为浏览器语音合成使用的 BCP-47 标签。
    function voiceLang(lang) {
        // ↓ 中文（简体）。
        if (lang === "zh") return "zh-CN";
        // ↓ 日文。
        if (lang === "ja") return "ja-JP";
        // ↓ 韩文。
        if (lang === "ko") return "ko-KR";
        // ↓ 默认英文（美式）。
        return "en-US";
    }

    // ↓ 使用浏览器 SpeechSynthesis 朗读一段文本。
    function speakText(text, lang, onError) {
        // ↓ 空文本不朗读。
        if (!text) return;
        // ↓ 浏览器不支持时回调错误。
        if (!("speechSynthesis" in window) || typeof window.SpeechSynthesisUtterance !== "function") {
            // ↓ 交给调用方提示。
            if (onError) onError();
            // ↓ 结束。
            return;
        }
        // ↓ 先取消上一段，避免多个声音叠在一起。
        window.speechSynthesis.cancel();
        // ↓ 构造朗读对象。
        const utterance = new window.SpeechSynthesisUtterance(String(text));
        // ↓ 设置语言。
        utterance.lang = voiceLang(lang);
        // ↓ 语速略慢，方便听清旅游短语。
        utterance.rate = 0.92;
        // ↓ 音调保持自然。
        utterance.pitch = 1.0;
        // ↓ 取系统可用音色。
        let voices = [];
        // ↓ getVoices 在部分浏览器首次调用可能为空。
        try {
            // ↓ 读取。
            voices = window.speechSynthesis.getVoices() || [];
        } catch (err) {
            // ↓ 读取失败就使用默认音色。
            voices = [];
        }
        // ↓ 语言前缀，用于匹配音色。
        const prefix = utterance.lang.slice(0, 2).toLowerCase();
        // ↓ 找到第一个语言匹配的音色。
        const match = voices.find(function (voice) {
            // ↓ lang 可能写成 zh_CN。
            const tag = (voice.lang || "").replace("_", "-").toLowerCase();
            // ↓ 前缀匹配。
            return tag.indexOf(prefix) === 0;
        });
        // ↓ 命中则指定音色。
        if (match) utterance.voice = match;
        // ↓ 朗读。
        window.speechSynthesis.speak(utterance);
    }

    // ↓ 复制文本到剪贴板（带旧浏览器兜底）。
    async function copyText(text, onDone, onFail) {
        // ↓ 空文本不复制。
        if (!text) return;
        // ↓ 优先使用现代 Clipboard API（localhost 属于安全上下文）。
        try {
            // ↓ 存在且安全上下文。
            if (navigator.clipboard && window.isSecureContext) {
                // ↓ 写入。
                await navigator.clipboard.writeText(String(text));
                // ↓ 成功回调。
                if (onDone) onDone();
                // ↓ 结束。
                return;
            }
        } catch (err) {
            // ↓ 失败后走兜底，不立即报错。
        }
        // ↓ 兜底：创建隐藏 textarea + execCommand。
        try {
            // ↓ 创建元素。
            const area = document.createElement("textarea");
            // ↓ 赋值。
            area.value = String(text);
            // ↓ 移出视口。
            area.style.position = "fixed";
            area.style.left = "-9999px";
            // ↓ 插入文档。
            document.body.appendChild(area);
            // ↓ 选中。
            area.select();
            // ↓ 执行复制。
            const ok = document.execCommand("copy");
            // ↓ 移除元素。
            area.remove();
            // ↓ 根据结果回调。
            if (ok && onDone) onDone();
            // ↓ 失败回调。
            if (!ok && onFail) onFail();
        } catch (err) {
            // ↓ 失败回调。
            if (onFail) onFail();
        }
    }

    // ↓ 翻译方法的可读标签。
    function methodLabel(method, locale) {
        // ↓ 映射表：方法代号 -> 双语说明。
        const map = {
            "phrase-table": {en: "Phrase table", zh: "短语表精确匹配"},
            "polite-normalized": {en: "Polite form normalized", zh: "礼貌词归一化"},
            "fuzzy-phrase": {en: "Fuzzy phrase match", zh: "短语模糊匹配"},
            "fuzzy-core": {en: "Fuzzy core match", zh: "核心句模糊匹配"},
            "composed-sentences": {en: "Composed sentences", zh: "多句组合翻译"},
            "out-of-domain": {en: "Out of phrasebook", zh: "超出短语库"},
        };
        // ↓ 取对应语言，未知方法原样显示。
        return (map[method] || {en: method || "—", zh: method || "—"})[locale] || method || "—";
    }

    // ↓ 输入来源的可读标签。
    function viaLabel(via, locale) {
        // ↓ 映射。
        const map = {
            text: {en: "Text", zh: "文本"},
            voice: {en: "Voice", zh: "语音"},
            demo: {en: "Demo clip", zh: "示例音频"},
        };
        // ↓ 返回。
        return (map[via] || {en: via || "—", zh: via || "—"})[locale] || via || "—";
    }

    // ↓ 方向标签。
    function directionLabel(direction, locale) {
        // ↓ 中文到英文。
        if (direction === "zh-en") return locale === "zh" ? "中文 → 英文" : "Chinese → English";
        // ↓ 英文到中文。
        if (direction === "en-zh") return locale === "zh" ? "英文 → 中文" : "English → Chinese";
        // ↓ 未知。
        return direction || "—";
    }

    // ↓ 把 0~1 的置信度格式化为百分比。
    function pct(value) {
        // ↓ 非数字按 0 处理。
        const number = Number(value);
        // ↓ 非法值。
        if (!isFinite(number)) return "0%";
        // ↓ 四舍五入。
        return Math.round(Math.max(0, Math.min(1, number)) * 100) + "%";
    }

    // ↓ 文件大小格式化。
    function fmtBytes(value) {
        // ↓ 非数字。
        const number = Number(value) || 0;
        // ↓ 小于 1KB 直接字节。
        if (number < 1024) return number + " B";
        // ↓ 小于 1MB 用 KB。
        if (number < 1024 * 1024) return (number / 1024).toFixed(1) + " KB";
        // ↓ 其余用 MB。
        return (number / (1024 * 1024)).toFixed(2) + " MB";
    }

    /* ------------------------------------------------------------------
       二、翻译工作台
       ------------------------------------------------------------------ */
    const InterpreterView = {
        // ↓ 组件名。
        name: "TravelLingoInterpreter",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题与离线徽标 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tl.title') }}</h1>
            <p class="page-sub">{{ t('tl.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent"><Icon name="shield" :size="13" /> {{ t('tl.offline') }}</span>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：输入与最近对话 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tl.input') }}</div>
                <div class="row" style="gap:6px;">
                  <button class="btn btn-sm" :class="mode === 'text' ? 'btn-primary' : 'btn-ghost'" @click="mode = 'text'">
                    <Icon name="file" :size="14" /> {{ t('tl.textTab') }}
                  </button>
                  <button class="btn btn-sm" :class="mode === 'voice' ? 'btn-primary' : 'btn-ghost'" @click="mode = 'voice'">
                    <Icon name="play" :size="14" /> {{ t('tl.voiceTab') }}
                  </button>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 方向选择 -->
                <div class="row between" style="gap:10px;margin-bottom:12px;">
                  <div class="badge" style="font-size:12px;">{{ sourceLangLabel }}</div>
                  <button class="btn btn-sm btn-ghost" :disabled="loading || uploading" @click="swapDirection" :title="t('tl.swap')">
                    <Icon name="refresh" :size="14" /> {{ t('tl.swap') }}
                  </button>
                  <div class="badge badge-accent" style="font-size:12px;">{{ targetLangLabel }}</div>
                </div>

                <!-- ↓ 文本输入 -->
                <template v-if="mode === 'text'">
                  <div class="field">
                    <label class="label">{{ t('tl.textInput') }}</label>
                    <textarea class="textarea" v-model="text" rows="5" :placeholder="placeholder" :disabled="loading" @keydown.ctrl.enter="translate"></textarea>
                  </div>
                  <div class="row between">
                    <span class="hint">{{ t('tl.phraseHint') }}</span>
                    <button class="btn btn-primary" :disabled="loading || !text.trim()" @click="translate">
                      <span v-if="loading" class="btn-spinner"></span>
                      <Icon v-else name="send" :size="15" />
                      <span>{{ loading ? t('tl.translating') : t('tl.translate') }}</span>
                    </button>
                  </div>
                </template>

                <!-- ↓ 语音输入 -->
                <template v-else>
                  <div class="field">
                    <label class="label">{{ t('tl.audioFile') }}</label>
                    <input ref="fileInput" type="file" accept=".wav,audio/wav" style="display:none" @change="onFileChange" />
                    <div class="row" style="flex-wrap:wrap;">
                      <button class="btn btn-primary" :disabled="uploading" @click="pickFile">
                        <span v-if="uploading" class="btn-spinner"></span>
                        <Icon v-else name="upload" :size="15" />
                        <span>{{ uploading ? t('tl.uploading') : t('tl.chooseWav') }}</span>
                      </button>
                      <button class="btn btn-ghost" :disabled="uploading" @click="runDemo">
                        <Icon name="play" :size="15" /> {{ t('tl.demoClip') }}
                      </button>
                    </div>
                    <div v-if="fileName" class="hint mt-8 mono">{{ fileName }}</div>
                  </div>
                  <div class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="row" style="align-items:flex-start;gap:8px;">
                        <Icon name="alert" :size="15" />
                        <div class="small muted">{{ t('tl.asrScope') }}</div>
                      </div>
                    </div>
                  </div>
                </template>

                <!-- ↓ 示例短语 -->
                <div class="field mt-16">
                  <label class="label">{{ t('tl.examples') }}</label>
                  <div class="row" style="flex-wrap:wrap;">
                    <button v-for="p in examples" :key="p.id" class="chip" @click="useExample(p)">
                      {{ locale === 'zh' ? p.zh : p.en }}
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 最近对话 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tl.recent') }}</div>
                <button class="btn btn-sm btn-ghost" @click="loadRecent"><Icon name="refresh" :size="13" /> {{ t('common.refresh') }}</button>
              </div>
              <div class="card-body">
                <div v-if="recentLoading" class="muted small">{{ t('common.loading') }}</div>
                <div v-else-if="recent.length === 0" class="muted small">{{ t('tl.recentEmpty') }}</div>
                <div v-else class="stack" style="gap:6px;">
                  <div v-for="item in recent" :key="item.id" class="row between" style="gap:8px;align-items:flex-start;">
                    <button class="nav-item" style="flex:1;text-align:left;background:transparent;color:var(--ink);padding:6px 4px;" @click="openHistory(item)">
                      <div style="min-width:0;">
                        <div class="small strong" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:260px;">{{ item.source_text }}</div>
                        <div class="faint small" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:260px;">{{ item.target_text || t('tl.unresolved') }}</div>
                      </div>
                    </button>
                    <div class="row" style="gap:2px;">
                      <span class="badge" :class="item.via === 'text' ? '' : 'badge-accent'">{{ viaLabel(item.via, locale) }}</span>
                      <button class="icon-btn" @click="speak(item.target_text || item.source_text, item.target_lang || item.source_lang)" :title="t('tl.speak')">
                        <Icon name="play" :size="14" />
                      </button>
                      <button class="icon-btn" @click="removeRecent(item)" :title="t('common.delete')">
                        <Icon name="trash" :size="14" />
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果 -->
          <div class="stack">
            <div v-if="!result" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="message" :size="26" /></div>
                <div class="empty-title">{{ t('tl.emptyTitle') }}</div>
                <div class="empty-text">{{ t('tl.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap;justify-content:center;">
                  <span class="badge">Phrase table</span>
                  <span class="badge">N-gram</span>
                  <span class="badge">MFCC + DTW</span>
                  <span class="badge">SpeechSynthesis</span>
                </div>
              </div>
            </div>

            <template v-else>
              <!-- ↓ 识别到的语音短语 -->
              <section v-if="asr" class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tl.asrResult') }}</div>
                  <span class="badge" :class="asr.low_confidence ? 'badge-warning' : 'badge-success'">
                    {{ asr.low_confidence ? t('tl.lowConfidence') : t('tl.matched') }}
                  </span>
                </div>
                <div class="card-body">
                  <div class="row between" style="align-items:flex-start;">
                    <div>
                      <div class="strong" style="font-size:18px;">{{ asr.zh }}</div>
                      <div class="faint small mono">{{ asr.pinyin }}</div>
                    </div>
                    <button class="btn btn-sm btn-ghost" @click="speak(asr.zh, 'zh')"><Icon name="play" :size="13" /> {{ t('tl.speak') }}</button>
                  </div>
                  <div class="grid grid-3 mt-16">
                    <div>
                      <div class="stat-label">{{ t('tl.confidence') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ pct(asr.confidence) }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('tl.distance') }}</div>
                      <div class="stat-value mono" style="font-size:18px;">{{ asr.distance }}</div>
                    </div>
                    <div>
                      <div class="stat-label">{{ t('tl.quality') }}</div>
                      <div class="stat-value" style="font-size:18px;">{{ pct(asr.quality) }}</div>
                    </div>
                  </div>
                  <div class="hint mt-8">{{ t('tl.confidenceNote') }}</div>
                </div>
              </section>

              <!-- ↓ 翻译结果 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tl.result') }}</div>
                  <div class="row" style="gap:6px;">
                    <button class="btn btn-sm btn-ghost" @click="speak(result.target_text, result.target_lang)"><Icon name="play" :size="13" /> {{ t('tl.speak') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="copy(result.target_text)"><Icon name="copy" :size="13" /> {{ t('tl.copy') }}</button>
                  </div>
                </div>
                <div class="card-body">
                  <div class="label">{{ t('tl.source') }}</div>
                  <div class="strong" style="font-size:16px;">{{ result.source_text }}</div>
                  <div v-if="result.source_pinyin" class="faint small mono">{{ result.source_pinyin }}</div>

                  <div class="divider"></div>

                  <div class="label">{{ t('tl.target') }}</div>
                  <div class="strong" style="font-size:24px;line-height:1.35;" v-if="result.resolved">{{ result.target_text }}</div>
                  <div class="muted" v-else>{{ t('tl.unresolvedText') }}</div>
                  <div v-if="result.target_pinyin" class="faint small mono mt-8">{{ result.target_pinyin }}</div>

                  <div class="row mt-16" style="flex-wrap:wrap;gap:6px;">
                    <span class="badge badge-accent">{{ directionLabel(result.direction, locale) }}</span>
                    <span class="badge" v-if="result.scenario && result.scenario.id">{{ result.scenario.label[locale] || result.scenario.label.en }}</span>
                    <span class="badge">{{ methodLabel(result.method, locale) }}</span>
                    <span class="badge" :class="result.resolved ? 'badge-success' : 'badge-warning'">{{ result.resolved ? t('tl.resolved') : t('tl.outOfDomain') }}</span>
                  </div>

                  <div class="mt-16">
                    <div class="between">
                      <span class="stat-label">{{ t('tl.confidence') }}</span>
                      <span class="mono small">{{ pct(result.confidence) }}</span>
                    </div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: pct(result.confidence), background: 'var(--accent)' }"></div></div>
                  </div>

                  <div v-if="result.ngram" class="mt-16">
                    <div class="kv"><span class="faint">{{ t('tl.ngram') }}</span><span class="mono small">{{ result.ngram.model }}</span></div>
                    <div class="kv"><span class="faint">{{ t('tl.avgLogprob') }}</span><span class="mono small">{{ result.ngram.avg_logprob }}</span></div>
                    <div class="kv"><span class="faint">{{ t('tl.perplexity') }}</span><span class="mono small">{{ result.ngram.perplexity }}</span></div>
                  </div>
                </div>
              </section>

              <!-- ↓ 意图分布 -->
              <section v-if="result.intent && result.intent.probabilities" class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tl.intent') }}</div>
                  <span class="badge">{{ result.intent.method }}</span>
                </div>
                <div class="card-body">
                  <div v-for="(prob, cid) in result.intent.probabilities" :key="cid" class="mt-8">
                    <div class="between">
                      <span class="small">{{ scenarioName(cid) }}</span>
                      <span class="mono small faint">{{ pct(prob) }}</span>
                    </div>
                    <div class="bar"><div class="bar-fill" :style="{ width: pct(prob) }"></div></div>
                  </div>
                  <div v-if="result.intent.keywords && result.intent.keywords.length" class="row mt-16" style="flex-wrap:wrap;gap:6px;">
                    <span class="faint small">{{ t('tl.keywords') }}</span>
                    <span v-for="kw in result.intent.keywords" :key="kw" class="badge">{{ kw }}</span>
                  </div>
                </div>
              </section>

              <!-- ↓ 未命中建议 -->
              <section v-if="!result.resolved && result.nearest && result.nearest.length" class="card">
                <div class="card-head"><div class="card-title">{{ t('tl.suggestions') }}</div></div>
                <div class="card-body">
                  <p class="small muted" style="margin-top:0;">{{ t('tl.outOfDomainText') }}</p>
                  <div class="stack" style="gap:6px;">
                    <div v-for="item in result.nearest" :key="item.id" class="row between" style="gap:8px;">
                      <div class="small">
                        <div>{{ locale === 'zh' ? item.zh : item.en }}</div>
                        <div class="faint">{{ locale === 'zh' ? item.en : item.zh }}</div>
                      </div>
                      <button class="btn btn-sm btn-ghost" @click="trySuggestion(item)">{{ t('tl.tryThis') }}</button>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ ASR 候选 -->
              <section v-if="candidates.length" class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tl.candidates') }}</div>
                  <span class="badge">{{ candidates.length }}</span>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:8px;">
                    <div v-for="candidate in candidates" :key="candidate.phrase_id" class="row between" style="gap:8px;">
                      <div class="small" style="min-width:0;">
                        <div class="strong" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{{ candidate.zh }}</div>
                        <div class="faint" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{{ candidate.en }}</div>
                      </div>
                      <div class="right nowrap">
                        <div class="mono small">{{ pct(candidate.confidence) }}</div>
                        <div class="faint mono" style="font-size:11px;">{{ t('tl.distance') }} {{ candidate.distance }}</div>
                      </div>
                    </div>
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
                // ↓ 平台对象：只在运行时使用，不在文件加载阶段解构。
                AIP: window.AIP,
                // ↓ 当前输入模式：text / voice。
                mode: "text",
                // ↓ 翻译方向。
                direction: "zh-en",
                // ↓ 文本输入。
                text: "",
                // ↓ 翻译中。
                loading: false,
                // ↓ 上传/识别中。
                uploading: false,
                // ↓ 当前结果。
                result: null,
                // ↓ 语音识别结果。
                asr: null,
                // ↓ ASR 候选。
                candidates: [],
                // ↓ 当前文件名。
                fileName: "",
                // ↓ 示例短语。
                examples: [],
                // ↓ 场景定义（用于显示中文/英文本地化名称）。
                scenarios: [],
                // ↓ 最近对话。
                recent: [],
                // ↓ 最近对话加载中。
                recentLoading: false,
                // ↓ 最近一次错误信息。
                errorText: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前界面语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t;
            },
            sourceLangLabel() {
                // ↓ 源语言名称。
                return this.direction === "zh-en" ? (this.locale === "zh" ? "中文" : "Chinese") : (this.locale === "zh" ? "英文" : "English");
            },
            targetLangLabel() {
                // ↓ 目标语言名称。
                return this.direction === "zh-en" ? (this.locale === "zh" ? "英文" : "English") : (this.locale === "zh" ? "中文" : "Chinese");
            },
            placeholder() {
                // ↓ 按方向给出输入提示。
                return this.direction === "zh-en" ? this.t("tl.placeholderZh") : this.t("tl.placeholderEn");
            },
        },
        // ↓ 挂载：加载示例、场景与最近记录。
        mounted() {
            // ↓ 加载示例短语。
            this.loadExamples();
            // ↓ 加载最近记录。
            this.loadRecent();
        },
        // ↓ 方法。
        methods: {
            // ↓ 向模板暴露辅助函数。
            viaLabel: viaLabel,
            methodLabel: methodLabel,
            directionLabel: directionLabel,
            pct: pct,
            // ↓ 场景 id -> 本地化名称。
            scenarioName(cid) {
                // ↓ 找到场景。
                const found = this.scenarios.find(function (item) {
                    return item.id === cid;
                });
                // ↓ 找不到时原样返回。
                if (!found) return cid;
                // ↓ 按语言返回。
                return this.locale === "zh" ? (found.label.zh || cid) : (found.label.en || cid);
            },
            // ↓ 加载示例：每个场景取一句。
            async loadExamples() {
                // ↓ try 包裹网络错误。
                try {
                    // ↓ 场景列表。
                    const scenarioData = await window.AIP.api.get("/api/domain/scenarios");
                    // ↓ 保存。
                    this.scenarios = scenarioData.items || [];
                    // ↓ 短语列表。
                    const phraseData = await window.AIP.api.get("/api/domain/phrases?limit=200");
                    // ↓ 全部短语。
                    const all = phraseData.items || [];
                    // ↓ 每个场景取第一条。
                    const picked = [];
                    // ↓ 逐个场景。
                    this.scenarios.forEach(function (scenario) {
                        // ↓ 找第一条。
                        const first = all.find(function (p) {
                            return p.scenario === scenario.id;
                        });
                        // ↓ 命中则加入。
                        if (first) picked.push(first);
                    });
                    // ↓ 保存。
                    this.examples = picked;
                } catch (err) {
                    // ↓ 示例加载失败不阻塞主流程，只提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 交换翻译方向。
            swapDirection() {
                // ↓ 切换。
                this.direction = this.direction === "zh-en" ? "en-zh" : "zh-en";
                // ↓ 清空结果，避免方向与结果不一致。
                this.result = null;
                this.asr = null;
                this.candidates = [];
            },
            // ↓ 使用示例短语。
            useExample(phrase) {
                // ↓ 按当前方向选择中文或英文。
                this.text = this.direction === "zh-en" ? phrase.zh : phrase.en;
                // ↓ 切回文本模式。
                this.mode = "text";
                // ↓ 提示。
                window.AIP.toast(this.t("tl.sampleLoaded"), "info");
            },
            // ↓ 文本翻译。
            async translate() {
                // ↓ 空文本。
                if (!this.text.trim()) {
                    window.AIP.toast(this.t("tl.needText"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 进入加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.errorText = "";
                // ↓ try/finally 保证状态恢复。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/translate", {
                        text: this.text,
                        direction: this.direction,
                        locale: this.locale,
                    });
                    // ↓ 保存结果。
                    this.result = data.result;
                    // ↓ 清空语音相关状态。
                    this.asr = null;
                    this.candidates = [];
                    // ↓ 刷新最近记录。
                    this.loadRecent();
                    // ↓ 未命中时提示。
                    if (!data.result.resolved) {
                        window.AIP.toast(this.t("tl.outOfDomainToast"), "info");
                    }
                } catch (err) {
                    // ↓ 记录错误。
                    this.errorText = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 触发文件选择。
            pickFile() {
                // ↓ 通过 ref 打开系统文件对话框。
                if (this.$refs.fileInput) this.$refs.fileInput.click();
            },
            // ↓ 文件选择回调。
            onFileChange(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 重置 input，保证同一个文件可以再次选择。
                event.target.value = "";
                // ↓ 没有文件。
                if (!file) return;
                // ↓ 校验扩展名。
                if (!/\.wav$/i.test(file.name)) {
                    window.AIP.toast(this.t("tl.needWav"), "error");
                    return;
                }
                // ↓ 上传并识别。
                this.uploadAndRecognize(file);
            },
            // ↓ 上传 WAV 并调用 ASR。
            async uploadAndRecognize(file) {
                // ↓ 防重复。
                if (this.uploading) return;
                // ↓ 加载态。
                this.uploading = true;
                // ↓ 文件名。
                this.fileName = file.name;
                // ↓ 清空错误。
                this.errorText = "";
                // ↓ try/finally。
                try {
                    // ↓ 平台上传接口：字段名固定为 file。
                    const uploaded = await window.AIP.api.upload(file);
                    // ↓ 调用语音识别。
                    const data = await window.AIP.api.post("/api/domain/asr", {
                        stored_name: uploaded.stored_name,
                        top_k: 5,
                    });
                    // ↓ 应用结果。
                    this.applyAsr(data);
                } catch (err) {
                    // ↓ 错误。
                    this.errorText = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.uploading = false;
                }
            },
            // ↓ 使用内置示例音频。
            async runDemo() {
                // ↓ 防重复。
                if (this.uploading) return;
                // ↓ 加载态。
                this.uploading = true;
                // ↓ 文件名提示。
                this.fileName = this.t("tl.demoLoading");
                // ↓ try/finally。
                try {
                    // ↓ 请求示例识别。
                    const data = await window.AIP.api.post("/api/domain/asr/demo", {});
                    // ↓ 应用。
                    this.applyAsr(data);
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.uploading = false;
                }
            },
            // ↓ 把 ASR 响应写入界面状态。
            applyAsr(data) {
                // ↓ 识别短语。
                this.asr = data.recognized;
                // ↓ 翻译结果。
                this.result = data.result;
                // ↓ 候选。
                this.candidates = data.candidates || [];
                // ↓ 同步文本与方向，方便用户继续编辑。
                this.text = data.recognized.zh;
                this.direction = "zh-en";
                // ↓ 切到语音页签。
                this.mode = "voice";
                // ↓ 文件名。
                this.fileName = data.sample ? data.sample : this.fileName;
                // ↓ 刷新最近记录。
                this.loadRecent();
                // ↓ 低置信提示。
                if (data.recognized.low_confidence) {
                    window.AIP.toast(this.t("tl.lowConfidenceText"), "info");
                }
            },
            // ↓ 使用建议短语重试。
            trySuggestion(item) {
                // ↓ 按方向填值。
                this.text = this.direction === "zh-en" ? item.zh : item.en;
                // ↓ 翻译。
                this.translate();
            },
            // ↓ 朗读。
            speak(text, lang) {
                // ↓ 调用通用函数；不支持时提示。
                speakText(text, lang || (this.result ? this.result.target_lang : "en"), () => {
                    window.AIP.toast(this.t("tl.noTts"), "error");
                });
            },
            // ↓ 复制。
            copy(text) {
                // ↓ 调用通用函数。
                copyText(text, () => {
                    window.AIP.toast(this.t("tl.copied"), "success");
                }, () => {
                    window.AIP.toast(this.t("tl.copyFailed"), "error");
                });
            },
            // ↓ 加载最近对话。
            async loadRecent() {
                // ↓ 加载态。
                this.recentLoading = true;
                // ↓ try/finally。
                try {
                    // ↓ 请求 8 条。
                    const data = await window.AIP.api.get("/api/domain/history?limit=8");
                    // ↓ 保存。
                    this.recent = data.items || [];
                } catch (err) {
                    // ↓ 静默失败：最近列表不是核心功能。
                    this.recent = [];
                } finally {
                    // ↓ 结束。
                    this.recentLoading = false;
                }
            },
            // ↓ 打开一条历史记录。
            async openHistory(item) {
                // ↓ try 包裹。
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/history/" + item.id);
                    // ↓ 对话。
                    const conversation = data.conversation;
                    // ↓ 组装成结果卡需要的形状。
                    this.result = {
                        direction: conversation.direction,
                        source_lang: conversation.source_lang,
                        target_lang: conversation.target_lang,
                        source_text: conversation.source_text,
                        target_text: conversation.target_text,
                        source_pinyin: conversation.source_pinyin,
                        target_pinyin: conversation.target_pinyin,
                        scenario: conversation.scenario,
                        confidence: conversation.confidence,
                        method: conversation.method,
                        matched_phrase_id: conversation.phrase_id,
                        resolved: conversation.resolved,
                        nearest: (conversation.detail && conversation.detail.nearest) || [],
                        ngram: (conversation.detail && conversation.detail.ngram) || null,
                        intent: null,
                    };
                    // ↓ 清空 ASR 卡。
                    this.asr = null;
                    // ↓ 如果详情里有 ASR 候选，回填。
                    const asrDetail = conversation.detail && conversation.detail.asr;
                    this.candidates = (asrDetail && asrDetail.candidates) || [];
                    // ↓ 如果有 ASR 信息，构造识别卡。
                    if (asrDetail) {
                        this.asr = {
                            zh: conversation.source_text,
                            pinyin: conversation.source_pinyin,
                            confidence: asrDetail.confidence || conversation.asr_confidence,
                            distance: asrDetail.distance,
                            quality: asrDetail.quality || 0,
                            low_confidence: false,
                        };
                    }
                    // ↓ 同步输入。
                    this.text = conversation.source_text;
                    this.direction = conversation.direction;
                    // ↓ 切到文本页签。
                    this.mode = "text";
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除一条最近记录。
            async removeRecent(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(this.t("common.delete"), this.t("tl.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ try。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(this.t("tl.deleted"), "success");
                    // ↓ 刷新。
                    this.loadRecent();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、短语本
       ------------------------------------------------------------------ */
    const PhrasebookView = {
        // ↓ 组件名。
        name: "TravelLingoPhrasebook",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tl.phrasebook') }}</h1>
            <p class="page-sub">{{ t('tl.phrasebookSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 筛选栏 -->
        <section class="card">
          <div class="card-body">
            <div class="row between" style="flex-wrap:wrap;gap:10px;">
              <div class="row" style="flex-wrap:wrap;gap:6px;">
                <button class="chip" :style="scenario === 'all' ? activeChipStyle : {}" @click="scenario = 'all'">{{ t('tl.allScenarios') }}</button>
                <button v-for="item in scenarios" :key="item.id" class="chip" :style="scenario === item.id ? activeChipStyle : {}" @click="scenario = item.id">
                  {{ locale === 'zh' ? item.label.zh : item.label.en }}
                  <span class="faint"> {{ item.count }}</span>
                </button>
              </div>
              <div class="field" style="min-width:240px;margin:0;">
                <input class="input" v-model="query" :placeholder="t('tl.search')" />
              </div>
            </div>
            <div class="hint mt-8">{{ t('tl.results') }} {{ filtered.length }} / {{ phrases.length }}</div>
          </div>
        </section>

        <!-- ↓ 加载/空/错误状态 -->
        <div v-if="loading" class="card mt-16"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="errorText" class="card mt-16"><div class="table-empty">{{ errorText }}</div></div>
        <div v-else-if="filtered.length === 0" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="search" /></div>
            <div class="empty-title">{{ t('tl.noPhrases') }}</div>
            <div class="empty-text">{{ t('tl.noPhrasesText') }}</div>
          </div>
        </div>

        <!-- ↓ 短语卡片 -->
        <div v-else class="stack mt-16" style="gap:10px;">
          <section v-for="phrase in filtered" :key="phrase.id" class="card">
            <div class="card-body">
              <div class="between" style="align-items:flex-start;gap:10px;">
                <div style="min-width:0;">
                  <div class="row" style="gap:6px;margin-bottom:4px;flex-wrap:wrap;">
                    <span class="badge badge-accent">{{ phrase.scenario_info.label[locale] || phrase.scenario_info.label.en }}</span>
                    <span v-for="tag in phrase.tags.slice(0, 4)" :key="tag" class="badge">{{ tag }}</span>
                  </div>
                  <div class="strong" style="font-size:18px;">{{ phrase.zh }}</div>
                  <div class="faint small mono">{{ phrase.pinyin }}</div>
                </div>
                <div class="row" style="gap:2px;">
                  <button class="icon-btn" @click="speak(phrase.zh, 'zh')" :title="t('tl.speakZh')"><span class="badge">中</span></button>
                  <button class="icon-btn" @click="speak(phrase.en, 'en')" :title="t('tl.speakEn')"><span class="badge">EN</span></button>
                  <button class="icon-btn" @click="speak(phrase.ja, 'ja')" :title="t('tl.speakJa')"><span class="badge">日</span></button>
                  <button class="icon-btn" @click="speak(phrase.ko, 'ko')" :title="t('tl.speakKo')"><span class="badge">한</span></button>
                  <button class="icon-btn" @click="copy(phrase.zh + ' / ' + phrase.en)" :title="t('common.copy')"><Icon name="copy" :size="14" /></button>
                </div>
              </div>
              <div class="divider"></div>
              <div class="kv"><span class="faint">EN</span><span>{{ phrase.en }}</span></div>
              <div class="kv"><span class="faint">日本語</span><span class="muted">{{ phrase.ja }}</span></div>
              <div class="kv"><span class="faint">한국어</span><span class="muted">{{ phrase.ko }}</span></div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 全部短语。
                phrases: [],
                // ↓ 场景。
                scenarios: [],
                // ↓ 当前场景筛选。
                scenario: "all",
                // ↓ 搜索词。
                query: "",
                // ↓ 加载中。
                loading: false,
                // ↓ 错误文本。
                errorText: "",
                // ↓ 选中场景芯片的强调样式（避免新增 CSS 文件）。
                activeChipStyle: {
                    background: "var(--accent)",
                    borderColor: "var(--accent)",
                    color: "#ffffff",
                },
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t;
            },
            filtered() {
                // ↓ 当前搜索词。
                const query = this.query.trim().toLowerCase();
                // ↓ 当前场景。
                const scenario = this.scenario;
                // ↓ 过滤。
                return this.phrases.filter(function (phrase) {
                    // ↓ 场景过滤。
                    if (scenario !== "all" && phrase.scenario !== scenario) return false;
                    // ↓ 无搜索词直接通过。
                    if (!query) return true;
                    // ↓ 搜索文本。
                    const haystack = [phrase.zh, phrase.pinyin, phrase.en, phrase.ja, phrase.ko, (phrase.tags || []).join(" ")].join(" ").toLowerCase();
                    // ↓ 子串匹配。
                    return haystack.indexOf(query) >= 0;
                });
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 朗读。
            speak(text, lang) {
                // ↓ 调用通用函数。
                speakText(text, lang, () => {
                    window.AIP.toast(this.t("tl.noTts"), "error");
                });
            },
            // ↓ 复制。
            copy(text) {
                // ↓ 调用通用函数。
                copyText(text, () => {
                    window.AIP.toast(this.t("tl.copied"), "success");
                }, () => {
                    window.AIP.toast(this.t("tl.copyFailed"), "error");
                });
            },
            // ↓ 加载短语与场景。
            async load() {
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.errorText = "";
                // ↓ try/finally。
                try {
                    // ↓ 并行请求（Promise.all 减少等待时间）。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/phrases?limit=300"),
                        window.AIP.api.get("/api/domain/scenarios"),
                    ]);
                    // ↓ 短语。
                    this.phrases = results[0].items || [];
                    // ↓ 场景。
                    this.scenarios = results[1].items || [];
                } catch (err) {
                    // ↓ 错误文本。
                    this.errorText = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、对话历史
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "TravelLingoHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tl.history') }}</h1>
            <p class="page-sub">{{ t('tl.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-danger" :disabled="items.length === 0" @click="clearAll"><Icon name="trash" :size="15" /> {{ t('tl.clearHistory') }}</button>
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 表格卡 -->
        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('tl.noHistory') }}</div>
              <div class="empty-text">{{ t('tl.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('common.createdAt') }}</th>
                    <th>{{ t('tl.source') }}</th>
                    <th>{{ t('tl.target') }}</th>
                    <th>{{ t('tl.scenario') }}</th>
                    <th>{{ t('tl.via') }}</th>
                    <th>{{ t('tl.confidence') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="small" style="max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{{ item.source_text }}</div>
                      <div v-if="item.source_pinyin" class="faint mono" style="font-size:11px;">{{ item.source_pinyin }}</div>
                    </td>
                    <td>
                      <div class="small" style="max-width:240px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{{ item.target_text || t('tl.unresolved') }}</div>
                    </td>
                    <td><span class="badge badge-accent">{{ item.scenario.label[locale] || item.scenario.label.en }}</span></td>
                    <td><span class="badge">{{ viaLabel(item.via, locale) }}</span></td>
                    <td class="mono small">{{ pct(item.confidence) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('tl.view') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="speak(item.target_text, item.target_lang)"><Icon name="play" :size="12" /></button>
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
        <div v-if="detail" class="modal-mask" @click.self="detail = null">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail.conversation.source_text }}</div>
              <button class="icon-btn" @click="detail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('tl.source') }}</div>
                  <div class="strong">{{ detail.conversation.source_text }}</div>
                  <div v-if="detail.conversation.source_pinyin" class="faint small mono">{{ detail.conversation.source_pinyin }}</div>
                  <div class="label mt-16">{{ t('tl.target') }}</div>
                  <div class="strong">{{ detail.conversation.target_text || t('tl.unresolved') }}</div>
                  <div v-if="detail.conversation.target_pinyin" class="faint small mono">{{ detail.conversation.target_pinyin }}</div>
                  <div class="row mt-16" style="flex-wrap:wrap;gap:6px;">
                    <span class="badge badge-accent">{{ detail.conversation.scenario.label[locale] || detail.conversation.scenario.label.en }}</span>
                    <span class="badge">{{ viaLabel(detail.conversation.via, locale) }}</span>
                    <span class="badge">{{ methodLabel(detail.conversation.method, locale) }}</span>
                  </div>
                </div>
                <div>
                  <div class="kv"><span class="faint">{{ t('tl.confidence') }}</span><span class="mono">{{ pct(detail.conversation.confidence) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('tl.asrConfidence') }}</span><span class="mono">{{ pct(detail.conversation.asr_confidence) }}</span></div>
                  <div class="kv" v-if="detail.conversation.detail && detail.conversation.detail.ngram"><span class="faint">{{ t('tl.perplexity') }}</span><span class="mono">{{ detail.conversation.detail.ngram.perplexity }}</span></div>
                  <div class="divider"></div>
                  <div class="label">{{ t('tl.candidates') }}</div>
                  <div v-if="asrCandidates.length === 0" class="muted small">{{ t('tl.noCandidates') }}</div>
                  <div v-else class="stack" style="gap:6px;">
                    <div v-for="candidate in asrCandidates" :key="candidate.phrase_id" class="row between" style="gap:8px;">
                      <span class="small">{{ candidate.zh }}</span>
                      <span class="mono small faint">{{ candidate.distance }} · {{ pct(candidate.confidence) }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="detail = null">{{ t('common.close') }}</button>
              <button class="btn btn-primary" @click="speak(detail.conversation.target_text, detail.conversation.target_lang)"><Icon name="play" :size="14" /> {{ t('tl.speak') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 历史列表。
                items: [],
                // ↓ 加载中。
                loading: false,
                // ↓ 详情。
                detail: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t;
            },
            asrCandidates() {
                // ↓ 详情中的 ASR 候选。
                if (!this.detail || !this.detail.conversation.detail || !this.detail.conversation.detail.asr) return [];
                // ↓ 返回候选。
                return this.detail.conversation.detail.asr.candidates || [];
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 辅助函数。
            viaLabel: viaLabel,
            methodLabel: methodLabel,
            pct: pct,
            // ↓ 日期格式化：复用平台实现。
            fmtDate() {
                // ↓ apply 透传参数。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载历史。
            async load() {
                // ↓ 加载态。
                this.loading = true;
                // ↓ try/finally。
                try {
                    // ↓ 最多 200 条。
                    const data = await window.AIP.api.get("/api/domain/history?limit=200");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ try。
                try {
                    // ↓ 请求。
                    this.detail = await window.AIP.api.get("/api/domain/history/" + item.id);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 朗读。
            speak(text, lang) {
                // ↓ 调用通用函数。
                speakText(text, lang || "en", () => {
                    window.AIP.toast(this.t("tl.noTts"), "error");
                });
            },
            // ↓ 删除一条。
            async remove(item) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("common.delete"), this.t("tl.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ try。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(this.t("tl.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 清空全部。
            async clearAll() {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("tl.clearHistory"), this.t("tl.clearConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ try。
                try {
                    // ↓ 删除全部。
                    await window.AIP.api.del("/api/domain/history");
                    // ↓ 提示。
                    window.AIP.toast(this.t("tl.deleted"), "success");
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
       五、方法/关于
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "TravelLingoMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tl.methodTitle') }}</h1>
            <p class="page-sub">{{ t('tl.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="errorText" class="card"><div class="table-empty">{{ errorText }}</div></div>
        <template v-else>
          <!-- ↓ 核心指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('tl.lookupAccuracy') }}</div>
              <div class="stat-value">{{ pct(metric('lookup')) }}</div>
              <div class="stat-foot">{{ t('tl.lookupFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('tl.variantAccuracy') }}</div>
              <div class="stat-value">{{ pct(metric('variant')) }}</div>
              <div class="stat-foot">{{ t('tl.variantFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('tl.intentCv') }}</div>
              <div class="stat-value">{{ pct(metric('intent')) }}</div>
              <div class="stat-foot">{{ t('tl.intentFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('tl.asrTop1') }}</div>
              <div class="stat-value">{{ pct(metric('asr')) }}</div>
              <div class="stat-foot">{{ t('tl.asrFoot') }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 文本流水线 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tl.textPipeline') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('tl.textStep1') }}</li>
                  <li>{{ t('tl.textStep2') }}</li>
                  <li>{{ t('tl.textStep3') }}</li>
                  <li>{{ t('tl.textStep4') }}</li>
                  <li>{{ t('tl.textStep5') }}</li>
                </ol>
              </div>
            </section>
            <!-- ↓ 语音流水线 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tl.speechPipeline') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('tl.speechStep1') }}</li>
                  <li>{{ t('tl.speechStep2') }}</li>
                  <li>{{ t('tl.speechStep3') }}</li>
                  <li>{{ t('tl.speechStep4') }}</li>
                  <li>{{ t('tl.speechStep5') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 指标图表 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('tl.metrics') }}</div>
              <span class="badge">{{ t('tl.offline') }}</span>
            </div>
            <div class="card-body">
              <div ref="chartEl" class="chart"></div>
              <div class="grid grid-3 mt-16">
                <div class="kv"><span class="faint">{{ t('tl.asrSeparation') }}</span><span class="mono">{{ asr.separation_ratio || '—' }}</span></div>
                <div class="kv"><span class="faint">{{ t('tl.templates') }}</span><span class="mono">{{ asr.templates ? asr.templates.count : templateCount }}</span></div>
                <div class="kv"><span class="faint">{{ t('tl.dtwDistance') }}</span><span class="mono">{{ asr.mean_distance_correct || '—' }}</span></div>
              </div>
            </div>
          </section>

          <div class="grid grid-2 mt-16">
            <!-- ↓ MFCC -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tl.mfccTitle') }}</div></div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ t('tl.mfccText') }}</p>
                <div class="kv"><span class="faint">{{ t('tl.sampleRate') }}</span><span class="mono">{{ feature.sample_rate || 16000 }} Hz</span></div>
                <div class="kv"><span class="faint">{{ t('tl.frame') }}</span><span class="mono">{{ feature.frame_seconds || 0.025 }} s / {{ feature.hop_seconds || 0.0125 }} s</span></div>
                <div class="kv"><span class="faint">{{ t('tl.melBands') }}</span><span class="mono">{{ feature.n_mels || 26 }}</span></div>
                <div class="kv"><span class="faint">{{ t('tl.coefficients') }}</span><span class="mono">{{ feature.n_mfcc || 13 }} + delta = {{ feature.dimensions || 26 }}</span></div>
              </div>
            </section>
            <!-- ↓ DTW -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tl.dtwTitle') }}</div></div>
              <div class="card-body">
                <p class="small muted" style="margin-top:0;">{{ t('tl.dtwText') }}</p>
                <div class="mono small" style="background:var(--surface-2);padding:10px 12px;border-radius:8px;">
                  D[i,j] = cost(i,j) + min(D[i-1,j], D[i,j-1], D[i-1,j-1])
                </div>
                <div class="kv mt-8"><span class="faint">{{ t('tl.normalization') }}</span><span class="mono small">{{ asr.normalization || t('tl.pathNormalization') }}</span></div>
                <div class="kv"><span class="faint">{{ t('tl.metric') }}</span><span class="mono small">{{ asr.metric || 'Euclidean' }}</span></div>
              </div>
            </section>
          </div>

          <!-- ↓ 语言模型 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('tl.languageModels') }}</div></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div>
                  <div class="strong">English word trigram</div>
                  <div class="kv"><span class="faint">{{ t('tl.trainPerplexity') }}</span><span class="mono">{{ lm.en.train_perplexity || '—' }}</span></div>
                  <div class="kv"><span class="faint">{{ t('tl.testPerplexity') }}</span><span class="mono">{{ lm.en.test_perplexity || '—' }}</span></div>
                  <div class="kv"><span class="faint">{{ t('tl.smoothing') }}</span><span class="mono small">{{ lm.en.smoothing || '—' }}</span></div>
                </div>
                <div>
                  <div class="strong">Chinese character trigram</div>
                  <div class="kv"><span class="faint">{{ t('tl.trainPerplexity') }}</span><span class="mono">{{ lm.zh.train_perplexity || '—' }}</span></div>
                  <div class="kv"><span class="faint">{{ t('tl.testPerplexity') }}</span><span class="mono">{{ lm.zh.test_perplexity || '—' }}</span></div>
                  <div class="kv"><span class="faint">{{ t('tl.smoothing') }}</span><span class="mono small">{{ lm.zh.smoothing || '—' }}</span></div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 限制 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('tl.limitations') }}</div>
              <span class="badge badge-warning">{{ t('tl.readBeforeDemo') }}</span>
            </div>
            <div class="card-body">
              <ul class="muted small" style="padding-left:18px;margin:0;">
                <li v-for="(item, index) in limitations" :key="index">{{ item }}</li>
              </ul>
            </div>
          </section>

          <!-- ↓ 模型文件 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('tl.files') }}</div></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr><th>{{ t('tl.file') }}</th><th>{{ t('common.status') }}</th><th class="right">{{ t('tl.size') }}</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="(info, name) in files" :key="name">
                      <td class="mono small">{{ name }}</td>
                      <td><span class="badge" :class="info.exists ? 'badge-success' : 'badge-danger'">{{ info.exists ? t('tl.present') : t('tl.missing') }}</span></td>
                      <td class="right mono small">{{ fmtBytes(info.bytes) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 模型数据。
                model: null,
                // ↓ 加载中。
                loading: false,
                // ↓ 错误文本。
                errorText: "",
                // ↓ 图表实例。
                chart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t;
            },
            translation() {
                // ↓ 翻译指标。
                return (this.model && this.model.translation) || {};
            },
            lm() {
                // ↓ 语言模型指标。
                return (this.model && this.model.language_models) || {};
            },
            asr() {
                // ↓ ASR 指标与参数。
                const metrics = (this.model && this.model.asr) || {};
                const params = (this.model && this.model.asr_params) || {};
                // ↓ 合并成一个对象，方便模板访问。
                return Object.assign({}, params.dtw || {}, metrics);
            },
            feature() {
                // ↓ 特征参数。
                return (this.model && this.model.asr_params && this.model.asr_params.feature) || {};
            },
            templateCount() {
                // ↓ 模板数量。
                return (this.model && this.model.asr_params && this.model.asr_params.templates && this.model.asr_params.templates.count) || 0;
            },
            files() {
                // ↓ 模型文件。
                return (this.model && this.model.files) || {};
            },
            limitations() {
                // ↓ 限制说明：优先使用后端保存的英文限制，再按语言补充本地化说明。
                const backend = (this.model && this.model.limitations) || [];
                // ↓ 本地化四条固定说明。
                const local = [
                    this.t("tl.limit1"),
                    this.t("tl.limit2"),
                    this.t("tl.limit3"),
                    this.t("tl.limit4"),
                ];
                // ↓ 中文界面展示本地化说明；英文界面优先展示后端保存的原文。
                return this.locale === "zh" ? local : (backend.length ? backend : local);
            },
        },
        // ↓ 挂载：加载模型并渲染图表。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载：释放图表。
        beforeUnmount() {
            // ↓ 销毁实例。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 辅助函数。
            pct: pct,
            fmtBytes: fmtBytes,
            // ↓ 读取某个指标。
            metric(key) {
                // ↓ 查表。
                if (key === "lookup") return (this.translation.lookup && this.translation.lookup.accuracy) || 0;
                if (key === "variant") return (this.translation.variants && this.translation.variants.accuracy) || 0;
                if (key === "intent") return (this.model && this.model.intent && this.model.intent.cv_accuracy) || 0;
                if (key === "asr") return (this.asr && this.asr.top1_accuracy) || 0;
                // ↓ 默认。
                return 0;
            },
            // ↓ 加载模型信息。
            async load() {
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.errorText = "";
                // ↓ try/finally。
                try {
                    // ↓ 请求。
                    this.model = await window.AIP.api.get("/api/domain/model");
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderChart);
                } catch (err) {
                    // ↓ 错误。
                    this.errorText = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 渲染指标柱状图。
            renderChart() {
                // ↓ 没有容器或数据则跳过。
                if (!this.$refs.chartEl || !this.model) return;
                // ↓ 指标行。
                const rows = [
                    {name: this.t("tl.lookupAccuracy"), value: Math.round(this.metric("lookup") * 100)},
                    {name: this.t("tl.variantAccuracy"), value: Math.round(this.metric("variant") * 100)},
                    {name: this.t("tl.intentCv"), value: Math.round(this.metric("intent") * 100)},
                    {name: this.t("tl.asrTop1"), value: Math.round(this.metric("asr") * 100)},
                ];
                // ↓ ECharts 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 8, right: 16, top: 24, bottom: 8, containLabel: true},
                    tooltip: {trigger: "axis"},
                    xAxis: {
                        type: "value",
                        max: 100,
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "#e2e8f0"}}
                    },
                    yAxis: {
                        type: "category", data: rows.map(function (row) {
                            return row.name;
                        }), axisLabel: {fontSize: 11, color: "#64748b"}
                    },
                    series: [{
                        type: "bar",
                        data: rows.map(function (row) {
                            return row.value;
                        }),
                        barWidth: 16,
                        itemStyle: {color: window.AIP.accent(), borderRadius: [0, 6, 6, 0]},
                        label: {show: true, position: "right", formatter: "{c}%", fontSize: 11, color: "#64748b"},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.chartEl, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册页面
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入翻译工作台（与 meta.DEFAULT_VIEW = translator 一致）。
        home: "translator",
        // ↓ 视图列表。
        views: [
            {
                key: "translator",
                icon: "message",
                label: {en: "Interpreter", zh: "翻译工作台"},
                roles: ["user", "admin"],
                component: InterpreterView
            },
            {
                key: "phrases",
                icon: "book",
                label: {en: "Phrasebook", zh: "场景短语本"},
                roles: ["user", "admin"],
                component: PhrasebookView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "对话历史"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "spark",
                label: {en: "Method & About", zh: "方法与说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：中英文一一对应。
        i18n: {
            en: {
                "tl.title": "Travel Lingo Interpreter",
                "tl.subtitle": "Type or upload a travel phrase, get a phrase-table translation with pinyin, speak it with the browser voice, and keep a local conversation history.",
                "tl.offline": "100% offline",
                "tl.input": "Input",
                "tl.textTab": "Text",
                "tl.voiceTab": "Voice",
                "tl.swap": "Swap",
                "tl.textInput": "Phrase",
                "tl.placeholderZh": "Try: 请问洗手间在哪里？",
                "tl.placeholderEn": "Try: Where is the restroom?",
                "tl.phraseHint": "Ctrl+Enter to translate. The table covers 64 curated travel phrases.",
                "tl.translate": "Translate",
                "tl.translating": "Translating…",
                "tl.audioFile": "Audio (PCM WAV only)",
                "tl.chooseWav": "Choose WAV",
                "tl.uploading": "Recognizing…",
                "tl.demoClip": "Use a built-in clip",
                "tl.asrScope": "Phrase-level demo: the recognizer compares your clip with 128 synthetic templates of 64 curated Chinese phrases. It is not a general speech recognizer and will not understand free-form speech.",
                "tl.examples": "Examples",
                "tl.recent": "Recent conversations",
                "tl.recentEmpty": "No conversations yet.",
                "tl.emptyTitle": "Ready when you are",
                "tl.emptyText": "Translate a curated travel phrase by text, or upload a PCM WAV to try the MFCC + DTW template matcher.",
                "tl.result": "Translation",
                "tl.source": "Source",
                "tl.target": "Target",
                "tl.speak": "Speak",
                "tl.copy": "Copy",
                "tl.copied": "Copied.",
                "tl.copyFailed": "Copy failed; please select the text manually.",
                "tl.noTts": "This browser does not expose the SpeechSynthesis API.",
                "tl.scenario": "Scenario",
                "tl.confidence": "Confidence",
                "tl.method": "Method",
                "tl.ngram": "N-gram model",
                "tl.avgLogprob": "Avg log-prob",
                "tl.perplexity": "Perplexity",
                "tl.intent": "Scenario probabilities",
                "tl.keywords": "Matched keywords",
                "tl.outOfDomain": "Outside phrasebook",
                "tl.unresolved": "No translation",
                "tl.unresolvedText": "This sentence is outside the curated phrase table. Pick a suggestion below or rephrase it with a supported travel phrase.",
                "tl.outOfDomainText": "The offline translator is deliberately phrase-level. These are the closest entries in the phrasebook.",
                "tl.suggestions": "Closest phrases",
                "tl.tryThis": "Try this",
                "tl.asrResult": "Speech recognition",
                "tl.distance": "DTW distance",
                "tl.quality": "Template quality",
                "tl.lowConfidence": "Low confidence",
                "tl.matched": "Matched",
                "tl.lowConfidenceText": "The audio matched a template, but the margin is small. Please check the candidates before relying on it.",
                "tl.confidenceNote": "Confidence is a relative softmax over template distances, not a calibrated speech-recognition probability.",
                "tl.candidates": "ASR candidates",
                "tl.resolved": "Resolved",
                "tl.unresolvedShort": "Unresolved",
                "tl.sampleLoaded": "Example loaded. Press Translate when ready.",
                "tl.needText": "Please type a phrase first.",
                "tl.needWav": "Only PCM WAV (.wav) is supported offline.",
                "tl.outOfDomainToast": "This phrase is outside the curated phrasebook.",
                "tl.deleteConfirm": "Delete this conversation?",
                "tl.deleted": "Conversation deleted.",
                "tl.phrasebook": "Scenario phrasebook",
                "tl.phrasebookSub": "64 curated phrases across ordering, directions, shopping and emergencies, with pinyin and Japanese/Korean display translations.",
                "tl.allScenarios": "All scenarios",
                "tl.search": "Search Chinese, pinyin, English, Japanese or Korean…",
                "tl.results": "Showing",
                "tl.noPhrases": "No matching phrases",
                "tl.noPhrasesText": "Try another scenario or clear the search box.",
                "tl.speakZh": "Speak Chinese",
                "tl.speakEn": "Speak English",
                "tl.speakJa": "Speak Japanese",
                "tl.speakKo": "Speak Korean",
                "tl.history": "Conversation history",
                "tl.historySub": "Every text translation and voice recognition is stored locally for this account.",
                "tl.clearHistory": "Clear all",
                "tl.clearConfirm": "Delete every conversation for this account?",
                "tl.noHistory": "No conversations yet",
                "tl.noHistoryText": "Run a text translation or a voice recognition first.",
                "tl.via": "Input",
                "tl.asrConfidence": "ASR confidence",
                "tl.view": "View",
                "tl.noCandidates": "No ASR candidates stored for this record.",
                "tl.methodTitle": "Method & About",
                "tl.methodSub": "How the offline phrase translator and the MFCC + DTW speech demo work, with the measured model metrics.",
                "tl.lookupAccuracy": "Phrase lookup",
                "tl.lookupFoot": "128 / 128 directions on the curated table",
                "tl.variantAccuracy": "Variant robustness",
                "tl.variantFoot": "Polite forms, synonyms, punctuation and typos",
                "tl.intentCv": "Intent 5-fold CV",
                "tl.intentFoot": "Naive Bayes + scenario keyword prior",
                "tl.asrTop1": "Synthetic ASR top-1",
                "tl.asrFoot": "Closed-set synthetic benchmark, not real speech",
                "tl.textPipeline": "Text translation pipeline",
                "tl.textStep1": "Normalize: NFKC, lowercase, punctuation removal, synonym mapping.",
                "tl.textStep2": "Look up the normalized phrase in the curated phrase table.",
                "tl.textStep3": "Strip polite prefixes/suffixes and retry, then fall back to fuzzy matching.",
                "tl.textStep4": "Split multiple sentences and compose their translations.",
                "tl.textStep5": "Score the target with a smoothed word/character trigram and report fluency.",
                "tl.speechPipeline": "Speech recognition pipeline",
                "tl.speechStep1": "Decode PCM WAV with Python's wave module; mono and resample to 16 kHz.",
                "tl.speechStep2": "Trim silence and apply pre-emphasis, 25 ms frames, 12.5 ms hop.",
                "tl.speechStep3": "Compute 26 mel filters, log energies, DCT-II, 13 MFCCs and 13 deltas.",
                "tl.speechStep4": "Apply CMVN, then align against every template with DTW.",
                "tl.speechStep5": "Rank phrases by minimum distance and show the top-5 candidates.",
                "tl.metrics": "Measured metrics",
                "tl.asrSeparation": "DTW separation",
                "tl.templates": "Templates",
                "tl.dtwDistance": "Mean correct distance",
                "tl.mfccTitle": "MFCC feature extraction",
                "tl.mfccText": "MFCC summarizes the spectral envelope on a mel scale, which mimics human pitch perception. A 25 ms Hamming window and 12.5 ms hop keep both time and frequency resolution usable; DCT decorrelates the log mel energies, and deltas add motion information.",
                "tl.sampleRate": "Sample rate",
                "tl.frame": "Frame / hop",
                "tl.melBands": "Mel filters",
                "tl.coefficients": "Coefficients",
                "tl.dtwTitle": "Dynamic Time Warping",
                "tl.dtwText": "DTW aligns two sequences that may run at different speeds. The cost is the Euclidean distance between CMVN MFCC frames; the accumulated cost is normalized by the sum of both sequence lengths so long and short clips are comparable.",
                "tl.normalization": "Normalization",
                "tl.pathNormalization": "accumulated cost / (query frames + template frames)",
                "tl.metric": "Frame cost",
                "tl.languageModels": "N-gram language models",
                "tl.trainPerplexity": "Train perplexity",
                "tl.testPerplexity": "Held-out perplexity",
                "tl.smoothing": "Smoothing",
                "tl.limitations": "Scope and limitations",
                "tl.readBeforeDemo": "Read before the demo",
                "tl.limit1": "ASR is closed-set template matching over 64 curated Chinese phrases; it is not a general speech recognizer.",
                "tl.limit2": "Only uncompressed PCM WAV is decoded offline; MP3/AAC uploads are rejected with a clear message.",
                "tl.limit3": "Text translation is phrase-table driven. Free-form sentences return an explicit out-of-domain result instead of a guessed translation.",
                "tl.limit4": "Text-to-speech uses the browser SpeechSynthesis API, so voice availability and quality depend on the operating system.",
                "tl.files": "Model files",
                "tl.file": "File",
                "tl.size": "Size",
                "tl.present": "Present",
                "tl.missing": "Missing",
                "tl.about": "About",
            },
            zh: {
                "tl.title": "多语言旅游翻译官",
                "tl.subtitle": "输入或上传旅游短语，得到带拼音的短语表翻译，用浏览器语音朗读，并在本地保留对话历史。",
                "tl.offline": "完全离线",
                "tl.input": "输入",
                "tl.textTab": "文本",
                "tl.voiceTab": "语音",
                "tl.swap": "交换方向",
                "tl.textInput": "短语",
                "tl.placeholderZh": "试试：请问洗手间在哪里？",
                "tl.placeholderEn": "试试：Where is the restroom?",
                "tl.phraseHint": "Ctrl+Enter 翻译；短语表覆盖 64 条精选旅游用语。",
                "tl.translate": "翻译",
                "tl.translating": "翻译中…",
                "tl.audioFile": "音频（仅 PCM WAV）",
                "tl.chooseWav": "选择 WAV",
                "tl.uploading": "识别中…",
                "tl.demoClip": "使用内置示例音频",
                "tl.asrScope": "短语级演示：识别器把你的音频与 64 条精选中文短语的 128 个合成模板逐一比对。它不是通用语音识别器，听不懂自由说话。",
                "tl.examples": "示例",
                "tl.recent": "最近对话",
                "tl.recentEmpty": "还没有对话记录。",
                "tl.emptyTitle": "随时开始",
                "tl.emptyText": "用文本翻译精选旅游短语，或上传 PCM WAV 体验 MFCC + DTW 模板匹配。",
                "tl.result": "翻译结果",
                "tl.source": "原文",
                "tl.target": "译文",
                "tl.speak": "朗读",
                "tl.copy": "复制",
                "tl.copied": "已复制。",
                "tl.copyFailed": "复制失败，请手动选中文本。",
                "tl.noTts": "当前浏览器没有提供 SpeechSynthesis 语音合成接口。",
                "tl.scenario": "场景",
                "tl.confidence": "置信度",
                "tl.method": "方法",
                "tl.ngram": "N-gram 模型",
                "tl.avgLogprob": "平均对数概率",
                "tl.perplexity": "困惑度",
                "tl.intent": "场景概率",
                "tl.keywords": "命中关键词",
                "tl.outOfDomain": "超出短语库",
                "tl.unresolved": "未翻译",
                "tl.unresolvedText": "这句话不在精选短语表内。可以从下面的建议里选一句，或换成受支持的旅游短语。",
                "tl.outOfDomainText": "离线翻译器刻意只做短语级翻译；下面是短语表中最接近的条目。",
                "tl.suggestions": "最接近的短语",
                "tl.tryThis": "试这句",
                "tl.asrResult": "语音识别",
                "tl.distance": "DTW 距离",
                "tl.quality": "模板质量",
                "tl.lowConfidence": "低置信",
                "tl.matched": "已匹配",
                "tl.lowConfidenceText": "音频匹配到了模板，但与其他候选的差距较小；请先核对候选再使用。",
                "tl.confidenceNote": "置信度是模板距离之间的相对 softmax，不是校准过的语音识别概率。",
                "tl.candidates": "识别候选",
                "tl.resolved": "已翻译",
                "tl.unresolvedShort": "未翻译",
                "tl.sampleLoaded": "示例已载入，准备好后点击翻译。",
                "tl.needText": "请先输入一句短语。",
                "tl.needWav": "离线环境只支持 PCM WAV（.wav）。",
                "tl.outOfDomainToast": "这句话超出了精选短语库。",
                "tl.deleteConfirm": "确定删除这条对话记录？",
                "tl.deleted": "对话记录已删除。",
                "tl.phrasebook": "场景短语本",
                "tl.phrasebookSub": "覆盖点餐、问路、购物与紧急求助的 64 条精选短语，附拼音与日/韩展示译文。",
                "tl.allScenarios": "全部场景",
                "tl.search": "搜索中文、拼音、英文、日文或韩文…",
                "tl.results": "当前显示",
                "tl.noPhrases": "没有匹配的短语",
                "tl.noPhrasesText": "换一个场景，或清空搜索框再试。",
                "tl.speakZh": "朗读中文",
                "tl.speakEn": "朗读英文",
                "tl.speakJa": "朗读日文",
                "tl.speakKo": "朗读韩文",
                "tl.history": "对话历史",
                "tl.historySub": "每次文本翻译与语音识别都会保存在本账号的本地数据库中。",
                "tl.clearHistory": "清空全部",
                "tl.clearConfirm": "确定删除本账号的全部对话记录？",
                "tl.noHistory": "还没有对话",
                "tl.noHistoryText": "先去做一次文本翻译或语音识别。",
                "tl.via": "输入方式",
                "tl.asrConfidence": "语音置信度",
                "tl.view": "查看",
                "tl.noCandidates": "这条记录没有保存 ASR 候选。",
                "tl.methodTitle": "方法与说明",
                "tl.methodSub": "离线短语翻译与 MFCC + DTW 语音演示的原理，以及实测模型指标。",
                "tl.lookupAccuracy": "短语查表准确率",
                "tl.lookupFoot": "精选短语表 128/128 个方向",
                "tl.variantAccuracy": "变体鲁棒性",
                "tl.variantFoot": "礼貌词、同义词、标点与拼写错误",
                "tl.intentCv": "意图 5 折交叉验证",
                "tl.intentFoot": "朴素贝叶斯 + 场景关键词先验",
                "tl.asrTop1": "合成语音 top-1",
                "tl.asrFoot": "封闭集合成基准，不代表真实麦克风准确率",
                "tl.textPipeline": "文本翻译流水线",
                "tl.textStep1": "归一化：NFKC、转小写、去标点、同义词映射。",
                "tl.textStep2": "在精选短语表中查找归一化后的短语。",
                "tl.textStep3": "剥离礼貌前后缀后重试，再退到模糊匹配。",
                "tl.textStep4": "按句切分，多句分别翻译后组合。",
                "tl.textStep5": "用平滑的词级/字级三元模型给译文打流畅度分并展示。",
                "tl.speechPipeline": "语音识别流水线",
                "tl.speechStep1": "用 Python wave 解码 PCM WAV；转单声道并重采样到 16 kHz。",
                "tl.speechStep2": "裁剪静音，预加重，25 ms 帧长、12.5 ms 帧移。",
                "tl.speechStep3": "26 个 Mel 滤波器、取对数、DCT-II，得到 13 维 MFCC + 13 维差分。",
                "tl.speechStep4": "CMVN 归一化后，与每个模板做 DTW 对齐。",
                "tl.speechStep5": "按最小距离排序短语，给出前 5 个候选。",
                "tl.metrics": "实测指标",
                "tl.asrSeparation": "DTW 分离度",
                "tl.templates": "模板数量",
                "tl.dtwDistance": "正确距离均值",
                "tl.mfccTitle": "MFCC 特征提取",
                "tl.mfccText": "MFCC 在 Mel 刻度上概括频谱包络，贴近人耳的音高感知。25 ms 汉明窗与 12.5 ms 帧移兼顾时间/频率分辨率；DCT 对对数 Mel 能量去相关，差分特征补充变化速度。",
                "tl.sampleRate": "采样率",
                "tl.frame": "帧长 / 帧移",
                "tl.melBands": "Mel 滤波器",
                "tl.coefficients": "系数维度",
                "tl.dtwTitle": "动态时间规整（DTW）",
                "tl.dtwText": "DTW 允许两条序列以不同速度对齐。帧代价用 CMVN 后 MFCC 的欧氏距离；累计代价再除以两条序列长度之和，使长短音频可比。",
                "tl.normalization": "归一化方式",
                "tl.pathNormalization": "累计代价 /（查询帧数 + 模板帧数）",
                "tl.metric": "帧代价",
                "tl.languageModels": "N-gram 语言模型",
                "tl.trainPerplexity": "训练集困惑度",
                "tl.testPerplexity": "留出集困惑度",
                "tl.smoothing": "平滑方式",
                "tl.limitations": "适用范围与限制",
                "tl.readBeforeDemo": "演示前请阅读",
                "tl.limit1": "语音识别是对 64 条精选中文短语的封闭集模板匹配，不是通用语音识别器。",
                "tl.limit2": "离线只解码未压缩 PCM WAV；MP3/AAC 会被明确拒绝。",
                "tl.limit3": "文本翻译由短语表驱动；自由句会明确返回“超出短语库”，而不是猜一个译文。",
                "tl.limit4": "文本转语音使用浏览器 SpeechSynthesis，音色与可用性取决于操作系统。",
                "tl.files": "模型文件",
                "tl.file": "文件",
                "tl.size": "大小",
                "tl.present": "存在",
                "tl.missing": "缺失",
                "tl.about": "关于",
            },
        },
    };
})();
