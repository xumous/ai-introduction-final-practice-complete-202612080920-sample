/* ==========================================================================
   pages.js —— 学术论文阅读助手的业务页面

   页面构成：
   1. Reader：粘贴/上传/载入示例论文，展示双语通俗摘要、核心贡献、方法脉络、
      章节导航、LSA 主题思维导图与证据引用；
   2. Library：本地论文资料库，支持搜索、打开、重命名、删除与导出；
   3. Method map：算法流程、模型卡片、术语表与关于说明。

   平台能力全部通过 window.AIP 访问（shell.js 在运行时创建它），
   因此本文件在加载阶段只定义组件，不提前解构 AIP。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    /* ------------------------------------------------------------------
       0. 跨页面通信与小型格式化工具
       ------------------------------------------------------------------ */

    // ↓ 页面间共享的“待打开论文 ID”；Library 点击 Open 时写入，Reader 监听后加载。
    const bus = window.Vue && window.Vue.reactive ? window.Vue.reactive({openId: 0}) : {openId: 0};

    // ↓ 术语类别 → 中英文名；Method map 的筛选按钮与徽标共用。
    function categoryLabel(category, locale) {
        // ↓ 映射表。
        const map = {
            algorithm: {en: "Algorithm", zh: "算法"},
            model: {en: "Model", zh: "模型"},
            training: {en: "Training", zh: "训练"},
            evaluation: {en: "Evaluation", zh: "评测"},
            data: {en: "Data", zh: "数据"},
            concept: {en: "Concept", zh: "概念"},
        };
        // ↓ 取当前语言，缺失时回退到英文或原值。
        return (map[category] || {en: category, zh: category})[locale] || category;
    }

    // ↓ 证据类型 → 中英文名；Reader 的证据列表使用。
    function evidenceKind(kind, locale) {
        // ↓ 映射。
        const map = {
            contribution: {en: "Contribution", zh: "贡献"},
            method: {en: "Method", zh: "方法"},
            digest: {en: "Digest", zh: "摘要"},
        };
        // ↓ 返回。
        return (map[kind] || {en: kind, zh: kind})[locale] || kind;
    }

    // ↓ 把 0..1 的分数转成百分比文字，避免模板里重复写 Math.round。
    function percent(value) {
        // ↓ 先转数字，NaN 当 0。
        const number = Number(value) || 0;
        // ↓ 四舍五入到整数百分比。
        return Math.round(number * 100) + "%";
    }

    /* ------------------------------------------------------------------
       1. 阅读工作台
       ------------------------------------------------------------------ */
    const ReaderView = {
        // ↓ 组件名：Vue DevTools 中便于定位。
        name: "PaperReaderWorkspace",
        // ↓ 模板：输入区、摘要区、五个标签页。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、说明与新建按钮。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('pr.title') }}</h1>
            <p class="page-sub">{{ t('pr.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="reset">
              <Icon name="plus" :size="15" /> {{ t('pr.newPaper') }}
            </button>
          </div>
        </div>

        <!-- ↓ 未分析状态：左侧输入、右侧说明与快捷入口。 -->
        <div v-if="!analysis" class="split">
          <!-- ↓ 输入卡片。 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('pr.input') }}</div>
              <span class="badge badge-accent">{{ t('pr.offline') }}</span>
            </div>
            <div class="card-body">
              <!-- ↓ 标题与作者：两列布局，窄屏自动变一列。 -->
              <div class="form-row">
                <div class="field">
                  <label class="label">{{ t('pr.paperTitle') }}</label>
                  <input class="input" v-model="title" :placeholder="t('pr.titlePlaceholder')" maxlength="200">
                </div>
                <div class="field">
                  <label class="label">{{ t('pr.authors') }}</label>
                  <input class="input" v-model="authors" :placeholder="t('pr.authorsPlaceholder')" maxlength="200">
                </div>
              </div>
              <!-- ↓ 来源：期刊/会议，选填。 -->
              <div class="field">
                <label class="label">{{ t('pr.venue') }}</label>
                <input class="input" v-model="venue" :placeholder="t('pr.venuePlaceholder')" maxlength="160">
              </div>
              <!-- ↓ 正文输入：支持 Markdown 标题与普通标题。 -->
              <div class="field">
                <label class="label">{{ t('pr.paperText') }}</label>
                <textarea class="textarea" v-model="text" rows="12" spellcheck="false" :placeholder="t('pr.paperPlaceholder')"></textarea>
                <div class="hint">{{ t('pr.textHint') }}</div>
              </div>
              <!-- ↓ 上传区：按钮触发隐藏的文件选择框。 -->
              <div class="row between" style="flex-wrap:wrap;gap:8px;">
                <div class="row" style="gap:8px;flex-wrap:wrap;">
                  <button class="btn btn-ghost" :disabled="uploading || loading" @click="pickFile">
                    <span v-if="uploading" class="btn-spinner"></span>
                    <Icon v-else name="upload" :size="15" />
                    <span>{{ t('pr.upload') }}</span>
                  </button>
                  <!-- ↓ 隐藏文件输入：点击后由 pickFile 触发。 -->
                  <input ref="file" type="file" accept=".txt,.md,.log" style="display:none" @change="onFileChange">
                  <!-- ↓ 已上传文件徽标与移除按钮。 -->
                  <span v-if="uploadedName" class="chip">
                    <Icon name="file" :size="13" />
                    <span>{{ uploadedName }}</span>
                    <button class="icon-btn" style="width:18px;height:18px;" :title="t('pr.removeFile')" @click="removeFile"><Icon name="x" :size="12" /></button>
                  </span>
                </div>
                <span class="faint small">{{ t('pr.uploadHint') }}</span>
              </div>
              <!-- ↓ 示例论文：一键加载并分析。 -->
              <div class="divider"></div>
              <div class="label">{{ t('pr.samples') }}</div>
              <div class="row" style="flex-wrap:wrap;gap:6px;margin-top:6px;">
                <button v-for="sample in samples" :key="sample.key" class="chip" :disabled="loading" :title="sample.abstract" @click="loadSample(sample)">
                  <Icon name="book" :size="13" />
                  <span>{{ sample.title }}</span>
                </button>
                <span v-if="samples.length === 0" class="faint small">{{ t('pr.samplesLoading') }}</span>
              </div>
              <!-- ↓ 错误状态：上传失败、分析失败都会显示在这里。 -->
              <p v-if="error" class="hint" style="color:var(--danger);margin-top:10px;">{{ t('pr.errorPrefix') }}{{ error }}</p>
              <!-- ↓ 操作行：隐私说明与分析按钮。 -->
              <div class="row between mt-16" style="gap:10px;flex-wrap:wrap;">
                <span class="hint">{{ t('pr.privacy') }}</span>
                <button class="btn btn-primary" :disabled="loading || uploading" @click="analyze">
                  <span v-if="loading" class="btn-spinner"></span>
                  <Icon v-else name="spark" :size="15" />
                  <span>{{ loading ? t('pr.analyzing') : t('pr.analyze') }}</span>
                </button>
              </div>
            </div>
          </section>

          <!-- ↓ 右侧说明与快捷入口。 -->
          <div class="stack">
            <!-- ↓ 分析流程说明。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('pr.whatYouGet') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                  <li>{{ t('pr.step1') }}</li>
                  <li>{{ t('pr.step2') }}</li>
                  <li>{{ t('pr.step3') }}</li>
                  <li>{{ t('pr.step4') }}</li>
                  <li>{{ t('pr.step5') }}</li>
                </ol>
              </div>
            </section>
            <!-- ↓ 最近论文：从资料库取前四条，点击直接打开。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.recent') }}</div>
                <button class="btn btn-sm btn-ghost" @click="loadRecent"><Icon name="refresh" :size="13" /> {{ t('common.refresh') }}</button>
              </div>
              <div class="card-body">
                <div v-if="recent.length === 0" class="muted small">{{ t('pr.noRecent') }}</div>
                <div v-else class="stack" style="gap:6px;">
                  <button v-for="item in recent" :key="item.id" class="nav-item" style="background:var(--surface-2);color:var(--muted);" @click="openPaper(item.id)">
                    <Icon name="file" :size="15" />
                    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ item.title }}</span>
                  </button>
                </div>
              </div>
            </section>
            <!-- ↓ 空状态说明：解释输入要求。 -->
            <section class="card">
              <div class="card-body">
                <div class="empty" style="padding:20px 10px;">
                  <div class="empty-icon" style="width:52px;height:52px;"><Icon name="spark" :size="24" /></div>
                  <div class="empty-title">{{ t('pr.emptyTitle') }}</div>
                  <div class="empty-text">{{ t('pr.emptyText') }}</div>
                </div>
              </div>
            </section>
          </div>
        </div>

        <!-- ↓ 已分析状态：摘要英雄区 + 标签页。 -->
        <template v-else>
          <!-- ↓ 分析后的错误提示（例如从资料库打开论文失败）。 -->
          <p v-if="error" class="hint" style="color:var(--danger);margin-bottom:10px;">{{ t('pr.errorPrefix') }}{{ error }}</p>
          <!-- ↓ 摘要英雄区。 -->
          <section class="card">
            <div class="card-body">
              <div class="between" style="align-items:flex-start;gap:16px;flex-wrap:wrap;">
                <div style="min-width:0;flex:1;">
                  <span class="badge badge-success">{{ t('pr.analyzed') }}</span>
                  <h2 style="margin:8px 0 4px;font-size:20px;line-height:1.35;">{{ analysis.title }}</h2>
                  <div class="muted small">{{ analysis.authors || '—' }}<span v-if="analysis.venue"> · {{ analysis.venue }}</span></div>
                  <!-- ↓ 统计徽标。 -->
                  <div class="row" style="gap:6px;flex-wrap:wrap;margin-top:8px;">
                    <span class="chip">{{ analysis.stats.words }} {{ t('pr.words') }}</span>
                    <span class="chip">{{ analysis.stats.sections }} {{ t('pr.sections') }}</span>
                    <span class="chip">{{ analysis.stats.reading_minutes }} {{ t('pr.minutes') }}</span>
                    <span class="chip">{{ t('pr.confidence') }} {{ percent(analysis.confidence) }}</span>
                  </div>
                </div>
                <!-- ↓ 摘要操作按钮。 -->
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <button class="btn btn-sm btn-ghost" @click="copySummary"><Icon name="copy" :size="14" /> {{ t('pr.copySummary') }}</button>
                  <button class="btn btn-sm btn-ghost" :disabled="exporting" @click="exportPaper">
                    <span v-if="exporting" class="btn-spinner"></span>
                    <Icon v-else name="download" :size="14" />
                    <span>{{ t('pr.export') }}</span>
                  </button>
                  <button class="btn btn-sm btn-primary" @click="reset"><Icon name="plus" :size="14" /> {{ t('pr.newPaper') }}</button>
                </div>
              </div>
              <div class="divider"></div>
              <!-- ↓ 中英双语 TL;DR。 -->
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('pr.tldrEn') }}</div>
                  <ul class="muted small" style="padding-left:18px;margin:6px 0 0;line-height:1.75;">
                    <li v-for="(item, i) in analysis.digest.tldr_en" :key="'en' + i">{{ item }}</li>
                  </ul>
                </div>
                <div>
                  <div class="label">{{ t('pr.tldrZh') }}</div>
                  <ul class="muted small" style="padding-left:18px;margin:6px 0 0;line-height:1.75;">
                    <li v-for="(item, i) in analysis.digest.tldr_zh" :key="'zh' + i">{{ item }}</li>
                  </ul>
                </div>
              </div>
              <!-- ↓ 通俗开头：英文为抽取式，中文为模板化意译。 -->
              <div class="grid grid-2 mt-16">
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="label">{{ t('pr.plainEn') }}</div>
                    <p class="small" style="margin:6px 0 0;line-height:1.7;">{{ analysis.digest.plain_en }}</p>
                  </div>
                </div>
                <div class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="label">{{ t('pr.plainZh') }}</div>
                    <p class="small" style="margin:6px 0 0;line-height:1.7;">{{ analysis.digest.plain_zh }}</p>
                  </div>
                </div>
              </div>
              <p class="hint mt-8">{{ locale === 'zh' ? analysis.digest.note_zh : analysis.digest.note }}</p>
            </div>
          </section>

          <!-- ↓ 标签页按钮组：五个视图共享同一份分析结果。 -->
          <div class="row" style="gap:6px;flex-wrap:wrap;margin:16px 0 0;">
            <button v-for="tab in tabs" :key="tab.key" class="btn btn-sm" :class="activeTab === tab.key ? 'btn-primary' : 'btn-ghost'" @click="setTab(tab.key)">
              <Icon :name="tab.icon" :size="14" /> <span>{{ t(tab.label) }}</span>
            </button>
          </div>

          <!-- ↓ 标签页一：双语摘要与术语解释。 -->
          <div v-if="activeTab === 'digest'" class="stack mt-16">
            <div class="grid grid-2">
              <section v-for="item in analysis.digest.sections" :key="item.section_key" class="card">
                <div class="card-head">
                  <div class="card-title">{{ item.section_title }}<span class="faint small"> · {{ item.section_title_zh }}</span></div>
                  <button class="btn btn-sm btn-ghost" @click="jumpToSection(item.section_key)">{{ t('pr.jump') }}</button>
                </div>
                <div class="card-body">
                  <!-- ↓ 置信度条。 -->
                  <div class="row between" style="gap:8px;">
                    <span class="badge badge-accent">{{ locale === 'zh' ? item.section_title_zh : item.role }}</span>
                    <span class="faint small">{{ t('pr.confidence') }} {{ percent(item.confidence) }}</span>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(item.confidence), background: 'var(--accent)' }"></div></div>
                  <!-- ↓ 英文抽取摘要。 -->
                  <div class="label mt-16">{{ t('pr.summaryEn') }}</div>
                  <p class="small" style="margin:4px 0 0;line-height:1.7;">{{ item.summary_en }}</p>
                  <!-- ↓ 中英通俗解读。 -->
                  <div class="label mt-16">{{ t('pr.plainRead') }}</div>
                  <p class="small muted" style="margin:4px 0 0;line-height:1.7;">{{ item.plain_en }}</p>
                  <p class="small muted" style="margin:4px 0 0;line-height:1.7;">{{ item.plain_zh }}</p>
                  <!-- ↓ 证据引用。 -->
                  <div class="label mt-16">{{ t('pr.evidenceQuote') }}</div>
                  <p class="small faint" style="margin:4px 0 0;line-height:1.7;border-left:2px solid var(--line);padding-left:10px;">{{ item.evidence }}</p>
                  <!-- ↓ 关键词。 -->
                  <div class="row" style="flex-wrap:wrap;gap:4px;margin-top:10px;">
                    <span v-for="term in item.keywords" :key="term" class="chip">{{ term }}</span>
                  </div>
                </div>
              </section>
            </div>
            <!-- ↓ 背景知识/术语解释。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.definitions') }}</div>
                <span class="badge">{{ t('pr.fromCorpus') }}</span>
              </div>
              <div class="card-body">
                <div v-if="analysis.definitions.length === 0" class="muted small">{{ t('pr.noDefinitions') }}</div>
                <div v-else class="grid grid-2">
                  <div v-for="(item, i) in analysis.definitions" :key="'def' + i" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="row between">
                        <span class="strong small">{{ item.term }}<span v-if="item.term_zh" class="faint"> / {{ item.term_zh }}</span></span>
                        <span class="badge badge-accent">{{ item.source }}</span>
                      </div>
                      <p class="small muted" style="margin:6px 0 0;line-height:1.7;">{{ locale === 'zh' ? item.plain_zh : item.plain_en }}</p>
                    </div>
                  </div>
                </div>
              </div>
            </section>
            <!-- ↓ 模型卡片：解释本次分析用了哪些算法。 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('pr.modelCard') }}</div></div>
              <div class="card-body">
                <div class="grid grid-2">
                  <div>
                    <div class="kv"><span class="faint">{{ t('pr.keywordMethod') }}</span><span class="mono small">{{ analysis.model.keyword_method }}</span></div>
                    <div class="kv"><span class="faint">{{ t('pr.themeMethod') }}</span><span class="mono small">{{ analysis.model.theme_method }}</span></div>
                    <div class="kv"><span class="faint">{{ t('pr.sentenceMethod') }}</span><span class="mono small">{{ analysis.model.sentence_method }}</span></div>
                  </div>
                  <div>
                    <div class="kv"><span class="faint">{{ t('pr.lsaComponents') }}</span><span class="mono">{{ analysis.model.lsa_components }}</span></div>
                    <div class="kv"><span class="faint">{{ t('pr.lsaExplained') }}</span><span class="mono">{{ percent(analysis.model.lsa_explained) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('pr.ngram') }}</span><span class="mono">{{ analysis.model.ngram_perplexity }}</span></div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 标签页二：章节导航与原文。 -->
          <div v-if="activeTab === 'sections'" class="split mt-16">
            <!-- ↓ 左侧章节列表。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.sectionNav') }}</div>
                <span class="badge">{{ analysis.sections.length }}</span>
              </div>
              <div class="card-body flush" style="max-height:620px;overflow-y:auto;">
                <div class="stack" style="gap:4px;padding:8px;">
                  <button v-for="(section, index) in analysis.sections" :key="section.key" class="nav-item" :class="{ active: section.key === activeSectionKey }" style="text-align:left;" @click="selectSection(section.key)">
                    <span class="badge" style="min-width:24px;justify-content:center;">{{ index + 1 }}</span>
                    <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ section.title }}</span>
                    <span class="faint small">{{ section.words }}</span>
                  </button>
                </div>
              </div>
            </section>
            <!-- ↓ 右侧章节详情。 -->
            <section class="card" ref="sectionDetail">
              <template v-if="currentSection">
                <div class="card-head">
                  <div class="card-title">{{ currentSection.title }}</div>
                  <div class="row" style="gap:6px;flex-wrap:wrap;">
                    <span class="badge badge-accent">{{ currentSection.role_zh }}</span>
                    <span v-if="currentSection.theme" class="badge">{{ currentSection.theme }}</span>
                  </div>
                </div>
                <div class="card-body">
                  <!-- ↓ 角色说明。 -->
                  <p class="muted small" style="margin:0 0 10px;">{{ locale === 'zh' ? currentSection.role_desc_zh : currentSection.role_desc_en }}</p>
                  <!-- ↓ 关键词。 -->
                  <div class="label">{{ t('pr.keywords') }}</div>
                  <div class="row" style="flex-wrap:wrap;gap:4px;margin-top:4px;">
                    <span v-for="item in currentSection.keywords" :key="item.term" class="chip">{{ item.term }}<span v-if="item.zh" class="faint"> / {{ item.zh }}</span></span>
                    <span v-if="currentSection.keywords.length === 0" class="faint small">{{ t('pr.noKeywords') }}</span>
                  </div>
                  <!-- ↓ 该章节的双语摘要（若存在）。 -->
                  <template v-if="sectionDigest">
                    <div class="label mt-16">{{ t('pr.summaryEn') }}</div>
                    <p class="small" style="margin:4px 0 0;line-height:1.7;">{{ sectionDigest.summary_en }}</p>
                    <p class="small muted" style="margin:4px 0 0;line-height:1.7;">{{ sectionDigest.plain_zh }}</p>
                  </template>
                  <!-- ↓ 原文。 -->
                  <div class="row between mt-16">
                    <div class="label" style="margin:0;">{{ t('pr.fullText') }}</div>
                    <button class="btn btn-sm btn-ghost" @click="copySection"><Icon name="copy" :size="13" /> {{ t('pr.copySection') }}</button>
                  </div>
                  <pre class="code" style="max-height:380px;overflow:auto;white-space:pre-wrap;margin-top:6px;">{{ currentSection.text }}</pre>
                </div>
              </template>
              <div v-else class="empty" style="padding:40px 20px;">
                <div class="empty-title">{{ t('pr.emptyTitle') }}</div>
                <div class="empty-text">{{ t('pr.sectionEmptyText') }}</div>
              </div>
            </section>
          </div>

          <!-- ↓ 标签页三：思维导图。 -->
          <div v-if="activeTab === 'mindmap'" class="split mt-16">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.mindmap') }}</div>
                <span class="badge badge-accent">{{ t('pr.mindmapHint') }}</span>
              </div>
              <div class="card-body">
                <div ref="map" class="chart lg" style="height:480px;"></div>
              </div>
            </section>
            <div class="stack">
              <!-- ↓ 节点详情。 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('pr.nodeDetail') }}</div></div>
                <div class="card-body">
                  <div v-if="!selectedNode" class="muted small">{{ t('pr.selectNode') }}</div>
                  <template v-else>
                    <div class="strong">{{ selectedNode.label_en }}</div>
                    <div class="faint small">{{ selectedNode.label_zh }}</div>
                    <p class="small muted mt-8" style="line-height:1.7;">{{ locale === 'zh' ? selectedNode.desc_zh : selectedNode.desc_en }}</p>
                    <p v-if="selectedNode.quote" class="small faint" style="border-left:2px solid var(--line);padding-left:10px;line-height:1.7;">{{ selectedNode.quote }}</p>
                    <button v-if="selectedNode.section_key" class="btn btn-sm btn-ghost mt-8" @click="jumpToSection(selectedNode.section_key)">{{ t('pr.jumpTo') }}</button>
                  </template>
                </div>
              </section>
              <!-- ↓ 主题列表。 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('pr.themes') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:8px;">
                    <button v-for="theme in analysis.themes" :key="theme.id" class="nav-item" style="background:var(--surface-2);color:var(--muted);text-align:left;" @click="openTheme(theme)">
                      <span class="badge badge-accent">{{ theme.id }}</span>
                      <span style="flex:1;">{{ locale === 'zh' ? theme.label_zh : theme.label_en }}</span>
                      <span class="faint small">{{ percent(theme.explained) }}</span>
                    </button>
                  </div>
                </div>
              </section>
            </div>
          </div>

          <!-- ↓ 标签页四：核心贡献与方法脉络。 -->
          <div v-if="activeTab === 'methods'" class="stack mt-16">
            <!-- ↓ 贡献。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.contributions') }}</div>
                <span class="badge badge-accent">{{ t('pr.contributionHint') }}</span>
              </div>
              <div class="card-body">
                <div v-if="analysis.contributions.length === 0" class="muted small">{{ t('pr.noContributions') }}</div>
                <div v-else class="stack">
                  <div v-for="item in analysis.contributions" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="row between" style="gap:8px;flex-wrap:wrap;">
                        <span class="badge badge-accent">{{ item.id }} · {{ item.cue }}</span>
                        <span class="faint small">{{ t('pr.confidence') }} {{ percent(item.confidence) }}</span>
                      </div>
                      <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(item.confidence), background: 'var(--accent)' }"></div></div>
                      <p class="small mt-8" style="margin-bottom:0;line-height:1.75;">{{ item.text }}</p>
                      <div class="row between mt-8">
                        <span class="faint small">{{ item.section_title }}</span>
                        <button class="btn btn-sm btn-ghost" @click="jumpToSection(item.section_key)">{{ t('pr.jump') }}</button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
            <!-- ↓ 方法阶段。 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.method') }}</div>
                <span class="badge">{{ analysis.method.step_count }} {{ t('pr.steps') }}</span>
              </div>
              <div class="card-body">
                <p class="small muted" style="margin:0 0 6px;line-height:1.7;">{{ analysis.method.summary_zh }}</p>
                <p class="small muted" style="margin:0 0 12px;line-height:1.7;">{{ analysis.method.summary_en }}</p>
                <div class="stack">
                  <div v-for="stage in analysis.method.stages" :key="stage.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="row between">
                        <span class="strong small">{{ stage.label_en }} / {{ stage.label_zh }}</span>
                        <span class="badge">{{ stage.steps.length }} {{ t('pr.steps') }}</span>
                      </div>
                      <div class="stack mt-8" style="gap:8px;">
                        <div v-for="(step, i) in stage.steps" :key="stage.key + i" style="border-left:2px solid var(--line);padding-left:10px;">
                          <p class="small" style="margin:0;line-height:1.7;">{{ step.text }}</p>
                          <div class="row between mt-8">
                            <span class="faint small">{{ step.section_title }} · {{ percent(step.confidence) }}</span>
                            <button class="btn btn-sm btn-ghost" @click="jumpToSection(step.section_key)">{{ t('pr.jump') }}</button>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 标签页五：证据引用。 -->
          <div v-if="activeTab === 'evidence'" class="stack mt-16">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('pr.evidence') }}</div>
                <span class="badge badge-accent">{{ t('pr.evidenceHint') }}</span>
              </div>
              <div class="card-body">
                <div v-if="analysis.evidence.length === 0" class="muted small">{{ t('pr.noEvidence') }}</div>
                <div v-else class="stack">
                  <div v-for="item in analysis.evidence" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="row between" style="gap:8px;flex-wrap:wrap;">
                        <span class="badge" :class="item.kind === 'contribution' ? 'badge-accent' : ''">{{ evidenceKind(item.kind, locale) }}</span>
                        <span class="faint small">{{ percent(item.confidence) }}</span>
                      </div>
                      <p class="small mt-8" style="margin-bottom:0;line-height:1.75;">{{ item.text }}</p>
                      <div class="row between mt-8">
                        <span class="faint small">{{ item.section_title }}</span>
                        <button class="btn btn-sm btn-ghost" @click="jumpToSection(item.section_key)">{{ t('pr.jump') }}</button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>
        </template>
      </div>
    `,
        // ↓ 组件状态。
        data() {
            return {
                // ↓ 平台 API 引用：模板中也可直接使用 AIP。
                AIP: window.AIP,
                // ↓ 输入字段。
                title: "",
                authors: "",
                venue: "",
                text: "",
                // ↓ 上传文件的服务端存储名与原始名。
                storedName: "",
                uploadedName: "",
                // ↓ 上传中状态。
                uploading: false,
                // ↓ 分析中状态。
                loading: false,
                // ↓ 错误信息。
                error: "",
                // ↓ 示例论文列表。
                samples: [],
                // ↓ 分析结果。
                analysis: null,
                // ↓ 当前标签页。
                activeTab: "digest",
                // ↓ 当前章节 key。
                activeSectionKey: "",
                // ↓ 思维导图选中的节点。
                selectedNode: null,
                // ↓ 最近论文。
                recent: [],
                // ↓ 导出中状态。
                exporting: false,
                // ↓ ECharts 实例。
                chart: null,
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
            // ↓ 五个标签页的元信息。
            tabs() {
                return [
                    {key: "digest", icon: "book", label: "pr.tabDigest"},
                    {key: "sections", icon: "file", label: "pr.tabSections"},
                    {key: "mindmap", icon: "spark", label: "pr.tabMindmap"},
                    {key: "methods", icon: "activity", label: "pr.tabMethods"},
                    {key: "evidence", icon: "shield", label: "pr.tabEvidence"},
                ];
            },
            // ↓ 当前章节对象。
            currentSection() {
                // ↓ 没有分析时返回 null。
                if (!this.analysis) return null;
                // ↓ 按 key 查找。
                return this.analysis.sections.find((item) => item.key === this.activeSectionKey) || this.analysis.sections[0] || null;
            },
            // ↓ 当前章节的双语摘要。
            sectionDigest() {
                // ↓ 没有分析时返回 null。
                if (!this.analysis) return null;
                // ↓ 在摘要章节中查找。
                return this.analysis.digest.sections.find((item) => item.section_key === this.activeSectionKey) || null;
            },
            // ↓ 监听跨页面传来的论文 ID。
            busOpenId() {
                return bus.openId;
            },
        },
        // ↓ 监听资料库的“打开”请求。
        watch: {
            // ↓ ID 变化时加载论文并清空信号。
            busOpenId(value) {
                // ↓ 0 表示没有请求。
                if (!value) return;
                // ↓ 先清空，防止重复加载。
                bus.openId = 0;
                // ↓ 加载指定论文。
                this.openPaper(value);
            },
        },
        // ↓ 挂载：加载示例、最近论文，并处理跨页请求。
        mounted() {
            // ↓ 拉取示例列表。
            this.loadSamples();
            // ↓ 拉取最近论文。
            this.loadRecent();
            // ↓ 如果 Library 已经设置了待打开 ID，立即加载。
            if (bus.openId) {
                // ↓ 取出 ID。
                const id = bus.openId;
                // ↓ 清空信号。
                bus.openId = 0;
                // ↓ 加载。
                this.openPaper(id);
            }
        },
        // ↓ 卸载：销毁图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 有实例则销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 把 AIP.fmtDate 暴露给模板使用。
            fmtDate() {
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 百分比格式化。
            percent: percent,
            // ↓ 证据类型翻译。
            evidenceKind: evidenceKind,
            // ↓ 加载示例列表。
            async loadSamples() {
                // ↓ 请求。
                try {
                    // ↓ GET 示例。
                    const data = await window.AIP.api.get("/api/domain/samples");
                    // ↓ 保存。
                    this.samples = data.items || [];
                } catch (err) {
                    // ↓ 示例失败不阻塞主流程，只记录提示。
                    this.error = err.message;
                }
            },
            // ↓ 加载最近论文。
            async loadRecent() {
                // ↓ 请求。
                try {
                    // ↓ 取论文库。
                    const data = await window.AIP.api.get("/api/domain/papers");
                    // ↓ 只取前四条。
                    this.recent = (data.items || []).slice(0, 4);
                } catch (err) {
                    // ↓ 安静失败：最近列表不是核心功能。
                    this.recent = [];
                }
            },
            // ↓ 触发隐藏的文件选择框。
            pickFile() {
                // ↓ 取 ref。
                const input = this.$refs.file;
                // ↓ 存在则点击。
                if (input) input.click();
            },
            // ↓ 文件选择变化：上传到平台，再由服务端读取。
            async onFileChange(event) {
                // ↓ 取文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 重置 input，允许重复选择同一个文件。
                event.target.value = "";
                // ↓ 没有文件直接返回。
                if (!file) return;
                // ↓ 允许的扩展名。
                const allowed = [".txt", ".md", ".log"];
                // ↓ 取扩展名。
                const dot = file.name.lastIndexOf(".");
                // ↓ 扩展名文本。
                const ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : "";
                // ↓ 类型不在白名单：提示并返回。
                if (allowed.indexOf(ext) < 0) {
                    // ↓ 错误提示。
                    window.AIP.toast(window.AIP.t("pr.badFile"), "error");
                    // ↓ 返回。
                    return;
                }
                // ↓ 上传中。
                this.uploading = true;
                // ↓ 清空旧错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 调用平台上传接口。
                    const data = await window.AIP.api.upload(file);
                    // ↓ 保存存储名。
                    this.storedName = data.stored_name;
                    // ↓ 保存原始名。
                    this.uploadedName = data.original_name || file.name;
                    // ↓ 标题为空时用文件名生成。
                    if (!this.title.trim()) {
                        // ↓ 去掉扩展名并替换分隔符。
                        this.title = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 200);
                    }
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("pr.uploadedToast"), "success");
                } catch (err) {
                    // ↓ 显示错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束上传状态。
                    this.uploading = false;
                }
            },
            // ↓ 移除已上传文件。
            removeFile() {
                // ↓ 清空存储名。
                this.storedName = "";
                // ↓ 清空原始名。
                this.uploadedName = "";
            },
            // ↓ 载入示例：直接让服务端分析内置全文。
            async loadSample(sample) {
                // ↓ 防止重复点击。
                if (this.loading) return;
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 提交 sample_key。
                    const data = await window.AIP.api.post("/api/domain/papers", {
                        sample_key: sample.key,
                        locale: window.AIP.state.locale,
                    });
                    // ↓ 应用分析结果。
                    this.applyAnalysis(data.analysis);
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("pr.analyzed"), "success");
                    // ↓ 刷新最近列表。
                    this.loadRecent();
                } catch (err) {
                    // ↓ 显示错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 提交分析：支持文本或上传文件。
            async analyze() {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 至少要有正文或文件。
                if (!this.text.trim() && !this.storedName) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("pr.needText"), "error");
                    // ↓ 返回。
                    return;
                }
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 提交所有字段。
                    const data = await window.AIP.api.post("/api/domain/papers", {
                        title: this.title,
                        authors: this.authors,
                        venue: this.venue,
                        text: this.text,
                        stored_name: this.storedName,
                        locale: window.AIP.state.locale,
                    });
                    // ↓ 应用结果。
                    this.applyAnalysis(data.analysis);
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("pr.analyzed"), "success");
                    // ↓ 刷新最近列表。
                    this.loadRecent();
                } catch (err) {
                    // ↓ 显示错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 应用分析结果：统一重置标签页与选中状态。
            applyAnalysis(analysis) {
                // ↓ 保存结果。
                this.analysis = analysis || null;
                // ↓ 默认显示摘要页。
                this.activeTab = "digest";
                // ↓ 默认选中第一章。
                this.activeSectionKey = analysis && analysis.sections.length ? analysis.sections[0].key : "";
                // ↓ 清空节点。
                this.selectedNode = null;
                // ↓ 若已有图表则销毁，等待下一次渲染。
                if (this.chart) {
                    // ↓ 销毁。
                    this.chart.dispose();
                    // ↓ 置空。
                    this.chart = null;
                }
                // ↓ 把标题写回输入框，方便用户知道当前对象。
                if (analysis) {
                    // ↓ 标题。
                    this.title = analysis.title || this.title;
                    // ↓ 作者。
                    this.authors = analysis.authors || this.authors;
                    // ↓ 来源。
                    this.venue = analysis.venue || this.venue;
                }
            },
            // ↓ 从资料库打开论文。
            async openPaper(id) {
                // ↓ 开始加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 详情。
                    const data = await window.AIP.api.get("/api/domain/papers/" + id);
                    // ↓ 应用。
                    this.applyAnalysis(data.analysis);
                    // ↓ 清空上传状态。
                    this.storedName = "";
                    // ↓ 清空文件名。
                    this.uploadedName = "";
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("pr.opened"), "success");
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 重置到新建论文状态。
            reset() {
                // ↓ 清空分析。
                this.analysis = null;
                // ↓ 清空输入。
                this.title = "";
                // ↓ 作者。
                this.authors = "";
                // ↓ 来源。
                this.venue = "";
                // ↓ 正文。
                this.text = "";
                // ↓ 清空文件。
                this.storedName = "";
                // ↓ 清空文件名。
                this.uploadedName = "";
                // ↓ 清空错误。
                this.error = "";
                // ↓ 重置标签页。
                this.activeTab = "digest";
                // ↓ 清空章节。
                this.activeSectionKey = "";
                // ↓ 清空节点。
                this.selectedNode = null;
                // ↓ 销毁图表。
                if (this.chart) {
                    // ↓ 销毁。
                    this.chart.dispose();
                    // ↓ 置空。
                    this.chart = null;
                }
                // ↓ 刷新最近列表。
                this.loadRecent();
            },
            // ↓ 切换标签页；思维导图需要等 DOM 显示后再渲染。
            setTab(tab) {
                // ↓ 记录。
                this.activeTab = tab;
                // ↓ 若切到思维导图，下一帧渲染。
                if (tab === "mindmap") this.$nextTick(this.renderMindmap);
            },
            // ↓ 选择章节。
            selectSection(key) {
                // ↓ 记录 key。
                this.activeSectionKey = key;
                // ↓ 保证在章节标签页。
                this.activeTab = "sections";
                // ↓ 滚动到详情。
                this.$nextTick(() => {
                    // ↓ 取元素。
                    const el = this.$refs.sectionDetail;
                    // ↓ 支持 scrollIntoView 时滚动。
                    if (el && el.scrollIntoView) el.scrollIntoView({behavior: "smooth", block: "start"});
                });
            },
            // ↓ 从其它标签跳到某章节。
            jumpToSection(key) {
                // ↓ 没有 key 直接返回。
                if (!key) return;
                // ↓ 复用选择逻辑。
                this.selectSection(key);
            },
            // ↓ 打开某个主题的第一节。
            openTheme(theme) {
                // ↓ 主题没有章节时返回。
                if (!theme || !theme.sections || !theme.sections.length) return;
                // ↓ 跳到第一节。
                this.jumpToSection(theme.sections[0]);
            },
            // ↓ 复制当前章节原文。
            copySection() {
                // ↓ 没有章节返回。
                if (!this.currentSection) return;
                // ↓ 调用平台复制（内部会提示“已复制”）。
                window.AIP.copy(this.currentSection.text);
            },
            // ↓ 生成可复制的摘要文本。
            summaryText() {
                // ↓ 取分析。
                const a = this.analysis;
                // ↓ 空保护。
                if (!a) return "";
                // ↓ 行列表。
                const lines = [];
                // ↓ 标题。
                lines.push(a.title);
                // ↓ 作者。
                if (a.authors) lines.push(a.authors);
                // ↓ 来源。
                if (a.venue) lines.push(a.venue);
                // ↓ 空行。
                lines.push("");
                // ↓ 英文 TL;DR。
                lines.push("TL;DR (English)");
                // ↓ 逐条。
                (a.digest.tldr_en || []).forEach((item) => lines.push("- " + item));
                // ↓ 空行。
                lines.push("");
                // ↓ 中文摘要。
                lines.push("通俗摘要（中文）");
                // ↓ 逐条。
                (a.digest.tldr_zh || []).forEach((item) => lines.push("- " + item));
                // ↓ 空行。
                lines.push("");
                // ↓ 贡献。
                lines.push("Core contributions");
                // ↓ 逐条。
                (a.contributions || []).forEach((item) => lines.push("- [" + percent(item.confidence) + "] " + item.text + " (" + item.section_title + ")"));
                // ↓ 空行。
                lines.push("");
                // ↓ 方法。
                lines.push("Method pipeline");
                // ↓ 逐阶段。
                (a.method.stages || []).forEach((stage) => {
                    // ↓ 阶段标题。
                    lines.push("## " + stage.label_en + " / " + stage.label_zh);
                    // ↓ 步骤。
                    stage.steps.forEach((step) => lines.push("- " + step.text));
                });
                // ↓ 空行。
                lines.push("");
                // ↓ 说明。
                lines.push("Generated offline by Academic Paper Reader. Check the evidence quotes before citing.");
                // ↓ 拼接。
                return lines.join("\n");
            },
            // ↓ 复制摘要。
            copySummary() {
                // ↓ 有内容才复制。
                if (this.analysis) window.AIP.copy(this.summaryText());
            },
            // ↓ 导出 Markdown。
            async exportPaper() {
                // ↓ 没有分析返回。
                if (!this.analysis || !this.analysis.id) return;
                // ↓ 导出中。
                this.exporting = true;
                // ↓ 请求。
                try {
                    // ↓ 调用平台下载。
                    await window.AIP.api.download("/api/domain/papers/" + this.analysis.id + "/export", "paper-analysis.md");
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("pr.exported"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.exporting = false;
                }
            },
            // ↓ 渲染思维导图。
            renderMindmap() {
                // ↓ 元素或分析缺失时返回。
                if (!this.analysis || !this.$refs.map) return;
                // ↓ 节点。
                const nodes = this.analysis.mindmap.nodes || [];
                // ↓ 边。
                const edges = this.analysis.mindmap.edges || [];
                // ↓ 当前语言。
                const locale = this.locale;
                // ↓ 分类：纸张/主题/概念。
                const categories = [
                    {name: locale === "zh" ? "论文" : "Paper"},
                    {name: locale === "zh" ? "主题" : "Theme"},
                    {name: locale === "zh" ? "概念" : "Concept"},
                ];
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 节点数据。
                const data = nodes.map((node) => {
                    // ↓ 分类索引。
                    const category = node.kind === "paper" ? 0 : (node.kind === "theme" ? 1 : 2);
                    // ↓ 名称。
                    const name = locale === "zh" ? (node.label_zh || node.label_en) : (node.label_en || node.label_zh);
                    // ↓ 返回 ECharts 节点。
                    return {
                        id: node.id,
                        name: name,
                        category: category,
                        symbolSize: node.size || 24,
                        itemStyle: {color: category === 0 ? accent : (category === 1 ? "#0EA5A4" : "#94A3B8")},
                        raw: node,
                    };
                });
                // ↓ 边数据。
                const links = edges.map((edge) => ({
                    source: edge.source,
                    target: edge.target,
                    value: edge.relation,
                }));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {
                        formatter: (params) => {
                            // ↓ 只显示节点提示。
                            if (params.dataType !== "node") return params.data.value || "";
                            // ↓ 描述。
                            const raw = params.data.raw || {};
                            // ↓ 拼接名称与描述。
                            return "<b>" + raw.label_en + "</b><br/>" + (locale === "zh" ? raw.label_zh : raw.label_en) + "<br/>" + (locale === "zh" ? (raw.desc_zh || "") : (raw.desc_en || ""));
                        },
                    },
                    legend: [{data: categories.map((item) => item.name), bottom: 0, textStyle: {fontSize: 11}}],
                    series: [{
                        type: "graph",
                        layout: "force",
                        roam: true,
                        draggable: true,
                        categories: categories,
                        data: data,
                        links: links,
                        label: {show: true, fontSize: 10, color: "#64748B"},
                        force: {repulsion: 260, edgeLength: [70, 150], gravity: 0.08},
                        lineStyle: {color: "source", curveness: 0.12, opacity: 0.45, width: 1.2},
                        emphasis: {focus: "adjacency", lineStyle: {width: 2.2}},
                    }],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.map, option);
                // ↓ 点击节点回填详情。
                if (this.chart) {
                    // ↓ 绑定事件。
                    this.chart.on("click", (params) => {
                        // ↓ 只处理节点。
                        if (params.dataType !== "node") return;
                        // ↓ 找原始节点。
                        const raw = nodes.find((node) => node.id === params.data.id);
                        // ↓ 保存。
                        this.selectedNode = raw || null;
                    });
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       2. 论文资料库
       ------------------------------------------------------------------ */
    const LibraryView = {
        // ↓ 组件名。
        name: "PaperReaderLibrary",
        // ↓ 模板：统计卡、搜索、表格、编辑弹窗。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('pr.library') }}</h1>
            <p class="page-sub">{{ t('pr.librarySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-primary" @click="createNew"><Icon name="plus" :size="15" /> {{ t('pr.newPaper') }}</button>
          </div>
        </div>

        <!-- ↓ 统计卡。 -->
        <div class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('pr.totalPapers') }}</div>
            <div class="stat-value">{{ items.length }}</div>
            <div class="stat-foot">{{ t('pr.localOnly') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('pr.totalWords') }}</div>
            <div class="stat-value">{{ totalWords }}</div>
            <div class="stat-foot">{{ t('pr.allSections') }} {{ totalSections }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('pr.avgConfidence') }}</div>
            <div class="stat-value">{{ percent(avgConfidence) }}</div>
            <div class="stat-foot">{{ t('pr.heuristic') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('pr.keywordsCol') }}</div>
            <div class="stat-value" style="font-size:18px;">{{ topTerm || '—' }}</div>
            <div class="stat-foot">{{ t('pr.fromLibrary') }}</div>
          </div>
        </div>

        <!-- ↓ 搜索栏。 -->
        <section class="card mt-16">
          <div class="card-body">
            <div class="row between" style="gap:10px;flex-wrap:wrap;">
              <div class="field" style="margin:0;flex:1;min-width:220px;">
                <input class="input" v-model="query" :placeholder="t('pr.searchPlaceholder')">
              </div>
              <span class="faint small">{{ filtered.length }} / {{ items.length }}</span>
            </div>
            <!-- ↓ 错误状态。 -->
            <p v-if="error" class="hint" style="color:var(--danger);margin-top:8px;">{{ t('pr.errorPrefix') }}{{ error }}</p>
          </div>
        </section>

        <!-- ↓ 列表。 -->
        <section class="card mt-16">
          <div class="card-body flush">
            <!-- ↓ 加载状态。 -->
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <!-- ↓ 空状态。 -->
            <div v-else-if="filtered.length === 0" class="empty">
              <div class="empty-icon"><Icon name="book" /></div>
              <div class="empty-title">{{ query ? t('pr.noFilter') : t('pr.noPapers') }}</div>
              <div class="empty-text">{{ query ? t('pr.noFilterText') : t('pr.noPapersText') }}</div>
              <button v-if="!query" class="btn btn-primary mt-8" @click="createNew"><Icon name="plus" :size="15" /> {{ t('pr.createFirst') }}</button>
            </div>
            <!-- ↓ 表格。 -->
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('pr.paper') }}</th>
                    <th>{{ t('pr.keywordsCol') }}</th>
                    <th>{{ t('pr.sections') }}</th>
                    <th>{{ t('pr.words') }}</th>
                    <th>{{ t('pr.confidence') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in filtered" :key="item.id">
                    <td>
                      <div class="strong small">{{ item.title }}</div>
                      <div class="faint small">{{ item.authors || '—' }}<span v-if="item.venue"> · {{ item.venue }}</span></div>
                    </td>
                    <td>
                      <div class="row" style="flex-wrap:wrap;gap:3px;">
                        <span v-for="term in item.top_keywords.slice(0, 3)" :key="term" class="chip">{{ term }}</span>
                      </div>
                    </td>
                    <td class="mono">{{ item.section_count }}</td>
                    <td class="mono">{{ item.word_count }}</td>
                    <td class="mono">{{ percent(item.confidence) }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('pr.open') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="startEdit(item)">{{ t('pr.rename') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="exportItem(item)">{{ t('pr.export') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 编辑弹窗。 -->
        <div v-if="editing" class="modal-mask" @click.self="closeEdit">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('pr.editPaper') }}</div>
              <button class="icon-btn" @click="closeEdit"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="field">
                <label class="label">{{ t('pr.paperTitle') }}</label>
                <input class="input" v-model="form.title" maxlength="200">
              </div>
              <div class="form-row">
                <div class="field">
                  <label class="label">{{ t('pr.authors') }}</label>
                  <input class="input" v-model="form.authors" maxlength="200">
                </div>
                <div class="field">
                  <label class="label">{{ t('pr.venue') }}</label>
                  <input class="input" v-model="form.venue" maxlength="160">
                </div>
              </div>
              <div class="field">
                <label class="label">{{ t('pr.notes') }}</label>
                <textarea class="textarea" v-model="form.notes" rows="5" :placeholder="t('pr.notesPlaceholder')"></textarea>
              </div>
              <p v-if="editError" class="hint" style="color:var(--danger);">{{ editError }}</p>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeEdit">{{ t('pr.cancel') }}</button>
              <button class="btn btn-primary" :disabled="saving" @click="saveEdit">
                <span v-if="saving" class="btn-spinner"></span>
                <span>{{ t('pr.save') }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                // ↓ 平台 API。
                AIP: window.AIP,
                // ↓ 论文列表。
                items: [],
                // ↓ 加载状态。
                loading: false,
                // ↓ 错误信息。
                error: "",
                // ↓ 搜索词。
                query: "",
                // ↓ 正在编辑的行。
                editing: null,
                // ↓ 编辑表单。
                form: {title: "", authors: "", venue: "", notes: ""},
                // ↓ 保存状态。
                saving: false,
                // ↓ 编辑错误。
                editError: "",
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
            // ↓ 搜索过滤。
            filtered() {
                // ↓ 关键词小写。
                const key = this.query.trim().toLowerCase();
                // ↓ 空搜索返回全部。
                if (!key) return this.items;
                // ↓ 逐项匹配标题、作者、关键词。
                return this.items.filter((item) => {
                    // ↓ 标题。
                    const title = String(item.title || "").toLowerCase();
                    // ↓ 作者。
                    const authors = String(item.authors || "").toLowerCase();
                    // ↓ 关键词。
                    const terms = (item.top_keywords || []).join(" ").toLowerCase();
                    // ↓ 任一命中。
                    return title.indexOf(key) >= 0 || authors.indexOf(key) >= 0 || terms.indexOf(key) >= 0;
                });
            },
            // ↓ 总词数。
            totalWords() {
                return this.items.reduce((sum, item) => sum + (Number(item.word_count) || 0), 0);
            },
            // ↓ 总章节数。
            totalSections() {
                return this.items.reduce((sum, item) => sum + (Number(item.section_count) || 0), 0);
            },
            // ↓ 平均置信度。
            avgConfidence() {
                // ↓ 空列表返回 0。
                if (!this.items.length) return 0;
                // ↓ 求和除以数量。
                return this.items.reduce((sum, item) => sum + (Number(item.confidence) || 0), 0) / this.items.length;
            },
            // ↓ 出现最多的关键词。
            topTerm() {
                // ↓ 计数表。
                const counts = {};
                // ↓ 遍历论文。
                this.items.forEach((item) => {
                    // ↓ 遍历关键词。
                    (item.top_keywords || []).forEach((term) => {
                        // ↓ 累加。
                        counts[term] = (counts[term] || 0) + 1;
                    });
                });
                // ↓ 排序。
                const sorted = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
                // ↓ 返回第一个或空串。
                return sorted[0] || "";
            },
        },
        // ↓ 挂载：加载列表。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            percent: percent,
            // ↓ 日期格式化。
            fmtDate() {
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载资料库。
            async load() {
                // ↓ 加载中。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ GET 列表。
                    const data = await window.AIP.api.get("/api/domain/papers");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开论文：写入共享信号并跳转。
            open(item) {
                // ↓ 设置 ID。
                bus.openId = item.id;
                // ↓ 跳转阅读工作台。
                window.AIP.go("reader");
            },
            // ↓ 新建论文：直接跳转，Reader 会重新挂载为空白状态。
            createNew() {
                // ↓ 清空信号。
                bus.openId = 0;
                // ↓ 跳转。
                window.AIP.go("reader");
            },
            // ↓ 打开编辑弹窗。
            startEdit(item) {
                // ↓ 记录正在编辑的行。
                this.editing = item;
                // ↓ 复制字段到表单，避免未保存就改动列表。
                this.form = {
                    title: item.title || "",
                    authors: item.authors || "",
                    venue: item.venue || "",
                    notes: item.notes || "",
                };
                // ↓ 清空错误。
                this.editError = "";
            },
            // ↓ 关闭编辑弹窗。
            closeEdit() {
                // ↓ 清空。
                this.editing = null;
                // ↓ 清空错误。
                this.editError = "";
                // ↓ 结束保存状态。
                this.saving = false;
            },
            // ↓ 保存编辑。
            async saveEdit() {
                // ↓ 没有编辑对象返回。
                if (!this.editing) return;
                // ↓ 标题不能为空。
                if (!this.form.title.trim()) {
                    // ↓ 提示。
                    this.editError = window.AIP.t("pr.titleRequired");
                    // ↓ 返回。
                    return;
                }
                // ↓ 保存中。
                this.saving = true;
                // ↓ 清空错误。
                this.editError = "";
                // ↓ 请求。
                try {
                    // ↓ PATCH 更新。
                    await window.AIP.api.patch("/api/domain/papers/" + this.editing.id, this.form);
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("pr.renamed"), "success");
                    // ↓ 关闭弹窗。
                    this.closeEdit();
                    // ↓ 刷新列表。
                    this.load();
                } catch (err) {
                    // ↓ 显示错误。
                    this.editError = err.message;
                } finally {
                    // ↓ 结束保存。
                    this.saving = false;
                }
            },
            // ↓ 删除论文。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("pr.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 请求。
                try {
                    // ↓ DELETE。
                    await window.AIP.api.del("/api/domain/papers/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("pr.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 导出。
            async exportItem(item) {
                // ↓ 请求。
                try {
                    // ↓ 下载 Markdown。
                    await window.AIP.api.download("/api/domain/papers/" + item.id + "/export", "paper-analysis.md");
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("pr.exported"), "success");
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       3. 方法地图 / 关于
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "PaperReaderMethodMap",
        // ↓ 模板：流程图、模型卡、术语表、关于。
        template: `
      <div class="page">
        <!-- ↓ 页头。 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('pr.methodTitle') }}</h1>
            <p class="page-sub">{{ t('pr.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-primary" @click="goReader"><Icon name="spark" :size="15" /> {{ t('pr.openReader') }}</button>
          </div>
        </div>

        <!-- ↓ 算法流程图。 -->
        <section class="card">
          <div class="card-head">
            <div class="card-title">{{ t('pr.pipeline') }}</div>
            <span class="badge badge-accent">{{ t('pr.offline') }}</span>
          </div>
          <div class="card-body">
            <div ref="pipeline" class="chart lg" style="height:360px;"></div>
          </div>
        </section>

        <!-- ↓ 模型卡片 + 算法说明。 -->
        <div class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('pr.modelMetrics') }}</div></div>
            <div class="card-body">
              <div v-if="!model" class="muted small">{{ t('pr.modelLoading') }}</div>
              <template v-else>
                <!-- ↓ 关键词命中率。 -->
                <div class="row between"><span class="small">{{ t('pr.keywordHit') }}</span><span class="mono">{{ percent(meta.keyword_hit_rate) }}</span></div>
                <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(meta.keyword_hit_rate), background: 'var(--accent)' }"></div></div>
                <!-- ↓ 贡献覆盖率。 -->
                <div class="row between mt-16"><span class="small">{{ t('pr.contributionHit') }}</span><span class="mono">{{ percent(meta.contribution_hit_rate) }}</span></div>
                <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(meta.contribution_hit_rate), background: 'var(--accent)' }"></div></div>
                <!-- ↓ 解释方差。 -->
                <div class="row between mt-16"><span class="small">{{ t('pr.explained') }}</span><span class="mono">{{ percent(meta.lsa_explained) }}</span></div>
                <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(meta.lsa_explained), background: 'var(--accent)' }"></div></div>
                <div class="divider"></div>
                <!-- ↓ 数字指标。 -->
                <div class="kv"><span class="faint">{{ t('pr.documents') }}</span><span class="mono">{{ meta.corpus_documents }}</span></div>
                <div class="kv"><span class="faint">{{ t('pr.vocabulary') }}</span><span class="mono">{{ meta.vocabulary }}</span></div>
                <div class="kv"><span class="faint">{{ t('pr.components') }}</span><span class="mono">{{ meta.lsa_components }}</span></div>
                <div class="kv"><span class="faint">{{ t('pr.perplexity') }}</span><span class="mono">{{ meta.ngram_perplexity }}</span></div>
                <div class="kv"><span class="faint">{{ t('pr.samplesEvaluated') }}</span><span class="mono">{{ meta.samples_evaluated }}</span></div>
                <div class="kv"><span class="faint">{{ t('pr.trainedAt') }}</span><span class="mono small">{{ fmtDate(meta.trained_at) }}</span></div>
              </template>
            </div>
          </section>
          <!-- ↓ 算法列表。 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('pr.algorithms') }}</div><span class="badge">{{ algorithms.length }}</span></div>
            <div class="card-body" style="max-height:430px;overflow-y:auto;">
              <div v-if="algorithms.length === 0" class="muted small">{{ t('pr.modelLoading') }}</div>
              <div v-else class="stack">
                <div v-for="item in algorithms" :key="item.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="strong small">{{ locale === 'zh' ? item.zh : item.en }}</div>
                    <p class="small muted" style="margin:6px 0 0;line-height:1.7;">{{ locale === 'zh' ? item.how_zh : item.how_en }}</p>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- ↓ 术语表。 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('pr.glossary') }}</div>
            <span class="badge">{{ filteredGlossary.length }} / {{ glossary.length }}</span>
          </div>
          <div class="card-body">
            <p class="hint" style="margin-top:0;">{{ t('pr.glossarySub') }}</p>
            <div class="row" style="gap:10px;flex-wrap:wrap;">
              <div class="field" style="margin:0;flex:1;min-width:220px;">
                <input class="input" v-model="query" :placeholder="t('pr.searchTerm')">
              </div>
              <div class="row" style="gap:4px;flex-wrap:wrap;">
                <button v-for="cat in categories" :key="cat" class="btn btn-sm" :class="category === cat ? 'btn-primary' : 'btn-ghost'" @click="category = cat">
                  {{ cat === 'all' ? t('pr.all') : categoryLabel(cat, locale) }}
                </button>
              </div>
            </div>
            <!-- ↓ 术语表表格。 -->
            <div class="table-wrap mt-16">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('pr.term') }}</th>
                    <th>{{ t('pr.translation') }}</th>
                    <th>{{ t('pr.category') }}</th>
                    <th>{{ t('pr.plainExplanation') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in filteredGlossary" :key="item.term">
                    <td class="strong small">{{ item.en }}</td>
                    <td class="small">{{ item.zh }}</td>
                    <td><span class="badge">{{ categoryLabel(item.category, locale) }}</span></td>
                    <td class="small muted">{{ locale === 'zh' ? item.plain_zh : item.plain_en }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-if="filteredGlossary.length === 0" class="empty" style="padding:28px 16px;">
              <div class="empty-title">{{ t('pr.noGlossary') }}</div>
              <div class="empty-text">{{ t('pr.noGlossaryText') }}</div>
            </div>
          </div>
        </section>

        <!-- ↓ 关于与局限。 -->
        <div class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('pr.about') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;line-height:1.8;">{{ t('pr.aboutText') }}</p>
              <div class="divider"></div>
              <div class="kv"><span class="faint">{{ t('pr.engine') }}</span><span class="mono small">{{ engine.name || 'paper_reader' }}</span></div>
              <div class="kv"><span class="faint">{{ t('pr.documents') }}</span><span class="mono">{{ engine.documents || 0 }}</span></div>
              <div class="kv"><span class="faint">{{ t('pr.vocabulary') }}</span><span class="mono">{{ engine.vocabulary || 0 }}</span></div>
              <div class="kv"><span class="faint">{{ t('pr.ngramOrder') }}</span><span class="mono">{{ engine.ngram_order || 0 }}</span></div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('pr.limitations') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;line-height:1.8;">{{ t('pr.limitationsText') }}</p>
              <div class="divider"></div>
              <p class="small muted" style="margin:0;line-height:1.8;">{{ t('pr.privacyText') }}</p>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                // ↓ 平台 API。
                AIP: window.AIP,
                // ↓ 模型信息。
                model: null,
                // ↓ 术语表。
                glossary: [],
                // ↓ 搜索词。
                query: "",
                // ↓ 当前类别。
                category: "all",
                // ↓ ECharts 实例。
                chart: null,
                // ↓ 错误。
                error: "",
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
            // ↓ 模型元数据。
            meta() {
                return (this.model && this.model.meta) || {};
            },
            // ↓ 引擎信息。
            engine() {
                return (this.model && this.model.engine) || {};
            },
            // ↓ 算法列表。
            algorithms() {
                return (this.model && this.model.algorithms) || [];
            },
            // ↓ 类别按钮。
            categories() {
                return ["all", "algorithm", "model", "training", "evaluation", "data", "concept"];
            },
            // ↓ 过滤后的术语。
            filteredGlossary() {
                // ↓ 搜索词。
                const key = this.query.trim().toLowerCase();
                // ↓ 类别。
                const cat = this.category;
                // ↓ 逐项过滤。
                return this.glossary.filter((item) => {
                    // ↓ 类别匹配。
                    if (cat !== "all" && item.category !== cat) return false;
                    // ↓ 空搜索直接通过。
                    if (!key) return true;
                    // ↓ 多字段匹配。
                    return String(item.term || "").indexOf(key) >= 0
                        || String(item.zh || "").toLowerCase().indexOf(key) >= 0
                        || String(item.en || "").toLowerCase().indexOf(key) >= 0
                        || String(item.plain_en || "").toLowerCase().indexOf(key) >= 0
                        || String(item.plain_zh || "").indexOf(key) >= 0;
                });
            },
        },
        // ↓ 挂载：加载模型与术语。
        mounted() {
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            percent: percent,
            // ↓ 类别翻译。
            categoryLabel: categoryLabel,
            // ↓ 日期格式化。
            fmtDate() {
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 打开阅读工作台。
            goReader() {
                window.AIP.go("reader");
            },
            // ↓ 加载模型与术语表。
            async load() {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 并行请求，减少等待。
                try {
                    // ↓ 同时取模型与术语。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/model"),
                        window.AIP.api.get("/api/domain/glossary"),
                    ]);
                    // ↓ 保存模型。
                    this.model = results[0];
                    // ↓ 保存术语。
                    this.glossary = results[1].items || [];
                    // ↓ 渲染流程图。
                    this.$nextTick(this.renderPipeline);
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 渲染算法流程图。
            renderPipeline() {
                // ↓ 容器不存在返回。
                if (!this.$refs.pipeline) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 节点：固定坐标，保证每次渲染一致。
                const rawNodes = [
                    {id: "input", x: 70, y: 90, en: "Paper text", zh: "论文文本", color: "#0F766E"},
                    {id: "segment", x: 210, y: 90, en: "Section segmentation", zh: "章节切分", color: "#0F766E"},
                    {id: "keyword", x: 360, y: 90, en: "TF-IDF keywords", zh: "TF-IDF 关键词", color: "#0891B2"},
                    {id: "lsa", x: 500, y: 90, en: "LSA / SVD themes", zh: "LSA 主题", color: "#0891B2"},
                    {id: "rank", x: 640, y: 90, en: "TextRank sentences", zh: "TextRank 句子", color: "#7C3AED"},
                    {id: "method", x: 640, y: 240, en: "Method stages", zh: "方法阶段", color: "#7C3AED"},
                    {id: "map", x: 500, y: 240, en: "Mind map", zh: "思维导图", color: "#B45309"},
                    {id: "digest", x: 350, y: 240, en: "Bilingual digest", zh: "双语摘要", color: "#B45309"},
                    {id: "evidence", x: 200, y: 240, en: "Evidence quotes", zh: "证据引用", color: "#0F766E"},
                ];
                // ↓ ECharts 节点。
                const nodes = rawNodes.map((item) => ({
                    id: item.id,
                    name: locale === "zh" ? item.zh : item.en,
                    x: item.x,
                    y: item.y,
                    symbolSize: 34,
                    itemStyle: {color: item.color},
                }));
                // ↓ 连边：按处理顺序串成一条流水线。
                const order = ["input", "segment", "keyword", "lsa", "rank", "method", "map", "digest", "evidence"];
                // ↓ 边。
                const links = [];
                // ↓ 相邻节点连边。
                for (let i = 0; i < order.length - 1; i += 1) {
                    // ↓ 添加。
                    links.push({source: order[i], target: order[i + 1]});
                }
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {formatter: (params) => (params.dataType === "node" ? params.name : "")},
                    series: [{
                        type: "graph",
                        layout: "none",
                        roam: true,
                        data: nodes,
                        links: links,
                        label: {show: true, fontSize: 10, color: "#64748B", position: "bottom", distance: 6},
                        lineStyle: {color: "#94A3B8", width: 1.6, curveness: 0.12},
                        edgeSymbol: ["none", "arrow"],
                        edgeSymbolSize: 8,
                        emphasis: {focus: "adjacency", lineStyle: {width: 2.6}},
                    }],
                };
                // ↓ 销毁旧图。
                if (this.chart) this.chart.dispose();
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.pipeline, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       4. 注册页面与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入阅读工作台。
        home: "reader",
        // ↓ 侧边栏视图。
        views: [
            {
                key: "reader",
                icon: "spark",
                label: {en: "Reader workspace", zh: "阅读工作台"},
                roles: ["user", "admin"],
                component: ReaderView
            },
            {
                key: "library",
                icon: "book",
                label: {en: "Paper library", zh: "论文资料库"},
                roles: ["user", "admin"],
                component: LibraryView
            },
            {
                key: "method",
                icon: "activity",
                label: {en: "Method map & about", zh: "方法地图与关于"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：英文默认、中文完整对应。
        i18n: {
            en: {
                "pr.title": "Academic Paper Reader",
                "pr.subtitle": "Turn a dense paper into a plain-language digest, a method map, an interactive mind map, and verifiable evidence quotes — fully offline.",
                "pr.input": "Paper input",
                "pr.offline": "Offline pipeline",
                "pr.paperTitle": "Title",
                "pr.titlePlaceholder": "e.g. AI-Newton: Learning Physical Laws from Trajectories",
                "pr.authors": "Authors",
                "pr.authorsPlaceholder": "Comma-separated names",
                "pr.venue": "Venue / source",
                "pr.venuePlaceholder": "Journal, conference, or course reading",
                "pr.paperText": "Paper text",
                "pr.paperPlaceholder": "Paste the paper here. Markdown headings (#, ##) or numbered headings (1. Introduction) help the segmenter.",
                "pr.textHint": "Text, Markdown and TXT only. The analysis runs on this machine.",
                "pr.upload": "Upload .txt / .md",
                "pr.uploadHint": "or paste text above",
                "pr.uploadedToast": "File uploaded. Press Analyze to read it.",
                "pr.removeFile": "Remove file",
                "pr.badFile": "Please choose a .txt, .md or .log file.",
                "pr.samples": "Seeded example papers",
                "pr.samplesLoading": "Loading samples…",
                "pr.privacy": "Your text never leaves this computer.",
                "pr.analyze": "Analyze paper",
                "pr.analyzing": "Analyzing…",
                "pr.needText": "Paste some paper text or upload a file first.",
                "pr.analyzed": "Analysis complete",
                "pr.newPaper": "New paper",
                "pr.whatYouGet": "What the reader produces",
                "pr.step1": "Segment sections and identify their roles (abstract, method, results…).",
                "pr.step2": "Extract TF-IDF keywords and LSA latent themes from the section vectors.",
                "pr.step3": "Rank sentences with TextRank and pull out contributions with cue phrases.",
                "pr.step4": "Group method sentences into data, model, training, inference, and evaluation stages.",
                "pr.step5": "Write a bilingual digest, build a mind map, and attach evidence quotes with confidence.",
                "pr.emptyTitle": "Ready when you are",
                "pr.emptyText": "Paste a paper, upload a text file, or click a seeded example. The offline pipeline needs no internet.",
                "pr.recent": "Recent papers",
                "pr.noRecent": "No papers in the library yet.",
                "pr.open": "Open",
                "pr.opened": "Paper opened.",
                "pr.errorPrefix": "Error: ",
                "pr.words": "words",
                "pr.sections": "sections",
                "pr.minutes": "min read",
                "pr.confidence": "confidence",
                "pr.tldrEn": "TL;DR (English, extractive)",
                "pr.tldrZh": "通俗摘要（中文，模板化意译）",
                "pr.plainEn": "Plain English",
                "pr.plainZh": "中文通俗解读",
                "pr.summaryEn": "Extractive summary",
                "pr.plainRead": "Plain-language reading",
                "pr.evidenceQuote": "Evidence quote",
                "pr.copySummary": "Copy summary",
                "pr.copySection": "Copy section",
                "pr.export": "Export .md",
                "pr.exported": "Markdown report downloaded.",
                "pr.tabDigest": "Bilingual digest",
                "pr.tabSections": "Sections",
                "pr.tabMindmap": "Mind map",
                "pr.tabMethods": "Contributions & method",
                "pr.tabEvidence": "Evidence",
                "pr.definitions": "Background & term definitions",
                "pr.fromCorpus": "From offline corpus",
                "pr.noDefinitions": "No background entry was retrieved for these keywords.",
                "pr.keywordMethod": "Keywords",
                "pr.themeMethod": "Themes",
                "pr.sentenceMethod": "Sentences",
                "pr.lsaComponents": "LSA components",
                "pr.lsaExplained": "Explained variance",
                "pr.ngram": "N-gram perplexity",
                "pr.modelCard": "Model card for this analysis",
                "pr.sectionNav": "Section navigation",
                "pr.keywords": "Keywords",
                "pr.noKeywords": "No keywords extracted for this section.",
                "pr.fullText": "Source text",
                "pr.sectionEmptyText": "Paste a paper, upload a text file, or click a seeded example.",
                "pr.mindmap": "Concept mind map",
                "pr.mindmapHint": "Click a node",
                "pr.nodeDetail": "Node detail",
                "pr.selectNode": "Click a node in the mind map to read its definition and evidence.",
                "pr.jumpTo": "Jump to source section",
                "pr.themes": "Latent themes (LSA)",
                "pr.contributions": "Core contributions",
                "pr.contributionHint": "Cue phrases + TextRank",
                "pr.noContributions": "No explicit contribution sentence was found. Try a paper with an abstract or introduction.",
                "pr.method": "Method pipeline",
                "pr.steps": "steps",
                "pr.evidence": "Evidence quotes",
                "pr.evidenceHint": "Every quote keeps its section",
                "pr.noEvidence": "No evidence quotes were produced.",
                "pr.jump": "Jump",
                "pr.library": "Paper library",
                "pr.librarySub": "Every analyzed paper is stored locally. Search, rename, export, or delete your reading records.",
                "pr.searchPlaceholder": "Search title, author, or keyword…",
                "pr.totalPapers": "Papers",
                "pr.totalWords": "Words",
                "pr.avgConfidence": "Average confidence",
                "pr.totalSections": "sections",
                "pr.allSections": "sections",
                "pr.localOnly": "Stored on this machine",
                "pr.heuristic": "Heuristic score, not a calibrated probability",
                "pr.keywordsCol": "Keywords",
                "pr.fromLibrary": "Most frequent across your library",
                "pr.paper": "Paper",
                "pr.wordsCol": "Words",
                "pr.confidenceCol": "Confidence",
                "pr.createdAt": "Created",
                "pr.rename": "Edit",
                "pr.deleteConfirm": "Delete this paper and its analysis? This cannot be undone.",
                "pr.renamed": "Paper updated.",
                "pr.deleted": "Paper deleted.",
                "pr.noPapers": "Your library is empty",
                "pr.noPapersText": "Analyze a paper in the reader workspace and it will appear here.",
                "pr.createFirst": "Analyze your first paper",
                "pr.noFilter": "No matching papers",
                "pr.noFilterText": "Try a different title, author, or keyword.",
                "pr.editPaper": "Edit paper",
                "pr.notes": "Notes",
                "pr.notesPlaceholder": "Your own reading notes (optional)",
                "pr.titleRequired": "Title cannot be empty.",
                "pr.save": "Save",
                "pr.cancel": "Cancel",
                "pr.methodTitle": "Method map & model card",
                "pr.methodSub": "See exactly how the reader turns text into sections, keywords, themes, contributions, a mind map, and a bilingual digest.",
                "pr.pipeline": "Processing pipeline",
                "pr.modelMetrics": "Model metrics",
                "pr.keywordHit": "Keyword hit rate (seeded evaluation)",
                "pr.contributionHit": "Contribution hit rate",
                "pr.explained": "LSA explained variance",
                "pr.documents": "Training documents",
                "pr.vocabulary": "Vocabulary size",
                "pr.components": "LSA components",
                "pr.perplexity": "N-gram perplexity",
                "pr.samplesEvaluated": "Papers evaluated",
                "pr.trainedAt": "Trained at",
                "pr.algorithms": "Algorithms used",
                "pr.glossary": "AI terminology glossary",
                "pr.glossarySub": "Bilingual definitions used by the digest, mind map, and method map. Filter by category or search.",
                "pr.searchTerm": "Search a term or translation…",
                "pr.all": "All",
                "pr.category": "Category",
                "pr.term": "Term",
                "pr.translation": "Chinese",
                "pr.plainExplanation": "Plain explanation",
                "pr.noGlossary": "No matching term",
                "pr.noGlossaryText": "Try another keyword or category.",
                "pr.about": "About this app",
                "pr.aboutText": "The Academic Paper Reader is an offline teaching prototype for the Introduction to Artificial Intelligence course. It combines TF-IDF, LSA/SVD, TextRank, retrieval, and a character n-gram language model. No cloud API is called at runtime.",
                "pr.limitations": "Limitations & privacy",
                "pr.limitationsText": "Segmentation relies on heading conventions and can miss unusual layouts. Chinese digest bullets are template-based paraphrases, not certified translations; always verify the English evidence quotes. Confidence scores are heuristic. PDF and DOCX are not parsed; paste their text instead.",
                "pr.privacyText": "All papers, notes, analyses, and account data live in a local SQLite database next to the executable. Nothing is uploaded to a server.",
                "pr.engine": "Offline engine",
                "pr.ngramOrder": "N-gram order",
                "pr.modelLoading": "Loading model information…",
                "pr.modelError": "Could not load model information.",
                "pr.openReader": "Open reader",
            },
            zh: {
                "pr.title": "学术论文阅读助手",
                "pr.subtitle": "把晦涩的论文提炼成通俗摘要、方法脉络、交互式思维导图与可核查的原文证据，全程离线。",
                "pr.input": "论文输入",
                "pr.offline": "离线分析流程",
                "pr.paperTitle": "标题",
                "pr.titlePlaceholder": "例如：AI-Newton: Learning Physical Laws from Trajectories",
                "pr.authors": "作者",
                "pr.authorsPlaceholder": "用逗号分隔作者姓名",
                "pr.venue": "期刊 / 来源",
                "pr.venuePlaceholder": "期刊、会议或课程阅读材料",
                "pr.paperText": "论文正文",
                "pr.paperPlaceholder": "在这里粘贴论文。Markdown 标题（#、##）或编号标题（1. Introduction）都能帮助分节。",
                "pr.textHint": "仅支持纯文本、Markdown 与 TXT；分析全部在本机完成。",
                "pr.upload": "上传 .txt / .md",
                "pr.uploadHint": "也可以直接在上方粘贴",
                "pr.uploadedToast": "文件已上传，点击“分析论文”开始阅读。",
                "pr.removeFile": "移除文件",
                "pr.badFile": "请选择 .txt、.md 或 .log 文件。",
                "pr.samples": "内置示例论文",
                "pr.samplesLoading": "正在加载示例…",
                "pr.privacy": "你的文本不会离开这台电脑。",
                "pr.analyze": "分析论文",
                "pr.analyzing": "分析中…",
                "pr.needText": "请先粘贴论文正文或上传文件。",
                "pr.analyzed": "分析完成",
                "pr.newPaper": "新建论文",
                "pr.whatYouGet": "系统会产出什么",
                "pr.step1": "切分章节并识别角色（摘要、方法、结果等）。",
                "pr.step2": "用 TF-IDF 抽取关键词，用 LSA 从章节向量中提取潜在主题。",
                "pr.step3": "用 TextRank 给句子排序，并结合贡献线索词抽取核心贡献。",
                "pr.step4": "把方法句归入数据、模型、训练、推理、评测五个阶段。",
                "pr.step5": "生成双语摘要、构建思维导图，并附上带置信度的原文引用。",
                "pr.emptyTitle": "随时开始",
                "pr.emptyText": "粘贴论文、上传文本文件，或点击一个内置示例；离线流程不需要联网。",
                "pr.recent": "最近论文",
                "pr.noRecent": "资料库里还没有论文。",
                "pr.open": "打开",
                "pr.opened": "论文已打开。",
                "pr.errorPrefix": "错误：",
                "pr.words": "词",
                "pr.sections": "章节",
                "pr.minutes": "分钟阅读",
                "pr.confidence": "置信度",
                "pr.tldrEn": "英文 TL;DR（原文抽取）",
                "pr.tldrZh": "中文通俗摘要（模板化意译）",
                "pr.plainEn": "英文通俗解读",
                "pr.plainZh": "中文通俗解读",
                "pr.summaryEn": "抽取式摘要",
                "pr.plainRead": "通俗解读",
                "pr.evidenceQuote": "原文证据",
                "pr.copySummary": "复制摘要",
                "pr.copySection": "复制本节",
                "pr.export": "导出 .md",
                "pr.exported": "Markdown 报告已下载。",
                "pr.tabDigest": "双语摘要",
                "pr.tabSections": "章节",
                "pr.tabMindmap": "思维导图",
                "pr.tabMethods": "贡献与方法",
                "pr.tabEvidence": "证据",
                "pr.definitions": "背景知识与术语解释",
                "pr.fromCorpus": "来自离线语料",
                "pr.noDefinitions": "这些关键词暂时没有检索到背景解释。",
                "pr.keywordMethod": "关键词算法",
                "pr.themeMethod": "主题算法",
                "pr.sentenceMethod": "句子排序",
                "pr.lsaComponents": "LSA 主题数",
                "pr.lsaExplained": "解释方差",
                "pr.ngram": "N-gram 困惑度",
                "pr.modelCard": "本次分析的模型卡片",
                "pr.sectionNav": "章节导航",
                "pr.keywords": "关键词",
                "pr.noKeywords": "本节没有抽取出关键词。",
                "pr.fullText": "原文",
                "pr.sectionEmptyText": "粘贴论文、上传文本文件，或点击一个内置示例。",
                "pr.mindmap": "概念思维导图",
                "pr.mindmapHint": "点击节点查看",
                "pr.nodeDetail": "节点详情",
                "pr.selectNode": "点击导图中的节点，查看它的定义与原文证据。",
                "pr.jumpTo": "跳到原文对应章节",
                "pr.themes": "潜在主题（LSA）",
                "pr.contributions": "核心贡献",
                "pr.contributionHint": "线索词 + TextRank",
                "pr.noContributions": "没有找到明确的贡献陈述；可以换一篇带摘要或引言的论文试试。",
                "pr.method": "方法脉络",
                "pr.steps": "个步骤",
                "pr.evidence": "证据引用",
                "pr.evidenceHint": "每条引用都保留章节来源",
                "pr.noEvidence": "没有生成证据引用。",
                "pr.jump": "跳转",
                "pr.library": "论文资料库",
                "pr.librarySub": "每篇分析过的论文都保存在本地；可以搜索、重命名、导出或删除阅读记录。",
                "pr.searchPlaceholder": "搜索标题、作者或关键词…",
                "pr.totalPapers": "论文数",
                "pr.totalWords": "总词数",
                "pr.avgConfidence": "平均置信度",
                "pr.totalSections": "个章节",
                "pr.allSections": "个章节",
                "pr.localOnly": "仅保存在本机",
                "pr.heuristic": "启发式分数，不是校准概率",
                "pr.keywordsCol": "关键词",
                "pr.fromLibrary": "资料库中出现最多",
                "pr.paper": "论文",
                "pr.wordsCol": "词数",
                "pr.confidenceCol": "置信度",
                "pr.createdAt": "创建时间",
                "pr.rename": "编辑",
                "pr.deleteConfirm": "确定删除这篇论文及其分析结果？此操作不可撤销。",
                "pr.renamed": "论文信息已更新。",
                "pr.deleted": "论文已删除。",
                "pr.noPapers": "资料库还是空的",
                "pr.noPapersText": "在阅读工作台完成一次分析，论文就会出现在这里。",
                "pr.createFirst": "分析第一篇论文",
                "pr.noFilter": "没有匹配的论文",
                "pr.noFilterText": "换一个标题、作者或关键词试试。",
                "pr.editPaper": "编辑论文信息",
                "pr.notes": "笔记",
                "pr.notesPlaceholder": "写下你自己的阅读笔记（选填）",
                "pr.titleRequired": "标题不能为空。",
                "pr.save": "保存",
                "pr.cancel": "取消",
                "pr.methodTitle": "方法地图与模型卡片",
                "pr.methodSub": "看清系统如何把文本一步步变成章节、关键词、主题、贡献、思维导图与双语摘要。",
                "pr.pipeline": "处理流程",
                "pr.modelMetrics": "模型指标",
                "pr.keywordHit": "关键词命中率（示例集评估）",
                "pr.contributionHit": "贡献覆盖率",
                "pr.explained": "LSA 解释方差",
                "pr.documents": "训练文档数",
                "pr.vocabulary": "词表规模",
                "pr.components": "LSA 主题数",
                "pr.perplexity": "N-gram 困惑度",
                "pr.samplesEvaluated": "参与评估的论文",
                "pr.trainedAt": "训练时间",
                "pr.algorithms": "使用的算法",
                "pr.glossary": "AI 术语表",
                "pr.glossarySub": "摘要、思维导图与方法地图共用的双语术语解释；可按类别筛选或搜索。",
                "pr.searchTerm": "搜索术语或中文译名…",
                "pr.all": "全部",
                "pr.category": "类别",
                "pr.term": "术语",
                "pr.translation": "中文",
                "pr.plainExplanation": "通俗解释",
                "pr.noGlossary": "没有匹配的术语",
                "pr.noGlossaryText": "换一个关键词或类别试试。",
                "pr.about": "关于本应用",
                "pr.aboutText": "学术论文阅读助手是《人工智能导论》课程的离线教学原型。它组合了 TF-IDF、LSA/SVD、TextRank、检索与字符级 N-gram 语言模型；运行时不会调用任何云端 API。",
                "pr.limitations": "局限与隐私",
                "pr.limitationsText": "分节依赖标题约定，遇到非常规排版可能漏判。中文要点是模板化意译，不是权威翻译；请始终核对英文原文证据。置信度是启发式分数。系统不解析 PDF/DOCX，请粘贴其文字内容。",
                "pr.privacyText": "所有论文、笔记、分析结果与账号数据都保存在可执行文件旁的本地 SQLite 数据库中，不会上传到服务器。",
                "pr.engine": "离线引擎",
                "pr.ngramOrder": "N-gram 阶数",
                "pr.modelLoading": "正在加载模型信息…",
                "pr.modelError": "无法加载模型信息。",
                "pr.openReader": "打开阅读工作台",
            },
        },
    };
})();
