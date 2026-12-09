/* ==========================================================================
   pages.js —— 农业病虫害识别与防治（Crop Doctor）的业务页面

   四个视图：
   1. diagnose  诊断台：上传/拖拽叶片照片、内置示例、文字症状、作物与地块、
                 CNN + 关键词融合结果、top-3 概率、严重度建议、
                 有机/生物/化学安全三套方案与防治日历；
   2. library   病害知识库：搜索 + 作物筛选 + 症状组筛选 + 详情弹窗；
   3. history   田间历史：统计卡、诊断记录、详情回看与删除；
   4. method    方法与模型：SmallCNN 结构、融合公式、损失曲线、
                 混淆矩阵、每类指标与局限性。

   平台能力通过 window.AIP 访问（shell.js 在本文件之后加载，
   因此所有平台对象只在组件运行时使用，不在加载阶段解构）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误与未声明变量会尽早暴露。

    // ↓ 与训练脚本类别顺序一致的颜色，用于混淆矩阵之外的图例与卡片点缀。
    const CLASS_COLORS = ["#4D7C0F", "#0F766E", "#B45309", "#7C2D12", "#C2410C", "#0E7490", "#4C1D95", "#15803D"];

    // ↓ 示例图地址：模型示例图接口需要登录，因此把令牌拼进查询串，<img> 才能直接加载。
    function sampleUrl(key) {
        // ↓ 编码 key 与令牌，避免特殊字符破坏 URL。
        return "/api/domain/samples/" + encodeURIComponent(key) + "?token=" + encodeURIComponent(window.AIP.state.token || "");
    }

    // ↓ 按当前语言挑选名称；row 可以是病害摘要、top-3 项或完整详情。
    function nameOf(row, locale) {
        // ↓ 空值兜底。
        if (!row) return "";
        // ↓ 中文优先 name_zh，英文优先 name_en。
        return locale === "zh" ? (row.name_zh || row.name_en || "") : (row.name_en || row.name_zh || "");
    }

    // ↓ 读取数组，防止数据缺字段导致 v-for 报错。
    function listOf(value) {
        // ↓ 数组直接返回，其它类型返回空数组。
        return Array.isArray(value) ? value : [];
    }

    // ↓ 严重度等级到徽标样式的映射。
    function severityBadge(level) {
        // ↓ 3=紧急用危险色，2=尽快处理用警告色，1=观察用信息色，0=低风险用成功色。
        if (level >= 3) return "badge-danger";
        // ↓ 尽快处理。
        if (level === 2) return "badge-warning";
        // ↓ 需要观察。
        if (level === 1) return "badge-info";
        // ↓ 低风险。
        return "badge-success";
    }

    // ↓ 扩散风险的中英文标签。
    function spreadLabel(risk, locale) {
        // ↓ 映射表。
        const map = {
            high: {en: "High spread risk", zh: "高扩散风险"},
            moderate: {en: "Moderate spread risk", zh: "中等扩散风险"},
            low: {en: "Low spread risk", zh: "低扩散风险"},
        };
        // ↓ 取对应语言，未知值按 moderate 处理。
        return (map[risk] || map.moderate)[locale] || risk;
    }

    /* ------------------------------------------------------------------
       一、诊断台
       ------------------------------------------------------------------ */
    const DiagnoseView = {
        // ↓ 组件名，便于 Vue DevTools 调试。
        name: "CropDiagnoseView",
        // ↓ 模板：左侧上传与表单，右侧诊断结果。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cd.diagnose.title') }}</h1>
            <p class="page-sub">{{ t('cd.diagnose.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('cd.diagnose.offline') }}</span>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：照片、症状表单与流程说明 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('cd.diagnose.photoTitle') }}</div>
                <span class="badge">PNG · JPG · WEBP</span>
              </div>
              <div class="card-body">
                <!-- ↓ 拖拽区：点击打开文件选择器，也支持拖放 -->
                <div
                  @click="$refs.fileInput.click()"
                  @dragover.prevent
                  @drop.prevent="onDrop"
                  style="border:1.5px dashed var(--border);border-radius:12px;padding:16px;text-align:center;cursor:pointer;background:var(--surface-2);"
                >
                  <div v-if="!previewUrl">
                    <div class="empty-icon" style="margin:0 auto 8px;"><Icon name="upload" :size="24" /></div>
                    <div class="strong">{{ t('cd.diagnose.dropTitle') }}</div>
                    <div class="hint" style="margin-top:4px;">{{ t('cd.diagnose.dropHint') }}</div>
                    <button class="btn btn-sm btn-ghost mt-8" type="button">{{ t('cd.diagnose.choose') }}</button>
                  </div>
                  <img v-else :src="previewUrl" alt="leaf preview" style="max-height:250px;max-width:100%;border-radius:10px;object-fit:contain;" />
                </div>
                <!-- ↓ 隐藏的文件输入：由上方区域触发 -->
                <input ref="fileInput" type="file" accept="image/*" style="display:none;" @change="onFile" />

                <!-- ↓ 示例图片：点击后自动上传并诊断 -->
                <div v-if="samples.length" class="mt-16">
                  <div class="label">{{ t('cd.diagnose.samples') }}</div>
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
                      <span>{{ nameOf(sample, locale) }}</span>
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('cd.diagnose.sampleHint') }}</div>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('cd.diagnose.detailsTitle') }}</div></div>
              <div class="card-body">
                <!-- ↓ 文字症状：可选，用于多模态融合 -->
                <div class="field">
                  <label class="label">{{ t('cd.diagnose.symptoms') }}</label>
                  <textarea class="textarea" v-model="symptoms" rows="4" :placeholder="t('cd.diagnose.symptomsPlaceholder')"></textarea>
                  <div class="hint">{{ t('cd.diagnose.symptomsHint') }}</div>
                </div>
                <!-- ↓ 快捷症状短语：点击追加到文本框 -->
                <div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:12px;">
                  <button v-for="(chip, index) in quickSymptoms" :key="index" class="chip" type="button" @click="addSymptom(chip)">{{ chip }}</button>
                </div>
                <!-- ↓ 作物与地块：用于田间历史记录 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('cd.diagnose.crop') }}</label>
                    <input class="input" v-model.trim="crop" :placeholder="t('cd.diagnose.cropPlaceholder')" maxlength="80" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('cd.diagnose.field') }}</label>
                    <input class="input" v-model.trim="fieldName" :placeholder="t('cd.diagnose.fieldPlaceholder')" maxlength="80" />
                  </div>
                </div>
                <!-- ↓ 文件名与诊断按钮 -->
                <div class="row between">
                  <span class="hint">{{ file ? file.name : t('cd.diagnose.noFile') }}</span>
                  <button class="btn btn-primary" :disabled="!file || loading" @click="diagnose">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ loading ? t('cd.diagnose.running') : t('cd.diagnose.run') }}</span>
                  </button>
                </div>
                <!-- ↓ 错误提示 -->
                <div v-if="error" class="error-text mt-8">{{ error }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('cd.diagnose.howTitle') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                  <li>{{ t('cd.diagnose.how1') }}</li>
                  <li>{{ t('cd.diagnose.how2') }}</li>
                  <li>{{ t('cd.diagnose.how3') }}</li>
                  <li>{{ t('cd.diagnose.how4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：空状态 / 加载状态 / 结果 -->
          <div class="stack">
            <!-- ↓ 空状态 -->
            <section v-if="!result && !loading" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="spark" :size="26" /></div>
                <div class="empty-title">{{ t('cd.diagnose.emptyTitle') }}</div>
                <div class="empty-text">{{ t('cd.diagnose.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap;justify-content:center;">
                  <span class="badge">SmallCNN</span>
                  <span class="badge">Multimodal fusion</span>
                  <span class="badge">Organic IPM</span>
                </div>
              </div>
            </section>

            <!-- ↓ 加载状态 -->
            <section v-if="loading" class="card">
              <div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div>
            </section>

            <template v-if="result">
              <!-- ↓ 诊断结论 -->
              <section class="card">
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('cd.diagnose.verdict') }}</div>
                      <div class="row" style="gap:8px;margin-top:4px;flex-wrap:wrap;">
                        <span class="badge badge-accent" style="font-size:12.5px;padding:4px 10px;">{{ resultName }}</span>
                        <span class="badge" :class="severityBadge(result.severity.level)">{{ severityName }}</span>
                      </div>
                      <div class="faint small mt-8">{{ resultCrop }} · {{ resultPathogen }}</div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('cd.diagnose.confidence') }}</div>
                      <div class="stat-value" style="font-size:26px;">{{ Math.round(result.confidence * 100) }}%</div>
                      <div class="faint small">{{ confLabel }}</div>
                    </div>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: Math.round(result.confidence * 100) + '%' }"></div></div>
                  <div v-if="result.notice" class="hint mt-8">{{ t('cd.diagnose.fallback') }}</div>
                  <div v-if="result.field_name" class="hint mt-8">{{ t('cd.diagnose.field') }}: {{ result.field_name }}</div>
                </div>
              </section>

              <!-- ↓ top-3 概率与图像/文本分项 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cd.diagnose.top3') }}</div>
                  <span class="badge">{{ result.method === 'cnn' ? 'CNN' : t('cd.diagnose.rules') }}</span>
                </div>
                <div class="card-body">
                  <div v-for="(candidate, index) in result.top3" :key="candidate.key" class="mt-8">
                    <div class="row between">
                      <span class="small">{{ nameOf(candidate, locale) }}</span>
                      <span class="mono small">{{ candidate.percent }}%</span>
                    </div>
                    <div class="bar" style="height:6px;">
                      <div class="bar-fill" :style="{ width: Math.max(2, candidate.percent) + '%', background: index === 0 ? 'var(--accent)' : 'var(--muted)' }"></div>
                    </div>
                    <div class="faint small mt-8" style="margin-top:3px;">
                      {{ t('cd.diagnose.imagePart') }} {{ Math.round(candidate.image_probability * 100) }}%
                      · {{ t('cd.diagnose.textPart') }} {{ Math.round(candidate.text_probability * 100) }}%
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 融合透明度面板 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cd.diagnose.fusionTitle') }}</div>
                  <span class="badge" :class="result.fusion.text_used ? 'badge-accent' : ''">{{ result.fusion.text_used ? t('cd.diagnose.textUsed') : t('cd.diagnose.textUnused') }}</span>
                </div>
                <div class="card-body">
                  <!-- ↓ 权重条：直观展示 72% 图像 + 28% 文字 -->
                  <div class="row between">
                    <span class="small">{{ t('cd.diagnose.imageWeight') }}</span>
                    <span class="mono small">{{ Math.round(result.fusion.image_weight * 100) }}%</span>
                  </div>
                  <div class="bar" style="height:6px;"><div class="bar-fill" :style="{ width: Math.round(result.fusion.image_weight * 100) + '%' }"></div></div>
                  <div class="row between mt-8">
                    <span class="small">{{ t('cd.diagnose.textWeight') }}</span>
                    <span class="mono small">{{ Math.round(result.fusion.text_weight * 100) }}%</span>
                  </div>
                  <div class="bar" style="height:6px;"><div class="bar-fill" :style="{ width: Math.round(result.fusion.text_weight * 100) + '%', background: 'var(--info)' }"></div></div>
                  <p class="hint mt-8" style="margin-bottom:0;">{{ locale === 'zh' ? result.fusion.note_zh : result.fusion.note_en }}</p>
                  <!-- ↓ 命中的症状关键词 -->
                  <div v-if="matchedTerms.length" class="mt-16">
                    <div class="label">{{ t('cd.diagnose.matched') }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:6px;">
                      <span v-for="(m, i) in matchedTerms" :key="i" class="badge badge-accent">
                        {{ locale === 'zh' ? m.label_zh : m.label_en }}
                        <span class="faint"> · {{ m.terms.join(', ') }}</span>
                      </span>
                    </div>
                  </div>
                  <div v-else class="hint mt-8">{{ t('cd.diagnose.noMatches') }}</div>
                </div>
              </section>

              <!-- ↓ 严重度与扩散建议 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cd.diagnose.severityTitle') }}</div>
                  <span class="badge" :class="severityBadge(result.severity.level)">{{ severityName }}</span>
                </div>
                <div class="card-body">
                  <div class="kv"><span class="faint">{{ t('cd.diagnose.spread') }}</span><span class="mono small">{{ spreadText }}</span></div>
                  <div class="kv"><span class="faint">{{ t('cd.diagnose.window') }}</span><span class="small">{{ locale === 'zh' ? result.severity.window_zh : result.severity.window_en }}</span></div>
                  <div class="divider"></div>
                  <div class="label">{{ t('cd.diagnose.advice') }}</div>
                  <ul class="small muted" style="padding-left:18px;margin:0 0 8px;line-height:1.7;">
                    <li v-for="(line, i) in severityAdvice" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ul>
                  <div v-if="result.severity.severe_terms && result.severity.severe_terms.length" class="row" style="flex-wrap:wrap;gap:6px;">
                    <span class="faint small">{{ t('cd.diagnose.severeTerms') }}</span>
                    <span v-for="(term, i) in result.severity.severe_terms" :key="i" class="badge badge-warning">{{ term }}</span>
                  </div>
                </div>
              </section>

              <!-- ↓ 三套防治方案：有机 / 生物 / 化学安全 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cd.diagnose.treatment') }}</div>
                  <div class="row" style="gap:4px;">
                    <button class="btn btn-sm" :class="tab === 'organic' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'organic'">{{ t('cd.diagnose.tabOrganic') }}</button>
                    <button class="btn btn-sm" :class="tab === 'bio' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'bio'">{{ t('cd.diagnose.tabBio') }}</button>
                    <button class="btn btn-sm" :class="tab === 'chemical' ? 'btn-primary' : 'btn-ghost'" @click="tab = 'chemical'">{{ t('cd.diagnose.tabChemical') }}</button>
                  </div>
                </div>
                <div class="card-body">
                  <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.75;">
                    <li v-for="(line, i) in treatmentLines" :key="i" style="margin-bottom:6px;">{{ line }}</li>
                  </ul>
                  <div v-if="tab === 'chemical'" class="hint mt-8">{{ t('cd.diagnose.chemicalNote') }}</div>
                </div>
              </section>

              <!-- ↓ 防治日历 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('cd.diagnose.calendar') }}</div>
                  <span class="badge">{{ t('cd.diagnose.calendarHint') }}</span>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:10px;">
                    <div v-for="(step, i) in result.disease.prevention" :key="i" class="row" style="align-items:flex-start;gap:10px;">
                      <span class="badge badge-accent nowrap">{{ locale === 'zh' ? step.stage_zh : step.stage_en }}</span>
                      <span class="small muted">{{ locale === 'zh' ? step.action_zh : step.action_en }}</span>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 知识证据 -->
              <section v-if="result.evidence.length" class="card">
                <div class="card-head"><div class="card-title">{{ t('cd.diagnose.evidence') }}</div></div>
                <div class="card-body">
                  <div v-for="(row, i) in result.evidence" :key="i" class="small muted" style="background:var(--surface-2);border-radius:8px;padding:8px 10px;margin-bottom:6px;">
                    {{ row.text }}
                  </div>
                </div>
              </section>

              <!-- ↓ 操作 -->
              <div class="row" style="justify-content:flex-end;">
                <button class="btn btn-ghost" @click="reset"><Icon name="refresh" :size="15" /> {{ t('cd.diagnose.newDiagnosis') }}</button>
              </div>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件状态。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API，模板中偶尔直接使用。
                file: null, // ↑ 当前选择的图片文件。
                previewUrl: "", // ↑ 本地预览 URL（object URL）。
                samples: [], // ↑ 内置示例列表。
                symptoms: "", // ↑ 用户输入的文字症状。
                crop: "", // ↑ 作物名称。
                fieldName: "", // ↑ 地块名称。
                loading: false, // ↑ 是否正在诊断。
                error: "", // ↑ 错误信息。
                result: null, // ↑ 诊断结果。
                tab: "organic", // ↑ 当前治疗方案标签。
            };
        },
        // ↓ 计算属性：语言、翻译函数与派生字段。
        computed: {
            locale() {
                // ↓ 直接读取平台响应式语言状态，切换语言时自动重算。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 返回平台翻译函数。
                return window.AIP.t;
            },
            quickSymptoms() {
                // ↓ 中英文快捷症状短语，点击追加到文本框。
                return this.locale === "zh"
                    ? ["梭形灰白病斑", "黄色条斑", "橙黄色粉状疱斑", "同心轮纹", "叶背白色霜霉", "水渍状暗斑", "叶片均匀绿色"]
                    : ["spindle-shaped gray lesions", "yellow leaf streaks", "orange powdery pustules", "concentric rings", "white downy underside", "water-soaked dark patches", "uniform green leaf"];
            },
            resultName() {
                // ↓ 诊断出的病害名称。
                return nameOf(this.result ? this.result.disease : null, this.locale);
            },
            resultCrop() {
                // ↓ 作物名称。
                if (!this.result) return "";
                // ↓ 按语言取作物名。
                return this.locale === "zh" ? this.result.disease.crop_zh : this.result.disease.crop_en;
            },
            resultPathogen() {
                // ↓ 病原名称。
                if (!this.result) return "";
                // ↓ 按语言取病原。
                return this.locale === "zh" ? this.result.disease.pathogen_zh : this.result.disease.pathogen_en;
            },
            severityName() {
                // ↓ 严重度标签。
                if (!this.result) return "";
                // ↓ 按语言取标签。
                return this.locale === "zh" ? this.result.severity.label_zh : this.result.severity.label_en;
            },
            spreadText() {
                // ↓ 扩散风险标签。
                if (!this.result) return "";
                // ↓ 调用工具函数。
                return spreadLabel(this.result.severity.spread_risk, this.locale);
            },
            confLabel() {
                // ↓ 置信度文字标签。
                if (!this.result) return "";
                // ↓ 优先使用后端给出的标签。
                return this.locale === "zh" ? this.result.confidence_label.zh : this.result.confidence_label.en;
            },
            severityAdvice() {
                // ↓ 严重度建议列表。
                if (!this.result) return [];
                // ↓ 按语言返回。
                return this.locale === "zh" ? listOf(this.result.severity.advice_zh) : listOf(this.result.severity.advice_en);
            },
            matchedTerms() {
                // ↓ 融合命中的关键词组。
                if (!this.result || !this.result.fusion) return [];
                // ↓ 读取数组。
                return listOf(this.result.fusion.matched_terms);
            },
            treatmentLines() {
                // ↓ 当前标签对应的防治列表。
                if (!this.result) return [];
                // ↓ 取病害对象。
                const disease = this.result.disease;
                // ↓ 中文取 _zh 字段，英文取 _en 字段。
                const suffix = this.locale === "zh" ? "_zh" : "_en";
                // ↓ 根据标签选择字段。
                if (this.tab === "bio") return listOf(disease["biocontrol" + suffix]);
                // ↓ 化学安全。
                if (this.tab === "chemical") return listOf(disease["chemical_safety" + suffix]);
                // ↓ 默认有机方案。
                return listOf(disease["organic" + suffix]);
            },
        },
        // ↓ 挂载：加载示例列表。
        mounted() {
            // ↓ 请求示例接口。
            window.AIP.api.get("/api/domain/samples").then((data) => {
                // ↓ 保存。
                this.samples = data.items || [];
            }).catch(() => {
                // ↓ 示例加载失败不影响主功能，静默处理。
            });
        },
        // ↓ 卸载：释放本地预览 URL。
        beforeUnmount() {
            // ↓ 释放 object URL，避免内存泄漏。
            if (this.previewUrl) URL.revokeObjectURL(this.previewUrl);
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露给模板的工具函数。
            nameOf: nameOf,
            // ↓ 示例图地址。
            sampleUrl: sampleUrl,
            // ↓ 严重度徽标。
            severityBadge: severityBadge,
            // ↓ 文件选择事件。
            onFile(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 统一处理。
                this.useFile(file);
            },
            // ↓ 拖放事件。
            onDrop(event) {
                // ↓ 取拖拽文件。
                const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
                // ↓ 统一处理。
                this.useFile(file);
            },
            // ↓ 统一处理文件：类型校验 + 预览 + 清空旧结果。
            useFile(file) {
                // ↓ 没有文件直接返回。
                if (!file) return;
                // ↓ 只接受图片类型。
                if (!file.type || file.type.indexOf("image/") !== 0) {
                    // ↓ 提示类型错误。
                    this.error = window.AIP.t("cd.diagnose.badType");
                    // ↓ 结束。
                    return;
                }
                // ↓ 释放旧预览 URL。
                if (this.previewUrl) URL.revokeObjectURL(this.previewUrl);
                // ↓ 保存文件。
                this.file = file;
                // ↓ 创建新的预览 URL。
                this.previewUrl = URL.createObjectURL(file);
                // ↓ 清空旧结果与错误，避免“新图配旧结果”。
                this.result = null;
                // ↓ 清空错误。
                this.error = "";
            },
            // ↓ 追加快捷症状短语。
            addSymptom(text) {
                // ↓ 已有内容则用逗号分隔。
                this.symptoms = this.symptoms ? (this.symptoms.replace(/[,\s]+$/, "") + ", " + text) : text;
            },
            // ↓ 运行诊断：先上传，再请求融合诊断。
            async diagnose() {
                // ↓ 没有文件则提示。
                if (!this.file) {
                    // ↓ 设置错误。
                    this.error = window.AIP.t("cd.diagnose.needFile");
                    // ↓ 结束。
                    return;
                }
                // ↓ 防重复提交。
                if (this.loading) return;
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 清空旧结果，避免加载时仍显示上一次的诊断。
                this.result = null;
                // ↓ 重置标签。
                this.tab = "organic";
                try {
                    // ↓ 上传文件，得到 stored_name。
                    const upload = await window.AIP.api.upload(this.file);
                    // ↓ 调用诊断接口。
                    const data = await window.AIP.api.post("/api/domain/diagnose", {
                        stored_name: upload.stored_name,
                        symptoms: this.symptoms,
                        crop: this.crop,
                        field_name: this.fieldName,
                        locale: this.locale,
                    });
                    // ↓ 保存结果。
                    this.result = data;
                    // ↓ 成功提示。
                    window.AIP.toast(window.AIP.t("cd.diagnose.done"), "success");
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 弹出错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 使用示例图：下载为 Blob，包装成 File 后自动诊断。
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
                    // ↓ 包装成 File。
                    const file = new File([blob], sample.key + ".png", {type: "image/png"});
                    // ↓ 设置为当前文件。
                    this.useFile(file);
                    // ↓ 自动诊断，减少一次点击。
                    await this.diagnose();
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 重置状态。
            reset() {
                // ↓ 释放预览 URL。
                if (this.previewUrl) URL.revokeObjectURL(this.previewUrl);
                // ↓ 清空文件与预览。
                this.file = null;
                this.previewUrl = "";
                // ↓ 清空结果与错误。
                this.result = null;
                this.error = "";
                // ↓ 保留作物与地块，便于连续诊断同一块田。
                this.tab = "organic";
            },
        },
    };

    /* ------------------------------------------------------------------
       二、病害知识库
       ------------------------------------------------------------------ */
    const LibraryView = {
        // ↓ 组件名。
        name: "CropLibraryView",
        // ↓ 模板：搜索筛选 + 卡片网格 + 详情弹窗。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cd.library.title') }}</h1>
            <p class="page-sub">{{ t('cd.library.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 搜索与筛选 -->
        <section class="card">
          <div class="card-body">
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('cd.library.search') }}</label>
                <input class="input" v-model.trim="query" :placeholder="t('cd.library.searchPlaceholder')" />
              </div>
              <div class="field">
                <label class="label">{{ t('cd.library.filterCrop') }}</label>
                <select class="select" v-model="cropFilter">
                  <option value="">{{ t('cd.library.allCrops') }}</option>
                  <option v-for="crop in cropOptions" :key="crop.value" :value="crop.value">{{ crop.label }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('cd.library.filterGroup') }}</label>
                <select class="select" v-model="groupFilter">
                  <option value="">{{ t('cd.library.allGroups') }}</option>
                  <option v-for="group in groups" :key="group.index" :value="String(group.index)">{{ locale === 'zh' ? group.label_zh : group.label_en }}</option>
                </select>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 加载 / 空 / 卡片网格 -->
        <div v-if="loading" class="card"><div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div></div>
        <div v-else-if="filtered.length === 0" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="book" /></div>
            <div class="empty-title">{{ t('cd.library.empty') }}</div>
            <div class="empty-text">{{ t('cd.library.emptyText') }}</div>
          </div>
        </div>
        <div v-else class="grid grid-3">
          <section v-for="item in filtered" :key="item.key" class="card">
            <div class="card-body">
              <div class="row between">
                <span class="badge">{{ cropName(item) }}</span>
                <span class="badge badge-accent">{{ groupName(item) }}</span>
              </div>
              <div class="strong mt-8" style="font-size:16px;">{{ nameOf(item, locale) }}</div>
              <div class="faint small" style="margin-top:2px;">{{ pathogenOf(item) }}</div>
              <p class="small muted" style="margin:8px 0;line-height:1.6;max-height:54px;overflow:hidden;">{{ descriptionOf(item) }}</p>
              <div class="row" style="flex-wrap:wrap;gap:4px;">
                <span v-for="(tag, i) in tagsOf(item)" :key="i" class="badge">{{ tag }}</span>
              </div>
              <button class="btn btn-sm btn-ghost mt-8" @click="open(item)">{{ t('cd.library.view') }}</button>
            </div>
          </section>
        </div>

        <!-- ↓ 详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="close">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div>
                <div class="modal-title">{{ detailName }}</div>
                <div class="faint small">{{ detailCrop }} · {{ detailPathogen }}</div>
              </div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body" style="max-height:66vh;overflow-y:auto;">
              <div class="row" style="flex-wrap:wrap;gap:6px;">
                <span class="badge badge-accent">{{ directGroupName }}</span>
                <span v-for="(tag, i) in detailTags" :key="i" class="badge">{{ tag }}</span>
              </div>
              <p class="small muted mt-8" style="line-height:1.7;">{{ detailDescription }}</p>

              <!-- ↓ 症状与病因 -->
              <div class="grid grid-2 mt-16">
                <div>
                  <div class="label">{{ t('cd.library.symptoms') }}</div>
                  <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
                    <li v-for="(line, i) in detailSymptoms" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ul>
                </div>
                <div>
                  <div class="label">{{ t('cd.library.causes') }}</div>
                  <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
                    <li v-for="(line, i) in detailCauses" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ul>
                </div>
              </div>

              <!-- ↓ 三套防治方案 -->
              <div class="label mt-16">{{ t('cd.library.treatment') }}</div>
              <div class="row" style="gap:4px;">
                <button class="btn btn-sm" :class="detailTab === 'organic' ? 'btn-primary' : 'btn-ghost'" @click="detailTab = 'organic'">{{ t('cd.diagnose.tabOrganic') }}</button>
                <button class="btn btn-sm" :class="detailTab === 'bio' ? 'btn-primary' : 'btn-ghost'" @click="detailTab = 'bio'">{{ t('cd.diagnose.tabBio') }}</button>
                <button class="btn btn-sm" :class="detailTab === 'chemical' ? 'btn-primary' : 'btn-ghost'" @click="detailTab = 'chemical'">{{ t('cd.diagnose.tabChemical') }}</button>
              </div>
              <ul class="small muted mt-8" style="padding-left:18px;margin:0;line-height:1.7;">
                <li v-for="(line, i) in detailTreatment" :key="i" style="margin-bottom:4px;">{{ line }}</li>
              </ul>
              <div v-if="detailTab === 'chemical'" class="hint mt-8">{{ t('cd.diagnose.chemicalNote') }}</div>

              <!-- ↓ 防治日历 -->
              <div class="label mt-16">{{ t('cd.library.calendar') }}</div>
              <div class="stack" style="gap:8px;">
                <div v-for="(step, i) in detail.disease.prevention" :key="i" class="row" style="align-items:flex-start;gap:8px;">
                  <span class="badge badge-accent nowrap">{{ locale === 'zh' ? step.stage_zh : step.stage_en }}</span>
                  <span class="small muted">{{ locale === 'zh' ? step.action_zh : step.action_en }}</span>
                </div>
              </div>

              <!-- ↓ 同组病害 -->
              <div v-if="detail.related && detail.related.length" class="mt-16">
                <div class="label">{{ t('cd.library.related') }}</div>
                <div class="row" style="flex-wrap:wrap;gap:6px;">
                  <button v-for="row in detail.related" :key="row.key" class="chip" @click="open(row)">{{ nameOf(row, locale) }}</button>
                </div>
              </div>

              <!-- ↓ 知识证据 -->
              <div v-if="detail.evidence && detail.evidence.length" class="mt-16">
                <div class="label">{{ t('cd.library.evidence') }}</div>
                <div v-for="(row, i) in detail.evidence" :key="i" class="small muted" style="background:var(--surface-2);border-radius:8px;padding:8px 10px;margin-bottom:6px;">
                  {{ row.text }}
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
        // ↓ 状态。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API。
                items: [], // ↑ 病害摘要列表。
                groups: [], // ↑ 症状组。
                query: "", // ↑ 搜索词。
                cropFilter: "", // ↑ 作物筛选。
                groupFilter: "", // ↑ 症状组筛选。
                loading: false, // ↑ 是否加载中。
                detail: null, // ↑ 详情对象。
                detailLoading: false, // ↑ 详情加载状态。
                detailTab: "organic", // ↑ 详情治疗方案标签。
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
            cropOptions() {
                // ↓ 从列表中提取不重复的作物，保留中英文名。
                const seen = {}; // ↑ 去重表。
                const options = []; // ↑ 结果。
                // ↓ 遍历。
                for (const item of this.items) {
                    // ↓ 已存在则跳过。
                    if (seen[item.crop_en]) continue;
                    // ↓ 记录。
                    seen[item.crop_en] = true;
                    // ↓ 追加。
                    options.push({value: item.crop_en, label: this.locale === "zh" ? item.crop_zh : item.crop_en});
                }
                // ↓ 返回。
                return options;
            },
            filtered() {
                // ↓ 搜索词小写。
                const q = this.query.trim().toLowerCase();
                // ↓ 过滤逻辑。
                return this.items.filter((item) => {
                    // ↓ 作物筛选。
                    if (this.cropFilter && item.crop_en !== this.cropFilter) return false;
                    // ↓ 症状组筛选。
                    if (this.groupFilter !== "" && item.symptom_group.index !== Number(this.groupFilter)) return false;
                    // ↓ 无搜索词则通过。
                    if (!q) return true;
                    // ↓ 拼接可搜索文本。
                    const haystack = [
                        item.name_en, item.name_zh, item.crop_en, item.crop_zh,
                        item.pathogen_en, item.pathogen_zh, item.description_en, item.description_zh,
                        (item.tags_en || []).join(" "), (item.tags_zh || []).join(" "),
                    ].join(" ").toLowerCase();
                    // ↓ 返回是否包含。
                    return haystack.indexOf(q) >= 0;
                });
            },
            detailName() {
                // ↓ 详情名称。
                return this.detail ? nameOf(this.detail.disease, this.locale) : "";
            },
            detailCrop() {
                // ↓ 详情作物。
                if (!this.detail) return "";
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.disease.crop_zh : this.detail.disease.crop_en;
            },
            detailPathogen() {
                // ↓ 详情病原。
                if (!this.detail) return "";
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.disease.pathogen_zh : this.detail.disease.pathogen_en;
            },
            detailDescription() {
                // ↓ 详情描述。
                if (!this.detail) return "";
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.disease.description_zh : this.detail.disease.description_en;
            },
            detailTags() {
                // ↓ 详情标签。
                if (!this.detail) return [];
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.disease.tags_zh : this.detail.disease.tags_en;
            },
            directGroupName() {
                // ↓ 症状组名称。
                if (!this.detail) return "";
                // ↓ 取组对象。
                const group = this.detail.disease.symptom_group;
                // ↓ 按语言。
                return this.locale === "zh" ? group.label_zh : group.label_en;
            },
            detailSymptoms() {
                // ↓ 症状列表。
                if (!this.detail) return [];
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.disease.symptoms_zh : this.detail.disease.symptoms_en;
            },
            detailCauses() {
                // ↓ 病因列表。
                if (!this.detail) return [];
                // ↓ 按语言。
                return this.locale === "zh" ? this.detail.disease.causes_zh : this.detail.disease.causes_en;
            },
            detailTreatment() {
                // ↓ 治疗方案列表。
                if (!this.detail) return [];
                // ↓ 字段后缀。
                const suffix = this.locale === "zh" ? "_zh" : "_en";
                // ↓ 根据标签。
                if (this.detailTab === "bio") return this.detail.disease["biocontrol" + suffix] || [];
                // ↓ 化学安全。
                if (this.detailTab === "chemical") return this.detail.disease["chemical_safety" + suffix] || [];
                // ↓ 有机。
                return this.detail.disease["organic" + suffix] || [];
            },
        },
        // ↓ 挂载时加载知识库。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露工具函数。
            nameOf: nameOf,
            // ↓ 作物名称。
            cropName(item) {
                // ↓ 按语言。
                return this.locale === "zh" ? item.crop_zh : item.crop_en;
            },
            // ↓ 病原名称。
            pathogenOf(item) {
                // ↓ 按语言。
                return this.locale === "zh" ? item.pathogen_zh : item.pathogen_en;
            },
            // ↓ 描述。
            descriptionOf(item) {
                // ↓ 按语言。
                return this.locale === "zh" ? item.description_zh : item.description_en;
            },
            // ↓ 标签。
            tagsOf(item) {
                // ↓ 按语言。
                return this.locale === "zh" ? (item.tags_zh || []) : (item.tags_en || []);
            },
            // ↓ 症状组名称。
            groupName(item) {
                // ↓ 取组对象。
                const group = item.symptom_group || {};
                // ↓ 按语言。
                return this.locale === "zh" ? (group.label_zh || "未分组") : (group.label_en || "Ungrouped");
            },
            // ↓ 加载列表。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/diseases");
                    // ↓ 保存列表与分组。
                    this.items = data.items || [];
                    this.groups = data.groups || [];
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 防重复。
                if (this.detailLoading) return;
                // ↓ 标记。
                this.detailLoading = true;
                // ↓ 默认标签。
                this.detailTab = "organic";
                try {
                    // ↓ 请求详情。
                    this.detail = await window.AIP.api.get("/api/domain/diseases/" + encodeURIComponent(item.key));
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭弹窗。
            close() {
                // ↓ 清空。
                this.detail = null;
            },
        },
    };

    /* ------------------------------------------------------------------
       三、田间历史
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "CropHistoryView",
        // ↓ 模板：统计卡 + 历史表格 + 详情弹窗。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cd.history.title') }}</h1>
            <p class="page-sub">{{ t('cd.history.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 统计卡 -->
        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.history.total') }}</div>
            <div class="stat-value">{{ stats.total }}</div>
            <div class="stat-foot">{{ t('cd.history.unique') }} {{ stats.unique_diseases }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.history.avgConf') }}</div>
            <div class="stat-value">{{ Math.round(stats.avg_confidence * 100) }}%</div>
            <div class="stat-foot">{{ stats.available_diseases }} {{ t('cd.history.classes') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.history.topDisease') }}</div>
            <div class="stat-value" style="font-size:19px;">{{ stats.by_disease.length ? diseaseName(stats.by_disease[0]) : '—' }}</div>
            <div class="stat-foot">{{ stats.by_disease.length ? stats.by_disease[0].count : 0 }} {{ t('cd.history.records') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.history.last') }}</div>
            <div class="stat-value" style="font-size:19px;">{{ stats.last ? diseaseName(stats.last) : '—' }}</div>
            <div class="stat-foot">{{ stats.last ? formatDate(stats.last.created_at) : t('cd.history.noRecords') }}</div>
          </div>
        </div>

        <!-- ↓ 记录表格 -->
        <section class="card mt-16">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('cd.history.empty') }}</div>
              <div class="empty-text">{{ t('cd.history.emptyText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('cd.history.date') }}</th>
                    <th>{{ t('cd.history.crop') }}</th>
                    <th>{{ t('cd.history.disease') }}</th>
                    <th>{{ t('cd.history.confidence') }}</th>
                    <th>{{ t('cd.history.severity') }}</th>
                    <th>{{ t('cd.history.method') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td class="faint small nowrap">{{ formatDate(item.created_at) }}</td>
                    <td class="small">{{ item.crop || '—' }}<span v-if="item.field_name" class="faint"> · {{ item.field_name }}</span></td>
                    <td><span class="badge badge-accent">{{ diseaseName(item) }}</span></td>
                    <td class="mono">{{ Math.round(item.confidence * 100) }}%</td>
                    <td><span class="badge" :class="severityBadge(item.severity && item.severity.level)">{{ severityText(item) }}</span></td>
                    <td class="mono small">{{ item.method }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('cd.library.view') }}</button>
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
              <div>
                <div class="modal-title">{{ detailName }}</div>
                <div class="faint small">{{ detailCrop }} · {{ formatDate(detail.record.created_at) }}</div>
              </div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body" style="max-height:66vh;overflow-y:auto;">
              <div class="grid grid-2">
                <div>
                  <!-- ↓ 原图预览 -->
                  <div v-if="detail.record.stored_name">
                    <img :src="imageUrl(detail.record.stored_name)" alt="diagnosis" style="width:100%;max-height:240px;object-fit:contain;border-radius:10px;background:var(--surface-2);" />
                  </div>
                  <div v-else class="empty" style="padding:24px;">
                    <div class="empty-title" style="font-size:14px;">{{ t('cd.history.noImage') }}</div>
                  </div>
                  <!-- ↓ 用户填写的症状 -->
                  <div class="label mt-16">{{ t('cd.history.symptoms') }}</div>
                  <p class="small muted" style="line-height:1.7;">{{ detail.record.symptoms || '—' }}</p>
                </div>
                <div>
                  <!-- ↓ top-3 -->
                  <div class="label">{{ t('cd.history.top3') }}</div>
                  <div v-for="(candidate, i) in detail.record.top3" :key="candidate.key" class="mt-8">
                    <div class="row between">
                      <span class="small">{{ nameOf(candidate, locale) }}</span>
                      <span class="mono small">{{ candidate.percent }}%</span>
                    </div>
                    <div class="bar" style="height:6px;">
                      <div class="bar-fill" :style="{ width: Math.max(2, candidate.percent) + '%', background: i === 0 ? 'var(--accent)' : 'var(--muted)' }"></div>
                    </div>
                  </div>
                  <!-- ↓ 严重度建议 -->
                  <div class="label mt-16">{{ t('cd.history.severityAdvice') }}</div>
                  <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.7;">
                    <li v-for="(line, i) in detailAdvice" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ul>
                  <!-- ↓ 防治方案（有机/生物/化学安全） -->
                  <div class="label mt-16">{{ t('cd.history.treatment') }}</div>
                  <div class="row" style="gap:4px;">
                    <button class="btn btn-sm" :class="detailTab === 'organic' ? 'btn-primary' : 'btn-ghost'" @click="detailTab = 'organic'">{{ t('cd.diagnose.tabOrganic') }}</button>
                    <button class="btn btn-sm" :class="detailTab === 'bio' ? 'btn-primary' : 'btn-ghost'" @click="detailTab = 'bio'">{{ t('cd.diagnose.tabBio') }}</button>
                    <button class="btn btn-sm" :class="detailTab === 'chemical' ? 'btn-primary' : 'btn-ghost'" @click="detailTab = 'chemical'">{{ t('cd.diagnose.tabChemical') }}</button>
                  </div>
                  <ul class="small muted mt-8" style="padding-left:18px;margin:0;line-height:1.7;">
                    <li v-for="(line, i) in detailTreatment" :key="i" style="margin-bottom:4px;">{{ line }}</li>
                  </ul>
                  <div v-if="detailTab === 'chemical'" class="hint mt-8">{{ t('cd.diagnose.chemicalNote') }}</div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
              <button class="btn btn-danger" @click="remove(detail.record)">{{ t('common.delete') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API。
                items: [], // ↑ 历史记录。
                stats: null, // ↑ 个人统计。
                loading: false, // ↑ 加载状态。
                detail: null, // ↑ 详情对象。
                detailTab: "organic", // ↑ 详情治疗方案标签。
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
            detailName() {
                // ↓ 详情病害名。
                return this.detail ? nameOf(this.detail.disease || {}, this.locale) : "";
            },
            detailCrop() {
                // ↓ 详情作物名。
                if (!this.detail) return "";
                // ↓ 优先用记录中的作物，其次用知识库。
                return this.detail.record.crop || (this.locale === "zh" ? this.detail.disease.crop_zh : this.detail.disease.crop_en);
            },
            detailAdvice() {
                // ↓ 建议列表。
                if (!this.detail || !this.detail.record.severity) return [];
                // ↓ 按语言。
                return this.locale === "zh" ? listOf(this.detail.record.severity.advice_zh) : listOf(this.detail.record.severity.advice_en);
            },
            detailTreatment() {
                // ↓ 防治列表。
                if (!this.detail || !this.detail.disease) return [];
                // ↓ 字段后缀。
                const suffix = this.locale === "zh" ? "_zh" : "_en";
                // ↓ 根据标签。
                if (this.detailTab === "bio") return listOf(this.detail.disease["biocontrol" + suffix]);
                // ↓ 化学安全。
                if (this.detailTab === "chemical") return listOf(this.detail.disease["chemical_safety" + suffix]);
                // ↓ 有机。
                return listOf(this.detail.disease["organic" + suffix]);
            },
        },
        // ↓ 挂载时加载。
        mounted() {
            // ↓ 加载数据。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 工具函数。
            nameOf: nameOf,
            // ↓ 严重度徽标。
            severityBadge: severityBadge,
            // ↓ 病害名称。
            diseaseName(item) {
                // ↓ 按语言。
                return this.locale === "zh" ? (item.name_zh || item.disease_key) : (item.name_en || item.disease_key);
            },
            // ↓ 严重度文字。
            severityText(item) {
                // ↓ 取严重度对象。
                const severity = item.severity || {};
                // ↓ 按语言，缺失时显示等级。
                return this.locale === "zh" ? (severity.label_zh || "—") : (severity.label_en || "—");
            },
            // ↓ 日期格式化。
            formatDate(value) {
                // ↓ 复用平台格式化函数。
                return window.AIP.fmtDate(value);
            },
            // ↓ 原图地址。
            imageUrl(storedName) {
                // ↓ 平台会拼上令牌。
                return window.AIP.fileUrl(storedName);
            },
            // ↓ 加载历史与统计。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                try {
                    // ↓ 并行请求历史与统计。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/history"),
                        window.AIP.api.get("/api/domain/stats"),
                    ]);
                    // ↓ 保存。
                    this.items = results[0].items || [];
                    this.stats = results[1];
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ 默认标签。
                this.detailTab = "organic";
                try {
                    // ↓ 请求详情。
                    this.detail = await window.AIP.api.get("/api/domain/history/" + item.id);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭弹窗。
            close() {
                // ↓ 清空。
                this.detail = null;
            },
            // ↓ 删除记录。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(window.AIP.t("common.delete"), window.AIP.t("cd.history.deleteConfirm"), true);
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/history/" + item.id);
                    // ↓ 如果删除的是当前详情，关闭弹窗。
                    if (this.detail && this.detail.record.id === item.id) this.detail = null;
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("cd.history.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 提示。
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
        name: "CropMethodView",
        // ↓ 模板：模型卡、架构、融合公式、图表与每类指标。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('cd.method.title') }}</h1>
            <p class="page-sub">{{ t('cd.method.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ ready ? t('cd.method.ready') : t('cd.method.fallback') }}</span>
          </div>
        </div>

        <!-- ↓ 模型指标卡 -->
        <div class="grid grid-4" v-if="meta">
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.method.accuracy') }}</div>
            <div class="stat-value">{{ Math.round((meta.accuracy || 0) * 100) }}%</div>
            <div class="stat-foot">{{ meta.test_samples }} {{ t('cd.method.testSamples') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.method.classes') }}</div>
            <div class="stat-value">{{ (meta.labels || []).length }}</div>
            <div class="stat-foot">{{ t('cd.method.input') }} {{ (meta.input_shape || []).join('×') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.method.params') }}</div>
            <div class="stat-value" style="font-size:22px;">{{ meta.parameters }}</div>
            <div class="stat-foot">Conv {{ meta.conv1 }} → {{ meta.conv2 }} · Dense</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('cd.method.training') }}</div>
            <div class="stat-value" style="font-size:22px;">{{ meta.training_seconds }}s</div>
            <div class="stat-foot">{{ meta.epochs }} {{ t('cd.method.epochs') }} · {{ meta.train_samples }} {{ t('cd.method.trainSamples') }}</div>
          </div>
        </div>

        <div class="grid grid-2 mt-16">
          <!-- ↓ 网络结构 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('cd.method.architecture') }}</div></div>
            <div class="card-body">
              <div class="stack" style="gap:8px;">
                <div v-for="(stage, i) in architecture" :key="i" class="row" style="align-items:flex-start;gap:8px;">
                  <span class="badge badge-accent nowrap">{{ i + 1 }}</span>
                  <span class="small muted">{{ stage }}</span>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 融合公式 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('cd.method.fusionTitle') }}</div></div>
            <div class="card-body">
              <div class="mono small" style="background:var(--surface-2);border-radius:8px;padding:10px 12px;">{{ fusionFormula }}</div>
              <p class="hint mt-8" style="margin-bottom:0;">{{ t('cd.method.fusionNote') }}</p>
              <div class="divider"></div>
              <div class="kv"><span class="faint">{{ t('cd.diagnose.imageWeight') }}</span><span class="mono">{{ Math.round(fusion.image_weight * 100) }}%</span></div>
              <div class="kv"><span class="faint">{{ t('cd.diagnose.textWeight') }}</span><span class="mono">{{ Math.round(fusion.text_weight * 100) }}%</span></div>
            </div>
          </section>
        </div>

        <!-- ↓ 损失曲线 -->
        <section class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('cd.method.loss') }}</div><span class="badge">{{ meta ? meta.epochs : 0 }} epochs</span></div>
          <div class="card-body"><div ref="lossChart" class="chart"></div></div>
        </section>

        <!-- ↓ 混淆矩阵 -->
        <section class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('cd.method.confusion') }}</div><span class="badge">{{ t('cd.method.confusionHint') }}</span></div>
          <div class="card-body"><div ref="cmChart" class="chart"></div></div>
        </section>

        <!-- ↓ 每类指标 -->
        <section class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('cd.method.perClass') }}</div></div>
          <div class="card-body flush">
            <div class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('cd.method.class') }}</th>
                    <th>{{ t('cd.method.precision') }}</th>
                    <th>{{ t('cd.method.recall') }}</th>
                    <th>{{ t('cd.method.f1') }}</th>
                    <th>{{ t('cd.method.support') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in perClass" :key="row.key">
                    <td>{{ locale === 'zh' ? row.zh : row.en }}</td>
                    <td class="mono">{{ Math.round(row.precision * 100) }}%</td>
                    <td class="mono">{{ Math.round(row.recall * 100) }}%</td>
                    <td class="mono">{{ Math.round(row.f1 * 100) }}%</td>
                    <td class="mono">{{ row.support }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <div class="grid grid-2 mt-16">
          <!-- ↓ 症状分组 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('cd.method.groups') }}</div><span class="badge">K-Means</span></div>
            <div class="card-body">
              <div v-for="group in groups" :key="group.index" class="mt-8">
                <div class="badge badge-accent">{{ locale === 'zh' ? group.label_zh : group.label_en }}</div>
                <div class="row" style="flex-wrap:wrap;gap:4px;margin-top:6px;">
                  <span v-for="key in group.members" :key="key" class="badge">{{ className(key) }}</span>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 局限性 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('cd.method.limitations') }}</div></div>
            <div class="card-body">
              <ul class="small muted" style="padding-left:18px;margin:0;line-height:1.8;">
                <li v-for="(line, i) in limitations" :key="i" style="margin-bottom:6px;">{{ line }}</li>
              </ul>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 状态。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API。
                meta: null, // ↑ 模型元数据。
                ready: false, // ↑ 模型是否加载成功。
                fusion: {image_weight: 0.72, text_weight: 0.28}, // ↑ 融合权重。
                groups: [], // ↑ 症状分组。
                limitationsEn: [], // ↑ 英文局限性说明。
                limitationsZh: [], // ↑ 中文局限性说明。
                lossChart: null, // ↑ 损失曲线实例。
                cmChart: null, // ↑ 混淆矩阵实例。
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
            architecture() {
                // ↓ 网络结构说明，按语言返回。
                return this.locale === "zh"
                    ? [
                        "输入 48×48×3 RGB 叶片图像，像素归一化到 0-1。",
                        "卷积层 1：3×3 卷积核 × 10 通道，ReLU 激活，提取颜色与边缘。",
                        "2×2 最大池化：分辨率降到 24×24，扩大感受野。",
                        "卷积层 2：3×3 卷积核 × 20 通道，ReLU 激活，组合成病斑纹理。",
                        "2×2 最大池化：分辨率降到 12×12。",
                        "展平为 2880 维向量，全连接层输出 8 类 logits。",
                        "Softmax 转成概率，交叉熵损失 + 动量 SGD 反向传播。",
                    ]
                    : [
                        "Input a 48x48x3 RGB leaf image and normalise pixels to 0-1.",
                        "Conv layer 1: 3x3 kernels x 10 channels with ReLU, capturing colour and edges.",
                        "2x2 max pooling halves the resolution to 24x24 and widens the receptive field.",
                        "Conv layer 2: 3x3 kernels x 20 channels with ReLU, composing lesion textures.",
                        "2x2 max pooling halves the resolution to 12x12.",
                        "Flatten to 2,880 features and use a dense layer to produce 8 logits.",
                        "Softmax turns logits into probabilities; cross-entropy with momentum SGD trains the weights.",
                    ];
            },
            fusionFormula() {
                // ↓ 中英文公式。
                return this.locale === "zh"
                    ? "p_final(c) = 0.72 × p_cnn(c) + 0.28 × p_keywords(c)"
                    : "p_final(c) = 0.72 x p_cnn(c) + 0.28 x p_keywords(c)";
            },
            perClass() {
                // ↓ 每类指标。
                return this.meta ? listOf(this.meta.per_class) : [];
            },
            limitations() {
                // ↓ 按当前语言返回局限性说明。
                return this.locale === "zh" ? this.limitationsZh : this.limitationsEn;
            },
        },
        // ↓ 挂载：加载模型信息。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 损失图。
            if (this.lossChart) this.lossChart.dispose();
            // ↓ 混淆矩阵。
            if (this.cmChart) this.cmChart.dispose();
        },
        // ↓ 语言切换时重绘图表标签。
        watch: {
            locale() {
                // ↓ 等待 DOM 更新后重绘。
                this.$nextTick(this.renderCharts);
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 类别名称。
            className(key) {
                // ↓ 从元数据里查找。
                const row = this.meta && (this.meta.classes || []).find((c) => c.key === key);
                // ↓ 缺失时回退 key。
                if (!row) return key;
                // ↓ 按语言。
                return this.locale === "zh" ? row.zh : row.en;
            },
            // ↓ 加载模型信息。
            async load() {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/model");
                    // ↓ 保存。
                    this.meta = data.meta || {};
                    this.ready = !!data.ready;
                    this.fusion = data.fusion || this.fusion;
                    this.groups = data.symptom_groups || [];
                    this.limitationsEn = data.limitations_en || [];
                    this.limitationsZh = data.limitations_zh || [];
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 渲染两张图表。
            renderCharts() {
                // ↓ 没有元数据则不画。
                if (!this.meta) return;
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ ---------------- 损失曲线 ----------------
                if (this.$refs.lossChart) {
                    // ↓ 轮次。
                    const epochs = (this.meta.loss_history || []).map((_, i) => i + 1);
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {trigger: "axis"},
                        grid: {left: 44, right: 18, top: 20, bottom: 32},
                        xAxis: {
                            type: "category",
                            data: epochs,
                            axisLabel: {color: "#94a3b8", fontSize: 10},
                            axisLine: {lineStyle: {color: "rgba(148,163,184,.25)"}}
                        },
                        yAxis: {
                            type: "value",
                            axisLabel: {color: "#94a3b8", fontSize: 10},
                            splitLine: {lineStyle: {color: "rgba(148,163,184,.15)"}}
                        },
                        series: [{
                            type: "line",
                            smooth: true,
                            symbolSize: 4,
                            data: this.meta.loss_history || [],
                            lineStyle: {color: accent, width: 2},
                            itemStyle: {color: accent},
                            areaStyle: {color: accent, opacity: 0.10},
                        }],
                    };
                    // ↓ 销毁旧实例。
                    if (this.lossChart) this.lossChart.dispose();
                    // ↓ 新建。
                    this.lossChart = window.AIP.chart(this.$refs.lossChart, option);
                }
                // ↓ ---------------- 混淆矩阵 ----------------
                if (this.$refs.cmChart) {
                    // ↓ 矩阵。
                    const matrix = this.meta.confusion_matrix || [];
                    // ↓ 类别名。
                    const labels = (this.meta.classes || []).map((c) => this.locale === "zh" ? c.zh : c.en);
                    // ↓ 数据点。
                    const data = [];
                    // ↓ 最大值用于色阶。
                    let maxValue = 1;
                    // ↓ 逐行逐列。
                    for (let row = 0; row < matrix.length; row += 1) {
                        for (let col = 0; col < matrix[row].length; col += 1) {
                            // ↓ 值。
                            const value = matrix[row][col];
                            // ↓ 累积数据。
                            data.push([col, row, value]);
                            // ↓ 更新最大值。
                            if (value > maxValue) maxValue = value;
                        }
                    }
                    // ↓ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {position: "top"},
                        grid: {left: 110, right: 24, top: 16, bottom: 96},
                        xAxis: {
                            type: "category",
                            data: labels,
                            axisLabel: {color: "#94a3b8", fontSize: 9, interval: 0, rotate: 30},
                            splitArea: {show: true}
                        },
                        yAxis: {
                            type: "category",
                            data: labels,
                            axisLabel: {color: "#94a3b8", fontSize: 9, interval: 0},
                            splitArea: {show: true}
                        },
                        visualMap: {
                            min: 0,
                            max: maxValue,
                            calculable: false,
                            orient: "horizontal",
                            left: "center",
                            bottom: 12,
                            inRange: {color: ["#f1f5f9", accent]},
                            textStyle: {color: "#94a3b8", fontSize: 10}
                        },
                        series: [{
                            type: "heatmap",
                            data: data,
                            label: {show: true, fontSize: 9, color: "#334155"},
                            emphasis: {itemStyle: {shadowBlur: 8, shadowColor: "rgba(0,0,0,.25)"}},
                        }],
                    };
                    // ↓ 销毁旧实例。
                    if (this.cmChart) this.cmChart.dispose();
                    // ↓ 新建。
                    this.cmChart = window.AIP.chart(this.$refs.cmChart, option);
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入诊断台。
        home: "diagnose",
        // ↓ 视图列表。
        views: [
            {
                key: "diagnose",
                icon: "spark",
                label: {en: "Diagnose", zh: "病害诊断"},
                roles: ["user", "admin"],
                component: DiagnoseView
            },
            {
                key: "library",
                icon: "book",
                label: {en: "Disease library", zh: "病害知识库"},
                roles: ["user", "admin"],
                component: LibraryView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "Field history", zh: "田间历史"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "chart",
                label: {en: "Method & model", zh: "方法与模型"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：英文为默认语言，中文一一对应。
        i18n: {
            en: {
                "cd.diagnose.title": "Crop leaf diagnosis",
                "cd.diagnose.subtitle": "Upload a leaf photo, add optional symptoms, and get a CNN + keyword diagnosis with an ecological treatment plan.",
                "cd.diagnose.offline": "Offline model",
                "cd.diagnose.photoTitle": "Leaf photo",
                "cd.diagnose.dropTitle": "Drop a leaf photo here",
                "cd.diagnose.dropHint": "A clear, well-lit close-up of one leaf works best.",
                "cd.diagnose.choose": "Choose a file",
                "cd.diagnose.noFile": "No photo selected yet.",
                "cd.diagnose.samples": "Built-in samples",
                "cd.diagnose.sampleHint": "Samples are generated during training and stored locally.",
                "cd.diagnose.detailsTitle": "Symptoms and field",
                "cd.diagnose.symptoms": "Text symptoms (optional)",
                "cd.diagnose.symptomsPlaceholder": "Example: spindle-shaped gray lesions with brown margins on rice leaves, spreading after rain.",
                "cd.diagnose.symptomsHint": "Keywords are matched bilingually and fused with the image probabilities (28% weight).",
                "cd.diagnose.crop": "Crop",
                "cd.diagnose.cropPlaceholder": "e.g. Rice (leave blank to use the predicted crop)",
                "cd.diagnose.field": "Field / plot",
                "cd.diagnose.fieldPlaceholder": "e.g. North paddy, plot 3",
                "cd.diagnose.run": "Diagnose leaf",
                "cd.diagnose.running": "Diagnosing…",
                "cd.diagnose.needFile": "Please choose a leaf photo first.",
                "cd.diagnose.badType": "Only image files are supported.",
                "cd.diagnose.emptyTitle": "Ready for a leaf photo",
                "cd.diagnose.emptyText": "Upload a photo or try a built-in sample. Adding a few symptom words improves the fusion result.",
                "cd.diagnose.verdict": "Diagnosis",
                "cd.diagnose.confidence": "Confidence",
                "cd.diagnose.top3": "Top-3 candidates",
                "cd.diagnose.imagePart": "image",
                "cd.diagnose.textPart": "text",
                "cd.diagnose.rules": "Colour fallback",
                "cd.diagnose.fusionTitle": "Multimodal fusion",
                "cd.diagnose.textUsed": "Text used",
                "cd.diagnose.textUnused": "Image only",
                "cd.diagnose.imageWeight": "Image weight",
                "cd.diagnose.textWeight": "Symptom weight",
                "cd.diagnose.matched": "Matched symptom groups",
                "cd.diagnose.noMatches": "No symptom keyword was matched, so the text did not change the result.",
                "cd.diagnose.severityTitle": "Severity and spread",
                "cd.diagnose.spread": "Spread risk",
                "cd.diagnose.window": "Action window",
                "cd.diagnose.advice": "Recommended actions",
                "cd.diagnose.severeTerms": "Severity keywords:",
                "cd.diagnose.treatment": "Treatment plan",
                "cd.diagnose.tabOrganic": "Organic",
                "cd.diagnose.tabBio": "Biocontrol",
                "cd.diagnose.tabChemical": "Chemical safety",
                "cd.diagnose.chemicalNote": "Chemical options are safety references only. Follow local regulations, label rates and the pre-harvest interval.",
                "cd.diagnose.calendar": "Prevention calendar",
                "cd.diagnose.calendarHint": "By growth stage",
                "cd.diagnose.evidence": "Knowledge evidence",
                "cd.diagnose.newDiagnosis": "New diagnosis",
                "cd.diagnose.done": "Diagnosis complete.",
                "cd.diagnose.fallback": "The model file was missing, so a colour rule produced this result.",
                "cd.diagnose.howTitle": "How the diagnosis works",
                "cd.diagnose.how1": "Read the photo and resize it to 48×48 RGB.",
                "cd.diagnose.how2": "Run a trained SmallCNN over 8 disease/healthy classes.",
                "cd.diagnose.how3": "Fuse CNN probabilities with symptom keyword evidence (0.72 / 0.28).",
                "cd.diagnose.how4": "Return severity, organic and biocontrol plans, and a prevention calendar.",

                "cd.library.title": "Disease library",
                "cd.library.subtitle": "Eight classes with bilingual symptoms, causes, ecological treatments and a prevention calendar.",
                "cd.library.search": "Search",
                "cd.library.searchPlaceholder": "Name, pathogen, symptom or tag…",
                "cd.library.filterCrop": "Crop",
                "cd.library.allCrops": "All crops",
                "cd.library.filterGroup": "Symptom group",
                "cd.library.allGroups": "All groups",
                "cd.library.empty": "No matching disease",
                "cd.library.emptyText": "Try another keyword or clear the filters.",
                "cd.library.view": "View",
                "cd.library.symptoms": "Symptoms",
                "cd.library.causes": "Causes and drivers",
                "cd.library.treatment": "Treatment plan",
                "cd.library.calendar": "Prevention calendar",
                "cd.library.related": "Similar diseases in the same symptom group",
                "cd.library.evidence": "Knowledge evidence",

                "cd.history.title": "Field history",
                "cd.history.subtitle": "Every diagnosis is stored locally so you can compare seasons and blocks.",
                "cd.history.total": "Total diagnoses",
                "cd.history.unique": "unique diseases",
                "cd.history.classes": "classes available",
                "cd.history.avgConf": "Average confidence",
                "cd.history.topDisease": "Most frequent",
                "cd.history.records": "records",
                "cd.history.last": "Latest diagnosis",
                "cd.history.noRecords": "No records yet",
                "cd.history.empty": "No diagnosis history",
                "cd.history.emptyText": "Run your first diagnosis in the Diagnose view.",
                "cd.history.date": "Date",
                "cd.history.crop": "Crop / field",
                "cd.history.disease": "Disease",
                "cd.history.confidence": "Confidence",
                "cd.history.severity": "Severity",
                "cd.history.method": "Method",
                "cd.history.symptoms": "Recorded symptoms",
                "cd.history.top3": "Top-3 at diagnosis time",
                "cd.history.fusion": "Fusion weights",
                "cd.history.treatment": "Treatment plan",
                "cd.history.severityAdvice": "Severity advice",
                "cd.history.noImage": "This demo record has no stored image.",
                "cd.history.deleteConfirm": "Delete this diagnosis record? This cannot be undone.",
                "cd.history.deleted": "Record deleted.",

                "cd.method.title": "Method and model",
                "cd.method.subtitle": "A small convolutional network, transparent multimodal fusion, and honest metrics from a held-out test split.",
                "cd.method.ready": "Model loaded",
                "cd.method.fallback": "Colour fallback active",
                "cd.method.accuracy": "Test accuracy",
                "cd.method.classes": "Classes",
                "cd.method.input": "Input",
                "cd.method.params": "Parameters",
                "cd.method.training": "Training time",
                "cd.method.testSamples": "test samples",
                "cd.method.trainSamples": "training samples",
                "cd.method.epochs": "epochs",
                "cd.method.architecture": "CNN architecture",
                "cd.method.fusionTitle": "Fusion formula",
                "cd.method.fusionNote": "Weights are fixed and shown on every diagnosis, so the contribution of the image and the text can be audited.",
                "cd.method.loss": "Training loss curve",
                "cd.method.confusion": "Confusion matrix",
                "cd.method.confusionHint": "Rows: true class · columns: predicted",
                "cd.method.perClass": "Per-class metrics",
                "cd.method.class": "Class",
                "cd.method.precision": "Precision",
                "cd.method.recall": "Recall",
                "cd.method.f1": "F1",
                "cd.method.support": "Support",
                "cd.method.groups": "K-Means symptom groups",
                "cd.method.limitations": "Limitations",
            },
            zh: {
                "cd.diagnose.title": "叶片病害诊断",
                "cd.diagnose.subtitle": "上传叶片照片，可补充症状描述，获得 CNN + 关键词融合诊断与环保防治方案。",
                "cd.diagnose.offline": "离线模型",
                "cd.diagnose.photoTitle": "叶片照片",
                "cd.diagnose.dropTitle": "把叶片照片拖到这里",
                "cd.diagnose.dropHint": "单叶、清晰、光照均匀的近距离照片效果最好。",
                "cd.diagnose.choose": "选择文件",
                "cd.diagnose.noFile": "尚未选择照片。",
                "cd.diagnose.samples": "内置示例",
                "cd.diagnose.sampleHint": "示例图在训练时生成并保存在本地。",
                "cd.diagnose.detailsTitle": "症状与田块",
                "cd.diagnose.symptoms": "文字症状（可选）",
                "cd.diagnose.symptomsPlaceholder": "例如：水稻叶片上有梭形灰白病斑、褐色边缘，雨后扩散明显。",
                "cd.diagnose.symptomsHint": "关键词支持中英文匹配，并以 28% 的权重与图像概率融合。",
                "cd.diagnose.crop": "作物",
                "cd.diagnose.cropPlaceholder": "例如：水稻（留空则使用预测作物）",
                "cd.diagnose.field": "地块 / 田块",
                "cd.diagnose.fieldPlaceholder": "例如：北面稻田 3 号地块",
                "cd.diagnose.run": "诊断叶片",
                "cd.diagnose.running": "诊断中…",
                "cd.diagnose.needFile": "请先选择一张叶片照片。",
                "cd.diagnose.badType": "只支持图片文件。",
                "cd.diagnose.emptyTitle": "等待叶片照片",
                "cd.diagnose.emptyText": "上传照片或直接试内置示例；补充几个症状词能提升融合效果。",
                "cd.diagnose.verdict": "诊断结果",
                "cd.diagnose.confidence": "置信度",
                "cd.diagnose.top3": "Top-3 候选",
                "cd.diagnose.imagePart": "图像",
                "cd.diagnose.textPart": "文字",
                "cd.diagnose.rules": "颜色规则降级",
                "cd.diagnose.fusionTitle": "多模态融合",
                "cd.diagnose.textUsed": "已使用文字",
                "cd.diagnose.textUnused": "仅图像",
                "cd.diagnose.imageWeight": "图像权重",
                "cd.diagnose.textWeight": "症状权重",
                "cd.diagnose.matched": "命中的症状组",
                "cd.diagnose.noMatches": "没有匹配到症状关键词，因此文字没有改变结果。",
                "cd.diagnose.severityTitle": "严重度与扩散",
                "cd.diagnose.spread": "扩散风险",
                "cd.diagnose.window": "行动窗口",
                "cd.diagnose.advice": "建议措施",
                "cd.diagnose.severeTerms": "严重度关键词：",
                "cd.diagnose.treatment": "防治方案",
                "cd.diagnose.tabOrganic": "有机防治",
                "cd.diagnose.tabBio": "生物防治",
                "cd.diagnose.tabChemical": "化学安全",
                "cd.diagnose.chemicalNote": "化学方案仅为安全参考，请遵守当地法规、标签剂量与安全间隔期。",
                "cd.diagnose.calendar": "防治日历",
                "cd.diagnose.calendarHint": "按生育期",
                "cd.diagnose.evidence": "知识证据",
                "cd.diagnose.newDiagnosis": "重新诊断",
                "cd.diagnose.done": "诊断完成。",
                "cd.diagnose.fallback": "模型文件缺失，本次结果由颜色规则给出。",
                "cd.diagnose.howTitle": "诊断流程",
                "cd.diagnose.how1": "读取照片并缩放到 48×48 RGB。",
                "cd.diagnose.how2": "用训练好的 SmallCNN 判断 8 个病害/健康类别。",
                "cd.diagnose.how3": "把 CNN 概率与症状关键词证据按 0.72 / 0.28 融合。",
                "cd.diagnose.how4": "返回严重度、有机与生物防治方案以及防治日历。",

                "cd.library.title": "病害知识库",
                "cd.library.subtitle": "8 个类别的双语症状、病因、生态防治与防治日历。",
                "cd.library.search": "搜索",
                "cd.library.searchPlaceholder": "名称、病原、症状或标签…",
                "cd.library.filterCrop": "作物",
                "cd.library.allCrops": "全部作物",
                "cd.library.filterGroup": "症状组",
                "cd.library.allGroups": "全部分组",
                "cd.library.empty": "没有匹配的病害",
                "cd.library.emptyText": "换一个关键词或清除筛选条件。",
                "cd.library.view": "查看",
                "cd.library.symptoms": "症状",
                "cd.library.causes": "病因与诱因",
                "cd.library.treatment": "防治方案",
                "cd.library.calendar": "防治日历",
                "cd.library.related": "同症状组的相似病害",
                "cd.library.evidence": "知识证据",

                "cd.history.title": "田间历史",
                "cd.history.subtitle": "每次诊断都保存在本地，方便跨季节、跨地块对比。",
                "cd.history.total": "总诊断次数",
                "cd.history.unique": "种病害",
                "cd.history.classes": "个可用类别",
                "cd.history.avgConf": "平均置信度",
                "cd.history.topDisease": "最常诊断",
                "cd.history.records": "条记录",
                "cd.history.last": "最近一次",
                "cd.history.noRecords": "暂无记录",
                "cd.history.empty": "还没有诊断历史",
                "cd.history.emptyText": "先去诊断台完成第一次诊断。",
                "cd.history.date": "日期",
                "cd.history.crop": "作物 / 地块",
                "cd.history.disease": "病害",
                "cd.history.confidence": "置信度",
                "cd.history.severity": "严重度",
                "cd.history.method": "方法",
                "cd.history.symptoms": "记录的症状",
                "cd.history.top3": "诊断时的 Top-3",
                "cd.history.fusion": "融合权重",
                "cd.history.severityAdvice": "严重度建议",
                "cd.history.noImage": "该演示记录没有保存图片。",
                "cd.history.deleteConfirm": "确定删除这条诊断记录？删除后无法恢复。",
                "cd.history.deleted": "记录已删除。",

                "cd.method.title": "方法与模型",
                "cd.method.subtitle": "小型卷积网络、透明的多模态融合，以及在独立测试集上的真实指标。",
                "cd.method.ready": "模型已加载",
                "cd.method.fallback": "颜色规则降级",
                "cd.method.accuracy": "测试准确率",
                "cd.method.classes": "类别数",
                "cd.method.input": "输入",
                "cd.method.params": "参数量",
                "cd.method.training": "训练耗时",
                "cd.method.testSamples": "张测试样本",
                "cd.method.trainSamples": "张训练样本",
                "cd.method.epochs": "轮",
                "cd.method.architecture": "CNN 网络结构",
                "cd.method.fusionTitle": "融合公式",
                "cd.method.fusionNote": "权重固定并在每次诊断中公开，因此图像与文字各自的贡献都可以追溯。",
                "cd.method.loss": "训练损失曲线",
                "cd.method.confusion": "混淆矩阵",
                "cd.method.confusionHint": "行=真实类别 · 列=预测类别",
                "cd.method.perClass": "每类指标",
                "cd.method.class": "类别",
                "cd.method.precision": "精确率",
                "cd.method.recall": "召回率",
                "cd.method.f1": "F1",
                "cd.method.support": "样本数",
                "cd.method.groups": "K-Means 症状分组",
                "cd.method.limitations": "局限性",
            },
        },
    };
})();
