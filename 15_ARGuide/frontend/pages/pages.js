/* ==========================================================================
   pages.js —— 历史景点 AR 讲解员的业务页面

   四个视图：
   1. guide      AR 讲解：上传/拖拽照片、示例图片、识别卡、top-3 备选、故事内容、
                 诗词、建筑、游览建议、浏览器语音朗读、附近景点、加入收藏；
   2. landmarks  景点图鉴：搜索 + 类别筛选 + 卡片网格 + 详情弹窗；
   3. collection 我的收藏：统计卡、收藏列表、识别历史与删除；
   4. method     方法与模型：ResNet 结构图、训练指标、每类指标、混淆矩阵、
                 损失曲线、PCA 特征散点与局限性说明。

   平台能力通过 window.AIP 访问；本文件在 shell.js 之前加载，因此所有平台对象
   只在组件运行时（mounted / methods）使用，不在文件加载阶段解构。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误、未声明变量会尽早暴露。

    // ↓ 与训练脚本类别顺序一致的固定配色，用于 PCA 散点与图例。
    const MODEL_COLORS = ["#B45309", "#4D7C0F", "#0EA5E9", "#0F766E", "#9A3412", "#DC2626", "#D97706", "#65A30D"];

    // ↓ 示例图地址：模型示例图接口需要登录，因此把令牌拼进查询串，<img> 才能直接加载。
    function sampleUrl(key) {
        // ↓ 编码 key 与令牌，避免特殊字符破坏 URL。
        return "/api/domain/samples/" + encodeURIComponent(key) + "?token=" + encodeURIComponent(window.AIP.state.token || "");
    }

    // ↓ 按当前语言挑选景点名称；row 可以是景点摘要、top-3 项或完整景点。
    function pickName(row, locale) {
        // ↓ 空值兜底。
        if (!row) return "";
        // ↓ 中文优先 name_zh，英文优先 name_en。
        return locale === "zh" ? (row.name_zh || row.name_en || "") : (row.name_en || row.name_zh || "");
    }

    // ↓ 读取字符串数组，防止数据缺字段导致 v-for 报错。
    function safeList(value) {
        // ↓ 数组直接返回，其它类型返回空数组。
        return Array.isArray(value) ? value : [];
    }

    /* ------------------------------------------------------------------
       共享组件：景点详情弹窗
       ------------------------------------------------------------------ */
    const StoryModal = {
        // ↓ 组件名，便于 Vue DevTools 调试。
        name: "ArStoryModal",
        // ↓ 外部传入：景点完整对象、附近列表、知识证据、是否已收藏。
        props: {
            landmark: {type: Object, required: true}, // ↑ 完整景点对象（含双语故事）。
            nearby: {
                type: Array, default: function () {
                    return [];
                }
            }, // ↑ 附近景点卡片。
            evidence: {
                type: Array, default: function () {
                    return [];
                }
            }, // ↑ 检索证据。
            collected: {type: Boolean, default: false}, // ↑ 当前用户是否已收藏。
        },
        // ↓ 向父组件发出关闭与收藏事件。
        emits: ["close", "add"],
        // ↓ 模板：弹窗结构 + 双语故事区块。
        template: `
      <div class="modal-mask" @click.self="$emit('close')">
        <div class="modal wide" role="dialog" aria-modal="true">
          <!-- ↓ 顶部：用景点调色板生成渐变头图 -->
          <div :style="headerStyle" style="padding:20px 22px;position:relative;overflow:hidden;">
            <div class="row between" style="position:relative;">
              <span class="badge" style="background:rgba(255,255,255,.22);color:#fff;">{{ categoryName }}</span>
              <button class="icon-btn" style="color:#fff;" @click="$emit('close')"><Icon name="x" /></button>
            </div>
            <div style="position:relative;margin-top:12px;">
              <div style="font-size:24px;font-weight:700;line-height:1.15;">{{ name }}</div>
              <div style="opacity:.9;margin-top:4px;">{{ subtitle }}</div>
              <div class="row" style="gap:6px;margin-top:10px;flex-wrap:wrap;">
                <span class="badge" style="background:rgba(255,255,255,.18);color:#fff;">{{ era }}</span>
                <span class="badge" style="background:rgba(255,255,255,.18);color:#fff;">{{ coords }}</span>
              </div>
            </div>
          </div>
          <!-- ↓ 正文：历史、诗词、建筑、建议、证据、附近 -->
          <div class="modal-body" style="max-height:62vh;overflow-y:auto;">
            <div class="label">{{ t('ar.guide.history') }}</div>
            <p v-for="(para, i) in history" :key="i" class="small muted" style="line-height:1.75;margin:0 0 8px;">{{ para }}</p>

            <div class="label mt-16">{{ t('ar.guide.poem') }}</div>
            <div style="background:var(--surface-2);border-left:3px solid var(--accent);border-radius:8px;padding:12px 14px;">
              <div class="strong">{{ poem.title }}</div>
              <div class="faint small" style="margin-top:2px;">{{ poem.meta }}</div>
              <div v-for="(line, i) in poem.lines" :key="i" class="mono" style="margin-top:4px;font-size:13px;">{{ line }}</div>
              <div class="small muted" style="margin-top:8px;">{{ poem.note }}</div>
            </div>

            <div class="label mt-16">{{ t('ar.guide.architecture') }}</div>
            <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
              <li v-for="(line, i) in architecture" :key="i" style="margin-bottom:4px;">{{ line }}</li>
            </ul>

            <div class="label mt-16">{{ t('ar.guide.tips') }}</div>
            <ol class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
              <li v-for="(line, i) in tips" :key="i" style="margin-bottom:4px;">{{ line }}</li>
            </ol>

            <!-- ↓ 知识证据：离线检索得到的语料片段 -->
            <div v-if="evidence.length" class="mt-16">
              <div class="label">{{ t('ar.guide.evidence') }}</div>
              <div v-for="(row, i) in evidence" :key="i" class="small muted" style="background:var(--surface-2);border-radius:8px;padding:8px 10px;margin-bottom:6px;">
                {{ row.text }}
              </div>
            </div>

            <!-- ↓ 附近景点：只读徽标 -->
            <div v-if="nearby.length" class="mt-16">
              <div class="label">{{ t('ar.guide.nearby') }}</div>
              <div class="row" style="flex-wrap:wrap;gap:6px;">
                <span v-for="n in nearby" :key="n.key" class="badge">{{ pickName(n) }} · {{ n.distance_km }} km</span>
              </div>
            </div>
          </div>
          <!-- ↓ 底部操作：关闭、朗读、收藏 -->
          <div class="modal-foot">
            <button class="btn btn-ghost" @click="$emit('close')">{{ t('common.close') }}</button>
            <button class="btn btn-ghost" @click="toggleSpeak">
              <Icon :name="speaking ? 'x' : 'play'" :size="15" /> {{ speaking ? t('ar.guide.stop') : t('ar.guide.speak') }}
            </button>
            <button v-if="!collected" class="btn btn-primary" @click="$emit('add', landmark)">
              <Icon name="plus" :size="15" /> {{ t('ar.guide.add') }}
            </button>
            <button v-else class="btn btn-ghost" disabled>{{ t('ar.guide.inCollection') }}</button>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件本地状态：是否正在朗读。
        data() {
            return {
                speaking: false, // ↑ 朗读状态，用于切换“朗读/停止”按钮。
            };
        },
        // ↓ 计算属性：当前语言、翻译函数与展示字段。
        computed: {
            locale() {
                // ↓ 直接读取平台响应式语言状态，切换语言时会自动重算。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 返回平台翻译函数。
                return window.AIP.t;
            },
            name() {
                // ↓ 景点名称。
                return pickName(this.landmark, this.locale);
            },
            subtitle() {
                // ↓ 副标题。
                return this.locale === "zh" ? this.landmark.subtitle_zh : this.landmark.subtitle_en;
            },
            era() {
                // ↓ 年代信息。
                return this.locale === "zh" ? this.landmark.era_zh : this.landmark.era_en;
            },
            categoryName() {
                // ↓ 类别名称。
                return this.locale === "zh" ? this.landmark.category_zh : this.landmark.category_en;
            },
            coords() {
                // ↓ 经纬度格式化到小数点后 4 位。
                const c = this.landmark.coordinates || {};
                return Number(c.lat || 0).toFixed(4) + ", " + Number(c.lng || 0).toFixed(4);
            },
            history() {
                // ↓ 按语言返回历史段落。
                return safeList(this.locale === "zh" ? this.landmark.history_zh : this.landmark.history_en);
            },
            architecture() {
                // ↓ 按语言返回建筑要点。
                return safeList(this.locale === "zh" ? this.landmark.architecture_zh : this.landmark.architecture_en);
            },
            tips() {
                // ↓ 按语言返回游览建议。
                return safeList(this.locale === "zh" ? this.landmark.tips_zh : this.landmark.tips_en);
            },
            poem() {
                // ↓ 诗词对象；缺失时给空结构，避免模板访问 undefined。
                const raw = this.landmark.poem || {};
                // ↓ 判断语言。
                const zh = this.locale === "zh";
                // ↓ 返回展示字段。
                return {
                    title: zh ? (raw.title_zh || "") : (raw.title_en || ""),
                    meta: [zh ? raw.author_zh : raw.author_en, zh ? raw.dynasty_zh : raw.dynasty_en].filter(Boolean).join(" · "),
                    lines: safeList(zh ? raw.lines_zh : raw.lines_en),
                    note: zh ? (raw.note_zh || "") : (raw.note_en || ""),
                };
            },
            headerStyle() {
                // ↓ 取调色板，缺失时用主题琥珀色。
                const palette = this.landmark.palette || ["#B45309", "#7C2D12", "#F59E0B"];
                // ↓ 径向高光 + 对角渐变，形成 AR 头图质感。
                return {
                    color: "#fff",
                    background: "radial-gradient(circle at 18% 18%, " + palette[2] + "66, transparent 45%), linear-gradient(135deg, " + palette[0] + " 0%, " + palette[1] + " 100%)",
                };
            },
        },
        // ↓ 监听景点变化：切换到另一个景点时停止上一段朗读。
        watch: {
            landmark() {
                // ↓ 停止语音。
                this.stop();
            },
        },
        // ↓ 卸载组件时停止朗读，避免声音在弹窗关闭后继续。
        beforeUnmount() {
            // ↓ 调用停止方法。
            this.stop();
        },
        // ↓ 方法集合。
        methods: {
            // ↓ 模板中按语言取名称。
            pickName(row) {
                // ↓ 复用全局函数。
                return pickName(row, this.locale);
            },
            // ↓ 切换朗读状态。
            toggleSpeak() {
                // ↓ 正在朗读则停止，否则开始。
                if (this.speaking) {
                    // ↓ 停止。
                    this.stop();
                } else {
                    // ↓ 开始。
                    this.speak();
                }
            },
            // ↓ 用浏览器 SpeechSynthesis 朗读整张故事卡。
            speak() {
                // ↓ 浏览器不支持时给出提示并返回。
                if (!("speechSynthesis" in window)) {
                    // ↓ 提示不可用。
                    window.AIP.toast(window.AIP.t("ar.guide.speechUnsupported"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 先取消可能存在的上一段朗读。
                window.speechSynthesis.cancel();
                // ↓ 拼接朗读文本。
                const parts = [this.name, this.subtitle];
                // ↓ 历史段落。
                parts.push.apply(parts, this.history);
                // ↓ 诗词标题、正文与作者。
                parts.push(this.poem.title);
                parts.push.apply(parts, this.poem.lines);
                parts.push(this.poem.meta);
                // ↓ 建筑与建议。
                parts.push.apply(parts, this.architecture);
                parts.push.apply(parts, this.tips);
                // ↓ 创建语音对象。
                const utterance = new SpeechSynthesisUtterance(parts.filter(Boolean).join(". "));
                // ↓ 中文用 zh-CN，英文用 en-US。
                utterance.lang = this.locale === "zh" ? "zh-CN" : "en-US";
                // ↓ 语速略慢，便于听清。
                utterance.rate = 0.95;
                // ↓ 音调保持自然。
                utterance.pitch = 1.0;
                // ↓ 朗读结束时更新状态。
                utterance.onend = () => {
                    this.speaking = false;
                };
                // ↓ 出错时也复位状态。
                utterance.onerror = () => {
                    this.speaking = false;
                };
                // ↓ 开始朗读。
                window.speechSynthesis.speak(utterance);
                // ↓ 标记状态。
                this.speaking = true;
            },
            // ↓ 停止朗读。
            stop() {
                // ↓ 支持语音合成时取消队列。
                if ("speechSynthesis" in window) {
                    // ↓ cancel 会立即停止当前朗读与排队内容。
                    window.speechSynthesis.cancel();
                }
                // ↓ 复位状态。
                this.speaking = false;
            },
        },
    };

    /* ------------------------------------------------------------------
       一、AR 讲解视图
       ------------------------------------------------------------------ */
    const GuideView = {
        // ↓ 组件名。
        name: "ArGuideView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ar.guide.title') }}</h1>
            <p class="page-sub">{{ t('ar.guide.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('ar.guide.offline') }}</span>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：上传与说明 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ar.guide.uploadTitle') }}</div>
                <span class="badge">PNG · JPG · WEBP</span>
              </div>
              <div class="card-body">
                <!-- ↓ 拖拽区域：点击也可以打开文件选择器 -->
                <div
                  @click="$refs.fileInput.click()"
                  @dragover.prevent
                  @drop.prevent="onDrop"
                  style="border:1.5px dashed var(--border);border-radius:12px;padding:18px;text-align:center;cursor:pointer;background:var(--surface-2);"
                >
                  <div v-if="!previewUrl">
                    <div class="empty-icon" style="margin:0 auto 8px;"><Icon name="upload" :size="24" /></div>
                    <div class="strong">{{ t('ar.guide.dropTitle') }}</div>
                    <div class="hint" style="margin-top:4px;">{{ t('ar.guide.dropHint') }}</div>
                    <button class="btn btn-sm btn-ghost mt-8" type="button">{{ t('ar.guide.choose') }}</button>
                  </div>
                  <img v-else :src="previewUrl" alt="photo preview" style="max-height:260px;max-width:100%;border-radius:10px;object-fit:contain;" />
                </div>
                <!-- ↓ 隐藏的文件输入：由上方区域触发 -->
                <input ref="fileInput" type="file" accept="image/*" style="display:none;" @change="onFile" />

                <!-- ↓ 文件名与识别按钮 -->
                <div class="row between mt-16">
                  <span class="hint">{{ file ? file.name : t('ar.guide.noFile') }}</span>
                  <button class="btn btn-primary" :disabled="!file || loading" @click="recognize">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ loading ? t('ar.guide.recognizing') : t('ar.guide.recognize') }}</span>
                  </button>
                </div>
                <!-- ↓ 错误提示 -->
                <div v-if="error" class="error-text mt-8">{{ error }}</div>

                <!-- ↓ 示例图片：点击后自动上传并识别 -->
                <div v-if="samples.length" class="mt-16">
                  <div class="label">{{ t('ar.guide.samples') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:8px;">
                    <button
                      v-for="sample in samples"
                      :key="sample.key"
                      class="chip"
                      style="display:flex;align-items:center;gap:6px;padding:4px 8px;"
                      :disabled="loading"
                      @click="useSample(sample)"
                    >
                      <img :src="sampleUrl(sample.key)" :alt="sample.key" style="width:34px;height:34px;border-radius:6px;object-fit:cover;" />
                      <span>{{ pickName(sample) }}</span>
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('ar.guide.sampleHint') }}</div>
                </div>
              </div>
            </section>

            <!-- ↓ 流程说明 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ar.guide.howTitle') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                  <li>{{ t('ar.guide.how1') }}</li>
                  <li>{{ t('ar.guide.how2') }}</li>
                  <li>{{ t('ar.guide.how3') }}</li>
                  <li>{{ t('ar.guide.how4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：识别结果 -->
          <div class="stack">
            <!-- ↓ 空状态 -->
            <section v-if="!result && !loading" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="spark" :size="26" /></div>
                <div class="empty-title">{{ t('ar.guide.emptyTitle') }}</div>
                <div class="empty-text">{{ t('ar.guide.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">SmallResNet</span>
                  <span class="badge">SpeechSynthesis</span>
                  <span class="badge">Offline</span>
                </div>
              </div>
            </section>

            <!-- ↓ 加载状态 -->
            <section v-if="loading" class="card">
              <div class="card-body">
                <div class="table-empty">{{ t('common.loading') }}</div>
              </div>
            </section>

            <template v-if="result">
              <!-- ↓ AR 卡片：渐变色 + 景点信息 + 置信度 + top-3 -->
              <section class="card" style="overflow:hidden;padding:0;">
                <div :style="arStyle" style="position:relative;padding:22px;overflow:hidden;">
                  <div style="position:absolute;right:-40px;top:-40px;width:150px;height:150px;border:2px solid rgba(255,255,255,.22);border-radius:50%;"></div>
                  <div style="position:absolute;right:10px;bottom:-50px;width:110px;height:110px;border:2px solid rgba(255,255,255,.14);border-radius:50%;"></div>
                  <div class="row between" style="position:relative;">
                    <span class="badge" style="background:rgba(255,255,255,.22);color:#fff;">{{ t('ar.guide.arBadge') }}</span>
                    <span class="badge" style="background:rgba(255,255,255,.22);color:#fff;">
                      {{ result.method === 'resnet' ? t('ar.guide.methodResnet') : (result.method === 'rules' ? t('ar.guide.methodRules') : t('ar.guide.browseBadge')) }}
                    </span>
                  </div>
                  <div style="position:relative;margin-top:18px;">
                    <div style="font-size:27px;font-weight:700;line-height:1.15;">{{ resultName }}</div>
                    <div style="opacity:.92;margin-top:4px;">{{ resultSubtitle }}</div>
                    <div class="row" style="gap:6px;margin-top:12px;flex-wrap:wrap;">
                      <span class="badge" style="background:rgba(255,255,255,.18);color:#fff;">{{ resultEra }}</span>
                      <span class="badge" style="background:rgba(255,255,255,.18);color:#fff;">{{ resultCoords }}</span>
                      <span class="badge" style="background:rgba(255,255,255,.18);color:#fff;">{{ resultCategory }}</span>
                    </div>
                  </div>
                </div>
                <div class="card-body">
                  <!-- ↓ 识别置信度：浏览模式没有置信度 -->
                  <template v-if="result.confidence !== null && result.confidence !== undefined">
                    <div class="row between">
                      <span class="stat-label">{{ t('ar.guide.confidence') }}</span>
                      <span class="strong">{{ confPct }}%</span>
                    </div>
                    <div class="bar"><div class="bar-fill" :style="{ width: confPct + '%' }"></div></div>
                    <div v-if="result.notice" class="hint mt-8">{{ t('ar.guide.fallback') }}</div>

                    <!-- ↓ top-3 备选条形图 -->
                    <div class="label mt-16">{{ t('ar.guide.top3') }}</div>
                    <div v-for="(candidate, index) in result.top3" :key="candidate.key" class="mt-8">
                      <div class="row between">
                        <span class="small">{{ pickName(candidate) }}</span>
                        <span class="mono small">{{ candidate.percent }}%</span>
                      </div>
                      <div class="bar" style="height:6px;">
                        <div class="bar-fill" :style="{ width: Math.max(3, candidate.percent) + '%', background: index === 0 ? 'var(--accent)' : 'var(--muted)' }"></div>
                      </div>
                    </div>
                  </template>
                  <!-- ↓ 浏览模式提示 -->
                  <div v-else class="hint">{{ t('ar.guide.browseNotice') }}</div>

                  <!-- ↓ 操作按钮 -->
                  <div class="row mt-16" style="gap:8px;flex-wrap:wrap;">
                    <button class="btn btn-sm btn-primary" @click="toggleSpeak" :disabled="speechUnsupported">
                      <Icon :name="speaking ? 'x' : 'play'" :size="14" /> {{ speaking ? t('ar.guide.stop') : t('ar.guide.speak') }}
                    </button>
                    <button class="btn btn-sm" :class="result.collected ? 'btn-ghost' : 'btn-primary'" :disabled="result.collected" @click="addToCollection">
                      <Icon name="plus" :size="14" /> {{ result.collected ? t('ar.guide.inCollection') : t('ar.guide.add') }}
                    </button>
                  </div>
                </div>
              </section>

              <!-- ↓ 历史 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('ar.guide.history') }}</div></div>
                <div class="card-body">
                  <p v-for="(para, i) in history" :key="i" class="small muted" style="line-height:1.75;margin:0 0 8px;">{{ para }}</p>
                </div>
              </section>

              <!-- ↓ 诗词 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('ar.guide.poem') }}</div></div>
                <div class="card-body">
                  <div class="strong">{{ poem.title }}</div>
                  <div class="faint small" style="margin-top:2px;">{{ poem.meta }}</div>
                  <div style="background:var(--surface-2);border-left:3px solid var(--accent);border-radius:8px;padding:12px 14px;margin-top:10px;">
                    <div v-for="(line, i) in poem.lines" :key="i" class="mono" style="margin-top:4px;font-size:13px;">{{ line }}</div>
                    <div class="small muted" style="margin-top:8px;">{{ poem.note }}</div>
                  </div>
                </div>
              </section>

              <!-- ↓ 建筑 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('ar.guide.architecture') }}</div></div>
                <div class="card-body">
                  <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
                    <li v-for="(line, i) in architecture" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ul>
                </div>
              </section>

              <!-- ↓ 游览建议 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('ar.guide.tips') }}</div></div>
                <div class="card-body">
                  <ol class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
                    <li v-for="(line, i) in tips" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ol>
                </div>
              </section>

              <!-- ↓ 知识证据 -->
              <section v-if="evidence.length" class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ar.guide.evidence') }}</div>
                  <span class="badge">TF-IDF + BM25</span>
                </div>
                <div class="card-body">
                  <div v-for="(row, i) in evidence" :key="i" class="small muted" style="background:var(--surface-2);border-radius:8px;padding:8px 10px;margin-bottom:6px;">
                    {{ row.text }}
                    <span class="faint" style="margin-left:6px;">{{ row.score }}</span>
                  </div>
                </div>
              </section>

              <!-- ↓ 附近景点 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ar.guide.nearby') }}</div>
                  <span class="badge">{{ result.nearby.length }}</span>
                </div>
                <div class="card-body">
                  <div class="hint mb-8">{{ t('ar.guide.nearbyHint') }}</div>
                  <div class="grid grid-3">
                    <div v-for="n in result.nearby" :key="n.key" class="card clickable" style="box-shadow:none;background:var(--surface-2);" @click="openNearby(n)">
                      <div class="card-body" style="padding:12px;">
                        <div class="strong small">{{ pickName(n) }}</div>
                        <div class="faint small" style="margin-top:2px;">{{ travelText(n) }}</div>
                        <span v-if="n.curated" class="badge badge-accent" style="margin-top:6px;">{{ t('ar.guide.curated') }}</span>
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
        // ↓ 组件状态。
        data() {
            return {
                samples: [], // ↑ 示例图列表。
                file: null, // ↑ 待上传的 File 对象。
                previewUrl: "", // ↑ 本地预览 URL（object URL）。
                loading: false, // ↑ 识别中。
                result: null, // ↑ 识别或浏览结果。
                error: "", // ↑ 错误提示。
                speaking: false, // ↑ 语音朗读中。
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
            speechUnsupported() {
                // ↓ 检测浏览器是否支持语音合成。
                return !("speechSynthesis" in window);
            },
            resultLandmark() {
                // ↓ 结果中的景点对象。
                return this.result ? this.result.landmark : null;
            },
            resultName() {
                // ↓ 景点名称。
                return pickName(this.resultLandmark, this.locale);
            },
            resultSubtitle() {
                // ↓ 副标题。
                if (!this.resultLandmark) return "";
                // ↓ 按语言选择。
                return this.locale === "zh" ? this.resultLandmark.subtitle_zh : this.resultLandmark.subtitle_en;
            },
            resultEra() {
                // ↓ 年代。
                if (!this.resultLandmark) return "";
                // ↓ 按语言选择。
                return this.locale === "zh" ? this.resultLandmark.era_zh : this.resultLandmark.era_en;
            },
            resultCategory() {
                // ↓ 类别。
                if (!this.resultLandmark) return "";
                // ↓ 按语言选择。
                return this.locale === "zh" ? this.resultLandmark.category_zh : this.resultLandmark.category_en;
            },
            resultCoords() {
                // ↓ 经纬度。
                if (!this.resultLandmark) return "";
                // ↓ 取坐标。
                const c = this.resultLandmark.coordinates || {};
                // ↓ 格式化。
                return Number(c.lat || 0).toFixed(4) + ", " + Number(c.lng || 0).toFixed(4);
            },
            arStyle() {
                // ↓ 调色板。
                const palette = (this.resultLandmark && this.resultLandmark.palette) || ["#B45309", "#7C2D12", "#F59E0B"];
                // ↓ 渐变 + 高光。
                return {
                    color: "#fff",
                    background: "radial-gradient(circle at 18% 18%, " + palette[2] + "66, transparent 45%), linear-gradient(135deg, " + palette[0] + " 0%, " + palette[1] + " 100%)",
                };
            },
            confPct() {
                // ↓ 置信度百分比，保留一位小数。
                const value = this.result && this.result.confidence !== null ? Number(this.result.confidence) : 0;
                // ↓ 限制到 0~100。
                return Math.max(0, Math.min(100, Math.round(value * 1000) / 10));
            },
            history() {
                // ↓ 历史段落。
                if (!this.resultLandmark) return [];
                // ↓ 按语言选择。
                return safeList(this.locale === "zh" ? this.resultLandmark.history_zh : this.resultLandmark.history_en);
            },
            architecture() {
                // ↓ 建筑要点。
                if (!this.resultLandmark) return [];
                // ↓ 按语言选择。
                return safeList(this.locale === "zh" ? this.resultLandmark.architecture_zh : this.resultLandmark.architecture_en);
            },
            tips() {
                // ↓ 游览建议。
                if (!this.resultLandmark) return [];
                // ↓ 按语言选择。
                return safeList(this.locale === "zh" ? this.resultLandmark.tips_zh : this.resultLandmark.tips_en);
            },
            poem() {
                // ↓ 诗词对象。
                const raw = (this.resultLandmark && this.resultLandmark.poem) || {};
                // ↓ 是否中文。
                const zh = this.locale === "zh";
                // ↓ 返回展示字段。
                return {
                    title: zh ? (raw.title_zh || "") : (raw.title_en || ""),
                    meta: [zh ? raw.author_zh : raw.author_en, zh ? raw.dynasty_zh : raw.dynasty_en].filter(Boolean).join(" · "),
                    lines: safeList(zh ? raw.lines_zh : raw.lines_en),
                    note: zh ? (raw.note_zh || "") : (raw.note_en || ""),
                };
            },
            evidence() {
                // ↓ 知识证据。
                return this.result ? safeList(this.result.evidence) : [];
            },
        },
        // ↓ 挂载：加载示例图列表。
        mounted() {
            // ↓ 请求示例图。
            window.AIP.api.get("/api/domain/samples").then((data) => {
                // ↓ 保存。
                this.samples = data.items || [];
            }).catch(() => {
                // ↓ 示例图加载失败不影响主流程，静默忽略。
                this.samples = [];
            });
        },
        // ↓ 卸载：释放预览 URL 并停止朗读。
        beforeUnmount() {
            // ↓ 释放 object URL，避免内存泄漏。
            if (this.previewUrl) {
                // ↓ revoke 后该 URL 不能再访问。
                URL.revokeObjectURL(this.previewUrl);
            }
            // ↓ 停止语音。
            this.stopSpeaking();
        },
        // ↓ 方法集合。
        methods: {
            // ↓ 模板中取名称。
            pickName(row) {
                // ↓ 复用全局函数。
                return pickName(row, this.locale);
            },
            // ↓ 生成示例图地址。
            sampleUrl(key) {
                // ↓ 复用全局函数。
                return sampleUrl(key);
            },
            // ↓ 文件选择事件。
            onFile(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 调用统一处理。
                this.useFile(file);
            },
            // ↓ 拖拽放下事件。
            onDrop(event) {
                // ↓ 取拖拽文件。
                const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
                // ↓ 调用统一处理。
                this.useFile(file);
            },
            // ↓ 统一处理文件：类型校验 + 预览 + 清空旧结果。
            useFile(file) {
                // ↓ 没有文件直接返回。
                if (!file) return;
                // ↓ 只接受图片类型。
                if (!file.type || file.type.indexOf("image/") !== 0) {
                    // ↓ 提示。
                    this.error = window.AIP.t("ar.guide.badType");
                    // ↓ 结束。
                    return;
                }
                // ↓ 释放旧预览 URL。
                if (this.previewUrl) {
                    // ↓ 释放。
                    URL.revokeObjectURL(this.previewUrl);
                }
                // ↓ 保存文件。
                this.file = file;
                // ↓ 创建本地预览 URL。
                this.previewUrl = URL.createObjectURL(file);
                // ↓ 清空旧结果与错误，避免“新图配旧故事”。
                this.result = null;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 停止上一段朗读。
                this.stopSpeaking();
            },
            // ↓ 识别流程：先上传，再请求识别。
            async recognize() {
                // ↓ 没有文件则提示。
                if (!this.file) {
                    // ↓ 提示。
                    this.error = window.AIP.t("ar.guide.needFile");
                    // ↓ 结束。
                    return;
                }
                // ↓ 防重复提交。
                if (this.loading) return;
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 上传文件，得到 stored_name。
                    const upload = await window.AIP.api.upload(this.file);
                    // ↓ 调用识别接口。
                    const data = await window.AIP.api.post("/api/domain/recognize", {
                        stored_name: upload.stored_name,
                        locale: this.locale,
                    });
                    // ↓ 保存结果。
                    this.result = data;
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("ar.guide.recognizedToast"), "success");
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.error = err.message;
                    // ↓ 弹出错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 使用示例图：下载为 Blob，包装成 File 后自动识别。
            async useSample(sample) {
                // ↓ 加载中禁止重复点击。
                if (this.loading) return;
                try {
                    // ↓ 带令牌请求示例图。
                    const response = await fetch(sampleUrl(sample.key));
                    // ↓ 非 2xx 视为失败。
                    if (!response.ok) throw new Error("HTTP " + response.status);
                    // ↓ 转 Blob。
                    const blob = await response.blob();
                    // ↓ 包装成 File，文件名使用 key。
                    const file = new File([blob], sample.key + ".png", {type: "image/png"});
                    // ↓ 设置为当前文件。
                    this.useFile(file);
                    // ↓ 自动识别，减少一次点击。
                    await this.recognize();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 加入收藏。
            async addToCollection() {
                // ↓ 没有结果或已收藏直接返回。
                if (!this.resultLandmark || this.result.collected) return;
                try {
                    // ↓ 请求收藏接口。
                    const data = await window.AIP.api.post("/api/domain/collection", {landmark_key: this.resultLandmark.key});
                    // ↓ 更新本地状态。
                    this.result.collected = true;
                    // ↓ 根据是否重复给出提示。
                    window.AIP.toast(data.duplicate ? window.AIP.t("ar.guide.collectionExists") : window.AIP.t("ar.guide.collectionAdded"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 切换朗读。
            toggleSpeak() {
                // ↓ 正在朗读则停止。
                if (this.speaking) {
                    // ↓ 停止。
                    this.stopSpeaking();
                } else {
                    // ↓ 开始。
                    this.speak();
                }
            },
            // ↓ 朗读当前故事卡。
            speak() {
                // ↓ 不支持则提示。
                if (this.speechUnsupported) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ar.guide.speechUnsupported"), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 取消旧朗读。
                window.speechSynthesis.cancel();
                // ↓ 拼接文本。
                const parts = [this.resultName, this.resultSubtitle];
                // ↓ 追加历史。
                parts.push.apply(parts, this.history);
                // ↓ 追加诗词。
                parts.push(this.poem.title);
                parts.push.apply(parts, this.poem.lines);
                parts.push(this.poem.meta);
                // ↓ 追加建筑与建议。
                parts.push.apply(parts, this.architecture);
                parts.push.apply(parts, this.tips);
                // ↓ 创建语音对象。
                const utterance = new SpeechSynthesisUtterance(parts.filter(Boolean).join(". "));
                // ↓ 语言。
                utterance.lang = this.locale === "zh" ? "zh-CN" : "en-US";
                // ↓ 语速。
                utterance.rate = 0.95;
                // ↓ 结束回调。
                utterance.onend = () => {
                    this.speaking = false;
                };
                // ↓ 错误回调。
                utterance.onerror = () => {
                    this.speaking = false;
                };
                // ↓ 开始。
                window.speechSynthesis.speak(utterance);
                // ↓ 标记状态。
                this.speaking = true;
            },
            // ↓ 停止朗读。
            stopSpeaking() {
                // ↓ 支持时取消。
                if ("speechSynthesis" in window) {
                    // ↓ 取消队列。
                    window.speechSynthesis.cancel();
                }
                // ↓ 复位状态。
                this.speaking = false;
            },
            // ↓ 附近景点距离文案。
            travelText(item) {
                // ↓ 距离。
                const distance = Number(item.distance_km || 0).toFixed(1);
                // ↓ 3 公里内显示步行，否则显示驾车。
                if (item.distance_km <= 3) {
                    // ↓ 步行文案。
                    return distance + " km · " + item.walk_minutes + " " + window.AIP.t("ar.guide.walk");
                }
                // ↓ 驾车文案。
                return distance + " km · " + item.drive_minutes + " " + window.AIP.t("ar.guide.drive");
            },
            // ↓ 打开附近景点的故事（浏览模式，无置信度）。
            async openNearby(item) {
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/landmarks/" + item.key);
                    // ↓ 组装浏览结果。
                    this.result = {
                        method: "browse", // ↑ 标识为浏览模式。
                        landmark: data.landmark, // ↑ 完整景点。
                        confidence: null, // ↑ 浏览模式没有置信度。
                        top3: [], // ↑ 没有备选。
                        nearby: data.nearby || [], // ↑ 新景点的附近列表。
                        evidence: data.evidence || [], // ↑ 新证据。
                        collected: !!data.collected, // ↑ 收藏状态。
                        notice: "", // ↑ 无降级提示。
                    };
                    // ↓ 停止朗读。
                    this.stopSpeaking();
                    // ↓ 滚动到顶部，让用户看到新卡片。
                    window.scrollTo({top: 0, behavior: "smooth"});
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       二、景点图鉴
       ------------------------------------------------------------------ */
    const LandmarksView = {
        // ↓ 组件名。
        name: "ArLandmarksView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ar.landmarks.title') }}</h1>
            <p class="page-sub">{{ t('ar.landmarks.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 搜索与类别筛选 -->
        <section class="card">
          <div class="card-body">
            <div class="row" style="gap:8px;flex-wrap:wrap;">
              <input class="input" style="max-width:320px;" v-model="query" :placeholder="t('ar.landmarks.search')" />
              <button
                v-for="category in categories"
                :key="category.key"
                class="chip"
                :class="{ 'chip-active': currentCategory === category.key }"
                :style="currentCategory === category.key ? { background: 'var(--accent-soft)', color: 'var(--accent)' } : {}"
                @click="currentCategory = category.key"
              >
                {{ category.label }}
              </button>
            </div>
          </div>
        </section>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="table-empty mt-16">{{ t('common.loading') }}</div>

        <!-- ↓ 空状态：知识库为空 -->
        <section v-else-if="items.length === 0" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="book" /></div>
            <div class="empty-title">{{ t('ar.landmarks.empty') }}</div>
            <div class="empty-text">{{ t('ar.landmarks.emptyText') }}</div>
          </div>
        </section>

        <!-- ↓ 空状态：筛选无结果 -->
        <section v-else-if="filtered.length === 0" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="search" /></div>
            <div class="empty-title">{{ t('ar.landmarks.noMatch') }}</div>
            <div class="empty-text">{{ t('ar.landmarks.noMatchText') }}</div>
          </div>
        </section>

        <!-- ↓ 景点网格 -->
        <div v-else class="grid grid-3 mt-16">
          <div v-for="item in filtered" :key="item.key" class="card clickable" style="overflow:hidden;padding:0;" @click="open(item)">
            <div style="position:relative;height:150px;background:var(--surface-2);">
              <img
                v-if="!broken[item.key]"
                :src="sampleUrl(item.key)"
                :alt="item.key"
                style="width:100%;height:150px;object-fit:cover;display:block;"
                @error="markBroken(item.key)"
              />
              <div v-else :style="thumbStyle(item)" style="width:100%;height:150px;"></div>
              <span class="badge" style="position:absolute;left:10px;top:10px;background:rgba(15,23,42,.65);color:#fff;">{{ categoryName(item) }}</span>
              <span v-if="item.collected" class="badge badge-success" style="position:absolute;right:10px;top:10px;">{{ t('ar.landmarks.collected') }}</span>
            </div>
            <div class="card-body" style="padding:14px;">
              <div class="card-title" style="font-size:16px;">{{ pickName(item) }}</div>
              <p class="small muted" style="margin:6px 0 0;line-height:1.5;">{{ subtitle(item) }}</p>
              <div class="faint small" style="margin-top:8px;">{{ era(item) }}</div>
              <div class="row" style="gap:4px;margin-top:8px;flex-wrap:wrap;">
                <span v-for="tag in tags(item)" :key="tag" class="badge">{{ tag }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- ↓ 详情弹窗 -->
        <StoryModal
          v-if="detail"
          :landmark="detail.landmark"
          :nearby="detail.nearby"
          :evidence="detail.evidence"
          :collected="detail.collected"
          @close="detail = null"
          @add="addToCollection"
        />
      </div>
    `,
        // ↓ 注册局部组件。
        components: {StoryModal: StoryModal},
        // ↓ 组件状态。
        data() {
            return {
                items: [], // ↑ 景点列表。
                loading: false, // ↑ 加载中。
                query: "", // ↑ 搜索词。
                currentCategory: "all", // ↑ 当前类别。
                detail: null, // ↑ 详情弹窗数据。
                broken: {}, // ↑ 记录加载失败的示例图，回退为渐变占位。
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
            categories() {
                // ↓ 先放“全部”。
                const list = [{key: "all", label: window.AIP.t("ar.landmarks.all")}];
                // ↓ 用集合去重。
                const seen = {};
                // ↓ 遍历景点。
                this.items.forEach((item) => {
                    // ↓ 已处理则跳过。
                    if (seen[item.category]) return;
                    // ↓ 标记。
                    seen[item.category] = true;
                    // ↓ 追加。
                    list.push({key: item.category, label: this.categoryName(item)});
                });
                // ↓ 返回。
                return list;
            },
            filtered() {
                // ↓ 关键词转小写。
                const keyword = this.query.trim().toLowerCase();
                // ↓ 过滤。
                return this.items.filter((item) => {
                    // ↓ 类别条件。
                    if (this.currentCategory !== "all" && item.category !== this.currentCategory) return false;
                    // ↓ 无关键词则不筛选。
                    if (!keyword) return true;
                    // ↓ 拼接可搜索文本：中英文名、年代、标签。
                    const haystack = [
                        item.name_en, item.name_zh, item.era_en, item.era_zh,
                        (item.tags_en || []).join(" "), (item.tags_zh || []).join(" "),
                    ].join(" ").toLowerCase();
                    // ↓ 包含即命中。
                    return haystack.indexOf(keyword) >= 0;
                });
            },
        },
        // ↓ 挂载：加载景点。
        mounted() {
            // ↓ 请求列表。
            this.load();
        },
        // ↓ 方法集合。
        methods: {
            // ↓ 取名称。
            pickName(item) {
                // ↓ 复用全局函数。
                return pickName(item, this.locale);
            },
            // ↓ 示例图地址。
            sampleUrl(key) {
                // ↓ 复用全局函数。
                return sampleUrl(key);
            },
            // ↓ 副标题。
            subtitle(item) {
                // ↓ 按语言选择。
                return this.locale === "zh" ? item.subtitle_zh : item.subtitle_en;
            },
            // ↓ 年代。
            era(item) {
                // ↓ 按语言选择。
                return this.locale === "zh" ? item.era_zh : item.era_en;
            },
            // ↓ 类别名。
            categoryName(item) {
                // ↓ 按语言选择。
                return this.locale === "zh" ? item.category_zh : item.category_en;
            },
            // ↓ 标签。
            tags(item) {
                // ↓ 按语言选择，最多显示 3 个。
                return safeList(this.locale === "zh" ? item.tags_zh : item.tags_en).slice(0, 3);
            },
            // ↓ 示例图加载失败时回退为调色板渐变。
            markBroken(key) {
                // ↓ 记录失败。
                this.broken[key] = true;
            },
            // ↓ 生成回退背景。
            thumbStyle(item) {
                // ↓ 调色板。
                const palette = item.palette || ["#B45309", "#7C2D12", "#F59E0B"];
                // ↓ 渐变。
                return {background: "linear-gradient(135deg, " + palette[0] + " 0%, " + palette[1] + " 100%)"};
            },
            // ↓ 加载列表。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/landmarks");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 错误提示。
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
                    const data = await window.AIP.api.get("/api/domain/landmarks/" + item.key);
                    // ↓ 保存弹窗数据。
                    this.detail = data;
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 从弹窗收藏。
            async addToCollection(landmark) {
                try {
                    // ↓ 请求收藏。
                    const data = await window.AIP.api.post("/api/domain/collection", {landmark_key: landmark.key});
                    // ↓ 更新弹窗状态。
                    if (this.detail) this.detail.collected = true;
                    // ↓ 更新列表状态。
                    this.items = this.items.map((row) => row.key === landmark.key ? Object.assign({}, row, {collected: true}) : row);
                    // ↓ 提示。
                    window.AIP.toast(data.duplicate ? window.AIP.t("ar.guide.collectionExists") : window.AIP.t("ar.guide.collectionAdded"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、我的收藏与历史
       ------------------------------------------------------------------ */
    const CollectionView = {
        // ↓ 组件名。
        name: "ArCollectionView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ar.collection.title') }}</h1>
            <p class="page-sub">{{ t('ar.collection.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 顶部统计卡 -->
        <div v-if="stats" class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('ar.collection.totalVisits') }}</div>
            <div class="stat-value">{{ stats.total_visits }}</div>
            <div class="stat-foot">{{ stats.unique_landmarks }} / {{ stats.available_landmarks }} {{ t('ar.collection.unique') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ar.collection.saved') }}</div>
            <div class="stat-value">{{ stats.collection_count }}</div>
            <div class="stat-foot">{{ t('ar.collection.available') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ar.collection.top') }}</div>
            <div class="stat-value" style="font-size:18px;">{{ stats.top_landmark ? pickName(stats.top_landmark) : '—' }}</div>
            <div class="stat-foot">{{ stats.top_landmark ? stats.top_landmark.count + ' ×' : t('ar.collection.noTop') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('ar.collection.last') }}</div>
            <div class="stat-value" style="font-size:18px;">{{ stats.last_visit ? pickName(stats.last_visit) : '—' }}</div>
            <div class="stat-foot">{{ stats.last_visit ? fmtDate(stats.last_visit.created_at) : t('ar.collection.noTop') }}</div>
          </div>
        </div>

        <!-- ↓ 收藏列表 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('ar.collection.savedTitle') }}</div>
            <span class="badge badge-accent">{{ items.length }}</span>
          </div>
          <div class="card-body">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="book" /></div>
              <div class="empty-title">{{ t('ar.collection.noSaved') }}</div>
              <div class="empty-text">{{ t('ar.collection.noSavedText') }}</div>
            </div>
            <div v-else class="grid grid-3">
              <div v-for="item in items" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:14px;">
                  <div class="row between">
                    <div class="strong">{{ pickName(item.landmark) }}</div>
                    <button class="icon-btn" @click="removeCollection(item)"><Icon name="trash" :size="15" /></button>
                  </div>
                  <p class="small muted" style="margin:6px 0 0;line-height:1.5;">{{ subtitle(item.landmark) }}</p>
                  <div class="faint small" style="margin-top:6px;">{{ fmtDate(item.created_at) }}</div>
                  <button class="btn btn-sm btn-ghost mt-8" @click="open(item.landmark)">{{ t('ar.collection.open') }}</button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 历史表格 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('ar.collection.historyTitle') }}</div>
            <span class="badge">{{ history.length }}</span>
          </div>
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="history.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('ar.collection.noHistory') }}</div>
              <div class="empty-text">{{ t('ar.collection.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('ar.collection.landmark') }}</th>
                    <th>{{ t('ar.collection.confidence') }}</th>
                    <th>{{ t('ar.collection.method') }}</th>
                    <th>{{ t('ar.collection.date') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in history" :key="row.id">
                    <td>
                      <span class="strong">{{ row.landmark ? pickName(row.landmark) : row.landmark_key }}</span>
                      <div class="faint small" v-if="row.top3 && row.top3.length > 1">{{ t('ar.guide.top3') }}: {{ pickName(row.top3[1]) }}</div>
                    </td>
                    <td class="mono">{{ Math.round((row.confidence || 0) * 100) }}%</td>
                    <td><span class="badge" :class="row.method === 'resnet' ? 'badge-accent' : 'badge-warning'">{{ row.method === 'resnet' ? t('ar.guide.methodResnet') : t('ar.guide.methodRules') }}</span></td>
                    <td class="faint small nowrap">{{ fmtDate(row.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" v-if="row.landmark" @click="open(row.landmark)">{{ t('ar.collection.open') }}</button>
                        <button class="btn btn-sm btn-danger" @click="removeVisit(row)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 详情弹窗 -->
        <StoryModal
          v-if="detail"
          :landmark="detail.landmark"
          :nearby="detail.nearby"
          :evidence="detail.evidence"
          :collected="detail.collected"
          @close="detail = null"
          @add="addToCollection"
        />
      </div>
    `,
        // ↓ 注册局部组件。
        components: {StoryModal: StoryModal},
        // ↓ 组件状态。
        data() {
            return {
                items: [], // ↑ 收藏列表。
                history: [], // ↑ 识别历史。
                stats: null, // ↑ 统计。
                loading: false, // ↑ 加载中。
                detail: null, // ↑ 详情弹窗。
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
        // ↓ 挂载：加载全部数据。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法集合。
        methods: {
            // ↓ 取名称。
            pickName(row) {
                // ↓ 复用全局函数。
                return pickName(row, this.locale);
            },
            // ↓ 副标题。
            subtitle(item) {
                // ↓ 空值兜底。
                if (!item) return "";
                // ↓ 按语言选择。
                return this.locale === "zh" ? item.subtitle_zh : item.subtitle_en;
            },
            // ↓ 日期格式化：复用平台函数。
            fmtDate(value) {
                // ↓ apply 透传参数，保持与平台一致。
                return window.AIP.fmtDate(value);
            },
            // ↓ 并行加载收藏、历史、统计。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                try {
                    // ↓ 三个请求互不依赖，用 Promise.all 并行。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/collection"),
                        window.AIP.api.get("/api/domain/history"),
                        window.AIP.api.get("/api/domain/stats"),
                    ]);
                    // ↓ 收藏。
                    this.items = results[0].items || [];
                    // ↓ 历史。
                    this.history = results[1].items || [];
                    // ↓ 统计。
                    this.stats = results[2];
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(landmark) {
                try {
                    // ↓ 请求完整详情。
                    const data = await window.AIP.api.get("/api/domain/landmarks/" + landmark.key);
                    // ↓ 保存。
                    this.detail = data;
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 收藏（历史中的景点可能尚未收藏）。
            async addToCollection(landmark) {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/collection", {landmark_key: landmark.key});
                    // ↓ 更新弹窗。
                    if (this.detail) this.detail.collected = true;
                    // ↓ 提示。
                    window.AIP.toast(data.duplicate ? window.AIP.t("ar.guide.collectionExists") : window.AIP.t("ar.guide.collectionAdded"), "success");
                    // ↓ 刷新列表与统计。
                    this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除收藏。
            async removeCollection(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("ar.collection.remove"), window.AIP.t("ar.collection.removeConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/collection/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除历史。
            async removeVisit(row) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("ar.collection.deleteVisitConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + row.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、方法与模型
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "ArMethodView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ar.method.title') }}</h1>
            <p class="page-sub">{{ t('ar.method.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge" :class="modelReady ? 'badge-success' : 'badge-warning'">{{ modelReady ? t('ar.method.ready') : t('ar.method.notReady') }}</span>
          </div>
        </div>

        <!-- ↓ 加载 / 错误 -->
        <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
        <div v-else-if="error" class="card"><div class="card-body error-text">{{ error }}</div></div>

        <template v-else-if="meta">
          <!-- ↓ 指标卡 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('ar.method.accuracy') }}</div>
              <div class="stat-value">{{ accuracyPct }}%</div>
              <div class="stat-foot">{{ meta.test_samples }} {{ t('ar.method.testSamples') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ar.method.trainSamples') }}</div>
              <div class="stat-value">{{ meta.train_samples }}</div>
              <div class="stat-foot">{{ meta.per_class }} × {{ meta.labels.length }} {{ t('ar.method.classes') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ar.method.params') }}</div>
              <div class="stat-value">{{ fmtNum(paramCount) }}</div>
              <div class="stat-foot">{{ meta.channels }} channels · {{ meta.blocks }} blocks</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ar.method.trainTime') }}</div>
              <div class="stat-value">{{ meta.training_seconds }}s</div>
              <div class="stat-foot">{{ t('ar.method.loss') }} {{ finalLoss }}</div>
            </div>
          </div>

          <!-- ↓ ResNet 结构图 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ar.method.diagram') }}</div><span class="badge">SmallResNet</span></div>
            <div class="card-body">
              <div class="row" style="align-items:stretch;gap:6px;flex-wrap:wrap;">
                <div v-for="(layer, index) in layers" :key="layer.title" class="row" style="align-items:center;gap:6px;">
                  <div style="min-width:138px;background:var(--surface-2);border:1px solid var(--border);border-radius:10px;padding:10px 12px;">
                    <div class="strong small">{{ layer.title }}</div>
                    <div class="faint small" style="margin-top:2px;line-height:1.4;">{{ layer.desc }}</div>
                  </div>
                  <span v-if="index < layers.length - 1" class="faint" style="font-size:18px;">→</span>
                </div>
              </div>
              <div class="hint mt-16">{{ t('ar.method.skip') }}</div>
            </div>
          </section>

          <!-- ↓ 损失曲线 + PCA -->
          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ar.method.lossCurve') }}</div></div>
              <div class="card-body"><div ref="loss" class="chart" style="height:280px;"></div></div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ar.method.pca') }}</div></div>
              <div class="card-body">
                <div ref="pca" class="chart" style="height:280px;"></div>
                <div class="hint mt-8">{{ t('ar.method.pcaNote') }}</div>
              </div>
            </section>
          </div>

          <!-- ↓ 每类指标 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ar.method.perClass') }}</div></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('ar.method.classes') }}</th>
                      <th>{{ t('ar.method.precision') }}</th>
                      <th>{{ t('ar.method.recall') }}</th>
                      <th>{{ t('ar.method.f1') }}</th>
                      <th>{{ t('ar.method.support') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in perClassRows" :key="row.key">
                      <td class="strong">{{ row.name }}</td>
                      <td class="mono">{{ pct(row.precision) }}%</td>
                      <td class="mono">{{ pct(row.recall) }}%</td>
                      <td class="mono">{{ pct(row.f1) }}%</td>
                      <td class="mono">{{ row.support }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 混淆矩阵 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ar.method.confusion') }}</div><span class="badge">{{ meta.test_samples }}</span></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table" style="font-size:11.5px;">
                  <thead>
                    <tr>
                      <th>{{ t('ar.method.trueLabel') }}</th>
                      <th v-for="row in confusionRows" :key="'p-' + row.key" class="center">{{ row.name }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in confusionRows" :key="row.key">
                      <td class="strong nowrap">{{ row.name }}</td>
                      <td v-for="(value, index) in row.cells" :key="'c-' + index" class="center mono" :style="cellStyle(value)">{{ value }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 算法解释 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ar.method.explainTitle') }}</div></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('ar.method.convTitle') }}</div>
                  <p class="small muted" style="line-height:1.75;">{{ t('ar.method.convText') }}</p>
                </div>
                <div>
                  <div class="label">{{ t('ar.method.resTitle') }}</div>
                  <p class="small muted" style="line-height:1.75;">{{ t('ar.method.resText') }}</p>
                </div>
                <div>
                  <div class="label">{{ t('ar.method.trainTitle') }}</div>
                  <p class="small muted" style="line-height:1.75;">{{ t('ar.method.trainText') }}</p>
                </div>
                <div>
                  <div class="label">{{ t('ar.method.augTitle') }}</div>
                  <p class="small muted" style="line-height:1.75;">{{ t('ar.method.augText') }}</p>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 局限性 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ar.method.limitations') }}</div></div>
            <div class="card-body">
              <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.75;">
                <li style="margin-bottom:6px;">{{ t('ar.method.lim1') }}</li>
                <li style="margin-bottom:6px;">{{ t('ar.method.lim2') }}</li>
                <li style="margin-bottom:6px;">{{ t('ar.method.lim3') }}</li>
              </ul>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 组件状态。
        data() {
            return {
                loading: false, // ↑ 加载中。
                error: "", // ↑ 错误信息。
                modelData: null, // ↑ /model 响应。
                lossChart: null, // ↑ 损失曲线实例。
                pcaChart: null, // ↑ PCA 散点实例。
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
            meta() {
                // ↓ 取出训练元数据。
                return this.modelData ? this.modelData.meta : null;
            },
            modelReady() {
                // ↓ 模型是否加载成功。
                return !!(this.modelData && this.modelData.ready);
            },
            accuracyPct() {
                // ↓ 准确率百分比。
                return Math.round(((this.meta && this.meta.accuracy) || 0) * 1000) / 10;
            },
            finalLoss() {
                // ↓ 最后一轮损失。
                const history = (this.meta && this.meta.loss_history) || [];
                // ↓ 空则返回 0。
                return history.length ? Number(history[history.length - 1]).toFixed(3) : "0.000";
            },
            paramCount() {
                // ↓ 空元数据返回 0。
                if (!this.meta) return 0;
                // ↓ 通道数。
                const channels = Number(this.meta.channels || 12);
                // ↓ 输入通道固定为 3。
                const inputChannels = 3;
                // ↓ 类别数。
                const classes = (this.meta.labels || []).length;
                // ↓ Stem 参数：3×3 卷积权重 + 偏置。
                let total = inputChannels * channels * 9 + channels;
                // ↓ 每个残差块两个 3×3 卷积。
                total += Number(this.meta.blocks || 2) * 2 * (channels * channels * 9 + channels);
                // ↓ 全连接层。
                total += channels * classes + classes;
                // ↓ 返回。
                return total;
            },
            layers() {
                // ↓ 读取当前语言，让计算属性在切换语言时重新求值。
                const locale = this.locale;
                // ↓ 用语言变量触发响应式依赖（同时避免未使用变量告警）。
                void locale;
                // ↓ 结构图各层，中英文根据当前语言生成。
                return [
                    {title: window.AIP.t("ar.method.input"), desc: window.AIP.t("ar.method.inputDesc")},
                    {title: window.AIP.t("ar.method.stem"), desc: window.AIP.t("ar.method.stemDesc")},
                    {title: window.AIP.t("ar.method.block"), desc: window.AIP.t("ar.method.blockDesc")},
                    {title: window.AIP.t("ar.method.gap"), desc: window.AIP.t("ar.method.gapDesc")},
                    {title: window.AIP.t("ar.method.dense"), desc: window.AIP.t("ar.method.denseDesc")},
                    {title: window.AIP.t("ar.method.softmax"), desc: window.AIP.t("ar.method.softmaxDesc")},
                ];
            },
            perClassRows() {
                // ↓ 空元数据返回空数组。
                if (!this.meta) return [];
                // ↓ 组装每类行。
                return (this.meta.per_class || []).map((row) => ({
                    key: row.key,
                    name: this.className(row.key),
                    precision: row.precision,
                    recall: row.recall,
                    f1: row.f1,
                    support: row.support,
                }));
            },
            confusionRows() {
                // ↓ 空元数据返回空数组。
                if (!this.meta) return [];
                // ↓ 逐行转换。
                return (this.meta.labels || []).map((key, index) => ({
                    key: key,
                    name: this.className(key),
                    cells: (this.meta.confusion_matrix && this.meta.confusion_matrix[index]) || [],
                }));
            },
            cmMax() {
                // ↓ 找矩阵最大值，用于热力着色。
                let max = 1;
                // ↓ 遍历。
                (this.meta && this.meta.confusion_matrix || []).forEach((row) => {
                    // ↓ 每个单元格。
                    row.forEach((value) => {
                        // ↓ 更新最大值。
                        if (value > max) max = value;
                    });
                });
                // ↓ 返回。
                return max;
            },
            pcaSeries() {
                // ↓ 空则返回空数组。
                if (!this.meta || !this.meta.pca) return [];
                // ↓ 按类别分组。
                const groups = {};
                // ↓ 遍历散点。
                (this.meta.pca.points || []).forEach((point) => {
                    // ↓ 初始化分组。
                    if (!groups[point.label]) groups[point.label] = [];
                    // ↓ 追加坐标。
                    groups[point.label].push([point.x, point.y]);
                });
                // ↓ 每类一个系列。
                return (this.meta.labels || []).map((key, index) => ({
                    name: this.className(key),
                    type: "scatter",
                    symbolSize: 8,
                    itemStyle: {color: MODEL_COLORS[index % MODEL_COLORS.length]},
                    data: groups[index] || [],
                }));
            },
        },
        // ↓ 挂载：加载模型信息。
        mounted() {
            // ↓ 请求。
            this.load();
        },
        // ↓ 语言切换时重绘图表（图例与轴名需要更新）。
        watch: {
            locale() {
                // ↓ 下一帧重绘。
                this.$nextTick(this.renderCharts);
            },
        },
        // ↓ 卸载：销毁图表实例。
        beforeUnmount() {
            // ↓ 销毁损失图。
            if (this.lossChart) this.lossChart.dispose();
            // ↓ 销毁 PCA 图。
            if (this.pcaChart) this.pcaChart.dispose();
        },
        // ↓ 方法集合。
        methods: {
            // ↓ 数值格式化：复用平台函数。
            fmtNum(value) {
                // ↓ 调用平台格式化。
                return window.AIP.fmtNum(value);
            },
            // ↓ 百分比格式化。
            pct(value) {
                // ↓ 四舍五入到一位小数。
                return Math.round((Number(value) || 0) * 1000) / 10;
            },
            // ↓ 类别显示名。
            className(key) {
                // ↓ 查找元数据中的类别。
                const row = ((this.meta && this.meta.classes) || []).find((item) => item.key === key);
                // ↓ 按语言返回。
                return row ? (this.locale === "zh" ? row.zh : row.en) : key;
            },
            // ↓ 混淆矩阵单元格热力样式。
            cellStyle(value) {
                // ↓ 数值越大底色越深。
                const alpha = value > 0 ? (0.12 + 0.78 * (value / this.cmMax)) : 0;
                // ↓ 深色背景时文字用白色。
                const color = value > this.cmMax * 0.55 ? "#fff" : "inherit";
                // ↓ 返回样式。
                return {background: "rgba(180,83,9," + alpha.toFixed(3) + ")", color: color};
            },
            // ↓ 加载模型信息并绘制图表。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求。
                    this.modelData = await window.AIP.api.get("/api/domain/model");
                    // ↓ 下一帧绘制图表，确保 DOM 已渲染。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 保存错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 绘制损失曲线与 PCA 散点。
            renderCharts() {
                // ↓ DOM 未就绪或没有元数据时返回。
                if (!this.meta || !this.$refs.loss || !this.$refs.pca) return;
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 损失曲线配置。
                const lossOption = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    grid: {left: 44, right: 18, top: 26, bottom: 30},
                    xAxis: {
                        type: "category",
                        name: "epoch",
                        data: (this.meta.loss_history || []).map((_, index) => String(index + 1)),
                        axisLabel: {fontSize: 10},
                    },
                    yAxis: {
                        type: "value",
                        name: "loss",
                        axisLabel: {fontSize: 10},
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                    },
                    series: [{
                        type: "line",
                        smooth: true,
                        symbolSize: 4,
                        data: this.meta.loss_history || [],
                        lineStyle: {width: 2, color: accent},
                        itemStyle: {color: accent},
                        areaStyle: {color: "rgba(180,83,9,.12)"},
                    }],
                };
                // ↓ PCA 配置。
                const pcaOption = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "item"},
                    legend: {type: "scroll", bottom: 0, textStyle: {fontSize: 10}},
                    grid: {left: 46, right: 18, top: 22, bottom: 54},
                    xAxis: {
                        type: "value",
                        name: "PC1",
                        axisLabel: {fontSize: 10},
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                    },
                    yAxis: {
                        type: "value",
                        name: "PC2",
                        axisLabel: {fontSize: 10},
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                    },
                    series: this.pcaSeries,
                };
                // ↓ 销毁旧实例，避免重复挂载。
                if (this.lossChart) this.lossChart.dispose();
                // ↓ 创建损失图。
                this.lossChart = window.AIP.chart(this.$refs.loss, lossOption);
                // ↓ 销毁旧 PCA 实例。
                if (this.pcaChart) this.pcaChart.dispose();
                // ↓ 创建 PCA 图。
                this.pcaChart = window.AIP.chart(this.$refs.pca, pcaOption);
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入 AR 讲解。
        home: "guide",
        // ↓ 四个视图。
        views: [
            {
                key: "guide",
                icon: "spark",
                label: {en: "AR guide", zh: "AR 讲解"},
                roles: ["user", "admin"],
                component: GuideView
            },
            {
                key: "landmarks",
                icon: "book",
                label: {en: "Landmarks", zh: "景点图鉴"},
                roles: ["user", "admin"],
                component: LandmarksView
            },
            {
                key: "collection",
                icon: "clock",
                label: {en: "My collection", zh: "我的收藏"},
                roles: ["user", "admin"],
                component: CollectionView
            },
            {
                key: "method",
                icon: "chart",
                label: {en: "Method & model", zh: "方法与模型"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：所有键都同时提供英文与中文。
        i18n: {
            en: {
                "ar.guide.title": "AR heritage guide",
                "ar.guide.subtitle": "Upload or drop a landmark photo. The residual network recognises it and builds a story card with history, poems, architecture, tips and narration.",
                "ar.guide.offline": "Offline ResNet",
                "ar.guide.uploadTitle": "Landmark photo",
                "ar.guide.dropTitle": "Drop a photo here",
                "ar.guide.dropHint": "PNG, JPG or WEBP · the image stays on this machine",
                "ar.guide.choose": "Choose a photo",
                "ar.guide.noFile": "No photo selected yet",
                "ar.guide.recognize": "Recognise this landmark",
                "ar.guide.recognizing": "Reading the photo…",
                "ar.guide.samples": "Or try a sample",
                "ar.guide.sampleHint": "Samples are the same stylised drawings used for training, so the full flow can be tested offline.",
                "ar.guide.emptyTitle": "Your AR story card will appear here",
                "ar.guide.emptyText": "Choose a photo of a Hangzhou landmark. The classifier returns a top-1 result, top-3 alternatives, nearby places and a narrated story.",
                "ar.guide.howTitle": "How the guide works",
                "ar.guide.how1": "Resize the photo to 32×32 and feed it to a trained residual CNN.",
                "ar.guide.how2": "Read the softmax probabilities for eight Hangzhou landmarks.",
                "ar.guide.how3": "Join the result with bilingual history, poem, architecture and tips.",
                "ar.guide.how4": "Narrate with the browser speech engine and save the visit locally.",
                "ar.guide.arBadge": "AR STORY CARD",
                "ar.guide.browseBadge": "Browsing",
                "ar.guide.confidence": "Recognition confidence",
                "ar.guide.top3": "Top-3 alternatives",
                "ar.guide.methodResnet": "SmallResNet",
                "ar.guide.methodRules": "Colour rules",
                "ar.guide.fallback": "The model file was unavailable, so this result comes from the colour-rule fallback. Treat the confidence as a rough hint.",
                "ar.guide.speak": "Listen",
                "ar.guide.stop": "Stop",
                "ar.guide.add": "Add to collection",
                "ar.guide.added": "Added",
                "ar.guide.inCollection": "In collection",
                "ar.guide.speechUnsupported": "Speech synthesis is not available in this browser.",
                "ar.guide.needFile": "Choose a photo first.",
                "ar.guide.badType": "Please choose an image file (PNG, JPG, WEBP or BMP).",
                "ar.guide.history": "History",
                "ar.guide.poem": "Poem",
                "ar.guide.architecture": "Architecture",
                "ar.guide.tips": "Visiting tips",
                "ar.guide.evidence": "Knowledge base evidence",
                "ar.guide.nearby": "Nearby landmarks",
                "ar.guide.nearbyHint": "Sorted by great-circle distance from this landmark.",
                "ar.guide.browseNotice": "You are browsing a saved story. Upload a photo to get a fresh recognition.",
                "ar.guide.openStory": "Open story",
                "ar.guide.recognizedToast": "Landmark recognised.",
                "ar.guide.collectionAdded": "Saved to your collection.",
                "ar.guide.collectionExists": "Already in your collection.",
                "ar.guide.walk": "min walk",
                "ar.guide.drive": "min drive",
                "ar.guide.curated": "Editor's pick",
                "ar.landmarks.title": "Landmark atlas",
                "ar.landmarks.subtitle": "Eight Hangzhou landmarks with bilingual history, poems and practical tips. Click a card to open the full story.",
                "ar.landmarks.search": "Search by name, era or tag",
                "ar.landmarks.all": "All",
                "ar.landmarks.noMatch": "No landmark matches this filter",
                "ar.landmarks.noMatchText": "Try another keyword or switch back to All.",
                "ar.landmarks.empty": "No landmarks available",
                "ar.landmarks.emptyText": "The knowledge base could not be loaded.",
                "ar.landmarks.collected": "Collected",
                "ar.collection.title": "My collection",
                "ar.collection.subtitle": "Every recognition and saved story stays in the local database on this machine.",
                "ar.collection.totalVisits": "Recognitions",
                "ar.collection.unique": "unique landmarks",
                "ar.collection.saved": "Saved stories",
                "ar.collection.available": "in the atlas",
                "ar.collection.top": "Most recognised",
                "ar.collection.last": "Last visit",
                "ar.collection.noTop": "Nothing yet",
                "ar.collection.savedTitle": "Saved stories",
                "ar.collection.noSaved": "Nothing saved yet",
                "ar.collection.noSavedText": "Open a landmark story and press Add to collection.",
                "ar.collection.historyTitle": "Recognition history",
                "ar.collection.noHistory": "No recognitions yet",
                "ar.collection.noHistoryText": "Upload a photo in the AR guide to create your first record.",
                "ar.collection.landmark": "Landmark",
                "ar.collection.confidence": "Confidence",
                "ar.collection.method": "Method",
                "ar.collection.date": "When",
                "ar.collection.remove": "Remove",
                "ar.collection.removeConfirm": "Remove this landmark from your collection?",
                "ar.collection.deleteVisitConfirm": "Delete this recognition record?",
                "ar.collection.open": "Open story",
                "ar.method.title": "Method & model",
                "ar.method.subtitle": "A small residual CNN trained offline on procedurally drawn landmark images, with full metrics and a PCA view of learned features.",
                "ar.method.diagram": "Residual network diagram",
                "ar.method.input": "Input",
                "ar.method.inputDesc": "32×32 RGB photo",
                "ar.method.stem": "Stem convolution",
                "ar.method.stemDesc": "3×3 conv, 12 filters + ReLU",
                "ar.method.block": "Residual block ×2",
                "ar.method.blockDesc": "3×3 conv → ReLU → 3×3 conv → +x → ReLU",
                "ar.method.gap": "Global average pool",
                "ar.method.gapDesc": "12 feature values",
                "ar.method.dense": "Dense layer",
                "ar.method.denseDesc": "12 → 8 logits",
                "ar.method.softmax": "Softmax",
                "ar.method.softmaxDesc": "8 landmark probabilities",
                "ar.method.skip": "Skip connection: the input x is added to F(x), so gradients can flow directly through the block.",
                "ar.method.explainTitle": "What the network learns",
                "ar.method.convTitle": "Convolution",
                "ar.method.convText": "Each 3×3 filter slides over the image and produces a feature map. Early filters react to colour patches and edges; later residual blocks combine them into roof shapes, arches, lanterns and jade patterns.",
                "ar.method.resTitle": "Residual connection",
                "ar.method.resText": "A residual block learns a correction F(x) and adds the original input x. The identity path keeps gradients alive and makes a deeper network easier to optimise.",
                "ar.method.trainTitle": "Training",
                "ar.method.trainText": "The model is trained with cross-entropy loss and momentum SGD on 640 augmented drawings, validated on 160 held-out drawings. Augmentation includes shift, scale, rotation, brightness and Gaussian noise.",
                "ar.method.augTitle": "Why synthetic images",
                "ar.method.augText": "A stylised drawing set gives clean labels and lets the whole pipeline stay offline. It also makes the class differences explicit: silhouettes, palettes and repeated patterns.",
                "ar.method.accuracy": "Test accuracy",
                "ar.method.trainSamples": "Training images",
                "ar.method.testSamples": "test images",
                "ar.method.params": "Parameters",
                "ar.method.classes": "Classes",
                "ar.method.loss": "Final loss",
                "ar.method.trainTime": "Training time",
                "ar.method.perClass": "Per-class quality",
                "ar.method.precision": "Precision",
                "ar.method.recall": "Recall",
                "ar.method.f1": "F1",
                "ar.method.support": "Support",
                "ar.method.confusion": "Confusion matrix",
                "ar.method.trueLabel": "True \\ Predicted",
                "ar.method.lossCurve": "Loss curve",
                "ar.method.pca": "PCA of pooled features",
                "ar.method.pcaNote": "Each dot is one test image projected from the 12-dimensional pooled feature to two principal components. Well-separated clusters mean the classifier sees distinct visual signatures.",
                "ar.method.limitations": "Limitations",
                "ar.method.lim1": "The training set is stylised, not photographic. Real photos with heavy perspective, occlusion or night lighting may be misclassified; the app returns top-3 alternatives so the user can recover.",
                "ar.method.lim2": "The model is deliberately tiny (about 5k parameters) to train with pure NumPy on a laptop. It is a teaching model, not a production landmark recogniser.",
                "ar.method.lim3": "The offline knowledge base covers eight landmarks only. Nearby suggestions use straight-line distance, not real roads or traffic.",
                "ar.method.noModel": "The model file is missing. The guide will fall back to colour rules.",
                "ar.method.ready": "Model loaded",
                "ar.method.notReady": "Fallback mode",
            },
            zh: {
                "ar.guide.title": "历史景点 AR 讲解员",
                "ar.guide.subtitle": "上传或拖入一张景点照片，残差网络自动识别，并生成包含历史、诗词、建筑、建议与语音朗读的讲解卡。",
                "ar.guide.offline": "离线残差网络",
                "ar.guide.uploadTitle": "景点照片",
                "ar.guide.dropTitle": "把照片拖到这里",
                "ar.guide.dropHint": "支持 PNG、JPG、WEBP · 图片只保存在本机",
                "ar.guide.choose": "选择照片",
                "ar.guide.noFile": "还没有选择照片",
                "ar.guide.recognize": "识别这个景点",
                "ar.guide.recognizing": "正在读取照片…",
                "ar.guide.samples": "或试用示例图片",
                "ar.guide.sampleHint": "示例图与训练数据使用同一套风格化绘制，因此可以完全离线测试整条流程。",
                "ar.guide.emptyTitle": "讲解卡会显示在这里",
                "ar.guide.emptyText": "选择一张杭州景点照片，分类器会给出 top-1 结果、top-3 备选、附近景点以及可朗读的故事卡。",
                "ar.guide.howTitle": "讲解器如何工作",
                "ar.guide.how1": "把照片缩放到 32×32，输入训练好的残差卷积网络。",
                "ar.guide.how2": "读取八个杭州景点的 softmax 概率。",
                "ar.guide.how3": "把识别结果与双语历史、诗词、建筑、建议拼接。",
                "ar.guide.how4": "用浏览器语音合成朗读，并把游览记录保存在本地。",
                "ar.guide.arBadge": "AR 讲解卡",
                "ar.guide.browseBadge": "浏览模式",
                "ar.guide.confidence": "识别置信度",
                "ar.guide.top3": "Top-3 备选",
                "ar.guide.methodResnet": "SmallResNet",
                "ar.guide.methodRules": "颜色规则",
                "ar.guide.fallback": "模型文件缺失，本次结果来自颜色规则降级；置信度只能作为粗略参考。",
                "ar.guide.speak": "朗读",
                "ar.guide.stop": "停止",
                "ar.guide.add": "加入收藏",
                "ar.guide.added": "已加入",
                "ar.guide.inCollection": "已收藏",
                "ar.guide.speechUnsupported": "当前浏览器不支持语音合成。",
                "ar.guide.needFile": "请先选择一张照片。",
                "ar.guide.badType": "请选择图片文件（PNG、JPG、WEBP 或 BMP）。",
                "ar.guide.history": "历史沿革",
                "ar.guide.poem": "诗词",
                "ar.guide.architecture": "建筑要点",
                "ar.guide.tips": "游览建议",
                "ar.guide.evidence": "知识库检索证据",
                "ar.guide.nearby": "附近景点",
                "ar.guide.nearbyHint": "按与该景点的球面距离从近到远排序。",
                "ar.guide.browseNotice": "当前为浏览模式。上传一张照片即可获得新的识别结果。",
                "ar.guide.openStory": "打开故事",
                "ar.guide.recognizedToast": "识别完成。",
                "ar.guide.collectionAdded": "已加入收藏。",
                "ar.guide.collectionExists": "该景点已在收藏中。",
                "ar.guide.walk": "分钟步行",
                "ar.guide.drive": "分钟车程",
                "ar.guide.curated": "编辑推荐",
                "ar.landmarks.title": "景点图鉴",
                "ar.landmarks.subtitle": "八处杭州景点，配有双语历史、诗词与实用建议；点击卡片查看完整故事。",
                "ar.landmarks.search": "按名称、年代或标签搜索",
                "ar.landmarks.all": "全部",
                "ar.landmarks.noMatch": "没有符合条件的景点",
                "ar.landmarks.noMatchText": "换一个关键词，或切回“全部”。",
                "ar.landmarks.empty": "暂无景点数据",
                "ar.landmarks.emptyText": "知识库加载失败，请检查 data_seed/landmarks.json。",
                "ar.landmarks.collected": "已收藏",
                "ar.collection.title": "我的收藏",
                "ar.collection.subtitle": "每次识别与收藏都保存在本机数据库里，可随时回看。",
                "ar.collection.totalVisits": "识别次数",
                "ar.collection.unique": "个不同景点",
                "ar.collection.saved": "收藏故事",
                "ar.collection.available": "图鉴中共有",
                "ar.collection.top": "最常识别",
                "ar.collection.last": "最近一次",
                "ar.collection.noTop": "暂无记录",
                "ar.collection.savedTitle": "收藏的故事",
                "ar.collection.noSaved": "还没有收藏",
                "ar.collection.noSavedText": "打开一个景点故事，点击“加入收藏”。",
                "ar.collection.historyTitle": "识别历史",
                "ar.collection.noHistory": "还没有识别记录",
                "ar.collection.noHistoryText": "去 AR 讲解页上传一张照片，创建第一条记录。",
                "ar.collection.landmark": "景点",
                "ar.collection.confidence": "置信度",
                "ar.collection.method": "方法",
                "ar.collection.date": "时间",
                "ar.collection.remove": "取消收藏",
                "ar.collection.removeConfirm": "确定从收藏中移除该景点？",
                "ar.collection.deleteVisitConfirm": "确定删除这条识别记录？",
                "ar.collection.open": "打开故事",
                "ar.method.title": "方法与模型",
                "ar.method.subtitle": "在本地用程序化绘制的景点图训练的小型残差 CNN，附完整指标与特征 PCA 可视化。",
                "ar.method.diagram": "残差网络结构",
                "ar.method.input": "输入",
                "ar.method.inputDesc": "32×32 RGB 照片",
                "ar.method.stem": "Stem 卷积",
                "ar.method.stemDesc": "3×3 卷积，12 个滤波器 + ReLU",
                "ar.method.block": "残差块 ×2",
                "ar.method.blockDesc": "3×3 卷积 → ReLU → 3×3 卷积 → +x → ReLU",
                "ar.method.gap": "全局平均池化",
                "ar.method.gapDesc": "得到 12 维特征",
                "ar.method.dense": "全连接层",
                "ar.method.denseDesc": "12 → 8 个 logits",
                "ar.method.softmax": "Softmax",
                "ar.method.softmaxDesc": "8 个景点概率",
                "ar.method.skip": "跳跃连接：输入 x 与 F(x) 相加，梯度可以直接穿过残差块回传。",
                "ar.method.explainTitle": "网络学到了什么",
                "ar.method.convTitle": "卷积",
                "ar.method.convText": "每个 3×3 滤波器在图像上滑动并生成特征图。浅层滤波器对颜色块与边缘敏感，后面的残差块把它们组合成屋顶、拱桥、灯笼与玉琮纹样。",
                "ar.method.resTitle": "残差连接",
                "ar.method.resText": "残差块学习一个修正量 F(x)，再把原始输入 x 加回来。恒等路径让梯度保持畅通，使更深的网络更容易优化。",
                "ar.method.trainTitle": "训练",
                "ar.method.trainText": "使用交叉熵损失与动量 SGD，在 640 张增强后的绘制图上训练，在 160 张留出图上验证。增强包括平移、缩放、旋转、亮度扰动与高斯噪声。",
                "ar.method.augTitle": "为什么用合成图",
                "ar.method.augText": "风格化绘制集标签干净、可以完全离线生成，也能把类别差异做得更明确：轮廓、配色与重复图案。",
                "ar.method.accuracy": "测试准确率",
                "ar.method.trainSamples": "训练图片",
                "ar.method.testSamples": "张测试图",
                "ar.method.params": "参数量",
                "ar.method.classes": "类别数",
                "ar.method.loss": "最终损失",
                "ar.method.trainTime": "训练耗时",
                "ar.method.perClass": "每类质量",
                "ar.method.precision": "精确率",
                "ar.method.recall": "召回率",
                "ar.method.f1": "F1",
                "ar.method.support": "样本数",
                "ar.method.confusion": "混淆矩阵",
                "ar.method.trueLabel": "真实 \\ 预测",
                "ar.method.lossCurve": "损失曲线",
                "ar.method.pca": "池化特征 PCA",
                "ar.method.pcaNote": "每个点是一张测试图：把 12 维池化特征投影到两个主成分。类别簇分得越开，说明分类器看到的视觉特征越独特。",
                "ar.method.limitations": "局限性",
                "ar.method.lim1": "训练集是风格化绘制而非真实照片。透视强烈、遮挡严重或夜景照片可能被误判；应用会返回 top-3 备选，方便用户自行纠正。",
                "ar.method.lim2": "模型刻意做得很小（约 5 千参数），以便在笔记本上用纯 NumPy 训练。它是教学模型，不是生产级景点识别器。",
                "ar.method.lim3": "离线知识库只覆盖八个景点；附近推荐使用直线球面距离，不考虑真实道路与交通。",
                "ar.method.noModel": "模型文件缺失，讲解器会降级到颜色规则。",
                "ar.method.ready": "模型已加载",
                "ar.method.notReady": "降级模式",
            },
        },
    };
})();
