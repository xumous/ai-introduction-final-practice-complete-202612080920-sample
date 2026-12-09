/* ==========================================================================
   pages.js —— 杭州文旅规划师的业务页面。

   页面结构：
   - Planner：约束表单 + 行程结果（地图、时间轴、拥挤曲线、预算、贴士、证据）；
   - Attractions：景点筛选、搜索、详情与拥挤曲线；
   - History：个人/全部行程历史、详情与删除；
   - Method：算法、模型指标、距离矩阵、工作流与局限性。

   平台能力通过 window.AIP 访问（shell.js 加载后才存在，因此运行时才解构）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误、隐式全局变量尽早暴露出来。

    /* ------------------------------------------------------------------
       一、通用小工具（纯函数，便于多个视图复用）
       ------------------------------------------------------------------ */

    // ↓ 人群画像的中英文名称：后端也有一份，前端保留一份用于离线兜底与标题。
    var PROFILE_LABELS = {
        with_elderly: {en: "With elderly", zh: "带老人"},
        with_children: {en: "With children", zh: "亲子"},
        couple: {en: "Couple", zh: "情侣"},
        solo: {en: "Solo", zh: "独行"},
    };

    // ↓ 行动能力的中英文名称。
    var MOBILITY_LABELS = {
        standard: {en: "Standard", zh: "行动自如"},
        elderly: {en: "Elderly-friendly", zh: "老人友好"},
        wheelchair: {en: "Wheelchair", zh: "轮椅出行"},
        stroller: {en: "Stroller", zh: "婴儿车"},
    };

    // ↓ 节奏的中英文名称。
    var PACE_LABELS = {
        relaxed: {en: "Relaxed", zh: "轻松"},
        balanced: {en: "Balanced", zh: "均衡"},
        packed: {en: "Packed", zh: "紧凑"},
    };

    // ↓ 兴趣的中英文名称：后端 /meta 会返回同一份，这里保留离线兜底。
    var INTEREST_LABELS = {
        scenery: {en: "Scenery", zh: "湖光山色"},
        culture: {en: "Culture", zh: "人文"},
        history: {en: "History", zh: "历史"},
        family: {en: "Family fun", zh: "亲子玩法"},
        nature: {en: "Nature", zh: "自然"},
        food: {en: "Food", zh: "美食"},
        photo: {en: "Photography", zh: "摄影"},
        tea: {en: "Tea", zh: "茶文化"},
        night: {en: "Night views", zh: "夜景"},
        shopping: {en: "Shopping", zh: "购物"},
    };

    // ↓ 取本地化名称：找不到时回退英文，再回退键名。
    function labelOf(map, key, locale) {
        // ↓ 取条目。
        var item = map[key] || {};
        // ↓ 返回对应语言。
        return item[locale] || item.en || key;
    }

    // ↓ 把拥挤等级映射到徽标样式。
    function crowdBadge(level) {
        // ↓ 低拥挤用成功色。
        if (level === "low") return "badge-success";
        // ↓ 中等用提示色。
        if (level === "moderate") return "badge-info";
        // ↓ 偏高用警告色。
        if (level === "high") return "badge-warning";
        // ↓ 极高用危险色。
        return "badge-danger";
    }

    // ↓ 把拥挤指数映射到进度条颜色。
    function crowdColor(value) {
        // ↓ 低于 0.35。
        if (value < 0.35) return "#0F766E";
        // ↓ 低于 0.6。
        if (value < 0.6) return "#0E7490";
        // ↓ 低于 0.78。
        if (value < 0.78) return "#B45309";
        // ↓ 其余。
        return "#B91C1C";
    }

    // ↓ 金额格式化：保留整数，超过一千加千分位。
    function money(value) {
        // ↓ 空值兜底。
        if (value === null || value === undefined) return "—";
        // ↓ 转数字。
        var num = Number(value);
        // ↓ 非数字。
        if (isNaN(num)) return String(value);
        // ↓ 四舍五入到整数。
        var rounded = Math.round(num);
        // ↓ 加千分位。
        return rounded.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    }

    // ↓ 把分钟数转成“3h20m / 3小时20分”。
    function minutesText(value, locale) {
        // ↓ 兜底。
        var total = Math.max(0, Math.round(Number(value) || 0));
        // ↓ 小时。
        var hours = Math.floor(total / 60);
        // ↓ 分钟。
        var mins = total % 60;
        // ↓ 中文格式。
        if (locale === "zh") return hours ? (hours + "小时" + mins + "分") : (mins + "分钟");
        // ↓ 英文格式。
        return hours ? (hours + "h " + mins + "m") : (mins + " min");
    }

    // ↓ 图表调色板：按天循环，保证多日行程颜色区分明显。
    var PALETTE = ["#C2410C", "#0F766E", "#4F46E5", "#B45309", "#6D28D9", "#0284C7", "#BE123C"];

    /* ------------------------------------------------------------------
       二、行程规划视图
       ------------------------------------------------------------------ */

    // ↓ 组件定义。
    var PlannerView = {
        // ↓ 组件名，便于调试。
        name: "HangzhouPlannerView",
        // ↓ 模板：左侧表单、右侧结果。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、说明与示例预设 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hp.planner') }}</h1>
            <p class="page-sub">{{ t('hp.plannerSub') }}</p>
          </div>
          <div class="page-actions">
            <button v-for="s in samples" :key="s.key" class="btn btn-ghost btn-sm" @click="applySample(s)">
              <Icon name="spark" :size="14" /> {{ s.label[locale] || s.label.en }}
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：约束表单 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('hp.constraints') }}</div>
                <span class="badge badge-accent">{{ t('hp.offline') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 人群画像：四个互斥按钮 -->
                <div class="field">
                  <label class="label">{{ t('hp.profile') }}</label>
                  <div class="row" style="flex-wrap:wrap;">
                    <button v-for="p in profiles" :key="p.key" class="btn btn-sm"
                      :class="form.profile === p.key ? 'btn-primary' : 'btn-ghost'"
                      @click="form.profile = p.key">
                      {{ p[locale] || p.en }}
                    </button>
                  </div>
                </div>

                <!-- ↓ 天数与每日时长 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('hp.days') }}</label>
                    <input class="input" type="number" min="1" max="7" v-model.number="form.days">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('hp.hours') }} · <span class="mono">{{ form.hours_per_day }}h</span></label>
                    <input type="range" min="4" max="14" step="1" v-model.number="form.hours_per_day" style="width:100%;">
                  </div>
                </div>

                <!-- ↓ 预算与行动能力 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('hp.budget') }}</label>
                    <input class="input" type="number" min="0" step="50" v-model.number="form.budget" :placeholder="t('hp.budgetHint')">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('hp.mobility') }}</label>
                    <select class="select" v-model="form.mobility">
                      <option v-for="m in mobilities" :key="m.key" :value="m.key">{{ m[locale] || m.en }}</option>
                    </select>
                  </div>
                </div>

                <!-- ↓ 节奏、出发时间、日期与天气 -->
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('hp.pace') }}</label>
                    <select class="select" v-model="form.pace">
                      <option v-for="p in paces" :key="p.key" :value="p.key">{{ p[locale] || p.en }}</option>
                    </select>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('hp.startTime') }}</label>
                    <input class="input" type="time" v-model="form.start_time">
                  </div>
                </div>
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('hp.startDate') }}</label>
                    <input class="input" type="date" v-model="form.start_date">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('hp.weather') }}</label>
                    <select class="select" v-model="form.weather">
                      <option value="clear">{{ t('hp.weatherClear') }}</option>
                      <option value="cloudy">{{ t('hp.weatherCloudy') }}</option>
                      <option value="light_rain">{{ t('hp.weatherLightRain') }}</option>
                      <option value="rain">{{ t('hp.weatherRain') }}</option>
                    </select>
                  </div>
                </div>

                <!-- ↓ 兴趣多选 -->
                <div class="field">
                  <label class="label">{{ t('hp.interests') }}</label>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <button v-for="it in interests" :key="it.key" class="chip"
                      :style="form.interests.indexOf(it.key) >= 0 ? { borderColor: 'var(--accent)', color: 'var(--accent)', background: 'var(--accent-soft)' } : {}"
                      @click="toggleInterest(it.key)">
                      {{ it[locale] || it.en }}
                    </button>
                  </div>
                  <span class="hint">{{ t('hp.interestHint') }}</span>
                </div>

                <!-- ↓ 提交按钮与错误提示 -->
                <div v-if="error" class="error-text" style="margin-bottom:10px;">{{ error }}</div>
                <div class="row between">
                  <span class="hint"><Icon name="shield" :size="14" /> {{ t('hp.privacy') }}</span>
                  <button class="btn btn-primary" :disabled="loading" @click="planRoute">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="spark" :size="15" />
                    <span>{{ loading ? t('hp.generating') : t('hp.generate') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 算法摘要卡：让用户知道路线是怎么排的 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('hp.howItWorks') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;">
                  <li>{{ t('hp.step1') }}</li>
                  <li>{{ t('hp.step2') }}</li>
                  <li>{{ t('hp.step3') }}</li>
                  <li>{{ t('hp.step4') }}</li>
                </ol>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：结果 -->
          <div class="stack">
            <!-- ↓ 空状态 -->
            <div v-if="!plan && !loading" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="empty-icon" style="width:56px;height:56px;"><Icon name="home" :size="26" /></div>
                <div class="empty-title">{{ t('hp.emptyTitle') }}</div>
                <div class="empty-text">{{ t('hp.emptyText') }}</div>
                <div class="row" style="gap:6px;margin-top:6px;">
                  <span class="badge">A*</span>
                  <span class="badge">2-opt</span>
                  <span class="badge">Ridge crowd model</span>
                </div>
              </div>
            </div>
            <!-- ↓ 加载状态 -->
            <div v-if="loading" class="card">
              <div class="empty" style="padding:56px 24px;">
                <div class="boot-spinner" style="margin:0 auto 14px;"></div>
                <div class="empty-text">{{ t('hp.generating') }}</div>
              </div>
            </div>

            <!-- ↓ 结果主体 -->
            <template v-if="plan && !loading">
              <!-- ↓ 行程摘要 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ plan.title[locale] || plan.title.en }}</div>
                  <div class="row">
                    <button class="btn btn-sm btn-ghost" @click="copyShare"><Icon name="copy" :size="14" /> {{ t('hp.share') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="printPlan"><Icon name="file" :size="14" /> {{ t('hp.print') }}</button>
                    <button class="btn btn-sm btn-ghost" @click="reset"><Icon name="refresh" :size="14" /> {{ t('hp.newPlan') }}</button>
                  </div>
                </div>
                <div class="card-body">
                  <p class="muted" style="margin-top:0;">{{ plan.summary[locale] || plan.summary.en }}</p>
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span class="badge badge-accent">{{ profileLabel(plan.constraints.profile) }}</span>
                    <span class="badge">{{ plan.constraints.days }} {{ t('hp.daysUnit') }}</span>
                    <span class="badge">{{ mobilityLabel(plan.constraints.mobility) }}</span>
                    <span class="badge">{{ paceLabel(plan.constraints.pace) }}</span>
                    <span class="badge" v-for="it in plan.constraints.interests" :key="it">{{ interestLabel(it) }}</span>
                  </div>
                </div>
              </section>

              <!-- ↓ 关键指标 -->
              <div class="grid grid-4">
                <div class="card stat-card">
                  <div class="stat-label">{{ t('hp.stops') }}</div>
                  <div class="stat-value">{{ plan.stats.stops }}</div>
                  <div class="stat-foot">{{ minutesText(plan.stats.visit_minutes, locale) }} {{ t('hp.visitTime') }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('hp.distance') }}</div>
                  <div class="stat-value">{{ plan.stats.distance_km }}</div>
                  <div class="stat-foot">{{ minutesText(plan.stats.travel_minutes, locale) }} {{ t('hp.travelTime') }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('hp.cost') }}</div>
                  <div class="stat-value">¥{{ money(plan.cost.total) }}</div>
                  <div class="stat-foot">¥{{ money(plan.cost.per_person) }} / {{ t('hp.person') }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('hp.score') }}</div>
                  <div class="stat-value">{{ plan.stats.score }}</div>
                  <div class="stat-foot">{{ t('hp.avgCrowd') }} {{ plan.stats.avg_crowd }}</div>
                </div>
              </div>

              <!-- ↓ 地图：坐标散点 + 每天路线 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('hp.routeMap') }}</div>
                  <span class="badge">{{ plan.map.points.length }} {{ t('hp.points') }}</span>
                </div>
                <div class="card-body">
                  <div ref="mapChart" class="chart lg"></div>
                </div>
              </section>

              <!-- ↓ 拥挤度曲线：每个景点一条线，并标出实际到访时段 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('hp.crowdChart') }}</div>
                  <span class="badge badge-accent">{{ t('hp.modelTag') }}</span>
                </div>
                <div class="card-body">
                  <div ref="crowdChart" class="chart"></div>
                </div>
              </section>

              <!-- ↓ 每天的时间轴 -->
              <section v-for="(day, di) in plan.days" :key="day.day" class="card">
                <div class="card-head">
                  <div class="card-title">{{ dayLabel(day.day) }} · {{ day.date }}</div>
                  <div class="row">
                    <span class="badge">{{ day.start }} – {{ day.end }}</span>
                    <span class="badge badge-success" v-if="day.free_min > 0">{{ t('hp.flexTime') }} {{ minutesText(day.free_min, locale) }}</span>
                  </div>
                </div>
                <div class="card-body">
                  <div class="stack" style="gap:10px;">
                    <template v-for="(stop, si) in day.stops" :key="stop.id + '-' + si">
                      <!-- ↓ 休息/用餐空档 -->
                      <div v-if="stop.gap_minutes >= 30" class="row" style="align-items:center;color:var(--faint);font-size:12px;">
                        <span class="mono" style="min-width:56px;">{{ stop.arrive }}</span>
                        <Icon name="clock" :size="14" />
                        <span>{{ t('hp.break') }} · {{ minutesText(stop.gap_minutes, locale) }}</span>
                      </div>
                      <!-- ↓ 单个景点时间轴卡片 -->
                      <div class="row" style="align-items:flex-start;gap:12px;">
                        <div class="mono" style="min-width:56px;padding-top:2px;">{{ stop.start }}</div>
                        <div class="grow" style="border-left:2px solid var(--line);padding-left:12px;">
                          <div class="between">
                            <div>
                              <div class="strong">{{ locale === 'zh' ? stop.name_zh : stop.name_en }}</div>
                              <div class="faint small">
                                {{ stop.start }}–{{ stop.end }} · {{ minutesText(stop.duration_min, locale) }} · {{ categoryLabel(stop.category) }}
                              </div>
                            </div>
                            <div class="right">
                              <span class="badge" :class="stop.price ? 'badge-accent' : ''">{{ stop.price ? ('¥' + stop.price) : t('hp.freeEntry') }}</span>
                            </div>
                          </div>
                          <div class="row" style="flex-wrap:wrap;gap:5px;margin-top:6px;">
                            <span class="badge" :class="crowdBadge(stop.crowd_level)">{{ t('hp.crowd') }} {{ stop.crowd }}</span>
                            <span class="badge" v-if="stop.peak_avoided">{{ t('hp.peakAvoided') }} +{{ stop.shift_minutes }}m</span>
                            <span class="badge" v-if="stop.indoor">{{ t('hp.indoor') }}</span>
                            <span class="badge" v-for="tag in stop.tags.slice(0, 4)" :key="tag">{{ tag }}</span>
                          </div>
                          <div class="bar" style="margin-top:8px;"><div class="bar-fill" :style="{ width: Math.round(stop.crowd * 100) + '%', background: crowdColor(stop.crowd) }"></div></div>
                          <div class="faint small" style="margin-top:4px;">
                            {{ t('hp.travelFromPrev') }} {{ stop.travel_min }}m / {{ stop.travel_km }}km · {{ t('hp.baseline') }} {{ stop.baseline_crowd }}
                          </div>
                          <div class="small muted" style="margin-top:4px;">{{ locale === 'zh' ? stop.tips_zh : stop.tips_en }}</div>
                        </div>
                      </div>
                    </template>
                  </div>
                </div>
              </section>

              <!-- ↓ 预算明细 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('hp.budgetCard') }}</div>
                  <span class="badge" :class="plan.cost.status === 'over' ? 'badge-danger' : (plan.cost.status === 'within' ? 'badge-success' : '')">
                    {{ budgetStatus(plan.cost.status) }}
                  </span>
                </div>
                <div class="card-body">
                  <div class="kv"><span class="faint">{{ t('hp.tickets') }}</span><span class="mono">¥{{ money(plan.cost.tickets) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.meals') }}</span><span class="mono">¥{{ money(plan.cost.meals) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.transport') }}</span><span class="mono">¥{{ money(plan.cost.transport) }}</span></div>
                  <div class="divider"></div>
                  <div class="kv"><span class="strong">{{ t('hp.total') }}</span><span class="mono strong">¥{{ money(plan.cost.total) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.perPerson') }}</span><span class="mono">¥{{ money(plan.cost.per_person) }}</span></div>
                  <div class="kv" v-if="plan.cost.budget"><span class="faint">{{ t('hp.budget') }}</span><span class="mono">¥{{ money(plan.cost.budget) }}</span></div>
                  <div class="kv" v-if="plan.cost.remaining !== null"><span class="faint">{{ t('hp.remaining') }}</span><span class="mono">¥{{ money(plan.cost.remaining) }}</span></div>
                  <div class="bar mt-8" v-if="plan.cost.budget"><div class="bar-fill" :style="{ width: Math.min(100, Math.round(plan.cost.total / plan.cost.budget * 100)) + '%' }"></div></div>
                </div>
              </section>

              <!-- ↓ 贴士 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('hp.tips') }}</div></div>
                <div class="card-body">
                  <div class="stack" style="gap:7px;">
                    <div v-for="(tip, ti) in plan.tips" :key="ti" class="row" style="align-items:flex-start;">
                      <span class="badge badge-accent">{{ ti + 1 }}</span>
                      <span class="small muted">{{ tip[locale] || tip.en }}</span>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 规划依据（离线检索） -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('hp.evidence') }}</div>
                  <span class="badge">{{ t('hp.offlineRag') }}</span>
                </div>
                <div class="card-body">
                  <div v-if="!plan.evidence.length" class="muted small">{{ t('hp.noEvidence') }}</div>
                  <div class="stack" style="gap:8px;" v-else>
                    <div v-for="(ev, ei) in plan.evidence" :key="ei" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="small">{{ ev.text }}</div>
                        <div class="faint small mono">{{ t('hp.relevance') }} {{ ev.score }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 路线算法统计 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('hp.algorithm') }}</div>
                  <span class="badge badge-accent">{{ plan.algorithm.method }}</span>
                </div>
                <div class="card-body">
                  <div class="grid grid-3">
                    <div class="kv"><span class="faint">{{ t('hp.twoOptGain') }}</span><span class="mono">{{ plan.algorithm.gain_pct }}%</span></div>
                    <div class="kv"><span class="faint">{{ t('hp.astarLegs') }}</span><span class="mono">{{ plan.algorithm.astar_legs }}</span></div>
                    <div class="kv"><span class="faint">{{ t('hp.astarExpanded') }}</span><span class="mono">{{ plan.algorithm.astar_expansions }}</span></div>
                  </div>
                  <div class="divider"></div>
                  <div class="hint" style="margin:0;">{{ t('hp.order') }}: {{ orderText() }}</div>
                </div>
              </section>

              <!-- ↓ 备选景点 -->
              <section class="card" v-if="plan.alternatives.length">
                <div class="card-head"><div class="card-title">{{ t('hp.alternatives') }}</div></div>
                <div class="card-body">
                  <div class="row" style="flex-wrap:wrap;gap:6px;">
                    <span v-for="alt in plan.alternatives" :key="alt.id" class="chip">
                      {{ locale === 'zh' ? alt.name_zh : alt.name_en }} · {{ alt.price ? ('¥' + alt.price) : t('hp.freeEntry') }}
                    </span>
                  </div>
                </div>
              </section>
            </template>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data: function () {
            // ↓ 返回状态对象。
            return {
                AIP: window.AIP, // ↑ 平台 API 引用，模板里也可用。
                samples: [], // ↑ 示例预设。
                profiles: [], // ↑ 人群选项。
                mobilities: [], // ↑ 行动能力选项。
                paces: [], // ↑ 节奏选项。
                interests: [], // ↑ 兴趣选项。
                form: {
                    profile: "with_elderly", // ↑ 默认带老人。
                    days: 1, // ↑ 默认一天。
                    hours_per_day: 8, // ↑ 默认八小时。
                    budget: 900, // ↑ 默认预算。
                    mobility: "elderly", // ↑ 默认老人友好。
                    pace: "relaxed", // ↑ 默认轻松节奏。
                    interests: ["scenery"], // ↑ 默认湖光山色。
                    start_time: "08:30", // ↑ 默认八点半出发。
                    start_date: "", // ↑ 空表示由后端取明天。
                    weather: "clear", // ↑ 默认晴天。
                },
                loading: false, // ↑ 规划请求进行中。
                error: "", // ↑ 错误提示。
                plan: null, // ↑ 规划结果。
                mapChart: null, // ↑ 地图图表实例。
                crowdChart: null, // ↑ 拥挤曲线实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t: function () {
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载选项与示例。
        mounted: function () {
            // ↓ 拉取元数据。
            this.loadMeta();
            // ↓ 拉取示例。
            this.loadSamples();
        },
        // ↓ 卸载：释放图表，避免内存泄漏。
        beforeUnmount: function () {
            // ↓ 销毁地图。
            if (this.mapChart) {
                this.mapChart.dispose();
                this.mapChart = null;
            }
            // ↓ 销毁拥挤曲线。
            if (this.crowdChart) {
                this.crowdChart.dispose();
                this.crowdChart = null;
            }
        },
        // ↓ 方法集合。
        methods: {
            // ↓ 暴露工具函数给模板。
            profileLabel: function (key) {
                return labelOf(PROFILE_LABELS, key, this.locale);
            },
            // ↓ 行动能力名称。
            mobilityLabel: function (key) {
                return labelOf(MOBILITY_LABELS, key, this.locale);
            },
            // ↓ 节奏名称。
            paceLabel: function (key) {
                return labelOf(PACE_LABELS, key, this.locale);
            },
            // ↓ 兴趣名称：优先从元数据里找，缺失时用内置词典兜底。
            interestLabel: function (key) {
                // ↓ 查找。
                var item = this.interests.find(function (x) {
                    return x.key === key;
                });
                // ↓ 找到则返回元数据名称。
                if (item) return item[this.locale] || item.en;
                // ↓ 回退内置词典。
                return labelOf(INTEREST_LABELS, key, this.locale);
            },
            // ↓ 景点类型名称：直接使用 i18n 键。
            categoryLabel: function (key) {
                return this.t("hp.cat." + key);
            },
            // ↓ 路线顺序文本：用实例方法读取 plan，避免把方法直接传给 map 丢失 this。
            orderText: function () {
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 收集所有景点。
                var stops = [];
                // ↓ 没有结果直接返回空串。
                if (!this.plan) return "";
                // ↓ 遍历每天。
                this.plan.days.forEach(function (d) {
                    stops = stops.concat(d.stops);
                });
                // ↓ 按算法顺序映射名称。
                return this.plan.algorithm.order.map(function (id) {
                    // ↓ 查找景点。
                    var found = stops.find(function (s) {
                        return s.id === id;
                    });
                    // ↓ 返回名称或原 id。
                    return found ? (locale === "zh" ? found.name_zh : found.name_en) : id;
                }).join(" → ");
            },
            // ↓ 拥挤徽标。
            crowdBadge: crowdBadge,
            // ↓ 拥挤颜色。
            crowdColor: crowdColor,
            // ↓ 金额格式化。
            money: money,
            // ↓ 分钟格式化。
            minutesText: minutesText,
            // ↓ 天数标题：中文“第 N 天”，英文“Day N”。
            dayLabel: function (n) {
                // ↓ 按语言返回。
                return this.locale === "zh" ? ("第 " + n + " 天") : ("Day " + n);
            },
            // ↓ 预算状态文本。
            budgetStatus: function (status) {
                // ↓ 分支。
                if (status === "within") return this.t("hp.within");
                // ↓ 超支。
                if (status === "over") return this.t("hp.over");
                // ↓ 不限。
                return this.t("hp.unlimited");
            },
            // ↓ 加载选项。
            loadMeta: function () {
                // ↓ 请求。
                window.AIP.api.get("/api/domain/planner/meta").then(function (data) {
                    // ↓ 保存到实例（使用箭头函数保留 this）。
                    this.profiles = data.profiles || [];
                    this.mobilities = data.mobilities || [];
                    this.paces = data.paces || [];
                    this.interests = data.interests || [];
                }.bind(this)).catch(function () {
                    // ↓ 失败时使用内置兜底，保证表单仍可用。
                    this.profiles = Object.keys(PROFILE_LABELS).map(function (k) {
                        return {key: k, en: PROFILE_LABELS[k].en, zh: PROFILE_LABELS[k].zh};
                    });
                    this.mobilities = Object.keys(MOBILITY_LABELS).map(function (k) {
                        return {key: k, en: MOBILITY_LABELS[k].en, zh: MOBILITY_LABELS[k].zh};
                    });
                    this.paces = Object.keys(PACE_LABELS).map(function (k) {
                        return {key: k, en: PACE_LABELS[k].en, zh: PACE_LABELS[k].zh};
                    });
                    this.interests = [
                        {key: "scenery", en: "Scenery", zh: "湖光山色"}, {key: "culture", en: "Culture", zh: "人文"},
                        {key: "history", en: "History", zh: "历史"}, {key: "family", en: "Family fun", zh: "亲子玩法"},
                        {key: "nature", en: "Nature", zh: "自然"}, {key: "food", en: "Food", zh: "美食"},
                        {key: "photo", en: "Photography", zh: "摄影"}, {key: "tea", en: "Tea", zh: "茶文化"},
                        {key: "night", en: "Night views", zh: "夜景"}, {key: "shopping", en: "Shopping", zh: "购物"},
                    ];
                }.bind(this));
            },
            // ↓ 加载示例。
            loadSamples: function () {
                // ↓ 请求。
                window.AIP.api.get("/api/domain/planner/samples").then(function (data) {
                    // ↓ 保存。
                    this.samples = data.items || [];
                }.bind(this)).catch(function () {
                    // ↓ 失败不阻塞主流程。
                    this.samples = [];
                }.bind(this));
            },
            // ↓ 应用示例。
            applySample: function (sample) {
                // ↓ 读取约束。
                var c = sample.constraints || {};
                // ↓ 逐字段写入表单。
                this.form.profile = c.profile || this.form.profile;
                this.form.days = c.days || 1;
                this.form.hours_per_day = c.hours_per_day || 8;
                this.form.budget = c.budget || 0;
                this.form.mobility = c.mobility || "standard";
                this.form.pace = c.pace || "balanced";
                this.form.interests = (c.interests || []).slice();
                this.form.start_time = c.start_time || "08:30";
                // ↓ 清空错误。
                this.error = "";
                // ↓ 提示。
                window.AIP.toast(this.t("hp.sampleLoaded"), "info");
            },
            // ↓ 切换兴趣。
            toggleInterest: function (key) {
                // ↓ 当前下标。
                var index = this.form.interests.indexOf(key);
                // ↓ 已选则移除。
                if (index >= 0) this.form.interests.splice(index, 1);
                // ↓ 未选则加入。
                else this.form.interests.push(key);
            },
            // ↓ 提交规划。
            planRoute: function () {
                // ↓ 防重复。
                if (this.loading) return;
                // ↓ 天数校验。
                if (!this.form.days || this.form.days < 1 || this.form.days > 7) {
                    this.error = this.t("hp.daysError");
                    return;
                }
                // ↓ 清空错误。
                this.error = "";
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 请求体。
                var body = {
                    profile: this.form.profile,
                    days: this.form.days,
                    hours_per_day: this.form.hours_per_day,
                    budget: this.form.budget,
                    mobility: this.form.mobility,
                    pace: this.form.pace,
                    interests: this.form.interests,
                    start_time: this.form.start_time,
                    start_date: this.form.start_date,
                    weather: this.form.weather,
                };
                // ↓ 发送请求。
                window.AIP.api.post("/api/domain/planner/plan", body).then(function (data) {
                    // ↓ 保存结果。
                    this.plan = data.plan;
                    // ↓ 成功提示。
                    window.AIP.toast(this.t("hp.planReady"), "success");
                }.bind(this)).catch(function (err) {
                    // ↓ 展示后端错误。
                    this.error = err.message || String(err);
                    // ↓ 弹出提示。
                    window.AIP.toast(this.error, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束加载，让结果区域先渲染。
                    this.loading = false;
                    // ↓ 等 DOM 渲染后画图。
                    if (this.plan) this.$nextTick(this.renderCharts);
                }.bind(this));
            },
            // ↓ 重置。
            reset: function () {
                // ↓ 清空结果与错误。
                this.plan = null;
                this.error = "";
                // ↓ 销毁图表。
                if (this.mapChart) {
                    this.mapChart.dispose();
                    this.mapChart = null;
                }
                // ↓ 销毁图表。
                if (this.crowdChart) {
                    this.crowdChart.dispose();
                    this.crowdChart = null;
                }
            },
            // ↓ 渲染两个图表。
            renderCharts: function () {
                // ↓ 没有结果直接返回。
                if (!this.plan) return;
                // ↓ 地图容器。
                if (this.$refs.mapChart) {
                    // ↓ 销毁旧实例。
                    if (this.mapChart) this.mapChart.dispose();
                    // ↓ 创建新实例。
                    this.mapChart = window.AIP.chart(this.$refs.mapChart, this.mapOption());
                }
                // ↓ 拥挤曲线容器。
                if (this.$refs.crowdChart) {
                    // ↓ 销毁旧实例。
                    if (this.crowdChart) this.crowdChart.dispose();
                    // ↓ 创建新实例。
                    this.crowdChart = window.AIP.chart(this.$refs.crowdChart, this.crowdOption());
                }
            },
            // ↓ 地图配置。
            mapOption: function () {
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 每天一条折线。
                var lines = (this.plan.map.lines || []).map(function (line, i) {
                    // ↓ 折线点：ECharts 使用 [x, y] = [经度, 纬度]。
                    return {
                        name: (locale === "zh" ? "第" : "Day ") + line.day + (locale === "zh" ? "天" : ""),
                        type: "line",
                        data: (line.points || []).map(function (p) {
                            return [p[0], p[1]];
                        }),
                        symbol: "none",
                        lineStyle: {width: 3, color: PALETTE[i % PALETTE.length], opacity: 0.85},
                        emphasis: {focus: "series"},
                        z: 2,
                    };
                });
                // ↓ 景点散点。
                var points = (this.plan.map.points || []).map(function (p) {
                    // ↓ 返回散点。
                    return {
                        value: [p.lng, p.lat],
                        name: locale === "zh" ? p.name_zh : p.name_en,
                        order: p.order,
                        day: p.day,
                        crowd: p.crowd,
                        itemStyle: {color: PALETTE[(p.day - 1) % PALETTE.length]},
                        symbolSize: 14,
                    };
                });
                // ↓ 枢纽坐标。
                var hub = this.plan.map.hub;
                // ↓ 返回配置。
                return {
                    backgroundColor: "transparent",
                    grid: {left: 48, right: 24, top: 36, bottom: 46},
                    tooltip: {
                        trigger: "item",
                        formatter: function (params) {
                            // ↓ 散点提示。
                            if (params.seriesType === "scatter" && params.data) {
                                // ↓ 枢纽。
                                if (params.data.hub) return params.name;
                                // ↓ 景点。
                                return params.name + "<br/>" + (locale === "zh" ? "第" : "Day ") + params.data.day +
                                    (locale === "zh" ? "天" : "") + " · #" + params.data.order +
                                    "<br/>" + (locale === "zh" ? "拥挤指数 " : "Crowd ") + params.data.crowd;
                            }
                            // ↓ 折线直接显示系列名。
                            return params.seriesName;
                        },
                    },
                    xAxis: {
                        type: "value",
                        name: locale === "zh" ? "经度" : "Longitude",
                        nameTextStyle: {fontSize: 11, color: "#94a3b8"},
                        axisLabel: {
                            fontSize: 10, color: "#94a3b8", formatter: function (v) {
                                return v.toFixed(2);
                            }
                        },
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.16)"}},
                    },
                    yAxis: {
                        type: "value",
                        name: locale === "zh" ? "纬度" : "Latitude",
                        nameTextStyle: {fontSize: 11, color: "#94a3b8"},
                        axisLabel: {
                            fontSize: 10, color: "#94a3b8", formatter: function (v) {
                                return v.toFixed(2);
                            }
                        },
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.16)"}},
                    },
                    series: lines.concat([
                        {
                            name: locale === "zh" ? "行程景点" : "Stops",
                            type: "scatter",
                            data: points,
                            label: {
                                show: true,
                                position: "top",
                                fontSize: 10,
                                color: "#64748b",
                                formatter: function (p) {
                                    return p.data.order;
                                },
                            },
                            emphasis: {scale: 1.4},
                            z: 5,
                        },
                        {
                            name: locale === "zh" ? "换乘枢纽" : "Hub",
                            type: "scatter",
                            data: [{
                                value: [hub.lng, hub.lat],
                                name: locale === "zh" ? hub.name_zh : hub.name_en,
                                hub: true
                            }],
                            symbol: "diamond",
                            symbolSize: 18,
                            itemStyle: {color: "#111827"},
                            label: {
                                show: true,
                                position: "bottom",
                                fontSize: 10,
                                color: "#64748b",
                                formatter: function (p) {
                                    return p.name;
                                }
                            },
                            z: 6,
                        },
                    ]),
                };
            },
            // ↓ 拥挤曲线配置。
            crowdOption: function () {
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 收集所有景点。
                var stops = [];
                // ↓ 遍历每天。
                this.plan.days.forEach(function (d) {
                    stops = stops.concat(d.stops);
                });
                // ↓ 小时轴（所有曲线相同，取第一条）。
                var hours = [];
                // ↓ 有景点时取曲线小时。
                if (stops.length && stops[0].crowd_curve) hours = stops[0].crowd_curve.map(function (x) {
                    return x.hour;
                });
                // ↓ 每个景点一条线。
                var series = stops.map(function (s, i) {
                    // ↓ 返回折线。
                    return {
                        name: locale === "zh" ? s.name_zh : s.name_en,
                        type: "line",
                        smooth: true,
                        symbol: "none",
                        data: (s.crowd_curve || []).map(function (x) {
                            return x.crowd;
                        }),
                        lineStyle: {width: 2, color: PALETTE[i % PALETTE.length], opacity: 0.9},
                    };
                });
                // ↓ 实际到访时刻散点。
                var visits = stops.map(function (s, i) {
                    // ↓ 解析开始小时。
                    var hour = parseInt(String(s.start).slice(0, 2), 10);
                    // ↓ 返回散点。
                    return {
                        value: [hour, s.crowd],
                        name: locale === "zh" ? s.name_zh : s.name_en,
                        itemStyle: {color: PALETTE[i % PALETTE.length]},
                    };
                });
                // ↓ 追加到系列。
                series.push({
                    name: locale === "zh" ? "到访时段" : "Visit slot",
                    type: "scatter",
                    data: visits,
                    symbolSize: 9,
                    label: {show: false},
                    z: 6,
                });
                // ↓ 返回配置。
                return {
                    backgroundColor: "transparent",
                    grid: {left: 44, right: 20, top: 24, bottom: 64},
                    tooltip: {trigger: "axis"},
                    legend: {type: "scroll", bottom: 0, textStyle: {fontSize: 10, color: "#64748b"}},
                    xAxis: {
                        type: "category",
                        data: hours,
                        axisLabel: {
                            fontSize: 10, color: "#94a3b8", formatter: function (v) {
                                return v + ":00";
                            }
                        },
                        axisLine: {lineStyle: {color: "rgba(148,163,184,0.28)"}},
                    },
                    yAxis: {
                        type: "value",
                        min: 0,
                        max: 1,
                        name: locale === "zh" ? "拥挤指数" : "Crowd index",
                        nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.16)"}},
                    },
                    series: series,
                };
            },
            // ↓ 生成分享文本。
            shareText: function () {
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 标题与摘要。
                var lines = [this.plan.title[locale] || this.plan.title.en, this.plan.summary[locale] || this.plan.summary.en, ""];
                // ↓ 每天。
                this.plan.days.forEach(function (day) {
                    // ↓ 天数标题。
                    lines.push((locale === "zh" ? "第" : "Day ") + day.day + (locale === "zh" ? "天" : "") + " · " + day.start + "–" + day.end);
                    // ↓ 每个景点。
                    day.stops.forEach(function (s) {
                        // ↓ 追加一行。
                        lines.push("  " + s.start + "–" + s.end + "  " + (locale === "zh" ? s.name_zh : s.name_en) +
                            (s.price ? "  ¥" + s.price : "") + (locale === "zh" ? "  拥挤 " : "  crowd ") + s.crowd);
                    });
                    // ↓ 空行分隔。
                    lines.push("");
                });
                // ↓ 成本。
                lines.push((locale === "zh" ? "预计总花费 ¥" : "Estimated total CNY ") + money(this.plan.cost.total));
                // ↓ 返回。
                return lines.join("\n");
            },
            // ↓ 复制分享文本。
            copyShare: function () {
                // ↓ 调用平台复制能力。
                window.AIP.copy(this.shareText());
            },
            // ↓ 打印/导出 PDF。
            printPlan: function () {
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 简单转义，避免景点名称中的尖括号破坏 HTML。
                var esc = function (s) {
                    // ↓ 转字符串并替换。
                    return String(s === null || s === undefined ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
                };
                // ↓ 打开新窗口。
                var win = window.open("", "_blank");
                // ↓ 被拦截时提示。
                if (!win) {
                    window.AIP.toast(this.t("hp.popupBlocked"), "error");
                    return;
                }
                // ↓ 标题。
                var title = this.plan.title[locale] || this.plan.title.en;
                // ↓ HTML 头部与打印样式。
                var html = "<!doctype html><html><head><meta charset='utf-8'><title>" + esc(title) + "</title>";
                // ↓ 内联样式：打印友好、A4 页边距。
                html += "<style>body{font-family:Segoe UI,Microsoft YaHei,sans-serif;color:#1f2937;margin:28px;}h1{font-size:22px;margin:0 0 6px;}h2{font-size:15px;margin:20px 0 8px;border-bottom:1px solid #e5e7eb;padding-bottom:5px;}p{font-size:12px;line-height:1.6;color:#475569;}table{width:100%;border-collapse:collapse;font-size:11px;}th,td{border-bottom:1px solid #e5e7eb;padding:6px 4px;text-align:left;}th{color:#64748b;font-size:10px;text-transform:uppercase;}ul{padding-left:18px;font-size:11.5px;line-height:1.7;}.meta{font-size:11px;color:#64748b;margin-bottom:10px;}.day{margin-top:16px;font-weight:600;font-size:12.5px;}.foot{margin-top:24px;font-size:10px;color:#94a3b8;}</style></head><body>";
                // ↓ 标题。
                html += "<h1>" + esc(title) + "</h1>";
                // ↓ 摘要。
                html += "<p>" + esc(this.plan.summary[locale] || this.plan.summary.en) + "</p>";
                // ↓ 元信息。
                html += "<div class='meta'>" + esc(this.profileLabel(this.plan.constraints.profile)) + " · " +
                    this.plan.constraints.days + (locale === "zh" ? "天" : " day(s)") + " · " +
                    esc(this.mobilityLabel(this.plan.constraints.mobility)) + " · " +
                    esc(this.paceLabel(this.plan.constraints.pace)) + " · " + this.plan.constraints.start_date + "</div>";
                // ↓ 每天的小标题与表格。
                this.plan.days.forEach(function (day) {
                    // ↓ 当天标题。
                    html += "<div class='day'>" + (locale === "zh" ? "第" : "Day ") + day.day + (locale === "zh" ? "天" : "") + " · " + day.start + "–" + day.end + "</div>";
                    // ↓ 表格开始。
                    html += "<table><thead><tr><th>" + esc(locale === "zh" ? "时间" : "Time") + "</th><th>" + esc(locale === "zh" ? "景点" : "Stop") +
                        "</th><th>" + esc(locale === "zh" ? "门票" : "Ticket") + "</th><th>" + esc(locale === "zh" ? "拥挤" : "Crowd") + "</th></tr></thead><tbody>";
                    // ↓ 每个景点一行。
                    day.stops.forEach(function (s) {
                        // ↓ 追加。
                        html += "<tr><td>" + s.start + "–" + s.end + "</td><td>" + esc(locale === "zh" ? s.name_zh : s.name_en) +
                            "</td><td>" + (s.price ? "¥" + s.price : (locale === "zh" ? "免费" : "Free")) +
                            "</td><td>" + s.crowd + "</td></tr>";
                    });
                    // ↓ 表格结束。
                    html += "</tbody></table>";
                });
                // ↓ 贴士。
                html += "<h2>" + esc(this.t("hp.tips")) + "</h2><ul>";
                // ↓ 逐条。
                this.plan.tips.forEach(function (tip) {
                    // ↓ 追加。
                    html += "<li>" + esc(tip[locale] || tip.en) + "</li>";
                });
                // ↓ 结束。
                html += "</ul>";
                // ↓ 预算。
                html += "<h2>" + esc(this.t("hp.budgetCard")) + "</h2><p>" + esc(this.t("hp.total")) + ": ¥" + money(this.plan.cost.total) +
                    " · " + esc(this.t("hp.perPerson")) + ": ¥" + money(this.plan.cost.per_person) + "</p>";
                // ↓ 页脚。
                html += "<div class='foot'>Hangzhou Journey Designer · A* + 2-opt + Ridge crowd model · " + new Date().toLocaleString() + "</div>";
                // ↓ 结束 HTML。
                html += "</body></html>";
                // ↓ 写入新窗口。
                win.document.open();
                // ↓ 写入内容。
                win.document.write(html);
                // ↓ 关闭写入流。
                win.document.close();
                // ↓ 聚焦。
                win.focus();
                // ↓ 延迟调用打印，等待样式应用。
                setTimeout(function () {
                    win.print();
                }, 350);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、景点浏览视图
       ------------------------------------------------------------------ */

    // ↓ 组件定义。
    var AttractionsView = {
        // ↓ 组件名。
        name: "HangzhouAttractionsView",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hp.attractions') }}</h1>
            <p class="page-sub">{{ t('hp.attractionsSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 筛选卡 -->
        <section class="card">
          <div class="card-body">
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('common.search') }}</label>
                <input class="input" v-model.trim="q" :placeholder="t('hp.searchPlaceholder')" @keydown.enter="load">
              </div>
              <div class="field">
                <label class="label">{{ t('hp.category') }}</label>
                <select class="select" v-model="category" @change="load">
                  <option value="">{{ t('hp.allCategories') }}</option>
                  <option v-for="c in categories" :key="c.key" :value="c.key">{{ t('hp.cat.' + c.key) }} ({{ c.count }})</option>
                </select>
              </div>
            </div>
            <div class="form-row">
              <div class="field">
                <label class="label">{{ t('hp.interestFilter') }}</label>
                <select class="select" v-model="interest" @change="load">
                  <option value="">{{ t('hp.allInterests') }}</option>
                  <option v-for="it in interests" :key="it.key" :value="it.key">{{ it[locale] || it.en }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('hp.maxPrice') }}</label>
                <input class="input" type="number" min="0" step="10" v-model.number="maxPrice" @change="load" :placeholder="t('hp.unlimited')">
              </div>
            </div>
            <div class="row between">
              <label class="row" style="gap:8px;cursor:pointer;">
                <input type="checkbox" v-model="accessible" @change="load">
                <span class="small">{{ t('hp.accessibleOnly') }}</span>
              </label>
              <div class="row">
                <span class="faint small">{{ items.length }} {{ t('hp.results') }}</span>
                <button class="btn btn-sm btn-ghost" @click="resetFilters">{{ t('hp.resetFilters') }}</button>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <!-- ↓ 错误状态 -->
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('hp.loadError') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-ghost" @click="load">{{ t('common.refresh') }}</button>
          </div>
        </div>
        <!-- ↓ 空状态 -->
        <div v-else-if="items.length === 0" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="search" /></div>
            <div class="empty-title">{{ t('hp.noResults') }}</div>
            <div class="empty-text">{{ t('hp.noResultsText') }}</div>
          </div>
        </div>

        <!-- ↓ 景点卡片网格 -->
        <div v-else class="grid grid-3">
          <div v-for="item in items" :key="item.id" class="card" style="cursor:pointer;" @click="open(item.id)">
            <div class="card-body">
              <div class="between">
                <div class="strong">{{ locale === 'zh' ? item.name_zh : item.name_en }}</div>
                <span class="badge" :class="item.price ? 'badge-accent' : 'badge-success'">{{ item.price ? ('¥' + item.price) : t('hp.freeEntry') }}</span>
              </div>
              <div class="faint small" style="margin-top:2px;">{{ t('hp.cat.' + item.category) }} · {{ item.district }}</div>
              <p class="small muted" style="margin:8px 0;">{{ locale === 'zh' ? item.desc_zh : item.desc_en }}</p>
              <div class="row" style="flex-wrap:wrap;gap:5px;">
                <span class="badge" v-for="tag in item.tags.slice(0, 4)" :key="tag">{{ tag }}</span>
              </div>
              <div class="between" style="margin-top:10px;">
                <span class="faint small">{{ minutesText(item.duration_min, locale) }} · {{ item.open }}–{{ item.close }}h</span>
                <span class="badge" :class="crowdBadge(crowdLevel(item.crowd_base))">{{ t('hp.crowd') }} {{ item.crowd_base }}</span>
              </div>
              <div class="bar" style="margin-top:6px;"><div class="bar-fill" :style="{ width: Math.round(item.crowd_base * 100) + '%', background: crowdColor(item.crowd_base) }"></div></div>
              <div class="row" style="gap:5px;margin-top:8px;">
                <span class="badge badge-success" v-if="item.wheelchair">{{ t('hp.wheelchair') }}</span>
                <span class="badge badge-info" v-if="item.elderly">{{ t('hp.elderlyOk') }}</span>
                <span class="badge" v-if="item.children">{{ t('hp.childrenOk') }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- ↓ 详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ locale === 'zh' ? detail.name_zh : detail.name_en }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <!-- ↓ 加载详情 -->
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <!-- ↓ 详情内容 -->
              <div v-else class="grid grid-2">
                <div>
                  <p class="muted" style="margin-top:0;">{{ locale === 'zh' ? detail.desc_zh : detail.desc_en }}</p>
                  <div class="kv"><span class="faint">{{ t('hp.category') }}</span><span>{{ t('hp.cat.' + detail.category) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.district') }}</span><span>{{ detail.district }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.opening') }}</span><span class="mono">{{ detail.open }}:00 – {{ detail.close }}:00</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.duration') }}</span><span class="mono">{{ minutesText(detail.duration_min, locale) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.price') }}</span><span class="mono">{{ detail.price ? ('¥' + detail.price) : t('hp.freeEntry') }}</span></div>
                  <div class="kv"><span class="faint">{{ t('hp.bestTime') }}</span><span>{{ detail.best_time }}</span></div>
                  <div class="divider"></div>
                  <div class="row" style="flex-wrap:wrap;gap:5px;">
                    <span class="badge badge-success" v-if="detail.wheelchair">{{ t('hp.wheelchair') }}</span>
                    <span class="badge badge-info" v-if="detail.elderly">{{ t('hp.elderlyOk') }}</span>
                    <span class="badge" v-if="detail.children">{{ t('hp.childrenOk') }}</span>
                    <span class="badge">{{ t('hp.intensity') }}: {{ t('hp.intensity.' + detail.intensity) }}</span>
                    <span class="badge" v-if="detail.indoor">{{ t('hp.indoor') }}</span>
                  </div>
                  <div class="divider"></div>
                  <div class="label">{{ t('hp.tips') }}</div>
                  <p class="small muted" style="margin:0;">{{ locale === 'zh' ? detail.tips_zh : detail.tips_en }}</p>
                </div>
                <div>
                  <div class="label">{{ t('hp.crowdCurve') }}</div>
                  <div ref="detailChart" class="chart"></div>
                  <div class="row" style="flex-wrap:wrap;gap:5px;margin-top:8px;">
                    <span class="badge" v-for="tag in detail.tags" :key="tag">{{ tag }}</span>
                  </div>
                  <p class="hint" style="margin-top:10px;">{{ t('hp.crowdNote') }}</p>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            // ↓ 返回状态。
            return {
                AIP: window.AIP, // ↑ 平台 API。
                items: [], // ↑ 当前列表。
                categories: [], // ↑ 类型选项。
                interests: [], // ↑ 兴趣选项。
                q: "", // ↑ 关键词。
                category: "", // ↑ 类型过滤。
                interest: "", // ↑ 兴趣过滤。
                maxPrice: null, // ↑ 价格上限。
                accessible: false, // ↑ 只看无障碍。
                loading: false, // ↑ 加载中。
                error: "", // ↑ 错误信息。
                detail: null, // ↑ 详情对象。
                detailLoading: false, // ↑ 详情加载中。
                chart: null, // ↑ 详情图表实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载选项与列表。
            this.loadMeta();
            // ↓ 列表。
            this.load();
        },
        // ↓ 卸载。
        beforeUnmount: function () {
            // ↓ 销毁图表。
            if (this.chart) {
                this.chart.dispose();
                this.chart = null;
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 工具映射。
            crowdBadge: crowdBadge,
            // ↓ 颜色映射。
            crowdColor: crowdColor,
            // ↓ 分钟格式化。
            minutesText: minutesText,
            // ↓ 拥挤等级。
            crowdLevel: function (value) {
                // ↓ 阈值。
                if (value < 0.35) return "low";
                // ↓ 中等。
                if (value < 0.6) return "moderate";
                // ↓ 偏高。
                if (value < 0.78) return "high";
                // ↓ 极高。
                return "very_high";
            },
            // ↓ 加载选项。
            loadMeta: function () {
                // ↓ 请求元数据。
                window.AIP.api.get("/api/domain/planner/meta").then(function (data) {
                    // ↓ 保存。
                    this.categories = data.categories || [];
                    this.interests = data.interests || [];
                }.bind(this)).catch(function () {
                    // ↓ 失败保持空数组，不影响列表。
                    this.categories = [];
                    this.interests = [];
                }.bind(this));
            },
            // ↓ 加载列表。
            load: function () {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 构造查询参数。
                var params = [];
                // ↓ 关键词。
                if (this.q) params.push("q=" + encodeURIComponent(this.q));
                // ↓ 类型。
                if (this.category) params.push("category=" + encodeURIComponent(this.category));
                // ↓ 兴趣。
                if (this.interest) params.push("interest=" + encodeURIComponent(this.interest));
                // ↓ 无障碍。
                if (this.accessible) params.push("accessible=1");
                // ↓ 价格。
                if (this.maxPrice) params.push("max_price=" + this.maxPrice);
                // ↓ 拼接地址。
                var url = "/api/domain/planner/attractions" + (params.length ? ("?" + params.join("&")) : "");
                // ↓ 请求。
                window.AIP.api.get(url).then(function (data) {
                    // ↓ 保存。
                    this.items = data.items || [];
                }.bind(this)).catch(function (err) {
                    // ↓ 展示错误。
                    this.error = err.message || String(err);
                }.bind(this)).finally(function () {
                    // ↓ 结束加载。
                    this.loading = false;
                }.bind(this));
            },
            // ↓ 清空筛选。
            resetFilters: function () {
                // ↓ 重置字段。
                this.q = "";
                this.category = "";
                this.interest = "";
                this.maxPrice = null;
                this.accessible = false;
                // ↓ 重新加载。
                this.load();
            },
            // ↓ 打开详情。
            open: function (id) {
                // ↓ 占位对象，让弹窗先显示。
                this.detail = this.items.find(function (x) {
                    return x.id === id;
                }) || {id: id};
                // ↓ 进入加载。
                this.detailLoading = true;
                // ↓ 请求详情。
                window.AIP.api.get("/api/domain/planner/attractions/" + encodeURIComponent(id)).then(function (data) {
                    // ↓ 保存。
                    this.detail = data.item;
                }.bind(this)).catch(function (err) {
                    // ↓ 关闭详情并提示。
                    this.detail = null;
                    window.AIP.toast(err.message, "error");
                }.bind(this)).finally(function () {
                    // ↓ 结束加载，让详情区域先渲染。
                    this.detailLoading = false;
                    // ↓ 等 DOM 渲染后画曲线。
                    if (this.detail) this.$nextTick(this.renderChart);
                }.bind(this));
            },
            // ↓ 关闭详情。
            closeDetail: function () {
                // ↓ 清空。
                this.detail = null;
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 绘制拥挤曲线。
            renderChart: function () {
                // ↓ 防御。
                if (!this.detail || !this.$refs.detailChart) return;
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 三条曲线。
                var series = [
                    {key: "crowd_weekday", name: locale === "zh" ? "工作日" : "Weekday", color: "#0F766E"},
                    {key: "crowd_weekend", name: locale === "zh" ? "周末" : "Weekend", color: "#C2410C"},
                    {key: "crowd_holiday", name: locale === "zh" ? "节假日" : "Holiday", color: "#BE123C"},
                ].map(function (item) {
                    // ↓ 返回折线。
                    return {
                        name: item.name,
                        type: "line",
                        smooth: true,
                        symbol: "none",
                        data: (this.detail[item.key] || []).map(function (x) {
                            return x.crowd;
                        }),
                        lineStyle: {width: 2.5, color: item.color},
                    };
                }.bind(this));
                // ↓ 小时轴。
                var hours = (this.detail.crowd_weekday || []).map(function (x) {
                    return x.hour;
                });
                // ↓ 配置。
                var option = {
                    backgroundColor: "transparent",
                    grid: {left: 42, right: 16, top: 30, bottom: 34},
                    tooltip: {trigger: "axis"},
                    legend: {top: 0, textStyle: {fontSize: 10, color: "#64748b"}},
                    xAxis: {
                        type: "category",
                        data: hours,
                        axisLabel: {
                            fontSize: 10, color: "#94a3b8", formatter: function (v) {
                                return v + ":00";
                            }
                        }
                    },
                    yAxis: {
                        type: "value",
                        min: 0,
                        max: 1,
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.16)"}}
                    },
                    series: series,
                };
                // ↓ 销毁旧图。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.detailChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、行程历史视图
       ------------------------------------------------------------------ */

    // ↓ 组件定义。
    var HistoryView = {
        // ↓ 组件名。
        name: "HangzhouHistoryView",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hp.history') }}</h1>
            <p class="page-sub">{{ t('hp.historySub') }}</p>
          </div>
          <div class="page-actions">
            <label class="row" style="gap:6px;cursor:pointer;" v-if="isAdmin">
              <input type="checkbox" v-model="showAll" @change="load">
              <span class="small">{{ t('hp.allUsers') }}</span>
            </label>
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 列表 -->
        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="empty">
              <div class="empty-icon"><Icon name="alert" /></div>
              <div class="empty-title">{{ t('hp.loadError') }}</div>
              <div class="empty-text">{{ error }}</div>
              <button class="btn btn-ghost" @click="load">{{ t('common.refresh') }}</button>
            </div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('hp.noHistory') }}</div>
              <div class="empty-text">{{ t('hp.noHistoryText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('hp.planTitle') }}</th>
                    <th>{{ t('hp.profileCol') }}</th>
                    <th>{{ t('hp.daysCol') }}</th>
                    <th>{{ t('hp.costCol') }}</th>
                    <th>{{ t('hp.scoreCol') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td>
                      <div class="strong">{{ locale === 'zh' ? item.title_zh : item.title_en }}</div>
                      <div class="faint small mono">#{{ item.id }} · {{ item.total_km }} km</div>
                    </td>
                    <td><span class="badge badge-accent">{{ profileLabel(item.profile) }}</span></td>
                    <td class="mono">{{ item.days }}</td>
                    <td class="mono">¥{{ money(item.total_cost) }}</td>
                    <td class="mono">{{ item.score }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="openDetail(item.id)">{{ t('hp.view') }}</button>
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
              <div class="modal-title">{{ detail.title[locale] || detail.title.en }}</div>
              <button class="icon-btn" @click="detail = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <!-- ↓ 摘要 -->
              <p class="muted" style="margin-top:0;">{{ detail.summary[locale] || detail.summary.en }}</p>
              <div class="grid grid-4">
                <div class="card stat-card"><div class="stat-label">{{ t('hp.stops') }}</div><div class="stat-value">{{ detail.stats.stops }}</div></div>
                <div class="card stat-card"><div class="stat-label">{{ t('hp.distance') }}</div><div class="stat-value">{{ detail.stats.distance_km }}</div></div>
                <div class="card stat-card"><div class="stat-label">{{ t('hp.cost') }}</div><div class="stat-value">¥{{ money(detail.cost.total) }}</div></div>
                <div class="card stat-card"><div class="stat-label">{{ t('hp.score') }}</div><div class="stat-value">{{ detail.stats.score }}</div></div>
              </div>
              <div class="divider"></div>
              <!-- ↓ 每天摘要 -->
              <div v-for="day in detail.days" :key="day.day" class="card" style="box-shadow:none;margin-bottom:8px;">
                <div class="card-body" style="padding:10px 12px;">
                  <div class="between">
                    <span class="strong">{{ dayLabel(day.day) }} · {{ day.date }}</span>
                    <span class="faint small mono">{{ day.start }} – {{ day.end }}</span>
                  </div>
                  <div class="small muted" style="margin-top:4px;">
                    {{ stopNames(day) }}
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="detail = null">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            // ↓ 返回状态。
            return {
                AIP: window.AIP, // ↑ 平台 API。
                items: [], // ↑ 历史列表。
                loading: false, // ↑ 加载中。
                error: "", // ↑ 错误。
                detail: null, // ↑ 详情。
                showAll: false, // ↑ 管理员查看全部。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                return window.AIP.t;
            },
            // ↓ 是否管理员。
            isAdmin: function () {
                return window.AIP.state.user && window.AIP.state.user.role === "admin";
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载列表。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 人群名称。
            profileLabel: function (key) {
                return labelOf(PROFILE_LABELS, key, this.locale);
            },
            // ↓ 金额。
            money: money,
            // ↓ 天数标题：中文“第 N 天”，英文“Day N”。
            dayLabel: function (n) {
                // ↓ 按语言返回。
                return this.locale === "zh" ? ("第 " + n + " 天") : ("Day " + n);
            },
            // ↓ 日期格式化。
            fmtDate: function () {
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 一天内景点名称的串联文本（模板中直接调用，this 绑定正确）。
            stopNames: function (day) {
                // ↓ 当前语言。
                var locale = this.locale;
                // ↓ 映射并拼接。
                return day.stops.map(function (s) {
                    return locale === "zh" ? s.name_zh : s.name_en;
                }).join(" → ");
            },
            // ↓ 加载。
            load: function () {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 地址。
                var url = "/api/domain/planner/history" + (this.showAll ? "?all=1" : "");
                // ↓ 请求。
                window.AIP.api.get(url).then(function (data) {
                    // ↓ 保存。
                    this.items = data.items || [];
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    this.error = err.message || String(err);
                }.bind(this)).finally(function () {
                    // ↓ 结束。
                    this.loading = false;
                }.bind(this));
            },
            // ↓ 打开详情。
            openDetail: function (id) {
                // ↓ 请求。
                window.AIP.api.get("/api/domain/planner/history/" + id).then(function (data) {
                    // ↓ 保存。
                    this.detail = data.plan;
                }.bind(this)).catch(function (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }.bind(this));
            },
            // ↓ 删除。
            remove: function (item) {
                // ↓ 确认。
                window.AIP.confirm(this.t("common.delete"), this.t("hp.deleteConfirm"), true).then(function (ok) {
                    // ↓ 取消。
                    if (!ok) return null;
                    // ↓ 请求删除。
                    return window.AIP.api.del("/api/domain/planner/history/" + item.id);
                }.bind(this)).then(function (result) {
                    // ↓ 未删除。
                    if (result === null) return;
                    // ↓ 提示并刷新。
                    window.AIP.toast(this.t("toast.deleted"), "success");
                    this.load();
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }.bind(this));
            },
        },
    };

    /* ------------------------------------------------------------------
       五、方法与模型视图
       ------------------------------------------------------------------ */

    // ↓ 组件定义。
    var MethodView = {
        // ↓ 组件名。
        name: "HangzhouMethodView",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('hp.method') }}</h1>
            <p class="page-sub">{{ t('hp.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误与加载 -->
        <div v-if="error" class="card"><div class="table-empty">{{ error }}</div></div>
        <div v-else-if="!model" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>

        <!-- ↓ 算法卡片 -->
        <div v-else class="grid grid-2">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.methodAstar') }}</div><span class="badge badge-accent">f = g + h</span></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('hp.methodAstarText') }}</p>
              <div class="kv"><span class="faint">{{ t('hp.heuristic') }}</span><span class="mono">{{ t('hp.heuristicValue') }}</span></div>
              <div class="kv"><span class="faint">{{ t('hp.optimality') }}</span><span>{{ t('hp.admissible') }}</span></div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.method2opt') }}</div><span class="badge">O(n²·pass)</span></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('hp.method2optText') }}</p>
              <div class="kv"><span class="faint">{{ t('hp.maxPass') }}</span><span class="mono">20</span></div>
              <div class="kv"><span class="faint">{{ t('hp.route') }}</span><span>{{ model.route.local_search }}</span></div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.methodRidge') }}</div><span class="badge badge-accent">L2</span></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('hp.methodRidgeText') }}</p>
              <div class="kv"><span class="faint">alpha</span><span class="mono">{{ model.alpha }}</span></div>
              <div class="kv"><span class="faint">{{ t('hp.samples') }}</span><span class="mono">{{ fmtNum(model.samples) }}</span></div>
              <div class="kv"><span class="faint">{{ t('hp.featureCount') }}</span><span class="mono">{{ model.features.length }}</span></div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.methodCsp') }}</div><span class="badge">{{ t('hp.hardSoft') }}</span></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('hp.methodCspText') }}</p>
              <div class="row" style="flex-wrap:wrap;gap:5px;">
                <span class="badge">{{ t('hp.cspMobility') }}</span>
                <span class="badge">{{ t('hp.cspOpening') }}</span>
                <span class="badge">{{ t('hp.cspBudget') }}</span>
                <span class="badge">{{ t('hp.cspTime') }}</span>
              </div>
            </div>
          </section>
        </div>

        <!-- ↓ 模型指标与系数 -->
        <div v-if="model" class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.modelCard') }}</div><span class="badge badge-accent">{{ model.name }}</span></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div class="stat-card card" style="box-shadow:none;"><div class="stat-label">R² (test)</div><div class="stat-value">{{ model.metrics.r2_test }}</div></div>
                <div class="stat-card card" style="box-shadow:none;"><div class="stat-label">RMSE</div><div class="stat-value">{{ model.metrics.rmse }}</div></div>
                <div class="stat-card card" style="box-shadow:none;"><div class="stat-label">MAE</div><div class="stat-value">{{ model.metrics.mae }}</div></div>
                <div class="stat-card card" style="box-shadow:none;"><div class="stat-label">{{ t('hp.samples') }}</div><div class="stat-value">{{ fmtNum(model.samples) }}</div></div>
              </div>
              <div class="divider"></div>
              <div class="kv"><span class="faint">{{ t('hp.geoNodes') }}</span><span class="mono">{{ model.geo.nodes }}</span></div>
              <div class="kv"><span class="faint">{{ t('hp.geoPairs') }}</span><span class="mono">{{ model.geo.pairs }}</span></div>
              <div class="kv"><span class="faint">{{ t('hp.attractionCount') }}</span><span class="mono">{{ model.attractions }}</span></div>
              <div class="kv"><span class="faint">{{ t('hp.hub') }}</span><span>{{ locale === 'zh' ? model.geo.hub.name_zh : model.geo.hub.name_en }}</span></div>
              <p class="hint" style="margin-top:10px;">{{ model.note }}</p>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.coefChart') }}</div><span class="badge">{{ t('hp.topCoef') }}</span></div>
            <div class="card-body"><div ref="coefChart" class="chart"></div></div>
          </section>
        </div>

        <!-- ↓ 特征与工作流 -->
        <div v-if="model" class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.features') }}</div><span class="badge">{{ model.features.length }}</span></div>
            <div class="card-body">
              <div class="row" style="flex-wrap:wrap;gap:5px;">
                <span class="badge" v-for="f in model.features" :key="f">{{ f }}</span>
              </div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('hp.workflow') }}</div></div>
            <div class="card-body">
              <ol class="muted small" style="padding-left:18px;margin:0;">
                <li>{{ t('hp.wf1') }}</li>
                <li>{{ t('hp.wf2') }}</li>
                <li>{{ t('hp.wf3') }}</li>
                <li>{{ t('hp.wf4') }}</li>
                <li>{{ t('hp.wf5') }}</li>
              </ol>
            </div>
          </section>
        </div>

        <!-- ↓ 局限性 -->
        <section v-if="model" class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('hp.limitations') }}</div></div>
          <div class="card-body">
            <ul class="muted small" style="padding-left:18px;margin:0;">
              <li>{{ t('hp.lim1') }}</li>
              <li>{{ t('hp.lim2') }}</li>
              <li>{{ t('hp.lim3') }}</li>
              <li>{{ t('hp.lim4') }}</li>
            </ul>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            // ↓ 返回状态。
            return {AIP: window.AIP, model: null, stats: null, error: "", chart: null};
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                return window.AIP.t;
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载。
        beforeUnmount: function () {
            // ↓ 销毁图表。
            if (this.chart) {
                this.chart.dispose();
                this.chart = null;
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 数字格式化。
            fmtNum: function () {
                return window.AIP.fmtNum.apply(null, arguments);
            },
            // ↓ 加载模型与统计。
            load: function () {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 并行请求。
                Promise.all([
                    window.AIP.api.get("/api/domain/planner/model"),
                    window.AIP.api.get("/api/domain/planner/stats"),
                ]).then(function (results) {
                    // ↓ 保存。
                    this.model = results[0];
                    this.stats = results[1];
                    // ↓ 渲染系数图。
                    this.$nextTick(this.renderCoef);
                }.bind(this)).catch(function (err) {
                    // ↓ 错误。
                    this.error = err.message || String(err);
                }.bind(this));
            },
            // ↓ 绘制系数条形图。
            renderCoef: function () {
                // ↓ 防御。
                if (!this.model || !this.$refs.coefChart) return;
                // ↓ 系数与特征。
                var rows = this.model.features.map(function (name, i) {
                    // ↓ 返回名称与系数。
                    return {name: name, value: this.model.coef[i] || 0};
                }.bind(this));
                // ↓ 按绝对值排序取前十。
                rows.sort(function (a, b) {
                    return Math.abs(b.value) - Math.abs(a.value);
                });
                // ↓ 截取。
                rows = rows.slice(0, 10);
                // ↓ 反转，让最大值显示在顶部。
                rows.reverse();
                // ↓ 配置。
                var option = {
                    backgroundColor: "transparent",
                    grid: {left: 118, right: 24, top: 12, bottom: 24},
                    tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                    xAxis: {
                        type: "value",
                        axisLabel: {fontSize: 10, color: "#94a3b8"},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.16)"}}
                    },
                    yAxis: {
                        type: "category", data: rows.map(function (r) {
                            return r.name;
                        }), axisLabel: {fontSize: 10, color: "#64748b"}
                    },
                    series: [{
                        type: "bar",
                        data: rows.map(function (r) {
                            return r.value;
                        }),
                        itemStyle: {color: window.AIP.accent(), borderRadius: [0, 4, 4, 0]},
                        barWidth: 12,
                    }],
                };
                // ↓ 销毁旧图。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.coefChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */

    // ↓ 注册到平台外壳。
    window.ProjectPages = {
        // ↓ 登录后默认进入规划页。
        home: "planner",
        // ↓ 四个业务视图。
        views: [
            {
                key: "planner",
                icon: "spark",
                label: {en: "Planner", zh: "行程规划"},
                roles: ["user", "admin"],
                component: PlannerView
            },
            {
                key: "attractions",
                icon: "home",
                label: {en: "Attractions", zh: "景点库"},
                roles: ["user", "admin"],
                component: AttractionsView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "行程历史"},
                roles: ["user", "admin"],
                component: HistoryView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & model", zh: "方法与模型"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：默认英文，可切换中文。
        i18n: {
            en: {
                "hp.planner": "Hangzhou journey designer",
                "hp.plannerSub": "Pick a profile and constraints. The planner selects attractions, optimises the route with A* and 2-opt, predicts hourly crowds with Ridge regression, and writes a timed plan.",
                "hp.constraints": "Your constraints",
                "hp.offline": "Offline model",
                "hp.profile": "Travel profile",
                "hp.days": "Days",
                "hp.daysUnit": "day(s)",
                "hp.hours": "Hours per day",
                "hp.budget": "Budget (CNY)",
                "hp.budgetHint": "0 = unlimited",
                "hp.mobility": "Mobility",
                "hp.pace": "Pace",
                "hp.startTime": "Start time",
                "hp.startDate": "Start date",
                "hp.weather": "Weather",
                "hp.weatherClear": "Clear",
                "hp.weatherCloudy": "Cloudy",
                "hp.weatherLightRain": "Light rain",
                "hp.weatherRain": "Rain",
                "hp.interests": "Interests",
                "hp.interestHint": "Choose any number; the scorer weights attraction type above tags.",
                "hp.privacy": "All computation stays on this machine.",
                "hp.generate": "Generate itinerary",
                "hp.generating": "Planning route and crowds…",
                "hp.howItWorks": "How the planner thinks",
                "hp.step1": "Score 28 Hangzhou attractions against your profile, interests and mobility.",
                "hp.step2": "Order the chosen stops with 2-opt, then run A* between consecutive stops.",
                "hp.step3": "Predict hourly crowds and move each visit into the calmest feasible slot.",
                "hp.step4": "Estimate cost, add tips and cite the offline corpus; save to history.",
                "hp.emptyTitle": "Design a Hangzhou day",
                "hp.emptyText": "Start with a preset such as “Elderly-friendly West Lake” or “Family day at Songcheng”, then adjust the constraints.",
                "hp.daysError": "Days must be between 1 and 7.",
                "hp.daysUnitShort": "d",
                "hp.planReady": "Itinerary ready.",
                "hp.sampleLoaded": "Preset loaded. Adjust anything and generate.",
                "hp.share": "Copy summary",
                "hp.print": "Print / PDF",
                "hp.newPlan": "New plan",
                "hp.popupBlocked": "The print window was blocked by the browser.",
                "hp.stops": "Stops",
                "hp.visitTime": "visited",
                "hp.travelTime": "travel",
                "hp.distance": "Distance",
                "hp.cost": "Estimated cost",
                "hp.person": "person",
                "hp.score": "Plan score",
                "hp.avgCrowd": "avg crowd",
                "hp.routeMap": "Route map",
                "hp.points": "points",
                "hp.crowdChart": "Hourly crowd forecast",
                "hp.modelTag": "Ridge regression",
                "hp.day": "Day",
                "hp.flexTime": "Flexible / rest",
                "hp.break": "Break / lunch window",
                "hp.freeEntry": "Free",
                "hp.crowd": "crowd",
                "hp.peakAvoided": "peak avoided",
                "hp.indoor": "Indoor",
                "hp.travelFromPrev": "from previous stop",
                "hp.baseline": "at arrival",
                "hp.budgetCard": "Cost breakdown",
                "hp.tickets": "Tickets",
                "hp.meals": "Meals",
                "hp.transport": "Local transport",
                "hp.total": "Total",
                "hp.perPerson": "Per person",
                "hp.remaining": "Remaining budget",
                "hp.within": "Within budget",
                "hp.over": "Over budget",
                "hp.unlimited": "No budget cap",
                "hp.tips": "Travel tips",
                "hp.evidence": "Why this plan (offline evidence)",
                "hp.offlineRag": "TF-IDF + BM25",
                "hp.noEvidence": "No corpus passage matched this combination; the plan relies on structured attraction data.",
                "hp.relevance": "relevance",
                "hp.algorithm": "Route optimisation",
                "hp.twoOptGain": "2-opt gain",
                "hp.astarLegs": "A* legs",
                "hp.astarExpanded": "A* expansions",
                "hp.order": "Visit order",
                "hp.alternatives": "Good alternatives",
                "hp.attractions": "Hangzhou attraction library",
                "hp.attractionsSub": "28 attractions with coordinates, duration, price, tags, accessibility, opening hours and predicted crowd curves.",
                "hp.searchPlaceholder": "Search by name, tag or district",
                "hp.category": "Category",
                "hp.allCategories": "All categories",
                "hp.interestFilter": "Interest",
                "hp.allInterests": "All interests",
                "hp.maxPrice": "Max ticket price",
                "hp.accessibleOnly": "Wheelchair accessible only",
                "hp.results": "results",
                "hp.resetFilters": "Reset filters",
                "hp.loadError": "Could not load data",
                "hp.noResults": "No attraction matches",
                "hp.noResultsText": "Try clearing filters or searching a different keyword.",
                "hp.district": "District",
                "hp.opening": "Opening hours",
                "hp.duration": "Suggested duration",
                "hp.price": "Ticket",
                "hp.bestTime": "Best time",
                "hp.wheelchair": "Wheelchair",
                "hp.elderlyOk": "Elderly friendly",
                "hp.childrenOk": "Children friendly",
                "hp.intensity": "Intensity",
                "hp.crowdCurve": "Crowd by hour",
                "hp.crowdNote": "The curve is produced by the trained Ridge model with the current season and day type.",
                "hp.free": "Free",
                "hp.history": "Itinerary history",
                "hp.historySub": "Every generated plan is stored locally; open one to review the day-by-day route.",
                "hp.allUsers": "Show all users",
                "hp.planTitle": "Plan",
                "hp.profileCol": "Profile",
                "hp.daysCol": "Days",
                "hp.costCol": "Cost",
                "hp.scoreCol": "Score",
                "hp.view": "View",
                "hp.deleteConfirm": "Delete this itinerary from history?",
                "hp.noHistory": "No itineraries yet",
                "hp.noHistoryText": "Generate your first plan in the Planner view.",
                "hp.method": "Method, model and evaluation",
                "hp.methodSub": "The planner is a small, fully offline pipeline: constraint filtering, A* + 2-opt routing, Ridge crowd prediction and retrieval-augmented tips.",
                "hp.methodAstar": "A* heuristic search",
                "hp.methodAstarText": "A* expands the node with the smallest f = g + h. The heuristic is straight-line distance converted to minutes, so it never overestimates real travel time and the route stays optimal.",
                "hp.heuristic": "Heuristic",
                "hp.heuristicValue": "straight-line km / speed × 60",
                "hp.optimality": "Optimality",
                "hp.admissible": "Admissible heuristic",
                "hp.method2opt": "2-opt local search",
                "hp.method2optText": "2-opt repeatedly reverses a segment of the tour. It removes crossing edges and strictly decreases total travel time; the loop stops when no reversal improves the route.",
                "hp.maxPass": "Max passes",
                "hp.route": "Route",
                "hp.methodRidge": "Ridge crowd regression",
                "hp.methodRidgeText": "Ridge regression minimises squared error plus an L2 penalty, β = (XᵀX + αI)⁻¹Xᵀy. It stabilises estimates when hourly sin/cos terms and attraction dummies are correlated.",
                "hp.samples": "Training samples",
                "hp.featureCount": "Features",
                "hp.methodCsp": "Constraint satisfaction",
                "hp.methodCspText": "Hard constraints remove infeasible attractions before scoring: wheelchair access, opening hours, distance radius and time capacity. Soft preferences (interest fit, popularity, crowd) decide the ranking.",
                "hp.hardSoft": "Hard + soft",
                "hp.cspMobility": "Mobility",
                "hp.cspOpening": "Opening hours",
                "hp.cspBudget": "Budget",
                "hp.cspTime": "Time capacity",
                "hp.modelCard": "Model card",
                "hp.geoNodes": "Distance-matrix nodes",
                "hp.geoPairs": "Node pairs precomputed",
                "hp.attractionCount": "Attractions",
                "hp.hub": "Start / end hub",
                "hp.coefChart": "Largest coefficients",
                "hp.topCoef": "Top 10",
                "hp.features": "Feature vector",
                "hp.workflow": "Planning workflow",
                "hp.wf1": "Normalise constraints and reject impossible values.",
                "hp.wf2": "Filter attractions by mobility, distance and opening hours.",
                "hp.wf3": "Score, select and optimise the visiting order.",
                "hp.wf4": "Predict crowds and place each stop in the calmest feasible slot.",
                "hp.wf5": "Estimate cost, attach tips and evidence, save to SQLite.",
                "hp.limitations": "Limitations",
                "hp.lim1": "Travel times use straight-line distance with a fixed road factor, not live traffic.",
                "hp.lim2": "Crowd labels come from a deterministic synthetic dataset, not real visitor counts.",
                "hp.lim3": "Holiday flags cover only the main public holidays, not the lunar calendar.",
                "hp.lim4": "Opening hours and ticket prices are approximate and should be checked before travel.",
                "hp.cat.west_lake": "West Lake",
                "hp.cat.temple": "Temple",
                "hp.cat.pagoda": "Pagoda",
                "hp.cat.theme_park": "Theme park",
                "hp.cat.wetland": "Wetland",
                "hp.cat.street": "Street",
                "hp.cat.tea": "Tea village",
                "hp.cat.canal": "Canal",
                "hp.cat.historic": "Heritage",
                "hp.cat.lake": "Lake",
                "hp.cat.nature": "Nature",
                "hp.cat.museum": "Museum",
                "hp.cat.river": "River",
                "hp.intensity.low": "Low",
                "hp.intensity.medium": "Medium",
                "hp.intensity.high": "High",
            },
            zh: {
                "hp.planner": "杭州文旅规划师",
                "hp.plannerSub": "选择人群与约束，规划器会挑选景点、用 A* 与 2-opt 优化路线、用岭回归预测逐小时拥挤度，并生成带时间轴的行程单。",
                "hp.constraints": "你的约束",
                "hp.offline": "离线模型",
                "hp.profile": "出行人群",
                "hp.days": "天数",
                "hp.daysUnit": "天",
                "hp.hours": "每日可玩时长",
                "hp.budget": "预算（元）",
                "hp.budgetHint": "0 表示不限",
                "hp.mobility": "行动能力",
                "hp.pace": "节奏",
                "hp.startTime": "出发时间",
                "hp.startDate": "出发日期",
                "hp.weather": "天气",
                "hp.weatherClear": "晴",
                "hp.weatherCloudy": "多云",
                "hp.weatherLightRain": "小雨",
                "hp.weatherRain": "雨",
                "hp.interests": "兴趣",
                "hp.interestHint": "可多选；打分时景点类型的权重高于标签。",
                "hp.privacy": "全部计算都在本机完成。",
                "hp.generate": "生成行程",
                "hp.generating": "正在规划路线与拥挤度…",
                "hp.howItWorks": "规划器如何思考",
                "hp.step1": "按人群、兴趣与行动能力为 28 个杭州景点打分。",
                "hp.step2": "用 2-opt 调整顺序，再对相邻景点逐段运行 A*。",
                "hp.step3": "预测逐小时拥挤度，把每个景点挪到最舒适的可行时段。",
                "hp.step4": "估算花费、补充贴士与离线语料依据，并保存到历史。",
                "hp.emptyTitle": "设计你的杭州一日",
                "hp.emptyText": "可以先点“带老人游西湖”或“亲子游宋城”预设，再按需调整约束。",
                "hp.daysError": "天数必须在 1 到 7 之间。",
                "hp.daysUnitShort": "天",
                "hp.planReady": "行程已生成。",
                "hp.sampleLoaded": "预设已载入，可继续调整后生成。",
                "hp.share": "复制摘要",
                "hp.print": "打印 / PDF",
                "hp.newPlan": "重新规划",
                "hp.popupBlocked": "浏览器阻止了打印窗口，请允许弹出窗口后重试。",
                "hp.stops": "景点数",
                "hp.visitTime": "游览",
                "hp.travelTime": "通行",
                "hp.distance": "总距离",
                "hp.cost": "预计花费",
                "hp.person": "人",
                "hp.score": "行程质量分",
                "hp.avgCrowd": "平均拥挤度",
                "hp.routeMap": "路线地图",
                "hp.points": "个点",
                "hp.crowdChart": "逐小时拥挤度预测",
                "hp.modelTag": "岭回归",
                "hp.day": "第",
                "hp.flexTime": "机动 / 休息",
                "hp.break": "休息 / 午餐时段",
                "hp.freeEntry": "免费",
                "hp.crowd": "拥挤",
                "hp.peakAvoided": "已避峰",
                "hp.indoor": "室内",
                "hp.travelFromPrev": "距上一站",
                "hp.baseline": "刚到时段",
                "hp.budgetCard": "费用明细",
                "hp.tickets": "门票",
                "hp.meals": "餐饮",
                "hp.transport": "市内交通",
                "hp.total": "合计",
                "hp.perPerson": "人均",
                "hp.remaining": "预算余额",
                "hp.within": "预算内",
                "hp.over": "超出预算",
                "hp.unlimited": "未设预算",
                "hp.tips": "出行贴士",
                "hp.evidence": "规划依据（离线检索）",
                "hp.offlineRag": "TF-IDF + BM25",
                "hp.noEvidence": "该组合没有命中语料，行程主要依据结构化景点数据。",
                "hp.relevance": "相关度",
                "hp.algorithm": "路线优化",
                "hp.twoOptGain": "2-opt 改进",
                "hp.astarLegs": "A* 分段数",
                "hp.astarExpanded": "A* 扩展节点",
                "hp.order": "访问顺序",
                "hp.alternatives": "优质备选",
                "hp.attractions": "杭州景点库",
                "hp.attractionsSub": "28 个景点，含坐标、建议时长、门票、标签、无障碍、开放时间与预测拥挤曲线。",
                "hp.searchPlaceholder": "按名称、标签或地区搜索",
                "hp.category": "类型",
                "hp.allCategories": "全部类型",
                "hp.interestFilter": "兴趣",
                "hp.allInterests": "全部兴趣",
                "hp.maxPrice": "门票上限",
                "hp.accessibleOnly": "只看无障碍",
                "hp.results": "条结果",
                "hp.resetFilters": "重置筛选",
                "hp.loadError": "数据加载失败",
                "hp.noResults": "没有匹配的景点",
                "hp.noResultsText": "可以清空筛选或换一个关键词。",
                "hp.district": "所在区域",
                "hp.opening": "开放时间",
                "hp.duration": "建议游玩",
                "hp.price": "门票",
                "hp.bestTime": "最佳时段",
                "hp.wheelchair": "无障碍",
                "hp.elderlyOk": "老人友好",
                "hp.childrenOk": "亲子友好",
                "hp.intensity": "强度",
                "hp.crowdCurve": "分时拥挤度",
                "hp.crowdNote": "曲线由训练好的岭回归模型按当前季节与日类型生成。",
                "hp.free": "免费",
                "hp.history": "行程历史",
                "hp.historySub": "每次生成的行程都保存在本地，可打开查看逐日路线。",
                "hp.allUsers": "查看全部用户",
                "hp.planTitle": "行程",
                "hp.profileCol": "人群",
                "hp.daysCol": "天数",
                "hp.costCol": "花费",
                "hp.scoreCol": "评分",
                "hp.view": "查看",
                "hp.deleteConfirm": "确定从历史中删除这条行程？",
                "hp.noHistory": "还没有行程",
                "hp.noHistoryText": "先去“行程规划”生成第一条行程。",
                "hp.method": "方法、模型与评估",
                "hp.methodSub": "规划器是一条完全离线的小型流水线：约束过滤、A* + 2-opt 路线、岭回归拥挤预测与检索增强贴士。",
                "hp.methodAstar": "A* 启发式搜索",
                "hp.methodAstarText": "A* 每次扩展 f = g + h 最小的节点。启发函数是直线距离换算的分钟数，不会高估真实通行时间，因此路线仍是最优解。",
                "hp.heuristic": "启发函数",
                "hp.heuristicValue": "直线公里 / 速度 × 60",
                "hp.optimality": "最优性",
                "hp.admissible": "启发函数可采纳",
                "hp.method2opt": "2-opt 局部搜索",
                "hp.method2optText": "2-opt 反复翻转路线中的一段，消除交叉边并严格缩短总时间；当没有任何翻转能改进时停止。",
                "hp.maxPass": "最大轮数",
                "hp.route": "路线",
                "hp.methodRidge": "岭回归拥挤预测",
                "hp.methodRidgeText": "岭回归在平方误差上加入 L2 惩罚，β = (XᵀX + αI)⁻¹Xᵀy。当小时的 sin/cos 项与景点类型独热编码相关时，它能稳定估计。",
                "hp.samples": "训练样本",
                "hp.featureCount": "特征数",
                "hp.methodCsp": "约束满足",
                "hp.methodCspText": "硬约束在打分前就排除不可行景点：无障碍、开放时间、距离半径与时间容量；软偏好（兴趣、人气、拥挤）决定排序。",
                "hp.hardSoft": "硬约束 + 软偏好",
                "hp.cspMobility": "行动能力",
                "hp.cspOpening": "开放时间",
                "hp.cspBudget": "预算",
                "hp.cspTime": "时间容量",
                "hp.modelCard": "模型卡片",
                "hp.geoNodes": "距离矩阵节点",
                "hp.geoPairs": "预计算点对",
                "hp.attractionCount": "景点数",
                "hp.hub": "起终点枢纽",
                "hp.coefChart": "绝对值最大的系数",
                "hp.topCoef": "前 10 项",
                "hp.features": "特征向量",
                "hp.workflow": "规划流程",
                "hp.wf1": "规范化约束并拒绝非法取值。",
                "hp.wf2": "按行动能力、距离与开放时间过滤景点。",
                "hp.wf3": "打分、挑选并优化访问顺序。",
                "hp.wf4": "预测拥挤度并把每个景点安排到最舒适的可行时段。",
                "hp.wf5": "估算花费、附上贴士与依据，保存到 SQLite。",
                "hp.limitations": "局限性",
                "hp.lim1": "通行时间用直线距离乘以固定道路系数，不包含实时路况。",
                "hp.lim2": "拥挤标签由确定性合成数据生成，并非真实客流统计。",
                "hp.lim3": "节假日只覆盖主要法定假日，不含农历节日。",
                "hp.lim4": "开放时间与票价是近似值，出行前应再次核实。",
                "hp.cat.west_lake": "西湖",
                "hp.cat.temple": "寺院",
                "hp.cat.pagoda": "古塔",
                "hp.cat.theme_park": "主题乐园",
                "hp.cat.wetland": "湿地",
                "hp.cat.street": "街区",
                "hp.cat.tea": "茶村",
                "hp.cat.canal": "运河",
                "hp.cat.historic": "古迹",
                "hp.cat.lake": "湖泊",
                "hp.cat.nature": "自然",
                "hp.cat.museum": "博物馆",
                "hp.cat.river": "江河",
                "hp.intensity.low": "低",
                "hp.intensity.medium": "中",
                "hp.intensity.high": "高",
            },
        },
    };
})();
