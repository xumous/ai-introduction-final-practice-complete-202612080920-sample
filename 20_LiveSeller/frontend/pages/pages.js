/* ==========================================================================
   pages.js —— 农村电商直播脚本工作室（LiveSeller）的业务页面

   页面结构：
   - Studio：录入农产品信息 → 生成结构化脚本（钩子/产地/品质/优惠/异议/催单），
     右侧模拟观众评论流（情感分类 + K-Means 聚类）与 UCB 互动策略面板；
   - A/B compare：同一产品生成两版不同说服角度的脚本，按维度对比并导出；
   - History：历史会话列表、详情（脚本/评论/老虎机状态）、导出与删除；
   - Method：SVM / NB / K-Means / UCB 的原理、公式、指标、先验与限制说明。

   平台能力通过 window.AIP 访问；AIP 在 shell.js 中创建，组件运行时才使用，
   因此文件加载阶段不直接解构，避免时序问题。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    /* ------------------------------------------------------------------
       一、通用辅助函数
       ------------------------------------------------------------------ */

    // ↓ 情感标签 → 徽标样式：正面绿、负面红、中性灰蓝。
    function sentimentBadge(label) {
        // ↓ 三分类映射。
        if (label === "positive") return "badge-success";
        // ↓ 负面。
        if (label === "negative") return "badge-danger";
        // ↓ 中性。
        return "badge-info";
    }

    // ↓ 情感标签的当前语言名称。
    function sentimentText(label, locale) {
        // ↓ 词典。
        const map = {
            positive: {en: "Positive", zh: "正面"},
            neutral: {en: "Neutral", zh: "中性"},
            negative: {en: "Negative", zh: "负面"},
        };
        // ↓ 缺省回退到原标签。
        return (map[label] || {en: label, zh: label})[locale] || label;
    }

    // ↓ 从 {en, zh} 结构里取当前语言；不是对象时原样返回。
    function pick(value, locale) {
        // ↓ 为空。
        if (!value) return "";
        // ↓ 字符串直接返回。
        if (typeof value === "string") return value;
        // ↓ 对象取对应语言，缺失回退英文。
        return value[locale] || value.en || value.zh || "";
    }

    // ↓ 把脚本拼成纯文本，供复制、朗读与本地导出使用。
    function scriptText(script, locale, withCue) {
        // ↓ 空脚本直接返回空串。
        if (!script) return "";
        // ↓ 行容器。
        const lines = [];
        // ↓ 标题。
        lines.push(pick(script.product_name, locale) + " · " + pick(script.angle_label, locale));
        // ↓ 摘要。
        lines.push(pick(script.summary, locale));
        // ↓ 空行分隔。
        lines.push("");
        // ↓ 逐段。
        (script.sections || []).forEach(function (section) {
            // ↓ 段落标题与时间。
            lines.push("[" + section.timing + "] " + pick(section.title, locale));
            // ↓ 台词。
            (section.lines || []).forEach(function (line) {
                // ↓ 当前语言。
                lines.push(pick(line, locale));
            });
            // ↓ 主播提示（可选）。
            if (withCue) {
                // ↓ 提示。
                lines.push("→ " + pick(section.cue, locale));
            }
            // ↓ 段落之间留空行。
            lines.push("");
        });
        // ↓ 返回完整文本。
        return lines.join("\n");
    }

    // ↓ 触发浏览器下载纯文本（用于 A/B 对比页与前端本地导出）。
    function downloadText(filename, text) {
        // ↓ 构造 Markdown Blob。
        const blob = new Blob([text], {type: "text/markdown;charset=utf-8"});
        // ↓ 生成临时 URL。
        const url = URL.createObjectURL(blob);
        // ↓ 创建隐藏链接。
        const link = document.createElement("a");
        // ↓ 地址。
        link.href = url;
        // ↓ 文件名。
        link.download = filename;
        // ↓ 插入文档（部分浏览器要求）。
        document.body.appendChild(link);
        // ↓ 触发点击。
        link.click();
        // ↓ 移除。
        link.remove();
        // ↓ 延迟释放 URL，避免下载尚未开始就被回收。
        setTimeout(function () {
            URL.revokeObjectURL(url);
        }, 1500);
    }

    // ↓ 浏览器语音合成：不支持时返回 false，由调用方提示。
    function speakText(text, locale) {
        // ↓ 能力检测。
        if (!("speechSynthesis" in window) || typeof window.SpeechSynthesisUtterance === "undefined") {
            // ↓ 不支持。
            return false;
        }
        // ↓ 清空上一段，避免排队。
        window.speechSynthesis.cancel();
        // ↓ 构造朗读对象。
        const utterance = new window.SpeechSynthesisUtterance(text);
        // ↓ 语言：中文用 zh-CN，英文用 en-US。
        utterance.lang = locale === "zh" ? "zh-CN" : "en-US";
        // ↓ 语速略慢，符合直播口播节奏。
        utterance.rate = 0.98;
        // ↓ 开始朗读。
        window.speechSynthesis.speak(utterance);
        // ↓ 成功。
        return true;
    }

    // ↓ 生成安全的导出文件名：只保留字母、数字、下划线与短横线。
    function safeName(text) {
        // ↓ 替换非法字符。
        const cleaned = String(text || "script").replace(/[^A-Za-z0-9_\-]+/g, "_");
        // ↓ 限制长度并返回。
        return cleaned.slice(0, 48) || "script";
    }

    /* ------------------------------------------------------------------
       二、Studio：产品录入、脚本生成、评论流与 UCB
       ------------------------------------------------------------------ */
    const StudioView = {
        // ↓ 组件名，便于 Vue Devtools 辨识。
        name: "LiveSellerStudio",
        // ↓ 模板：左栏“产品 + 脚本”，右栏“直播间 + 策略”。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、说明与全局操作 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ls.title') }}</h1>
            <p class="page-sub">{{ t('ls.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="resetAll"><Icon name="refresh" :size="15" /> {{ t('ls.reset') }}</button>
            <button class="btn btn-primary" :disabled="!script || !sessionId" @click="exportScript">
              <Icon name="download" :size="15" /> {{ t('ls.export') }}
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：产品档案 + 生成的脚本 -->
          <div class="stack">
            <!-- ↓ 产品档案卡 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ls.productProfile') }}</div>
                <span class="badge badge-accent">{{ t('ls.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="field">
                  <label class="label">{{ t('ls.product') }}</label>
                  <select class="select" v-model="productCode" @change="applyProduct">
                    <option v-for="item in products" :key="item.code" :value="item.code">{{ pick(item.name) }}</option>
                  </select>
                </div>

                <!-- ↓ 语言切换：中英文各自拥有独立字段，生成时同时使用 -->
                <div class="between mt-8">
                  <span class="hint">{{ t('ls.editLang') }}</span>
                  <div class="row" style="gap:6px;">
                    <button class="btn btn-sm" :class="editLang === 'en' ? 'btn-primary' : 'btn-ghost'" @click="editLang = 'en'">English</button>
                    <button class="btn btn-sm" :class="editLang === 'zh' ? 'btn-primary' : 'btn-ghost'" @click="editLang = 'zh'">中文</button>
                  </div>
                </div>

                <!-- ↓ 英文档案 -->
                <div v-if="editLang === 'en'" class="grid grid-2 mt-8">
                  <div class="field">
                    <label class="label">{{ t('ls.name') }}</label>
                    <input class="input" v-model="formEn.name_en" :placeholder="t('ls.namePlaceholder')" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.price') }}</label>
                    <input class="input" type="number" step="0.1" min="0" v-model="price" :placeholder="t('ls.priceHint')" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.origin') }}</label>
                    <input class="input" v-model="formEn.origin_en" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.harvest') }}</label>
                    <input class="input" v-model="formEn.harvest_en" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.taste') }}</label>
                    <input class="input" v-model="formEn.taste_en" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.certification') }}</label>
                    <input class="input" v-model="formEn.certification_en" />
                  </div>
                  <div class="field" style="grid-column:1 / -1;">
                    <label class="label">{{ t('ls.audience') }}</label>
                    <input class="input" v-model="formEn.audience_en" />
                  </div>
                </div>

                <!-- ↓ 中文档案 -->
                <div v-else class="grid grid-2 mt-8">
                  <div class="field">
                    <label class="label">{{ t('ls.name') }}</label>
                    <input class="input" v-model="formZh.name_zh" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.price') }}</label>
                    <input class="input" type="number" step="0.1" min="0" v-model="price" :placeholder="t('ls.priceHint')" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.origin') }}</label>
                    <input class="input" v-model="formZh.origin_zh" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.harvest') }}</label>
                    <input class="input" v-model="formZh.harvest_zh" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.taste') }}</label>
                    <input class="input" v-model="formZh.taste_zh" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ls.certification') }}</label>
                    <input class="input" v-model="formZh.certification_zh" />
                  </div>
                  <div class="field" style="grid-column:1 / -1;">
                    <label class="label">{{ t('ls.audience') }}</label>
                    <input class="input" v-model="formZh.audience_zh" />
                  </div>
                </div>

                <!-- ↓ 说服角度选择 -->
                <div class="field mt-8">
                  <label class="label">{{ t('ls.angle') }}</label>
                  <div class="row" style="gap:6px;flex-wrap:wrap;">
                    <button v-for="angle in angles" :key="angle.key" class="chip" :class="variant === angle.key ? 'badge-accent' : ''" @click="variant = angle.key">
                      {{ angle.key }} · {{ pick(angle) }}
                    </button>
                  </div>
                  <div class="hint mt-8">{{ angleDesc }}</div>
                </div>

                <!-- ↓ 生成按钮 -->
                <div class="between mt-16">
                  <span class="hint">{{ t('ls.generateHint') }}</span>
                  <button class="btn btn-primary" :disabled="generating" @click="generate">
                    <span v-if="generating" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ generating ? t('ls.generating') : t('ls.generate') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 脚本展示：未生成时显示空状态 -->
            <section v-if="!script" class="card">
              <div class="empty" style="padding:48px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="play" :size="26" /></div>
                <div class="empty-title">{{ t('ls.emptyScriptTitle') }}</div>
                <div class="empty-text">{{ t('ls.emptyScriptText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">Hook</span>
                  <span class="badge">Origin</span>
                  <span class="badge">Proof</span>
                  <span class="badge">Offer</span>
                  <span class="badge">Objection</span>
                  <span class="badge">CTA</span>
                </div>
              </div>
            </section>

            <!-- ↓ 脚本主体 -->
            <section v-else class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ls.script') }} · {{ pick(script.angle_label) }}</div>
                <div class="row">
                  <button class="btn btn-sm btn-ghost" @click="copyScript"><Icon name="copy" :size="14" /> {{ t('ls.copy') }}</button>
                  <button class="btn btn-sm btn-ghost" @click="speakScript"><Icon name="play" :size="14" /> {{ t('ls.speak') }}</button>
                  <label class="checkbox"><input type="checkbox" v-model="bilingual" /> {{ t('ls.bilingual') }}</label>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 脚本摘要指标 -->
                <div class="grid grid-4">
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('ls.score') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ script.persuasion_score }}<span class="faint small">/100</span></div>
                  </div>
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('ls.duration') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ script.total_duration }}<span class="faint small">s</span></div>
                  </div>
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('ls.lines') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ script.total_lines }}</div>
                  </div>
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('ls.confidence') }}</div>
                    <div class="stat-value" style="font-size:22px;">{{ Math.round(script.confidence * 100) }}%</div>
                  </div>
                </div>

                <!-- ↓ 3-gram 语域检查：困惑度越低越贴近领域表达 -->
                <div class="hint mt-8">{{ t('ls.lmCheck') }} · 3-gram PPL {{ script.lm.average_perplexity }}</div>

                <!-- ↓ 段落列表 -->
                <div class="stack mt-16">
                  <div v-for="section in script.sections" :key="section.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:14px 16px;">
                      <div class="between">
                        <div class="row">
                          <span class="badge badge-accent">{{ section.order }}</span>
                          <span class="strong">{{ pick(section.title) }}</span>
                          <span class="badge">{{ section.timing }}</span>
                        </div>
                        <div class="row">
                          <span class="faint small mono">{{ section.word_count }} {{ t('ls.words') }}</span>
                          <button class="icon-btn" :title="t('ls.copy')" @click="copySection(section)"><Icon name="copy" :size="14" /></button>
                          <button class="icon-btn" :title="t('ls.speak')" @click="speakSection(section)"><Icon name="play" :size="14" /></button>
                        </div>
                      </div>

                      <!-- ↓ 段落目标 -->
                      <p class="small muted mt-8" style="margin-bottom:8px;">{{ pick(section.goal) }}</p>

                      <!-- ↓ 台词 -->
                      <div class="stack" style="gap:8px;">
                        <div v-for="(line, index) in section.lines" :key="index">
                          <p class="small" style="margin:0;">
                            <span class="mono faint">{{ section.order }}.{{ index + 1 }}</span>
                            {{ pick(line) }}
                          </p>
                          <p v-if="bilingual" class="faint small" style="margin:2px 0 0 20px;">{{ pick(line, locale === 'zh' ? 'en' : 'zh') }}</p>
                        </div>
                      </div>

                      <!-- ↓ 主播动作提示 -->
                      <div class="hint mt-8"><Icon name="spark" :size="13" /> {{ t('ls.hostCue') }}: {{ pick(section.cue) }}</div>

                      <!-- ↓ 检索证据：为什么这样写 -->
                      <div v-if="section.evidence.length" class="faint small mt-8">
                        {{ t('ls.whyItWorks') }} · {{ pick(section.evidence[0], locale === 'zh' ? 'title_zh' : 'title_en') }}
                        <span class="mono">({{ section.evidence[0].score }})</span>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- ↓ 评分解读 -->
                <div class="card mt-16" style="box-shadow:none;">
                  <div class="card-head"><div class="card-title">{{ t('ls.scoreBreakdown') }}</div><span class="badge">{{ t('ls.heuristic') }}</span></div>
                  <div class="card-body">
                    <div class="stack" style="gap:6px;">
                      <div v-for="rule in script.score_breakdown.breakdown" :key="rule.key" class="row between">
                        <span class="small">{{ locale === 'zh' ? rule.label_zh : rule.label_en }}<span class="faint"> · {{ rule.hits }} {{ t('ls.hits') }}</span></span>
                        <span class="mono small">{{ rule.points }}</span>
                      </div>
                      <div class="divider"></div>
                      <div class="row between"><span class="small">{{ t('ls.specificity') }}</span><span class="mono small">{{ script.score_breakdown.specificity }}</span></div>
                      <div class="row between"><span class="small">{{ t('ls.objections') }}</span><span class="mono small">{{ script.score_breakdown.objections }}</span></div>
                      <div class="row between"><span class="small">{{ t('ls.rhythm') }}</span><span class="mono small">{{ script.score_breakdown.rhythm }}</span></div>
                      <div class="row between"><span class="small">{{ t('ls.fit') }}</span><span class="mono small">{{ script.score_breakdown.fit }}</span></div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：直播间评论 + UCB 策略 -->
          <div class="stack">
            <!-- ↓ 评论流卡 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ls.liveRoom') }}</div>
                <div class="row">
                  <select class="select" style="width:auto;" v-model="tone">
                    <option value="mixed">{{ t('ls.toneMixed') }}</option>
                    <option value="positive">{{ t('ls.tonePositive') }}</option>
                    <option value="negative">{{ t('ls.toneNegative') }}</option>
                  </select>
                  <button class="btn btn-sm btn-primary" :disabled="!sessionId || streaming" @click="stream">
                    <span v-if="streaming" class="btn-spinner"></span>
                    <Icon v-else name="message" :size="14" />
                    <span>{{ streaming ? t('ls.streaming') : t('ls.stream') }}</span>
                  </button>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 生成前提示 -->
                <div v-if="!sessionId" class="empty" style="padding:24px 12px;">
                  <div class="empty-icon"><Icon name="message" /></div>
                  <div class="empty-title">{{ t('ls.needScript') }}</div>
                  <div class="empty-text">{{ t('ls.needScriptText') }}</div>
                </div>

                <!-- ↓ 有会话时展示统计与评论 -->
                <template v-else>
                  <div class="row between">
                    <span class="faint small">{{ t('ls.totalComments') }}: <span class="mono strong">{{ totalComments }}</span></span>
                    <span class="faint small" v-if="summary">{{ t('ls.agreement') }}: <span class="mono">{{ Math.round(summary.agreement * 100) }}%</span></span>
                  </div>
                  <div class="row mt-8" style="gap:6px;flex-wrap:wrap;" v-if="summary">
                    <span class="badge badge-success">{{ t('ls.positive') }} {{ summary.counts.positive || 0 }}</span>
                    <span class="badge badge-info">{{ t('ls.neutral') }} {{ summary.counts.neutral || 0 }}</span>
                    <span class="badge badge-danger">{{ t('ls.negative') }} {{ summary.counts.negative || 0 }}</span>
                    <span class="badge">{{ summary.model || '—' }}</span>
                  </div>

                  <!-- ↓ 评论列表：最新的在最上面 -->
                  <div class="stack mt-16" style="max-height:380px;overflow-y:auto;">
                    <div v-if="comments.length === 0" class="faint small center" style="padding:24px 0;">{{ t('ls.noCommentsText') }}</div>
                    <div v-for="comment in comments" :key="comment.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="between">
                          <span class="faint small mono">{{ comment.audience }}</span>
                          <span class="badge" :class="badge(comment.label)">{{ sentiment(comment.label) }}</span>
                        </div>
                        <div class="small mt-8">{{ comment.text }}</div>
                        <div class="faint small mt-8">
                          {{ t('ls.cluster') }} {{ comment.cluster }} · {{ Math.round(comment.confidence * 100) }}% · <span class="mono">{{ comment.model }}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </template>
              </div>
            </section>

            <!-- ↓ K-Means 聚类摘要 -->
            <section v-if="clusters.length" class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ls.clusters') }}</div>
                <span class="badge">K-Means · k={{ clusterInfo.k }}</span>
              </div>
              <div class="card-body">
                <div class="stack" style="gap:8px;">
                  <div v-for="cluster in clusters" :key="cluster.cluster" class="row between">
                    <div>
                      <div class="small strong">#{{ cluster.cluster }} · {{ sentiment(cluster.dominant) }}</div>
                      <div class="faint small">{{ cluster.top_terms.join(' · ') || '—' }}</div>
                    </div>
                    <span class="badge">{{ cluster.size }} {{ t('ls.commentsUnit') }}</span>
                  </div>
                </div>
                <div class="hint mt-8">{{ t('ls.clusterHint') }} · inertia {{ clusterInfo.inertia }}</div>
              </div>
            </section>

            <!-- ↓ UCB 策略面板 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ls.ucb') }}</div>
                <span class="badge badge-accent">UCB1</span>
              </div>
              <div class="card-body">
                <div v-if="!sessionId" class="muted small">{{ t('ls.needScript') }}</div>
                <template v-else>
                  <!-- ↓ 本次选中的策略 -->
                  <div v-if="chosen" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <span class="strong">{{ pick(chosen.label) }}</span>
                        <span class="badge badge-success">{{ t('ls.reward') }} {{ chosen.reward }}</span>
                      </div>
                      <p class="small muted mt-8" style="margin-bottom:0;">{{ pick(chosen.cue) }}</p>
                      <p class="faint small mt-8" style="margin-bottom:0;">{{ pick(chosen.principle) }}</p>
                      <div class="row mt-8" style="gap:6px;flex-wrap:wrap;">
                        <span class="badge">{{ t('ls.posRatio') }} {{ Math.round(context.positive_ratio * 100) }}%</span>
                        <span class="badge">{{ t('ls.negRatio') }} {{ Math.round(context.negative_ratio * 100) }}%</span>
                        <span class="badge">{{ t('ls.mood') }} {{ context.mood_modifier }}</span>
                      </div>
                    </div>
                  </div>
                  <div v-else class="muted small">{{ t('ls.noTactic') }}</div>

                  <!-- ↓ 选择按钮 -->
                  <button class="btn btn-primary btn-block mt-16" :disabled="choosing" @click="chooseTactic">
                    <span v-if="choosing" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ choosing ? t('ls.choosing') : t('ls.chooseTactic') }}</span>
                  </button>

                  <!-- ↓ 手臂统计条 -->
                  <div class="stack mt-16" style="gap:10px;">
                    <div v-for="arm in arms" :key="arm.arm">
                      <div class="between small">
                        <span :class="arm.chosen ? 'strong' : ''">{{ pick(arm.label) }}</span>
                        <span class="mono faint">{{ arm.count }} × · {{ Math.round(arm.mean * 100) }}%</span>
                      </div>
                      <div class="bar mt-8"><div class="bar-fill" :style="{ width: barWidth(arm.mean), background: arm.chosen ? 'var(--accent)' : 'var(--muted)' }"></div></div>
                      <div class="faint small" style="font-size:11px;">{{ t('ls.ucbScore') }}: {{ arm.ucb === null ? '∞' : arm.ucb }}</div>
                    </div>
                  </div>
                  <div class="hint mt-8">{{ t('ls.formula') }}: UCB = mean + sqrt(2 ln N / n)</div>
                  <div class="faint small mt-8">{{ t('ls.totalPulls') }}: {{ banditTotal }}</div>
                </template>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 响应式数据。
        data() {
            return {
                // ↓ 当前语言与翻译在 computed 中提供。
                products: [],
                angles: [],
                productCode: "",
                editLang: "en",
                variant: "A",
                price: "",
                formEn: {
                    name_en: "",
                    origin_en: "",
                    harvest_en: "",
                    taste_en: "",
                    certification_en: "",
                    audience_en: ""
                },
                formZh: {
                    name_zh: "",
                    origin_zh: "",
                    harvest_zh: "",
                    taste_zh: "",
                    certification_zh: "",
                    audience_zh: ""
                },
                generating: false,
                script: null,
                sessionId: 0,
                product: null,
                bilingual: false,
                tone: "mixed",
                streaming: false,
                comments: [],
                summary: null,
                clusters: [],
                clusterInfo: {k: 0, inertia: 0},
                totalComments: 0,
                commentSeq: 0,
                arms: [],
                banditTotal: 0,
                chosen: null,
                context: null,
                choosing: false,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前界面语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 当前角度的说明文字。
            angleDesc() {
                // ↓ 找到当前角度。
                const angle = this.angles.find((item) => item.key === this.variant);
                // ↓ 返回说明。
                return angle ? pick(angle.desc || angle, this.locale) : "";
            },
        },
        // ↓ 挂载：加载产品目录。
        mounted() {
            this.loadProducts();
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板里调用通用函数。
            pick(value, forceLocale) {
                return pick(value, forceLocale || this.locale);
            },
            // ↓ 情感徽标。
            badge(label) {
                return sentimentBadge(label);
            },
            // ↓ 情感名称。
            sentiment(label) {
                return sentimentText(label, this.locale);
            },
            // ↓ 进度条宽度。
            barWidth(value) {
                return Math.max(2, Math.min(100, Math.round(Number(value || 0) * 100))) + "%";
            },
            // ↓ 加载产品。
            async loadProducts() {
                try {
                    // ↓ 请求目录。
                    const data = await window.AIP.api.get("/api/domain/seller/products");
                    // ↓ 保存。
                    this.products = data.items || [];
                    this.angles = data.angles || [];
                    // ↓ 默认选第一个产品，并填充表单。
                    if (this.products.length) {
                        this.productCode = this.products[0].code;
                        this.applyProduct();
                    }
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 把产品资料填入中英文表单。
            applyProduct() {
                // ↓ 查找产品。
                const item = this.products.find((row) => row.code === this.productCode);
                // ↓ 未找到。
                if (!item) return;
                // ↓ 英文档案。
                this.formEn = {
                    name_en: item.name_en || "",
                    origin_en: item.origin_en || "",
                    harvest_en: item.harvest_en || "",
                    taste_en: item.taste_en || "",
                    certification_en: item.certification_en || "",
                    audience_en: item.audience_en || "",
                };
                // ↓ 中文档案。
                this.formZh = {
                    name_zh: item.name_zh || "",
                    origin_zh: item.origin_zh || "",
                    harvest_zh: item.harvest_zh || "",
                    taste_zh: item.taste_zh || "",
                    certification_zh: item.certification_zh || "",
                    audience_zh: item.audience_zh || "",
                };
                // ↓ 价格。
                this.price = item.price;
            },
            // ↓ 生成脚本。
            async generate() {
                // ↓ 防重复。
                if (this.generating) return;
                // ↓ 至少要有名字。
                if (!this.formEn.name_en.trim() && !this.formZh.name_zh.trim()) {
                    window.AIP.toast(window.AIP.t("ls.needProduct"), "error");
                    return;
                }
                // ↓ 开始。
                this.generating = true;
                try {
                    // ↓ 组合请求体：产品编码 + 覆盖字段 + 角度。
                    const body = Object.assign({
                        product_code: this.productCode,
                        variant: this.variant,
                        price: this.price
                    }, this.formEn, this.formZh);
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/seller/script/generate", body);
                    // ↓ 保存脚本与会话。
                    this.script = data.script;
                    this.sessionId = data.session_id;
                    this.product = data.product;
                    // ↓ 清空上一场的直播状态。
                    this.comments = [];
                    this.summary = null;
                    this.clusters = [];
                    this.clusterInfo = {k: 0, inertia: 0};
                    this.totalComments = 0;
                    this.chosen = null;
                    this.context = null;
                    // ↓ 加载先验手臂统计。
                    await this.loadBandit();
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ls.generated"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.generating = false;
                }
            },
            // ↓ 重置工作区（不清数据库，只清当前视图）。
            resetAll() {
                this.script = null;
                this.sessionId = 0;
                this.product = null;
                this.comments = [];
                this.summary = null;
                this.clusters = [];
                this.clusterInfo = {k: 0, inertia: 0};
                this.totalComments = 0;
                this.arms = [];
                this.banditTotal = 0;
                this.chosen = null;
                this.context = null;
            },
            // ↓ 复制整份脚本。
            copyScript() {
                window.AIP.copy(scriptText(this.script, this.locale, true));
            },
            // ↓ 朗读整份脚本。
            speakScript() {
                // ↓ 调浏览器语音。
                const ok = speakText(scriptText(this.script, this.locale, false), this.locale);
                // ↓ 不支持时提示。
                window.AIP.toast(ok ? window.AIP.t("ls.speechStarted") : window.AIP.t("ls.speechUnsupported"), ok ? "info" : "error");
            },
            // ↓ 单段文本。
            sectionText(section) {
                const lines = [];
                (section.lines || []).forEach(function (line) {
                    lines.push(pick(line, window.AIP.state.locale));
                });
                // ↓ 加上主播提示。
                lines.push("→ " + pick(section.cue, window.AIP.state.locale));
                return lines.join("\n");
            },
            // ↓ 复制单段。
            copySection(section) {
                window.AIP.copy(this.sectionText(section));
            },
            // ↓ 朗读单段。
            speakSection(section) {
                const ok = speakText(this.sectionText(section), this.locale);
                window.AIP.toast(ok ? window.AIP.t("ls.speechStarted") : window.AIP.t("ls.speechUnsupported"), ok ? "info" : "error");
            },
            // ↓ 导出 Markdown：优先走后端下载，保证内容与数据库一致。
            async exportScript() {
                // ↓ 没有会话则本地导出。
                if (!this.sessionId) {
                    window.AIP.toast(window.AIP.t("ls.exportEmpty"), "error");
                    return;
                }
                try {
                    // ↓ 下载。
                    const filename = "liveseller_" + safeName(this.productCode) + "_" + this.variant + ".md";
                    await window.AIP.api.download("/api/domain/seller/history/" + this.sessionId + "/export?format=md&variant=" + this.variant, filename);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 模拟一批评论。
            async stream() {
                // ↓ 必须有会话。
                if (!this.sessionId || this.streaming) return;
                // ↓ 开始。
                this.streaming = true;
                try {
                    // ↓ 请求 8 条评论。
                    const data = await window.AIP.api.post("/api/domain/seller/sessions/" + this.sessionId + "/comments", {
                        count: 8,
                        tone: this.tone,
                    });
                    // ↓ 新评论放到最前面，并补充唯一 key。
                    const fresh = (data.items || []).map((item) => {
                        this.commentSeq += 1;
                        return Object.assign({}, item, {key: this.sessionId + "-" + this.commentSeq});
                    });
                    this.comments = fresh.concat(this.comments).slice(0, 60);
                    // ↓ 摘要与聚类。
                    this.summary = data.summary;
                    this.clusters = (data.clusters && data.clusters.clusters) || [];
                    this.clusterInfo = data.clusters || {k: 0, inertia: 0};
                    this.totalComments = data.total_comments;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ls.streamed"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.streaming = false;
                }
            },
            // ↓ 加载手臂统计。
            async loadBandit() {
                // ↓ 无会话则跳过。
                if (!this.sessionId) return;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/seller/sessions/" + this.sessionId + "/bandit");
                    // ↓ 保存。
                    this.arms = data.arms || [];
                    this.banditTotal = data.total || 0;
                } catch (err) {
                    // ↓ 静默失败：不阻塞脚本展示。
                    this.arms = [];
                }
            },
            // ↓ 选择下一个互动策略。
            async chooseTactic() {
                // ↓ 防重复。
                if (!this.sessionId || this.choosing) return;
                // ↓ 开始。
                this.choosing = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/seller/sessions/" + this.sessionId + "/tactic", {});
                    // ↓ 保存结果。
                    this.chosen = data.chosen;
                    this.context = data.context;
                    this.arms = data.arms || [];
                    this.banditTotal = data.total || 0;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ls.tacticChosen"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.choosing = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、A/B compare：两版脚本对比
       ------------------------------------------------------------------ */
    const CompareView = {
        // ↓ 组件名。
        name: "LiveSellerCompare",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ls.abTitle') }}</h1>
            <p class="page-sub">{{ t('ls.abSub') }}</p>
          </div>
        </div>

        <!-- ↓ 参数卡 -->
        <section class="card">
          <div class="card-body">
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('ls.product') }}</label>
                <select class="select" v-model="productCode">
                  <option v-for="item in products" :key="item.code" :value="item.code">{{ pick(item.name) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('ls.anglePair') }}</label>
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <span class="badge badge-accent">A · {{ t('ls.angleA') }}</span>
                  <span class="badge">B · {{ t('ls.angleB') }}</span>
                </div>
              </div>
              <div class="field" style="justify-content:flex-end;">
                <label class="label">&nbsp;</label>
                <button class="btn btn-primary" :disabled="comparing || !productCode" @click="compare">
                  <span v-if="comparing" class="btn-spinner"></span>
                  <Icon v-else name="chart" :size="15" />
                  <span>{{ comparing ? t('ls.comparing') : t('ls.compare') }}</span>
                </button>
              </div>
            </div>
            <div class="hint">{{ t('ls.abHint') }}</div>
          </div>
        </section>

        <!-- ↓ 空状态 -->
        <section v-if="!result" class="card mt-16">
          <div class="empty" style="padding:48px 24px;">
            <div class="empty-icon" style="width:56px;height:56px;"><Icon name="chart" :size="26" /></div>
            <div class="empty-title">{{ t('ls.abEmpty') }}</div>
            <div class="empty-text">{{ t('ls.abEmptyText') }}</div>
          </div>
        </section>

        <!-- ↓ 对比结果 -->
        <template v-else>
          <!-- ↓ 胜者横幅 -->
          <section class="card mt-16">
            <div class="card-body">
              <div class="between">
                <div class="row">
                  <span class="badge badge-accent">{{ t('ls.winner') }}</span>
                  <span class="strong">{{ result.winner }} · {{ pick(result.variants[result.winner].angle_label) }}</span>
                </div>
                <div class="row">
                  <span class="mono small">A {{ result.variants.A.persuasion_score }}</span>
                  <span class="faint">/</span>
                  <span class="mono small">B {{ result.variants.B.persuasion_score }}</span>
                </div>
              </div>
              <p class="hint mt-8" style="margin-bottom:0;">{{ t('ls.abNote') }}</p>
            </div>
          </section>

          <!-- ↓ 两版脚本并排 -->
          <div class="grid grid-2 mt-16">
            <section v-for="key in ['A', 'B']" :key="key" class="card">
              <div class="card-head">
                <div class="card-title">{{ key }} · {{ pick(result.variants[key].angle_label) }}</div>
                <div class="row">
                  <span class="badge" :class="result.winner === key ? 'badge-success' : ''">{{ result.variants[key].persuasion_score }}/100</span>
                  <button class="icon-btn" :title="t('ls.copy')" @click="copyVariant(key)"><Icon name="copy" :size="14" /></button>
                  <button class="icon-btn" :title="t('ls.download')" @click="downloadVariant(key)"><Icon name="download" :size="14" /></button>
                </div>
              </div>
              <div class="card-body">
                <p class="small muted">{{ pick(result.variants[key].summary) }}</p>
                <!-- ↓ 维度对比表 -->
                <div class="stack mt-8" style="gap:4px;">
                  <div v-for="row in dimensions(result.variants[key])" :key="row.key" class="row between">
                    <span class="faint small">{{ row.label }}</span>
                    <span class="mono small">{{ row.value }}</span>
                  </div>
                </div>
                <div class="divider"></div>
                <!-- ↓ 段落浓缩展示 -->
                <div class="stack" style="max-height:420px;overflow-y:auto;">
                  <div v-for="section in result.variants[key].sections" :key="section.key">
                    <div class="row between">
                      <span class="small strong">{{ section.order }}. {{ pick(section.title) }}</span>
                      <span class="faint small">{{ section.timing }}</span>
                    </div>
                    <p class="small muted" style="margin:4px 0 8px;">{{ pick(section.lines[0]) }}</p>
                  </div>
                </div>
              </div>
            </section>
          </div>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                products: [],
                productCode: "",
                comparing: false,
                result: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                return window.AIP.state.locale;
            },
            t() {
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted() {
            this.loadProducts();
        },
        // ↓ 方法。
        methods: {
            pick(value) {
                return pick(value, this.locale);
            },
            // ↓ 加载产品。
            async loadProducts() {
                try {
                    const data = await window.AIP.api.get("/api/domain/seller/products");
                    this.products = data.items || [];
                    if (this.products.length) this.productCode = this.products[0].code;
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 生成 A/B。
            async compare() {
                if (this.comparing || !this.productCode) return;
                this.comparing = true;
                try {
                    const data = await window.AIP.api.post("/api/domain/seller/ab/compare", {product_code: this.productCode});
                    this.result = data;
                    window.AIP.toast(window.AIP.t("ls.compared"), "success");
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.comparing = false;
                }
            },
            // ↓ 维度行：把评分结构转成表格。
            dimensions(script) {
                const score = script.score_breakdown;
                return [
                    {key: "principles", label: window.AIP.t("ls.principles"), value: score.principles},
                    {key: "specificity", label: window.AIP.t("ls.specificity"), value: score.specificity},
                    {key: "objections", label: window.AIP.t("ls.objections"), value: score.objections},
                    {key: "rhythm", label: window.AIP.t("ls.rhythm"), value: score.rhythm},
                    {key: "fit", label: window.AIP.t("ls.fit"), value: score.fit},
                ];
            },
            // ↓ 复制某个变体。
            copyVariant(key) {
                window.AIP.copy(scriptText(this.result.variants[key], this.locale, true));
            },
            // ↓ 下载某个变体（使用后端返回的 Markdown）。
            downloadVariant(key) {
                const markdown = (this.result.markdown || {})[key] || "";
                const name = "liveseller_ab_" + safeName(this.productCode) + "_" + key + ".md";
                downloadText(name, markdown);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、History：历史会话与详情
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "LiveSellerHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ls.history') }}</h1>
            <p class="page-sub">{{ t('ls.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 列表卡 -->
        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('ls.noHistory') }}</div>
              <div class="empty-text">{{ t('ls.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('ls.session') }}</th>
                    <th>{{ t('ls.product') }}</th>
                    <th>{{ t('ls.mode') }}</th>
                    <th>{{ t('ls.bestScore') }}</th>
                    <th>{{ t('ls.comments') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="small strong">#{{ item.id }} · {{ pick(item.title) }}</div>
                      <div class="faint small">{{ t('ls.lastActive') }} {{ fmtDate(item.last_active) }}</div>
                    </td>
                    <td class="small">{{ pick(item.product_name) }}</td>
                    <td><span class="badge" :class="item.mode === 'ab' ? 'badge-warning' : 'badge-accent'">{{ item.mode === 'ab' ? t('ls.abMode') : t('ls.single') }}</span></td>
                    <td class="mono">{{ item.best_score || '—' }}</td>
                    <td class="mono">{{ item.comment_count }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('ls.view') }}</button>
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
              <div class="modal-title">#{{ detail.session.id }} · {{ pick(detail.session.title) }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <!-- ↓ 会话摘要 -->
              <div class="row" style="gap:6px;flex-wrap:wrap;">
                <span class="badge badge-accent">{{ detail.session.mode === 'ab' ? t('ls.abMode') : t('ls.single') }}</span>
                <span class="badge">{{ pick(detail.session.product_name) }}</span>
                <span class="badge">{{ t('ls.comments') }} {{ detail.session.comment_count }}</span>
                <span class="badge">{{ t('ls.bestScore') }} {{ detail.session.best_score }}</span>
              </div>

              <!-- ↓ 脚本切换 -->
              <div class="row mt-16" style="gap:6px;" v-if="detail.scripts.length > 1">
                <button v-for="script in detail.scripts" :key="script.id" class="btn btn-sm" :class="activeScript === script.id ? 'btn-primary' : 'btn-ghost'" @click="activeScript = script.id">
                  {{ script.variant }} · {{ pick(script.script.angle_label) }}
                </button>
              </div>

              <!-- ↓ 当前脚本 -->
              <div v-if="currentScript" class="mt-16">
                <div class="between">
                  <span class="strong">{{ pick(currentScript.script.summary) }}</span>
                  <button class="btn btn-sm btn-ghost" @click="exportScript(currentScript)">
                    <Icon name="download" :size="14" /> {{ t('ls.exportMd') }}
                  </button>
                </div>
                <div class="stack mt-8" style="max-height:320px;overflow-y:auto;">
                  <div v-for="section in currentScript.script.sections" :key="section.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="between">
                        <span class="small strong">{{ section.order }}. {{ pick(section.title) }}</span>
                        <span class="faint small">{{ section.timing }}</span>
                      </div>
                      <p class="small mt-8" style="margin-bottom:0;" v-for="(line, index) in section.lines" :key="index">{{ pick(line) }}</p>
                      <div class="faint small mt-8">→ {{ pick(section.cue) }}</div>
                    </div>
                  </div>
                </div>
              </div>

              <!-- ↓ 评论与策略 -->
              <div class="grid grid-2 mt-16">
                <div>
                  <div class="label">{{ t('ls.commentsTitle') }}</div>
                  <div class="stack" style="max-height:240px;overflow-y:auto;">
                    <div v-if="detail.comments.length === 0" class="faint small">{{ t('ls.noCommentsText') }}</div>
                    <div v-for="comment in detail.comments" :key="comment.id" class="row between">
                      <span class="small">{{ comment.text }}</span>
                      <span class="badge" :class="badge(comment.label)">{{ sentiment(comment.label) }}</span>
                    </div>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('ls.bandit') }}</div>
                  <div class="stack" style="gap:4px;">
                    <div v-for="arm in detail.bandit.arms" :key="arm.arm" class="row between">
                      <span class="small">{{ pick(arm.label) }}</span>
                      <span class="mono small">{{ arm.count }} × · {{ Math.round(arm.mean * 100) }}%</span>
                    </div>
                  </div>
                  <div class="faint small mt-8">{{ t('ls.totalPulls') }}: {{ detail.bandit.total }}</div>
                </div>
              </div>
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
                items: [],
                loading: false,
                detail: null,
                activeScript: 0,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                return window.AIP.state.locale;
            },
            t() {
                return window.AIP.t;
            },
            // ↓ 当前选中的脚本。
            currentScript() {
                if (!this.detail) return null;
                return this.detail.scripts.find((item) => item.id === this.activeScript) || this.detail.scripts[0] || null;
            },
        },
        // ↓ 挂载。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            pick(value) {
                return pick(value, this.locale);
            },
            badge(label) {
                return sentimentBadge(label);
            },
            sentiment(label) {
                return sentimentText(label, this.locale);
            },
            fmtDate() {
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载列表。
            async load() {
                this.loading = true;
                try {
                    const data = await window.AIP.api.get("/api/domain/seller/history");
                    this.items = data.items || [];
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                } finally {
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                try {
                    const data = await window.AIP.api.get("/api/domain/seller/history/" + item.id);
                    this.detail = data;
                    this.activeScript = data.scripts.length ? data.scripts[0].id : 0;
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            close() {
                this.detail = null;
                this.activeScript = 0;
            },
            // ↓ 删除会话。
            async remove(item) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("ls.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    await window.AIP.api.del("/api/domain/seller/history/" + item.id);
                    window.AIP.toast(window.AIP.t("ls.deleted"), "success");
                    this.load();
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 导出某个脚本。
            async exportScript(script) {
                try {
                    const name = "liveseller_session_" + this.detail.session.id + "_" + script.variant + ".md";
                    await window.AIP.api.download("/api/domain/seller/history/" + this.detail.session.id + "/export?format=md&variant=" + script.variant, name);
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、Method：算法原理与指标
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "LiveSellerMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ls.method') }}</h1>
            <p class="page-sub">{{ t('ls.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div v-if="!model" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>

        <template v-else>
          <!-- ↓ 指标卡 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('ls.activeModel') }}</div>
              <div class="stat-value" style="font-size:20px;">{{ model.active_model === 'svm' ? 'Linear SVM' : 'Naive Bayes' }}</div>
              <div class="stat-foot">{{ Math.round(model.accuracy * 100) }}% {{ t('ls.accuracy') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ls.svmAccuracy') }}</div>
              <div class="stat-value">{{ Math.round(model.svm.accuracy * 100) }}%</div>
              <div class="stat-foot">C={{ model.svm.C }} · {{ model.svm.epochs }} epochs</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ls.nbAccuracy') }}</div>
              <div class="stat-value">{{ Math.round(model.nb.accuracy * 100) }}%</div>
              <div class="stat-foot">α={{ model.nb.alpha }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ls.samples') }}</div>
              <div class="stat-value">{{ model.samples.total || 0 }}</div>
              <div class="stat-foot">{{ t('ls.vocab') }} {{ model.vocab }} · {{ t('ls.seed') }} {{ model.samples.seed_comments }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 分类指标 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ls.classMetrics') }}</div><span class="badge">{{ t('ls.trainedAt') }} {{ fmtDate(model.trained_at) }}</span></div>
              <div class="card-body">
                <div class="label">Linear SVM</div>
                <div class="table-wrap">
                  <table class="table">
                    <thead><tr><th>{{ t('ls.class') }}</th><th>{{ t('ls.precision') }}</th><th>{{ t('ls.recall') }}</th><th>F1</th><th>{{ t('ls.support') }}</th></tr></thead>
                    <tbody>
                      <tr v-for="(row, label) in model.svm.report" :key="'svm-' + label">
                        <td><span class="badge" :class="badge(label)">{{ sentiment(label) }}</span></td>
                        <td class="mono">{{ row.precision }}</td>
                        <td class="mono">{{ row.recall }}</td>
                        <td class="mono">{{ row.f1 }}</td>
                        <td class="mono">{{ row.support }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div class="label mt-16">Multinomial NB</div>
                <div class="table-wrap">
                  <table class="table">
                    <thead><tr><th>{{ t('ls.class') }}</th><th>{{ t('ls.precision') }}</th><th>{{ t('ls.recall') }}</th><th>F1</th><th>{{ t('ls.support') }}</th></tr></thead>
                    <tbody>
                      <tr v-for="(row, label) in model.nb.report" :key="'nb-' + label">
                        <td><span class="badge" :class="badge(label)">{{ sentiment(label) }}</span></td>
                        <td class="mono">{{ row.precision }}</td>
                        <td class="mono">{{ row.recall }}</td>
                        <td class="mono">{{ row.f1 }}</td>
                        <td class="mono">{{ row.support }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>

            <!-- ↓ 公式 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ls.formulas') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:10px;">
                  <div v-for="item in model.formulas" :key="item.name" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="small strong">{{ item.name }}</div>
                      <pre class="mono small mt-8" style="margin:0;white-space:pre-wrap;">{{ item.formula }}</pre>
                      <div class="faint small mt-8">{{ bilingualNote(item) }}</div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 混淆矩阵 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ls.confusion') }}</div></div>
              <div class="card-body">
                <div class="table-wrap">
                  <table class="table">
                    <thead><tr><th>true \\ pred</th><th v-for="label in model.labels" :key="'h-' + label">{{ sentiment(label) }}</th></tr></thead>
                    <tbody>
                      <tr v-for="(row, index) in model.svm.confusion" :key="'c-' + index">
                        <td class="small">{{ sentiment(model.labels[index]) }}</td>
                        <td v-for="(value, col) in row" :key="'v-' + col" class="mono">{{ value }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div class="hint mt-8">{{ t('ls.confusionHint') }}</div>
              </div>
            </section>

            <!-- ↓ 聚类参考 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ls.clusterRef') }}</div><span class="badge">k={{ model.cluster_reference.k }}</span></div>
              <div class="card-body">
                <div class="faint small">{{ t('ls.inertia') }}: <span class="mono">{{ model.cluster_reference.inertia }}</span></div>
                <div class="stack mt-8" style="gap:8px;">
                  <div v-for="cluster in model.cluster_reference.clusters" :key="cluster.cluster" class="row between">
                    <div>
                      <div class="small">#{{ cluster.cluster }} · {{ sentiment(cluster.dominant) }}</div>
                      <div class="faint small">{{ cluster.top_terms.join(' · ') }}</div>
                    </div>
                    <span class="badge">{{ cluster.size }}</span>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 策略表 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ls.tactics') }}</div><span class="badge">{{ t('ls.simulations') }} {{ model.bandit.simulations }}</span></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('ls.arm') }}</th>
                      <th>{{ t('ls.tactic') }}</th>
                      <th>{{ t('ls.principle') }}</th>
                      <th>{{ t('ls.priorMean') }}</th>
                      <th>{{ t('ls.pulls') }}</th>
                      <th>{{ t('ls.estimated') }}</th>
                      <th>{{ t('ls.share') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="tactic in model.tactics" :key="tactic.arm">
                      <td class="mono">{{ tactic.arm }}</td>
                      <td class="small strong">{{ pick(tactic.label) }}</td>
                      <td class="small muted">{{ pick(tactic.principle) }}</td>
                      <td class="mono">{{ tactic.prior_mean }}</td>
                      <td class="mono">{{ payoffOf(tactic.arm).pulls }}</td>
                      <td class="mono">{{ payoffOf(tactic.arm).estimated_mean }}</td>
                      <td class="mono">{{ Math.round((payoffOf(tactic.arm).share || 0) * 100) }}%</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 流程 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ls.pipeline') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('ls.step1') }}</li>
                  <li>{{ t('ls.step2') }}</li>
                  <li>{{ t('ls.step3') }}</li>
                  <li>{{ t('ls.step4') }}</li>
                  <li>{{ t('ls.step5') }}</li>
                </ol>
              </div>
            </section>

            <!-- ↓ 限制说明 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ls.limitations') }}</div></div>
              <div class="card-body">
                <ul class="muted small" style="padding-left:18px;margin:0;">
                  <li v-for="(item, index) in (locale === 'zh' ? model.limitations_zh : model.limitations_en)" :key="index">{{ item }}</li>
                </ul>
              </div>
            </section>
          </div>

          <!-- ↓ 知识库 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ls.knowledge') }}</div><span class="badge">{{ model.documents.length }} {{ t('ls.docs') }}</span></div>
            <div class="card-body">
              <div class="stack" style="gap:8px;max-height:320px;overflow-y:auto;">
                <div v-for="doc in model.documents" :key="doc.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="small strong">{{ locale === 'zh' ? doc.title_zh : doc.title_en }}</div>
                    <div class="faint small mt-8">{{ locale === 'zh' ? doc.text_zh : doc.text_en }}</div>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {model: null};
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                return window.AIP.state.locale;
            },
            t() {
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            pick(value) {
                return pick(value, this.locale);
            },
            badge(label) {
                return sentimentBadge(label);
            },
            sentiment(label) {
                return sentimentText(label, this.locale);
            },
            fmtDate() {
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载模型卡片。
            async load() {
                try {
                    this.model = await window.AIP.api.get("/api/domain/seller/model");
                } catch (err) {
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 按手臂找收益模拟行。
            payoffOf(arm) {
                if (!this.model) return {pulls: 0, estimated_mean: 0, share: 0};
                const row = (this.model.bandit.payoff || []).find((item) => Number(item.arm) === Number(arm));
                return row || {pulls: 0, estimated_mean: 0, share: 0};
            },
            // ↓ 公式说明按语言取。
            bilingualNote(item) {
                return this.locale === "zh" ? item.note_zh : item.note_en;
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与国际化
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入 Studio。
        home: "studio",
        // ↓ 四个业务视图。
        views: [
            {
                key: "studio",
                icon: "play",
                label: {en: "Studio", zh: "直播间工作台"},
                roles: ["user", "admin"],
                component: StudioView
            },
            {
                key: "compare",
                icon: "chart",
                label: {en: "A/B compare", zh: "A/B 对比"},
                roles: ["user", "admin"],
                component: CompareView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史会话"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method", zh: "方法与原理"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：所有键都有中英文，默认英文由平台决定。
        i18n: {
            en: {
                "ls.title": "Livestream Script Studio",
                "ls.subtitle": "Enter a rural product, generate a timed live-selling script, and adapt to the comment stream with sentiment analysis and a UCB bandit.",
                "ls.offline": "Offline models",
                "ls.reset": "Reset workspace",
                "ls.export": "Export script",
                "ls.productProfile": "Product profile",
                "ls.product": "Product",
                "ls.editLang": "Editing language (both versions are generated)",
                "ls.name": "Product name",
                "ls.namePlaceholder": "e.g. Lin'an mountain pecan",
                "ls.origin": "Origin",
                "ls.harvest": "Harvest",
                "ls.taste": "Taste",
                "ls.certification": "Certification",
                "ls.price": "Price (CNY)",
                "ls.priceHint": "e.g. 39.9",
                "ls.audience": "Target audience",
                "ls.angle": "Persuasion angle",
                "ls.angleA": "Origin and trust",
                "ls.angleB": "Value and urgency",
                "ls.generate": "Generate script",
                "ls.generating": "Generating…",
                "ls.generateHint": "Template assembly + knowledge retrieval",
                "ls.emptyScriptTitle": "No script yet",
                "ls.emptyScriptText": "Choose a product, adjust the facts, then generate a six-section script with timing and host cues.",
                "ls.script": "Generated script",
                "ls.score": "Persuasion score",
                "ls.duration": "Duration",
                "ls.lines": "Lines",
                "ls.confidence": "Retrieval confidence",
                "ls.lmCheck": "Domain n-gram check",
                "ls.words": "words",
                "ls.copy": "Copy",
                "ls.speak": "Speak",
                "ls.bilingual": "Bilingual",
                "ls.hostCue": "Host cue",
                "ls.whyItWorks": "Why it works",
                "ls.scoreBreakdown": "Score breakdown",
                "ls.heuristic": "Heuristic",
                "ls.hits": "hits",
                "ls.specificity": "Specificity",
                "ls.objections": "Objection handling",
                "ls.rhythm": "Delivery rhythm",
                "ls.fit": "Angle fit",
                "ls.principles": "Principle strength",
                "ls.liveRoom": "Live room",
                "ls.tone": "Audience tone",
                "ls.toneMixed": "Mixed room",
                "ls.tonePositive": "Warm room",
                "ls.toneNegative": "Tough room",
                "ls.stream": "Stream 8 comments",
                "ls.streaming": "Streaming…",
                "ls.needScript": "Generate a script first",
                "ls.needScriptText": "Comments are attached to a session, so the studio needs a script before simulating the room.",
                "ls.totalComments": "Total comments",
                "ls.agreement": "Model agreement",
                "ls.positive": "positive",
                "ls.neutral": "neutral",
                "ls.negative": "negative",
                "ls.noCommentsText": "No comments yet. Stream a batch to see the room.",
                "ls.cluster": "cluster",
                "ls.clusters": "Comment clusters",
                "ls.commentsUnit": "comments",
                "ls.clusterHint": "K-Means is refitted on each batch; inertia measures how tight the clusters are.",
                "ls.ucb": "Next interaction tactic",
                "ls.chooseTactic": "Choose with UCB",
                "ls.choosing": "Choosing…",
                "ls.reward": "Reward",
                "ls.posRatio": "positive",
                "ls.negRatio": "negative",
                "ls.mood": "mood",
                "ls.noTactic": "No tactic chosen yet. UCB will first try every arm once, then exploit the best.",
                "ls.ucbScore": "UCB",
                "ls.totalPulls": "Total pulls",
                "ls.formula": "Formula",
                "ls.needProduct": "Enter at least one product name.",
                "ls.generated": "Script generated.",
                "ls.speechStarted": "Reading aloud in your browser.",
                "ls.speechUnsupported": "Speech synthesis is not available in this browser.",
                "ls.exportEmpty": "Generate a script before exporting.",
                "ls.streamed": "New comments classified.",
                "ls.tacticChosen": "Tactic selected and bandit updated.",
                "ls.abTitle": "A/B script comparison",
                "ls.abSub": "Same product facts, two persuasion angles. Compare structure, specificity and objection handling before the stream.",
                "ls.anglePair": "Two angles",
                "ls.compare": "Generate both",
                "ls.comparing": "Comparing…",
                "ls.abHint": "A keeps facts, price and proof identical and changes only the angle, so the comparison isolates one variable.",
                "ls.abEmpty": "No comparison yet",
                "ls.abEmptyText": "Pick a product and generate both an origin-led and a value-led script.",
                "ls.winner": "Higher heuristic score",
                "ls.abNote": "The score is an offline rubric, not a conversion estimate. Validate the winner with real orders.",
                "ls.compared": "Both scripts generated.",
                "ls.download": "Download",
                "ls.history": "Session history",
                "ls.historySub": "Every generated script, comment batch and bandit update is stored locally under your account.",
                "ls.session": "Session",
                "ls.mode": "Mode",
                "ls.single": "Single",
                "ls.abMode": "A/B",
                "ls.bestScore": "Best score",
                "ls.comments": "Comments",
                "ls.view": "View",
                "ls.noHistory": "No sessions yet",
                "ls.noHistoryText": "Generate your first script in the studio.",
                "ls.lastActive": "active",
                "ls.deleteConfirm": "Delete this session, its scripts, comments and bandit state?",
                "ls.deleted": "Session deleted.",
                "ls.exportMd": "Export Markdown",
                "ls.commentsTitle": "Comments in this session",
                "ls.bandit": "Bandit state",
                "ls.method": "Method and metrics",
                "ls.methodSub": "How the script generator, sentiment classifier, clustering and bandit actually work, with the trained numbers.",
                "ls.activeModel": "Active sentiment model",
                "ls.accuracy": "accuracy",
                "ls.svmAccuracy": "Linear SVM",
                "ls.nbAccuracy": "Naive Bayes",
                "ls.samples": "Training samples",
                "ls.vocab": "features",
                "ls.seed": "seed comments",
                "ls.classMetrics": "Per-class metrics",
                "ls.trainedAt": "trained",
                "ls.class": "Class",
                "ls.precision": "Precision",
                "ls.recall": "Recall",
                "ls.support": "Support",
                "ls.formulas": "Formulas",
                "ls.confusion": "SVM confusion matrix",
                "ls.confusionHint": "Rows are true labels, columns are predictions.",
                "ls.clusterRef": "Reference clustering",
                "ls.inertia": "Inertia",
                "ls.tactics": "UCB arms and offline payoffs",
                "ls.simulations": "simulations",
                "ls.arm": "Arm",
                "ls.tactic": "Tactic",
                "ls.principle": "Principle",
                "ls.priorMean": "Prior mean",
                "ls.pulls": "Pulls",
                "ls.estimated": "Estimated",
                "ls.share": "Share",
                "ls.pipeline": "Pipeline",
                "ls.step1": "Build a labelled comment corpus with templates and perturbations.",
                "ls.step2": "Fit TF-IDF features, train linear SVM and multinomial NB, compare on a stratified test split.",
                "ls.step3": "Assemble each script section from templates, product facts and retrieved methodology.",
                "ls.step4": "Stream simulated comments, classify sentiment and cluster the batch with K-Means.",
                "ls.step5": "Select an interaction tactic with UCB1, simulate the reward and persist the updated state.",
                "ls.limitations": "Limitations",
                "ls.knowledge": "Knowledge base",
                "ls.docs": "documents",
            },
            zh: {
                "ls.title": "农村电商直播脚本生成器",
                "ls.subtitle": "录入农产品信息，生成带时长与主播提示的结构化话术；用情感模型与 UCB 老虎机随评论流调整互动。",
                "ls.offline": "离线模型",
                "ls.reset": "重置工作区",
                "ls.export": "导出脚本",
                "ls.productProfile": "农产品档案",
                "ls.product": "产品",
                "ls.editLang": "编辑语言（生成时中英文都会使用）",
                "ls.name": "产品名称",
                "ls.namePlaceholder": "例如：临安山核桃",
                "ls.origin": "产地",
                "ls.harvest": "采收",
                "ls.taste": "口感",
                "ls.certification": "认证",
                "ls.price": "价格（元）",
                "ls.priceHint": "例如 39.9",
                "ls.audience": "目标人群",
                "ls.angle": "说服角度",
                "ls.angleA": "产地与信任",
                "ls.angleB": "性价比与紧迫",
                "ls.generate": "生成脚本",
                "ls.generating": "生成中…",
                "ls.generateHint": "模板装配 + 知识检索",
                "ls.emptyScriptTitle": "还没有脚本",
                "ls.emptyScriptText": "选择产品、调整事实，然后生成包含六个段落、时长与主播提示的话术。",
                "ls.script": "生成的脚本",
                "ls.score": "说服力评分",
                "ls.duration": "总时长",
                "ls.lines": "台词数",
                "ls.confidence": "检索置信度",
                "ls.lmCheck": "领域 n-gram 检查",
                "ls.words": "字",
                "ls.copy": "复制",
                "ls.speak": "朗读",
                "ls.bilingual": "双语对照",
                "ls.hostCue": "主播提示",
                "ls.whyItWorks": "为什么有效",
                "ls.scoreBreakdown": "评分拆解",
                "ls.heuristic": "启发式",
                "ls.hits": "次命中",
                "ls.specificity": "具体性",
                "ls.objections": "异议处理",
                "ls.rhythm": "口播节奏",
                "ls.fit": "角度契合",
                "ls.principles": "原则强度",
                "ls.liveRoom": "直播间",
                "ls.tone": "观众语气",
                "ls.toneMixed": "混合房间",
                "ls.tonePositive": "暖场房间",
                "ls.toneNegative": "翻车房间",
                "ls.stream": "送入 8 条评论",
                "ls.streaming": "送入中…",
                "ls.needScript": "请先生成脚本",
                "ls.needScriptText": "评论与策略都挂在会话上，需要先有脚本才能模拟直播间。",
                "ls.totalComments": "评论总数",
                "ls.agreement": "模型一致率",
                "ls.positive": "正面",
                "ls.neutral": "中性",
                "ls.negative": "负面",
                "ls.noCommentsText": "还没有评论，点“送入评论”看看观众反应。",
                "ls.cluster": "簇",
                "ls.clusters": "评论聚类",
                "ls.commentsUnit": "条",
                "ls.clusterHint": "K-Means 对每批评论重新拟合；惯性越小说明簇越紧凑。",
                "ls.ucb": "下一个互动策略",
                "ls.chooseTactic": "用 UCB 选择",
                "ls.choosing": "选择中…",
                "ls.reward": "收益",
                "ls.posRatio": "正面率",
                "ls.negRatio": "负面率",
                "ls.mood": "情绪修正",
                "ls.noTactic": "还没选择策略。UCB 会先把每个手臂试一次，再集中利用表现最好的。",
                "ls.ucbScore": "UCB 分数",
                "ls.totalPulls": "总拉动次数",
                "ls.formula": "公式",
                "ls.needProduct": "请至少填写一个产品名称。",
                "ls.generated": "脚本已生成。",
                "ls.speechStarted": "已在浏览器中开始朗读。",
                "ls.speechUnsupported": "当前浏览器不支持语音合成。",
                "ls.exportEmpty": "请先生成脚本再导出。",
                "ls.streamed": "新评论已完成分类。",
                "ls.tacticChosen": "策略已选择，老虎机状态已更新。",
                "ls.abTitle": "A/B 脚本对比",
                "ls.abSub": "同一套产品事实，两种说服角度；开播前先比较结构、具体性与异议处理。",
                "ls.anglePair": "两个角度",
                "ls.compare": "生成两版",
                "ls.comparing": "对比中…",
                "ls.abHint": "A/B 保持事实、价格与证明一致，只改变角度，这样比较才只隔离一个变量。",
                "ls.abEmpty": "还没有对比结果",
                "ls.abEmptyText": "选择一个产品，同时生成“产地信任版”和“性价比紧迫版”。",
                "ls.winner": "启发式评分更高",
                "ls.abNote": "评分是离线规则，不是转化率估计；最终胜者要用真实订单验证。",
                "ls.compared": "两版脚本已生成。",
                "ls.download": "下载",
                "ls.history": "历史会话",
                "ls.historySub": "每次生成的脚本、评论批次与老虎机更新都保存在本机当前账号下。",
                "ls.session": "会话",
                "ls.mode": "模式",
                "ls.single": "单脚本",
                "ls.abMode": "A/B 对比",
                "ls.bestScore": "最高评分",
                "ls.comments": "评论",
                "ls.view": "查看",
                "ls.noHistory": "还没有会话",
                "ls.noHistoryText": "先去工作台生成第一份脚本。",
                "ls.lastActive": "最近活动",
                "ls.deleteConfirm": "确定删除该会话及其脚本、评论和老虎机状态？",
                "ls.deleted": "会话已删除。",
                "ls.exportMd": "导出 Markdown",
                "ls.commentsTitle": "本会话评论",
                "ls.bandit": "老虎机状态",
                "ls.method": "方法与指标",
                "ls.methodSub": "脚本生成、情感分类、评论聚类与老虎机的真实实现，以及训练得到的数字。",
                "ls.activeModel": "线上情感模型",
                "ls.accuracy": "准确率",
                "ls.svmAccuracy": "线性 SVM",
                "ls.nbAccuracy": "朴素贝叶斯",
                "ls.samples": "训练样本",
                "ls.vocab": "个特征",
                "ls.seed": "条种子评论",
                "ls.classMetrics": "分类指标",
                "ls.trainedAt": "训练于",
                "ls.class": "类别",
                "ls.precision": "精确率",
                "ls.recall": "召回率",
                "ls.support": "样本数",
                "ls.formulas": "公式",
                "ls.confusion": "SVM 混淆矩阵",
                "ls.confusionHint": "行为真实标签，列为预测标签。",
                "ls.clusterRef": "参考聚类",
                "ls.inertia": "惯性",
                "ls.tactics": "UCB 手臂与离线收益",
                "ls.simulations": "次模拟",
                "ls.arm": "手臂",
                "ls.tactic": "策略",
                "ls.principle": "原理",
                "ls.priorMean": "先验均值",
                "ls.pulls": "被拉动",
                "ls.estimated": "估计均值",
                "ls.share": "占比",
                "ls.pipeline": "处理流程",
                "ls.step1": "用模板与扰动构造带标签的评论语料。",
                "ls.step2": "拟合 TF-IDF 特征，训练线性 SVM 与多项式 NB，在分层测试集上比较。",
                "ls.step3": "用模板、产品事实与检索到的方法论装配每个脚本段落。",
                "ls.step4": "模拟评论流，做情感分类，并用 K-Means 对本批评论聚类。",
                "ls.step5": "用 UCB1 选择互动策略，模拟收益并持久化更新后的状态。",
                "ls.limitations": "局限说明",
                "ls.knowledge": "知识库",
                "ls.docs": "篇文档",
            },
        },
    };
})();
