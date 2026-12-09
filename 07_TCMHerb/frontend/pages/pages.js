/* ==========================================================================
   pages.js —— 中医药方推荐与禁忌核查的四个业务视图

   视图结构：
   1. PrescriptionView：症状采集 → 贝叶斯排序 → 安全方案 / 阻断原因；
   2. SafetyCheckView：手工选择药材，运行十八反、十九畏、妊娠与超量核查；
   3. KnowledgeView：ECharts 知识图谱 + 方剂/药材/症状浏览器 + 详情面板；
   4. HistoryView：历史会诊列表、详情与删除。

   平台能力通过 window.AIP 访问（shell.js 在 pages.js 之后执行，
   因此这里只在组件运行时读取 AIP，不在文件加载阶段解构）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    // ↓ 取药材名称：优先当前语言，缺失时回退另一种语言。
    function herbName(item, locale) {
        // ↓ 防御空值。
        if (!item) return ""; // ↑ 没有数据时返回空串，避免模板报错。
        // ↓ 中文界面优先 name_zh。
        if (locale === "zh") return item.name_zh || item.name_en || ""; // ↑ 回退英文名。
        // ↓ 英文界面优先 name_en。
        return item.name_en || item.name_zh || ""; // ↑ 回退中文名。
    }

    // ↓ 取方剂名称，规则与药材一致。
    function formulaName(item, locale) {
        // ↓ 防御空值。
        if (!item) return ""; // ↑ 空对象返回空串。
        // ↓ 中文。
        if (locale === "zh") return item.name_zh || item.name_en || ""; // ↑ 回退英文。
        // ↓ 英文。
        return item.name_en || item.name_zh || ""; // ↑ 回退中文。
    }

    // ↓ 分数颜色：高分绿色、中分琥珀、低分红色。
    function scoreColor(score) {
        // ↓ 转数字。
        const value = Number(score) || 0; // ↑ 非数字按 0 处理。
        // ↓ 80 分以上绿色。
        if (value >= 80) return "#15803d"; // ↑ 安全高分。
        // ↓ 55 分以上琥珀色。
        if (value >= 55) return "#b45309"; // ↑ 中等匹配。
        // ↓ 其余红色。
        return "#b91c1c"; // ↑ 低匹配。
    }

    // ↓ 违规类型对应的徽标样式。
    function violationBadge(type) {
        // ↓ 十八反、十九畏属于严重阻断。
        if (type === "incompatibility" || type === "antagonism") return "badge-danger"; // ↑ 严重。
        // ↓ 妊娠、超量属于高风险。
        return "badge-warning"; // ↑ 高风险警告。
    }

    // ↓ 违规类型的中英文名称。
    function violationTypeLabel(type, locale) {
        // ↓ 词典。
        const map = {
            incompatibility: {en: "Eighteen incompatibilities", zh: "十八反"}, // ↑ 十八反。
            antagonism: {en: "Nineteen antagonisms", zh: "十九畏"}, // ↑ 十九畏。
            pregnancy: {en: "Pregnancy caution", zh: "妊娠禁忌"}, // ↑ 妊娠。
            overdose: {en: "Overdose", zh: "剂量超限"}, // ↑ 超量。
        }; // ↑ 映射表结束。
        // ↓ 取对应语言，未知类型原样返回。
        return (map[type] || {en: type, zh: type})[locale] || type; // ↑ 兜底。
    }

    // ↓ 四气英文映射：数据以中文存储，英文界面需要翻译。
    const NATURE_EN = {
        温: "Warm", // ↑ 温。
        微温: "Slightly warm", // ↑ 微温。
        热: "Hot", // ↑ 热。
        大热: "Very hot", // ↑ 大热。
        寒: "Cold", // ↑ 寒。
        微寒: "Slightly cold", // ↑ 微寒。
        凉: "Cool", // ↑ 凉。
        平: "Neutral", // ↑ 平。
    }; // ↑ 映射结束。

    // ↓ 五味英文映射。
    const FLAVOR_EN = {
        辛: "Pungent", // ↑ 辛。
        甘: "Sweet", // ↑ 甘。
        苦: "Bitter", // ↑ 苦。
        酸: "Sour", // ↑ 酸。
        咸: "Salty", // ↑ 咸。
        淡: "Bland", // ↑ 淡。
        涩: "Astringent", // ↑ 涩。
        微苦: "Slightly bitter", // ↑ 微苦。
        微辛: "Slightly pungent", // ↑ 微辛。
    }; // ↑ 映射结束。

    // ↓ 归经英文映射。
    const MERIDIAN_EN = {
        肺: "Lung", // ↑ 肺。
        心: "Heart", // ↑ 心。
        肝: "Liver", // ↑ 肝。
        脾: "Spleen", // ↑ 脾。
        胃: "Stomach", // ↑ 胃。
        肾: "Kidney", // ↑ 肾。
        大肠: "Large intestine", // ↑ 大肠。
        小肠: "Small intestine", // ↑ 小肠。
        膀胱: "Bladder", // ↑ 膀胱。
        胆: "Gallbladder", // ↑ 胆。
        三焦: "Triple burner", // ↑ 三焦。
        心包: "Pericardium", // ↑ 心包。
    }; // ↑ 映射结束。

    // ↓ 妊娠属性英文映射。
    const PREGNANCY_EN = {
        safe: "Safe", // ↑ 安全。
        caution: "Caution", // ↑ 慎用。
        forbidden: "Contraindicated", // ↑ 禁用。
    }; // ↑ 映射结束。

    // ↓ 毒性英文映射。
    const TOXICITY_EN = {
        none: "None", // ↑ 无毒。
        low: "Low", // ↑ 低毒。
        high: "High", // ↑ 高毒。
    }; // ↑ 映射结束。

    // ↓ 方剂分类英文映射。
    const CATEGORY_EN = {
        解表剂: "Exterior-releasing", // ↑ 解表剂。
        清热剂: "Heat-clearing", // ↑ 清热剂。
        和解剂: "Harmonizing", // ↑ 和解剂。
        补益剂: "Tonifying", // ↑ 补益剂。
        祛痰剂: "Phlegm-resolving", // ↑ 祛痰剂。
        温里剂: "Interior-warming", // ↑ 温里剂。
        祛湿剂: "Dampness-resolving", // ↑ 祛湿剂。
        理血剂: "Blood-regulating", // ↑ 理血剂。
        安神剂: "Spirit-calming", // ↑ 安神剂。
        泻下剂: "Purgative", // ↑ 泻下剂。
    }; // ↑ 映射结束。

    // ↓ 节点类型英文映射。
    const NODE_TYPE_EN = {
        formula: "Formula", // ↑ 方剂。
        herb: "Herb", // ↑ 药材。
        symptom: "Symptom", // ↑ 症状。
        pattern: "Tongue / pulse", // ↑ 舌脉。
    }; // ↑ 映射结束。

    // ↓ 四气显示：中文原样，英文查表。
    function natureText(value, locale) {
        // ↓ 中文或空值直接返回。
        if (locale === "zh" || !value) return value; // ↑ 原样。
        // ↓ 英文查表。
        return NATURE_EN[value] || value; // ↑ 未知值原样。
    }

    // ↓ 五味显示：数组逐项翻译后用斜杠连接。
    function flavorText(list, locale) {
        // ↓ 防御空值。
        const values = list || []; // ↑ 空数组。
        // ↓ 中文直接连接。
        if (locale === "zh") return values.join(" / "); // ↑ 中文。
        // ↓ 英文逐项翻译。
        return values.map((item) => FLAVOR_EN[item] || item).join(" / "); // ↑ 英文。
    }

    // ↓ 归经显示。
    function meridianText(list, locale) {
        // ↓ 防御空值。
        const values = list || []; // ↑ 空数组。
        // ↓ 中文直接连接。
        if (locale === "zh") return values.join(" / "); // ↑ 中文。
        // ↓ 英文逐项翻译。
        return values.map((item) => MERIDIAN_EN[item] || item).join(" / "); // ↑ 英文。
    }

    // ↓ 妊娠属性显示。
    function pregnancyText(value, locale) {
        // ↓ 中文直接返回。
        if (locale === "zh" || !value) return value; // ↑ 原样。
        // ↓ 英文查表。
        return PREGNANCY_EN[value] || value; // ↑ 未知值原样。
    }

    // ↓ 毒性显示。
    function toxicityText(value, locale) {
        // ↓ 中文直接返回。
        if (locale === "zh" || !value) return value; // ↑ 原样。
        // ↓ 英文查表。
        return TOXICITY_EN[value] || value; // ↑ 未知值原样。
    }

    // ↓ 方剂分类显示。
    function categoryText(value, locale) {
        // ↓ 中文直接返回。
        if (locale === "zh" || !value) return value; // ↑ 原样。
        // ↓ 英文查表。
        return CATEGORY_EN[value] || value; // ↑ 未知值原样。
    }

    // ↓ 节点类型显示。
    function nodeTypeText(value, locale) {
        // ↓ 英文查表。
        if (locale !== "zh") return NODE_TYPE_EN[value] || value; // ↑ 英文。
        // ↓ 中文映射。
        const map = {formula: "方剂", herb: "药材", symptom: "症状", pattern: "舌象脉象"}; // ↑ 中文表。
        // ↓ 返回。
        return map[value] || value; // ↑ 未知值原样。
    }

    /* ------------------------------------------------------------------
       一、方剂推荐台
       ------------------------------------------------------------------ */
    const PrescriptionView = {
        // ↓ 组件名。
        name: "TcmPrescription",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tcm.prescription') }}</h1>
            <p class="page-sub">{{ t('tcm.prescriptionSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="clearAll" :disabled="running"><Icon name="refresh" :size="15" /> {{ t('tcm.clear') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：症状采集 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tcm.intake') }}</div>
                <span class="badge badge-accent">{{ t('tcm.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('tcm.symptomSearch') }}</label>
                    <input class="input" v-model="symptomQuery" :placeholder="t('tcm.symptomSearchPlaceholder')" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('tcm.category') }}</label>
                    <select class="select" v-model="activeCategory">
                      <option value="all">{{ t('tcm.allCategories') }}</option>
                      <option v-for="cat in categories" :key="cat.id" :value="cat.id">{{ locale === 'zh' ? cat.name_zh : cat.name_en }}</option>
                    </select>
                  </div>
                </div>

                <!-- ↓ 已选症状：点击可移除 -->
                <div class="field" v-if="selected.length">
                  <label class="label">{{ t('tcm.selectedSymptoms') }} · {{ selected.length }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="id in selected" :key="id" class="chip" :style="chipStyle(id)" @click="toggleSymptom(id)">
                      {{ symptomName(id) }} <Icon name="x" :size="12" />
                    </span>
                  </div>
                </div>

                <!-- ↓ 症状选择区：按分类分组，可滚动 -->
                <div class="field">
                  <label class="label">{{ t('tcm.pickSymptoms') }}</label>
                  <div style="max-height:300px;overflow-y:auto;padding-right:4px;">
                    <div v-for="group in groupedSymptoms" :key="group.id" style="margin-bottom:12px;">
                      <div class="faint small" style="margin-bottom:6px;">{{ locale === 'zh' ? group.name_zh : group.name_en }}</div>
                      <div class="row" style="flex-wrap:wrap;gap:6px;">
                        <button type="button" v-for="s in group.items" :key="s.id" class="chip" :style="chipStyle(s.id)" @click="toggleSymptom(s.id)">
                          {{ locale === 'zh' ? s.name_zh : s.name_en }}
                        </button>
                      </div>
                    </div>
                    <div v-if="groupedSymptoms.length === 0" class="muted small">{{ t('tcm.noSymptoms') }}</div>
                  </div>
                </div>

                <!-- ↓ 自由文本：后端用中英文关键词做症状召回 -->
                <div class="field">
                  <label class="label">{{ t('tcm.freeText') }}</label>
                  <textarea class="textarea" v-model="freeText" rows="3" :placeholder="t('tcm.freeTextPlaceholder')"></textarea>
                  <div class="hint">{{ t('tcm.freeTextHint') }}</div>
                </div>

                <!-- ↓ 舌象与脉象 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('tcm.tongue') }}</label>
                    <select class="select" v-model="tongue">
                      <option value="">{{ t('tcm.none') }}</option>
                      <option v-for="item in tongues" :key="item.id" :value="item.id">{{ locale === 'zh' ? item.name_zh : item.name_en }}</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('tcm.pulse') }}</label>
                    <select class="select" v-model="pulse">
                      <option value="">{{ t('tcm.none') }}</option>
                      <option v-for="item in pulses" :key="item.id" :value="item.id">{{ locale === 'zh' ? item.name_zh : item.name_en }}</option>
                    </select>
                  </div>
                </div>

                <!-- ↓ 妊娠状态：影响妊娠禁忌规则 -->
                <div class="field">
                  <label class="row" style="gap:8px;cursor:pointer;">
                    <input type="checkbox" v-model="pregnant" />
                    <span class="small">{{ t('tcm.pregnant') }}</span>
                  </label>
                  <div class="hint">{{ t('tcm.pregnantHint') }}</div>
                </div>

                <div class="row between">
                  <div class="hint">{{ t('tcm.disclaimerShort') }}</div>
                  <div class="row">
                    <button class="btn btn-ghost" @click="clearAll" :disabled="running">{{ t('tcm.clear') }}</button>
                    <button class="btn btn-primary" :disabled="running || !canSubmit" @click="submitRecommend">
                      <span v-if="running" class="btn-spinner"></span>
                      <Icon v-else name="spark" :size="15" />
                      <span>{{ t('tcm.buildPlan') }}</span>
                    </button>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 方法说明 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tcm.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('tcm.step1') }}</li>
                  <li>{{ t('tcm.step2') }}</li>
                  <li>{{ t('tcm.step3') }}</li>
                  <li>{{ t('tcm.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：推荐结果 -->
          <div class="stack">
            <div v-if="!result" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="book" :size="26" /></div>
                <div class="empty-title">{{ t('tcm.emptyTitle') }}</div>
                <div class="empty-text">{{ t('tcm.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">Naive Bayes</span>
                  <span class="badge">Knowledge graph</span>
                  <span class="badge">Rule engine</span>
                </div>
              </div>
            </div>

            <template v-else>
              <!-- ↓ 安全方案 -->
              <section class="card" v-if="result.safe_plan">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.safePlan') }}</div>
                  <span class="badge badge-success">{{ t('tcm.safe') }}</span>
                </div>
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="strong" style="font-size:18px;">{{ formulaName(result.safe_plan) }}</div>
                      <div class="faint small">{{ result.safe_plan.pinyin }} · {{ sourceText(result.safe_plan) }}</div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('tcm.score') }}</div>
                      <div class="stat-value" :style="{ color: color(result.safe_plan.score) }">{{ result.safe_plan.score }}</div>
                    </div>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: result.safe_plan.score + '%', background: color(result.safe_plan.score) }"></div></div>
                  <div class="row mt-8" style="flex-wrap:wrap;gap:6px;">
                    <span class="badge">{{ t('tcm.naiveBayes') }} {{ Math.round(result.safe_plan.breakdown.nb_probability * 100) }}%</span>
                    <span class="badge">{{ t('tcm.coverage') }} {{ Math.round(result.safe_plan.breakdown.coverage * 100) }}%</span>
                    <span class="badge" :class="result.safe_plan.breakdown.tongue_match ? 'badge-success' : ''">{{ t('tcm.tongueMatch') }}</span>
                    <span class="badge" :class="result.safe_plan.breakdown.pulse_match ? 'badge-success' : ''">{{ t('tcm.pulseMatch') }}</span>
                  </div>
                  <p class="muted small mt-16">{{ locale === 'zh' ? result.safe_plan.indications_zh : result.safe_plan.indications_en }}</p>

                  <!-- ↓ 饮片与剂量 -->
                  <div class="table-wrap mt-16">
                    <table class="table">
                      <thead>
                        <tr>
                          <th>{{ t('tcm.herb') }}</th>
                          <th>{{ t('tcm.dose') }}</th>
                          <th>{{ t('tcm.role') }}</th>
                          <th></th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="ing in result.safe_plan.ingredients" :key="ing.herb_id">
                          <td>{{ locale === 'zh' ? ing.name_zh : ing.name_en }}</td>
                          <td class="mono">{{ ing.dose_text || (ing.dose_g + ' g') }}</td>
                          <td><span class="badge">{{ locale === 'zh' ? ing.role_zh : ing.role_en }}</span></td>
                          <td><span v-if="ing.over_limit" class="badge badge-danger">{{ t('tcm.overLimit') }}</span></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  <div class="grid grid-2 mt-16">
                    <div>
                      <div class="label">{{ t('tcm.decoction') }}</div>
                      <p class="small muted">{{ locale === 'zh' ? result.safe_plan.decoction_zh : result.safe_plan.decoction_en }}</p>
                    </div>
                    <div>
                      <div class="label">{{ t('tcm.cautions') }}</div>
                      <p class="small muted">{{ locale === 'zh' ? result.safe_plan.cautions_zh : result.safe_plan.cautions_en }}</p>
                    </div>
                  </div>
                  <div class="row between mt-16">
                    <span class="hint">{{ t('tcm.course') }} {{ locale === 'zh' ? result.safe_plan.course_zh : result.safe_plan.course_en }}</span>
                    <button class="btn btn-sm btn-ghost" @click="openDetail(result.safe_plan.id)">{{ t('tcm.viewDetail') }}</button>
                  </div>
                </div>
              </section>

              <!-- ↓ 全部被阻断时提示 -->
              <section class="card" v-if="!result.safe_plan">
                <div class="empty" style="padding:40px 24px;">
                  <div class="empty-icon" style="width:56px;height:56px;"><Icon name="alert" :size="26" /></div>
                  <div class="empty-title">{{ t('tcm.noSafePlan') }}</div>
                  <div class="empty-text">{{ t('tcm.noSafePlanText') }}</div>
                </div>
              </section>

              <!-- ↓ 安全备选 -->
              <section class="card" v-if="result.safe.length > 1">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.safeAlternatives') }}</div>
                  <span class="badge">{{ result.safe_total }} {{ t('tcm.candidates') }}</span>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="item in result.safe.slice(1)" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between">
                          <div>
                            <div class="strong small">{{ formulaName(item) }}</div>
                            <div class="faint small">{{ sourceText(item) }} · {{ item.pinyin }}</div>
                          </div>
                          <div class="mono small" :style="{ color: color(item.score) }">{{ item.score }}</div>
                        </div>
                        <div class="bar mt-8"><div class="bar-fill" :style="{ width: item.score + '%', background: color(item.score) }"></div></div>
                        <div class="row between mt-8">
                          <div class="row" style="gap:6px;">
                            <span class="badge">{{ t('tcm.coverage') }} {{ Math.round(item.breakdown.coverage * 100) }}%</span>
                            <span class="badge">{{ t('tcm.matched') }} {{ item.breakdown.matched_symptom_count }}</span>
                          </div>
                          <button class="btn btn-sm btn-ghost" @click="openDetail(item.id)">{{ t('tcm.viewDetail') }}</button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 被阻断的方剂与原因 -->
              <section class="card" v-if="result.blocked.length">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.blockedFormulas') }}</div>
                  <span class="badge badge-danger">{{ result.blocked.length }}</span>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="item in result.blocked" :key="item.id" class="card" style="box-shadow:none;border-color:var(--danger);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between">
                          <div>
                            <div class="strong small">{{ formulaName(item) }}</div>
                            <div class="faint small">{{ sourceText(item) }}</div>
                          </div>
                          <span class="badge badge-danger">{{ t('tcm.blocked') }}</span>
                        </div>
                        <div v-for="(v, i) in item.safety.violations" :key="i" style="margin-top:8px;">
                          <span class="badge" :class="badge(v.type)">{{ typeLabel(v.type) }}</span>
                          <span class="small strong" style="margin-left:6px;">{{ locale === 'zh' ? v.title_zh : v.title_en }}</span>
                          <div class="small muted" style="margin-top:2px;">{{ locale === 'zh' ? v.detail_zh : v.detail_en }}</div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 医学免责声明 -->
              <section class="card" style="border-color:var(--warning);">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.disclaimerTitle') }}</div>
                  <span class="badge badge-warning"><Icon name="alert" :size="13" /> {{ t('tcm.readMe') }}</span>
                </div>
                <div class="card-body">
                  <p class="small muted" style="margin:0;">{{ disclaimer }}</p>
                </div>
              </section>
            </template>
          </div>
        </div>

        <!-- ↓ 方剂详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ formulaName(detail) }} · {{ detail.pinyin }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('tcm.indications') }}</div>
                  <p class="small muted">{{ locale === 'zh' ? detail.indications_zh : detail.indications_en }}</p>
                  <div class="label mt-16">{{ t('tcm.ingredients') }}</div>
                  <div class="table-wrap">
                    <table class="table">
                      <thead><tr><th>{{ t('tcm.herb') }}</th><th>{{ t('tcm.dose') }}</th><th>{{ t('tcm.role') }}</th></tr></thead>
                      <tbody>
                        <tr v-for="ing in detail.ingredients" :key="ing.herb_id">
                          <td>{{ locale === 'zh' ? ing.name_zh : ing.name_en }}</td>
                          <td class="mono">{{ ing.dose_text || (ing.dose_g + ' g') }}</td>
                          <td><span class="badge">{{ locale === 'zh' ? ing.role_zh : ing.role_en }}</span></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('tcm.decoction') }}</div>
                  <p class="small muted">{{ locale === 'zh' ? detail.decoction_zh : detail.decoction_en }}</p>
                  <div class="label mt-16">{{ t('tcm.cautions') }}</div>
                  <p class="small muted">{{ locale === 'zh' ? detail.cautions_zh : detail.cautions_en }}</p>
                  <div class="label mt-16">{{ t('tcm.safetyStatus') }}</div>
                  <span class="badge" :class="detail.safety.safe ? 'badge-success' : 'badge-danger'">
                    {{ detail.safety.safe ? t('tcm.safe') : t('tcm.blocked') }}
                  </span>
                  <div v-for="(v, i) in detail.safety.violations" :key="i" class="small muted" style="margin-top:6px;">
                    <span class="badge" :class="badge(v.type)">{{ typeLabel(v.type) }}</span>
                    {{ locale === 'zh' ? v.title_zh : v.title_en }}
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('tcm.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API。
                symptoms: [], // ↑ 全部症状。
                tongues: [], // ↑ 舌象。
                pulses: [], // ↑ 脉象。
                categories: [], // ↑ 症状分类。
                selected: [], // ↑ 已选症状 ID。
                freeText: "", // ↑ 自由文本。
                tongue: "", // ↑ 舌象 ID。
                pulse: "", // ↑ 脉象 ID。
                pregnant: false, // ↑ 妊娠状态。
                symptomQuery: "", // ↑ 症状搜索词。
                activeCategory: "all", // ↑ 当前分类。
                result: null, // ↑ 推荐结果。
                running: false, // ↑ 请求中。
                detail: null, // ↑ 详情弹窗。
            }; // ↑ 数据对象结束。
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前界面语言。
                return window.AIP.state.locale; // ↑ 由平台切换。
            },
            t() {
                // ↓ 翻译函数。
                return window.AIP.t; // ↑ 平台 i18n。
            },
            filteredSymptoms() {
                // ↓ 搜索词小写。
                const keyword = (this.symptomQuery || "").trim().toLowerCase(); // ↑ 去空格。
                // ↓ 逐项过滤。
                return this.symptoms.filter((item) => {
                    // ↓ 分类过滤。
                    const categoryOk = this.activeCategory === "all" || item.category === this.activeCategory; // ↑ 是否命中分类。
                    // ↓ 关键词过滤。
                    const keywordOk = !keyword || (item.name_en || "").toLowerCase().indexOf(keyword) >= 0 || (item.name_zh || "").indexOf(keyword) >= 0; // ↑ 中英文都匹配。
                    // ↓ 两个条件同时满足。
                    return categoryOk && keywordOk; // ↑ 返回布尔。
                }); // ↑ filter 结束。
            },
            groupedSymptoms() {
                // ↓ 结果分组。
                const groups = []; // ↑ 初始化。
                // ↓ 分类映射。
                const map = {}; // ↑ 分类 ID -> 分组。
                // ↓ 初始化分类。
                this.categories.forEach((cat) => {
                    // ↓ 建立空分组。
                    map[cat.id] = {id: cat.id, name_en: cat.name_en, name_zh: cat.name_zh, items: []}; // ↑ 保留双语名称。
                }); // ↑ forEach 结束。
                // ↓ 填充症状。
                this.filteredSymptoms.forEach((item) => {
                    // ↓ 找到分组。
                    const group = map[item.category]; // ↑ 可能为空。
                    // ↓ 存在才加入。
                    if (group) group.items.push(item); // ↑ 追加。
                }); // ↑ forEach 结束。
                // ↓ 按分类顺序输出非空分组。
                this.categories.forEach((cat) => {
                    // ↓ 非空才显示。
                    if (map[cat.id] && map[cat.id].items.length) groups.push(map[cat.id]); // ↑ 追加。
                }); // ↑ forEach 结束。
                // ↓ 返回。
                return groups; // ↑ 分组列表。
            },
            canSubmit() {
                // ↓ 至少有一个症状、自由文本、舌象或脉象。
                return this.selected.length > 0 || this.freeText.trim().length > 0 || !!this.tongue || !!this.pulse; // ↑ 布尔。
            },
            disclaimer() {
                // ↓ 从后端结果取双语声明，没有结果时用默认文案。
                const text = this.result && this.result.disclaimer ? this.result.disclaimer : null; // ↑ 防御空。
                // ↓ 按语言返回。
                if (text) return this.locale === "zh" ? text.zh : text.en; // ↑ 后端声明。
                // ↓ 兜底文案。
                return this.locale === "zh" ? "本系统仅用于教学演示，不能替代医生诊断与处方。" : "This is a teaching prototype, not medical advice."; // ↑ 兜底。
            },
        },
        // ↓ 挂载时加载症状目录。
        mounted() {
            // ↓ 请求。
            this.loadCatalog(); // ↑ 只加载一次。
        },
        // ↓ 方法。
        methods: {
            // ↓ 名称工具。
            formulaName(item) {
                // ↓ 复用全局函数。
                return formulaName(item, this.locale); // ↑ 当前语言。
            },
            // ↓ 药材名称。
            hName(item) {
                // ↓ 复用全局函数。
                return herbName(item, this.locale); // ↑ 当前语言。
            },
            // ↓ 方剂出处：英文界面优先 source_en。
            sourceText(item) {
                // ↓ 中文优先 source。
                if (this.locale === "zh") return (item && (item.source || item.source_en)) || ""; // ↑ 中文出处。
                // ↓ 英文优先 source_en。
                return (item && (item.source_en || item.source)) || ""; // ↑ 英文出处。
            },
            // ↓ 症状名称。
            symptomName(id) {
                // ↓ 查找症状。
                const item = this.symptoms.find((symptom) => symptom.id === id); // ↑ 线性查找。
                // ↓ 返回双语名称。
                return item ? (this.locale === "zh" ? item.name_zh : item.name_en) : id; // ↑ 兜底 ID。
            },
            // ↓ 分数颜色。
            color(score) {
                // ↓ 复用全局函数。
                return scoreColor(score); // ↑ 颜色字符串。
            },
            // ↓ 徽标样式。
            badge(type) {
                // ↓ 复用全局函数。
                return violationBadge(type); // ↑ 样式名。
            },
            // ↓ 类型文案。
            typeLabel(type) {
                // ↓ 复用全局函数。
                return violationTypeLabel(type, this.locale); // ↑ 当前语言。
            },
            // ↓ 症状 chip 的选中样式。
            chipStyle(id) {
                // ↓ 未选中返回空对象。
                if (this.selected.indexOf(id) < 0) return {}; // ↑ 默认样式。
                // ↓ 选中时用主题色描边与浅背景。
                return {
                    borderColor: window.AIP.accent(), // ↑ 主题色。
                    color: window.AIP.accent(), // ↑ 文字颜色。
                    background: "var(--surface-2)", // ↑ 浅色背景。
                }; // ↑ 返回样式。
            },
            // ↓ 加载目录。
            async loadCatalog() {
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/symptoms"); // ↑ 症状、舌象、脉象。
                    // ↓ 保存。
                    this.symptoms = data.symptoms || []; // ↑ 症状。
                    // ↓ 舌象。
                    this.tongues = data.tongues || []; // ↑ 舌象。
                    // ↓ 脉象。
                    this.pulses = data.pulses || []; // ↑ 脉象。
                    // ↓ 分类。
                    this.categories = data.categories || []; // ↑ 分类。
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error"); // ↑ 平台 toast。
                }
            },
            // ↓ 切换症状。
            toggleSymptom(id) {
                // ↓ 找到下标。
                const index = this.selected.indexOf(id); // ↑ 不存在为 -1。
                // ↓ 已选则移除。
                if (index >= 0) this.selected.splice(index, 1); // ↑ 删除。
                // ↓ 否则加入。
                else this.selected.push(id); // ↑ 追加。
            },
            // ↓ 清空全部输入。
            clearAll() {
                // ↓ 清空症状。
                this.selected = []; // ↑ 空数组。
                // ↓ 清空文本。
                this.freeText = ""; // ↑ 空串。
                // ↓ 清空舌象。
                this.tongue = ""; // ↑ 空串。
                // ↓ 清空脉象。
                this.pulse = ""; // ↑ 空串。
                // ↓ 取消妊娠。
                this.pregnant = false; // ↑ 布尔。
                // ↓ 清空搜索。
                this.symptomQuery = ""; // ↑ 空串。
                // ↓ 回到全部分类。
                this.activeCategory = "all"; // ↑ 默认分类。
                // ↓ 清空结果。
                this.result = null; // ↑ 无结果。
                // ↓ 关闭详情。
                this.detail = null; // ↑ 关闭弹窗。
            },
            // ↓ 提交推荐。
            async submitRecommend() {
                // ↓ 防重复。
                if (this.running) return; // ↑ 已请求中。
                // ↓ 校验。
                if (!this.canSubmit) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("tcm.needInput"), "error"); // ↑ 至少一项。
                    // ↓ 结束。
                    return; // ↑ 不发送。
                }
                // ↓ 进入加载。
                this.running = true; // ↑ 禁用按钮。
                // ↓ try。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/recommend", {
                        symptoms: this.selected, // ↑ 症状 ID。
                        free_text: this.freeText, // ↑ 自由文本。
                        tongue: this.tongue, // ↑ 舌象。
                        pulse: this.pulse, // ↑ 脉象。
                        pregnant: this.pregnant, // ↑ 妊娠。
                    }); // ↑ 请求结束。
                    // ↓ 保存结果。
                    this.result = data; // ↑ 整个响应。
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("tcm.recommendDone"), "success"); // ↑ 成功提示。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                } finally {
                    // ↓ 结束加载。
                    this.running = false; // ↑ 恢复按钮。
                }
            },
            // ↓ 打开方剂详情。
            async openDetail(formulaId) {
                // ↓ 防重复请求。
                if (!formulaId) return; // ↑ 无 ID。
                // ↓ try。
                try {
                    // ↓ 请求详情，带上妊娠状态以便安全核查一致。
                    const data = await window.AIP.api.get("/api/domain/formulas/" + encodeURIComponent(formulaId) + "?pregnant=" + (this.pregnant ? "1" : "0")); // ↑ 详情接口。
                    // ↓ 保存。
                    this.detail = data.formula; // ↑ 方剂详情。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                // ↓ 清空。
                this.detail = null; // ↑ 关闭弹窗。
            },
        },
    };

    /* ------------------------------------------------------------------
       二、安全核查器
       ------------------------------------------------------------------ */
    const SafetyCheckView = {
        // ↓ 组件名。
        name: "TcmSafetyCheck",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tcm.safetyChecker') }}</h1>
            <p class="page-sub">{{ t('tcm.safetySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="resetAll"><Icon name="refresh" :size="15" /> {{ t('tcm.clear') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：药材选择 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tcm.chooseHerbs') }}</div>
                <span class="badge badge-accent">{{ herbs.length }} {{ t('tcm.herbs') }}</span>
              </div>
              <div class="card-body">
                <div class="field">
                  <label class="label">{{ t('tcm.searchHerbs') }}</label>
                  <input class="input" v-model="query" :placeholder="t('tcm.searchHerbsPlaceholder')" />
                </div>
                <div style="max-height:260px;overflow-y:auto;padding-right:4px;">
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <button type="button" v-for="item in filteredHerbs" :key="item.id" class="chip" :style="chipStyle(item.id)" @click="toggleHerb(item)">
                      {{ name(item) }} · {{ natureText(item.nature) }}
                    </button>
                  </div>
                  <div v-if="filteredHerbs.length === 0" class="muted small">{{ t('tcm.noHerbs') }}</div>
                </div>
              </div>
            </section>

            <!-- ↓ 已选药材与剂量 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tcm.selectedHerbs') }}</div>
                <span class="badge">{{ selected.length }}</span>
              </div>
              <div class="card-body">
                <div v-if="selected.length === 0" class="muted small">{{ t('tcm.noSelectedHerbs') }}</div>
                <div v-for="item in selected" :key="item.id" class="between" style="padding:6px 0;border-bottom:1px solid var(--line);">
                  <div>
                    <div class="strong small">{{ name(item) }}</div>
                    <div class="faint small">{{ natureText(item.nature) }} · {{ flavorText(item.flavor) }} · {{ t('tcm.maxDose') }} {{ item.max_dose_g }} g</div>
                  </div>
                  <div class="row">
                    <input class="input" style="width:82px;" type="number" min="0" step="0.5" v-model.number="item.dose" />
                    <span class="faint small">g</span>
                    <button class="icon-btn" @click="removeHerb(item.id)"><Icon name="x" :size="14" /></button>
                  </div>
                </div>
                <div class="field mt-16">
                  <label class="row" style="gap:8px;cursor:pointer;">
                    <input type="checkbox" v-model="pregnant" />
                    <span class="small">{{ t('tcm.pregnant') }}</span>
                  </label>
                </div>
                <div class="row between">
                  <div class="hint">{{ t('tcm.checkHint') }}</div>
                  <button class="btn btn-primary" :disabled="running || selected.length === 0" @click="runCheck">
                    <span v-if="running" class="btn-spinner"></span>
                    <Icon v-else name="shield" :size="15" />
                    <span>{{ t('tcm.runCheck') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 快速示例 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('tcm.quickExamples') }}</div></div>
              <div class="card-body">
                <div class="row" style="flex-wrap:wrap;gap:6px;">
                  <button type="button" v-for="ex in examples" :key="ex.key" class="chip" @click="applyExample(ex)">{{ ex.label }}</button>
                </div>
                <div class="hint mt-8">{{ t('tcm.exampleHint') }}</div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：核查结果 -->
          <div class="stack">
            <div v-if="!result" class="card">
              <div class="empty" style="padding:52px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="shield" :size="26" /></div>
                <div class="empty-title">{{ t('tcm.checkEmptyTitle') }}</div>
                <div class="empty-text">{{ t('tcm.checkEmptyText') }}</div>
              </div>
            </div>

            <template v-else>
              <!-- ↓ 结论横幅 -->
              <section class="card" :style="{ borderColor: result.safe ? 'var(--success)' : 'var(--danger)' }">
                <div class="card-body">
                  <div class="between">
                    <div>
                      <div class="stat-label">{{ t('tcm.checkResult') }}</div>
                      <div class="row" style="gap:10px;margin-top:4px;">
                        <span class="badge" :class="result.safe ? 'badge-success' : 'badge-danger'">
                          {{ result.safe ? t('tcm.safeCombination') : t('tcm.unsafeCombination') }}
                        </span>
                        <span class="mono small faint">{{ result.violation_count }} {{ t('tcm.violations') }}</span>
                      </div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('tcm.pregnant') }}</div>
                      <div class="stat-value" style="font-size:20px;">{{ result.pregnant ? t('tcm.yes') : t('tcm.no') }}</div>
                    </div>
                  </div>
                  <p v-if="result.safe" class="small muted mt-8" style="margin-bottom:0;">{{ t('tcm.noViolation') }}</p>
                </div>
              </section>

              <!-- ↓ 违规原因 -->
              <section class="card" v-if="!result.safe">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.blockedReasons') }}</div>
                  <span class="badge badge-danger">{{ result.violations.length }}</span>
                </div>
                <div class="card-body">
                  <div class="stack">
                    <div v-for="v in result.violations" :key="v.rule_id" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:12px 14px;">
                        <div class="between">
                          <span class="badge" :class="badge(v.type)">{{ typeLabel(v.type) }}</span>
                          <span class="faint small mono">{{ v.rule_id }}</span>
                        </div>
                        <div class="strong small mt-8">{{ locale === 'zh' ? v.title_zh : v.title_en }}</div>
                        <p class="small muted" style="margin:6px 0 0;">{{ locale === 'zh' ? v.detail_zh : v.detail_en }}</p>
                        <div v-if="v.dose_g" class="small faint" style="margin-top:4px;">{{ t('tcm.dose') }} {{ v.dose_g }} g / {{ t('tcm.maxDose') }} {{ v.limit_g }} g</div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 参与核查的药材 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('tcm.checkedHerbs') }}</div></div>
                <div class="card-body">
                  <div class="table-wrap">
                    <table class="table">
                      <thead><tr><th>{{ t('tcm.herb') }}</th><th>{{ t('tcm.nature') }}</th><th>{{ t('tcm.dose') }}</th><th>{{ t('tcm.maxDose') }}</th><th>{{ t('tcm.pregnancyRule') }}</th></tr></thead>
                      <tbody>
                        <tr v-for="item in result.herbs" :key="item.id">
                          <td>{{ name(item) }}</td>
                          <td>{{ natureText(item.nature) }}</td>
                          <td class="mono">{{ result.doses[item.id] || 0 }} g</td>
                          <td class="mono">{{ item.max_dose_g }} g</td>
                          <td><span class="badge" :class="item.pregnancy === 'forbidden' ? 'badge-danger' : (item.pregnancy === 'caution' ? 'badge-warning' : 'badge-success')">{{ pregnancyText(item.pregnancy) }}</span></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </section>

              <!-- ↓ 规则引擎轨迹 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.ruleEngineTrace') }}</div>
                  <span class="badge badge-accent">forward chaining</span>
                </div>
                <div class="card-body">
                  <div class="grid grid-3">
                    <div class="stat-card" style="box-shadow:none;">
                      <div class="stat-label">{{ t('tcm.ruleCount') }}</div>
                      <div class="stat-value" style="font-size:20px;">{{ result.trace.rule_count }}</div>
                    </div>
                    <div class="stat-card" style="box-shadow:none;">
                      <div class="stat-label">{{ t('tcm.factCount') }}</div>
                      <div class="stat-value" style="font-size:20px;">{{ result.trace.fact_count }}</div>
                    </div>
                    <div class="stat-card" style="box-shadow:none;">
                      <div class="stat-label">{{ t('tcm.derivedCount') }}</div>
                      <div class="stat-value" style="font-size:20px;">{{ result.trace.derived_count }}</div>
                    </div>
                  </div>
                  <div class="stack mt-8" style="max-height:180px;overflow-y:auto;">
                    <div v-for="(step, i) in result.trace.steps" :key="i" class="small mono faint">{{ step.derived }}</div>
                  </div>
                </div>
              </section>

              <!-- ↓ 医学免责声明 -->
              <section class="card" style="border-color:var(--warning);">
                <div class="card-head">
                  <div class="card-title">{{ t('tcm.disclaimerTitle') }}</div>
                  <span class="badge badge-warning"><Icon name="alert" :size="13" /> {{ t('tcm.readMe') }}</span>
                </div>
                <div class="card-body">
                  <p class="small muted" style="margin:0;">{{ disclaimer }}</p>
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
                AIP: window.AIP, // ↑ 平台 API。
                herbs: [], // ↑ 药材库。
                rules: null, // ↑ 规则库。
                query: "", // ↑ 搜索词。
                selected: [], // ↑ 已选药材（含剂量）。
                pregnant: false, // ↑ 妊娠状态。
                running: false, // ↑ 请求中。
                result: null, // ↑ 核查结果。
            }; // ↑ 数据结束。
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale; // ↑ 平台状态。
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t; // ↑ 平台函数。
            },
            filteredHerbs() {
                // ↓ 搜索词。
                const keyword = (this.query || "").trim().toLowerCase(); // ↑ 小写。
                // ↓ 过滤。
                return this.herbs.filter((item) => {
                    // ↓ 空关键词返回全部。
                    if (!keyword) return true; // ↑ 全部。
                    // ↓ 中英文名、拼音、功效、别名。
                    const haystack = [item.name_en, item.name_zh, item.pinyin, item.functions_en, item.functions_zh, (item.aliases || []).join(" ")].join(" ").toLowerCase(); // ↑ 拼接。
                    // ↓ 包含匹配。
                    return haystack.indexOf(keyword) >= 0; // ↑ 布尔。
                }); // ↑ filter 结束。
            },
            examples() {
                // ↓ 没有规则时返回空。
                if (!this.rules) return []; // ↑ 防御。
                // ↓ 结果。
                const list = []; // ↑ 初始化。
                // ↓ 第一对十八反。
                const fan = (this.rules.incompatibilities || [])[0]; // ↑ 取第一条。
                // ↓ 存在则加入示例。
                if (fan) {
                    // ↓ 加入。
                    list.push({
                        key: "fan", // ↑ 唯一键。
                        a: fan.a, // ↑ 第一味药。
                        b: fan.b, // ↑ 第二味药。
                        pregnant: false, // ↑ 非妊娠。
                        label: this.locale === "zh" ? "十八反：" + fan.a_name_zh + " + " + fan.b_name_zh : "Incompatibility: " + fan.a_name_en + " + " + fan.b_name_en, // ↑ 文案。
                    }); // ↑ push 结束。
                }
                // ↓ 第一对十九畏。
                const wei = (this.rules.antagonisms || [])[0]; // ↑ 第一条。
                // ↓ 存在则加入。
                if (wei) {
                    // ↓ 加入。
                    list.push({
                        key: "wei", // ↑ 键。
                        a: wei.a, // ↑ 第一味。
                        b: wei.b, // ↑ 第二味。
                        pregnant: false, // ↑ 非妊娠。
                        label: this.locale === "zh" ? "十九畏：" + wei.a_name_zh + " + " + wei.b_name_zh : "Antagonism: " + wei.a_name_en + " + " + wei.b_name_en, // ↑ 文案。
                    }); // ↑ push 结束。
                }
                // ↓ 妊娠示例。
                const preg = (this.rules.pregnancy_cautions || [])[0]; // ↑ 第一条妊娠规则。
                // ↓ 加入。
                if (preg) {
                    // ↓ push。
                    list.push({
                        key: "preg", // ↑ 键。
                        a: preg.herb, // ↑ 药材。
                        b: "", // ↑ 单味。
                        pregnant: true, // ↑ 妊娠。
                        label: this.locale === "zh" ? "妊娠禁忌：" + preg.herb_name_zh : "Pregnancy: " + preg.herb_name_en, // ↑ 文案。
                    }); // ↑ push 结束。
                }
                // ↓ 超量示例。
                const over = (this.rules.overdose_limits || [])[0]; // ↑ 第一条超量规则。
                // ↓ 加入。
                if (over) {
                    // ↓ push。
                    list.push({
                        key: "over", // ↑ 键。
                        a: over.herb, // ↑ 药材。
                        b: "", // ↑ 单味。
                        pregnant: false, // ↑ 非妊娠。
                        label: this.locale === "zh" ? "超量：" + over.herb_name_zh : "Overdose: " + over.herb_name_en, // ↑ 文案。
                    }); // ↑ push 结束。
                }
                // ↓ 返回。
                return list; // ↑ 示例列表。
            },
            disclaimer() {
                // ↓ 后端返回声明。
                const text = this.result && this.result.disclaimer ? this.result.disclaimer : null; // ↑ 防御。
                // ↓ 按语言。
                if (text) return this.locale === "zh" ? text.zh : text.en; // ↑ 后端声明。
                // ↓ 兜底。
                return this.locale === "zh" ? "本系统仅用于教学演示，不能替代医生诊断与处方。" : "This is a teaching prototype, not medical advice."; // ↑ 兜底。
            },
        },
        // ↓ 挂载时加载药材与规则。
        mounted() {
            // ↓ 加载。
            this.loadCatalog(); // ↑ 只加载一次。
        },
        // ↓ 方法。
        methods: {
            // ↓ 药材名称。
            name(item) {
                // ↓ 复用全局。
                return herbName(item, this.locale); // ↑ 当前语言。
            },
            // ↓ 四气显示。
            natureText(value) {
                // ↓ 复用全局映射。
                return natureText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 五味显示。
            flavorText(value) {
                // ↓ 复用全局映射。
                return flavorText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 妊娠属性显示。
            pregnancyText(value) {
                // ↓ 复用全局映射。
                return pregnancyText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 类型文案。
            typeLabel(type) {
                // ↓ 复用全局。
                return violationTypeLabel(type, this.locale); // ↑ 当前语言。
            },
            // ↓ 徽标样式。
            badge(type) {
                // ↓ 复用全局。
                return violationBadge(type); // ↑ 样式。
            },
            // ↓ chip 选中样式。
            chipStyle(id) {
                // ↓ 是否已选。
                const found = this.selected.some((item) => item.id === id); // ↑ 查找。
                // ↓ 未选返回空。
                if (!found) return {}; // ↑ 默认。
                // ↓ 选中样式。
                return {
                    borderColor: window.AIP.accent(), // ↑ 主题色。
                    color: window.AIP.accent(), // ↑ 文字。
                    background: "var(--surface-2)", // ↑ 背景。
                }; // ↑ 返回。
            },
            // ↓ 加载目录。
            async loadCatalog() {
                // ↓ try。
                try {
                    // ↓ 并行请求药材与规则。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/herbs"), // ↑ 药材库。
                        window.AIP.api.get("/api/domain/rules"), // ↑ 规则库。
                    ]); // ↑ 并行结束。
                    // ↓ 保存药材。
                    this.herbs = results[0].items || []; // ↑ 药材列表。
                    // ↓ 保存规则。
                    this.rules = results[1]; // ↑ 规则对象。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                }
            },
            // ↓ 切换药材。
            toggleHerb(item) {
                // ↓ 查找已选。
                const index = this.selected.findIndex((row) => row.id === item.id); // ↑ -1 表示未选。
                // ↓ 已选则移除。
                if (index >= 0) {
                    // ↓ 删除。
                    this.selected.splice(index, 1); // ↑ 移除。
                    // ↓ 结束。
                    return; // ↑ 不继续。
                }
                // ↓ 加入，默认剂量取参考上限。
                this.selected.push({
                    id: item.id, // ↑ 药材 ID。
                    name_en: item.name_en, // ↑ 英文名。
                    name_zh: item.name_zh, // ↑ 中文名。
                    pinyin: item.pinyin, // ↑ 拼音。
                    nature: item.nature, // ↑ 四气。
                    flavor: item.flavor || [], // ↑ 五味。
                    meridians: item.meridians || [], // ↑ 归经。
                    max_dose_g: item.max_dose_g, // ↑ 上限。
                    pregnancy: item.pregnancy, // ↑ 妊娠属性。
                    toxicity: item.toxicity, // ↑ 毒性。
                    functions_en: item.functions_en, // ↑ 英文功效。
                    functions_zh: item.functions_zh, // ↑ 中文功效。
                    aliases: item.aliases || [], // ↑ 别名。
                    dose: item.max_dose_g || 0, // ↑ 默认剂量。
                }); // ↑ push 结束。
            },
            // ↓ 移除药材。
            removeHerb(id) {
                // ↓ 过滤。
                this.selected = this.selected.filter((item) => item.id !== id); // ↑ 保留其他。
            },
            // ↓ 应用示例。
            applyExample(example) {
                // ↓ 清空已选。
                this.selected = []; // ↑ 空数组。
                // ↓ 找第一味药。
                const first = this.herbs.find((item) => item.id === example.a); // ↑ 查找。
                // ↓ 存在则加入。
                if (first) {
                    // ↓ 默认剂量超量示例需要乘二，其他用上限。
                    const dose = example.key === "over" ? first.max_dose_g * 2 : first.max_dose_g; // ↑ 剂量。
                    // ↓ 加入。
                    this.selected.push({...first, dose: dose}); // ↑ 展开并覆盖剂量。
                }
                // ↓ 第二味药。
                if (example.b) {
                    // ↓ 查找。
                    const second = this.herbs.find((item) => item.id === example.b); // ↑ 查找。
                    // ↓ 存在则加入。
                    if (second) this.selected.push({...second, dose: second.max_dose_g}); // ↑ 展开并覆盖剂量。
                }
                // ↓ 设置妊娠状态。
                this.pregnant = !!example.pregnant; // ↑ 示例可能要求妊娠。
                // ↓ 清空旧结果。
                this.result = null; // ↑ 等待重新核查。
                // ↓ 提示。
                window.AIP.toast(window.AIP.t("tcm.exampleLoaded"), "info"); // ↑ 已载入。
            },
            // ↓ 重置。
            resetAll() {
                // ↓ 清空已选。
                this.selected = []; // ↑ 空数组。
                // ↓ 清空结果。
                this.result = null; // ↑ 无结果。
                // ↓ 取消妊娠。
                this.pregnant = false; // ↑ 布尔。
                // ↓ 清空搜索。
                this.query = ""; // ↑ 空串。
            },
            // ↓ 运行核查。
            async runCheck() {
                // ↓ 防重复。
                if (this.running) return; // ↑ 已请求。
                // ↓ 至少一味药。
                if (this.selected.length === 0) {
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("tcm.pickAtLeastOne"), "error"); // ↑ 错误。
                    // ↓ 结束。
                    return; // ↑ 不发送。
                }
                // ↓ 载入。
                this.running = true; // ↑ 禁用按钮。
                // ↓ try。
                try {
                    // ↓ 构造剂量对象。
                    const doses = {}; // ↑ 空对象。
                    // ↓ 遍历已选。
                    this.selected.forEach((item) => {
                        // ↓ 剂量。
                        doses[item.id] = Number(item.dose) || 0; // ↑ 数字。
                    }); // ↑ forEach 结束。
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/check", {
                        herbs: this.selected.map((item) => item.id), // ↑ 药材 ID 列表。
                        doses: doses, // ↑ 剂量。
                        pregnant: this.pregnant, // ↑ 妊娠。
                    }); // ↑ 请求结束。
                    // ↓ 保存。
                    this.result = data; // ↑ 核查结果。
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("tcm.checkDone"), "success"); // ↑ 成功。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                } finally {
                    // ↓ 恢复。
                    this.running = false; // ↑ 恢复按钮。
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、知识图谱与知识浏览器
       ------------------------------------------------------------------ */
    const KnowledgeView = {
        // ↓ 组件名。
        name: "TcmKnowledge",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tcm.knowledge') }}</h1>
            <p class="page-sub">{{ t('tcm.knowledgeSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="showFull"><Icon name="grid" :size="15" /> {{ t('tcm.showFull') }}</button>
            <button class="btn btn-ghost" @click="resetFocus"><Icon name="refresh" :size="15" /> {{ t('tcm.graphReset') }}</button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 图谱 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('tcm.graph') }}</div>
              <div class="row">
                <span class="badge">{{ graph.counts.nodes }} {{ t('tcm.nodes') }}</span>
                <span class="badge">{{ graph.counts.edges }} {{ t('tcm.edges') }}</span>
              </div>
            </div>
            <div class="card-body">
              <div v-if="loadingGraph" class="table-empty">{{ t('tcm.loading') }}</div>
              <div ref="graph" class="chart lg" v-show="!loadingGraph"></div>
              <div v-if="graphEmpty" class="empty">
                <div class="empty-title">{{ t('tcm.noResults') }}</div>
              </div>
              <div class="hint mt-8">{{ t('tcm.graphHint') }}</div>
            </div>
          </section>

          <!-- ↓ 详情与浏览器 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tcm.nodeDetail') }}</div>
                <span class="badge" v-if="selected">{{ nodeTypeText(selected.type) }}</span>
              </div>
              <div class="card-body">
                <div v-if="!selected" class="muted small">{{ t('tcm.clickNode') }}</div>
                <template v-else>
                  <!-- ↓ 方剂详情 -->
                  <div v-if="showFormulaDetail">
                    <div class="strong" style="font-size:17px;">{{ formulaName(detail) }}</div>
                    <div class="faint small">{{ detail.pinyin }} · {{ sourceText(detail) }}</div>
                    <p class="small muted mt-8">{{ locale === 'zh' ? detail.indications_zh : detail.indications_en }}</p>
                    <div class="row mt-8" style="gap:6px;flex-wrap:wrap;">
                      <span class="badge" :class="detail.safety.safe ? 'badge-success' : 'badge-danger'">{{ detail.safety.safe ? t('tcm.safe') : t('tcm.blocked') }}</span>
                      <span class="badge">{{ detail.ingredient_count }} {{ t('tcm.ingredients') }}</span>
                      <span class="badge">{{ detail.symptom_count }} {{ t('tcm.symptoms') }}</span>
                    </div>
                    <div class="label mt-16">{{ t('tcm.ingredients') }}</div>
                    <div class="table-wrap">
                      <table class="table">
                        <thead><tr><th>{{ t('tcm.herb') }}</th><th>{{ t('tcm.dose') }}</th></tr></thead>
                        <tbody>
                          <tr v-for="ing in detail.ingredients" :key="ing.herb_id">
                            <td>{{ locale === 'zh' ? ing.name_zh : ing.name_en }}</td>
                            <td class="mono">{{ ing.dose_text || (ing.dose_g + ' g') }}</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                    <div class="label mt-16">{{ t('tcm.decoction') }}</div>
                    <p class="small muted">{{ locale === 'zh' ? detail.decoction_zh : detail.decoction_en }}</p>
                  </div>

                  <!-- ↓ 药材详情 -->
                  <div v-else-if="showHerbDetail">
                    <div class="strong" style="font-size:17px;">{{ name(detail.herb) }}</div>
                    <div class="faint small">{{ detail.herb.pinyin }}</div>
                    <div class="grid grid-2 mt-8">
                      <div class="kv"><span class="faint">{{ t('tcm.nature') }}</span><span>{{ natureText(detail.herb.nature) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('tcm.flavor') }}</span><span>{{ flavorText(detail.herb.flavor) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('tcm.meridians') }}</span><span>{{ meridianText(detail.herb.meridians) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('tcm.maxDose') }}</span><span class="mono">{{ detail.herb.max_dose_g }} g</span></div>
                      <div class="kv"><span class="faint">{{ t('tcm.toxicity') }}</span><span>{{ toxicityText(detail.herb.toxicity) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('tcm.pregnancyRule') }}</span><span>{{ pregnancyText(detail.herb.pregnancy) }}</span></div>
                    </div>
                    <p class="small muted mt-8">{{ locale === 'zh' ? detail.herb.functions_zh : detail.herb.functions_en }}</p>
                    <div class="label mt-16">{{ t('tcm.containedFormulas') }}</div>
                    <div class="row" style="flex-wrap:wrap;gap:6px;">
                      <span v-for="item in detail.formulas.slice(0, 8)" :key="item.id" class="chip">{{ formulaName(item) }}</span>
                    </div>
                    <div v-if="detail.conflicts.length" class="label mt-16">{{ t('tcm.conflicts') }}</div>
                    <div v-for="item in detail.conflicts" :key="item.rule_id" class="small muted" style="margin-top:4px;">
                      <span class="badge badge-danger">{{ item.type === 'incompatibility' ? t('tcm.incompatibility') : t('tcm.antagonism') }}</span>
                      {{ locale === 'zh' ? item.other_name_zh : item.other_name_en }}
                    </div>
                  </div>

                  <!-- ↓ 症状详情 -->
                  <div v-else-if="showSymptomDetail">
                    <div class="strong" style="font-size:17px;">{{ locale === 'zh' ? detail.name_zh : detail.name_en }}</div>
                    <div class="faint small">{{ t('tcm.symptomDetail') }}</div>
                    <div class="kv mt-8"><span class="faint">{{ t('tcm.category') }}</span><span>{{ locale === 'zh' ? (detail.meta.category_zh || detail.meta.category) : (detail.meta.category_en || detail.meta.category) }}</span></div>
                  </div>

                  <!-- ↓ 舌象/脉象详情 -->
                  <div v-else>
                    <div class="strong" style="font-size:17px;">{{ locale === 'zh' ? selected.name_zh : selected.name_en }}</div>
                    <div class="faint small">{{ selected.meta.kind === 'tongue' ? t('tcm.tongue') : t('tcm.pulse') }}</div>
                  </div>
                </template>
                <div class="hint mt-16" style="border-top:1px solid var(--line);padding-top:8px;">{{ t('tcm.disclaimerShort') }}</div>
              </div>
            </section>

            <!-- ↓ 知识浏览器 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('tcm.browser') }}</div>
                <span class="badge">{{ browserItems.length }}</span>
              </div>
              <div class="card-body">
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <button type="button" class="chip" :style="tabStyle('formulas')" @click="tab = 'formulas'">{{ t('tcm.formulas') }} {{ formulas.length }}</button>
                  <button type="button" class="chip" :style="tabStyle('herbs')" @click="tab = 'herbs'">{{ t('tcm.herbs') }} {{ herbs.length }}</button>
                  <button type="button" class="chip" :style="tabStyle('symptoms')" @click="tab = 'symptoms'">{{ t('tcm.symptoms') }} {{ symptoms.length }}</button>
                </div>
                <div class="field mt-8">
                  <input class="input" v-model="browserQuery" :placeholder="t('tcm.search')" />
                </div>
                <div style="max-height:260px;overflow-y:auto;">
                  <button type="button" v-for="item in browserItems" :key="item.key" class="nav-item" style="color:var(--muted);background:var(--surface-2);margin-bottom:4px;" @click="focusItem(item)">
                    <Icon :name="tab === 'formulas' ? 'book' : (tab === 'herbs' ? 'activity' : 'dot')" :size="14" />
                    <span class="small">{{ item.label }}</span>
                    <span class="badge" style="margin-left:auto;">{{ item.meta }}</span>
                  </button>
                  <div v-if="browserItems.length === 0" class="muted small">{{ t('tcm.noResults') }}</div>
                </div>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API。
                graph: {nodes: [], edges: [], counts: {nodes: 0, edges: 0}}, // ↑ 图谱数据。
                chart: null, // ↑ ECharts 实例。
                selected: null, // ↑ 当前选中节点。
                detailKind: "", // ↑ 详情类型。
                detail: null, // ↑ 详情数据。
                formulas: [], // ↑ 方剂列表。
                herbs: [], // ↑ 药材列表。
                symptoms: [], // ↑ 症状列表。
                tab: "formulas", // ↑ 浏览器标签。
                browserQuery: "", // ↑ 浏览器搜索词。
                loadingGraph: false, // ↑ 图谱加载中。
            }; // ↑ 数据结束。
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale; // ↑ 平台状态。
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t; // ↑ 平台函数。
            },
            graphEmpty() {
                // ↓ 不在加载且没有节点时显示空状态。
                return !this.loadingGraph && this.graph.nodes.length === 0; // ↑ 布尔。
            },
            showFormulaDetail() {
                // ↓ 方剂详情：类型匹配且数据存在。
                return this.detailKind === "formula" && !!this.detail; // ↑ 布尔。
            },
            showHerbDetail() {
                // ↓ 药材详情。
                return this.detailKind === "herb" && !!this.detail; // ↑ 布尔。
            },
            showSymptomDetail() {
                // ↓ 症状详情。
                return this.detailKind === "symptom" && !!this.detail; // ↑ 布尔。
            },
            browserItems() {
                // ↓ 源列表。
                let source = []; // ↑ 初始化。
                // ↓ 方剂。
                if (this.tab === "formulas") {
                    // ↓ 映射。
                    source = this.formulas.map((item) => ({
                        key: "f:" + item.id, // ↑ 节点 ID。
                        type: "formula", // ↑ 类型。
                        id: item.id, // ↑ 原始 ID。
                        label: formulaName(item, this.locale), // ↑ 名称。
                        meta: categoryText(item.category, this.locale), // ↑ 分类。
                    })); // ↑ map 结束。
                    // ↓ 药材。
                } else if (this.tab === "herbs") {
                    // ↓ 映射。
                    source = this.herbs.map((item) => ({
                        key: "h:" + item.id, // ↑ 节点 ID。
                        type: "herb", // ↑ 类型。
                        id: item.id, // ↑ 原始 ID。
                        label: herbName(item, this.locale), // ↑ 名称。
                        meta: natureText(item.nature, this.locale), // ↑ 四气。
                    })); // ↑ map 结束。
                    // ↓ 症状。
                } else {
                    // ↓ 映射。
                    source = this.symptoms.map((item) => ({
                        key: "s:" + item.id, // ↑ 节点 ID。
                        type: "symptom", // ↑ 类型。
                        id: item.id, // ↑ 原始 ID。
                        label: this.locale === "zh" ? item.name_zh : item.name_en, // ↑ 名称。
                        meta: this.locale === "zh" ? (item.category_zh || item.category) : (item.category_en || item.category), // ↑ 分类。
                    })); // ↑ map 结束。
                }
                // ↓ 搜索词。
                const keyword = (this.browserQuery || "").trim().toLowerCase(); // ↑ 小写。
                // ↓ 无关键词直接返回。
                if (!keyword) return source; // ↑ 全部。
                // ↓ 过滤。
                return source.filter((item) => item.label.toLowerCase().indexOf(keyword) >= 0); // ↑ 包含匹配。
            },
        },
        // ↓ 挂载：加载知识库与初始图谱。
        mounted() {
            // ↓ 初始化。
            this.loadAll(); // ↑ 异步加载。
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 有实例则销毁。
            if (this.chart) this.chart.dispose(); // ↑ 释放 canvas。
        },
        // ↓ 方法。
        methods: {
            // ↓ 方剂名称。
            formulaName(item) {
                // ↓ 复用全局。
                return formulaName(item, this.locale); // ↑ 当前语言。
            },
            // ↓ 药材名称。
            name(item) {
                // ↓ 复用全局。
                return herbName(item, this.locale); // ↑ 当前语言。
            },
            // ↓ 四气显示。
            natureText(value) {
                // ↓ 复用全局映射。
                return natureText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 五味显示。
            flavorText(value) {
                // ↓ 复用全局映射。
                return flavorText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 归经显示。
            meridianText(value) {
                // ↓ 复用全局映射。
                return meridianText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 妊娠属性显示。
            pregnancyText(value) {
                // ↓ 复用全局映射。
                return pregnancyText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 毒性显示。
            toxicityText(value) {
                // ↓ 复用全局映射。
                return toxicityText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 方剂分类显示。
            categoryText(value) {
                // ↓ 复用全局映射。
                return categoryText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 节点类型显示。
            nodeTypeText(value) {
                // ↓ 复用全局映射。
                return nodeTypeText(value, this.locale); // ↑ 当前语言。
            },
            // ↓ 方剂出处显示。
            sourceText(item) {
                // ↓ 中文优先 source。
                if (this.locale === "zh") return (item && (item.source || item.source_en)) || ""; // ↑ 中文出处。
                // ↓ 英文优先 source_en。
                return (item && (item.source_en || item.source)) || ""; // ↑ 英文出处。
            },
            // ↓ 标签样式。
            tabStyle(tab) {
                // ↓ 当前标签高亮。
                if (this.tab !== tab) return {}; // ↑ 默认样式。
                // ↓ 高亮样式。
                return {
                    borderColor: window.AIP.accent(), // ↑ 主题色。
                    color: window.AIP.accent(), // ↑ 文字。
                    background: "var(--surface-2)", // ↑ 背景。
                }; // ↑ 返回。
            },
            // ↓ 加载全部数据。
            async loadAll() {
                // ↓ try。
                try {
                    // ↓ 并行请求三个目录。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/formulas"), // ↑ 方剂。
                        window.AIP.api.get("/api/domain/herbs"), // ↑ 药材。
                        window.AIP.api.get("/api/domain/symptoms"), // ↑ 症状。
                    ]); // ↑ 并行结束。
                    // ↓ 方剂。
                    this.formulas = results[0].items || []; // ↑ 列表。
                    // ↓ 药材。
                    this.herbs = results[1].items || []; // ↑ 列表。
                    // ↓ 症状。
                    this.symptoms = results[2].symptoms || []; // ↑ 列表。
                    // ↓ 默认聚焦第一首方剂。
                    const first = this.formulas[0] ? this.formulas[0].id : ""; // ↑ 取 ID。
                    // ↓ 加载图谱。
                    await this.loadGraph(first ? "f:" + first : "", first ? 1 : 0); // ↑ 焦点子图或全图。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                }
            },
            // ↓ 加载图谱。
            async loadGraph(focus, depth) {
                // ↓ 加载中。
                this.loadingGraph = true; // ↑ 可用于扩展 loading 状态。
                // ↓ try。
                try {
                    // ↓ 构造 URL：有焦点走 focus，否则全图。
                    const url = focus
                        ? "/api/domain/graph?focus=" + encodeURIComponent(focus) + "&depth=" + (depth || 1)
                        : "/api/domain/graph?scope=full"; // ↑ 两种模式。
                    // ↓ 请求。
                    const data = await window.AIP.api.get(url); // ↑ 图谱。
                    // ↓ 保存。
                    this.graph = data; // ↑ 整个响应。
                    // ↓ 渲染。
                    this.$nextTick(this.renderGraph); // ↑ 等 DOM 更新。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                } finally {
                    // ↓ 结束。
                    this.loadingGraph = false; // ↑ 恢复。
                }
            },
            // ↓ 显示全图。
            showFull() {
                // ↓ 清空选中。
                this.selected = null; // ↑ 无节点。
                // ↓ 清空详情。
                this.detail = null; // ↑ 无详情。
                // ↓ 加载全图。
                this.loadGraph("", 0); // ↑ 全图。
            },
            // ↓ 回到第一首方剂的焦点视图。
            resetFocus() {
                // ↓ 取第一首方剂。
                const first = this.formulas[0] ? this.formulas[0].id : ""; // ↑ ID。
                // ↓ 加载。
                this.loadGraph(first ? "f:" + first : "", first ? 1 : 0); // ↑ 子图。
            },
            // ↓ 点击浏览器条目。
            async focusItem(item) {
                // ↓ 加载焦点子图。
                await this.loadGraph(item.key, 1); // ↑ 1 跳。
                // ↓ 在新图谱中找节点。
                const node = this.graph.nodes.find((row) => row.id === item.key); // ↑ 查找。
                // ↓ 找到则选中。
                if (node) {
                    // ↓ 保存。
                    this.selected = node; // ↑ 当前节点。
                    // ↓ 加载详情。
                    this.loadDetail(node); // ↑ 详情。
                }
            },
            // ↓ 节点名称。
            nodeName(node) {
                // ↓ 按语言。
                return this.locale === "zh" ? (node.name_zh || node.name_en) : (node.name_en || node.name_zh); // ↑ 双语回退。
            },
            // ↓ 节点颜色。
            nodeColor(node) {
                // ↓ 方剂用主题色。
                if (node.type === "formula") return window.AIP.accent(); // ↑ 主题色。
                // ↓ 药材绿色。
                if (node.type === "herb") return "#0f766e"; // ↑ 青绿。
                // ↓ 症状琥珀色。
                if (node.type === "symptom") return "#b45309"; // ↑ 琥珀。
                // ↓ 舌脉灰色。
                return "#64748b"; // ↑ 灰蓝。
            },
            // ↓ 渲染图谱。
            renderGraph() {
                // ↓ 容器不存在或 ECharts 未加载则返回。
                if (!this.$refs.graph || typeof echarts === "undefined") return; // ↑ 防御。
                // ↓ 节点数据。
                const nodes = this.graph.nodes.map((node) => ({
                    id: node.id, // ↑ 节点 ID。
                    name: this.nodeName(node), // ↑ 当前语言名称。
                    symbolSize: node.symbol_size || 16, // ↑ 大小。
                    category: node.category, // ↑ 分类下标。
                    itemStyle: {color: this.nodeColor(node)}, // ↑ 颜色。
                    label: {show: node.type === "formula", fontSize: 10, color: "#64748b"}, // ↑ 只默认显示方剂名。
                    raw: node, // ↑ 原始数据。
                })); // ↑ map 结束。
                // ↓ 边数据。
                const links = this.graph.edges.map((edge) => ({
                    source: edge.source, // ↑ 起点。
                    target: edge.target, // ↑ 终点。
                    value: this.locale === "zh" ? edge.label_zh : edge.label_en, // ↑ 关系名。
                    lineStyle: {
                        color: edge.severity === "critical" ? "#dc2626" : "#cbd5e1", // ↑ 禁忌红色，普通灰色。
                        width: edge.severity === "critical" ? 1.8 : 1.1, // ↑ 禁忌线更粗。
                        curveness: 0.08, // ↑ 轻微弯曲，减少重叠。
                        type: edge.severity === "critical" ? "dashed" : "solid", // ↑ 禁忌虚线。
                    }, // ↑ 线样式结束。
                })); // ↑ map 结束。
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent", // ↑ 透明背景，跟随主题。
                    tooltip: {
                        formatter: (params) => {
                            // ↓ 边显示关系名。
                            if (params.dataType === "edge") return params.data.value; // ↑ 关系。
                            // ↓ 节点显示名称。
                            return params.name; // ↑ 节点名。
                        }, // ↑ formatter 结束。
                    }, // ↑ tooltip 结束。
                    series: [{
                        type: "graph", // ↑ 关系图。
                        layout: "force", // ↑ 力导向布局。
                        roam: true, // ↑ 支持缩放平移。
                        draggable: true, // ↑ 节点可拖动。
                        data: nodes, // ↑ 节点。
                        links: links, // ↑ 边。
                        label: {show: false, fontSize: 10, color: "#64748b"}, // ↑ 全局默认隐藏标签。
                        force: {repulsion: 260, edgeLength: [70, 140], gravity: 0.07}, // ↑ 力学参数。
                        emphasis: {focus: "adjacency", lineStyle: {width: 2.4}}, // ↑ 高亮邻接。
                    }], // ↑ series 结束。
                }; // ↑ option 结束。
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose(); // ↑ 释放 canvas。
                // ↓ 初始化。
                this.chart = window.AIP.chart(this.$refs.graph, option); // ↑ 平台图表助手。
                // ↓ 点击节点。
                if (this.chart) {
                    // ↓ 绑定事件。
                    this.chart.on("click", (params) => {
                        // ↓ 只处理节点。
                        if (params.dataType !== "node") return; // ↑ 忽略边。
                        // ↓ 找到原始节点。
                        const node = this.graph.nodes.find((row) => row.id === params.data.id); // ↑ 查找。
                        // ↓ 存在则选中。
                        if (node) {
                            // ↓ 保存。
                            this.selected = node; // ↑ 当前节点。
                            // ↓ 加载详情。
                            this.loadDetail(node); // ↑ 详情。
                        }
                    }); // ↑ 事件结束。
                }
            },
            // ↓ 加载节点详情。
            async loadDetail(node) {
                // ↓ 先清空旧详情。
                this.detail = null; // ↑ 空值。
                // ↓ 方剂。
                if (node.type === "formula") {
                    // ↓ 设置类型。
                    this.detailKind = "formula"; // ↑ 类型。
                    // ↓ try。
                    try {
                        // ↓ 请求。
                        const data = await window.AIP.api.get("/api/domain/formulas/" + encodeURIComponent(node.raw_id)); // ↑ 方剂详情。
                        // ↓ 保存。
                        this.detail = data.formula; // ↑ 详情。
                    } catch (err) {
                        // ↓ 错误。
                        window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                    }
                    // ↓ 结束。
                    return; // ↑ 不继续。
                }
                // ↓ 药材。
                if (node.type === "herb") {
                    // ↓ 类型。
                    this.detailKind = "herb"; // ↑ 类型。
                    // ↓ try。
                    try {
                        // ↓ 请求。
                        const data = await window.AIP.api.get("/api/domain/herbs/" + encodeURIComponent(node.raw_id)); // ↑ 药材详情。
                        // ↓ 保存。
                        this.detail = data; // ↑ 整个响应。
                    } catch (err) {
                        // ↓ 错误。
                        window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                    }
                    // ↓ 结束。
                    return; // ↑ 不继续。
                }
                // ↓ 症状。
                if (node.type === "symptom") {
                    // ↓ 类型。
                    this.detailKind = "symptom"; // ↑ 类型。
                    // ↓ 直接用节点数据。
                    this.detail = node; // ↑ 节点自带 meta。
                    // ↓ 结束。
                    return; // ↑ 不继续。
                }
                // ↓ 舌象/脉象。
                this.detailKind = "pattern"; // ↑ 类型。
                // ↓ 直接用节点。
                this.detail = node; // ↑ 节点自带 meta。
            },
        },
    };

    /* ------------------------------------------------------------------
       四、历史会诊
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "TcmHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('tcm.history') }}</h1>
            <p class="page-sub">{{ t('tcm.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('tcm.refresh') }}</button>
          </div>
        </div>

        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('tcm.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('tcm.noHistory') }}</div>
              <div class="empty-text">{{ t('tcm.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('tcm.topFormula') }}</th>
                    <th>{{ t('tcm.score') }}</th>
                    <th>{{ t('tcm.safeCount') }}</th>
                    <th>{{ t('tcm.blockedCount') }}</th>
                    <th>{{ t('tcm.pregnant') }}</th>
                    <th>{{ t('tcm.createdAt') }}</th>
                    <th class="right">{{ t('tcm.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td><span class="badge badge-accent">{{ locale === 'zh' ? item.top_formula_name_zh : item.top_formula_name_en }}</span></td>
                    <td class="mono">{{ item.top_score }}</td>
                    <td class="mono">{{ item.safe_count }}</td>
                    <td class="mono">{{ item.blocked_count }}</td>
                    <td>{{ item.pregnant ? t('tcm.yes') : t('tcm.no') }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('tcm.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('tcm.delete') }}</button>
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
              <div class="modal-title">{{ t('tcm.historyDetail') }} · #{{ detail.id }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="row" style="flex-wrap:wrap;gap:6px;">
                <span v-for="s in querySymptoms" :key="s.id" class="chip">{{ locale === 'zh' ? s.name_zh : s.name_en }}</span>
                <span v-if="detail.query.tongue" class="badge badge-accent">{{ locale === 'zh' ? detail.query.tongue.name_zh : detail.query.tongue.name_en }}</span>
                <span v-if="detail.query.pulse" class="badge badge-accent">{{ locale === 'zh' ? detail.query.pulse.name_zh : detail.query.pulse.name_en }}</span>
                <span class="badge" :class="detail.pregnant ? 'badge-warning' : ''">{{ t('tcm.pregnant') }}：{{ detail.pregnant ? t('tcm.yes') : t('tcm.no') }}</span>
              </div>
              <p v-if="detail.query.free_text" class="small muted mt-8">{{ t('tcm.freeTextShort') }}：{{ detail.query.free_text }}</p>

              <div class="grid grid-2 mt-16">
                <div>
                  <div class="label">{{ t('tcm.safePlan') }}</div>
                  <div v-if="safePlan" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <div class="strong small">{{ formulaName(safePlan) }}</div>
                        <span class="mono small" :style="{ color: color(safePlan.score) }">{{ safePlan.score }}</span>
                      </div>
                      <p class="small muted" style="margin:6px 0 0;">{{ locale === 'zh' ? safePlan.indications_zh : safePlan.indications_en }}</p>
                      <div class="table-wrap mt-8">
                        <table class="table">
                          <thead><tr><th>{{ t('tcm.herb') }}</th><th>{{ t('tcm.dose') }}</th></tr></thead>
                          <tbody>
                            <tr v-for="ing in safePlan.ingredients" :key="ing.herb_id">
                              <td>{{ locale === 'zh' ? ing.name_zh : ing.name_en }}</td>
                              <td class="mono">{{ ing.dose_text || (ing.dose_g + ' g') }}</td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                      <p class="small muted mt-8">{{ locale === 'zh' ? safePlan.decoction_zh : safePlan.decoction_en }}</p>
                    </div>
                  </div>
                  <div v-else class="muted small">{{ t('tcm.noSafePlan') }}</div>
                </div>
                <div>
                  <div class="label">{{ t('tcm.blockedFormulas') }}</div>
                  <div v-if="blockedItems.length === 0" class="muted small">{{ t('tcm.noBlocked') }}</div>
                  <div v-for="item in blockedItems" :key="item.id" class="card" style="box-shadow:none;background:var(--surface-2);margin-bottom:6px;">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="strong small">{{ formulaName(item) }}</div>
                      <div v-for="(v, i) in item.safety.violations" :key="i" class="small muted" style="margin-top:4px;">
                        <span class="badge" :class="badge(v.type)">{{ typeLabel(v.type) }}</span>
                        {{ locale === 'zh' ? v.title_zh : v.title_en }}
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <section class="card mt-16" style="border-color:var(--warning);">
                <div class="card-body">
                  <p class="small muted" style="margin:0;">{{ disclaimer }}</p>
                </div>
              </section>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="close">{{ t('tcm.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP, // ↑ 平台 API。
                items: [], // ↑ 历史列表。
                loading: false, // ↑ 加载中。
                detail: null, // ↑ 详情。
            }; // ↑ 数据结束。
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 语言。
                return window.AIP.state.locale; // ↑ 平台状态。
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t; // ↑ 平台函数。
            },
            querySymptoms() {
                // ↓ 防御空详情。
                if (!this.detail || !this.detail.query) return []; // ↑ 空数组。
                // ↓ 返回症状。
                return this.detail.query.symptoms || []; // ↑ 双语症状。
            },
            safePlan() {
                // ↓ 防御空详情。
                if (!this.detail || !this.detail.results) return null; // ↑ 无结果。
                // ↓ 安全方案。
                return this.detail.results.safe_plan || null; // ↑ 可能为空。
            },
            blockedItems() {
                // ↓ 防御。
                if (!this.detail || !this.detail.results) return []; // ↑ 空数组。
                // ↓ 被阻断方案。
                return this.detail.results.blocked || []; // ↑ 列表。
            },
            disclaimer() {
                // ↓ 后端声明。
                const text = this.detail && this.detail.results ? this.detail.results.disclaimer : null; // ↑ 防御。
                // ↓ 按语言。
                if (text) return this.locale === "zh" ? text.zh : text.en; // ↑ 后端声明。
                // ↓ 兜底。
                return this.locale === "zh" ? "本系统仅用于教学演示，不能替代医生诊断与处方。" : "This is a teaching prototype, not medical advice."; // ↑ 兜底。
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load(); // ↑ 列表。
        },
        // ↓ 方法。
        methods: {
            // ↓ 方剂名称。
            formulaName(item) {
                // ↓ 复用全局。
                return formulaName(item, this.locale); // ↑ 当前语言。
            },
            // ↓ 分数颜色。
            color(score) {
                // ↓ 复用全局。
                return scoreColor(score); // ↑ 颜色。
            },
            // ↓ 徽标。
            badge(type) {
                // ↓ 复用全局。
                return violationBadge(type); // ↑ 样式。
            },
            // ↓ 类型文案。
            typeLabel(type) {
                // ↓ 复用全局。
                return violationTypeLabel(type, this.locale); // ↑ 当前语言。
            },
            // ↓ 时间格式化。
            fmtDate(value) {
                // ↓ 复用平台格式化。
                return window.AIP.fmtDate(value); // ↑ 本地时间。
            },
            // ↓ 加载列表。
            async load() {
                // ↓ 加载中。
                this.loading = true; // ↑ 显示 loading。
                // ↓ try。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/history"); // ↑ 历史列表。
                    // ↓ 保存。
                    this.items = data.items || []; // ↑ 列表。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                } finally {
                    // ↓ 结束。
                    this.loading = false; // ↑ 恢复。
                }
            },
            // ↓ 打开详情。
            async open(item) {
                // ↓ try。
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/history/" + item.id); // ↑ 详情。
                    // ↓ 保存。
                    this.detail = data.consultation; // ↑ 会诊详情。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                }
            },
            // ↓ 关闭详情。
            close() {
                // ↓ 清空。
                this.detail = null; // ↑ 关闭弹窗。
            },
            // ↓ 删除。
            async remove(item) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(window.AIP.t("tcm.delete"), window.AIP.t("tcm.deleteConfirm"), true); // ↑ 确认框。
                // ↓ 取消。
                if (!ok) return; // ↑ 不删除。
                // ↓ try。
                try {
                    // ↓ 请求。
                    await window.AIP.api.del("/api/domain/history/" + item.id); // ↑ 删除。
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("tcm.deleted"), "success"); // ↑ 成功。
                    // ↓ 刷新。
                    this.load(); // ↑ 重新加载。
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error"); // ↑ 平台提示。
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、注册
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入方剂推荐台。
        home: "prescription",
        // ↓ 四个业务视图。
        views: [
            {
                key: "prescription",
                icon: "spark",
                label: {en: "Prescription console", zh: "方剂推荐台"},
                roles: ["user", "admin"],
                component: PrescriptionView
            }, // ↑ 推荐台。
            {
                key: "safety",
                icon: "shield",
                label: {en: "Safety checker", zh: "安全核查"},
                roles: ["user", "admin"],
                component: SafetyCheckView
            }, // ↑ 安全核查。
            {
                key: "knowledge",
                icon: "activity",
                label: {en: "Knowledge graph", zh: "知识图谱"},
                roles: ["user", "admin"],
                component: KnowledgeView
            }, // ↑ 知识图谱。
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史会诊"},
                roles: ["user", "admin"],
                component: HistoryView
            }, // ↑ 历史。
        ],
        // ↓ 双语文案。
        i18n: {
            en: {
                "tcm.prescription": "Prescription console",
                "tcm.prescriptionSub": "Select symptoms, tongue and pulse. The model ranks classical formulas, then the rule engine blocks any unsafe combination.",
                "tcm.intake": "Symptom intake",
                "tcm.offline": "Offline model",
                "tcm.symptomSearch": "Search symptoms",
                "tcm.symptomSearchPlaceholder": "e.g. fever, cough, insomnia",
                "tcm.category": "Category",
                "tcm.allCategories": "All categories",
                "tcm.selectedSymptoms": "Selected symptoms",
                "tcm.pickSymptoms": "Pick symptoms",
                "tcm.noSymptoms": "No symptom matches this filter.",
                "tcm.freeText": "Describe your discomfort (optional)",
                "tcm.freeTextPlaceholder": "e.g. chills and fever without sweating, headache and body ache for two days",
                "tcm.freeTextHint": "Free text is mapped to known symptoms by bilingual keyword matching.",
                "tcm.tongue": "Tongue",
                "tcm.pulse": "Pulse",
                "tcm.none": "Not specified",
                "tcm.pregnant": "Pregnancy",
                "tcm.pregnantHint": "When checked, pregnancy cautions are enforced by the rule engine.",
                "tcm.buildPlan": "Build safe plan",
                "tcm.needInput": "Please select a symptom, a tongue, a pulse, or describe your symptoms.",
                "tcm.clear": "Clear",
                "tcm.howItWorks": "How the recommendation works",
                "tcm.step1": "Symptoms, tongue and pulse are converted into binary features.",
                "tcm.step2": "A Naive Bayes model scores every classical formula.",
                "tcm.step3": "Coverage and tongue/pulse matches add transparent rule bonuses.",
                "tcm.step4": "A forward-chaining rule engine blocks eighteen incompatibilities, nineteen antagonisms, pregnancy risks and overdose.",
                "tcm.emptyTitle": "Ready for consultation",
                "tcm.emptyText": "Choose the symptoms that match the patient. The console will return a ranked, safety-checked plan.",
                "tcm.safePlan": "Safe plan",
                "tcm.safe": "Safe",
                "tcm.blocked": "Blocked",
                "tcm.score": "Score",
                "tcm.naiveBayes": "Naive Bayes",
                "tcm.coverage": "Coverage",
                "tcm.matched": "matched",
                "tcm.tongueMatch": "Tongue matched",
                "tcm.pulseMatch": "Pulse matched",
                "tcm.indications": "Indications",
                "tcm.ingredients": "Ingredients",
                "tcm.herb": "Herb",
                "tcm.dose": "Dose",
                "tcm.role": "Role",
                "tcm.overLimit": "Over limit",
                "tcm.decoction": "Decoction & administration",
                "tcm.course": "Course",
                "tcm.cautions": "Cautions",
                "tcm.viewDetail": "View detail",
                "tcm.safeAlternatives": "Safe alternatives",
                "tcm.candidates": "candidates",
                "tcm.blockedFormulas": "Blocked formulas",
                "tcm.noSafePlan": "No safe formula available",
                "tcm.noSafePlanText": "Every candidate violated at least one safety rule. Review the blocked reasons and consult a professional.",
                "tcm.disclaimerTitle": "Medical disclaimer",
                "tcm.readMe": "Read me",
                "tcm.disclaimerShort": "Teaching prototype, not medical advice.",
                "tcm.recommendDone": "Recommendation generated and saved to history.",
                "tcm.safetyStatus": "Safety status",
                "tcm.close": "Close",
                "tcm.safetyChecker": "Safety checker",
                "tcm.safetySub": "Pick any herbs and doses. The rule engine checks eighteen incompatibilities, nineteen antagonisms, pregnancy cautions and overdose.",
                "tcm.chooseHerbs": "Choose herbs",
                "tcm.herbs": "herbs",
                "tcm.searchHerbs": "Search herbs",
                "tcm.searchHerbsPlaceholder": "e.g. licorice, ginseng, aconite",
                "tcm.noHerbs": "No herb matches this search.",
                "tcm.selectedHerbs": "Selected herbs",
                "tcm.noSelectedHerbs": "No herb selected yet.",
                "tcm.maxDose": "max",
                "tcm.checkHint": "Doses are compared with the reference maximum.",
                "tcm.runCheck": "Run safety check",
                "tcm.quickExamples": "Quick examples",
                "tcm.exampleHint": "Click a chip to load a classic risk pair, then run the check.",
                "tcm.checkEmptyTitle": "No check yet",
                "tcm.checkEmptyText": "Select two or more herbs to see whether the combination is safe.",
                "tcm.checkResult": "Check result",
                "tcm.safeCombination": "Safe combination",
                "tcm.unsafeCombination": "Unsafe combination",
                "tcm.violation": "violation",
                "tcm.violations": "violations",
                "tcm.noViolation": "No incompatibility, antagonism, pregnancy or overdose rule was triggered.",
                "tcm.blockedReasons": "Blocked reasons",
                "tcm.checkedHerbs": "Checked herbs",
                "tcm.nature": "Nature",
                "tcm.flavor": "Flavor",
                "tcm.meridians": "Meridians",
                "tcm.toxicity": "Toxicity",
                "tcm.pregnancyRule": "Pregnancy",
                "tcm.ruleEngineTrace": "Rule engine trace",
                "tcm.ruleCount": "Rules",
                "tcm.factCount": "Facts",
                "tcm.derivedCount": "Derived",
                "tcm.incompatibility": "Incompatibility",
                "tcm.antagonism": "Antagonism",
                "tcm.overdose": "Overdose",
                "tcm.pickAtLeastOne": "Choose at least one herb.",
                "tcm.checkDone": "Safety check complete.",
                "tcm.exampleLoaded": "Example loaded. Run the check when ready.",
                "tcm.yes": "Yes",
                "tcm.no": "No",
                "tcm.knowledge": "Knowledge graph",
                "tcm.knowledgeSub": "Explore how formulas, herbs, symptoms and tongue/pulse patterns connect. Red dashed edges are incompatibilities or antagonisms.",
                "tcm.showFull": "Show full network",
                "tcm.graphReset": "Reset view",
                "tcm.graph": "Formula–herb–symptom graph",
                "tcm.nodes": "nodes",
                "tcm.edges": "edges",
                "tcm.graphHint": "Click a node to inspect it. Use the browser to jump to a formula, herb or symptom.",
                "tcm.nodeDetail": "Node detail",
                "tcm.clickNode": "Click a node in the graph or choose an item from the browser.",
                "tcm.browser": "Knowledge browser",
                "tcm.formulas": "Formulas",
                "tcm.symptoms": "Symptoms",
                "tcm.search": "Search",
                "tcm.noResults": "No result.",
                "tcm.containedFormulas": "Contained in formulas",
                "tcm.conflicts": "Incompatibility / antagonism",
                "tcm.symptomDetail": "Symptom node",
                "tcm.history": "Consultation history",
                "tcm.historySub": "Every recommendation is stored locally so you can review the inputs, scores and blocked reasons.",
                "tcm.refresh": "Refresh",
                "tcm.loading": "Loading…",
                "tcm.noHistory": "No consultation yet",
                "tcm.noHistoryText": "Run your first recommendation in the prescription console.",
                "tcm.topFormula": "Top formula",
                "tcm.safeCount": "Safe candidates",
                "tcm.blockedCount": "Blocked candidates",
                "tcm.createdAt": "Created",
                "tcm.actions": "Actions",
                "tcm.view": "View",
                "tcm.delete": "Delete",
                "tcm.deleteConfirm": "Delete this consultation record?",
                "tcm.deleted": "Consultation deleted.",
                "tcm.historyDetail": "Consultation detail",
                "tcm.freeTextShort": "Free text",
                "tcm.noBlocked": "No blocked formula in this consultation.",
            },
            zh: {
                "tcm.prescription": "方剂推荐台",
                "tcm.prescriptionSub": "选择症状、舌象与脉象，模型对经典方剂排序，规则引擎再阻断任何不安全的配伍。",
                "tcm.intake": "症状采集",
                "tcm.offline": "离线模型",
                "tcm.symptomSearch": "搜索症状",
                "tcm.symptomSearchPlaceholder": "例如：发热、咳嗽、失眠",
                "tcm.category": "分类",
                "tcm.allCategories": "全部分类",
                "tcm.selectedSymptoms": "已选症状",
                "tcm.pickSymptoms": "选择症状",
                "tcm.noSymptoms": "当前筛选没有匹配的症状。",
                "tcm.freeText": "描述不适（可选）",
                "tcm.freeTextPlaceholder": "例如：恶寒发热、无汗、头痛身痛两天",
                "tcm.freeTextHint": "自由文本会通过中英文关键词映射到知识库中的症状。",
                "tcm.tongue": "舌象",
                "tcm.pulse": "脉象",
                "tcm.none": "未选择",
                "tcm.pregnant": "妊娠",
                "tcm.pregnantHint": "勾选后，规则引擎会强制执行妊娠禁忌。",
                "tcm.buildPlan": "生成安全方案",
                "tcm.needInput": "请至少选择一个症状、舌象、脉象，或填写症状描述。",
                "tcm.clear": "清空",
                "tcm.howItWorks": "推荐是如何计算的",
                "tcm.step1": "把症状、舌象、脉象转成二值特征。",
                "tcm.step2": "用朴素贝叶斯模型给每首经典方剂打分。",
                "tcm.step3": "症状覆盖率与舌脉命中提供可解释的规则加成。",
                "tcm.step4": "前向推理规则引擎阻断十八反、十九畏、妊娠禁忌与超量。",
                "tcm.emptyTitle": "可以开始问诊",
                "tcm.emptyText": "选择与患者相符的症状，系统会返回排序后的安全方案。",
                "tcm.safePlan": "安全方案",
                "tcm.safe": "安全",
                "tcm.blocked": "已阻断",
                "tcm.score": "得分",
                "tcm.naiveBayes": "贝叶斯",
                "tcm.coverage": "覆盖率",
                "tcm.matched": "命中",
                "tcm.tongueMatch": "舌象命中",
                "tcm.pulseMatch": "脉象命中",
                "tcm.indications": "主治",
                "tcm.ingredients": "组成",
                "tcm.herb": "药材",
                "tcm.dose": "剂量",
                "tcm.role": "配伍角色",
                "tcm.overLimit": "超量",
                "tcm.decoction": "煎服法",
                "tcm.course": "疗程",
                "tcm.cautions": "注意事项",
                "tcm.viewDetail": "查看详情",
                "tcm.safeAlternatives": "安全备选",
                "tcm.candidates": "个候选",
                "tcm.blockedFormulas": "被阻断的方剂",
                "tcm.noSafePlan": "没有可用安全方剂",
                "tcm.noSafePlanText": "所有候选都至少违反一条安全规则。请查看阻断原因并咨询专业人员。",
                "tcm.disclaimerTitle": "医学免责声明",
                "tcm.readMe": "请阅读",
                "tcm.disclaimerShort": "教学原型，不构成医疗建议。",
                "tcm.recommendDone": "推荐已生成并保存到历史会诊。",
                "tcm.safetyStatus": "安全状态",
                "tcm.close": "关闭",
                "tcm.safetyChecker": "安全核查器",
                "tcm.safetySub": "任选药材与剂量，规则引擎会检查十八反、十九畏、妊娠禁忌与超量。",
                "tcm.chooseHerbs": "选择药材",
                "tcm.herbs": "味药材",
                "tcm.searchHerbs": "搜索药材",
                "tcm.searchHerbsPlaceholder": "例如：甘草、人参、附子",
                "tcm.noHerbs": "没有匹配的药材。",
                "tcm.selectedHerbs": "已选药材",
                "tcm.noSelectedHerbs": "还没有选择药材。",
                "tcm.maxDose": "上限",
                "tcm.checkHint": "剂量会与参考上限比较。",
                "tcm.runCheck": "运行安全核查",
                "tcm.quickExamples": "快速示例",
                "tcm.exampleHint": "点击示例载入经典风险药对，再运行核查。",
                "tcm.checkEmptyTitle": "尚未核查",
                "tcm.checkEmptyText": "选择两味或更多药材，查看配伍是否安全。",
                "tcm.checkResult": "核查结果",
                "tcm.safeCombination": "安全配伍",
                "tcm.unsafeCombination": "不安全配伍",
                "tcm.violation": "条违规",
                "tcm.violations": "条违规",
                "tcm.noViolation": "没有触发十八反、十九畏、妊娠或超量规则。",
                "tcm.blockedReasons": "阻断原因",
                "tcm.checkedHerbs": "参与核查的药材",
                "tcm.nature": "四气",
                "tcm.flavor": "五味",
                "tcm.meridians": "归经",
                "tcm.toxicity": "毒性",
                "tcm.pregnancyRule": "妊娠",
                "tcm.ruleEngineTrace": "规则引擎轨迹",
                "tcm.ruleCount": "规则数",
                "tcm.factCount": "事实数",
                "tcm.derivedCount": "推导数",
                "tcm.incompatibility": "十八反",
                "tcm.antagonism": "十九畏",
                "tcm.overdose": "超量",
                "tcm.pickAtLeastOne": "请至少选择一味药材。",
                "tcm.checkDone": "安全核查完成。",
                "tcm.exampleLoaded": "示例已载入，准备好后运行核查。",
                "tcm.yes": "是",
                "tcm.no": "否",
                "tcm.knowledge": "知识图谱",
                "tcm.knowledgeSub": "浏览方剂、药材、症状与舌脉之间的联系。红色虚线表示十八反或十九畏。",
                "tcm.showFull": "显示全图",
                "tcm.graphReset": "重置视图",
                "tcm.graph": "方剂–药材–症状图谱",
                "tcm.nodes": "个节点",
                "tcm.edges": "条边",
                "tcm.graphHint": "点击节点查看详情；也可以用右侧浏览器跳转到方剂、药材或症状。",
                "tcm.nodeDetail": "节点详情",
                "tcm.clickNode": "点击图中节点，或从下方浏览器选择条目。",
                "tcm.browser": "知识浏览器",
                "tcm.formulas": "方剂",
                "tcm.symptoms": "症状",
                "tcm.search": "搜索",
                "tcm.noResults": "没有结果。",
                "tcm.containedFormulas": "所在方剂",
                "tcm.conflicts": "十八反 / 十九畏",
                "tcm.symptomDetail": "症状节点",
                "tcm.history": "历史会诊",
                "tcm.historySub": "每次推荐都会保存在本地，可回看输入、得分与阻断原因。",
                "tcm.refresh": "刷新",
                "tcm.loading": "加载中…",
                "tcm.noHistory": "还没有会诊记录",
                "tcm.noHistoryText": "先去方剂推荐台完成第一次推荐。",
                "tcm.topFormula": "最高分方剂",
                "tcm.safeCount": "安全候选",
                "tcm.blockedCount": "阻断候选",
                "tcm.createdAt": "创建时间",
                "tcm.actions": "操作",
                "tcm.view": "查看",
                "tcm.delete": "删除",
                "tcm.deleteConfirm": "确定删除这条会诊记录？",
                "tcm.deleted": "会诊记录已删除。",
                "tcm.historyDetail": "会诊详情",
                "tcm.freeTextShort": "自由文本",
                "tcm.noBlocked": "本次会诊没有被阻断的方剂。",
            },
        },
    };
})();
