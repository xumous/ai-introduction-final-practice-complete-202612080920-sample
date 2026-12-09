/* ==========================================================================
   pages.js —— 课堂思政内容挖掘工具（CivicsMiner）的业务页面

   页面结构：
   1. Mining workspace：粘贴/上传历史文档，展示实体、主题、时间线、摘要与教学案例；
   2. Case library：教学案例与挖掘历史的列表、详情、复制、下载、删除；
   3. Theme knowledge：五个思政主题及其关联人物、事件、机构与讨论题。

   平台能力统一通过 window.AIP 访问：
   - AIP.api.get/post/del/upload/download
   - AIP.state（用户、语言、主题）
   - AIP.t(key)、AIP.toast、AIP.confirm、AIP.copy
   - AIP.chart(el, option)、AIP.fmtDate、AIP.accent
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    /* ------------------------------------------------------------------
       零、通用辅助函数
       ------------------------------------------------------------------ */

    // ↓ 按语言从对象中取字段：base 为空时直接取 en/zh（用于 {en, zh} 结构）。
    function pickText(object, base, locale) {
        // ↓ 目标语言后缀。
        const suffix = locale === "zh" ? "zh" : "en";
        // ↓ 备选语言后缀，主字段缺失时回退。
        const alt = suffix === "zh" ? "en" : "zh";
        // ↓ 拼接主键。
        const key = base ? base + "_" + suffix : suffix;
        // ↓ 拼接备选键。
        const altKey = base ? base + "_" + alt : alt;
        // ↓ 防御空对象。
        if (!object) return "";
        // ↓ 优先主语言，其次备选语言，最后空串。
        return object[key] || object[altKey] || "";
    }

    // ↓ 情感标签转 i18n key。
    function sentimentKey(label) {
        // ↓ 正面。
        if (label === "positive") return "cm.sentimentPositive";
        // ↓ 负面。
        if (label === "negative") return "cm.sentimentNegative";
        // ↓ 其余按中性。
        return "cm.sentimentNeutral";
    }

    // ↓ 情感标签对应的徽标样式。
    function sentimentBadge(label) {
        // ↓ 正面用成功色。
        if (label === "positive") return "badge-success";
        // ↓ 负面用危险色。
        if (label === "negative") return "badge-danger";
        // ↓ 中性用警告色。
        return "badge-warning";
    }

    // ↓ 实体类型转 i18n key。
    function entityTypeKey(type) {
        // ↓ 人物。
        if (type === "person") return "cm.people";
        // ↓ 事件。
        if (type === "event") return "cm.events";
        // ↓ 机构。
        if (type === "org") return "cm.orgs";
        // ↓ 其它。
        return "cm.other";
    }

    // ↓ 把案例叙事拼成可复制的纯文本（Markdown），与后端导出格式保持一致。
    function composeCaseText(narrative, locale) {
        // ↓ 是否中文。
        const zh = locale === "zh";
        // ↓ 取字段的小工具。
        const pick = function (object, base) {
            // ↓ 复用 pickText。
            return pickText(object, base, locale);
        };
        // ↓ 文本行。
        const lines = [];
        // ↓ 标题。
        lines.push("# " + pick(narrative, "title"));
        // ↓ 空行。
        lines.push("");
        // ↓ 副标题。
        lines.push("> " + pick(narrative, "subtitle"));
        // ↓ 空行。
        lines.push("");
        // ↓ 教学目标。
        lines.push("## " + (zh ? "教学目标" : "Learning objectives"));
        // ↓ 逐条目标。
        (narrative.objectives || []).forEach(function (item) {
            // ↓ 取语言文本。
            const text = pick(item, "");
            // ↓ 非空才写入。
            if (text) lines.push("- " + text);
        });
        // ↓ 空行。
        lines.push("");
        // ↓ 案例导读。
        lines.push("## " + (zh ? "案例导读" : "Case overview"));
        // ↓ 段落。
        lines.push(pick(narrative, "overview"));
        // ↓ 空行。
        lines.push("");
        // ↓ 关键人物。
        lines.push("## " + (zh ? "关键人物" : "Key figures"));
        // ↓ 逐个人物。
        (narrative.figures || []).forEach(function (figure) {
            // ↓ 角色。
            const role = pick(figure, "role");
            // ↓ 标题。
            lines.push("### " + figure.name + (role ? " · " + role : ""));
            // ↓ 贡献。
            lines.push(pick(figure, "contribution"));
            // ↓ 空行。
            lines.push("");
        });
        // ↓ 时间线。
        lines.push("## " + (zh ? "历史时间线" : "Timeline"));
        // ↓ 逐条。
        (narrative.milestones || []).forEach(function (item) {
            // ↓ 标题。
            const title = pick(item, "title");
            // ↓ 细节。
            const detail = pick(item, "detail");
            // ↓ 写一行。
            lines.push("- **" + item.year + "** · " + title + (detail ? "：" + detail : ""));
        });
        // ↓ 空行。
        lines.push("");
        // ↓ 主题分析。
        lines.push("## " + (zh ? "思政主题分析" : "Civic theme analysis"));
        // ↓ 逐主题。
        (narrative.themes || []).forEach(function (theme) {
            // ↓ 名称。
            const name = pick(theme, "name");
            // ↓ 分析。
            const text = pick(theme, "analysis");
            // ↓ 标题带百分比。
            lines.push("### " + name + " (" + Math.round(Number(theme.score || 0) * 100) + "%)");
            // ↓ 段落。
            lines.push(text);
            // ↓ 空行。
            lines.push("");
        });
        // ↓ 讨论题。
        lines.push("## " + (zh ? "课堂讨论题" : "Discussion questions"));
        // ↓ 逐题。
        (narrative.questions || []).forEach(function (question, index) {
            // ↓ 取语言文本。
            const text = pick(question, "");
            // ↓ 题号。
            lines.push(String(index + 1) + ". " + text);
        });
        // ↓ 空行。
        lines.push("");
        // ↓ 课后活动。
        lines.push("## " + (zh ? "课后拓展" : "Extension activities"));
        // ↓ 逐条。
        (narrative.activities || []).forEach(function (activity) {
            // ↓ 取语言文本。
            const text = pick(activity, "");
            // ↓ 非空才写。
            if (text) lines.push("- " + text);
        });
        // ↓ 空行。
        lines.push("");
        // ↓ 关键词。
        lines.push("## " + (zh ? "关键词" : "Keywords"));
        // ↓ 逗号连接。
        lines.push((narrative.keywords || []).join(zh ? "、" : ", "));
        // ↓ 空行。
        lines.push("");
        // ↓ 参考与说明。
        lines.push("## " + (zh ? "参考与说明" : "References and notes"));
        // ↓ 逐条。
        (narrative.references || []).forEach(function (reference) {
            // ↓ 取语言文本。
            const text = pick(reference, "");
            // ↓ 非空才写。
            if (text) lines.push("- " + text);
        });
        // ↓ 用换行连接。
        return lines.join("\n");
    }

    /* ------------------------------------------------------------------
       一、案例叙事展示组件（挖掘台与案例库共用）
       ------------------------------------------------------------------ */
    const NarrativeBody = {
        // ↓ 组件名。
        name: "CivicNarrativeBody",
        // ↓ 属性：叙事对象与语言。
        props: {
            narrative: {type: Object, required: true},
            locale: {type: String, default: "en"},
        },
        // ↓ 模板：只负责展示，不包含业务按钮。
        template: `
      <div class="stack">
        <!-- ↓ 教学目标 -->
        <div class="card" style="box-shadow:none;background:var(--surface-2);" v-if="narrative.objectives && narrative.objectives.length">
          <div class="card-body" style="padding:12px 14px;">
            <div class="stat-label">{{ t('cm.objectives') }}</div>
            <ul class="small" style="margin:6px 0 0;padding-left:18px;">
              <li v-for="(item, index) in narrative.objectives" :key="index" style="margin-bottom:4px;">{{ bi(item, '') }}</li>
            </ul>
          </div>
        </div>

        <!-- ↓ 案例导读 -->
        <div>
          <div class="label">{{ t('cm.overviewSection') }}</div>
          <p class="small" style="margin:0;">{{ bi(narrative, 'overview') }}</p>
        </div>

        <!-- ↓ 关键人物 -->
        <div v-if="narrative.figures && narrative.figures.length">
          <div class="label">{{ t('cm.keyFigures') }}</div>
          <div class="grid grid-2">
            <div v-for="figure in narrative.figures" :key="figure.name" class="card" style="box-shadow:none;">
              <div class="card-body" style="padding:12px 14px;">
                <div class="between">
                  <span class="strong">{{ figure.name }}</span>
                  <span class="faint small" v-if="figure.years && figure.years.length">{{ yearRange(figure.years) }}</span>
                </div>
                <div class="small muted">{{ bi(figure, 'role') }}</div>
                <p class="small" style="margin:6px 0 0;">{{ bi(figure, 'contribution') }}</p>
                <div class="hint mt-8" v-if="figure.evidence">“{{ figure.evidence }}”</div>
              </div>
            </div>
          </div>
        </div>

        <!-- ↓ 历史时间线 -->
        <div v-if="narrative.milestones && narrative.milestones.length">
          <div class="label">{{ t('cm.milestones') }}</div>
          <div class="stack" style="gap:6px;">
            <div v-for="(item, index) in narrative.milestones" :key="index" class="row" style="align-items:flex-start;">
              <span class="badge badge-accent mono">{{ item.year }}</span>
              <div>
                <div class="small">{{ bi(item, 'title') }}</div>
                <div class="faint small">{{ bi(item, 'detail') }}</div>
              </div>
            </div>
          </div>
        </div>

        <!-- ↓ 主题分析 -->
        <div v-if="narrative.themes && narrative.themes.length">
          <div class="label">{{ t('cm.themeAnalysis') }}</div>
          <div class="stack" style="gap:8px;">
            <div v-for="theme in narrative.themes" :key="theme.id" class="card" style="box-shadow:none;background:var(--surface-2);">
              <div class="card-body" style="padding:12px 14px;">
                <div class="between">
                  <span class="strong">{{ themeName(theme) }}</span>
                  <span class="badge" :style="{ background: theme.color, color: '#fff' }">{{ Math.round(Number(theme.score || 0) * 100) }}%</span>
                </div>
                <p class="small" style="margin:6px 0 0;">{{ bi(theme, 'analysis') }}</p>
                <div class="stack mt-8" v-if="theme.evidence && theme.evidence.length">
                  <div v-for="(sentence, index) in theme.evidence" :key="index" class="faint small">“{{ sentence }}”</div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- ↓ 讨论题 -->
        <div v-if="narrative.questions && narrative.questions.length">
          <div class="label">{{ t('cm.discussion') }}</div>
          <ol class="small" style="padding-left:18px;margin:0;">
            <li v-for="(question, index) in narrative.questions" :key="index" style="margin-bottom:6px;">{{ bi(question, '') }}</li>
          </ol>
        </div>

        <!-- ↓ 课后活动 -->
        <div v-if="narrative.activities && narrative.activities.length">
          <div class="label">{{ t('cm.activities') }}</div>
          <ul class="small" style="padding-left:18px;margin:0;">
            <li v-for="(activity, index) in narrative.activities" :key="index">{{ bi(activity, '') }}</li>
          </ul>
        </div>

        <!-- ↓ 关键词 -->
        <div v-if="narrative.keywords && narrative.keywords.length">
          <div class="label">{{ t('cm.keywords') }}</div>
          <div class="row" style="flex-wrap:wrap;gap:6px;">
            <span v-for="word in narrative.keywords" :key="word" class="chip">{{ word }}</span>
          </div>
        </div>
      </div>
    `,
        // ↓ 计算属性。
        computed: {
            t() {
                // ↓ 复用平台翻译函数。
                return window.AIP.t;
            },
        },
        // ↓ 方法。
        methods: {
            bi(object, base) {
                // ↓ 按属性语言取文本。
                return pickText(object, base, this.locale);
            },
            themeName(theme) {
                // ↓ 主题中英文名。
                return pickText(theme, "name", this.locale);
            },
            yearRange(years) {
                // ↓ 两个年份显示区间，一个年份只显示一个。
                return years.length > 1 ? years[0] + "–" + years[1] : String(years[0]);
            },
        },
    };

    /* ------------------------------------------------------------------
       二、挖掘工作台
       ------------------------------------------------------------------ */
    const MinerWorkspace = {
        // ↓ 组件名。
        name: "CivicsMinerWorkspace",
        // ↓ 注册子组件。
        components: {NarrativeBody: NarrativeBody},
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cm.title') }}</h1>
            <p class="page-sub">{{ t('cm.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('cm.newSession') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：文档输入 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('cm.sourceDoc') }}</div>
                <span class="badge badge-accent">{{ t('cm.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('cm.titleField') }}</label>
                    <input class="input" v-model="title" :placeholder="t('cm.titlePlaceholder')" maxlength="160">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('cm.sourceField') }}</label>
                    <input class="input" v-model="source" :placeholder="t('cm.sourcePlaceholder')" maxlength="200">
                  </div>
                </div>

                <div class="field">
                  <label class="label">{{ t('cm.samples') }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:6px;" v-if="samples.length">
                    <button v-for="sample in samples" :key="sample.key" class="chip" @click="loadSample(sample)">
                      {{ locale === 'zh' ? sample.title_zh : sample.title_en }}
                    </button>
                  </div>
                  <div class="faint small" v-else>{{ t('cm.loading') }}</div>
                </div>

                <div class="field">
                  <label class="label">{{ t('cm.text') }}</label>
                  <textarea class="textarea" v-model="text" rows="14" :placeholder="t('cm.textPlaceholder')" spellcheck="false"></textarea>
                </div>

                <div class="row between">
                  <div class="row" style="gap:8px;">
                    <input ref="fileInput" type="file" accept=".txt,.md,text/plain,text/markdown" style="display:none;" @change="onFile">
                    <button class="btn btn-ghost btn-sm" :disabled="uploading" @click="triggerUpload">
                      <span v-if="uploading" class="btn-spinner"></span>
                      <Icon v-else name="upload" :size="14" />
                      <span>{{ uploading ? t('cm.uploading') : t('cm.upload') }}</span>
                    </button>
                    <span class="faint small mono">{{ text.length }} {{ t('cm.chars') }}</span>
                  </div>
                  <button class="btn btn-primary" :disabled="!canAnalyze" @click="analyze">
                    <span v-if="analyzing" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ analyzing ? t('cm.analyzing') : t('cm.analyze') }}</span>
                  </button>
                </div>

                <div v-if="error" class="hint mt-8" style="color:var(--danger);">{{ error }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('cm.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('cm.step1') }}</li>
                  <li>{{ t('cm.step2') }}</li>
                  <li>{{ t('cm.step3') }}</li>
                  <li>{{ t('cm.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：分析结果 -->
          <div class="stack">
            <section v-if="analyzing" class="card">
              <div class="card-body">
                <div class="table-empty">{{ t('cm.analyzing') }}</div>
                <div class="bar mt-8"><div class="bar-fill" style="width:45%;background:var(--accent);"></div></div>
              </div>
            </section>

            <section v-else-if="!analysis" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="file" :size="26" /></div>
                <div class="empty-title">{{ t('cm.emptyTitle') }}</div>
                <div class="empty-text">{{ t('cm.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">Gazetteer NER</span>
                  <span class="badge">TF-IDF + rules</span>
                  <span class="badge">TextRank</span>
                  <span class="badge">ECharts</span>
                </div>
              </div>
            </section>

            <template v-else>
              <!-- ↓ 总览 -->
              <section class="card">
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('cm.overview') }}</div>
                      <div class="strong" style="font-size:18px;">{{ locale === 'zh' ? analysis.document.title_zh : analysis.document.title_en }}</div>
                      <div class="faint small">{{ analysis.document.source || t('cm.source') }}</div>
                    </div>
                    <div class="right">
                      <span class="badge" :class="badgeFor(analysis.sentiment.label)">{{ t(sentimentKey(analysis.sentiment.label)) }}</span>
                      <span class="badge badge-accent">{{ t('cm.modelAccuracy') }} {{ modelAccuracy }}%</span>
                    </div>
                  </div>
                  <div class="grid grid-4 mt-16">
                    <div class="stat-card">
                      <div class="stat-label">{{ t('cm.characters') }}</div>
                      <div class="stat-value">{{ analysis.stats.chars }}</div>
                    </div>
                    <div class="stat-card">
                      <div class="stat-label">{{ t('cm.entitiesCount') }}</div>
                      <div class="stat-value">{{ analysis.stats.entities }}</div>
                    </div>
                    <div class="stat-card">
                      <div class="stat-label">{{ t('cm.themesCount') }}</div>
                      <div class="stat-value">{{ analysis.stats.themes }}</div>
                    </div>
                    <div class="stat-card">
                      <div class="stat-label">{{ t('cm.timelineCount') }}</div>
                      <div class="stat-value">{{ analysis.stats.timeline }}</div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 实体 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cm.entities') }}</div>
                  <span class="badge">{{ t('cm.clickEntity') }}</span>
                </div>
                <div class="card-body">
                  <div v-if="!groupedEntities.length" class="muted small">{{ t('cm.noEntities') }}</div>
                  <div v-for="group in groupedEntities" :key="group.type" style="margin-bottom:10px;">
                    <div class="label">{{ group.label }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:6px;">
                      <button
                        v-for="entity in group.items"
                        :key="entity.name"
                        class="chip"
                        :style="isSelected(entity) ? { borderColor: 'var(--accent)', color: 'var(--accent)', background: 'var(--surface-2)' } : {}"
                        @click="selectEntity(entity)"
                      >
                        {{ entity.name }} <span class="faint">·{{ entity.count }}</span>
                      </button>
                    </div>
                  </div>

                  <div v-if="selectedEntity" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <div class="strong">{{ selectedEntity.name }}</div>
                        <span class="badge badge-accent">{{ t(entityTypeKey(selectedEntity.type)) }}</span>
                      </div>
                      <div class="small muted">{{ bi(selectedEntity, 'role') }}</div>
                      <p class="small" style="margin:6px 0;">{{ bi(selectedEntity, 'summary') }}</p>
                      <div class="row" style="flex-wrap:wrap;gap:4px;" v-if="selectedEntity.themes && selectedEntity.themes.length">
                        <span v-for="themeId in selectedEntity.themes" :key="themeId" class="badge" :style="{ background: themeColor(themeId), color: '#fff' }">{{ themeNameById(themeId) }}</span>
                      </div>
                      <div class="hint mt-8" v-if="selectedEntity.evidence">“{{ selectedEntity.evidence }}”</div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 主题 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cm.themesTitle') }}</div>
                  <span class="badge">{{ analysis.themes.length }}</span>
                </div>
                <div class="card-body">
                  <div v-if="!analysis.themes.length" class="muted small">{{ t('cm.noThemes') }}</div>
                  <div v-for="theme in analysis.themes" :key="theme.id" style="margin-bottom:16px;">
                    <div class="between">
                      <div class="row" style="gap:8px;">
                        <span style="display:inline-block;width:9px;height:9px;border-radius:50%;" :style="{ background: theme.color }"></span>
                        <span class="strong">{{ themeLabel(theme) }}</span>
                      </div>
                      <span class="mono small">{{ Math.round(Number(theme.score) * 100) }}%</span>
                    </div>
                    <div class="bar mt-8">
                      <div class="bar-fill" :style="{ width: Math.round(Number(theme.score) * 100) + '%', background: theme.color }"></div>
                    </div>
                    <div class="small muted mt-8">{{ bi(theme, 'tagline') }}</div>
                    <div class="row mt-8" style="flex-wrap:wrap;gap:4px;" v-if="theme.entities && theme.entities.length">
                      <span v-for="name in theme.entities" :key="name" class="badge">{{ name }}</span>
                    </div>
                    <div class="row mt-8" style="flex-wrap:wrap;gap:4px;" v-if="theme.keywords && theme.keywords.length">
                      <span v-for="word in theme.keywords" :key="word" class="chip">{{ word }}</span>
                    </div>
                    <div class="stack mt-8" v-if="theme.evidence && theme.evidence.length">
                      <div v-for="(sentence, index) in theme.evidence" :key="index" class="faint small">“{{ sentence }}”</div>
                    </div>
                    <div class="faint small mt-8" v-if="theme.model_score !== undefined">
                      {{ t('cm.rule') }} {{ Math.round(Number(theme.rule_score) * 100) }}% · {{ t('cm.model') }} {{ Math.round(Number(theme.model_score) * 100) }}%
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 时间线 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cm.timeline') }}</div>
                  <span class="badge">{{ analysis.timeline.length }}</span>
                </div>
                <div class="card-body">
                  <div v-if="!analysis.timeline.length" class="muted small">{{ t('cm.timelineEmpty') }}</div>
                  <div v-show="analysis.timeline.length" ref="timeline" class="chart lg"></div>
                  <div class="hint mt-8" v-if="analysis.timeline.length">{{ t('cm.timelineHint') }}</div>
                </div>
              </section>

              <!-- ↓ 摘要与关键词 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('cm.summary') }}</div><span class="badge">TextRank</span></div>
                <div class="card-body">
                  <div v-if="!analysis.summary.length" class="muted small">{{ t('cm.noSummary') }}</div>
                  <ol class="small" style="padding-left:18px;margin:0;" v-else>
                    <li v-for="(sentence, index) in analysis.summary" :key="index" style="margin-bottom:6px;">{{ sentence }}</li>
                  </ol>
                  <div class="label mt-16">{{ t('cm.keywords') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="item in analysis.keywords" :key="item.term" class="chip">
                      {{ item.term }} <span class="faint">{{ item.score }}</span>
                    </span>
                  </div>
                  <div class="between mt-16">
                    <span class="faint small">{{ t('cm.sentiment') }}</span>
                    <span>
                      <span class="badge" :class="badgeFor(analysis.sentiment.label)">{{ t(sentimentKey(analysis.sentiment.label)) }}</span>
                      <span class="mono faint small" style="margin-left:6px;">{{ analysis.sentiment.score }}</span>
                    </span>
                  </div>
                </div>
              </section>

              <!-- ↓ 教学案例 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cm.caseTitle') }}</div>
                  <div class="row" style="gap:6px;">
                    <button class="btn btn-sm btn-ghost" v-if="caseData" @click="copyCase">
                      <Icon name="copy" :size="14" /> {{ t('cm.copy') }}
                    </button>
                    <button class="btn btn-sm btn-ghost" v-if="caseData" @click="downloadCase">
                      <Icon name="download" :size="14" /> {{ t('cm.download') }}
                    </button>
                    <button class="btn btn-sm btn-primary" :disabled="generating || !analysisId" @click="generateCase">
                      <span v-if="generating" class="btn-spinner"></span>
                      <Icon v-else name="spark" :size="14" />
                      <span>{{ generating ? t('cm.generating') : t(caseData ? 'cm.regenerateCase' : 'cm.generateCase') }}</span>
                    </button>
                  </div>
                </div>
                <div class="card-body">
                  <div v-if="!caseData" class="muted small">{{ t('cm.caseHint') }}</div>
                  <template v-else>
                    <div class="between" style="margin-bottom:12px;">
                      <div>
                        <div class="strong" style="font-size:17px;">{{ pickText(caseData.narrative, 'title', locale) }}</div>
                        <div class="faint small">{{ pickText(caseData.narrative, 'subtitle', locale) }}</div>
                      </div>
                      <span class="badge badge-success">{{ t('cm.caseReady') }}</span>
                    </div>
                    <NarrativeBody :narrative="caseData.narrative" :locale="locale" />
                  </template>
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
                samples: [],
                title: "",
                source: "",
                text: "",
                titleEn: "",
                titleZh: "",
                sourceEn: "",
                sourceZh: "",
                analyzing: false,
                uploading: false,
                analysis: null,
                analysisId: 0,
                error: "",
                selectedEntity: null,
                caseData: null,
                generating: false,
                chart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前界面语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 平台翻译函数。
                return window.AIP.t;
            },
            canAnalyze() {
                // ↓ 至少 20 个字符且不在分析中。
                return this.text.trim().length >= 20 && !this.analyzing;
            },
            modelAccuracy() {
                // ↓ 模型 Top-1 命中率，缺失时显示 0。
                if (!this.analysis || !this.analysis.model) return 0;
                // ↓ 转百分比。
                return Math.round(Number(this.analysis.model.top1_accuracy || 0) * 100);
            },
            groupedEntities() {
                // ↓ 未分析时为空。
                if (!this.analysis) return [];
                // ↓ 类型顺序。
                const order = ["person", "event", "org", "other"];
                // ↓ 分组结果。
                const groups = [];
                // ↓ 逐个类型。
                order.forEach((type) => {
                    // ↓ 过滤该类型实体。
                    const items = (this.analysis.entities || []).filter(function (entity) {
                        return entity.type === type;
                    });
                    // ↓ 有实体才加入分组。
                    if (items.length) {
                        // ↓ 加入。
                        groups.push({type: type, label: this.t(entityTypeKey(type)), items: items});
                    }
                });
                // ↓ 返回。
                return groups;
            },
        },
        // ↓ 挂载：加载示例文档。
        mounted() {
            // ↓ 请求示例列表。
            window.AIP.api.get("/api/domain/civics/samples").then((data) => {
                // ↓ 保存。
                this.samples = data.items || [];
            }).catch((err) => {
                // ↓ 失败提示，但不阻塞手动输入。
                window.AIP.toast(err.message, "error");
            });
        },
        // ↓ 卸载：释放图表。
        beforeUnmount() {
            // ↓ 销毁 ECharts 实例。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 监听语言切换：时间线的坐标轴文案需要重新渲染。
        watch: {
            locale() {
                // ↓ 有分析结果时重绘。
                if (this.analysis) this.$nextTick(this.renderTimeline);
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用通用工具，模板中可直接调用。
            pickText: pickText,
            sentimentKey: sentimentKey,
            badgeFor: sentimentBadge,
            entityTypeKey: entityTypeKey,
            // ↓ 载入示例文档。
            loadSample(sample) {
                // ↓ 中英文标题。
                this.title = this.locale === "zh" ? sample.title_zh : sample.title_en;
                this.titleEn = sample.title_en;
                this.titleZh = sample.title_zh;
                // ↓ 来源。
                this.source = this.locale === "zh" ? sample.source_zh : sample.source_en;
                this.sourceEn = sample.source_en;
                this.sourceZh = sample.source_zh;
                // ↓ 正文。
                this.text = sample.text;
                // ↓ 清空旧结果。
                this.analysis = null;
                this.analysisId = 0;
                this.caseData = null;
                this.selectedEntity = null;
                // ↓ 销毁旧图表，避免残留实例引用已移除的 DOM。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("cm.sampleLoaded"), "info");
            },
            // ↓ 触发隐藏的文件选择框。
            triggerUpload() {
                // ↓ 点击 input。
                if (this.$refs.fileInput) this.$refs.fileInput.click();
            },
            // ↓ 读取用户选择的文本文件。
            async onFile(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 没有文件则返回。
                if (!file) return;
                // ↓ 进入上传状态。
                this.uploading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 先调用平台上传接口，拿到安全存储名。
                    const uploaded = await window.AIP.api.upload(file);
                    // ↓ 再读取文本内容（/api/files 返回纯文本）。
                    const content = await window.AIP.api.get("/api/files/" + encodeURIComponent(uploaded.stored_name));
                    // ↓ 防御非字符串响应。
                    if (typeof content !== "string") throw new Error(window.AIP.t("cm.uploadFailed"));
                    // ↓ 填充正文。
                    this.text = content.slice(0, 30000);
                    // ↓ 标题留空时用文件名（去掉扩展名）。
                    if (!this.title.trim()) {
                        // ↓ 文件名。
                        const name = file.name.replace(/\.[^.]+$/, "");
                        // ↓ 中英文都使用文件名。
                        this.title = name;
                        this.titleEn = name;
                        this.titleZh = name;
                    }
                    // ↓ 提示成功。
                    window.AIP.toast(window.AIP.t("cm.uploaded"), "success");
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束上传状态。
                    this.uploading = false;
                    // ↓ 清空 input，允许重复选择同一个文件。
                    event.target.value = "";
                }
            },
            // ↓ 执行分析。
            async analyze() {
                // ↓ 防御重复提交。
                if (this.analyzing) return;
                // ↓ 校验长度。
                if (this.text.trim().length < 20) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("cm.needText"), "error");
                    // ↓ 返回。
                    return;
                }
                // ↓ 进入加载。
                this.analyzing = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求分析接口。
                    const data = await window.AIP.api.post("/api/domain/civics/analyze", {
                        title: this.title,
                        source: this.source,
                        text: this.text,
                        title_en: this.titleEn || this.title,
                        title_zh: this.titleZh || this.title,
                        source_en: this.sourceEn || this.source,
                        source_zh: this.sourceZh || this.source,
                    });
                    // ↓ 保存分析结果。
                    this.analysis = data.analysis;
                    this.analysisId = data.analysis_id;
                    // ↓ 清空旧选择与案例。
                    this.selectedEntity = null;
                    this.caseData = null;
                    // ↓ 下一帧渲染时间线。
                    this.$nextTick(this.renderTimeline);
                    // ↓ 提示成功。
                    window.AIP.toast(window.AIP.t("cm.analyzed"), "success");
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.analyzing = false;
                }
            },
            // ↓ 新建会话：清空所有输入与结果。
            reset() {
                // ↓ 清空文本。
                this.title = "";
                this.source = "";
                this.text = "";
                this.titleEn = "";
                this.titleZh = "";
                this.sourceEn = "";
                this.sourceZh = "";
                // ↓ 清空结果。
                this.analysis = null;
                this.analysisId = 0;
                this.caseData = null;
                this.selectedEntity = null;
                this.error = "";
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 选择/取消选择实体。
            selectEntity(entity) {
                // ↓ 点击同一个实体时收起详情。
                if (this.selectedEntity && this.selectedEntity.name === entity.name) {
                    this.selectedEntity = null;
                    return;
                }
                // ↓ 选中。
                this.selectedEntity = entity;
            },
            // ↓ 判断实体是否被选中。
            isSelected(entity) {
                // ↓ 名称相同即选中。
                return !!(this.selectedEntity && this.selectedEntity.name === entity.name);
            },
            // ↓ 按语言取实体字段。
            bi(object, base) {
                // ↓ 复用 pickText。
                return pickText(object, base, this.locale);
            },
            // ↓ 主题名称。
            themeLabel(theme) {
                // ↓ 按语言取 name。
                return pickText(theme, "name", this.locale);
            },
            // ↓ 通过主题 id 取名称。
            themeNameById(themeId) {
                // ↓ 在分析结果里查找。
                const theme = (this.analysis && this.analysis.themes || []).find(function (item) {
                    return item.id === themeId;
                });
                // ↓ 找到则取名称。
                if (theme) return pickText(theme, "name", this.locale);
                // ↓ 找不到用 id。
                return themeId;
            },
            // ↓ 通过主题 id 取颜色。
            themeColor(themeId) {
                // ↓ 在分析结果里查找。
                const theme = (this.analysis && this.analysis.themes || []).find(function (item) {
                    return item.id === themeId;
                });
                // ↓ 找到返回颜色，否则用主题色。
                return theme ? theme.color : window.AIP.accent();
            },
            // ↓ 渲染 ECharts 时间线。
            renderTimeline() {
                // ↓ 没有容器或没有数据则返回。
                if (!this.$refs.timeline || !this.analysis || !this.analysis.timeline.length) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 数据项。
                const timeline = this.analysis.timeline;
                // ↓ 年份集合。
                const years = timeline.map(function (item) {
                    return Number(item.year);
                });
                // ↓ 最小年份，留一点边距。
                const minYear = Math.min.apply(null, years) - 3;
                // ↓ 最大年份。
                const maxYear = Math.max.apply(null, years) + 3;
                // ↓ 散点数据：人物放在 y=0，事件放在 y=1，并做轻微抖动避免完全重叠。
                const data = timeline.map(function (item, index) {
                    // ↓ 人物 / 事件行。
                    const row = item.type === "person" ? 0 : 1;
                    // ↓ 抖动值。
                    const jitter = ((index % 5) - 2) * 0.06;
                    // ↓ 返回。
                    return {
                        value: [Number(item.year), row + jitter],
                        name: locale === "zh" ? item.title_zh : item.title_en,
                        raw: item,
                        itemStyle: {color: item.type === "person" ? window.AIP.accent() : "#0F766E"},
                    };
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 72, right: 26, top: 24, bottom: 34},
                    tooltip: {
                        formatter: function (params) {
                            // ↓ 原始条目。
                            const raw = params.data && params.data.raw ? params.data.raw : {};
                            // ↓ 标题。
                            const title = locale === "zh" ? raw.title_zh : raw.title_en;
                            // ↓ 细节。
                            const detail = locale === "zh" ? raw.detail_zh : raw.detail_en;
                            // ↓ 返回 HTML 提示。
                            return "<b>" + raw.year + " · " + (title || "") + "</b><br>" + (detail || "");
                        },
                    },
                    xAxis: {
                        type: "value",
                        min: minYear,
                        max: maxYear,
                        axisLabel: {color: "#94a3b8", fontSize: 10},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.18)"}},
                    },
                    yAxis: {
                        type: "category",
                        data: [window.AIP.t("cm.personRow"), window.AIP.t("cm.eventRow")],
                        axisLabel: {color: "#64748b", fontSize: 11},
                        splitLine: {show: false},
                    },
                    series: [{
                        type: "scatter",
                        symbolSize: 15,
                        data: data,
                        label: {
                            show: true,
                            position: "top",
                            fontSize: 9,
                            color: "#64748b",
                            formatter: function (params) {
                                return params.name;
                            },
                        },
                        emphasis: {scale: 1.4},
                    }],
                };
                // ↓ 先销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建新图表。
                this.chart = window.AIP.chart(this.$refs.timeline, option);
            },
            // ↓ 生成教学案例。
            async generateCase() {
                // ↓ 没有分析结果则提示。
                if (!this.analysisId) {
                    window.AIP.toast(window.AIP.t("cm.needAnalysis"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.generating) return;
                // ↓ 进入生成状态。
                this.generating = true;
                try {
                    // ↓ 请求案例接口。
                    const data = await window.AIP.api.post("/api/domain/civics/cases", {analysis_id: this.analysisId});
                    // ↓ 保存案例。
                    this.caseData = data.case;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("cm.caseGenerated"), "success");
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束状态。
                    this.generating = false;
                }
            },
            // ↓ 复制案例文本。
            copyCase() {
                // ↓ 没有案例则返回。
                if (!this.caseData) return;
                // ↓ 拼接文本。
                const text = composeCaseText(this.caseData.narrative, this.locale);
                // ↓ 调用平台复制（自带成功提示）。
                window.AIP.copy(text);
            },
            // ↓ 下载案例 Markdown。
            async downloadCase() {
                // ↓ 没有案例则返回。
                if (!this.caseData) return;
                try {
                    // ↓ 调用平台下载。
                    await window.AIP.api.download(
                        "/api/domain/civics/cases/" + this.caseData.id + "/export?locale=" + this.locale + "&format=md",
                        "civics_case_" + this.caseData.id + ".md"
                    );
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("cm.exported"), "success");
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、案例库
       ------------------------------------------------------------------ */
    const CaseLibrary = {
        // ↓ 组件名。
        name: "CivicsCaseLibrary",
        // ↓ 注册叙事组件。
        components: {NarrativeBody: NarrativeBody},
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cm.library') }}</h1>
            <p class="page-sub">{{ t('cm.librarySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 统计卡片 -->
        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('cm.statsAnalyses') }}</div>
            <div class="stat-value">{{ stats.totals.analyses }}</div>
            <div class="stat-foot">{{ t('cm.statsDocs') }} {{ stats.totals.documents }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cm.statsCases') }}</div>
            <div class="stat-value">{{ stats.totals.cases }}</div>
            <div class="stat-foot">{{ t('cm.caseReady') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cm.modelAccuracy') }}</div>
            <div class="stat-value">{{ Math.round(Number(stats.model.top1_accuracy || 0) * 100) }}%</div>
            <div class="stat-foot">{{ stats.model.vocab_size }} {{ t('cm.vocab') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cm.topEntities') }}</div>
            <div class="stat-value" style="font-size:20px;">{{ stats.top_entities.length ? stats.top_entities[0].name : '—' }}</div>
            <div class="stat-foot">{{ stats.top_entities.length ? stats.top_entities[0].count + '×' : '' }}</div>
          </div>
        </div>

        <!-- ↓ 选项卡 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="row" style="gap:6px;">
              <button class="btn btn-sm" :class="tab === 'cases' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'cases'">{{ t('cm.casesTab') }}</button>
              <button class="btn btn-sm" :class="tab === 'analyses' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'analyses'">{{ t('cm.analysesTab') }}</button>
            </div>
            <span class="badge">{{ tab === 'cases' ? cases.length : analyses.length }}</span>
          </div>
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="table-empty">{{ error }}</div>

            <!-- ↓ 案例列表 -->
            <template v-else-if="tab === 'cases'">
              <div v-if="!cases.length" class="empty">
                <div class="empty-icon"><Icon name="book" /></div>
                <div class="empty-title">{{ t('cm.noCases') }}</div>
                <div class="empty-text">{{ t('cm.noCasesText') }}</div>
              </div>
              <div v-else class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('common.title') }}</th>
                      <th>{{ t('cm.themesTitle') }}</th>
                      <th>{{ t('cm.source') }}</th>
                      <th>{{ t('common.createdAt') }}</th>
                      <th class="right">{{ t('common.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in cases" :key="item.id">
                      <td><div class="strong">{{ locale === 'zh' ? item.title_zh : item.title_en }}</div></td>
                      <td>
                        <div class="row" style="flex-wrap:wrap;gap:4px;">
                          <span v-for="theme in item.themes" :key="theme.id" class="badge" :style="{ background: theme.color, color: '#fff' }">{{ locale === 'zh' ? theme.name_zh : theme.name_en }}</span>
                        </div>
                      </td>
                      <td class="faint small">{{ item.source_title }}</td>
                      <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-ghost" @click="openCase(item)">{{ t('cm.view') }}</button>
                          <button class="btn btn-sm btn-ghost" @click="copyCaseById(item.id)"><Icon name="copy" :size="13" /></button>
                          <button class="btn btn-sm btn-ghost" @click="downloadCase(item.id)"><Icon name="download" :size="13" /></button>
                          <button class="btn btn-sm btn-danger" @click="removeCase(item)">{{ t('common.delete') }}</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>

            <!-- ↓ 分析历史 -->
            <template v-else>
              <div v-if="!analyses.length" class="empty">
                <div class="empty-icon"><Icon name="clock" /></div>
                <div class="empty-title">{{ t('cm.noAnalyses') }}</div>
                <div class="empty-text">{{ t('cm.noAnalysesText') }}</div>
              </div>
              <div v-else class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('common.title') }}</th>
                      <th>{{ t('cm.themesTitle') }}</th>
                      <th>{{ t('cm.entitiesCount') }}</th>
                      <th>{{ t('cm.timelineCount') }}</th>
                      <th>{{ t('common.createdAt') }}</th>
                      <th class="right">{{ t('common.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in analyses" :key="item.id">
                      <td class="strong">{{ item.title }}</td>
                      <td>
                        <div class="row" style="flex-wrap:wrap;gap:4px;">
                          <span v-for="theme in item.themes" :key="theme.id" class="badge" :style="{ background: theme.color, color: '#fff' }">{{ locale === 'zh' ? theme.name_zh : theme.name_en }}</span>
                        </div>
                      </td>
                      <td class="mono">{{ item.entities }}</td>
                      <td class="mono">{{ item.timeline }}</td>
                      <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-ghost" @click="openAnalysis(item)">{{ t('cm.view') }}</button>
                          <button class="btn btn-sm btn-ghost" :disabled="generatingId === item.id" @click="generateFromAnalysis(item)">
                            <span v-if="generatingId === item.id" class="btn-spinner"></span>
                            <span v-else>{{ t('cm.generateFrom') }}</span>
                          </button>
                          <button class="btn btn-sm btn-danger" @click="removeAnalysis(item)">{{ t('common.delete') }}</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
          </div>
        </section>

        <!-- ↓ 案例详情弹窗 -->
        <div v-if="caseDetail" class="modal-mask" @click.self="caseDetail = null">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ pickText(caseDetail.narrative, 'title', locale) }}</div>
              <button class="icon-btn" @click="caseDetail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="between" style="margin-bottom:10px;">
                <div class="faint small">{{ caseDetail.source_title }} · {{ fmtDate(caseDetail.created_at) }}</div>
                <div class="row" style="gap:6px;">
                  <button class="btn btn-sm btn-ghost" @click="copyCaseDetail"><Icon name="copy" :size="13" /> {{ t('common.copy') }}</button>
                  <button class="btn btn-sm btn-ghost" @click="downloadCase(caseDetail.id)"><Icon name="download" :size="13" /> {{ t('common.download') }}</button>
                </div>
              </div>
              <NarrativeBody :narrative="caseDetail.narrative" :locale="locale" />
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="caseDetail = null">{{ t('common.close') }}</button>
              <button class="btn btn-primary" @click="copyCaseDetail">{{ t('cm.copy') }}</button>
            </div>
          </div>
        </div>

        <!-- ↓ 分析详情弹窗 -->
        <div v-if="analysisDetail" class="modal-mask" @click.self="analysisDetail = null">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ analysisDetail.document.title }}</div>
              <button class="icon-btn" @click="analysisDetail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('cm.summary') }}</div>
                  <ol class="small" style="padding-left:18px;margin:0;">
                    <li v-for="(sentence, index) in analysisDetail.summary" :key="index" style="margin-bottom:6px;">{{ sentence }}</li>
                  </ol>
                  <div class="label mt-16">{{ t('cm.keywords') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:4px;">
                    <span v-for="item in analysisDetail.keywords" :key="item.term" class="chip">{{ item.term }}</span>
                  </div>
                  <div class="label mt-16">{{ t('cm.sentiment') }}</div>
                  <span class="badge" :class="badgeFor(analysisDetail.sentiment.label)">{{ t(sentimentKey(analysisDetail.sentiment.label)) }}</span>
                </div>
                <div>
                  <div class="label">{{ t('cm.entities') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:4px;">
                    <span v-for="entity in analysisDetail.entities" :key="entity.name" class="chip">{{ entity.name }} ·{{ entity.count }}</span>
                  </div>
                  <div class="label mt-16">{{ t('cm.themesTitle') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="theme in analysisDetail.themes" :key="theme.id">
                      <div class="between">
                        <span class="small">{{ locale === 'zh' ? theme.name_zh : theme.name_en }}</span>
                        <span class="mono small">{{ Math.round(Number(theme.score) * 100) }}%</span>
                      </div>
                      <div class="bar"><div class="bar-fill" :style="{ width: Math.round(Number(theme.score) * 100) + '%', background: theme.color }"></div></div>
                    </div>
                  </div>
                  <div class="label mt-16">{{ t('cm.timeline') }}</div>
                  <div class="stack" style="gap:4px;max-height:180px;overflow-y:auto;">
                    <div v-for="(item, index) in analysisDetail.timeline" :key="index" class="small">
                      <span class="badge badge-accent mono">{{ item.year }}</span>
                      <span class="muted">{{ locale === 'zh' ? item.title_zh : item.title_en }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="analysisDetail = null">{{ t('common.close') }}</button>
              <button class="btn btn-primary" :disabled="generatingId === analysisDetail.analysis_id" @click="generateFromAnalysis(analysisDetail)">
                <span v-if="generatingId === analysisDetail.analysis_id" class="btn-spinner"></span>
                <span v-else>{{ t('cm.generateFrom') }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                tab: "cases",
                cases: [],
                analyses: [],
                stats: null,
                loading: false,
                error: "",
                caseDetail: null,
                analysisDetail: null,
                generatingId: 0,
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
        // ↓ 挂载：加载所有数据。
        mounted() {
            // ↓ 执行加载。
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            pickText: pickText,
            sentimentKey: sentimentKey,
            badgeFor: sentimentBadge,
            // ↓ 复用平台日期格式化。
            fmtDate() {
                // ↓ 转发参数。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 并行加载案例、历史与统计。
            async loadAll() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 并行请求三个接口。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/civics/cases"),
                        window.AIP.api.get("/api/domain/civics/analyses"),
                        window.AIP.api.get("/api/domain/civics/stats"),
                    ]);
                    // ↓ 保存案例。
                    this.cases = results[0].items || [];
                    // ↓ 保存历史。
                    this.analyses = results[1].items || [];
                    // ↓ 保存统计。
                    this.stats = results[2];
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 打开案例详情。
            async openCase(item) {
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/civics/cases/" + item.id);
                    // ↓ 保存。
                    this.caseDetail = data.case;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 打开分析详情。
            async openAnalysis(item) {
                try {
                    // ↓ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/civics/analyses/" + item.id);
                    // ↓ 保存。
                    this.analysisDetail = data.analysis;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 复制案例（通过 id 拉取详情）。
            async copyCaseById(caseId) {
                try {
                    // ↓ 先取详情。
                    const data = await window.AIP.api.get("/api/domain/civics/cases/" + caseId);
                    // ↓ 拼接文本。
                    const text = composeCaseText(data.case.narrative, this.locale);
                    // ↓ 复制。
                    window.AIP.copy(text);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 复制弹窗中的案例。
            copyCaseDetail() {
                // ↓ 没有详情则返回。
                if (!this.caseDetail) return;
                // ↓ 拼接并复制。
                window.AIP.copy(composeCaseText(this.caseDetail.narrative, this.locale));
            },
            // ↓ 下载案例。
            async downloadCase(caseId) {
                try {
                    // ↓ 调用下载接口。
                    await window.AIP.api.download(
                        "/api/domain/civics/cases/" + caseId + "/export?locale=" + this.locale + "&format=md",
                        "civics_case_" + caseId + ".md"
                    );
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("cm.exported"), "success");
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除案例。
            async removeCase(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("cm.deleteCaseConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/civics/cases/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 关闭弹窗。
                    if (this.caseDetail && this.caseDetail.id === item.id) this.caseDetail = null;
                    // ↓ 刷新。
                    this.loadAll();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除分析及其案例和文档。
            async removeAnalysis(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("cm.deleteAnalysisConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/civics/analyses/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 关闭弹窗。
                    if (this.analysisDetail && this.analysisDetail.analysis_id === item.id) this.analysisDetail = null;
                    // ↓ 刷新。
                    this.loadAll();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 从一条分析生成案例。
            async generateFromAnalysis(item) {
                // ↓ 分析 id：列表项用 id，详情对象用 analysis_id。
                const analysisId = item.analysis_id || item.id;
                // ↓ 防御。
                if (!analysisId) return;
                // ↓ 防重复。
                if (this.generatingId) return;
                // ↓ 记录正在生成的 id。
                this.generatingId = analysisId;
                try {
                    // ↓ 请求生成。
                    const data = await window.AIP.api.post("/api/domain/civics/cases", {analysis_id: analysisId});
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("cm.caseGenerated"), "success");
                    // ↓ 关闭分析弹窗。
                    this.analysisDetail = null;
                    // ↓ 切到案例页签。
                    this.tab = "cases";
                    // ↓ 刷新列表与统计。
                    await this.loadAll();
                    // ↓ 直接打开新案例。
                    this.caseDetail = data.case;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 清除状态。
                    this.generatingId = 0;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、主题知识
       ------------------------------------------------------------------ */
    const ThemeKnowledge = {
        // ↓ 组件名。
        name: "CivicsThemeKnowledge",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cm.themeKnowledge') }}</h1>
            <p class="page-sub">{{ t('cm.themeKnowledgeSub') }}</p>
          </div>
        </div>

        <div v-if="loading" class="card">
          <div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div>
        </div>
        <div v-else-if="error" class="card">
          <div class="card-body">
            <div class="empty">
              <div class="empty-icon"><Icon name="alert" /></div>
              <div class="empty-title">{{ t('cm.error') }}</div>
              <div class="empty-text">{{ error }}</div>
              <button class="btn btn-primary mt-8" @click="load">{{ t('cm.retry') }}</button>
            </div>
          </div>
        </div>

        <div class="split" v-else>
          <!-- ↓ 左栏：主题列表 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('cm.themesTitle') }}</div>
                <span class="badge">{{ themes.length }}</span>
              </div>
              <div class="card-body">
                <div class="stack" style="gap:6px;">
                  <button
                    v-for="theme in themes"
                    :key="theme.id"
                    class="nav-item"
                    :style="selected && selected.id === theme.id ? { color: 'var(--accent)', background: 'var(--surface-2)' } : { color: 'var(--muted)', background: 'transparent' }"
                    @click="selectTheme(theme)"
                  >
                    <span style="display:inline-block;width:9px;height:9px;border-radius:50%;flex:none;" :style="{ background: theme.color }"></span>
                    <span style="flex:1;text-align:left;">{{ locale === 'zh' ? theme.name_zh : theme.name_en }}</span>
                    <span class="faint small">{{ theme.entity_count }}</span>
                  </button>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('cm.themeEntitiesChart') }}</div></div>
              <div class="card-body">
                <div ref="chart" class="chart"></div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：主题详情 -->
          <div class="stack" v-if="selected">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ locale === 'zh' ? selected.name_zh : selected.name_en }}</div>
                <span class="badge" :style="{ background: selected.color, color: '#fff' }">{{ selected.entity_count }} {{ t('cm.entityCount') }}</span>
              </div>
              <div class="card-body">
                <p class="strong" style="margin:0 0 6px;">{{ locale === 'zh' ? selected.tagline_zh : selected.tagline_en }}</p>
                <p class="small muted" style="margin:0;">{{ locale === 'zh' ? selected.description_zh : selected.description_en }}</p>
                <div class="row mt-8" style="flex-wrap:wrap;gap:6px;">
                  <span v-for="word in selected.keywords" :key="word" class="chip">{{ word }}</span>
                </div>
                <div class="divider"></div>
                <div class="label">{{ t('cm.objectives') }}</div>
                <p class="small" style="margin:0;">{{ locale === 'zh' ? selected.objective_zh : selected.objective_en }}</p>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('cm.linkedEntities') }}</div>
                <span class="badge">{{ selected.linked_entities.length }}</span>
              </div>
              <div class="card-body">
                <div class="stack" style="gap:8px;">
                  <div v-for="entity in selected.linked_entities" :key="entity.name" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <div class="strong">{{ entity.name }}</div>
                        <span class="badge">{{ t(typeKey(entity.type)) }}</span>
                      </div>
                      <div class="small muted">{{ locale === 'zh' ? entity.role_zh : entity.role_en }}</div>
                      <p class="small" style="margin:6px 0 0;">{{ locale === 'zh' ? entity.summary_zh : entity.summary_en }}</p>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('cm.relatedDocs') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:6px;" v-if="selected.documents.length">
                  <div v-for="doc in selected.documents" :key="doc.key" class="row between" style="align-items:flex-start;">
                    <div>
                      <div class="small strong">{{ locale === 'zh' ? doc.title_zh : doc.title_en }}</div>
                      <div class="faint small">{{ locale === 'zh' ? doc.era_zh : doc.era_en }}</div>
                    </div>
                    <span class="badge">{{ t('cm.seed') }}</span>
                  </div>
                </div>
                <div v-else class="muted small">{{ t('cm.noData') }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('cm.discussionQuestions') }}</div></div>
              <div class="card-body">
                <ol class="small" style="padding-left:18px;margin:0;">
                  <li v-for="(item, index) in selected.discussion" :key="index" style="margin-bottom:6px;">{{ locale === 'zh' ? item.zh : item.en }}</li>
                </ol>
                <div class="divider"></div>
                <div class="label">{{ t('cm.activity') }}</div>
                <p class="small" style="margin:0;">{{ locale === 'zh' ? selected.activity_zh : selected.activity_en }}</p>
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
                themes: [],
                selected: null,
                loading: false,
                error: "",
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
        // ↓ 挂载：加载主题。
        mounted() {
            // ↓ 请求。
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 释放。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 监听语言切换：柱状图分类名称需要重绘。
        watch: {
            locale() {
                // ↓ 重新渲染。
                this.$nextTick(this.renderChart);
            },
        },
        // ↓ 方法。
        methods: {
            entityTypeKey: entityTypeKey,
            // ↓ 模板里使用的类型 key。
            typeKey(type) {
                // ↓ 复用。
                return entityTypeKey(type);
            },
            // ↓ 加载主题知识。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/civics/themes");
                    // ↓ 保存。
                    this.themes = data.themes || [];
                    // ↓ 默认选中第一个。
                    this.selected = this.themes[0] || null;
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderChart);
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 选择主题。
            selectTheme(theme) {
                // ↓ 更新选中项。
                this.selected = theme;
            },
            // ↓ 渲染“每个主题的实体数”柱状图。
            renderChart() {
                // ↓ 容器与数据检查。
                if (!this.$refs.chart || !this.themes.length) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 分类名称。
                const names = this.themes.map(function (theme) {
                    return locale === "zh" ? theme.name_zh : theme.name_en;
                });
                // ↓ 数据。
                const values = this.themes.map(function (theme) {
                    return theme.entity_count;
                });
                // ↓ 颜色。
                const colors = this.themes.map(function (theme) {
                    return theme.color;
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 92, right: 20, top: 12, bottom: 20},
                    tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                    xAxis: {
                        type: "value",
                        axisLabel: {color: "#94a3b8", fontSize: 10},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.18)"}}
                    },
                    yAxis: {
                        type: "category",
                        data: names,
                        axisLabel: {color: "#64748b", fontSize: 10},
                        splitLine: {show: false}
                    },
                    series: [{
                        type: "bar",
                        data: values.map(function (value, index) {
                            return {value: value, itemStyle: {color: colors[index]}};
                        }),
                        barWidth: 12,
                        label: {show: true, position: "right", fontSize: 10, color: "#64748b"},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.chart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册页面与文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入挖掘工作台。
        home: "miner",
        // ↓ 视图列表。
        views: [
            {
                key: "miner",
                icon: "spark",
                label: {en: "Mining workspace", zh: "思政挖掘台"},
                roles: ["user", "admin"],
                component: MinerWorkspace
            },
            {
                key: "library",
                icon: "book",
                label: {en: "Case library", zh: "案例库"},
                roles: ["user", "admin"],
                component: CaseLibrary
            },
            {
                key: "themes",
                icon: "chart",
                label: {en: "Theme knowledge", zh: "主题知识"},
                roles: ["user", "admin"],
                component: ThemeKnowledge
            },
        ],
        // ↓ 项目文案。
        i18n: {
            en: {
                "cm.title": "Civic value mining workspace",
                "cm.subtitle": "Paste or upload a computing-history document. The tool extracts people and milestones, links them to civic themes, and writes a teachable case.",
                "cm.newSession": "New session",
                "cm.sourceDoc": "Source document",
                "cm.offline": "Offline model",
                "cm.titleField": "Title",
                "cm.titlePlaceholder": "e.g. Qian Xuesen and the Two Bombs, One Satellite program",
                "cm.sourceField": "Source",
                "cm.sourcePlaceholder": "e.g. Course reader, chapter 3",
                "cm.samples": "Load a seed document",
                "cm.text": "History text",
                "cm.textPlaceholder": "Paste a Chinese history document here, at least 20 characters…",
                "cm.upload": "Upload .txt / .md",
                "cm.uploading": "Reading file…",
                "cm.chars": "characters",
                "cm.analyze": "Mine entities and themes",
                "cm.analyzing": "Mining the document…",
                "cm.needText": "Please provide at least 20 characters.",
                "cm.analyzed": "Analysis complete.",
                "cm.howItWorks": "How the miner works",
                "cm.step1": "Clean the document and split it into sentences.",
                "cm.step2": "Extract people, events and organizations with longest-match gazetteer NER.",
                "cm.step3": "Link entities and keywords to civic themes, blended with a trained TF-IDF centroid model.",
                "cm.step4": "Summarize with TextRank, build a timeline, and generate a teaching case.",
                "cm.emptyTitle": "Ready to mine a history document",
                "cm.emptyText": "Load a seed document or paste your own text, then run the miner.",
                "cm.overview": "Mining overview",
                "cm.characters": "Characters",
                "cm.entitiesCount": "Entities",
                "cm.themesCount": "Themes",
                "cm.timelineCount": "Timeline nodes",
                "cm.sentiment": "Attitude",
                "cm.sentimentPositive": "Admiring / positive",
                "cm.sentimentNegative": "Critical / negative",
                "cm.sentimentNeutral": "Neutral",
                "cm.modelAccuracy": "Model Top-1",
                "cm.entities": "Recognized entities",
                "cm.people": "People",
                "cm.events": "Events",
                "cm.orgs": "Organizations",
                "cm.other": "Other",
                "cm.noEntities": "No gazetteer entity was found in this text.",
                "cm.clickEntity": "Click a chip for details",
                "cm.years": "Years",
                "cm.evidence": "Textual evidence",
                "cm.themesTitle": "Civic themes",
                "cm.confidence": "Relevance",
                "cm.matchedEntities": "Linked figures and events",
                "cm.matchedKeywords": "Matched keywords",
                "cm.noThemes": "No civic theme reached the threshold.",
                "cm.timeline": "Timeline",
                "cm.timelineEmpty": "No dated milestone was found.",
                "cm.personRow": "People",
                "cm.eventRow": "Events",
                "cm.summary": "TextRank summary",
                "cm.keywords": "TF-IDF keywords",
                "cm.noSummary": "The document is too short for a summary.",
                "cm.caseTitle": "Teaching case",
                "cm.generateCase": "Generate case",
                "cm.regenerateCase": "Regenerate case",
                "cm.generating": "Writing the case…",
                "cm.caseHint": "Generate a ready-to-teach narrative with objectives, key figures, a timeline, theme analysis and discussion questions.",
                "cm.objectives": "Learning objectives",
                "cm.overviewSection": "Case overview",
                "cm.keyFigures": "Key figures",
                "cm.milestones": "Milestones",
                "cm.themeAnalysis": "Civic theme analysis",
                "cm.discussion": "Discussion questions",
                "cm.activities": "Extension activities",
                "cm.copy": "Copy",
                "cm.download": "Download",
                "cm.caseReady": "Case ready",
                "cm.needAnalysis": "Run the miner first.",
                "cm.library": "Case library",
                "cm.librarySub": "Every generated case is stored locally. Review, copy, download or delete it.",
                "cm.casesTab": "Teaching cases",
                "cm.analysesTab": "Mining history",
                "cm.noCases": "No cases yet",
                "cm.noCasesText": "Generate a case in the mining workspace.",
                "cm.noAnalyses": "No analyses yet",
                "cm.noAnalysesText": "Mine a document to create the first analysis.",
                "cm.view": "View",
                "cm.generateFrom": "Generate case",
                "cm.caseGenerated": "Teaching case generated.",
                "cm.deleteCaseConfirm": "Delete this teaching case?",
                "cm.deleteAnalysisConfirm": "Delete this analysis, its cases and its document?",
                "cm.statsAnalyses": "Analyses",
                "cm.statsCases": "Cases",
                "cm.statsDocs": "Documents",
                "cm.modelCard": "Model card",
                "cm.topEntities": "Frequent entities",
                "cm.recentActivity": "Recent activity",
                "cm.byTheme": "Theme coverage",
                "cm.themeKnowledge": "Civic theme knowledge",
                "cm.themeKnowledgeSub": "Five themes, the scientists and milestones that carry them, and ready-made discussion prompts.",
                "cm.linkedEntities": "Linked figures and events",
                "cm.relatedDocs": "Seed documents",
                "cm.discussionQuestions": "Discussion questions",
                "cm.activity": "Class activity",
                "cm.entityCount": "entities",
                "cm.themeEntitiesChart": "Entities per theme",
                "cm.selectTheme": "Select a theme",
                "cm.source": "Source",
                "cm.loading": "Loading…",
                "cm.error": "Something went wrong.",
                "cm.retry": "Retry",
                "cm.sampleLoaded": "Seed document loaded.",
                "cm.uploaded": "File loaded.",
                "cm.uploadFailed": "Could not read the file.",
                "cm.exported": "Download started.",
                "cm.rule": "Rule",
                "cm.model": "Model",
                "cm.vocab": "vocab",
                "cm.seed": "Seed",
                "cm.noData": "No data yet.",
                "cm.timelineHint": "Hover a point to see the milestone.",
            },
            zh: {
                "cm.title": "课堂思政内容挖掘台",
                "cm.subtitle": "粘贴或上传计算机发展史文档，自动提取人物与里程碑，关联“科技报国”等思政主题，并生成可直接授课的教学案例。",
                "cm.newSession": "新建会话",
                "cm.sourceDoc": "来源文档",
                "cm.offline": "离线模型",
                "cm.titleField": "标题",
                "cm.titlePlaceholder": "例如：钱学森与“两弹一星”事业",
                "cm.sourceField": "来源",
                "cm.sourcePlaceholder": "例如：课程读本第三章",
                "cm.samples": "载入示例文档",
                "cm.text": "历史文档正文",
                "cm.textPlaceholder": "在这里粘贴中文历史文档，至少 20 个字…",
                "cm.upload": "上传 .txt / .md",
                "cm.uploading": "正在读取文件…",
                "cm.chars": "字符",
                "cm.analyze": "挖掘实体与主题",
                "cm.analyzing": "正在挖掘文档…",
                "cm.needText": "请至少输入 20 个字。",
                "cm.analyzed": "分析完成。",
                "cm.howItWorks": "挖掘流程",
                "cm.step1": "清洗文档并切分为句子。",
                "cm.step2": "用最长匹配词表 NER 抽取人物、事件与机构。",
                "cm.step3": "把实体与关键词关联到思政主题，并与训练好的 TF-IDF 主题质心模型加权融合。",
                "cm.step4": "用 TextRank 生成摘要、构建时间线，并生成教学案例。",
                "cm.emptyTitle": "准备挖掘一篇历史文档",
                "cm.emptyText": "载入示例文档或粘贴自己的文本，然后点击“挖掘实体与主题”。",
                "cm.overview": "挖掘总览",
                "cm.characters": "字符数",
                "cm.entitiesCount": "实体数",
                "cm.themesCount": "主题数",
                "cm.timelineCount": "时间线节点",
                "cm.sentiment": "态度倾向",
                "cm.sentimentPositive": "崇敬 / 正面",
                "cm.sentimentNegative": "批判 / 负面",
                "cm.sentimentNeutral": "中性",
                "cm.modelAccuracy": "模型 Top-1",
                "cm.entities": "识别到的实体",
                "cm.people": "人物",
                "cm.events": "事件",
                "cm.orgs": "机构",
                "cm.other": "其他",
                "cm.noEntities": "文本中没有命中词表中的实体。",
                "cm.clickEntity": "点击标签查看详情",
                "cm.years": "生卒 / 起止年份",
                "cm.evidence": "原文依据",
                "cm.themesTitle": "思政主题",
                "cm.confidence": "相关度",
                "cm.matchedEntities": "关联人物与事件",
                "cm.matchedKeywords": "命中关键词",
                "cm.noThemes": "没有主题达到阈值。",
                "cm.timeline": "时间线",
                "cm.timelineEmpty": "没有找到带年份的里程碑。",
                "cm.personRow": "人物",
                "cm.eventRow": "事件",
                "cm.summary": "TextRank 摘要",
                "cm.keywords": "TF-IDF 关键词",
                "cm.noSummary": "文本太短，无法生成摘要。",
                "cm.caseTitle": "教学案例",
                "cm.generateCase": "生成教学案例",
                "cm.regenerateCase": "重新生成案例",
                "cm.generating": "正在撰写案例…",
                "cm.caseHint": "生成包含教学目标、关键人物、时间线、主题分析与讨论题的可直接授课叙事。",
                "cm.objectives": "教学目标",
                "cm.overviewSection": "案例导读",
                "cm.keyFigures": "关键人物",
                "cm.milestones": "历史里程碑",
                "cm.themeAnalysis": "思政主题分析",
                "cm.discussion": "课堂讨论题",
                "cm.activities": "课后拓展",
                "cm.copy": "复制",
                "cm.download": "下载",
                "cm.caseReady": "案例已生成",
                "cm.needAnalysis": "请先完成一次挖掘。",
                "cm.library": "案例库",
                "cm.librarySub": "所有生成的案例都保存在本机，可查看、复制、下载或删除。",
                "cm.casesTab": "教学案例",
                "cm.analysesTab": "挖掘历史",
                "cm.noCases": "还没有案例",
                "cm.noCasesText": "请到挖掘台生成第一个教学案例。",
                "cm.noAnalyses": "还没有分析记录",
                "cm.noAnalysesText": "挖掘一篇文档后，这里会出现分析历史。",
                "cm.view": "查看",
                "cm.generateFrom": "生成案例",
                "cm.caseGenerated": "教学案例已生成。",
                "cm.deleteCaseConfirm": "确定删除这个教学案例？",
                "cm.deleteAnalysisConfirm": "确定删除这条分析及其案例和文档？",
                "cm.statsAnalyses": "分析次数",
                "cm.statsCases": "案例数",
                "cm.statsDocs": "文档数",
                "cm.modelCard": "模型卡片",
                "cm.topEntities": "高频实体",
                "cm.recentActivity": "近期活动",
                "cm.byTheme": "主题覆盖",
                "cm.themeKnowledge": "思政主题知识",
                "cm.themeKnowledgeSub": "五个思政主题，以及承载它们的人物、事件与现成的讨论题。",
                "cm.linkedEntities": "关联人物与事件",
                "cm.relatedDocs": "示例文档",
                "cm.discussionQuestions": "讨论题",
                "cm.activity": "课堂活动",
                "cm.entityCount": "个实体",
                "cm.themeEntitiesChart": "各主题关联实体数",
                "cm.selectTheme": "选择一个主题",
                "cm.source": "来源",
                "cm.loading": "加载中…",
                "cm.error": "出了点问题。",
                "cm.retry": "重试",
                "cm.sampleLoaded": "示例文档已载入。",
                "cm.uploaded": "文件已载入。",
                "cm.uploadFailed": "无法读取文件。",
                "cm.exported": "已开始下载。",
                "cm.rule": "规则",
                "cm.model": "模型",
                "cm.vocab": "词表",
                "cm.seed": "示例",
                "cm.noData": "暂无数据。",
                "cm.timelineHint": "将鼠标移到圆点上查看里程碑。",
            },
        },
    };
})();
