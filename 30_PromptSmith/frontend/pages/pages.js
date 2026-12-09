/* ==========================================================================
   pages.js —— PromptSmith（提示词工程优化师）的业务页面

   四个视图：
   1. optimizer：澄清式教练。输入模糊需求 → 一次一个问题 → 最终提示词卡片
      （含可编辑、复制、质量雷达、前后对比、行内 diff、离线执行预览）；
   2. patterns：提示词模式库。搜索、分类过滤、详情弹窗、一键带入教练；
   3. history：历史会话。列表、搜索、状态筛选、详情、删除；
   4. method：方法与说明。决策树、Ridge 回归指标、模板引擎、特征权重、示例画廊与局限。

   平台能力统一通过 window.AIP 访问；组件挂载时平台已经初始化完毕。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与意外全局变量。

    /* ------------------------------------------------------------------
       一、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 目标代码到中英文名称的映射；用于历史、详情与教练右侧信息。
    const GOAL_LABELS = {
        code: {en: "Code", zh: "代码"},
        debug: {en: "Debugging", zh: "调试"},
        summarize: {en: "Summarization", zh: "摘要"},
        translate: {en: "Translation", zh: "翻译"},
        analyze: {en: "Analysis", zh: "分析"},
        roleplay: {en: "Role-play", zh: "角色扮演"},
        extract: {en: "Extraction", zh: "抽取"},
        classify: {en: "Classification", zh: "分类"},
        brainstorm: {en: "Brainstorming", zh: "头脑风暴"},
        teach: {en: "Teaching", zh: "教学"},
        transform: {en: "Transformation", zh: "数据转换"},
        evaluate: {en: "Evaluation", zh: "评估"},
        write: {en: "Writing", zh: "写作"},
        other: {en: "Other", zh: "其他"},
    };

    // ↓ 澄清阶段代码到中英文名称的映射。
    const PHASE_LABELS = {
        goal: {en: "Goal", zh: "目标"},
        audience: {en: "Audience", zh: "受众"},
        format: {en: "Format", zh: "格式"},
        constraints: {en: "Constraints", zh: "约束"},
        tone: {en: "Tone", zh: "语气"},
        examples: {en: "Examples", zh: "示例"},
        success: {en: "Success", zh: "验收"},
    };

    // ↓ 难度代码到中英文名称的映射。
    const DIFFICULTY_LABELS = {
        beginner: {en: "Beginner", zh: "初级"},
        intermediate: {en: "Intermediate", zh: "中级"},
        advanced: {en: "Advanced", zh: "高级"},
    };

    // ↓ 子分名称映射；与后端 SUBSCORE_LABELS 保持一致。
    const SUBSCORE_LABELS = {
        overall: {en: "Overall", zh: "总分"},
        clarity: {en: "Clarity", zh: "清晰度"},
        specificity: {en: "Specificity", zh: "具体性"},
        constraints: {en: "Constraints", zh: "约束"},
        context: {en: "Context", zh: "上下文"},
    };

    // ↓ 按分数返回徽标样式，让颜色与等级一致。
    function scoreBadge(score) {
        // ↓ 80 分以上用成功色。
        if (score >= 80) return "badge-success";
        // ↓ 60 分以上用主题色。
        if (score >= 60) return "badge-accent";
        // ↓ 40 分以上用警告色。
        if (score >= 40) return "badge-warning";
        // ↓ 其余用危险色。
        return "badge-danger";
    }

    // ↓ 根据目标代码返回当前语言名称。
    function goalText(goal, locale) {
        // ↓ 找不到时回退到代码本身。
        const item = GOAL_LABELS[goal] || {en: goal, zh: goal};
        // ↓ 取当前语言，再回退英文。
        return item[locale] || item.en;
    }

    // ↓ 根据阶段代码返回当前语言名称。
    function phaseText(phase, locale) {
        // ↓ 找不到时回退。
        const item = PHASE_LABELS[phase] || {en: phase, zh: phase};
        // ↓ 取语言。
        return item[locale] || item.en;
    }

    // ↓ 根据难度返回当前语言名称。
    function difficultyText(level, locale) {
        // ↓ 默认初级。
        const item = DIFFICULTY_LABELS[level] || DIFFICULTY_LABELS.beginner;
        // ↓ 取语言。
        return item[locale] || item.en;
    }

    // ↓ 取双语字段的当前语言值，带英文回退；用于模式标题、选项标签等。
    function pickText(record, locale) {
        // ↓ 空值兜底。
        if (!record) return "";
        // ↓ 优先当前语言。
        return record[locale] || record.en || record.zh || "";
    }

    /* ------------------------------------------------------------------
       二、教练视图：模糊需求 → 澄清 → 最终提示词
       ------------------------------------------------------------------ */

    const CoachView = {
        // ↓ 组件名，便于 Vue 调试工具识别。
        name: "PromptSmithCoach",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ps.title') }}</h1>
            <p class="page-sub">{{ t('ps.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button v-if="phase !== 'intake'" class="btn btn-ghost" @click="reset">
              <Icon name="refresh" :size="15" /> {{ t('ps.startOver') }}
            </button>
          </div>
        </div>

        <!-- ============ 阶段 1：输入模糊需求 ============ -->
        <div v-if="phase === 'intake'" class="split">
          <!-- ↓ 左栏：输入卡 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ps.intakeTitle') }}</div>
              <span class="badge badge-accent">{{ t('ps.offlineBadge') }}</span>
            </div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('ps.intakeSub') }}</p>
              <div class="field">
                <label class="label">{{ t('ps.promptLabel') }}</label>
                <textarea
                  class="textarea"
                  v-model="prompt"
                  rows="5"
                  :placeholder="t('ps.promptPlaceholder')"
                ></textarea>
              </div>
              <div v-if="selectedPattern" class="row mt-8" style="gap:8px;flex-wrap:wrap;">
                <span class="badge badge-accent">{{ t('ps.selectedPattern') }}: {{ pickText(selectedPattern.title, locale) }}</span>
                <button class="btn btn-sm btn-ghost" @click="selectedPattern = null">
                  <Icon name="x" :size="13" /> {{ t('ps.clearPattern') }}
                </button>
              </div>
              <div class="row between mt-16" style="gap:12px;flex-wrap:wrap;">
                <span class="hint">{{ t('ps.exampleHint') }}</span>
                <div class="row">
                  <button class="btn btn-ghost" :disabled="scoring || !prompt.trim()" @click="previewQuality">
                    <span v-if="scoring" class="btn-spinner"></span>
                    <Icon v-else name="chart" :size="15" />
                    <span>{{ t('ps.scoreIt') }}</span>
                  </button>
                  <button class="btn btn-primary" :disabled="loading || !prompt.trim()" @click="startCoaching">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ t('ps.startCoaching') }}</span>
                  </button>
                </div>
              </div>

              <!-- ↓ 快速评分结果 -->
              <div v-if="previewScore" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:14px;">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('ps.quickScore') }}</div>
                      <div class="row" style="gap:8px;margin-top:2px;">
                        <span class="stat-value" style="font-size:26px;">{{ previewScore.overall }}</span>
                        <span class="badge" :class="scoreBadge(previewScore.overall)">{{ previewScore.grade_label[locale] || previewScore.grade_label.en }}</span>
                      </div>
                    </div>
                    <span class="hint" style="max-width:200px;text-align:right;">{{ t('ps.quickScoreHint') }}</span>
                  </div>
                  <div class="stack mt-8" style="gap:7px;">
                    <div v-for="name in subscoreNames" :key="name">
                      <div class="between small">
                        <span class="muted">{{ previewScore.subscore_labels[name][locale] || previewScore.subscore_labels[name].en }}</span>
                        <span class="mono">{{ previewScore.subscores[name] }}</span>
                      </div>
                      <div class="bar"><div class="bar-fill" :style="{ width: previewScore.subscores[name] + '%', background: barColor(name) }"></div></div>
                    </div>
                  </div>
                  <div v-if="previewScore.suggestions.length" class="mt-8">
                    <div class="label">{{ t('ps.suggestions') }}</div>
                    <ul class="muted small" style="padding-left:18px;margin:4px 0 0;">
                      <li v-for="(item, i) in previewScore.suggestions" :key="i">{{ item.text[locale] || item.text.en }}</li>
                    </ul>
                  </div>
                </div>
              </div>

              <!-- ↓ 示例快捷入口 -->
              <div class="mt-16">
                <div class="label">{{ t('ps.examplesTitle') }}</div>
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <button v-for="ex in examples" :key="ex.id" class="chip" @click="useExample(ex)">
                    {{ pickText(ex.title, locale) }}
                  </button>
                  <span v-if="!examples.length" class="faint small">{{ t('common.loading') }}</span>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 右栏：说明卡 -->
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ps.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.7;">
                  <li>{{ t('ps.step1') }}</li>
                  <li>{{ t('ps.step2') }}</li>
                  <li>{{ t('ps.step3') }}</li>
                  <li>{{ t('ps.step4') }}</li>
                </ol>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ps.whatYouGet') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:10px;">
                  <div class="row"><span class="badge badge-accent">1</span><span class="small">{{ t('ps.gain1') }}</span></div>
                  <div class="row"><span class="badge badge-accent">2</span><span class="small">{{ t('ps.gain2') }}</span></div>
                  <div class="row"><span class="badge badge-accent">3</span><span class="small">{{ t('ps.gain3') }}</span></div>
                </div>
              </div>
            </section>
          </div>
        </div>

        <!-- ============ 阶段 2：逐问澄清 ============ -->
        <div v-else-if="phase === 'clarify'" class="split">
          <!-- ↓ 左栏：对话与当前问题 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ps.clarifyTitle') }}</div>
              <span class="badge badge-accent">{{ t('ps.questionOf', { step: progress.step, estimate: progress.estimate }) }}</span>
            </div>
            <div class="card-body">
              <div class="bar" style="margin-bottom:10px;">
                <div class="bar-fill" :style="{ width: progress.percent + '%' }"></div>
              </div>
              <!-- ↓ 聊天记录 -->
              <div class="chat" ref="chatBox" style="max-height:280px;">
                <div
                  v-for="(msg, i) in transcript"
                  :key="i"
                  class="bubble"
                  :class="msg.role === 'user' ? 'user' : 'bot'"
                >
                  {{ msg.text }}
                  <div class="bubble-meta">{{ msg.role === 'user' ? t('ps.youLabel') : t('ps.coachLabel') }}</div>
                </div>
              </div>

              <!-- ↓ 当前问题卡 -->
              <div v-if="question" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:14px;">
                  <div class="row between">
                    <span class="badge">{{ phaseText(question.phase) }}</span>
                    <span class="faint small mono">{{ question.key }}</span>
                  </div>
                  <div class="strong mt-8" style="font-size:15px;">{{ pickText(question.question, locale) }}</div>
                  <p class="hint" style="margin:4px 0 10px;">{{ pickText(question.help, locale) }}</p>
                  <div class="stack" style="gap:6px;">
                    <button
                      v-for="opt in question.options"
                      :key="opt.id"
                      class="btn btn-ghost"
                      style="justify-content:flex-start;text-align:left;width:100%;"
                      :disabled="answering"
                      @click="answerOption(opt.id)"
                    >
                      <Icon name="dot" :size="14" />
                      <span>{{ pickText(opt.label, locale) }}</span>
                    </button>
                  </div>
                  <div class="row mt-8" style="gap:8px;flex-wrap:wrap;">
                    <input
                      class="input"
                      v-model="customText"
                      :placeholder="t('ps.customPlaceholder')"
                      style="flex:1;min-width:160px;"
                      @keydown.enter="sendCustom"
                    />
                    <button class="btn btn-primary" :disabled="answering || !customText.trim()" @click="sendCustom">
                      <Icon name="send" :size="15" />
                    </button>
                    <button class="btn btn-ghost" :disabled="answering" @click="answerOption('skip')">
                      {{ t('ps.skip') }}
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('ps.answersLocal') }}</div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 右栏：实时信息 -->
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ps.liveQuality') }}</div></div>
              <div class="card-body">
                <p class="hint" style="margin-top:0;">{{ t('ps.originalScore') }}</p>
                <div v-if="previewScore">
                  <div class="row" style="gap:8px;align-items:baseline;">
                    <span class="stat-value" style="font-size:28px;">{{ previewScore.overall }}</span>
                    <span class="badge" :class="scoreBadge(previewScore.overall)">{{ previewScore.grade_label[locale] || previewScore.grade_label.en }}</span>
                  </div>
                  <div class="stack mt-8" style="gap:6px;">
                    <div v-for="name in subscoreNames" :key="name">
                      <div class="between small">
                        <span class="muted">{{ previewScore.subscore_labels[name][locale] || previewScore.subscore_labels[name].en }}</span>
                        <span class="mono">{{ previewScore.subscores[name] }}</span>
                      </div>
                      <div class="bar"><div class="bar-fill" :style="{ width: previewScore.subscores[name] + '%', background: barColor(name) }"></div></div>
                    </div>
                  </div>
                </div>
                <p class="hint mt-8" style="margin-bottom:0;">{{ t('ps.liveQualityHint') }}</p>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ps.suggestedPattern') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('ps.detectedGoal') }}</span><span class="badge badge-accent">{{ goalText(startGoal) }}</span></div>
                <div v-if="startPattern" class="mt-8">
                  <div class="strong small">{{ pickText(startPattern.title, locale) }}</div>
                  <p class="muted small" style="margin:4px 0 0;">{{ pickText(startPattern.summary, locale) }}</p>
                </div>
              </div>
            </section>
          </div>
        </div>

        <!-- ============ 阶段 3：最终结果 ============ -->
        <div v-else class="stack">
          <!-- ↓ 成绩总览 -->
          <section class="card">
            <div class="card-body">
              <div class="between" style="gap:16px;flex-wrap:wrap;">
                <div>
                  <div class="stat-label">{{ t('ps.resultTitle') }}</div>
                  <div class="row" style="gap:12px;align-items:baseline;margin-top:2px;">
                    <span class="stat-value" style="font-size:30px;color:var(--faint);">{{ result.score_before.overall }}</span>
                    <span class="muted">→</span>
                    <span class="stat-value" style="font-size:30px;color:var(--accent);">{{ result.score_after.overall }}</span>
                    <span class="badge badge-success">+{{ gainValue }}</span>
                    <span class="badge" :class="scoreBadge(result.score_after.overall)">{{ result.score_after.grade_label[locale] || result.score_after.grade_label.en }}</span>
                  </div>
                  <div class="small muted mt-8">
                    <span class="badge badge-accent">{{ pickText(result.pattern.title, locale) }}</span>
                    <span style="margin-left:8px;">{{ goalText(result.goal) }}</span>
                  </div>
                </div>
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <button class="btn btn-ghost" @click="copyFinal"><Icon name="copy" :size="15" /> {{ t('ps.copy') }}</button>
                  <button class="btn btn-ghost" @click="startEdit"><Icon name="edit" :size="15" /> {{ t('ps.edit') }}</button>
                  <button class="btn btn-primary" :disabled="executing" @click="runPrompt">
                    <span v-if="executing" class="btn-spinner"></span>
                    <Icon v-else name="play" :size="15" />
                    <span>{{ t('ps.execute') }}</span>
                  </button>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 雷达与子分 -->
          <div class="grid grid-2">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ps.radarTitle') }}</div>
                <span class="badge">{{ t('ps.before') }} / {{ t('ps.after') }}</span>
              </div>
              <div class="card-body"><div ref="radar" class="chart"></div></div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ps.subscoresTitle') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:10px;">
                  <div v-for="name in subscoreNames" :key="name">
                    <div class="between small">
                      <span class="strong">{{ result.score_after.subscore_labels[name][locale] || result.score_after.subscore_labels[name].en }}</span>
                      <span class="mono">
                        {{ result.score_after.subscores[name] }}
                        <span class="faint">({{ deltaText(name) }})</span>
                      </span>
                    </div>
                    <div class="bar"><div class="bar-fill" :style="{ width: result.score_after.subscores[name] + '%', background: barColor(name) }"></div></div>
                    <div class="faint small">{{ t('ps.before') }} {{ result.score_before.subscores[name] }}</div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 最终提示词 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ps.finalPromptTitle') }}</div>
              <div class="row">
                <span class="badge badge-accent">{{ pickText(result.pattern.title, locale) }}</span>
                <button class="btn btn-sm btn-ghost" @click="copyFinal"><Icon name="copy" :size="14" /> {{ t('ps.copy') }}</button>
                <button class="btn btn-sm btn-ghost" @click="startEdit"><Icon name="edit" :size="14" /> {{ t('ps.edit') }}</button>
              </div>
            </div>
            <div class="card-body">
              <pre v-if="!editing" class="code" style="white-space:pre-wrap;">{{ finalPrompt }}</pre>
              <div v-else>
                <textarea class="textarea mono" v-model="editedPrompt" rows="16" spellcheck="false"></textarea>
                <div class="row between mt-8">
                  <span class="hint">{{ t('ps.editHint') }}</span>
                  <div class="row">
                    <button class="btn btn-ghost" @click="cancelEdit">{{ t('ps.cancel') }}</button>
                    <button class="btn btn-primary" :disabled="savingEdit || !editedPrompt.trim()" @click="saveEdit">
                      <span v-if="savingEdit" class="btn-spinner"></span>
                      <span>{{ t('ps.save') }}</span>
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 组装解释 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ps.why') }}</div>
              <span class="badge">{{ result.explanation.answered }} {{ t('ps.questions') }}</span>
            </div>
            <div class="card-body">
              <ul class="muted small" style="padding-left:18px;margin:0;line-height:1.7;">
                <li v-for="(line, i) in result.explanation.why" :key="i">{{ pickText(line, locale) }}</li>
              </ul>
            </div>
          </section>

          <!-- ↓ 前后对比 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('ps.comparisonTitle') }}</div></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('ps.aspect') }}</th>
                      <th>{{ t('ps.beforeCol') }}</th>
                      <th>{{ t('ps.afterCol') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, i) in result.comparison" :key="i">
                      <td><span class="badge">{{ pickText(row.aspect, locale) }}</span></td>
                      <td class="small muted">{{ pickText(row.before, locale) }}</td>
                      <td class="small">{{ pickText(row.after, locale) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 行内 diff -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ps.diffTitle') }}</div>
              <div class="row">
                <span class="badge badge-danger">{{ t('ps.diffRemove') }}</span>
                <span class="badge badge-success">{{ t('ps.diffAdd') }}</span>
              </div>
            </div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('ps.diffLegend') }}</p>
              <pre class="code" style="white-space:pre-wrap;max-height:280px;"><span v-for="(part, i) in result.diff" :key="i" :style="diffStyle(part.op)">{{ part.text }}</span></pre>
            </div>
          </section>

          <!-- ↓ 离线执行预览 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ps.executeTitle') }}</div>
              <span class="badge badge-warning">{{ t('ps.notCloud') }}</span>
            </div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('ps.executeHint') }}</p>
              <div class="row between" style="flex-wrap:wrap;gap:10px;">
                <span class="small muted">{{ t('ps.modelMeta') }}: {{ execution ? execution.model.documents : '—' }} docs · n={{ execution ? execution.model.ngram_order : '3' }}</span>
                <button class="btn btn-primary" :disabled="executing" @click="runPrompt">
                  <span v-if="executing" class="btn-spinner"></span>
                  <Icon v-else name="play" :size="15" />
                  <span>{{ executing ? t('ps.executing') : t('ps.executeBtn') }}</span>
                </button>
              </div>

              <div v-if="!execution" class="empty" style="padding:26px 16px;">
                <div class="empty-icon"><Icon name="play" :size="22" /></div>
                <div class="empty-title">{{ t('ps.noExecution') }}</div>
              </div>
              <div v-else class="stack mt-16">
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="label">{{ t('ps.notCloud') }}</div>
                    <p class="small" style="margin:4px 0 0;">{{ execution.note[locale] || execution.note.en }}</p>
                  </div>
                </div>

                <div v-if="execution.grounded.length">
                  <div class="label">{{ t('ps.grounded') }}</div>
                  <ul class="muted small" style="padding-left:18px;margin:4px 0 0;">
                    <li v-for="(line, i) in execution.grounded" :key="i">{{ line }}</li>
                  </ul>
                </div>

                <div>
                  <div class="label">{{ t('ps.generation') }}</div>
                  <pre class="code" style="white-space:pre-wrap;max-height:180px;">{{ execution.generated }}</pre>
                </div>

                <div v-if="execution.evidence.length">
                  <div class="label">{{ t('ps.evidence') }}</div>
                  <div class="stack" style="gap:6px;">
                    <div v-for="(ev, i) in execution.evidence" :key="i" class="row" style="align-items:flex-start;">
                      <span class="badge">{{ ev.score }}</span>
                      <span class="small muted">{{ ev.text }}</span>
                    </div>
                  </div>
                </div>

                <div class="kv"><span class="faint">{{ t('ps.latency') }}</span><span class="mono">{{ execution.latency_ms }} ms</span></div>
                <div class="kv"><span class="faint">{{ t('ps.vocab') }}</span><span class="mono">{{ execution.model.vocabulary }}</span></div>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,                 // 平台门面，模板里用于判断用户等
                phase: "intake",                 // intake / clarify / result
                prompt: "",                      // 模糊需求
                examples: [],                    // 八组示例
                previewScore: null,              // 快速评分或初始评分
                scoring: false,                  // 快速评分请求中
                loading: false,                  // 开始会话请求中
                sessionId: 0,                    // 当前会话 id
                question: null,                  // 当前澄清问题
                transcript: [],                  // 聊天记录
                progress: {step: 1, estimate: 7, percent: 0, answered: 0},
                answering: false,                // 答案提交中
                customText: "",                  // 自定义回答
                selectedPattern: null,           // 从模式库带入的模式
                startGoal: "other",              // 初始识别的目标
                startPattern: null,              // 初始建议的模式
                result: null,                    // 最终结果
                finalPrompt: "",                 // 可编辑的最终提示词
                editing: false,                  // 是否处于编辑态
                editedPrompt: "",                // 编辑中的文本
                savingEdit: false,               // 保存编辑中
                executing: false,                // 执行请求中
                execution: null,                 // 执行结果
                subscoreNames: ["clarity", "specificity", "constraints", "context"], // 雷达与条形图的维度
                chart: null,                     // ECharts 实例
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前界面语言。
            locale() {
                // ↓ 从平台状态读取；切换语言会触发响应式更新。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↓ 直接复用平台翻译。
                return window.AIP.t;
            },
            // ↓ 分数提升值，保留一位小数。
            gainValue() {
                // ↓ 没有结果时返回 0。
                if (!this.result) return 0;
                // ↓ 差值四舍五入。
                return Math.round((this.result.score_after.overall - this.result.score_before.overall) * 10) / 10;
            },
        },
        // ↓ 监听语言变化：示例与雷达图需要重新渲染。
        watch: {
            // ↓ 语言变化时执行。
            locale() {
                // ↓ 重新拉取本地化示例。
                this.loadExamples();
                // ↓ 如果已经在结果页，重画雷达图的维度名称。
                if (this.phase === "result") this.$nextTick(this.renderRadar);
            },
        },
        // ↓ 挂载：加载示例并读取模式库带入的选择。
        mounted() {
            // ↓ 加载示例。
            this.loadExamples();
            // ↓ 读取模式库写入的临时选择。
            const raw = localStorage.getItem("ps_pattern");
            // ↓ 有值则解析。
            if (raw) {
                // ↓ 解析可能失败（用户手动改坏存储）。
                try {
                    // ↓ 解析为对象。
                    const parsed = JSON.parse(raw);
                    // ↓ 必须带 id 才接受。
                    if (parsed && parsed.id) this.selectedPattern = parsed;
                } catch (err) {
                    // ↓ 解析失败时忽略，视为没有选择。
                    this.selectedPattern = null;
                }
                // ↓ 读取后立即清除，避免下次进入时重复带入。
                localStorage.removeItem("ps_pattern");
            }
        },
        // ↓ 卸载：释放图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 有实例则销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用通用函数，供模板调用。
            scoreBadge: scoreBadge,
            // ↓ 目标名称。
            goalText(goal) {
                // ↓ 使用当前语言。
                return goalText(goal, this.locale);
            },
            // ↓ 阶段名称。
            phaseText(phase) {
                // ↓ 使用当前语言。
                return phaseText(phase, this.locale);
            },
            // ↓ 双字段取值。
            pickText(record, _locale) {
                // ↓ 忽略模板传入的 locale，统一用当前语言，避免模板写错。
                return pickText(record, this.locale);
            },
            // ↓ 子分条形图颜色：不同维度用不同色相，便于一眼区分。
            barColor(name) {
                // ↓ 颜色映射。
                const map = {clarity: "#4F46E5", specificity: "#0F766E", constraints: "#B45309", context: "#6D28D9"};
                // ↓ 未命中时使用主题色。
                return map[name] || window.AIP.accent();
            },
            // ↓ 加载示例。
            async loadExamples() {
                // ↓ 失败不影响主流程，示例只是快捷入口。
                try {
                    // ↓ 请求本地化示例。
                    const data = await window.AIP.api.get("/api/domain/coach/examples?locale=" + encodeURIComponent(this.locale));
                    // ↓ 保存。
                    this.examples = data.items || [];
                } catch (err) {
                    // ↓ 静默失败：没有示例仍可手动输入。
                    this.examples = [];
                }
            },
            // ↓ 点击示例：填入输入框。
            useExample(ex) {
                // ↓ 使用当前语言的模糊版。
                this.prompt = ex.vague || "";
                // ↓ 滚动到输入区不需要额外处理，输入框就在上方。
                window.AIP.toast(window.AIP.t("ps.exampleLoaded"), "info");
            },
            // ↓ 快速评分：只调用评分接口，不创建会话。
            async previewQuality() {
                // ↓ 空文本直接返回。
                if (!this.prompt.trim() || this.scoring) return;
                // ↓ 开始加载。
                this.scoring = true;
                // ↓ 请求。
                try {
                    // ↓ 调用评分接口。
                    const data = await window.AIP.api.post("/api/domain/coach/score", {prompt: this.prompt});
                    // ↓ 保存评分。
                    this.previewScore = data.score;
                    // ↓ 提示成功。
                    window.AIP.toast(window.AIP.t("ps.scoredToast"), "success");
                } catch (err) {
                    // ↓ 显示后端错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.scoring = false;
                }
            },
            // ↓ 开始教练会话。
            async startCoaching() {
                // ↓ 空输入提示。
                if (!this.prompt.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ps.needPrompt"), "error");
                    // ↓ 终止。
                    return;
                }
                // ↓ 防重复提交。
                if (this.loading) return;
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 请求。
                try {
                    // ↓ 调用开始接口；如果从模式库带入则传 pattern_id。
                    const data = await window.AIP.api.post("/api/domain/coach/start", {
                        prompt: this.prompt,
                        pattern_id: this.selectedPattern ? this.selectedPattern.id : "",
                        locale: this.locale,
                    });
                    // ↓ 保存会话 id。
                    this.sessionId = data.session_id;
                    // ↓ 保存初始评分。
                    this.previewScore = data.score;
                    // ↓ 保存第一个问题。
                    this.question = data.question;
                    // ↓ 保存进度。
                    this.progress = data.progress;
                    // ↓ 记录识别结果。
                    this.startGoal = data.detected_goal || "other";
                    // ↓ 记录建议模式。
                    this.startPattern = data.pattern || null;
                    // ↓ 进入澄清阶段。
                    this.phase = "clarify";
                    // ↓ 清空旧结果与执行。
                    this.result = null;
                    this.execution = null;
                    this.finalPrompt = "";
                    this.editing = false;
                    // ↓ 初始化聊天记录：用户需求 + 教练第一问。
                    this.transcript = [
                        {role: "user", text: this.prompt},
                        {role: "coach", text: this.questionText(data.question)},
                    ];
                    // ↓ 滚动到底部。
                    this.scrollChat();
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message || window.AIP.t("ps.startFailed"), "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 取问题的当前语言文本。
            questionText(question) {
                // ↓ 没有问题对象则返回空串。
                if (!question) return "";
                // ↓ 取问题文本。
                return pickText(question.question, this.locale);
            },
            // ↓ 点击选项。
            answerOption(optionId) {
                // ↓ 走统一回答方法，不带自定义文本。
                this.submitAnswer(optionId, "");
            },
            // ↓ 发送自定义回答。
            sendCustom() {
                // ↓ 文本去空格。
                const text = this.customText.trim();
                // ↓ 空文本不发送。
                if (!text) return;
                // ↓ 提交。
                this.submitAnswer("custom", text);
            },
            // ↓ 提交答案。
            async submitAnswer(optionId, text) {
                // ↓ 没有当前问题或正在提交时忽略。
                if (!this.question || this.answering) return;
                // ↓ 计算用户气泡文案。
                let label = "";
                // ↓ 自定义回答直接显示文本。
                if (optionId === "custom") {
                    // ↓ 使用文本。
                    label = text;
                } else if (optionId === "skip") {
                    // ↓ 跳过显示本地化提示。
                    label = window.AIP.t("ps.skipped");
                } else {
                    // ↓ 普通选项查找标签。
                    const option = (this.question.options || []).find(function (item) {
                        return item.id === optionId;
                    });
                    // ↓ 找到则取当前语言。
                    label = option ? pickText(option.label, this.locale) : optionId;
                }
                // ↓ 立即把用户回答加入聊天，获得即时反馈。
                this.transcript.push({role: "user", text: label});
                // ↓ 滚动到底部。
                this.scrollChat();
                // ↓ 标记提交中。
                this.answering = true;
                // ↓ 请求。
                try {
                    // ↓ 调用回答接口。
                    const data = await window.AIP.api.post("/api/domain/coach/answer", {
                        session_id: this.sessionId,
                        question_id: this.question.key,
                        option_id: optionId,
                        text: text,
                        locale: this.locale,
                    });
                    // ↓ 更新进度。
                    this.progress = data.progress;
                    // ↓ 如果完成。
                    if (data.done) {
                        // ↓ 保存结果。
                        this.result = data.result;
                        // ↓ 初始化可编辑文本。
                        this.finalPrompt = data.result.final_prompt;
                        // ↓ 进入结果阶段。
                        this.phase = "result";
                        // ↓ 添加完成气泡。
                        this.transcript.push({role: "coach", text: window.AIP.t("ps.doneBubble")});
                        // ↓ 清空当前问题。
                        this.question = null;
                        // ↓ 等 DOM 渲染后画雷达图。
                        this.$nextTick(this.renderRadar);
                        // ↓ 提示完成。
                        window.AIP.toast(window.AIP.t("ps.resultReady"), "success");
                    } else {
                        // ↓ 保存下一问。
                        this.question = data.question;
                        // ↓ 添加教练气泡。
                        this.transcript.push({role: "coach", text: this.questionText(data.question)});
                        // ↓ 滚动。
                        this.scrollChat();
                    }
                    // ↓ 清空自定义输入。
                    this.customText = "";
                } catch (err) {
                    // ↓ 失败时移除刚才乐观加入的用户气泡，避免记录与后端不一致。
                    this.transcript.pop();
                    // ↓ 显示错误。
                    window.AIP.toast(err.message || window.AIP.t("ps.answerFailed"), "error");
                } finally {
                    // ↓ 结束提交。
                    this.answering = false;
                }
            },
            // ↓ 聊天框滚动到底部。
            scrollChat() {
                // ↓ 等 DOM 更新后滚动。
                this.$nextTick(() => {
                    // ↓ 取容器。
                    const box = this.$refs.chatBox;
                    // ↓ 存在则滚动。
                    if (box) box.scrollTop = box.scrollHeight;
                });
            },
            // ↓ 复制最终提示词；平台自带复制与提示。
            copyFinal() {
                // ↓ 使用当前可编辑文本，确保复制的是最新版本。
                const text = this.finalPrompt || (this.result ? this.result.final_prompt : "");
                // ↓ 空文本提示。
                if (!text) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ps.needPrompt"), "error");
                    // ↓ 终止。
                    return;
                }
                // ↓ 调用平台复制（内部会 toast）。
                window.AIP.copy(text);
            },
            // ↓ 进入编辑态。
            startEdit() {
                // ↓ 把当前最终提示词复制到编辑框。
                this.editedPrompt = this.finalPrompt;
                // ↓ 标记编辑态。
                this.editing = true;
            },
            // ↓ 取消编辑。
            cancelEdit() {
                // ↓ 关闭编辑态并清空草稿。
                this.editing = false;
                this.editedPrompt = "";
            },
            // ↓ 保存编辑并重新评分。
            async saveEdit() {
                // ↓ 取去空格后的文本。
                const text = this.editedPrompt.trim();
                // ↓ 空文本不保存。
                if (!text) return;
                // ↓ 标记保存中。
                this.savingEdit = true;
                // ↓ 请求。
                try {
                    // ↓ 先更新本地文本，保证复制与执行使用最新内容。
                    this.finalPrompt = text;
                    // ↓ 关闭编辑态。
                    this.editing = false;
                    // ↓ 重新评分，保持雷达与条形图一致。
                    const data = await window.AIP.api.post("/api/domain/coach/score", {prompt: text});
                    // ↓ 更新结果里的改进版评分。
                    if (this.result) this.result.score_after = data.score;
                    // ↓ 重画雷达。
                    this.$nextTick(this.renderRadar);
                    // ↓ 提示保存。
                    window.AIP.toast(window.AIP.t("ps.savedToast"), "success");
                } catch (err) {
                    // ↓ 评分失败时仍保留文本修改，只提示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束保存。
                    this.savingEdit = false;
                }
            },
            // ↓ 在离线模型上执行。
            async runPrompt() {
                // ↓ 没有文本或正在执行时忽略。
                if (!this.finalPrompt.trim() || this.executing) return;
                // ↓ 标记执行中。
                this.executing = true;
                // ↓ 请求。
                try {
                    // ↓ 调用执行接口。
                    const data = await window.AIP.api.post("/api/domain/coach/execute", {
                        prompt: this.finalPrompt,
                        session_id: this.sessionId,
                    });
                    // ↓ 保存结果。
                    this.execution = data;
                    // ↓ 提示完成。
                    window.AIP.toast(window.AIP.t("ps.executedToast"), "success");
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message || window.AIP.t("ps.executeFailed"), "error");
                } finally {
                    // ↓ 结束执行。
                    this.executing = false;
                }
            },
            // ↓ diff 片段样式：新增绿色、删除红色、相同透明。
            diffStyle(op) {
                // ↓ 删除。
                if (op === "remove") return {
                    background: "rgba(239,68,68,.16)",
                    color: "#b91c1c",
                    textDecoration: "line-through"
                };
                // ↓ 新增。
                if (op === "add") return {background: "rgba(34,197,94,.16)", color: "#15803d"};
                // ↓ 相同片段。
                return {color: "var(--muted)"};
            },
            // ↓ 子分变化文案，带正负号。
            deltaText(name) {
                // ↓ 计算差值。
                const delta = Math.round((this.result.score_after.subscores[name] - this.result.score_before.subscores[name]) * 10) / 10;
                // ↓ 正数加 +。
                return delta > 0 ? "+" + delta : String(delta);
            },
            // ↓ 渲染质量雷达图。
            renderRadar() {
                // ↓ 没有结果或容器时返回。
                if (!this.result || !this.$refs.radar) return;
                // ↓ 取主题色。
                const accent = window.AIP.accent();
                // ↓ 维度名称。
                const indicators = this.subscoreNames.map((name) => ({
                    name: SUBSCORE_LABELS[name][this.locale] || SUBSCORE_LABELS[name].en,
                    max: 100,
                }));
                // ↓ 前后两组值。
                const before = this.subscoreNames.map((name) => this.result.score_before.subscores[name]);
                // ↓ 改进后。
                const after = this.subscoreNames.map((name) => this.result.score_after.subscores[name]);
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {},
                    legend: {bottom: 0, itemWidth: 10, itemHeight: 10, textStyle: {fontSize: 10, color: "#64748b"}},
                    radar: {
                        indicator: indicators,
                        radius: "62%",
                        center: ["50%", "46%"],
                        splitNumber: 4,
                        axisName: {fontSize: 10, color: "#64748b"},
                        splitLine: {lineStyle: {color: "#e2e8f0"}},
                        splitArea: {areaStyle: {color: ["transparent"]}},
                    },
                    series: [{
                        type: "radar",
                        symbolSize: 4,
                        data: [
                            {
                                value: before,
                                name: window.AIP.t("ps.before"),
                                itemStyle: {color: "#94a3b8"},
                                lineStyle: {color: "#94a3b8", width: 1.5},
                                areaStyle: {color: "rgba(148,163,184,.12)"},
                            },
                            {
                                value: after,
                                name: window.AIP.t("ps.after"),
                                itemStyle: {color: accent},
                                lineStyle: {color: accent, width: 2},
                                areaStyle: {color: accent, opacity: 0.16},
                            },
                        ],
                    }],
                };
                // ↓ 销毁旧实例，避免重复挂载。
                if (this.chart) this.chart.dispose();
                // ↓ 创建新实例。
                this.chart = window.AIP.chart(this.$refs.radar, option);
            },
            // ↓ 重置到输入阶段。
            reset() {
                // ↓ 清空所有状态。
                this.phase = "intake";
                this.sessionId = 0;
                this.question = null;
                this.transcript = [];
                this.progress = {step: 1, estimate: 7, percent: 0, answered: 0};
                this.result = null;
                this.finalPrompt = "";
                this.editedPrompt = "";
                this.editing = false;
                this.execution = null;
                this.startGoal = "other";
                this.startPattern = null;
                // ↓ 销毁图表。
                if (this.chart) {
                    // ↓ 释放。
                    this.chart.dispose();
                    // ↓ 置空。
                    this.chart = null;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、模式库视图
       ------------------------------------------------------------------ */

    const PatternsView = {
        // ↓ 组件名。
        name: "PromptSmithPatterns",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ps.patternsTitle') }}</h1>
            <p class="page-sub">{{ t('ps.patternsSub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ items.length }} {{ t('ps.patternCount') }}</span>
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <section class="card">
          <div class="card-body" style="padding-bottom:0;">
            <div class="row" style="gap:10px;flex-wrap:wrap;">
              <div style="flex:1;min-width:220px;position:relative;">
                <input class="input" v-model="query" :placeholder="t('ps.searchPlaceholder')" style="padding-left:34px;" />
                <span style="position:absolute;left:10px;top:9px;color:var(--faint);"><Icon name="search" :size="15" /></span>
              </div>
              <select class="select" v-model="category" style="max-width:220px;">
                <option value="">{{ t('ps.allCategories') }}</option>
                <option v-for="cat in categories" :key="cat.id" :value="cat.id">{{ pickText(cat.label, locale) }}</option>
              </select>
            </div>
          </div>
        </section>

        <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
        <div v-else-if="filtered.length === 0" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="book" /></div>
            <div class="empty-title">{{ t('ps.noPatterns') }}</div>
            <div class="empty-text">{{ t('ps.noPatternsText') }}</div>
          </div>
        </div>
        <div v-else class="grid grid-3 mt-16">
          <section v-for="item in filtered" :key="item.id" class="card">
            <div class="card-body">
              <div class="row between">
                <span class="badge badge-accent">{{ pickText(item.category_label, locale) }}</span>
                <span class="badge">{{ difficultyText(item.difficulty) }}</span>
              </div>
              <div class="strong mt-8" style="font-size:15px;">{{ pickText(item.title, locale) }}</div>
              <p class="muted small" style="margin:6px 0 0;min-height:52px;">{{ pickText(item.summary, locale) }}</p>
              <div class="row" style="gap:5px;flex-wrap:wrap;margin-top:6px;">
                <span v-for="tag in item.tags" :key="tag" class="chip" style="font-size:11px;">{{ tag }}</span>
              </div>
              <div class="row mt-16" style="gap:6px;">
                <button class="btn btn-sm btn-ghost" @click="open(item)"><Icon name="book" :size="14" /> {{ t('ps.details') }}</button>
                <button class="btn btn-sm btn-primary" @click="usePattern(item)"><Icon name="spark" :size="14" /> {{ t('ps.use') }}</button>
              </div>
            </div>
          </section>
        </div>

        <!-- ↓ 模式详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="detail = null">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ pickText(detail.title, locale) }}</div>
              <button class="icon-btn" @click="detail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:10px;">
                <span class="badge badge-accent">{{ pickText(detail.category_label, locale) }}</span>
                <span class="badge">{{ difficultyText(detail.difficulty) }}</span>
                <span v-for="tag in detail.tags" :key="tag" class="chip" style="font-size:11px;">{{ tag }}</span>
              </div>
              <p class="small" style="margin-top:0;">{{ pickText(detail.summary, locale) }}</p>
              <div class="divider"></div>
              <div class="label">{{ t('ps.whenToUse') }}</div>
              <p class="small muted">{{ pickText(detail.when, locale) }}</p>

              <div class="label mt-16">{{ t('ps.structure') }}</div>
              <div class="stack" style="gap:6px;">
                <div v-for="(sec, i) in detail.structure" :key="i" class="row" style="align-items:flex-start;">
                  <span class="badge">{{ i + 1 }}</span>
                  <span class="small"><span class="strong">{{ pickText(sec.name, locale) }}</span> · <span class="muted">{{ pickText(sec.detail, locale) }}</span></span>
                </div>
              </div>

              <div class="label mt-16">{{ t('ps.example') }}</div>
              <pre class="code" style="white-space:pre-wrap;max-height:220px;">{{ pickText(detail.example, locale) }}</pre>

              <div class="label mt-16">{{ t('ps.tips') }}</div>
              <ul class="muted small" style="padding-left:18px;margin:4px 0 0;">
                <li v-for="(tip, i) in detail.tips" :key="i">{{ pickText(tip, locale) }}</li>
              </ul>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="detail = null">{{ t('common.close') }}</button>
              <button class="btn btn-primary" @click="usePattern(detail)"><Icon name="spark" :size="15" /> {{ t('ps.use') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],        // 模式列表
                loading: false,   // 加载状态
                query: "",        // 搜索词
                category: "",     // 分类过滤
                detail: null,     // 详情对象
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 分类去重列表。
            categories() {
                // ↓ 用 Map 保持首次出现顺序。
                const map = {};
                // ↓ 遍历模式。
                this.items.forEach(function (item) {
                    // ↓ 只记录一次。
                    if (!map[item.category]) {
                        // ↓ 保存 id 与标签。
                        map[item.category] = {id: item.category, label: item.category_label};
                    }
                });
                // ↓ 返回数组。
                return Object.keys(map).map(function (key) {
                    return map[key];
                });
            },
            // ↓ 客户端过滤后的列表。
            filtered() {
                // ↓ 查询词转小写。
                const q = this.query.trim().toLowerCase();
                // ↓ 当前分类。
                const cat = this.category;
                // ↓ 遍历过滤。
                return this.items.filter(function (item) {
                    // ↓ 分类不匹配则排除。
                    if (cat && item.category !== cat) return false;
                    // ↓ 没有查询词则保留。
                    if (!q) return true;
                    // ↓ 拼接可搜索文本：标题、摘要、标签、id。
                    const hay = (JSON.stringify(item.title) + " " + JSON.stringify(item.summary) + " " + item.tags.join(" ") + " " + item.id).toLowerCase();
                    // ↓ 子串命中。
                    return hay.indexOf(q) >= 0;
                });
            },
        },
        // ↓ 挂载：加载列表。
        mounted() {
            // ↓ 请求。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 双字段取值。
            pickText(record) {
                // ↓ 当前语言。
                return pickText(record, this.locale);
            },
            // ↓ 难度名称。
            difficultyText(level) {
                // ↓ 当前语言。
                return difficultyText(level, this.locale);
            },
            // ↓ 加载模式列表。
            async load() {
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 请求。
                try {
                    // ↓ 拉取全部模式。
                    const data = await window.AIP.api.get("/api/domain/coach/patterns");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 请求完整模式。
                try {
                    // ↓ 拉取。
                    const data = await window.AIP.api.get("/api/domain/coach/patterns/" + encodeURIComponent(item.id));
                    // ↓ 保存详情。
                    this.detail = data.pattern;
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 把模式带入教练。
            usePattern(item) {
                // ↓ 只存必要字段，避免 localStorage 过大。
                localStorage.setItem("ps_pattern", JSON.stringify({id: item.id, title: item.title}));
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("ps.patternSelected"), "success");
                // ↓ 跳转到教练视图；教练挂载时会读取这条记录。
                window.AIP.go("optimizer");
            },
        },
    };

    /* ------------------------------------------------------------------
       四、历史视图
       ------------------------------------------------------------------ */

    const HistoryView = {
        // ↓ 组件名。
        name: "PromptSmithHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ps.historyTitle') }}</h1>
            <p class="page-sub">{{ t('ps.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <section class="card">
          <div class="card-body" style="padding-bottom:0;">
            <div class="row" style="gap:10px;flex-wrap:wrap;">
              <input class="input" v-model="query" :placeholder="t('ps.searchHistory')" style="flex:1;min-width:220px;" @keydown.enter="load" />
              <select class="select" v-model="status" style="max-width:200px;" @change="load">
                <option value="">{{ t('ps.allStatus') }}</option>
                <option value="done">{{ t('ps.doneStatus') }}</option>
                <option value="in_progress">{{ t('ps.progressStatus') }}</option>
              </select>
              <button class="btn btn-primary" @click="load"><Icon name="search" :size="15" /> {{ t('ps.search') }}</button>
            </div>
          </div>
        </section>

        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('ps.noHistory') }}</div>
              <div class="empty-text">{{ t('ps.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('ps.colTitle') }}</th>
                    <th>{{ t('ps.colGoal') }}</th>
                    <th>{{ t('ps.colStatus') }}</th>
                    <th>{{ t('ps.colScores') }}</th>
                    <th>{{ t('ps.colCreated') }}</th>
                    <th class="right">{{ t('ps.colActions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="strong small">{{ item.title }}</div>
                      <div class="faint small mono">#{{ item.id }} · {{ item.question_count }} {{ t('ps.questions') }}</div>
                    </td>
                    <td><span class="badge">{{ goalText(item.goal) }}</span></td>
                    <td>
                      <span class="badge" :class="item.status === 'done' ? 'badge-success' : 'badge-warning'">
                        {{ item.status === 'done' ? t('ps.doneStatus') : t('ps.progressStatus') }}
                      </span>
                    </td>
                    <td>
                      <span class="mono small">{{ item.score_before }}</span>
                      <span class="faint"> → </span>
                      <span class="mono small">{{ item.score_after }}</span>
                      <span class="badge badge-success" style="margin-left:6px;">+{{ item.gain }}</span>
                    </td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('ps.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('ps.delete') }}</button>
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
              <div class="modal-title">{{ detail.title }}</div>
              <button class="icon-btn" @click="detail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="row" style="gap:8px;flex-wrap:wrap;margin-bottom:10px;">
                <span class="badge badge-accent">{{ goalText(detail.goal) }}</span>
                <span class="badge">{{ detail.status === 'done' ? t('ps.doneStatus') : t('ps.progressStatus') }}</span>
                <span class="badge">{{ detail.question_count }} {{ t('ps.questions') }}</span>
                <span class="badge badge-success">{{ detail.score_before }} → {{ detail.score_after }}</span>
              </div>
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('ps.vaguePrompt') }}</div>
                  <pre class="code" style="white-space:pre-wrap;max-height:140px;">{{ detail.vague_prompt }}</pre>
                  <div class="label mt-16">{{ t('ps.answers') }}</div>
                  <div class="stack" style="gap:5px;max-height:180px;overflow-y:auto;">
                    <div v-for="(ans, i) in detail.answers" :key="i" class="row" style="align-items:flex-start;">
                      <span class="badge">{{ ans.key }}</span>
                      <span class="small muted">
                        {{ pickText(ans.label) }}
                        <span v-if="ans.skipped" class="badge badge-warning">{{ t('ps.skipped') }}</span>
                      </span>
                    </div>
                    <div v-if="!detail.answers.length" class="faint small">{{ t('ps.noAnswers') }}</div>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('ps.finalPrompt') }}</div>
                  <pre v-if="detail.final_prompt" class="code" style="white-space:pre-wrap;max-height:300px;">{{ detail.final_prompt }}</pre>
                  <div v-else class="empty" style="padding:24px;">
                    <div class="empty-title">{{ t('ps.inProgressNote') }}</div>
                  </div>
                </div>
              </div>

              <div v-if="detail.explanation" class="mt-16">
                <div class="label">{{ t('ps.why') }}</div>
                <ul class="muted small" style="padding-left:18px;margin:4px 0 0;">
                  <li v-for="(line, i) in detail.explanation.why" :key="i">{{ pickText(line) }}</li>
                </ul>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="detail = null">{{ t('common.close') }}</button>
              <button class="btn btn-danger" @click="remove(detail)">{{ t('ps.delete') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],       // 历史列表
                loading: false,  // 加载状态
                query: "",       // 搜索词
                status: "",      // 状态过滤
                detail: null,    // 详情对象
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载历史。
        mounted() {
            // ↓ 请求。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 目标名称。
            goalText(goal) {
                // ↓ 当前语言。
                return goalText(goal, this.locale);
            },
            // ↓ 双字段取值。
            pickText(record) {
                // ↓ 当前语言。
                return pickText(record, this.locale);
            },
            // ↓ 日期格式化。
            fmtDate() {
                // ↓ 复用平台格式化函数。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载列表。
            async load() {
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 拼接查询参数。
                const params = [];
                // ↓ 有搜索词。
                if (this.query.trim()) params.push("q=" + encodeURIComponent(this.query.trim()));
                // ↓ 有状态。
                if (this.status) params.push("status=" + encodeURIComponent(this.status));
                // ↓ 拼接 URL。
                const url = "/api/domain/coach/history" + (params.length ? "?" + params.join("&") : "");
                // ↓ 请求。
                try {
                    // ↓ 拉取。
                    const data = await window.AIP.api.get(url);
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 请求。
                try {
                    // ↓ 拉取详情。
                    const data = await window.AIP.api.get("/api/domain/coach/history/" + item.id);
                    // ↓ 保存。
                    this.detail = data.session;
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 删除会话。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("ps.delete"), window.AIP.t("ps.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 请求。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/coach/history/" + item.id);
                    // ↓ 关闭详情。
                    this.detail = null;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("ps.deleteDone"), "success");
                    // ↓ 刷新列表。
                    this.load();
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、方法/关于视图
       ------------------------------------------------------------------ */

    const MethodView = {
        // ↓ 组件名。
        name: "PromptSmithMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ps.methodTitle') }}</h1>
            <p class="page-sub">{{ t('ps.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
        <div v-else-if="!model" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('ps.loadFailed') }}</div>
          </div>
        </div>

        <template v-else>
          <!-- ↓ 四个核心指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('ps.overall') }} R²</div>
              <div class="stat-value">{{ overallMetric.r2 }}</div>
              <div class="stat-foot">{{ t('ps.mae') }} {{ overallMetric.mae }} · {{ t('ps.rmse') }} {{ overallMetric.rmse }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ps.bandTitle') }}</div>
              <div class="stat-value">{{ Math.round((model.tree.accuracy || 0) * 100) }}%</div>
              <div class="stat-foot">{{ t('ps.accuracy') }} · {{ model.tree.samples }} {{ t('ps.samples') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ps.ngramTitle') }}</div>
              <div class="stat-value">{{ model.ngram.perplexity_heldout || '—' }}</div>
              <div class="stat-foot">{{ t('ps.perplexity') }} · {{ model.ngram.vocabulary }} {{ t('ps.vocab') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ps.treeTitle') }}</div>
              <div class="stat-value">{{ model.tree.nodes }}</div>
              <div class="stat-foot">{{ t('ps.nodes') }} · {{ t('ps.depth') }} {{ model.tree.depth }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ Ridge 回归 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ps.ridgeTitle') }}</div><span class="badge badge-accent">Ridge</span></div>
              <div class="card-body">
                <p class="hint" style="margin-top:0;">{{ t('ps.ridgeSub') }}</p>
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="mono small">β = (XᵀX + αI)⁻¹ Xᵀy</div>
                    <div class="faint small mt-8">α = {{ model.ridge.alpha }} · {{ model.ridge.train_samples }} {{ t('ps.train') }} / {{ model.ridge.test_samples }} {{ t('ps.test') }}</div>
                  </div>
                </div>
                <div class="table-wrap mt-8">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('ps.target') }}</th>
                        <th>R²</th>
                        <th>{{ t('ps.mae') }}</th>
                        <th>{{ t('ps.rmse') }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in metricRows" :key="row.name">
                        <td><span class="badge">{{ row.label }}</span></td>
                        <td class="mono small">{{ row.r2 }}</td>
                        <td class="mono small">{{ row.mae }}</td>
                        <td class="mono small">{{ row.rmse }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <p class="hint mt-8" style="margin-bottom:0;">{{ t('ps.ridgeNote') }}</p>
              </div>
            </section>

            <!-- ↓ 决策树 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ps.bandTitle') }}</div>
                <span class="badge">{{ model.tree.nodes }} {{ t('ps.nodes') }} · {{ t('ps.depth') }} {{ model.tree.depth }}</span>
              </div>
              <div class="card-body">
                <p class="hint" style="margin-top:0;">{{ t('ps.bandSub') }}</p>
                <div class="kv"><span class="faint">{{ t('ps.accuracy') }}</span><span class="mono">{{ Math.round((model.tree.accuracy || 0) * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('ps.trainAccuracy') }}</span><span class="mono">{{ Math.round((model.tree.train_accuracy || 0) * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('ps.labels') }}</span><span class="mono">{{ (model.tree.labels || []).join(' · ') }}</span></div>
                <div class="label mt-16">{{ t('ps.confusion') }}</div>
                <pre class="code" style="white-space:pre-wrap;">{{ confusionText }}</pre>
                <p class="hint mt-8" style="margin-bottom:0;">{{ t('ps.bandNote') }}</p>
              </div>
            </section>
          </div>

          <!-- ↓ 特征权重图 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ps.weightsTitle') }}</div><span class="badge">{{ t('ps.weightsSub') }}</span></div>
            <div class="card-body">
              <div ref="weights" class="chart sm"></div>
            </div>
          </section>

          <!-- ↓ 模板引擎 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ps.templateTitle') }}</div><span class="badge badge-accent">7 sections</span></div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('ps.templateSub') }}</p>
              <div class="grid grid-4">
                <div v-for="(sec, i) in templateSections" :key="sec.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="badge badge-accent">{{ i + 1 }}</div>
                    <div class="strong small mt-8">{{ sec.label[locale] || sec.label.en }}</div>
                    <div class="faint small">{{ sec.hint[locale] || sec.hint.en }}</div>
                  </div>
                </div>
              </div>
              <p class="hint mt-8" style="margin-bottom:0;">{{ t('ps.templateNote') }}</p>
            </div>
          </section>

          <!-- ↓ 澄清决策树 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ps.treeTitle') }}</div>
              <span class="badge">{{ tree ? tree.count : 0 }} {{ t('ps.nodes') }}</span>
            </div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('ps.treeSub') }}</p>
              <div class="row" style="gap:8px;flex-wrap:wrap;">
                <span class="badge">{{ t('ps.treeStart') }}: {{ tree ? tree.start : '—' }}</span>
                <span class="badge">{{ t('ps.treeMaxSteps') }}: {{ tree ? tree.max_steps : '—' }}</span>
              </div>
              <div class="stack mt-16" style="gap:8px;max-height:460px;overflow-y:auto;">
                <div v-for="node in (tree ? tree.nodes : [])" :key="node.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="row between">
                      <span class="strong small">{{ pickText(node.question) }}</span>
                      <span class="badge">{{ phaseText(node.phase) }}</span>
                    </div>
                    <div class="stack mt-8" style="gap:3px;">
                      <div v-for="opt in node.options" :key="opt.id" class="row between small">
                        <span class="muted">{{ pickText(opt.label) }}</span>
                        <span class="mono faint">→ {{ opt.next }}</span>
                      </div>
                    </div>
                    <div class="faint small mt-8">{{ t('ps.defaultRoute') }} → {{ node.next }}</div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 示例画廊 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ps.galleryTitle') }}</div><span class="badge badge-accent">{{ examples.length }}</span></div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('ps.gallerySub') }}</p>
              <div class="grid grid-2">
                <div v-for="ex in examples" :key="ex.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px;">
                    <div class="row between">
                      <span class="strong small">{{ pickText(ex.title) }}</span>
                      <span class="badge" :class="scoreBadge(ex.score_after)">{{ ex.score_before }} → {{ ex.score_after }}</span>
                    </div>
                    <div class="label mt-8">{{ t('ps.beforeCol') }}</div>
                    <div class="small muted">{{ ex.vague }}</div>
                    <div class="label mt-8">{{ t('ps.afterCol') }}</div>
                    <div class="small" style="white-space:pre-wrap;max-height:150px;overflow-y:auto;">{{ ex.improved }}</div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 局限 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ps.limitsTitle') }}</div><span class="badge badge-warning">{{ t('ps.readBeforeUse') }}</span></div>
            <div class="card-body">
              <ul class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                <li>{{ t('ps.limit1') }}</li>
                <li>{{ t('ps.limit2') }}</li>
                <li>{{ t('ps.limit3') }}</li>
                <li>{{ t('ps.limit4') }}</li>
                <li>{{ t('ps.limit5') }}</li>
              </ul>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                loading: false,  // 加载状态
                model: null,     // 模型卡片
                tree: null,      // 澄清树
                examples: [],    // 示例画廊
                chart: null,     // 权重图实例
                subscoreNames: ["overall", "clarity", "specificity", "constraints", "context"],
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
            // ↓ overall 指标，避免模板里写深层可选链。
            overallMetric() {
                // ↓ 没有模型时返回全 0。
                if (!this.model) return {r2: 0, mae: 0, rmse: 0};
                // ↓ 取 overall。
                return this.model.ridge.metrics.overall || {r2: 0, mae: 0, rmse: 0};
            },
            // ↓ 指标表行。
            metricRows() {
                // ↓ 没有模型时返回空。
                if (!this.model) return [];
                // ↓ 遍历五个目标。
                return this.subscoreNames.map((name) => {
                    // ↓ 取指标。
                    const metric = this.model.ridge.metrics[name] || {};
                    // ↓ 返回行。
                    return {
                        name: name,
                        label: SUBSCORE_LABELS[name][this.locale] || SUBSCORE_LABELS[name].en,
                        r2: metric.r2 === undefined ? "—" : metric.r2,
                        mae: metric.mae === undefined ? "—" : metric.mae,
                        rmse: metric.rmse === undefined ? "—" : metric.rmse,
                    };
                });
            },
            // ↓ 混淆矩阵文本。
            confusionText() {
                // ↓ 没有模型时返回空。
                if (!this.model) return "";
                // ↓ 行数组。
                const rows = this.model.tree.confusion_matrix || [];
                // ↓ 标签。
                const labels = this.model.tree.labels || [];
                // ↓ 行列拼成可读文本。
                return rows.map(function (row, i) {
                    // ↓ 每行以真实类别开头。
                    return (labels[i] || ("C" + i)) + ": " + row.join("  ");
                }).join("\n");
            },
            // ↓ 模板七段说明。
            templateSections() {
                // ↓ 返回固定结构；文案来自 i18n。
                return [
                    {key: "role", label: {en: "Role", zh: "角色"}, hint: {en: "quality standard", zh: "质量门槛"}},
                    {
                        key: "task",
                        label: {en: "Task", zh: "任务"},
                        hint: {en: "verb + deliverable", zh: "动词 + 交付物"}
                    },
                    {
                        key: "context",
                        label: SUBSCORE_LABELS.context,
                        hint: {en: "audience + background", zh: "受众 + 背景"}
                    },
                    {key: "constraints", label: SUBSCORE_LABELS.constraints, hint: {en: "hard limits", zh: "硬性限制"}},
                    {
                        key: "format",
                        label: {en: "Output format", zh: "输出格式"},
                        hint: {en: "named shape", zh: "明确形状"}
                    },
                    {
                        key: "examples",
                        label: {en: "Examples", zh: "示例"},
                        hint: {en: "strict or style", zh: "严格或风格"}
                    },
                    {
                        key: "verification",
                        label: {en: "Verification", zh: "验收"},
                        hint: {en: "acceptance check", zh: "验收检查"}
                    },
                ];
            },
        },
        // ↓ 监听语言：重画权重图与重新拉取示例。
        watch: {
            // ↓ 语言变化。
            locale() {
                // ↓ 重新拉取示例。
                this.loadExamples();
                // ↓ 重画图表。
                this.$nextTick(this.renderWeights);
            },
        },
        // ↓ 挂载：加载全部数据。
        mounted() {
            // ↓ 请求。
            this.load();
        },
        // ↓ 卸载：释放图表。
        beforeUnmount() {
            // ↓ 有实例则销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 分数徽标。
            scoreBadge: scoreBadge,
            // ↓ 双字段取值。
            pickText(record) {
                // ↓ 当前语言。
                return pickText(record, this.locale);
            },
            // ↓ 阶段名称。
            phaseText(phase) {
                // ↓ 当前语言。
                return phaseText(phase, this.locale);
            },
            // ↓ 加载全部数据。
            async load() {
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 两个请求并行，缩短首屏时间。
                try {
                    // ↓ 模型卡片与澄清树。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/coach/model"),
                        window.AIP.api.get("/api/domain/coach/tree"),
                    ]);
                    // ↓ 保存模型。
                    this.model = results[0];
                    // ↓ 保存树。
                    this.tree = results[1];
                    // ↓ 等 DOM 渲染后画权重图。
                    this.$nextTick(this.renderWeights);
                } catch (err) {
                    // ↓ 显示错误。
                    window.AIP.toast(err.message || window.AIP.t("ps.loadFailed"), "error");
                    // ↓ 标记为空，让模板显示失败态。
                    this.model = null;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
                // ↓ 示例单独加载，失败不影响模型信息。
                this.loadExamples();
            },
            // ↓ 加载示例画廊。
            async loadExamples() {
                // ↓ 请求。
                try {
                    // ↓ 拉取。
                    const data = await window.AIP.api.get("/api/domain/coach/examples?locale=" + encodeURIComponent(this.locale));
                    // ↓ 保存。
                    this.examples = data.items || [];
                } catch (err) {
                    // ↓ 静默失败：示例不是核心信息。
                    this.examples = [];
                }
            },
            // ↓ 渲染特征权重条形图。
            renderWeights() {
                // ↓ 没有模型或容器则返回。
                if (!this.model || !this.$refs.weights) return;
                // ↓ 复制并反转，让权重最大的显示在最上方。
                const weights = (this.model.weights || []).slice().reverse();
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                    grid: {left: 118, right: 20, top: 10, bottom: 20},
                    xAxis: {
                        type: "value",
                        axisLabel: {fontSize: 10, color: "#64748b"},
                        splitLine: {lineStyle: {color: "#e2e8f0"}}
                    },
                    yAxis: {
                        type: "category", data: weights.map(function (item) {
                            return item.feature;
                        }), axisLabel: {fontSize: 10, color: "#64748b"}
                    },
                    series: [{
                        type: "bar",
                        data: weights.map(function (item) {
                            // ↓ 正权重用主题色，负权重用危险色。
                            return {value: item.weight, itemStyle: {color: item.weight >= 0 ? accent : "#ef4444"}};
                        }),
                        barWidth: "55%",
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建新实例。
                this.chart = window.AIP.chart(this.$refs.weights, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */

    window.ProjectPages = {
        // ↓ 登录后默认进入教练页；必须与 app/meta.py 的 DEFAULT_VIEW 一致。
        home: "optimizer",
        // ↓ 视图列表。
        views: [
            {
                key: "optimizer",
                icon: "spark",
                label: {en: "Coach", zh: "提示词教练"},
                roles: ["user", "admin"],
                component: CoachView
            },
            {
                key: "patterns",
                icon: "book",
                label: {en: "Pattern library", zh: "模式库"},
                roles: ["user", "admin"],
                component: PatternsView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "chart",
                label: {en: "Method & About", zh: "方法与说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：所有键在英文与中文中都存在，避免切换语言出现键名。
        i18n: {
            en: {
                "ps.title": "PromptSmith coach",
                "ps.subtitle": "Start with a vague request. Answer a short adaptive tree, then leave with a scored, structured prompt.",
                "ps.startOver": "Start over",
                "ps.intakeTitle": "Your vague request",
                "ps.intakeSub": "Write it the way you would say it. The coach will ask what is missing.",
                "ps.promptLabel": "What do you need?",
                "ps.promptPlaceholder": "For example: write me some code, summarize this, analyze our sales data…",
                "ps.scoreIt": "Score this prompt",
                "ps.startCoaching": "Start coaching",
                "ps.examplesTitle": "Try an example",
                "ps.exampleHint": "One or two sentences is enough. The tree adds the rest.",
                "ps.selectedPattern": "Pattern",
                "ps.clearPattern": "Clear",
                "ps.quickScore": "Prompt quality",
                "ps.quickScoreHint": "This measures the text you typed, before any clarification.",
                "ps.originalScore": "Score of your original request",
                "ps.suggestions": "Suggestions",
                "ps.howItWorks": "How the coach works",
                "ps.step1": "Detect the task goal and pick a matching pattern.",
                "ps.step2": "Ask one targeted question at a time; branch questions depend on your answers.",
                "ps.step3": "Assemble role, task, context, constraints, format, examples and verification.",
                "ps.step4": "Score both versions, show the diff, then preview on the offline model.",
                "ps.whatYouGet": "What you leave with",
                "ps.gain1": "A seven-section prompt you can copy or edit.",
                "ps.gain2": "Clarity, specificity, constraint and context scores with suggestions.",
                "ps.gain3": "An honest offline execution preview with cited corpus snippets.",
                "ps.clarifyTitle": "Clarification",
                "ps.clarifySub": "Answer one question at a time.",
                "ps.questionOf": "Question {step} of ~{estimate}",
                "ps.chooseOption": "Choose the closest answer",
                "ps.customPlaceholder": "Or type your own answer…",
                "ps.send": "Send",
                "ps.skip": "Skip this question",
                "ps.answersLocal": "Answers are stored only in this local database.",
                "ps.coachLabel": "Coach",
                "ps.youLabel": "You",
                "ps.liveQuality": "Quality now",
                "ps.liveQualityHint": "This is the score of your original request. The final prompt is scored at the end.",
                "ps.detectedGoal": "Detected goal",
                "ps.suggestedPattern": "Suggested pattern",
                "ps.doneBubble": "All set. Your prompt is assembled and scored below.",
                "ps.resultTitle": "Prompt quality",
                "ps.before": "Before",
                "ps.after": "After",
                "ps.gain": "Gain",
                "ps.copy": "Copy",
                "ps.edit": "Edit",
                "ps.save": "Save",
                "ps.cancel": "Cancel",
                "ps.execute": "Run offline",
                "ps.executed": "Executed",
                "ps.finalPromptTitle": "Final prompt",
                "ps.editHint": "Edits stay local and are rescored when you save.",
                "ps.radarTitle": "Quality radar",
                "ps.radarBefore": "Original",
                "ps.radarAfter": "Improved",
                "ps.subscoresTitle": "Subscores",
                "ps.delta": "change",
                "ps.comparisonTitle": "Before / after",
                "ps.aspect": "Aspect",
                "ps.beforeCol": "Before",
                "ps.afterCol": "After",
                "ps.diffTitle": "Inline diff",
                "ps.diffLegend": "Red is your original wording; green is what the template added.",
                "ps.diffAdd": "Added",
                "ps.diffRemove": "Removed",
                "ps.executeTitle": "Offline execution preview",
                "ps.executeBtn": "Run on the local model",
                "ps.executeHint": "The bundled model retrieves corpus snippets and continues text with a character n-gram. It is not a cloud LLM.",
                "ps.executing": "Running…",
                "ps.offlineBadge": "Offline",
                "ps.notCloud": "Local model, not a cloud LLM",
                "ps.grounded": "Grounded extracts",
                "ps.generation": "N-gram continuation (style sample)",
                "ps.evidence": "Retrieved evidence",
                "ps.modelMeta": "Model",
                "ps.latency": "Latency",
                "ps.noExecution": "Run the prompt to see what the offline model can ground.",
                "ps.needPrompt": "Please type what you need first.",
                "ps.scoredToast": "Prompt scored.",
                "ps.savedToast": "Prompt saved and rescored.",
                "ps.answerFailed": "Could not save that answer.",
                "ps.startFailed": "Could not start the session.",
                "ps.executeFailed": "Execution failed.",
                "ps.exampleLoaded": "Example inserted. Press Start coaching.",
                "ps.resultReady": "Final prompt assembled.",
                "ps.patternFromLibrary": "Pattern loaded from the library",
                "ps.unknownPattern": "Unknown pattern",
                "ps.patternsTitle": "Pattern library",
                "ps.patternsSub": "Reusable prompt skeletons for each task family, with structure, a worked example and practical tips.",
                "ps.searchPlaceholder": "Search patterns, tags or task types…",
                "ps.allCategories": "All categories",
                "ps.refresh": "Refresh",
                "ps.details": "Details",
                "ps.use": "Use this pattern",
                "ps.whenToUse": "When to use it",
                "ps.structure": "Section structure",
                "ps.example": "Worked example",
                "ps.tips": "Practical tips",
                "ps.difficulty": "Difficulty",
                "ps.noPatterns": "No patterns match",
                "ps.noPatternsText": "Clear the search or choose another category.",
                "ps.patternSelected": "Pattern selected. It will be applied in the coach.",
                "ps.patternCount": "patterns",
                "ps.historyTitle": "Session history",
                "ps.historySub": "Every coaching session is stored locally, with answers, final prompt and score change.",
                "ps.searchHistory": "Search by title or original request…",
                "ps.search": "Search",
                "ps.filterStatus": "Status",
                "ps.allStatus": "All statuses",
                "ps.doneStatus": "Complete",
                "ps.progressStatus": "In progress",
                "ps.colTitle": "Session",
                "ps.colGoal": "Goal",
                "ps.colStatus": "Status",
                "ps.colScores": "Score",
                "ps.colCreated": "Created",
                "ps.colActions": "Actions",
                "ps.view": "View",
                "ps.delete": "Delete",
                "ps.deleteConfirm": "Delete this session and all of its answers? This cannot be undone.",
                "ps.deleteDone": "Session deleted.",
                "ps.noHistory": "No sessions yet",
                "ps.noHistoryText": "Open the coach and turn one vague request into a strong prompt.",
                "ps.noAnswers": "No answers recorded yet.",
                "ps.vaguePrompt": "Original request",
                "ps.answers": "Clarification answers",
                "ps.finalPrompt": "Final prompt",
                "ps.why": "Why this prompt",
                "ps.inProgressNote": "This session is still in progress. Finish the questions in the coach.",
                "ps.questions": "questions",
                "ps.skipped": "Skipped",
                "ps.methodTitle": "Method & About",
                "ps.methodSub": "How the clarification tree, the regression scorer, the template engine and the offline execution preview actually work.",
                "ps.ridgeTitle": "Ridge regression quality scorer",
                "ps.ridgeSub": "Five linear models share 18 standardized features to predict the overall score and four subscores.",
                "ps.ridgeNote": "Labels come from a transparent rubric applied to synthetic prompts, with Gaussian noise to mimic reviewer disagreement. The model learns a fast approximation, not human ground truth.",
                "ps.ridgeFormula": "Closed-form solution",
                "ps.bandTitle": "Quality band tree",
                "ps.bandSub": "A CART tree maps the same features to four quality bands. Every prediction follows a readable path.",
                "ps.bandNote": "The tree is trained on the same synthetic rubric. Overlapping bands and label noise limit accuracy, which is why the numeric score remains the primary signal.",
                "ps.trainAccuracy": "Train accuracy",
                "ps.labels": "Labels",
                "ps.confusion": "Confusion matrix (rows = true)",
                "ps.ngramTitle": "Character n-gram",
                "ps.ngramSub": "A 3-gram language model over the prompt-engineering corpus, used only for the offline preview.",
                "ps.treeTitle": "Clarification tree",
                "ps.treeSub": "Each option routes to a specific next question. Branch nodes appear only for the chosen task, and every path ends at the success question.",
                "ps.treeStart": "Start",
                "ps.treeMaxSteps": "Max questions",
                "ps.defaultRoute": "Default route",
                "ps.templateTitle": "Template engine",
                "ps.templateSub": "The final prompt is assembled from seven named sections. Every answer fills one section; skipped branches use safe defaults.",
                "ps.templateNote": "The prompt language follows the language of your original request, not the interface language.",
                "ps.weightsTitle": "Strongest feature weights",
                "ps.weightsSub": "standardized Ridge coefficients",
                "ps.galleryTitle": "Before / after gallery",
                "ps.gallerySub": "Eight vague requests and the stronger versions produced with the same seven-section template.",
                "ps.limitsTitle": "Limitations",
                "ps.readBeforeUse": "Read before use",
                "ps.limit1": "The quality score is a rubric-based estimate trained on synthetic data, not a human preference judgement.",
                "ps.limit2": "The decision tree is a routing tool, not a generative model; it only decides which question to ask.",
                "ps.limit3": "The offline execution preview uses TF-IDF/BM25 retrieval plus a character 3-gram. It cannot reason like a cloud LLM.",
                "ps.limit4": "The template is deliberately generic so it works offline. Domain experts should still review the final prompt.",
                "ps.limit5": "Everything runs locally; do not paste secrets or private customer data into prompts or logs.",
                "ps.overall": "Overall",
                "ps.clarity": "Clarity",
                "ps.specificity": "Specificity",
                "ps.constraints": "Constraints",
                "ps.context": "Context",
                "ps.r2": "R²",
                "ps.mae": "MAE",
                "ps.rmse": "RMSE",
                "ps.accuracy": "Accuracy",
                "ps.perplexity": "Held-out perplexity (smoothed)",
                "ps.nodes": "nodes",
                "ps.depth": "depth",
                "ps.samples": "samples",
                "ps.train": "train",
                "ps.test": "test",
                "ps.alpha": "alpha",
                "ps.vocab": "vocabulary",
                "ps.target": "Target",
                "ps.loadFailed": "Could not load the model card.",
                "ps.goal.code": "Code",
                "ps.goal.debug": "Debugging",
                "ps.goal.summarize": "Summarization",
                "ps.goal.translate": "Translation",
                "ps.goal.analyze": "Analysis",
                "ps.goal.roleplay": "Role-play",
                "ps.goal.extract": "Extraction",
                "ps.goal.classify": "Classification",
                "ps.goal.brainstorm": "Brainstorming",
                "ps.goal.teach": "Teaching",
                "ps.goal.transform": "Transformation",
                "ps.goal.evaluate": "Evaluation",
                "ps.goal.write": "Writing",
                "ps.goal.other": "Other",
            },
            zh: {
                "ps.title": "提示词教练",
                "ps.subtitle": "从一句模糊需求出发，回答一组自适应问题，带走一条被评分、结构完整的提示词。",
                "ps.startOver": "重新开始",
                "ps.intakeTitle": "你的模糊需求",
                "ps.intakeSub": "按你平时的说法写就行，教练会追问缺失的信息。",
                "ps.promptLabel": "你需要什么？",
                "ps.promptPlaceholder": "例如：帮我写个代码、总结一下这个文档、分析一下销售数据……",
                "ps.scoreIt": "给这条提示词打分",
                "ps.startCoaching": "开始澄清",
                "ps.examplesTitle": "试试示例",
                "ps.exampleHint": "一两句话就够，剩下的由决策树补齐。",
                "ps.selectedPattern": "模式",
                "ps.clearPattern": "清除",
                "ps.quickScore": "提示词质量",
                "ps.quickScoreHint": "这里衡量的是你刚输入的原文，尚未经过澄清。",
                "ps.originalScore": "你原始需求的得分",
                "ps.suggestions": "改进建议",
                "ps.howItWorks": "教练如何工作",
                "ps.step1": "识别任务目标，匹配提示词模式。",
                "ps.step2": "一次只问一个针对性问题；分支问题由你的回答决定。",
                "ps.step3": "组装角色、任务、上下文、约束、格式、示例与验收七段。",
                "ps.step4": "给前后两版打分，展示差异，再用离线模型做执行预览。",
                "ps.whatYouGet": "你会得到",
                "ps.gain1": "一条可复制、可编辑的七段式提示词。",
                "ps.gain2": "清晰度、具体性、约束、上下文四个子分与改进建议。",
                "ps.gain3": "带语料引用的诚实离线执行预览。",
                "ps.clarifyTitle": "澄清提问",
                "ps.clarifySub": "一次回答一个问题。",
                "ps.questionOf": "第 {step} 问 / 约 {estimate} 问",
                "ps.chooseOption": "选择最接近的答案",
                "ps.customPlaceholder": "或者输入你自己的答案……",
                "ps.send": "发送",
                "ps.skip": "跳过这个问题",
                "ps.answersLocal": "回答只保存在本机数据库中。",
                "ps.coachLabel": "教练",
                "ps.youLabel": "你",
                "ps.liveQuality": "当前质量",
                "ps.liveQualityHint": "这是原始需求的分数；最终提示词会在结束时重新评分。",
                "ps.detectedGoal": "识别到的目标",
                "ps.suggestedPattern": "建议模式",
                "ps.doneBubble": "完成。最终提示词已在下方组装并评分。",
                "ps.resultTitle": "提示词质量",
                "ps.before": "改进前",
                "ps.after": "改进后",
                "ps.gain": "提升",
                "ps.copy": "复制",
                "ps.edit": "编辑",
                "ps.save": "保存",
                "ps.cancel": "取消",
                "ps.execute": "离线执行",
                "ps.executed": "已执行",
                "ps.finalPromptTitle": "最终提示词",
                "ps.editHint": "编辑只保存在本地，保存时会重新评分。",
                "ps.radarTitle": "质量雷达",
                "ps.radarBefore": "原始版",
                "ps.radarAfter": "改进版",
                "ps.subscoresTitle": "子分对比",
                "ps.delta": "变化",
                "ps.comparisonTitle": "前后对比",
                "ps.aspect": "维度",
                "ps.beforeCol": "改进前",
                "ps.afterCol": "改进后",
                "ps.diffTitle": "行内差异",
                "ps.diffLegend": "红色是你原来的措辞，绿色是模板补充的内容。",
                "ps.diffAdd": "新增",
                "ps.diffRemove": "删除",
                "ps.executeTitle": "离线执行预览",
                "ps.executeBtn": "在本地模型上执行",
                "ps.executeHint": "内置模型会检索语料片段，并用字符 n-gram 续写；它不是云端大模型。",
                "ps.executing": "执行中……",
                "ps.offlineBadge": "离线",
                "ps.notCloud": "本地模型，不是云端大模型",
                "ps.grounded": "有依据的抽取",
                "ps.generation": "N-gram 续写（风格样例）",
                "ps.evidence": "检索到的证据",
                "ps.modelMeta": "模型",
                "ps.latency": "耗时",
                "ps.noExecution": "执行一次，看看离线模型能检索到什么依据。",
                "ps.needPrompt": "请先写下你的需求。",
                "ps.scoredToast": "评分完成。",
                "ps.savedToast": "已保存并重新评分。",
                "ps.answerFailed": "答案保存失败。",
                "ps.startFailed": "会话启动失败。",
                "ps.executeFailed": "执行失败。",
                "ps.exampleLoaded": "示例已填入，点击“开始澄清”。",
                "ps.resultReady": "最终提示词已生成。",
                "ps.patternFromLibrary": "已从模式库带入模式",
                "ps.unknownPattern": "未知模式",
                "ps.patternsTitle": "提示词模式库",
                "ps.patternsSub": "按任务类型整理的提示词骨架，含结构、完整示例与实用建议。",
                "ps.searchPlaceholder": "搜索模式、标签或任务类型……",
                "ps.allCategories": "全部分类",
                "ps.refresh": "刷新",
                "ps.details": "详情",
                "ps.use": "使用该模式",
                "ps.whenToUse": "适用场景",
                "ps.structure": "结构骨架",
                "ps.example": "完整示例",
                "ps.tips": "实用建议",
                "ps.difficulty": "难度",
                "ps.noPatterns": "没有匹配的模式",
                "ps.noPatternsText": "清空搜索词或换一个分类。",
                "ps.patternSelected": "模式已选中，将在教练页自动应用。",
                "ps.patternCount": "个模式",
                "ps.historyTitle": "历史会话",
                "ps.historySub": "每次教练过程都保存在本地，包括回答、最终提示词与分数变化。",
                "ps.searchHistory": "按标题或原始需求搜索……",
                "ps.search": "搜索",
                "ps.filterStatus": "状态",
                "ps.allStatus": "全部状态",
                "ps.doneStatus": "已完成",
                "ps.progressStatus": "进行中",
                "ps.colTitle": "会话",
                "ps.colGoal": "目标",
                "ps.colStatus": "状态",
                "ps.colScores": "分数",
                "ps.colCreated": "创建时间",
                "ps.colActions": "操作",
                "ps.view": "查看",
                "ps.delete": "删除",
                "ps.deleteConfirm": "确定删除该会话及其全部回答？此操作不可恢复。",
                "ps.deleteDone": "会话已删除。",
                "ps.noHistory": "还没有会话",
                "ps.noHistoryText": "去教练页，把一句模糊需求变成高质量提示词。",
                "ps.noAnswers": "还没有记录回答。",
                "ps.vaguePrompt": "原始需求",
                "ps.answers": "澄清回答",
                "ps.finalPrompt": "最终提示词",
                "ps.why": "为什么这样组装",
                "ps.inProgressNote": "该会话尚未完成，请回到教练页回答剩余问题。",
                "ps.questions": "个问题",
                "ps.skipped": "已跳过",
                "ps.methodTitle": "方法与说明",
                "ps.methodSub": "澄清决策树、回归评分器、模板引擎与离线执行预览的实际工作原理。",
                "ps.ridgeTitle": "Ridge 回归质量评分器",
                "ps.ridgeSub": "五个线性模型共享 18 维标准化特征，分别预测总分与四个子分。",
                "ps.ridgeNote": "标签由一套透明的评分规则作用于合成提示词得到，并加入高斯噪声模拟评审分歧。模型学到的是快速近似，而不是人类真值。",
                "ps.ridgeFormula": "闭式解",
                "ps.bandTitle": "质量等级树",
                "ps.bandSub": "CART 决策树把同样的特征映射到四个质量等级，每次预测都有一条可读的判断路径。",
                "ps.bandNote": "决策树与回归使用同一套合成规则；等级边界重叠与标签噪声会限制准确率，因此数值分数仍是主要信号。",
                "ps.trainAccuracy": "训练准确率",
                "ps.labels": "标签",
                "ps.confusion": "混淆矩阵（行=真实）",
                "ps.ngramTitle": "字符 n-gram",
                "ps.ngramSub": "在提示词工程语料上训练的 3-gram 语言模型，只用于离线预览。",
                "ps.treeTitle": "澄清决策树",
                "ps.treeSub": "每个选项都会路由到指定的下一问；分支节点只在对应任务下出现，所有路径最终到达验收问题并终止。",
                "ps.treeStart": "起点",
                "ps.treeMaxSteps": "最大问题数",
                "ps.defaultRoute": "默认路由",
                "ps.templateTitle": "模板引擎",
                "ps.templateSub": "最终提示词由七个命名段落组装而成；每个回答填充一段，跳过的分支使用安全默认值。",
                "ps.templateNote": "提示词语言跟随你原始需求的语言，而不是界面语言。",
                "ps.weightsTitle": "最强特征权重",
                "ps.weightsSub": "标准化后的 Ridge 系数",
                "ps.galleryTitle": "前后对照画廊",
                "ps.gallerySub": "八组模糊请求，以及用同一套七段式模板生成的改进版。",
                "ps.limitsTitle": "局限",
                "ps.readBeforeUse": "使用前请阅读",
                "ps.limit1": "质量分数是基于合成数据与评分规则的估计，不是人类偏好判断。",
                "ps.limit2": "决策树是路由工具，不是生成模型；它只决定下一个问题问什么。",
                "ps.limit3": "离线执行预览使用 TF-IDF/BM25 检索加字符 3-gram，不能像云端大模型那样推理。",
                "ps.limit4": "模板为了离线通用而刻意保持通用；领域专家仍应审查最终提示词。",
                "ps.limit5": "所有内容都在本机运行；不要把密钥或客户隐私粘贴进提示词或日志。",
                "ps.overall": "总分",
                "ps.clarity": "清晰度",
                "ps.specificity": "具体性",
                "ps.constraints": "约束",
                "ps.context": "上下文",
                "ps.r2": "R²",
                "ps.mae": "MAE",
                "ps.rmse": "RMSE",
                "ps.accuracy": "准确率",
                "ps.perplexity": "留出困惑度（平滑）",
                "ps.nodes": "个节点",
                "ps.depth": "深度",
                "ps.samples": "条样本",
                "ps.train": "训练",
                "ps.test": "测试",
                "ps.alpha": "alpha",
                "ps.vocab": "词表",
                "ps.target": "目标",
                "ps.loadFailed": "模型卡片加载失败。",
                "ps.goal.code": "代码",
                "ps.goal.debug": "调试",
                "ps.goal.summarize": "摘要",
                "ps.goal.translate": "翻译",
                "ps.goal.analyze": "分析",
                "ps.goal.roleplay": "角色扮演",
                "ps.goal.extract": "抽取",
                "ps.goal.classify": "分类",
                "ps.goal.brainstorm": "头脑风暴",
                "ps.goal.teach": "教学",
                "ps.goal.transform": "数据转换",
                "ps.goal.evaluate": "评估",
                "ps.goal.write": "写作",
                "ps.goal.other": "其他",
            },
        },
    };
})();
