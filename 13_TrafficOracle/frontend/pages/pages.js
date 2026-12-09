/* ==========================================================================
   pages.js —— 智能交通拥堵预测与诱导（TrafficOracle）的业务页面

   页面结构：
   1. Live map：ECharts 路网图、拥堵图例、路段详情、1 小时预测、事件模拟、A* 绕行；
   2. Forecast：走廊对比图、单路段轨迹、因果归因、模型误差表；
   3. Alerts & history：告警列表与绕行历史（详情/删除）；
   4. Method：岭回归/AR、因果模型、A* 与模型局限的完整说明。

   所有平台能力都通过 window.AIP 在运行时访问；页面文件在 shell.js 之前加载，
   因此这里不能提前解构 AIP。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误、未声明变量会立即报错，避免静默失败。

    // ↓ 拥堵等级 -> 颜色；与后端 LEVELS 的 key 一一对应。
    const LEVEL_COLORS = {
        smooth: "#16A34A",    // ↑ 畅通：绿色。
        moderate: "#EAB308",  // ↑ 缓行：黄色。
        heavy: "#F97316",     // ↑ 拥堵：橙色。
        severe: "#DC2626",    // ↑ 严重：红色。
    };

    // ↓ 把等级 key 转为颜色；未知等级用灰色兜底。
    function levelColor(key) {
        // ↓ 查表。
        return LEVEL_COLORS[key] || "#94A3B8";
    }

    // ↓ 把 0..1 的拥堵指数转成整数百分比。
    function pct(value) {
        // ↓ 防御空值。
        if (value === null || value === undefined) return 0;
        // ↑ 四舍五入。
        return Math.round(Number(value) * 100);
    }

    // ↓ 保留一位小数，用于 MAE（指数点）等指标。
    function oneDecimal(value) {
        // ↓ 防御空值。
        if (value === null || value === undefined) return "—";
        // ↑ 转数字并保留一位。
        return Number(value).toFixed(1);
    }

    // ↓ 按当前语言取节点名。
    function nodeName(node, locale) {
        // ↓ 空值兜底。
        if (!node) return "";
        // ↑ 中文优先。
        return locale === "zh" ? (node.name_zh || node.name_en || node.id) : (node.name_en || node.name_zh || node.id);
    }

    // ↓ 按当前语言取路段名。
    function edgeName(edge, locale) {
        // ↓ 空值兜底。
        if (!edge) return "";
        // ↑ 中文优先。
        return locale === "zh" ? (edge.name_zh || edge.name_en || edge.id) : (edge.name_en || edge.name_zh || edge.id);
    }

    // ↓ 告警等级 -> 徽标样式。
    function levelBadge(level) {
        // ↓ 严重用危险色、拥堵用警告色、其余用信息色。
        return level === "severe" ? "badge-danger" : (level === "heavy" ? "badge-warning" : (level === "moderate" ? "badge-info" : "badge-success"));
    }

    // ↓ 等级 key -> 双语名称；避免界面直接显示 smooth/heavy 这类内部代号。
    const LEVEL_LABELS = {
        smooth: {en: "Smooth", zh: "畅通"},
        moderate: {en: "Moderate", zh: "缓行"},
        heavy: {en: "Heavy", zh: "拥堵"},
        severe: {en: "Severe", zh: "严重"},
    };

    // ↓ 按语言取等级名称。
    function levelText(key, locale) {
        // ↓ 查表。
        const item = LEVEL_LABELS[key];
        // ↑ 找不到时回退原 key。
        return item ? (locale === "zh" ? item.zh : item.en) : (key || "");
    }

    // ↓ 因果因素颜色：降雨蓝、事件红、高峰橙。
    function factorColor(key) {
        // ↓ 映射。
        return key === "rain" ? "#0EA5E9" : (key === "incident" ? "#DC2626" : "#F59E0B");
    }

    /* ------------------------------------------------------------------
       一、实时路网
       ------------------------------------------------------------------ */
    const LiveMap = {
        // ↓ 组件名。
        name: "TrafficLiveMap",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('to.liveTitle') }}</h1>
            <p class="page-sub">{{ t('to.liveSub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge" :class="network && network.state.rain ? 'badge-info' : ''">
              {{ network && network.state.rain ? t('to.rainOn') : t('to.rainOff') }}
            </span>
            <span class="badge" :class="network && network.state.incident_edge ? 'badge-danger' : 'badge-success'">
              {{ network && network.state.incident_edge ? t('to.incidentActive') : t('to.incidentNone') }}
            </span>
            <button class="btn btn-ghost" @click="loadNetwork"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <!-- ↓ 错误状态 -->
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('to.loadError') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="loadNetwork">{{ t('common.refresh') }}</button>
          </div>
        </div>
        <!-- ↓ 正常状态 -->
        <template v-else-if="network">
          <!-- ↓ 顶部指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.avgCongestion') }}</div>
              <div class="stat-value">{{ pct(network.summary.average) }}%</div>
              <div class="stat-foot">{{ network.current_label }} · {{ t('to.avgFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.severeSegments') }}</div>
              <div class="stat-value">{{ network.summary.counts.severe }}</div>
              <div class="stat-foot">{{ t('to.heavyCount') }} {{ network.summary.counts.heavy }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.incidentNow') }}</div>
              <div class="stat-value" style="font-size:18px;">{{ incidentLabel }}</div>
              <div class="stat-foot">{{ network.state.incident_type || t('to.none') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.modelMae') }}</div>
              <div class="stat-value">{{ network.model.mae !== null ? oneDecimal(network.model.mae * 100) : '—' }}</div>
              <div class="stat-foot">{{ t('to.modelMaeFoot') }}</div>
            </div>
          </div>

          <div class="split mt-16">
            <!-- ↓ 左侧：路网图 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('to.mapTitle') }}</div>
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <span v-for="level in network.levels" :key="level.key" class="badge" style="background:transparent;border:1px solid var(--line);">
                    <span class="dot" :style="{ background: levelColor(level.key), width: '8px', height: '8px', borderRadius: '50%', display: 'inline-block', marginRight: '5px' }"></span>
                    {{ locale === 'zh' ? level.zh : level.en }}
                  </span>
                </div>
              </div>
              <div class="card-body">
                <div ref="map" class="chart lg"></div>
                <div class="hint mt-8">{{ t('to.mapHint') }}</div>
              </div>
            </section>

            <!-- ↓ 右侧：操作面板 -->
            <div class="stack">
              <!-- ↓ 选中路段 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('to.selectedSegment') }}</div>
                  <button class="btn btn-sm btn-primary" :disabled="forecastLoading || !selectedEdgeId" @click="runForecast">
                    <span v-if="forecastLoading" class="btn-spinner"></span>
                    <Icon v-else name="play" :size="14" />
                    <span>{{ t('to.runForecast') }}</span>
                  </button>
                </div>
                <div class="card-body">
                  <div class="field">
                    <label class="label">{{ t('to.chooseSegment') }}</label>
                    <select class="select" v-model="selectedEdgeId" @change="loadSelected(false)">
                      <option v-for="edge in network.edges" :key="edge.id" :value="edge.id">{{ edgeName(edge, locale) }}</option>
                    </select>
                  </div>
                  <div v-if="selectedEdge" class="grid grid-3 mt-8">
                    <div class="card stat-card" style="box-shadow:none;">
                      <div class="stat-label">{{ t('to.now') }}</div>
                      <div class="stat-value" style="font-size:22px;color:var(--danger);">{{ pct(selectedEdge.congestion) }}%</div>
                      <div class="stat-foot">{{ t('to.level') }} {{ levelText(selectedEdge.level, locale) }}</div>
                    </div>
                    <div class="card stat-card" style="box-shadow:none;">
                      <div class="stat-label">{{ t('to.nextHour') }}</div>
                      <div class="stat-value" style="font-size:22px;">{{ pct(selectedEdge.predicted) }}%</div>
                      <div class="stat-foot">{{ t('to.level') }} {{ levelText(selectedEdge.level_pred, locale) }}</div>
                    </div>
                    <div class="card stat-card" style="box-shadow:none;">
                      <div class="stat-label">{{ t('to.travelTime') }}</div>
                      <div class="stat-value" style="font-size:22px;">{{ selectedEdge.travel_min }}</div>
                      <div class="stat-foot">{{ t('to.minUnit') }} · {{ selectedEdge.length_km }} km</div>
                    </div>
                  </div>
                  <div ref="segChart" class="chart sm mt-8"></div>
                  <div v-if="forecast && forecast.causal" class="mt-8">
                    <div class="label">{{ t('to.causalShort') }}</div>
                    <div class="row" style="gap:6px;flex-wrap:wrap;">
                      <span v-for="f in forecast.causal.factors" :key="f.key" class="badge" :style="{ border: '1px solid ' + factorColor(f.key), background: 'transparent' }">
                        {{ locale === 'zh' ? f.label_zh : f.label_en }} {{ f.share }}%
                      </span>
                    </div>
                  </div>
                </div>
              </section>

              <!-- ↓ 事件模拟 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('to.incidentSim') }}</div>
                  <span class="badge" :class="network.state.incident_edge ? 'badge-danger' : 'badge-success'">{{ network.state.incident_edge ? t('to.active') : t('to.clear') }}</span>
                </div>
                <div class="card-body">
                  <div class="field">
                    <label class="label">{{ t('to.scenario') }}</label>
                    <select class="select" v-model="scenarioId" @change="onScenarioChange">
                      <option value="">{{ t('to.customScenario') }}</option>
                      <option v-for="s in scenarios" :key="s.id" :value="s.id">{{ locale === 'zh' ? s.title_zh : s.title_en }}</option>
                    </select>
                  </div>
                  <div class="form-row">
                    <div class="field">
                      <label class="label">{{ t('to.edge') }}</label>
                      <select class="select" v-model="incidentForm.edge_id">
                        <option v-for="edge in network.edges" :key="edge.id" :value="edge.id">{{ edgeName(edge, locale) }}</option>
                      </select>
                    </div>
                    <div class="field">
                      <label class="label">{{ t('to.type') }}</label>
                      <select class="select" v-model="incidentForm.type">
                        <option value="accident">{{ t('to.accident') }}</option>
                        <option value="construction">{{ t('to.construction') }}</option>
                        <option value="event">{{ t('to.event') }}</option>
                      </select>
                    </div>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('to.severity') }} · {{ incidentForm.severity }}%</label>
                    <input class="input" type="range" min="5" max="45" step="1" v-model.number="incidentForm.severity" />
                  </div>
                  <label class="row" style="gap:8px;cursor:pointer;">
                    <input type="checkbox" v-model="incidentForm.rain" />
                    <span class="small">{{ t('to.rainToggle') }}</span>
                  </label>
                  <div class="row mt-8" style="gap:8px;">
                    <button class="btn btn-primary btn-sm" :disabled="incidentLoading" @click="applyIncident">
                      <span v-if="incidentLoading" class="btn-spinner"></span>
                      <span>{{ t('to.apply') }}</span>
                    </button>
                    <button class="btn btn-ghost btn-sm" :disabled="incidentLoading" @click="clearIncident">
                      <Icon name="x" :size="14" /> {{ t('to.clear') }}
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('to.incidentHint') }}</div>
                </div>
              </section>

              <!-- ↓ 绕行 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('to.reroute') }}</div>
                  <span class="badge badge-accent">A*</span>
                </div>
                <div class="card-body">
                  <div class="form-row">
                    <div class="field">
                      <label class="label">{{ t('to.start') }}</label>
                      <select class="select" v-model="routeForm.start">
                        <option v-for="node in network.nodes" :key="node.id" :value="node.id">{{ nodeName(node, locale) }}</option>
                      </select>
                    </div>
                    <div class="field">
                      <label class="label">{{ t('to.goal') }}</label>
                      <select class="select" v-model="routeForm.goal">
                        <option v-for="node in network.nodes" :key="node.id" :value="node.id">{{ nodeName(node, locale) }}</option>
                      </select>
                    </div>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('to.avoid') }}</label>
                    <select class="select" v-model="routeForm.avoid_edge">
                      <option value="">{{ t('to.autoAvoid') }}</option>
                      <option v-for="edge in network.edges" :key="edge.id" :value="edge.id">{{ edgeName(edge, locale) }}</option>
                    </select>
                  </div>
                  <button class="btn btn-primary" style="width:100%;" :disabled="routeLoading" @click="runReroute">
                    <span v-if="routeLoading" class="btn-spinner"></span>
                    <Icon v-else name="activity" :size="15" />
                    <span>{{ t('to.computeDetour') }}</span>
                  </button>
                  <div v-if="routeError" class="hint mt-8" style="color:var(--danger);">{{ routeError }}</div>
                  <div v-if="routeResult" class="mt-16">
                    <div class="between">
                      <span class="muted">{{ t('to.baseline') }}</span>
                      <span class="mono">{{ routeResult.baseline.minutes }} {{ t('to.minUnit') }}</span>
                    </div>
                    <div class="between mt-8">
                      <span class="muted">{{ t('to.detour') }}</span>
                      <span class="mono">{{ routeResult.detour.minutes }} {{ t('to.minUnit') }}</span>
                    </div>
                    <div class="row between mt-8">
                      <span class="small muted">{{ t('to.avoided') }}: {{ locale === 'zh' ? routeResult.avoided_edge.name_zh : routeResult.avoided_edge.name_en }}</span>
                      <span class="badge" :class="routeResult.gain_min >= 0 ? 'badge-success' : 'badge-warning'">{{ gainText }}</span>
                    </div>
                    <div class="label mt-16">{{ t('to.routeSegments') }}</div>
                    <div class="stack" style="gap:4px;max-height:220px;overflow-y:auto;">
                      <div v-for="seg in routeResult.detour.edges" :key="seg.edge_id" class="row between small">
                        <span>{{ edgeName(seg, locale) }}</span>
                        <span class="mono">{{ pct(seg.congestion) }}% · {{ seg.minutes }} {{ t('to.minUnit') }}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </div>
          </div>
        </template>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,                 // ↑ 平台对象，模板里可直接访问。
                network: null,                   // ↑ /network 返回的全部数据。
                loading: false,                  // ↑ 首次加载状态。
                error: "",                       // ↑ 加载错误信息。
                selectedEdgeId: "e18",           // ↑ 默认选中中河高架事故路段。
                forecast: null,                  // ↑ 选中路段的详细预测。
                forecastLoading: false,          // ↑ 预测按钮加载状态。
                scenarios: [],                   // ↑ 事件场景预设。
                scenarioId: "",                  // ↑ 当前选择的预设。
                incidentForm: {edge_id: "e18", type: "accident", severity: 25, rain: false}, // ↑ 事件表单。
                incidentLoading: false,          // ↑ 事件按钮加载状态。
                routeForm: {start: "daguan", goal: "qianjiang", avoid_edge: ""}, // ↑ 绕行表单。
                routeResult: null,               // ↑ 绕行结果。
                routeLoading: false,             // ↑ 绕行加载状态。
                routeError: "",                  // ↑ 绕行错误。
                mapChart: null,                  // ↑ 路网图实例。
                segChart: null,                  // ↑ 路段预测图实例。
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
            selectedEdge() {
                // ↓ 没有网络时返回 null。
                if (!this.network) return null;
                // ↑ 查找选中路段。
                return this.network.edges.find((edge) => edge.id === this.selectedEdgeId) || null;
            },
            incidentLabel() {
                // ↓ 没有网络。
                if (!this.network) return "";
                // ↑ 有事件则显示路段名，否则显示“无”。
                if (!this.network.state.incident_edge) return this.t('to.none');
                // ↑ 双语名称。
                return this.locale === "zh" ? this.network.state.incident_name_zh : this.network.state.incident_name_en;
            },
            gainText() {
                // ↓ 没有结果。
                if (!this.routeResult) return "";
                // ↑ 正数表示节省，负数表示更慢。
                if (this.routeResult.gain_min >= 0) {
                    // ↑ 节省。
                    return this.t('to.minSaved').replace("{n}", oneDecimal(this.routeResult.gain_min));
                }
                // ↑ 更慢。
                return this.t('to.minSlower').replace("{n}", oneDecimal(Math.abs(this.routeResult.gain_min)));
            },
        },
        // ↓ 挂载：加载路网与场景。
        mounted() {
            // ↑ 首次加载。
            this.loadNetwork();
            // ↑ 场景列表。
            this.loadScenarios();
        },
        // ↓ 语言切换时重绘图表，保证图例与悬停提示也是双语。
        watch: {
            locale() {
                // ↑ 等 DOM 更新后重绘。
                this.$nextTick(() => {
                    // ↑ 路网。
                    this.renderMap();
                    // ↑ 路段图。
                    this.renderSegChart();
                });
            },
        },
        // ↓ 卸载：释放图表，避免内存泄漏。
        beforeUnmount() {
            // ↓ 销毁路网图。
            if (this.mapChart) this.mapChart.dispose();
            // ↓ 销毁预测图。
            if (this.segChart) this.segChart.dispose();
        },
        // ↓ 方法。
        methods: {
            pct: pct,
            oneDecimal: oneDecimal,
            levelColor: levelColor,
            nodeName: nodeName,
            edgeName: edgeName,
            factorColor: factorColor,
            levelText: levelText,
            // ↓ 加载路网。
            async loadNetwork() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/traffic/network");
                    // ↓ 保存。
                    this.network = data;
                    // ↓ 如果选中的路段已不存在，退回第一条。
                    if (!data.edges.some((edge) => edge.id === this.selectedEdgeId) && data.edges.length) {
                        // ↑ 回退。
                        this.selectedEdgeId = data.edges[0].id;
                    }
                    // ↓ 渲染地图与路段图。
                    this.$nextTick(() => {
                        // ↑ 地图。
                        this.renderMap();
                        // ↑ 路段预测图。
                        this.renderSegChart();
                    });
                    // ↓ 同步加载选中路段预测（不弹提示）。
                    await this.loadSelected(true);
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↑ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 加载事件场景。
            async loadScenarios() {
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.get("/api/domain/traffic/incidents");
                    // ↓ 保存。
                    this.scenarios = data.scenarios || [];
                } catch (err) {
                    // ↓ 静默失败：没有预设也不影响手动填写。
                    this.scenarios = [];
                }
            },
            // ↓ 选择预设后填充表单。
            onScenarioChange() {
                // ↓ 找到预设。
                const preset = this.scenarios.find((item) => item.id === this.scenarioId);
                // ↓ 未选择则返回。
                if (!preset) return;
                // ↓ 填充路段。
                this.incidentForm.edge_id = preset.edge_id;
                // ↓ 类型。
                this.incidentForm.type = preset.type;
                // ↓ 严重度转百分比。
                this.incidentForm.severity = Math.round(Number(preset.severity) * 100);
                // ↓ 提示。
                window.AIP.toast(this.t('to.scenarioLoaded'), "info");
            },
            // ↓ 加载选中路段的详细预测。
            async loadSelected(silent) {
                // ↓ 没有选中路段。
                if (!this.selectedEdgeId) return;
                try {
                    // ↓ GET 无副作用。
                    const data = await window.AIP.api.get("/api/domain/traffic/forecast?edge_id=" + encodeURIComponent(this.selectedEdgeId) + "&horizon=3");
                    // ↓ 保存。
                    this.forecast = data;
                    // ↓ 重绘。
                    this.$nextTick(this.renderSegChart);
                    // ↓ 非静默时提示。
                    if (!silent) window.AIP.toast(this.t('to.forecastLoaded'), "success");
                } catch (err) {
                    // ↓ 提示。
                    if (!silent) window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 主动运行预测：POST 会写预测记录并可能生成告警。
            async runForecast() {
                // ↓ 防重复。
                if (this.forecastLoading) return;
                // ↓ 加载。
                this.forecastLoading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/traffic/forecast", {
                        edge_id: this.selectedEdgeId,
                        horizon: 3
                    });
                    // ↓ 保存。
                    this.forecast = data;
                    // ↓ 重绘。
                    this.$nextTick(this.renderSegChart);
                    // ↓ 提示。
                    window.AIP.toast(this.t('to.forecastSaved'), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.forecastLoading = false;
                }
            },
            // ↓ 应用事件模拟。
            async applyIncident() {
                // ↓ 防重复。
                if (this.incidentLoading) return;
                // ↓ 加载。
                this.incidentLoading = true;
                try {
                    // ↓ 请求：严重度从百分比转回 0..1。
                    const data = await window.AIP.api.post("/api/domain/traffic/incident", {
                        edge_id: this.incidentForm.edge_id,
                        type: this.incidentForm.type,
                        severity: this.incidentForm.severity / 100,
                        rain: this.incidentForm.rain,
                    });
                    // ↓ 提示。
                    window.AIP.toast(this.t('to.incidentApplied'), "success");
                    // ↓ 重新加载路网。
                    await this.loadNetwork();
                    // ↓ 如果事件正好在选中路段，刷新详情。
                    if (data.edge && data.edge.id === this.selectedEdgeId) {
                        // ↑ 重新预测。
                        await this.loadSelected(true);
                    }
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.incidentLoading = false;
                }
            },
            // ↓ 清除事件。
            async clearIncident() {
                // ↓ 防重复。
                if (this.incidentLoading) return;
                // ↓ 加载。
                this.incidentLoading = true;
                try {
                    // ↓ 请求。
                    await window.AIP.api.del("/api/domain/traffic/incident");
                    // ↓ 重置表单。
                    this.scenarioId = "";
                    // ↓ 提示。
                    window.AIP.toast(this.t('to.incidentCleared'), "success");
                    // ↓ 重新加载路网。
                    await this.loadNetwork();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.incidentLoading = false;
                }
            },
            // ↓ 执行 A* 绕行。
            async runReroute() {
                // ↓ 防重复。
                if (this.routeLoading) return;
                // ↓ 清空错误。
                this.routeError = "";
                // ↓ 起点终点不能相同。
                if (this.routeForm.start === this.routeForm.goal) {
                    // ↑ 本地校验。
                    this.routeError = this.t('to.sameNode');
                    // ↑ 提示。
                    window.AIP.toast(this.t('to.sameNode'), "error");
                    // ↑ 结束。
                    return;
                }
                // ↓ 加载。
                this.routeLoading = true;
                try {
                    // ↓ 请求。
                    const data = await window.AIP.api.post("/api/domain/traffic/reroute", {
                        start: this.routeForm.start,
                        goal: this.routeForm.goal,
                        avoid_edge: this.routeForm.avoid_edge,
                    });
                    // ↓ 不可行。
                    if (!data.found) {
                        // ↑ 记录错误。
                        this.routeError = data.message || this.t('to.noDetour');
                        // ↑ 提示。
                        window.AIP.toast(this.routeError, "error");
                        // ↑ 结束。
                        return;
                    }
                    // ↓ 保存结果。
                    this.routeResult = data;
                    // ↓ 重绘地图以高亮路线。
                    this.$nextTick(this.renderMap);
                    // ↓ 提示。
                    window.AIP.toast(this.t('to.rerouteDone'), "success");
                } catch (err) {
                    // ↓ 记录并提示。
                    this.routeError = err.message;
                    // ↑ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.routeLoading = false;
                }
            },
            // ↓ 渲染路网图。
            renderMap() {
                // ↓ 没有数据或容器则返回。
                if (!this.network || !this.$refs.map) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 计算每个节点的度（连接数），用于调整符号大小。
                const degree = {};
                // ↓ 逐条边累计。
                this.network.edges.forEach((edge) => {
                    // ↑ 两端各加一。
                    degree[edge.source] = (degree[edge.source] || 0) + 1;
                    degree[edge.target] = (degree[edge.target] || 0) + 1;
                });
                // ↓ 起点/终点（绕行结果存在时高亮）。
                const startId = this.routeResult ? this.routeResult.start.id : "";
                // ↓ 终点。
                const goalId = this.routeResult ? this.routeResult.goal.id : "";
                // ↓ 绕行路段集合。
                const detourSet = {};
                // ↓ 有结果则填充。
                if (this.routeResult && this.routeResult.detour && this.routeResult.detour.edges) {
                    this.routeResult.detour.edges.forEach((seg) => {
                        // ↑ 记录。
                        detourSet[seg.edge_id] = true;
                    });
                }
                // ↓ 原路线集合。
                const baselineSet = {};
                // ↓ 有结果则填充。
                if (this.routeResult && this.routeResult.baseline && this.routeResult.baseline.edges) {
                    this.routeResult.baseline.edges.forEach((seg) => {
                        // ↑ 记录。
                        baselineSet[seg.edge_id] = true;
                    });
                }
                // ↓ 节点数据。
                const nodes = this.network.nodes.map((node) => {
                    // ↓ 是否为起终点。
                    const isStart = node.id === startId;
                    // ↓ 是否为终点。
                    const isGoal = node.id === goalId;
                    // ↑ 返回。
                    return {
                        id: node.id,
                        name: nodeName(node, locale),
                        x: Number(node.x) * 6.4,
                        y: Number(node.y) * 4.2,
                        symbolSize: isStart || isGoal ? 24 : (14 + Math.min(8, (degree[node.id] || 1) * 1.4)),
                        itemStyle: {
                            color: isStart ? "#0EA5E9" : (isGoal ? "#7C3AED" : "#64748B"),
                            borderColor: "#ffffff",
                            borderWidth: 1.5,
                        },
                        label: {show: true, fontSize: 8.5, color: "#475569", position: "right"},
                    };
                });
                // ↓ 连线数据。
                const links = this.network.edges.map((edge) => {
                    // ↓ 是否在绕行路线上。
                    const onDetour = !!detourSet[edge.id];
                    // ↓ 是否在原路线上。
                    const onBaseline = !!baselineSet[edge.id];
                    // ↓ 颜色优先级：绕行 > 原路线 > 拥堵等级。
                    const color = onDetour ? window.AIP.accent() : (onBaseline ? "#94A3B8" : levelColor(edge.level));
                    // ↓ 线宽。
                    const width = onDetour ? 7 : (onBaseline ? 5 : (1.4 + edge.congestion * 3.2));
                    // ↑ 返回。
                    return {
                        source: edge.source,
                        target: edge.target,
                        edge_id: edge.id,
                        name: edgeName(edge, locale),
                        congestion: edge.congestion,
                        predicted: edge.predicted,
                        lineStyle: {
                            color: color,
                            width: width,
                            opacity: onBaseline && !onDetour ? 0.55 : 0.92,
                            curveness: 0.02,
                        },
                    };
                });
                // ↓ ECharts 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {
                        confine: true,
                        formatter: (params) => {
                            // ↓ 边：显示名称、当前与预测。
                            if (params.dataType === "edge") {
                                // ↑ 拼接（不使用模板字符串，避免与 Vue 模板冲突）。
                                return params.data.name + "<br/>" + this.t('to.now') + ": " + pct(params.data.congestion) + "%"
                                    + "<br/>" + this.t('to.nextHour') + ": " + pct(params.data.predicted) + "%";
                            }
                            // ↓ 节点只显示名称。
                            return params.name;
                        },
                    },
                    series: [{
                        type: "graph",
                        layout: "none",
                        roam: true,
                        draggable: true,
                        data: nodes,
                        links: links,
                        label: {show: true},
                        edgeSymbol: ["none", "none"],
                        emphasis: {
                            focus: "adjacency",
                            lineStyle: {width: 6},
                            label: {fontSize: 11, fontWeight: "bold"},
                        },
                        lineStyle: {opacity: 0.9},
                    }],
                };
                // ↓ 销毁旧实例并创建新实例。
                if (this.mapChart) this.mapChart.dispose();
                // ↑ 创建。
                this.mapChart = window.AIP.chart(this.$refs.map, option);
                // ↓ 点击事件。
                if (this.mapChart) {
                    // ↑ 绑定。
                    this.mapChart.on("click", (params) => {
                        // ↓ 只处理边。
                        if (params.dataType !== "edge") return;
                        // ↓ 路段 ID。
                        const edgeId = params.data.edge_id;
                        // ↓ 存在则切换详情。
                        if (edgeId) {
                            // ↑ 更新选中。
                            this.selectedEdgeId = edgeId;
                            // ↑ 加载预测。
                            this.loadSelected(true);
                        }
                    });
                }
            },
            // ↓ 渲染选中路段的“历史 + 预测”折线图。
            renderSegChart() {
                // ↓ 没有预测或容器则返回。
                if (!this.forecast || !this.$refs.segChart) return;
                // ↓ 历史点。
                const history = this.forecast.history || [];
                // ↓ 预测轨迹。
                const trajectory = (this.forecast.item && this.forecast.item.trajectory) || [];
                // ↓ 横轴标签。
                const labels = history.map((point) => point.label).concat(trajectory.map((point) => point.label));
                // ↓ 历史序列：预测段补 null。
                const histValues = history.map((point) => pct(point.congestion)).concat(trajectory.map(() => null));
                // ↓ 预测序列：历史段补 null。
                const predValues = history.map(() => null).concat(trajectory.map((point) => pct(point.congestion)));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {
                        data: [this.t('to.historySeries'), this.t('to.forecastSeries')],
                        right: 0,
                        top: 0,
                        textStyle: {fontSize: 10}
                    },
                    grid: {left: 38, right: 12, top: 30, bottom: 28},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {fontSize: 9, color: "#94A3B8"},
                        axisLine: {lineStyle: {color: "#E2E8F0"}}
                    },
                    yAxis: {
                        type: "value",
                        min: 0,
                        max: 100,
                        axisLabel: {fontSize: 9, color: "#94A3B8", formatter: "{value}%"},
                        splitLine: {lineStyle: {color: "#F1F5F9"}}
                    },
                    series: [
                        {
                            name: this.t('to.historySeries'),
                            type: "line",
                            data: histValues,
                            smooth: true,
                            showSymbol: false,
                            lineStyle: {width: 2, color: "#64748B"},
                            areaStyle: {color: "rgba(100,116,139,0.08)"},
                        },
                        {
                            name: this.t('to.forecastSeries'),
                            type: "line",
                            data: predValues,
                            smooth: true,
                            showSymbol: true,
                            symbolSize: 5,
                            lineStyle: {width: 2.5, color: window.AIP.accent(), type: "dashed"},
                            itemStyle: {color: window.AIP.accent()},
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                if (this.segChart) this.segChart.dispose();
                // ↑ 创建。
                this.segChart = window.AIP.chart(this.$refs.segChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       二、预测分析
       ------------------------------------------------------------------ */
    const ForecastView = {
        // ↓ 组件名。
        name: "TrafficForecastView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('to.forecastTitle') }}</h1>
            <p class="page-sub">{{ t('to.forecastSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <!-- ↓ 错误 -->
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('to.loadError') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="loadAll">{{ t('common.refresh') }}</button>
          </div>
        </div>
        <!-- ↓ 正常 -->
        <template v-else-if="model">
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.mae') }}</div>
              <div class="stat-value">{{ oneDecimal(model.metrics.mae * 100) }}</div>
              <div class="stat-foot">{{ t('to.maeFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.r2') }}</div>
              <div class="stat-value">{{ model.metrics.r2 }}</div>
              <div class="stat-foot">{{ t('to.r2Foot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.improvement') }}</div>
              <div class="stat-value">{{ model.metrics.improvement_vs_persistence }}%</div>
              <div class="stat-foot">{{ t('to.improvementFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.avgPred') }}</div>
              <div class="stat-value">{{ summary ? pct(summary.average) : '—' }}%</div>
              <div class="stat-foot">{{ t('to.avgPredFoot') }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 走廊预测 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('to.corridorForecast') }}</div>
                <select class="select" style="width:auto;min-width:180px;" v-model="corridorId" @change="renderCorridor">
                  <option v-for="c in corridors" :key="c.id" :value="c.id">{{ locale === 'zh' ? c.name_zh : c.name_en }}</option>
                </select>
              </div>
              <div class="card-body">
                <div ref="corridorChart" class="chart"></div>
                <div class="hint mt-8">{{ t('to.corridorHint') }}</div>
              </div>
            </section>

            <!-- ↓ 单路段轨迹 + 因果 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('to.segmentTrajectory') }}</div>
                <div class="row" style="gap:6px;">
                  <select class="select" style="width:auto;min-width:160px;" v-model="edgeId" @change="loadEdgeForecast">
                    <option v-for="edge in edges" :key="edge.id" :value="edge.id">{{ edgeName(edge, locale) }}</option>
                  </select>
                  <select class="select" style="width:auto;" v-model.number="horizon" @change="loadEdgeForecast">
                    <option :value="1">1h</option>
                    <option :value="3">3h</option>
                    <option :value="6">6h</option>
                  </select>
                </div>
              </div>
              <div class="card-body">
                <div ref="edgeChart" class="chart"></div>
                <div v-if="edgeForecast && edgeForecast.causal" class="mt-8">
                  <div class="label">{{ t('to.causalTitle') }}</div>
                  <div class="stack" style="gap:8px;">
                    <div v-for="f in edgeForecast.causal.factors" :key="f.key">
                      <div class="between">
                        <span class="small">{{ locale === 'zh' ? f.label_zh : f.label_en }}</span>
                        <span class="mono small">{{ f.share }}%</span>
                      </div>
                      <div class="bar"><div class="bar-fill" :style="{ width: f.share + '%', background: factorColor(f.key) }"></div></div>
                    </div>
                  </div>
                  <div class="hint mt-8">{{ t('to.causalHint') }}</div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 模型误差表 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('to.errorTracking') }}</div>
              <span class="badge">{{ t('to.testWindow') }}</span>
            </div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('to.edge') }}</th>
                      <th>{{ t('to.maePoints') }}</th>
                      <th>{{ t('to.rmsePoints') }}</th>
                      <th>{{ t('to.samplesCount') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in worstEdges" :key="row.edge_id">
                      <td>{{ locale === 'zh' ? row.name_zh : row.name_en }}</td>
                      <td class="mono">{{ oneDecimal(row.mae * 100) }}</td>
                      <td class="mono">{{ oneDecimal(row.rmse * 100) }}</td>
                      <td class="mono faint">{{ row.samples }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ K-Means 交通模式聚类 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('to.patternsTitle') }}</div>
              <span class="badge badge-accent">K-Means · k=4</span>
            </div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('to.patternsSub') }}</p>
              <div class="grid grid-4">
                <div v-for="cluster in (patterns ? patterns.clusters : [])" :key="cluster.rank" class="card stat-card" :style="{ borderTop: '3px solid ' + cluster.color, boxShadow: 'none' }">
                  <div class="stat-label">{{ locale === 'zh' ? cluster.name_zh : cluster.name_en }}</div>
                  <div class="stat-value">{{ pct(cluster.avg) }}%</div>
                  <div class="stat-foot">{{ cluster.size }} {{ t('to.patternHours') }} · {{ t('to.patternPeak') }} {{ pct(cluster.peak) }}%</div>
                </div>
              </div>
              <div v-if="patterns && patterns.current" class="hint mt-8">
                {{ t('to.patternCurrent') }}: {{ locale === 'zh' ? patterns.current.name_zh : patterns.current.name_en }}
              </div>
            </div>
          </section>

          <!-- ↓ 模型卡片 -->
          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('to.modelCard') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('to.algorithm') }}</span><span class="mono">{{ model.algorithm }}</span></div>
                <div class="kv"><span class="faint">{{ t('to.alpha') }}</span><span class="mono">{{ model.alpha }}</span></div>
                <div class="kv"><span class="faint">{{ t('to.samples') }}</span><span class="mono">{{ model.samples.train }} / {{ model.samples.test }}</span></div>
                <div class="kv"><span class="faint">{{ t('to.trainSeconds') }}</span><span class="mono">{{ model.training_seconds }}</span></div>
                <div class="kv"><span class="faint">{{ t('to.dataWindow') }}</span><span class="mono">{{ model.data.start }} → {{ model.data.end }}</span></div>
                <div class="kv"><span class="faint">{{ t('to.persistence') }}</span><span class="mono">{{ oneDecimal(model.metrics.persistence_mae * 100) }}</span></div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('to.weights') }}</div></div>
              <div class="card-body" style="max-height:260px;overflow-y:auto;">
                <div class="kv" v-for="row in weightRows" :key="row.name">
                  <span class="faint mono">{{ row.name }}</span>
                  <span class="mono">{{ row.weight }}</span>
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
                AIP: window.AIP,           // ↑ 平台对象。
                loading: false,             // ↑ 加载状态。
                error: "",                  // ↑ 错误信息。
                network: null,              // ↑ 路网。
                model: null,                // ↑ 模型卡片。
                corridors: [],              // ↑ 走廊列表。
                summary: null,              // ↑ 全网预测摘要。
                corridorId: "zhonghe",      // ↑ 默认中河走廊。
                edgeId: "e18",              // ↑ 默认选中事故路段。
                horizon: 3,                 // ↑ 预测步长。
                edgeForecast: null,         // ↑ 单路段预测。
                patterns: null,             // ↑ K-Means 交通模式聚类。
                corridorChart: null,        // ↑ 走廊图实例。
                edgeChart: null,            // ↑ 单路段图实例。
            };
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
            edges() {
                // ↓ 没有路网返回空。
                return this.network ? this.network.edges : [];
            },
            worstEdges() {
                // ↓ 模型不存在返回空。
                if (!this.model) return [];
                // ↑ 取误差最大的前 12 条。
                return (this.model.per_edge || []).slice(0, 12);
            },
            weightRows() {
                // ↓ 模型不存在返回空。
                if (!this.model) return [];
                // ↓ 特征与权重一一对应。
                return (this.model.features || []).map((name, index) => ({
                    name: name,
                    weight: (this.model.weights[index] !== undefined ? this.model.weights[index] : 0).toFixed(4),
                }));
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↑ 加载全部。
            this.loadAll();
        },
        // ↓ 语言切换时重绘两张折线图。
        watch: {
            locale() {
                // ↑ DOM 更新后执行。
                this.$nextTick(() => {
                    // ↑ 走廊。
                    this.renderCorridor();
                    // ↑ 单路段。
                    this.renderEdgeChart();
                });
            },
        },
        // ↓ 卸载。
        beforeUnmount() {
            // ↓ 销毁走廊图。
            if (this.corridorChart) this.corridorChart.dispose();
            // ↓ 销毁路段图。
            if (this.edgeChart) this.edgeChart.dispose();
        },
        // ↓ 方法。
        methods: {
            pct: pct,
            oneDecimal: oneDecimal,
            edgeName: edgeName,
            factorColor: factorColor,
            // ↓ 加载全部数据。
            async loadAll() {
                // ↓ 加载。
                this.loading = true;
                // ↓ 清错。
                this.error = "";
                try {
                    // ↓ 并行请求五个接口，减少等待时间。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/traffic/network"),
                        window.AIP.api.get("/api/domain/traffic/model"),
                        window.AIP.api.get("/api/domain/traffic/corridors"),
                        window.AIP.api.get("/api/domain/traffic/forecast"),
                        window.AIP.api.get("/api/domain/traffic/patterns"),
                    ]);
                    // ↓ 保存。
                    this.network = results[0];
                    // ↑ 模型。
                    this.model = results[1];
                    // ↑ 走廊。
                    this.corridors = results[2].corridors || [];
                    // ↑ 全网摘要。
                    this.summary = results[3].summary || null;
                    // ↑ 聚类模式。
                    this.patterns = results[4];
                    // ↓ 走廊默认选中存在的那一条。
                    if (this.corridors.length && !this.corridors.some((c) => c.id === this.corridorId)) {
                        // ↑ 回退。
                        this.corridorId = this.corridors[0].id;
                    }
                    // ↓ 默认路段存在性检查。
                    if (this.network && this.network.edges.length && !this.network.edges.some((e) => e.id === this.edgeId)) {
                        // ↑ 回退。
                        this.edgeId = this.network.edges[0].id;
                    }
                    // ↓ 渲染。
                    this.$nextTick(() => {
                        // ↑ 走廊。
                        this.renderCorridor();
                    });
                    // ↓ 加载单路段。
                    await this.loadEdgeForecast();
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                    // ↑ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 加载单路段预测。
            async loadEdgeForecast() {
                // ↓ 没有路段。
                if (!this.edgeId) return;
                try {
                    // ↓ GET 无副作用。
                    const data = await window.AIP.api.get("/api/domain/traffic/forecast?edge_id=" + encodeURIComponent(this.edgeId) + "&horizon=" + this.horizon);
                    // ↓ 保存。
                    this.edgeForecast = data;
                    // ↓ 重绘。
                    this.$nextTick(this.renderEdgeChart);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 渲染走廊图：当前值柱状 + 预测值折线。
            renderCorridor() {
                // ↓ 容器或走廊不存在则返回。
                if (!this.$refs.corridorChart || !this.corridors.length) return;
                // ↓ 找到选中的走廊。
                const corridor = this.corridors.find((c) => c.id === this.corridorId) || this.corridors[0];
                // ↓ 路段。
                const edges = corridor.edges || [];
                // ↓ 横轴名称。
                const labels = edges.map((edge) => (this.locale === "zh" ? edge.name_zh : edge.name_en));
                // ↓ 当前值。
                const nowValues = edges.map((edge) => pct(edge.congestion_now));
                // ↓ 预测值。
                const predValues = edges.map((edge) => pct(edge.predicted));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {
                        data: [this.t('to.nowSeries'), this.t('to.nextSeries')],
                        top: 0,
                        right: 0,
                        textStyle: {fontSize: 10}
                    },
                    grid: {left: 38, right: 14, top: 34, bottom: 46},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {
                            fontSize: 9,
                            color: "#64748B",
                            interval: 0,
                            rotate: 16,
                            width: 90,
                            overflow: "truncate"
                        },
                        axisLine: {lineStyle: {color: "#E2E8F0"}},
                    },
                    yAxis: {
                        type: "value",
                        min: 0,
                        max: 100,
                        axisLabel: {fontSize: 9, color: "#94A3B8", formatter: "{value}%"},
                        splitLine: {lineStyle: {color: "#F1F5F9"}}
                    },
                    series: [
                        {
                            name: this.t('to.nowSeries'),
                            type: "bar",
                            data: nowValues,
                            barWidth: "38%",
                            itemStyle: {color: "#CBD5E1", borderRadius: [3, 3, 0, 0]}
                        },
                        {
                            name: this.t('to.nextSeries'),
                            type: "line",
                            data: predValues,
                            smooth: true,
                            symbolSize: 5,
                            lineStyle: {width: 2.5, color: window.AIP.accent()},
                            itemStyle: {color: window.AIP.accent()}
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                if (this.corridorChart) this.corridorChart.dispose();
                // ↑ 创建。
                this.corridorChart = window.AIP.chart(this.$refs.corridorChart, option);
            },
            // ↓ 渲染单路段轨迹。
            renderEdgeChart() {
                // ↓ 没有数据或容器则返回。
                if (!this.edgeForecast || !this.$refs.edgeChart) return;
                // ↓ 历史。
                const history = this.edgeForecast.history || [];
                // ↓ 预测。
                const trajectory = (this.edgeForecast.item && this.edgeForecast.item.trajectory) || [];
                // ↓ 横轴。
                const labels = history.map((point) => point.label).concat(trajectory.map((point) => point.label));
                // ↓ 历史序列。
                const histValues = history.map((point) => pct(point.congestion)).concat(trajectory.map(() => null));
                // ↓ 预测序列。
                const predValues = history.map(() => null).concat(trajectory.map((point) => pct(point.congestion)));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {
                        data: [this.t('to.historySeries'), this.t('to.forecastSeries')],
                        top: 0,
                        right: 0,
                        textStyle: {fontSize: 10}
                    },
                    grid: {left: 40, right: 16, top: 34, bottom: 30},
                    xAxis: {
                        type: "category",
                        data: labels,
                        axisLabel: {
                            fontSize: 8.5,
                            color: "#94A3B8",
                            interval: Math.max(0, Math.floor(labels.length / 8))
                        },
                        axisLine: {lineStyle: {color: "#E2E8F0"}}
                    },
                    yAxis: {
                        type: "value",
                        min: 0,
                        max: 100,
                        axisLabel: {fontSize: 9, color: "#94A3B8", formatter: "{value}%"},
                        splitLine: {lineStyle: {color: "#F1F5F9"}}
                    },
                    series: [
                        {
                            name: this.t('to.historySeries'),
                            type: "line",
                            data: histValues,
                            smooth: true,
                            showSymbol: false,
                            lineStyle: {width: 2, color: "#64748B"},
                            areaStyle: {color: "rgba(100,116,139,0.08)"}
                        },
                        {
                            name: this.t('to.forecastSeries'),
                            type: "line",
                            data: predValues,
                            smooth: true,
                            showSymbol: true,
                            symbolSize: 5,
                            lineStyle: {width: 2.5, color: window.AIP.accent(), type: "dashed"},
                            itemStyle: {color: window.AIP.accent()}
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                if (this.edgeChart) this.edgeChart.dispose();
                // ↑ 创建。
                this.edgeChart = window.AIP.chart(this.$refs.edgeChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、告警与历史
       ------------------------------------------------------------------ */
    const AlertsHistory = {
        // ↓ 组件名。
        name: "TrafficAlertsHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('to.alertsHistoryTitle') }}</h1>
            <p class="page-sub">{{ t('to.alertsHistorySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <template v-else>
          <!-- ↓ 告警 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('to.alertsTitle') }}</div>
              <span class="badge badge-accent">{{ alerts.length }}</span>
            </div>
            <div class="card-body flush">
              <div v-if="alerts.length === 0" class="empty">
                <div class="empty-icon"><Icon name="bell" /></div>
                <div class="empty-title">{{ t('to.noAlerts') }}</div>
                <div class="empty-text">{{ t('to.noAlertsText') }}</div>
              </div>
              <div v-else class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('to.level') }}</th>
                      <th>{{ t('to.alertTitleCol') }}</th>
                      <th>{{ t('to.edge') }}</th>
                      <th>{{ t('to.alertCongestion') }}</th>
                      <th>{{ t('common.createdAt') }}</th>
                      <th class="right">{{ t('common.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in alerts" :key="row.id">
                      <td><span class="badge" :class="levelBadge(row.level)">{{ levelText(row.level, locale) }}</span></td>
                      <td>
                        <div class="strong small">{{ locale === 'zh' ? row.title_zh : row.title_en }}</div>
                        <div class="faint small">{{ locale === 'zh' ? row.body_zh : row.body_en }}</div>
                      </td>
                      <td class="small">{{ locale === 'zh' ? row.edge_name_zh : row.edge_name_en }}</td>
                      <td class="mono">{{ pct(row.congestion) }}%</td>
                      <td class="faint small nowrap">{{ fmtDate(row.created_at) }}</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-danger" @click="removeAlert(row)"><Icon name="trash" :size="13" /></button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 绕行历史 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('to.historyTitle') }}</div>
              <span class="badge">{{ history.length }}</span>
            </div>
            <div class="card-body flush">
              <div v-if="history.length === 0" class="empty">
                <div class="empty-icon"><Icon name="clock" /></div>
                <div class="empty-title">{{ t('to.noHistory') }}</div>
                <div class="empty-text">{{ t('to.noHistoryText') }}</div>
              </div>
              <div v-else class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('to.historyStart') }}</th>
                      <th>{{ t('to.historyGoal') }}</th>
                      <th>{{ t('to.historyAvoid') }}</th>
                      <th>{{ t('to.before') }}</th>
                      <th>{{ t('to.after') }}</th>
                      <th>{{ t('to.saved') }}</th>
                      <th>{{ t('common.createdAt') }}</th>
                      <th class="right">{{ t('common.actions') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in history" :key="row.id">
                      <td class="small">{{ locale === 'zh' ? row.start_name_zh : row.start_name_en }}</td>
                      <td class="small">{{ locale === 'zh' ? row.goal_name_zh : row.goal_name_en }}</td>
                      <td class="small">{{ locale === 'zh' ? row.avoid_name_zh : row.avoid_name_en }}</td>
                      <td class="mono">{{ row.eta_before_min }}</td>
                      <td class="mono">{{ row.eta_after_min }}</td>
                      <td><span class="badge" :class="row.gain_min >= 0 ? 'badge-success' : 'badge-warning'">{{ oneDecimal(row.gain_min) }}</span></td>
                      <td class="faint small nowrap">{{ fmtDate(row.created_at) }}</td>
                      <td>
                        <div class="table-actions">
                          <button class="btn btn-sm btn-ghost" @click="openDetail(row)">{{ t('to.detail') }}</button>
                          <button class="btn btn-sm btn-danger" @click="removeHistory(row)"><Icon name="trash" :size="13" /></button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </template>

        <!-- ↓ 历史详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('to.routeDetail') }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="label">{{ t('to.baselineRoute') }}</div>
                  <div class="row between small">
                    <span class="muted">{{ t('to.minutes') }}</span>
                    <span class="mono">{{ detail.baseline.minutes }} · {{ detail.baseline.km }} km</span>
                  </div>
                  <div class="stack mt-8" style="gap:4px;">
                    <div v-for="seg in detail.baseline.segments" :key="seg.edge_id" class="row between small">
                      <span>{{ locale === 'zh' ? seg.name_zh : seg.name_en }}</span>
                      <span class="mono">{{ pct(seg.congestion) }}%</span>
                    </div>
                  </div>
                </div>
                <div>
                  <div class="label">{{ t('to.detourRoute') }}</div>
                  <div class="row between small">
                    <span class="muted">{{ t('to.minutes') }}</span>
                    <span class="mono">{{ detail.detour.minutes }} · {{ detail.detour.km }} km</span>
                  </div>
                  <div class="stack mt-8" style="gap:4px;">
                    <div v-for="seg in detail.detour.segments" :key="seg.edge_id" class="row between small">
                      <span>{{ locale === 'zh' ? seg.name_zh : seg.name_en }}</span>
                      <span class="mono">{{ pct(seg.congestion) }}%</span>
                    </div>
                  </div>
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
        data() {
            return {
                AIP: window.AIP,      // ↑ 平台对象。
                loading: false,       // ↑ 加载状态。
                alerts: [],           // ↑ 告警列表。
                history: [],          // ↑ 绕行历史。
                detail: null,         // ↑ 详情弹窗数据。
            };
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
            // ↑ 加载。
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            pct: pct,
            oneDecimal: oneDecimal,
            levelBadge: levelBadge,
            levelText: levelText,
            // ↓ 日期格式化：复用平台实现。
            fmtDate() {
                // ↑ 透传参数。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 加载告警与历史。
            async loadAll() {
                // ↓ 加载。
                this.loading = true;
                try {
                    // ↓ 并行请求。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/traffic/alerts"),
                        window.AIP.api.get("/api/domain/traffic/history"),
                    ]);
                    // ↓ 保存。
                    this.alerts = results[0].items || [];
                    // ↑ 历史。
                    this.history = results[1].items || [];
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 删除告警。
            async removeAlert(row) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t('common.delete'), this.t('to.deleteAlertConfirm'), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/traffic/alerts/" + row.id);
                    // ↓ 提示并刷新。
                    window.AIP.toast(this.t('to.alertDeleted'), "success");
                    // ↑ 刷新。
                    this.loadAll();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 打开历史详情。
            async openDetail(row) {
                try {
                    // ↓ 请求。
                    this.detail = await window.AIP.api.get("/api/domain/traffic/history/" + row.id);
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭弹窗。
            closeDetail() {
                // ↑ 清空。
                this.detail = null;
            },
            // ↓ 删除历史。
            async removeHistory(row) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t('common.delete'), this.t('to.deleteHistoryConfirm'), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/traffic/history/" + row.id);
                    // ↓ 提示并刷新。
                    window.AIP.toast(this.t('to.historyDeleted'), "success");
                    // ↑ 刷新。
                    this.loadAll();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、方法说明
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "TrafficMethodView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('to.methodTitle') }}</h1>
            <p class="page-sub">{{ t('to.methodSub') }}</p>
          </div>
        </div>

        <!-- ↓ 加载 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <template v-else-if="model">
          <!-- ↓ 指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.mae') }}</div>
              <div class="stat-value">{{ oneDecimal(model.metrics.mae * 100) }}</div>
              <div class="stat-foot">{{ t('to.maeFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.r2') }}</div>
              <div class="stat-value">{{ model.metrics.r2 }}</div>
              <div class="stat-foot">{{ t('to.r2Foot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.improvement') }}</div>
              <div class="stat-value">{{ model.metrics.improvement_vs_persistence }}%</div>
              <div class="stat-foot">{{ t('to.improvementFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('to.samples') }}</div>
              <div class="stat-value" style="font-size:20px;">{{ model.samples.train + model.samples.test }}</div>
              <div class="stat-foot">{{ model.samples.edges }} {{ t('to.edges') }} · {{ model.samples.hours }} h</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 预测方法 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('to.howForecast') }}</div><span class="badge badge-accent">Ridge + AR(3)</span></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                  <li>{{ t('to.forecastStep1') }}</li>
                  <li>{{ t('to.forecastStep2') }}</li>
                  <li>{{ t('to.forecastStep3') }}</li>
                  <li>{{ t('to.forecastStep4') }}</li>
                </ol>
                <div class="divider"></div>
                <div class="mono small" style="background:var(--surface-2);padding:10px 12px;border-radius:8px;">
                  y(t+1) = b + Σ wᵢ · zᵢ(t)<br/>
                  z = [sin(h), cos(h), sin(d), cos(d), weekend, c(t), c(t-1), c(t-2), rain, incident, base, amp]
                </div>
                <div class="hint mt-8">{{ t('to.forecastNote') }}</div>
              </div>
            </section>

            <!-- ↓ 因果 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('to.causalHow') }}</div><span class="badge">SCM</span></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                  <li>{{ t('to.causalStep1') }}</li>
                  <li>{{ t('to.causalStep2') }}</li>
                  <li>{{ t('to.causalStep3') }}</li>
                </ol>
                <div class="divider"></div>
                <div v-if="causal" class="stack" style="gap:8px;">
                  <div class="between">
                    <span class="small">{{ t('to.causalExample') }}</span>
                    <span class="mono small">{{ pct(causal.observed) }}%</span>
                  </div>
                  <div v-for="f in causal.factors" :key="f.key">
                    <div class="between">
                      <span class="small">{{ locale === 'zh' ? f.label_zh : f.label_en }}</span>
                      <span class="mono small">{{ f.share }}%</span>
                    </div>
                    <div class="bar"><div class="bar-fill" :style="{ width: f.share + '%', background: factorColor(f.key) }"></div></div>
                  </div>
                  <div class="hint">{{ t('to.causalHint') }}</div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ A* -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('to.astarHow') }}</div><span class="badge badge-accent">A*</span></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div>
                  <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8;">
                    <li>{{ t('to.astarStep1') }}</li>
                    <li>{{ t('to.astarStep2') }}</li>
                    <li>{{ t('to.astarStep3') }}</li>
                    <li>{{ t('to.astarStep4') }}</li>
                  </ol>
                </div>
                <div class="mono small" style="background:var(--surface-2);padding:12px;border-radius:8px;">
                  t(e) = t₀(e) × (1 + 3.2 × c(e)²)<br/>
                  h(n) = distance(n, goal) / 80 km/h<br/>
                  f(n) = g(n) + h(n)
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 局限 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('to.limits') }}</div><span class="badge badge-warning">{{ t('to.limitsBadge') }}</span></div>
            <div class="card-body">
              <p class="muted small" style="margin:0;">{{ t('to.limitsText') }}</p>
            </div>
          </section>

          <!-- ↓ 知识库 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('to.corpusTitle') }}</div><span class="badge">{{ corpus.length }}</span></div>
            <div class="card-body">
              <div class="stack">
                <div v-for="doc in corpus" :key="doc.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="between">
                      <div class="strong small">{{ locale === 'zh' ? doc.title_zh : doc.title_en }}</div>
                      <div class="row" style="gap:4px;">
                        <span v-for="tag in doc.tags" :key="tag" class="badge" style="font-size:10px;">{{ tag }}</span>
                      </div>
                    </div>
                    <p class="small muted" style="margin:8px 0 0;">{{ locale === 'zh' ? doc.text_zh : doc.text_en }}</p>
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
            return {
                AIP: window.AIP,     // ↑ 平台对象。
                loading: false,      // ↑ 加载状态。
                model: null,         // ↑ 模型卡片。
                causal: null,        // ↑ 因果示例。
                corpus: [],          // ↑ 知识库文档。
            };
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
            // ↑ 加载。
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            pct: pct,
            oneDecimal: oneDecimal,
            factorColor: factorColor,
            // ↓ 加载模型、语料与一个因果示例。
            async loadAll() {
                // ↓ 加载。
                this.loading = true;
                try {
                    // ↓ 并行请求。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/traffic/model"),
                        window.AIP.api.get("/api/domain/traffic/corpus"),
                        window.AIP.api.get("/api/domain/traffic/forecast?edge_id=e18&horizon=1"),
                    ]);
                    // ↓ 保存。
                    this.model = results[0];
                    // ↑ 语料。
                    this.corpus = results[1].items || [];
                    // ↑ 因果示例。
                    this.causal = results[2].causal || null;
                } catch (err) {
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
       五、注册页面与文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入预测页，与 meta.DEFAULT_VIEW 保持一致。
        home: "forecast",
        // ↓ 侧边栏视图。
        views: [
            {
                key: "forecast",
                icon: "chart",
                label: {en: "Forecast", zh: "拥堵预测"},
                roles: ["user", "admin"],
                component: ForecastView
            },
            {
                key: "live",
                icon: "activity",
                label: {en: "Live map", zh: "实时路网"},
                roles: ["user", "admin"],
                component: LiveMap
            },
            {
                key: "alerts",
                icon: "bell",
                label: {en: "Alerts & history", zh: "告警与历史"},
                roles: ["user", "admin"],
                component: AlertsHistory
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method", zh: "方法说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 双语文案。
        i18n: {
            en: {
                "to.liveTitle": "Live road network",
                "to.liveSub": "Click any segment to inspect it, simulate an incident, or recompute a detour with A*.",
                "to.rainOn": "Rain simulation on",
                "to.rainOff": "Dry conditions",
                "to.incidentActive": "Incident active",
                "to.incidentNone": "No incident",
                "to.avgCongestion": "Network average",
                "to.avgFoot": "live congestion index",
                "to.severeSegments": "Severe segments",
                "to.heavyCount": "Heavy",
                "to.incidentNow": "Active incident",
                "to.none": "None",
                "to.modelMae": "Model MAE",
                "to.modelMaeFoot": "congestion points on hold-out",
                "to.mapTitle": "Hangzhou-style network",
                "to.mapHint": "Line colour is live congestion, thickness is severity. Zoom and drag to explore; click a segment for details.",
                "to.selectedSegment": "Selected segment",
                "to.chooseSegment": "Segment",
                "to.now": "Now",
                "to.nextHour": "Next hour",
                "to.level": "Level",
                "to.travelTime": "Travel time",
                "to.minUnit": "min",
                "to.runForecast": "Run 1h forecast",
                "to.forecastLoaded": "Forecast loaded.",
                "to.forecastSaved": "Forecast saved and checked for alerts.",
                "to.causalShort": "Why it is congested",
                "to.incidentSim": "Incident simulation",
                "to.active": "Active",
                "to.clear": "Clear",
                "to.scenario": "Preset scenario",
                "to.customScenario": "Custom",
                "to.edge": "Segment",
                "to.type": "Type",
                "to.accident": "Accident",
                "to.construction": "Roadworks",
                "to.event": "Event",
                "to.severity": "Severity",
                "to.rainToggle": "Add network-wide rain",
                "to.apply": "Apply simulation",
                "to.incidentHint": "The incident adds its severity to live congestion and creates an alert; clearing restores the baseline.",
                "to.incidentApplied": "Incident simulated.",
                "to.incidentCleared": "Simulation cleared.",
                "to.scenarioLoaded": "Scenario loaded into the form.",
                "to.reroute": "Detour recommendation",
                "to.start": "Start",
                "to.goal": "Destination",
                "to.avoid": "Avoid segment",
                "to.autoAvoid": "Auto: slowest on the current plan",
                "to.computeDetour": "Compute A* detour",
                "to.baseline": "Baseline plan",
                "to.detour": "Detour",
                "to.avoided": "Avoided",
                "to.routeSegments": "Detour segments",
                "to.minSaved": "Saves {n} min",
                "to.minSlower": "Slower by {n} min",
                "to.sameNode": "Start and destination must differ.",
                "to.noDetour": "No feasible detour for this segment.",
                "to.rerouteDone": "Detour computed and saved to history.",
                "to.loadError": "Could not load data",
                "to.forecastTitle": "Congestion forecast",
                "to.forecastSub": "One-hour forecasts per segment, corridor comparisons, causal attribution and model error tracking.",
                "to.mae": "Test MAE",
                "to.maeFoot": "congestion points (0-100)",
                "to.r2": "Test R²",
                "to.r2Foot": "variance explained on hold-out",
                "to.improvement": "Vs persistence",
                "to.improvementFoot": "lower error than repeating last hour",
                "to.avgPred": "Forecast average",
                "to.avgPredFoot": "next hour, all segments",
                "to.corridorForecast": "Corridor forecast",
                "to.corridorHint": "Grey bars are current congestion; the accent line is the one-hour forecast. Use the selector to switch corridors.",
                "to.segmentTrajectory": "Segment trajectory",
                "to.causalTitle": "Causal attribution",
                "to.causalHint": "Shares are normalised absolute effects from do-operators in a linear SCM.",
                "to.errorTracking": "Model error by segment",
                "to.testWindow": "Last 24h hold-out",
                "to.maePoints": "MAE (points)",
                "to.rmsePoints": "RMSE (points)",
                "to.samplesCount": "Samples",
                "to.patternsTitle": "Traffic pattern clusters",
                "to.patternsSub": "K-Means groups the 168 hours into four load tiers from the network mean congestion; each tier also reports its average peak segment.",
                "to.patternHours": "hours",
                "to.patternPeak": "avg peak",
                "to.patternCurrent": "Current hour belongs to",
                "to.modelCard": "Model card",
                "to.algorithm": "Algorithm",
                "to.alpha": "Ridge alpha",
                "to.samples": "Train / test samples",
                "to.trainSeconds": "Training seconds",
                "to.dataWindow": "Data window",
                "to.persistence": "Persistence MAE",
                "to.weights": "Learned weights",
                "to.historySeries": "History",
                "to.forecastSeries": "Forecast",
                "to.nowSeries": "Now",
                "to.nextSeries": "+1 hour",
                "to.alertsHistoryTitle": "Alerts & routing history",
                "to.alertsHistorySub": "Incident and forecast alerts, plus every detour the account has computed.",
                "to.alertsTitle": "Alerts",
                "to.alertTitleCol": "Alert",
                "to.alertCongestion": "Congestion",
                "to.noAlerts": "No alerts",
                "to.noAlertsText": "Simulate an incident or run a forecast above 75% to create one.",
                "to.noHistory": "No routing history",
                "to.noHistoryText": "Compute a detour from the live map to see it here.",
                "to.historyTitle": "Reroute history",
                "to.historyStart": "Start",
                "to.historyGoal": "Destination",
                "to.historyAvoid": "Avoided",
                "to.before": "Before",
                "to.after": "After",
                "to.saved": "Gain",
                "to.detail": "Detail",
                "to.deleteAlertConfirm": "Delete this alert?",
                "to.deleteHistoryConfirm": "Delete this routing record?",
                "to.alertDeleted": "Alert deleted.",
                "to.historyDeleted": "History record deleted.",
                "to.routeDetail": "Route detail",
                "to.baselineRoute": "Baseline plan",
                "to.detourRoute": "Detour",
                "to.minutes": "Minutes / distance",
                "to.methodTitle": "Method & about",
                "to.methodSub": "How the forecaster, the causal model and the A* rerouter work, with their measured limits.",
                "to.edges": "segments",
                "to.howForecast": "Forecasting method",
                "to.forecastStep1": "Build a 168-hour history from the seeded Hangzhou-style network, including rain and incidents.",
                "to.forecastStep2": "Expand every (segment, hour) into 12 features: hour and weekday cycles, AR(3) lags, rain, incident, base load and amplitude.",
                "to.forecastStep3": "Fit a global Ridge regression in closed form; the last 24 hours of each segment are held out.",
                "to.forecastStep4": "At run time feed the live value plus two historical lags, then recurse the prediction for horizons up to 6 hours.",
                "to.forecastNote": "Features are standardised with training means and standard deviations; weights are stored in models/traffic_ridge.json.",
                "to.causalHow": "Causal attribution",
                "to.causalStep1": "A linear structural causal model links rain, incidents, rush-hour demand, road capacity and congestion.",
                "to.causalStep2": "Each factor is set to zero with a do-operator; the absolute drop in congestion is its effect.",
                "to.causalStep3": "Effects are normalised into shares, and counterfactuals estimate congestion if rain stopped or the incident cleared.",
                "to.causalExample": "Example: Zhonghe Elevated, this hour",
                "to.astarHow": "A* rerouting",
                "to.astarStep1": "The baseline plan minimises free-flow time, representing the route a driver chose before congestion.",
                "to.astarStep2": "The detour minimises current travel time with the slowed segment removed from the graph.",
                "to.astarStep3": "The heuristic is straight-line distance at 80 km/h, which never overestimates and keeps A* optimal.",
                "to.astarStep4": "The interface compares both routes under today's congestion and reports minutes saved or lost.",
                "to.limits": "Known limitations",
                "to.limitsBadge": "Read this",
                "to.limitsText": "Data is synthetic and the map is schematic, so absolute times are illustrative. The forecaster is linear and cannot represent shockwaves or gridlock cascades. Causal coefficients are hand-set for teaching. Rerouting assumes every driver follows the advice and ignores traffic assignment and fairness, which real deployments must model.",
                "to.corpusTitle": "Operations knowledge base",
            },
            zh: {
                "to.liveTitle": "实时路网",
                "to.liveSub": "点击任意路段查看详情、模拟事件，或用 A* 重新计算绕行路线。",
                "to.rainOn": "降雨模拟开启",
                "to.rainOff": "当前无雨",
                "to.incidentActive": "事件进行中",
                "to.incidentNone": "无事件",
                "to.avgCongestion": "全网平均",
                "to.avgFoot": "实时拥堵指数",
                "to.severeSegments": "严重拥堵路段",
                "to.heavyCount": "拥堵",
                "to.incidentNow": "当前事件",
                "to.none": "无",
                "to.modelMae": "模型 MAE",
                "to.modelMaeFoot": "留出集上的拥堵指数点",
                "to.mapTitle": "杭州风格路网",
                "to.mapHint": "线条颜色表示实时拥堵，粗细表示严重程度；可缩放拖动，点击路段查看详情。",
                "to.selectedSegment": "选中路段",
                "to.chooseSegment": "路段",
                "to.now": "当前",
                "to.nextHour": "未来一小时",
                "to.level": "等级",
                "to.travelTime": "通行时间",
                "to.minUnit": "分钟",
                "to.runForecast": "运行 1 小时预测",
                "to.forecastLoaded": "预测已加载。",
                "to.forecastSaved": "预测已保存，并已检查是否触发告警。",
                "to.causalShort": "拥堵成因",
                "to.incidentSim": "事件模拟",
                "to.active": "进行中",
                "to.clear": "清除",
                "to.scenario": "预设场景",
                "to.customScenario": "自定义",
                "to.edge": "路段",
                "to.type": "类型",
                "to.accident": "交通事故",
                "to.construction": "道路施工",
                "to.event": "大型活动",
                "to.severity": "严重度",
                "to.rainToggle": "叠加全网降雨",
                "to.apply": "应用模拟",
                "to.incidentHint": "事件会把严重度叠加到实时拥堵并生成告警；清除后恢复基线。",
                "to.incidentApplied": "事件模拟已应用。",
                "to.incidentCleared": "模拟已清除。",
                "to.scenarioLoaded": "预设已填入表单。",
                "to.reroute": "绕行建议",
                "to.start": "起点",
                "to.goal": "终点",
                "to.avoid": "避开路段",
                "to.autoAvoid": "自动：当前方案中最堵的一条",
                "to.computeDetour": "计算 A* 绕行",
                "to.baseline": "原方案",
                "to.detour": "绕行方案",
                "to.avoided": "已避开",
                "to.routeSegments": "绕行路段",
                "to.minSaved": "节省 {n} 分钟",
                "to.minSlower": "慢 {n} 分钟",
                "to.sameNode": "起点与终点不能相同。",
                "to.noDetour": "该路段没有可行绕行方案。",
                "to.rerouteDone": "绕行已计算并写入历史。",
                "to.loadError": "数据加载失败",
                "to.forecastTitle": "拥堵预测",
                "to.forecastSub": "逐路段未来一小时预测、走廊对比、因果归因与模型误差跟踪。",
                "to.mae": "测试 MAE",
                "to.maeFoot": "拥堵指数点（0-100）",
                "to.r2": "测试 R²",
                "to.r2Foot": "留出集上方差解释比例",
                "to.improvement": "相对持久化基线",
                "to.improvementFoot": "比“重复上一小时”更低的误差",
                "to.avgPred": "预测均值",
                "to.avgPredFoot": "未来一小时，全网",
                "to.corridorForecast": "走廊预测",
                "to.corridorHint": "灰色柱为当前拥堵，强调线为未来一小时预测；可用选择器切换走廊。",
                "to.segmentTrajectory": "路段轨迹",
                "to.causalTitle": "因果归因",
                "to.causalHint": "份额来自线性结构因果模型 do 算子产生的绝对效应归一化。",
                "to.errorTracking": "逐路段模型误差",
                "to.testWindow": "最后 24 小时留出",
                "to.maePoints": "MAE（点）",
                "to.rmsePoints": "RMSE（点）",
                "to.samplesCount": "样本数",
                "to.patternsTitle": "交通模式聚类",
                "to.patternsSub": "K-Means 按全网平均拥堵把 168 个小时分成四个负荷档位，并给出每档的平均峰值路段。",
                "to.patternHours": "个小时",
                "to.patternPeak": "平均峰值",
                "to.patternCurrent": "当前小时属于",
                "to.modelCard": "模型卡片",
                "to.algorithm": "算法",
                "to.alpha": "岭回归 alpha",
                "to.samples": "训练 / 测试样本",
                "to.trainSeconds": "训练耗时（秒）",
                "to.dataWindow": "数据窗口",
                "to.persistence": "持久化基线 MAE",
                "to.weights": "学习到的权重",
                "to.historySeries": "历史",
                "to.forecastSeries": "预测",
                "to.nowSeries": "当前",
                "to.nextSeries": "未来一小时",
                "to.alertsHistoryTitle": "告警与绕行历史",
                "to.alertsHistorySub": "事件与预测告警，以及本账号计算过的全部绕行记录。",
                "to.alertsTitle": "告警",
                "to.alertTitleCol": "告警内容",
                "to.alertCongestion": "拥堵指数",
                "to.noAlerts": "暂无告警",
                "to.noAlertsText": "模拟一次事件，或对未来预测超过 75% 的路段运行预测，即可生成告警。",
                "to.noHistory": "暂无绕行历史",
                "to.noHistoryText": "去实时路网计算一次绕行，这里就会出现记录。",
                "to.historyTitle": "绕行历史",
                "to.historyStart": "起点",
                "to.historyGoal": "终点",
                "to.historyAvoid": "避开",
                "to.before": "原方案",
                "to.after": "绕行",
                "to.saved": "收益",
                "to.detail": "详情",
                "to.deleteAlertConfirm": "确定删除这条告警？",
                "to.deleteHistoryConfirm": "确定删除这条绕行记录？",
                "to.alertDeleted": "告警已删除。",
                "to.historyDeleted": "历史记录已删除。",
                "to.routeDetail": "路线详情",
                "to.baselineRoute": "原方案",
                "to.detourRoute": "绕行方案",
                "to.minutes": "时间 / 距离",
                "to.methodTitle": "方法说明",
                "to.methodSub": "预测器、因果模型与 A* 绕行的原理，以及它们经过测量的局限。",
                "to.edges": "条路段",
                "to.howForecast": "预测方法",
                "to.forecastStep1": "从预置的杭州风格路网生成 168 小时历史，包含降雨与事件。",
                "to.forecastStep2": "把每个“路段 × 小时”展开为 12 维特征：小时与星期周期、AR(3) 滞后、降雨、事件、基础负荷与振幅。",
                "to.forecastStep3": "用闭式解拟合全局岭回归；每条路段最后 24 小时作为留出测试集。",
                "to.forecastStep4": "运行时输入实时值与两个历史滞后，再递推得到最长 6 小时的预测。",
                "to.forecastNote": "特征使用训练集的均值与标准差标准化；权重保存在 models/traffic_ridge.json。",
                "to.causalHow": "因果归因",
                "to.causalStep1": "用线性结构因果模型连接降雨、事件、高峰需求、道路容量与拥堵。",
                "to.causalStep2": "对每个因素执行 do(因素=0)，拥堵的绝对下降量就是该因素的效应。",
                "to.causalStep3": "把效应归一化成份额，并用反事实估计“雨停”或“事件清除”后的拥堵。",
                "to.causalExample": "示例：中河高架，当前小时",
                "to.astarHow": "A* 绕行",
                "to.astarStep1": "原方案最小化自由流时间，代表驾驶员在拥堵前选择的路线。",
                "to.astarStep2": "绕行方案在当前路况下最小化通行时间，并把变慢路段从图中移除。",
                "to.astarStep3": "启发函数是 80 km/h 下的直线距离，永远不会高估，因此 A* 仍保证最优。",
                "to.astarStep4": "界面在今天的拥堵下同时评估两条路线，报告节省或损失多少分钟。",
                "to.limits": "已知局限",
                "to.limitsBadge": "请阅读",
                "to.limitsText": "数据是合成的、地图是示意的，绝对通行时间只用于说明。预测器是线性的，无法表达冲击波或连锁死锁。因果系数为教学手工设定。绕行假设每位驾驶员都会听从建议，未考虑交通分配与公平性，而真实部署必须建模这些因素。",
                "to.corpusTitle": "交通运行知识库",
            },
        },
    };
})();
