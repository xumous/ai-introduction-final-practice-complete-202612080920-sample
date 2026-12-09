/* ==========================================================================
   pages.js —— 农产品价格波动预测（AgriPrice）的业务页面

   四个视图：
   1. Forecast  ：产品选择、历史 + 7 天预测（含置信带）、模型指标对比、
                  采摘建议、气象上下文；
   2. Explorer  ：多产品归一化对比、月度季节曲线、概要统计；
   3. Import    ：CSV 上传 / 粘贴导入、校验结果、导入历史（详情与删除）；
   4. Method    ：模型结构、公式、训练指标、特征列表与知识库。

   平台能力通过 window.AIP 访问（shell.js 在运行时创建），本文件只注册视图，
   不在加载阶段解构 AIP，避免脚本加载顺序问题。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：把拼写错误、未声明变量尽早暴露为异常。

    /* ------------------------------------------------------------------
       一、通用工具函数
       ------------------------------------------------------------------ */

    // ↓ 数字格式化：把后端返回的字符串数字统一显示为固定小数位。
    function num(value, digits) {
        // ↓ null / undefined / 空串统一显示为破折号，避免出现 NaN。
        if (value === null || value === undefined || value === "") return "—";
        // ↓ 转成数字。
        const number = Number(value);
        // ↓ 非有限数（NaN、Infinity）也显示破折号。
        if (!isFinite(number)) return "—";
        // ↓ 按指定小数位格式化；默认 2 位。
        return number.toFixed(digits === undefined ? 2 : digits);
    }

    // ↓ 百分比格式化：后端已乘 100，这里只补百分号。
    function pct(value, digits) {
        // ↓ 空值兜底。
        if (value === null || value === undefined) return "—";
        // ↓ 拼接百分号。
        return num(value, digits === undefined ? 2 : digits) + "%";
    }

    // ↓ 从 {en, zh} 结构中取当前语言文案，缺失时回退英文。
    function labelOf(obj, locale) {
        // ↓ 防御空对象。
        if (!obj) return "";
        // ↓ 优先当前语言。
        return obj[locale] || obj.en || obj.zh || "";
    }

    // ↓ 安全销毁 ECharts 实例：组件卸载或重新渲染时避免内存泄漏。
    function disposeChart(chart) {
        // ↓ 只处理真实存在且带 dispose 方法的对象。
        if (chart && typeof chart.dispose === "function") {
            // ↓ 释放画布与事件监听。
            chart.dispose();
        }
        // ↓ 返回 null，方便调用方直接赋值。
        return null;
    }

    // ↓ 把十六进制主题色转换为带透明度的 rgba，用于置信带填充。
    function rgba(hex, alpha) {
        // ↓ 去掉 # 并展开三位简写（#abc -> aabbcc）。
        let value = String(hex || "#A16207").replace("#", "");
        // ↓ 三位简写展开。
        if (value.length === 3) {
            value = value[0] + value[0] + value[1] + value[1] + value[2] + value[2];
        }
        // ↓ 解析三通道；解析失败时退回主题棕色。
        const r = parseInt(value.slice(0, 2), 16) || 161;
        // ↓ 绿色通道。
        const g = parseInt(value.slice(2, 4), 16) || 98;
        // ↓ 蓝色通道。
        const b = parseInt(value.slice(4, 6), 16) || 7;
        // ↓ 返回 rgba 字符串。
        return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }

    // ↓ 图表配色板：用于多产品对比时区分线条。
    const PALETTE = ["#A16207", "#0F766E", "#4F46E5", "#BE123C", "#0369A1", "#7C3AED"];

    // ↓ 采摘建议动作到徽标样式的映射：颜色语义与平台一致。
    function actionBadge(action) {
        // ↓ 等待采收 = 正向建议。
        if (action === "wait") return "badge-success";
        // ↓ 立即出售 = 风险提示。
        if (action === "sell_now") return "badge-danger";
        // ↓ 错季仓储 = 主题色。
        if (action === "store") return "badge-accent";
        // ↓ 其余为观察。
        return "badge-warning";
    }

    // ↓ 生成分类标签文案；类别来自 products 接口。
    function categoryLabel(category, locale) {
        // ↓ 词典。
        const map = {
            fruit: {en: "Fruit", zh: "水果"},
            vegetable: {en: "Vegetable", zh: "蔬菜"},
            tea: {en: "Tea", zh: "茶叶"},
            nut: {en: "Nut", zh: "坚果"},
            other: {en: "Other", zh: "其他"},
        };
        // ↓ 取对应语言，未知类别原样返回。
        return labelOf(map[category] || {en: category, zh: category}, locale);
    }

    /* ------------------------------------------------------------------
       二、预测视图
       ------------------------------------------------------------------ */
    const ForecastView = {
        // ↓ 组件名：便于 Vue Devtools 调试。
        name: "AgriForecast",
        // ↓ 模板：使用平台既有 CSS 类，保证视觉一致。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、说明、产品选择与刷新 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ap.forecastTitle') }}</h1>
            <p class="page-sub">{{ t('ap.forecastSub') }}</p>
          </div>
          <div class="page-actions">
            <select class="select" style="min-width:220px;" v-model="selected" @change="loadForecast" :disabled="loading || products.length === 0">
              <option v-for="p in products" :key="p.code" :value="p.code">{{ p[locale === 'zh' ? 'name_zh' : 'name_en'] }} · {{ p.unit }}</option>
            </select>
            <button class="btn btn-ghost" @click="loadForecast" :disabled="loading || !selected">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <section v-if="loading" class="card">
          <div class="card-body">
            <div class="table-empty">{{ t('ap.loadingForecast') }}</div>
          </div>
        </section>

        <!-- ↓ 错误状态：展示后端 message 与重试按钮 -->
        <section v-else-if="error" class="card">
          <div class="empty" style="padding:42px 24px;">
            <div class="empty-icon"><Icon name="alert" :size="24" /></div>
            <div class="empty-title">{{ t('ap.errorTitle') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" style="margin-top:12px;" @click="loadForecast">
              <Icon name="refresh" :size="15" /> {{ t('ap.retry') }}
            </button>
          </div>
        </section>

        <!-- ↓ 空状态：没有可见产品时引导去导入 -->
        <section v-else-if="products.length === 0" class="card">
          <div class="empty" style="padding:52px 24px;">
            <div class="empty-icon"><Icon name="chart" :size="26" /></div>
            <div class="empty-title">{{ t('ap.emptyProductsTitle') }}</div>
            <div class="empty-text">{{ t('ap.emptyProductsText') }}</div>
            <button class="btn btn-primary" style="margin-top:12px;" @click="goImport">
              <Icon name="upload" :size="15" /> {{ t('ap.goImport') }}
            </button>
          </div>
        </section>

        <!-- ↓ 正常内容 -->
        <template v-else-if="data">
          <div class="split">
            <!-- ↓ 左栏：主图 + 模型对比 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">
                    {{ data.product[locale === 'zh' ? 'name_zh' : 'name_en'] }}
                    <span class="faint small" style="font-weight:400;"> · {{ data.product.unit }}</span>
                  </div>
                  <div class="row" style="gap:6px;">
                    <button v-for="option in rangeOptions" :key="option" class="btn btn-sm"
                            :class="historyDays === option ? 'btn-primary' : 'btn-ghost'"
                            @click="setRange(option)" :disabled="loading">
                      {{ option }}{{ t('ap.daysShort') }}
                    </button>
                  </div>
                </div>
                <div class="card-body">
                  <!-- ↓ 图表容器：ECharts 由 renderCharts 初始化 -->
                  <div ref="priceChart" class="chart lg"></div>
                  <div class="hint mt-8">{{ t('ap.bandNote') }}</div>
                  <div class="row mt-8" style="gap:6px; flex-wrap:wrap;">
                    <span class="badge" :class="data.model.source === 'trained' ? 'badge-success' : 'badge-warning'">
                      {{ data.model.source === 'trained' ? t('ap.trainedModel') : t('ap.onlineModel') }}
                    </span>
                    <span class="badge">{{ t('ap.horizon') }}: {{ data.horizon }} {{ t('ap.days') }}</span>
                    <span class="badge">{{ t('ap.features') }}: {{ data.model.features }}</span>
                    <span class="badge">{{ t('ap.samples') }}: {{ data.model.samples }}</span>
                    <span class="badge" :class="data.model.has_mlp ? 'badge-accent' : ''">
                      MLP: {{ data.model.has_mlp ? t('ap.available') : t('ap.unavailable') }}
                    </span>
                  </div>
                </div>
              </section>

              <!-- ↓ 模型对比：图 + 表 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ap.modelComparison') }}</div>
                  <span class="badge">{{ data.model.in_sample ? t('ap.inSample') : t('ap.holdout') }}</span>
                </div>
                <div class="card-body">
                  <div ref="compareChart" class="chart sm"></div>
                  <div class="table-wrap mt-8">
                    <table class="table">
                      <thead>
                        <tr>
                          <th>{{ t('ap.model') }}</th>
                          <th>MAE</th>
                          <th>RMSE</th>
                          <th>R²</th>
                          <th>MAPE</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in data.comparison" :key="row.key">
                          <td>
                            <span class="badge" :class="row.available ? 'badge-accent' : ''">{{ labelOf(row.label, locale) }}</span>
                          </td>
                          <td class="mono">{{ row.available ? num(row.mae, 3) : '—' }}</td>
                          <td class="mono">{{ row.available ? num(row.rmse, 3) : '—' }}</td>
                          <td class="mono">{{ row.available ? num(row.r2, 3) : '—' }}</td>
                          <td class="mono">{{ row.available ? pct(row.mape, 2) : '—' }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p class="hint mt-8" style="margin-bottom:0;">{{ data.model.in_sample ? t('ap.onlineNote') : t('ap.holdoutNote') }}</p>
                </div>
              </section>
            </div>

            <!-- ↓ 右栏：指标、采摘建议、气象、模型信息 -->
            <div class="stack">
              <div class="grid grid-2">
                <div class="card stat-card">
                  <div class="stat-label">{{ t('ap.ensembleMae') }}</div>
                  <div class="stat-value">{{ num((data.metrics.ensemble || {}).mae, 3) }}</div>
                  <div class="stat-foot">{{ data.product.unit }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('ap.ensembleR2') }}</div>
                  <div class="stat-value">{{ num((data.metrics.ensemble || {}).r2, 3) }}</div>
                  <div class="stat-foot">{{ t('ap.higherBetter') }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('ap.ensembleMape') }}</div>
                  <div class="stat-value">{{ pct((data.metrics.ensemble || {}).mape, 2) }}</div>
                  <div class="stat-foot">{{ t('ap.lowerBetter') }}</div>
                </div>
                <div class="card stat-card">
                  <div class="stat-label">{{ t('ap.blendWeight') }}</div>
                  <div class="stat-value">{{ num(data.model.blend_weight, 2) }}</div>
                  <div class="stat-foot">{{ t('ap.blendFoot') }}</div>
                </div>
              </div>

              <!-- ↓ 采摘建议卡 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ap.harvestAdvice') }}</div>
                  <span class="badge" :class="actionClass(data.harvest.action)">{{ t('ap.' + data.harvest.action) }}</span>
                </div>
                <div class="card-body">
                  <div class="strong" style="font-size:15.5px;">{{ data.harvest[locale === 'zh' ? 'title_zh' : 'title_en'] }}</div>
                  <p class="muted small mt-8" style="margin-bottom:0;">{{ data.harvest[locale === 'zh' ? 'detail_zh' : 'detail_en'] }}</p>
                  <div class="divider"></div>
                  <div class="kv"><span class="faint">{{ t('ap.peakDate') }}</span><span class="mono">{{ data.harvest.best_date }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.peakGain') }}</span><span class="mono">{{ pct(data.harvest.peak_gain_pct, 1) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.avgGain') }}</span><span class="mono">{{ pct(data.harvest.avg_gain_pct, 1) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.shelfLife') }}</span><span class="mono">{{ data.harvest.shelf_life_days }} {{ t('ap.days') }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.inSeason') }}</span><span class="mono">{{ data.harvest.in_season ? t('ap.yes') : t('ap.no') }}</span></div>
                  <div class="between mt-8">
                    <span class="faint small">{{ t('ap.confidence') }}</span>
                    <span class="mono small">{{ Math.round(data.harvest.confidence * 100) }}%</span>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: Math.round(data.harvest.confidence * 100) + '%', background: 'var(--accent)' }"></div></div>
                </div>
              </section>

              <!-- ↓ 气象上下文 -->
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('ap.weatherContext') }}</div>
                  <div class="row" style="gap:6px;">
                    <span class="badge">{{ t('ap.avgTemp') }} {{ num(data.weather_outlook.avg_temperature, 1) }}°C</span>
                    <span class="badge">{{ t('ap.totalRain') }} {{ num(data.weather_outlook.total_rainfall, 1) }}mm</span>
                  </div>
                </div>
                <div class="card-body">
                  <div ref="weatherChart" class="chart sm"></div>
                  <div class="hint mt-8">{{ t('ap.weatherNote') }}</div>
                </div>
              </section>

              <!-- ↓ 模型信息 -->
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('ap.modelInfo') }}</div></div>
                <div class="card-body">
                  <div class="kv"><span class="faint">{{ t('ap.modelSource') }}</span><span class="mono">{{ data.model.source === 'trained' ? t('ap.trainedModel') : t('ap.onlineModel') }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.alpha') }}</span><span class="mono">{{ data.model.alpha }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.blendWeight') }}</span><span class="mono">{{ data.model.blend_weight }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.hidden') }}</span><span class="mono">{{ data.model.hidden.join(' → ') }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.trainedThrough') }}</span><span class="mono">{{ data.model.trained_through || '—' }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.intervalMethod') }}</span><span class="mono">{{ t('ap.residualQuantile') }}</span></div>
                  <p class="hint mt-8" style="margin-bottom:0;">
                    {{ t('ap.lastObserved') }} {{ data.last_date }} · {{ num(data.last_price, 2) }} {{ data.product.unit }}
                  </p>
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
                AIP: window.AIP,       // ↓ 平台 API 引用，模板中可用。
                products: [],          // ↓ 可见产品列表。
                selected: "",          // ↓ 当前产品编码。
                loading: false,        // ↓ 请求中状态。
                error: "",             // ↓ 错误文案。
                data: null,            // ↓ 预测响应。
                historyDays: 90,       // ↓ 图表历史窗口。
                rangeOptions: [30, 60, 90, 180], // ↓ 可选历史窗口。
                priceChart: null,      // ↓ 主图实例。
                compareChart: null,    // ↓ 模型对比图实例。
                weatherChart: null,    // ↓ 气象图实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前界面语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译函数引用。
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载产品目录。
        mounted() {
            // ↓ 请求产品。
            this.loadProducts();
        },
        // ↓ 卸载：释放三个图表。
        beforeUnmount() {
            // ↓ 逐个销毁。
            this.priceChart = disposeChart(this.priceChart);
            // ↓ 对比图。
            this.compareChart = disposeChart(this.compareChart);
            // ↓ 气象图。
            this.weatherChart = disposeChart(this.weatherChart);
        },
        // ↓ 方法。
        methods: {
            num: num,
            pct: pct,
            labelOf: labelOf,
            actionClass: actionBadge,
            // ↓ 跳转到导入页。
            goImport() {
                // ↓ 平台提供的路由跳转。
                window.AIP.go("import");
            },
            // ↓ 加载产品目录。
            async loadProducts() {
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求产品。
                    const payload = await window.AIP.api.get("/api/domain/agri/products");
                    // ↓ 保存列表。
                    this.products = payload.items || [];
                    // ↓ 优先使用导入成功后设置的待选产品。
                    const pending = window.AIP.state.pendingProduct;
                    // ↓ 判断待选产品是否存在。
                    const exists = pending && this.products.some(function (item) {
                        return item.code === pending;
                    });
                    // ↓ 有则选中并清除标记。
                    if (exists) {
                        // ↓ 选中。
                        this.selected = pending;
                        // ↓ 清除，避免下次进入继续强制选择。
                        window.AIP.state.pendingProduct = null;
                    } else if (this.products.length) {
                        // ↓ 否则选第一个产品。
                        this.selected = this.products[0].code;
                    }
                    // ↓ 有产品则立即预测。
                    if (this.selected) {
                        // ↓ 结束加载标记，交给 loadForecast 管理。
                        this.loading = false;
                        // ↓ 预测。
                        await this.loadForecast();
                        // ↓ 返回。
                        return;
                    }
                    // ↓ 没有产品：结束加载。
                    this.loading = false;
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 请求预测。
            async loadForecast() {
                // ↓ 没有选中产品则返回。
                if (!this.selected) return;
                // ↓ 进入加载状态。
                this.loading = true;
                // ↓ 清空旧错误。
                this.error = "";
                try {
                    // ↓ 请求预测接口。
                    const payload = await window.AIP.api.post("/api/domain/agri/forecast", {
                        code: this.selected,
                        horizon: 7,
                        history_days: this.historyDays,
                    });
                    // ↓ 保存数据。
                    this.data = payload;
                    // ↓ 下一次 DOM 更新后绘制图表。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 保存错误文案。
                    this.error = err.message;
                    // ↓ 清空旧数据，避免展示过期结果。
                    this.data = null;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 切换历史窗口。
            setRange(days) {
                // ↓ 已是当前值则不重复请求。
                if (this.historyDays === days) return;
                // ↓ 更新并重新预测（后端按窗口裁剪历史）。
                this.historyDays = days;
                // ↓ 重新请求。
                this.loadForecast();
            },
            // ↓ 绘制全部图表。
            renderCharts() {
                // ↓ 没有数据直接返回。
                if (!this.data) return;
                // ↓ 主图。
                this.renderPriceChart();
                // ↓ 对比图。
                this.renderCompareChart();
                // ↓ 气象图。
                this.renderWeatherChart();
            },
            // ↓ 历史价格 + 预测 + 置信带。
            renderPriceChart() {
                // ↓ 容器必须存在。
                if (!this.$refs.priceChart) return;
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 历史日期。
                const historyDates = this.data.history.dates;
                // ↓ 历史价格。
                const historyPrices = this.data.history.prices;
                // ↓ 预测列表。
                const forecasts = this.data.forecast;
                // ↓ 未来日期。
                const futureDates = forecasts.map(function (item) {
                    return item.date;
                });
                // ↓ 合并横轴。
                const categories = historyDates.concat(futureDates);
                // ↓ 实际价格：未来位置留空。
                const actual = historyPrices.concat(futureDates.map(function () {
                    return null;
                }));
                // ↓ 预测线：历史部分只在最后一天有值，实现与实线相接。
                const forecastLine = historyDates.map(function (_, index) {
                    // ↓ 只有最后一个历史点连接预测。
                    return index === historyDates.length - 1 ? historyPrices[index] : null;
                }).concat(forecasts.map(function (item) {
                    return item.price;
                }));
                // ↓ 区间下界：历史部分留空。
                const lower = historyDates.map(function () {
                    return null;
                }).concat(forecasts.map(function (item) {
                    return item.lower;
                }));
                // ↓ 区间宽度：上界减下界，用于堆叠出面积。
                const band = historyDates.map(function () {
                    return null;
                }).concat(forecasts.map(function (item) {
                    return Number((item.upper - item.lower).toFixed(2));
                }));
                // ↓ 日期到预测的映射，供 tooltip 使用。
                const forecastMap = {};
                // ↓ 逐条记录。
                forecasts.forEach(function (item) {
                    forecastMap[item.date] = item;
                });
                // ↓ 保存上下文给 tooltip 闭包。
                const context = {
                    categories: categories,
                    actual: actual,
                    forecastMap: forecastMap,
                    unit: this.data.product.unit
                };
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 52, right: 20, top: 42, bottom: 34},
                    legend: {
                        data: [this.t("ap.actual"), this.t("ap.forecast")],
                        top: 4,
                        textStyle: {color: "#64748b", fontSize: 11}
                    },
                    tooltip: {
                        trigger: "axis",
                        formatter: function (params) {
                            // ↓ 取第一个系列的数据下标。
                            const index = params[0].dataIndex;
                            // ↓ 对应日期。
                            const day = context.categories[index];
                            // ↓ 翻译函数，用于本地化提示标签。
                            const t = window.AIP.t;
                            // ↓ 第一行是日期。
                            let text = "<b>" + day + "</b>";
                            // ↓ 实际价格。
                            if (context.actual[index] !== null && context.actual[index] !== undefined) {
                                // ↓ 追加实际值。
                                text += "<br/>" + t("ap.actual") + ": " + context.actual[index] + " " + context.unit;
                            }
                            // ↓ 预测信息。
                            const hit = context.forecastMap[day];
                            // ↓ 有预测则追加点预测与区间。
                            if (hit) {
                                // ↓ 点预测。
                                text += "<br/>" + t("ap.forecast") + ": " + hit.price + " " + context.unit;
                                // ↓ 区间。
                                text += "<br/>" + t("ap.band") + ": " + hit.lower + " – " + hit.upper;
                            }
                            // ↓ 返回 HTML。
                            return text;
                        },
                    },
                    xAxis: {
                        type: "category",
                        data: categories,
                        boundaryGap: false,
                        axisLine: {lineStyle: {color: "#cbd5e1"}},
                        axisLabel: {color: "#94a3b8", fontSize: 10, hideOverlap: true},
                    },
                    yAxis: {
                        type: "value",
                        scale: true,
                        axisLabel: {color: "#94a3b8", fontSize: 10},
                        splitLine: {lineStyle: {color: "#eef2f7"}},
                    },
                    series: [
                        {
                            name: this.t("ap.actual"),
                            type: "line",
                            data: actual,
                            symbol: "none",
                            lineStyle: {width: 2, color: "#64748b"},
                            itemStyle: {color: "#64748b"},
                            connectNulls: false,
                        },
                        {
                            name: this.t("ap.forecast"),
                            type: "line",
                            data: forecastLine,
                            symbol: "circle",
                            symbolSize: 6,
                            lineStyle: {width: 2.5, color: accent},
                            itemStyle: {color: accent},
                            connectNulls: false,
                        },
                        {
                            name: "lower",
                            type: "line",
                            stack: "ci",
                            data: lower,
                            symbol: "none",
                            silent: true,
                            lineStyle: {opacity: 0},
                            areaStyle: {opacity: 0},
                        },
                        {
                            name: this.t("ap.band"),
                            type: "line",
                            stack: "ci",
                            data: band,
                            symbol: "none",
                            silent: true,
                            lineStyle: {opacity: 0},
                            areaStyle: {color: rgba(accent, 0.18)},
                        },
                    ],
                };
                // ↓ 销毁旧实例后重建，保证数据完全刷新。
                this.priceChart = disposeChart(this.priceChart);
                // ↓ 初始化。
                this.priceChart = window.AIP.chart(this.$refs.priceChart, option);
            },
            // ↓ 模型对比图：MAE 柱 + R² 折线（双轴）。
            renderCompareChart() {
                // ↓ 容器检查。
                if (!this.$refs.compareChart || !this.data) return;
                // ↓ 只保留可用模型。
                const rows = this.data.comparison.filter(function (item) {
                    return item.available;
                });
                // ↓ 名称。
                const names = rows.map(function (item) {
                    return labelOf(item.label, window.AIP.state.locale);
                });
                // ↓ MAE。
                const mae = rows.map(function (item) {
                    return item.mae;
                });
                // ↓ R²。
                const r2 = rows.map(function (item) {
                    return item.r2;
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 48, right: 48, top: 30, bottom: 40},
                    tooltip: {trigger: "axis"},
                    legend: {data: ["MAE", "R²"], top: 0, textStyle: {color: "#64748b", fontSize: 11}},
                    xAxis: {
                        type: "category",
                        data: names,
                        axisLabel: {color: "#94a3b8", fontSize: 10, interval: 0, width: 92, overflow: "truncate"},
                        axisLine: {lineStyle: {color: "#cbd5e1"}},
                    },
                    yAxis: [
                        {
                            type: "value",
                            name: "MAE",
                            nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                            axisLabel: {color: "#94a3b8", fontSize: 10},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        {
                            type: "value",
                            name: "R²",
                            min: -0.5,
                            max: 1,
                            nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                            axisLabel: {color: "#94a3b8", fontSize: 10},
                            splitLine: {show: false}
                        },
                    ],
                    series: [
                        {
                            name: "MAE",
                            type: "bar",
                            data: mae,
                            barMaxWidth: 26,
                            itemStyle: {color: rgba(window.AIP.accent(), 0.75), borderRadius: [4, 4, 0, 0]}
                        },
                        {
                            name: "R²",
                            type: "line",
                            yAxisIndex: 1,
                            data: r2,
                            symbolSize: 7,
                            lineStyle: {width: 2, color: "#0F766E"},
                            itemStyle: {color: "#0F766E"}
                        },
                    ],
                };
                // ↓ 销毁旧图。
                this.compareChart = disposeChart(this.compareChart);
                // ↓ 初始化。
                this.compareChart = window.AIP.chart(this.$refs.compareChart, option);
            },
            // ↓ 气象图：历史 14 天 + 未来 7 天，气温折线与降雨柱。
            renderWeatherChart() {
                // ↓ 容器检查。
                if (!this.$refs.weatherChart || !this.data) return;
                // ↓ 历史气象。
                const history = this.data.weather_outlook.history;
                // ↓ 未来气象。
                const future = this.data.weather_outlook.future;
                // ↓ 合并。
                const all = history.concat(future);
                // ↓ 日期。
                const dates = all.map(function (item) {
                    return item.date;
                });
                // ↓ 气温。
                const temps = all.map(function (item) {
                    return item.temperature;
                });
                // ↓ 降雨。
                const rains = all.map(function (item) {
                    return item.rainfall;
                });
                // ↓ 未来起点，用于 markArea 标注预测区。
                const futureStart = future.length ? future[0].date : "";
                // ↓ 未来终点。
                const futureEnd = future.length ? future[future.length - 1].date : "";
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 42, right: 42, top: 30, bottom: 34},
                    tooltip: {trigger: "axis"},
                    legend: {
                        data: [this.t("ap.temperature"), this.t("ap.rainfall")],
                        top: 0,
                        textStyle: {color: "#64748b", fontSize: 11}
                    },
                    xAxis: {
                        type: "category",
                        data: dates,
                        axisLabel: {color: "#94a3b8", fontSize: 10, hideOverlap: true},
                        axisLine: {lineStyle: {color: "#cbd5e1"}},
                    },
                    yAxis: [
                        {
                            type: "value",
                            name: "°C",
                            nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                            axisLabel: {color: "#94a3b8", fontSize: 10},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        {
                            type: "value",
                            name: "mm",
                            nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                            axisLabel: {color: "#94a3b8", fontSize: 10},
                            splitLine: {show: false}
                        },
                    ],
                    series: [
                        {
                            name: this.t("ap.temperature"),
                            type: "line",
                            data: temps,
                            smooth: true,
                            symbolSize: 5,
                            lineStyle: {width: 2, color: "#B45309"},
                            itemStyle: {color: "#B45309"},
                            markArea: futureStart ? {
                                silent: true,
                                itemStyle: {color: "rgba(15,118,110,0.07)"},
                                data: [[{xAxis: futureStart}, {xAxis: futureEnd}]],
                            } : undefined,
                        },
                        {
                            name: this.t("ap.rainfall"),
                            type: "bar",
                            yAxisIndex: 1,
                            data: rains,
                            barMaxWidth: 14,
                            itemStyle: {color: "rgba(3,105,161,0.55)"},
                        },
                    ],
                };
                // ↓ 销毁旧图。
                this.weatherChart = disposeChart(this.weatherChart);
                // ↓ 初始化。
                this.weatherChart = window.AIP.chart(this.$refs.weatherChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、探索视图
       ------------------------------------------------------------------ */
    const ExplorerView = {
        // ↓ 组件名。
        name: "AgriExplorer",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ap.explorerTitle') }}</h1>
            <p class="page-sub">{{ t('ap.explorerSub') }}</p>
          </div>
          <div class="page-actions">
            <select class="select" v-model.number="days" @change="load" :disabled="loading">
              <option :value="90">90 {{ t('ap.days') }}</option>
              <option :value="180">180 {{ t('ap.days') }}</option>
              <option :value="300">300 {{ t('ap.days') }}</option>
              <option :value="420">420 {{ t('ap.days') }}</option>
            </select>
            <button class="btn btn-ghost" @click="load" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 产品选择 -->
        <section class="card">
          <div class="card-head">
            <div class="card-title">{{ t('ap.selectProducts') }}</div>
            <span class="badge">{{ selected.length }} / {{ maxCompare }}</span>
          </div>
          <div class="card-body">
            <div class="row" style="flex-wrap:wrap; gap:8px;">
              <button v-for="option in available" :key="option.code" class="btn btn-sm"
                      :class="selected.indexOf(option.code) >= 0 ? 'btn-primary' : 'btn-ghost'"
                      @click="toggle(option.code)">
                {{ option[locale === 'zh' ? 'name_zh' : 'name_en'] }}
                <span v-if="option.is_imported" class="badge" style="margin-left:6px;">{{ t('ap.imported') }}</span>
              </button>
            </div>
            <div class="hint mt-8">{{ t('ap.compareHint') }}</div>
          </div>
        </section>

        <!-- ↓ 加载 -->
        <section v-if="loading" class="card">
          <div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div>
        </section>

        <!-- ↓ 错误 -->
        <section v-else-if="error" class="card">
          <div class="empty" style="padding:42px 24px;">
            <div class="empty-icon"><Icon name="alert" :size="24" /></div>
            <div class="empty-title">{{ t('ap.errorTitle') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" style="margin-top:12px;" @click="load">{{ t('ap.retry') }}</button>
          </div>
        </section>

        <!-- ↓ 空 -->
        <section v-else-if="items.length === 0" class="card">
          <div class="empty" style="padding:48px 24px;">
            <div class="empty-icon"><Icon name="chart" :size="24" /></div>
            <div class="empty-title">{{ t('ap.noSeries') }}</div>
            <div class="empty-text">{{ t('ap.noSeriesText') }}</div>
          </div>
        </section>

        <template v-else>
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('ap.priceComparison') }}</div>
              <div class="row" style="gap:4px;">
                <button class="btn btn-sm" :class="mode === 'normalized' ? 'btn-primary' : 'btn-ghost'" @click="setMode('normalized')">{{ t('ap.normalized') }}</button>
                <button class="btn btn-sm" :class="mode === 'raw' ? 'btn-primary' : 'btn-ghost'" @click="setMode('raw')">{{ t('ap.rawPrice') }}</button>
              </div>
            </div>
            <div class="card-body">
              <div ref="compareChart" class="chart lg"></div>
              <div class="hint mt-8">{{ t('ap.normalizedNote') }}</div>
            </div>
          </section>

          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ap.seasonality') }}</div>
              <span class="badge badge-accent">{{ t('ap.seasonalitySub') }}</span>
            </div>
            <div class="card-body">
              <div ref="seasonChart" class="chart"></div>
            </div>
          </section>

          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ap.summary') }}</div></div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('ap.product') }}</th>
                      <th>{{ t('ap.avgPrice') }}</th>
                      <th>{{ t('ap.volatility') }}</th>
                      <th>{{ t('ap.change30d') }}</th>
                      <th>{{ t('ap.seasonalStrength') }}</th>
                      <th>{{ t('ap.lastDate') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in items" :key="item.code">
                      <td>
                        <span class="strong">{{ item[locale === 'zh' ? 'name_zh' : 'name_en'] }}</span>
                        <span class="faint small"> · {{ categoryLabel(item.category, locale) }}</span>
                      </td>
                      <td class="mono">{{ num(item.avg_price, 2) }} <span class="faint small">{{ item.unit }}</span></td>
                      <td class="mono">{{ pct(item.volatility_pct, 1) }}</td>
                      <td class="mono" :style="{ color: item.change_30d_pct >= 0 ? 'var(--success)' : 'var(--danger)' }">{{ pct(item.change_30d_pct, 1) }}</td>
                      <td>
                        <div class="bar"><div class="bar-fill" :style="{ width: Math.round(item.season_strength * 100) + '%', background: 'var(--accent)' }"></div></div>
                        <div class="faint small">{{ Math.round(item.season_strength * 100) }}%</div>
                      </td>
                      <td class="faint small nowrap">{{ item.last_date }}</td>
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
                AIP: window.AIP,     // ↓ 平台 API。
                available: [],       // ↓ 全部可见产品（用于选择）。
                selected: [],        // ↓ 当前对比的产品编码。
                items: [],           // ↓ 对比数据。
                days: 180,           // ↓ 时间窗口。
                mode: "normalized",  // ↓ 归一化或原始价格。
                loading: false,      // ↓ 加载状态。
                error: "",           // ↓ 错误文案。
                maxCompare: 4,       // ↓ 最多对比数量，与后端一致。
                compareChart: null,  // ↓ 走势图实例。
                seasonChart: null,   // ↓ 季节图实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载默认对比。
        mounted() {
            // ↓ 首次请求。
            this.load();
        },
        // ↓ 卸载：释放图表。
        beforeUnmount() {
            // ↓ 走势图。
            this.compareChart = disposeChart(this.compareChart);
            // ↓ 季节图。
            this.seasonChart = disposeChart(this.seasonChart);
        },
        // ↓ 方法。
        methods: {
            num: num,
            pct: pct,
            categoryLabel: categoryLabel,
            // ↓ 加载对比数据。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 拼接查询参数。
                    const query = "?days=" + this.days + "&codes=" + encodeURIComponent(this.selected.join(","));
                    // ↓ 请求。
                    const payload = await window.AIP.api.get("/api/domain/agri/explorer" + query);
                    // ↓ 更新可选产品。
                    this.available = payload.available || [];
                    // ↓ 更新数据。
                    this.items = payload.items || [];
                    // ↓ 如果没有选中项，用返回的产品回填，避免下次请求又走默认逻辑。
                    if (this.selected.length === 0) {
                        // ↓ 取返回的编码。
                        this.selected = this.items.map(function (item) {
                            return item.code;
                        });
                    }
                    // ↓ 渲染。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 切换产品：最多 4 个，至少保留 1 个。
            toggle(code) {
                // ↓ 当前下标。
                const index = this.selected.indexOf(code);
                // ↓ 已选中则移除。
                if (index >= 0) {
                    // ↓ 至少保留一个，否则图表为空。
                    if (this.selected.length <= 1) {
                        // ↓ 提示。
                        window.AIP.toast(this.t("ap.needOneProduct"), "info");
                        // ↓ 返回。
                        return;
                    }
                    // ↓ 移除。
                    this.selected.splice(index, 1);
                } else {
                    // ↓ 超过上限则提示。
                    if (this.selected.length >= this.maxCompare) {
                        // ↓ 提示。
                        window.AIP.toast(this.t("ap.maxProducts"), "info");
                        // ↓ 返回。
                        return;
                    }
                    // ↓ 追加。
                    this.selected.push(code);
                }
                // ↓ 重新加载。
                this.load();
            },
            // ↓ 切换显示模式，只重绘不请求。
            setMode(mode) {
                // ↓ 相同模式不处理。
                if (this.mode === mode) return;
                // ↓ 更新。
                this.mode = mode;
                // ↓ 重绘。
                this.$nextTick(this.renderCharts);
            },
            // ↓ 绘制走势图与季节图。
            renderCharts() {
                // ↓ 逐个绘制。
                this.renderCompare();
                // ↓ 季节图。
                this.renderSeason();
            },
            // ↓ 多产品走势图。
            renderCompare() {
                // ↓ 容器检查。
                if (!this.$refs.compareChart) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 系列。
                const series = this.items.map(function (item, index) {
                    // ↓ 每个产品一条线。
                    return {
                        name: item[locale === "zh" ? "name_zh" : "name_en"],
                        type: "line",
                        data: this.mode === "normalized" ? item.normalized : item.prices,
                        symbol: "none",
                        lineStyle: {width: 2, color: PALETTE[index % PALETTE.length]},
                        itemStyle: {color: PALETTE[index % PALETTE.length]},
                    };
                }, this);
                // ↓ 横轴取第一个产品的日期（后端窗口一致）。
                const dates = this.items.length ? this.items[0].dates : [];
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 54, right: 20, top: 40, bottom: 34},
                    tooltip: {trigger: "axis"},
                    legend: {top: 4, textStyle: {color: "#64748b", fontSize: 11}},
                    xAxis: {
                        type: "category",
                        data: dates,
                        boundaryGap: false,
                        axisLabel: {color: "#94a3b8", fontSize: 10, hideOverlap: true},
                        axisLine: {lineStyle: {color: "#cbd5e1"}},
                    },
                    yAxis: {
                        type: "value",
                        scale: true,
                        axisLabel: {color: "#94a3b8", fontSize: 10},
                        splitLine: {lineStyle: {color: "#eef2f7"}},
                    },
                    series: series,
                };
                // ↓ 销毁旧图。
                this.compareChart = disposeChart(this.compareChart);
                // ↓ 初始化。
                this.compareChart = window.AIP.chart(this.$refs.compareChart, option);
            },
            // ↓ 月度季节指数图：显示相对均值的偏离百分比。
            renderSeason() {
                // ↓ 容器检查。
                if (!this.$refs.seasonChart) return;
                // ↓ 语言。
                const locale = this.locale;
                // ↓ 月份标签。
                const months = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"];
                // ↓ 系列。
                const series = this.items.map(function (item, index) {
                    // ↓ 每月指数转偏离百分比。
                    const data = (item.monthly_index || []).map(function (value) {
                        // ↓ (指数 - 1) × 100。
                        return Number(((value - 1) * 100).toFixed(2));
                    });
                    // ↓ 返回系列。
                    return {
                        name: item[locale === "zh" ? "name_zh" : "name_en"],
                        type: "line",
                        smooth: true,
                        data: data,
                        symbolSize: 4,
                        lineStyle: {width: 2, color: PALETTE[index % PALETTE.length]},
                        itemStyle: {color: PALETTE[index % PALETTE.length]},
                    };
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 52, right: 20, top: 40, bottom: 34},
                    tooltip: {
                        trigger: "axis", valueFormatter: function (value) {
                            return value + "%";
                        }
                    },
                    legend: {top: 4, textStyle: {color: "#64748b", fontSize: 11}},
                    xAxis: {
                        type: "category",
                        data: months,
                        axisLabel: {color: "#94a3b8", fontSize: 10},
                        axisLine: {lineStyle: {color: "#cbd5e1"}},
                        name: this.t("ap.month"),
                        nameTextStyle: {fontSize: 10, color: "#94a3b8"},
                    },
                    yAxis: {
                        type: "value",
                        axisLabel: {color: "#94a3b8", fontSize: 10, formatter: "{value}%"},
                        splitLine: {lineStyle: {color: "#eef2f7"}},
                    },
                    series: series,
                };
                // ↓ 销毁旧图。
                this.seasonChart = disposeChart(this.seasonChart);
                // ↓ 初始化。
                this.seasonChart = window.AIP.chart(this.$refs.seasonChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、导入视图
       ------------------------------------------------------------------ */
    const ImportView = {
        // ↓ 组件名。
        name: "AgriImport",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ap.importTitle') }}</h1>
            <p class="page-sub">{{ t('ap.importSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="fillSample">
              <Icon name="spark" :size="15" /> {{ t('ap.fillSample') }}
            </button>
          </div>
        </div>

        <div class="split">
          <!-- ↓ 左栏：导入表单 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ap.uploadFile') }}</div>
                <span class="badge badge-accent">{{ t('ap.offline') }}</span>
              </div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('ap.productName') }}</label>
                    <input class="input" v-model="nameZh" :placeholder="t('ap.productNamePlaceholder')" maxlength="60" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ap.productNameEn') }}</label>
                    <input class="input" v-model="nameEn" :placeholder="t('ap.productNameEnPlaceholder')" maxlength="60" />
                  </div>
                </div>
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('ap.unitLabel') }}</label>
                    <input class="input" v-model="unit" placeholder="CNY/kg" maxlength="20" />
                  </div>
                  <div class="field">
                    <label class="label">{{ t('ap.category') }}</label>
                    <select class="select" v-model="category">
                      <option value="vegetable">{{ t('ap.categoryVegetable') }}</option>
                      <option value="fruit">{{ t('ap.categoryFruit') }}</option>
                      <option value="tea">{{ t('ap.categoryTea') }}</option>
                      <option value="nut">{{ t('ap.categoryNut') }}</option>
                      <option value="other">{{ t('ap.categoryOther') }}</option>
                    </select>
                  </div>
                </div>
                <div class="field">
                  <label class="label">{{ t('ap.chooseCsv') }}</label>
                  <input ref="fileInput" class="input" type="file" accept=".csv,text/csv" @change="onFile" />
                  <div class="hint" v-if="fileName">{{ fileName }}</div>
                </div>
                <div class="field">
                  <label class="label">{{ t('ap.orPaste') }}</label>
                  <textarea class="textarea mono" v-model="text" rows="9" spellcheck="false" :placeholder="t('ap.pastePlaceholder')"></textarea>
                </div>
                <div class="between">
                  <span class="hint">{{ t('ap.csvHint') }}</span>
                  <button class="btn btn-primary" :disabled="submitting || !canSubmit" @click="submit">
                    <span v-if="submitting" class="btn-spinner"></span>
                    <Icon v-else name="upload" :size="15" />
                    {{ submitting ? t('ap.importing') : t('ap.importButton') }}
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 导入结果 -->
            <section v-if="result" class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ap.importSuccess') }}</div>
                <span class="badge badge-success">{{ result.rows }} {{ t('ap.rows') }}</span>
              </div>
              <div class="card-body">
                <p class="small" style="margin-top:0;">{{ result.message }}</p>
                <div class="kv"><span class="faint">{{ t('ap.dateRange') }}</span><span class="mono">{{ result.date_from }} → {{ result.date_to }}</span></div>
                <div class="kv"><span class="faint">{{ t('ap.rowsSkipped') }}</span><span class="mono">{{ result.skipped }}</span></div>
                <div v-if="result.warnings.length" class="mt-8">
                  <div class="label">{{ t('ap.warnings') }}</div>
                  <div class="small muted" v-for="(warning, i) in result.warnings" :key="i">• {{ warning }}</div>
                </div>
                <div class="row mt-16">
                  <button class="btn btn-primary" @click="useProduct(result.product.code)">
                    <Icon name="chart" :size="15" /> {{ t('ap.forecastNow') }}
                  </button>
                </div>
              </div>
            </section>

            <!-- ↓ 错误与校验信息 -->
            <section v-if="error" class="card">
              <div class="card-head"><div class="card-title">{{ t('ap.importRejected') }}</div></div>
              <div class="card-body">
                <p class="small" style="color:var(--danger); margin-top:0;">{{ error }}</p>
                <div v-if="errors.length">
                  <div class="label">{{ t('ap.errors') }}</div>
                  <div class="small muted" v-for="(item, i) in errors" :key="i">• {{ item }}</div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：导入说明 + 历史 -->
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ap.importGuide') }}</div></div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px; margin:0;">
                  <li>{{ t('ap.guide1') }}</li>
                  <li>{{ t('ap.guide2') }}</li>
                  <li>{{ t('ap.guide3') }}</li>
                  <li>{{ t('ap.guide4') }}</li>
                </ol>
                <div class="divider"></div>
                <div class="mono small" style="white-space:pre-wrap;">{{ t('ap.templateCsv') }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ap.importHistory') }}</div>
                <button class="btn btn-sm btn-ghost" @click="loadImports" :disabled="loadingList">
                  <Icon name="refresh" :size="14" /> {{ t('common.refresh') }}
                </button>
              </div>
              <div class="card-body flush">
                <div v-if="loadingList" class="table-empty">{{ t('common.loading') }}</div>
                <div v-else-if="items.length === 0" class="empty" style="padding:32px 20px;">
                  <div class="empty-icon"><Icon name="file" :size="22" /></div>
                  <div class="empty-title">{{ t('ap.noImports') }}</div>
                  <div class="empty-text">{{ t('ap.noImportsText') }}</div>
                </div>
                <div v-else class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('ap.product') }}</th>
                        <th>{{ t('ap.rows') }}</th>
                        <th>{{ t('common.status') }}</th>
                        <th>{{ t('common.createdAt') }}</th>
                        <th class="right">{{ t('common.actions') }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="item in items" :key="item.id">
                        <td>
                          <div class="strong">{{ item.product_name || '—' }}</div>
                          <div class="faint small mono">{{ item.code || item.filename }}</div>
                        </td>
                        <td class="mono">{{ item.rows_count }}</td>
                        <td>
                          <span class="badge" :class="item.status === 'success' ? 'badge-success' : 'badge-danger'">
                            {{ item.status === 'success' ? t('ap.statusSuccess') : t('ap.statusRejected') }}
                          </span>
                        </td>
                        <td class="faint small nowrap">{{ fmtDate(item.created_at) }}</td>
                        <td>
                          <div class="table-actions">
                            <button class="btn btn-sm btn-ghost" @click="openDetail(item)">{{ t('ap.view') }}</button>
                            <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                          </div>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          </div>
        </div>

        <!-- ↓ 详情弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ detail.record.product_name || detail.record.filename }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <div>
                  <div class="kv"><span class="faint">{{ t('ap.filename') }}</span><span class="mono small">{{ detail.record.filename }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.rows') }}</span><span class="mono">{{ detail.record.rows_count }}</span></div>
                  <div class="kv"><span class="faint">{{ t('ap.rowsSkipped') }}</span><span class="mono">{{ detail.record.skipped }}</span></div>
                  <div class="kv"><span class="faint">{{ t('common.status') }}</span><span class="mono">{{ detail.record.status }}</span></div>
                  <div class="kv"><span class="faint">{{ t('common.createdAt') }}</span><span class="mono small">{{ fmtDate(detail.record.created_at) }}</span></div>
                  <div class="label mt-16">{{ t('ap.errors') }}</div>
                  <div v-if="!detail.detail.errors || detail.detail.errors.length === 0" class="small muted">{{ t('ap.noErrors') }}</div>
                  <div v-else class="small muted" v-for="(item, i) in detail.detail.errors" :key="i">• {{ item }}</div>
                </div>
                <div>
                  <div class="label">{{ t('ap.preview') }}</div>
                  <div class="table-wrap">
                    <table class="table">
                      <thead><tr><th>Date</th><th>Price</th></tr></thead>
                      <tbody>
                        <tr v-for="(row, i) in detail.preview" :key="i">
                          <td class="mono small">{{ row.date }}</td>
                          <td class="mono small">{{ row.price }}</td>
                        </tr>
                      </tbody>
                    </table>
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
                AIP: window.AIP,  // ↓ 平台 API。
                nameZh: "",       // ↓ 产品中文名。
                nameEn: "",       // ↓ 产品英文名。
                unit: "CNY/kg",   // ↓ 计价单位。
                category: "vegetable", // ↓ 类别。
                fileName: "",     // ↓ 选中的文件名。
                file: null,       // ↓ 选中的 File 对象。
                text: "",         // ↓ 粘贴的 CSV 文本。
                submitting: false, // ↓ 提交中。
                result: null,     // ↓ 成功结果。
                error: "",        // ↓ 错误信息。
                errors: [],       // ↓ 逐行错误。
                items: [],        // ↓ 导入历史。
                loadingList: false, // ↓ 历史加载中。
                detail: null,     // ↓ 详情对象。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t;
            },
            canSubmit() {
                // ↓ 必须有产品名与数据来源（文件或文本）。
                return Boolean(this.nameZh.trim() && (this.file || this.text.trim()));
            },
        },
        // ↓ 挂载：加载历史。
        mounted() {
            // ↓ 请求列表。
            this.loadImports();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用平台日期格式化。
            fmtDate(value) {
                // ↓ 通过 apply 转发参数。
                return window.AIP.fmtDate(value);
            },
            // ↓ 选择文件。
            onFile(event) {
                // ↓ 取第一个文件。
                const file = event.target.files && event.target.files[0];
                // ↓ 清空旧状态。
                this.result = null;
                this.error = "";
                this.errors = [];
                // ↓ 没有文件则退出。
                if (!file) {
                    this.file = null;
                    this.fileName = "";
                    return;
                }
                // ↓ 扩展名校验。
                if (!/\.csv$/i.test(file.name)) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("ap.badFile"), "error");
                    // ↓ 清空选择。
                    this.file = null;
                    this.fileName = "";
                    return;
                }
                // ↓ 保存文件。
                this.file = file;
                this.fileName = file.name + " · " + Math.round(file.size / 1024) + " KB";
            },
            // ↓ 生成 45 天示例 CSV，方便老师一键体验。
            fillSample() {
                // ↓ 结束日期取今天，便于用户理解。
                const end = new Date();
                // ↓ 行集合。
                const lines = ["date,price,temperature,rainfall,sunlight"];
                // ↓ 逐日生成。
                for (let i = 44; i >= 0; i -= 1) {
                    // ↓ 当前日期 = 今天 - i 天。
                    const day = new Date(end.getTime() - i * 86400000);
                    // ↓ 格式化为 YYYY-MM-DD。
                    const text = day.getFullYear() + "-" + String(day.getMonth() + 1).padStart(2, "0") + "-" + String(day.getDate()).padStart(2, "0");
                    // ↓ 价格：基准 8.5 元，叠加季节正弦、轻微上涨与可复现的小波动。
                    const price = (8.5 + 1.1 * Math.sin(i / 6.0) + (44 - i) * 0.015 + 0.25 * Math.sin(i / 1.7)).toFixed(2);
                    // ↓ 气温：冬季量级。
                    const temperature = (9 + 4 * Math.sin(i / 9.0)).toFixed(1);
                    // ↓ 降雨：偶发。
                    const rainfall = (i % 5 === 0 ? 3.2 : 0).toFixed(1);
                    // ↓ 日照。
                    const sunlight = (4.5 + 2.2 * Math.cos(i / 8.0)).toFixed(1);
                    // ↓ 拼接一行。
                    lines.push(text + "," + price + "," + temperature + "," + rainfall + "," + sunlight);
                }
                // ↓ 填入文本框。
                this.text = lines.join("\n");
                // ↓ 自动补产品名（用户已填写则保留）。
                if (!this.nameZh.trim()) this.nameZh = this.t("ap.sampleName");
                // ↓ 英文名。
                if (!this.nameEn.trim()) this.nameEn = "Sample series";
                // ↓ 清空文件选择，避免同时提交两种来源。
                this.file = null;
                this.fileName = "";
                // ↓ 提示。
                window.AIP.toast(this.t("ap.sampleLoaded"), "success");
            },
            // ↓ 提交导入。
            async submit() {
                // ↓ 防重复提交。
                if (this.submitting) return;
                // ↓ 必填校验。
                if (!this.nameZh.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("ap.needName"), "error");
                    return;
                }
                // ↓ 数据来源校验。
                if (!this.file && !this.text.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("ap.needData"), "error");
                    return;
                }
                // ↓ 进入提交状态。
                this.submitting = true;
                // ↓ 清空旧结果。
                this.result = null;
                this.error = "";
                this.errors = [];
                try {
                    // ↓ 组装请求体。
                    const body = {
                        name: this.nameZh.trim(),
                        name_zh: this.nameZh.trim(),
                        name_en: this.nameEn.trim() || this.nameZh.trim(),
                        unit: this.unit.trim() || "CNY/kg",
                        category: this.category,
                    };
                    // ↓ 有文件时先上传，拿到 stored_name。
                    if (this.file) {
                        // ↓ 调用平台上传接口。
                        const uploaded = await window.AIP.api.upload(this.file);
                        // ↓ 记录存储名。
                        body.stored_name = uploaded.stored_name;
                    } else {
                        // ↓ 直接粘贴文本。
                        body.text = this.text;
                    }
                    // ↓ 调用导入接口。
                    const payload = await window.AIP.api.post("/api/domain/agri/import", body);
                    // ↓ 保存结果。
                    this.result = payload;
                    // ↓ 提示成功。
                    window.AIP.toast(this.t("ap.importSuccess"), "success");
                    // ↓ 清空文本与文件，防止误重复导入。
                    this.text = "";
                    this.file = null;
                    this.fileName = "";
                    // ↓ 刷新历史。
                    this.loadImports();
                } catch (err) {
                    // ↓ 错误文案。
                    this.error = err.message;
                    // ↓ 后端逐行错误不会随异常对象返回，这里主动读取最新被拒绝记录。
                    await this.loadLatestRejection();
                    // ↓ 刷新历史（被拒绝的导入也会记录）。
                    this.loadImports();
                } finally {
                    // ↓ 结束提交状态。
                    this.submitting = false;
                }
            },
            // ↓ 读取最近一条被拒绝的导入，展示逐行错误。
            async loadLatestRejection() {
                // ↓ 清空旧错误。
                this.errors = [];
                try {
                    // ↓ 取最近 10 条导入。
                    const payload = await window.AIP.api.get("/api/domain/agri/imports");
                    // ↓ 找到最新一条被拒绝记录。
                    const latest = (payload.items || []).find(function (item) {
                        return item.status === "rejected";
                    });
                    // ↓ 没有则返回。
                    if (!latest) return;
                    // ↓ 请求详情。
                    const detail = await window.AIP.api.get("/api/domain/agri/imports/" + latest.id);
                    // ↓ 填充错误列表。
                    this.errors = (detail.detail && detail.detail.errors) || [];
                } catch (ignore) {
                    // ↓ 读取失败不影响主错误提示。
                }
            },
            // ↓ 加载导入历史。
            async loadImports() {
                // ↓ 进入加载。
                this.loadingList = true;
                try {
                    // ↓ 请求。
                    const payload = await window.AIP.api.get("/api/domain/agri/imports");
                    // ↓ 保存。
                    this.items = payload.items || [];
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loadingList = false;
                }
            },
            // ↓ 打开详情。
            async openDetail(item) {
                try {
                    // ↓ 请求详情。
                    const payload = await window.AIP.api.get("/api/domain/agri/imports/" + item.id);
                    // ↓ 保存。
                    this.detail = payload;
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                // ↓ 清空。
                this.detail = null;
            },
            // ↓ 删除导入。
            async remove(item) {
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(this.t("common.delete"), this.t("ap.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/agri/imports/" + item.id);
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                    // ↓ 如果详情是同一记录则关闭。
                    if (this.detail && this.detail.record.id === item.id) this.detail = null;
                    // ↓ 刷新。
                    this.loadImports();
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 跳转预测页并自动选中导入的产品。
            useProduct(code) {
                // ↓ 写入待选产品。
                window.AIP.state.pendingProduct = code;
                // ↓ 跳转。
                window.AIP.go("forecast");
            },
        },
    };

    /* ------------------------------------------------------------------
       五、方法 / 关于视图
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "AgriMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('ap.methodTitle') }}</h1>
            <p class="page-sub">{{ t('ap.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 加载 -->
        <section v-if="loading" class="card">
          <div class="card-body"><div class="table-empty">{{ t('common.loading') }}</div></div>
        </section>

        <!-- ↓ 错误 -->
        <section v-else-if="error" class="card">
          <div class="empty" style="padding:42px 24px;">
            <div class="empty-icon"><Icon name="alert" :size="24" /></div>
            <div class="empty-title">{{ t('ap.errorTitle') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" style="margin-top:12px;" @click="load">{{ t('ap.retry') }}</button>
          </div>
        </section>

        <!-- ↓ 模型缺失提示 -->
        <section v-else-if="info.available === false" class="card">
          <div class="empty" style="padding:48px 24px;">
            <div class="empty-icon"><Icon name="alert" :size="24" /></div>
            <div class="empty-title">{{ t('ap.noModel') }}</div>
            <div class="empty-text">{{ t('ap.noModelText') }}</div>
          </div>
        </section>

        <template v-else-if="info">
          <!-- ↓ 汇总指标 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('ap.aggregateRidge') }} MAE</div>
              <div class="stat-value">{{ num((info.aggregate.ridge || {}).mae, 3) }}</div>
              <div class="stat-foot">R² {{ num((info.aggregate.ridge || {}).r2, 3) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ap.aggregateMlp') }} MAE</div>
              <div class="stat-value">{{ num((info.aggregate.mlp || {}).mae, 3) }}</div>
              <div class="stat-foot">R² {{ num((info.aggregate.mlp || {}).r2, 3) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ap.aggregateEnsemble') }} MAE</div>
              <div class="stat-value">{{ num((info.aggregate.ensemble || {}).mae, 3) }}</div>
              <div class="stat-foot">R² {{ num((info.aggregate.ensemble || {}).r2, 3) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('ap.aggregateBaseline') }} MAE</div>
              <div class="stat-value">{{ num((info.aggregate.baseline || {}).mae, 3) }}</div>
              <div class="stat-foot">R² {{ num((info.aggregate.baseline || {}).r2, 3) }}</div>
            </div>
          </div>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 结构与流程 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('ap.architecture') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('ap.input') }}</span><span class="mono">{{ info.features.length }} {{ t('ap.features') }}</span></div>
                <div class="kv"><span class="faint">{{ t('ap.hidden') }}</span><span class="mono">{{ info.hidden.join(' → ') }}</span></div>
                <div class="kv"><span class="faint">{{ t('ap.output') }}</span><span class="mono">{{ t('ap.outputText') }}</span></div>
                <div class="kv"><span class="faint">{{ t('ap.warmup') }}</span><span class="mono">{{ info.warmup }} {{ t('ap.days') }}</span></div>
                <div class="kv"><span class="faint">{{ t('ap.alphaGrid') }}</span><span class="mono">{{ info.alpha_grid.join(', ') }}</span></div>
                <div class="divider"></div>
                <div class="label">{{ t('ap.pipeline') }}</div>
                <ol class="muted small" style="padding-left:18px; margin:0;">
                  <li>{{ t('ap.step1') }}</li>
                  <li>{{ t('ap.step2') }}</li>
                  <li>{{ t('ap.step3') }}</li>
                  <li>{{ t('ap.step4') }}</li>
                  <li>{{ t('ap.step5') }}</li>
                </ol>
              </div>
            </section>

            <!-- ↓ 知识库 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('ap.knowledgeBase') }}</div>
                <span class="badge">{{ info.knowledge.length }}</span>
              </div>
              <div class="card-body" style="max-height:430px; overflow-y:auto;">
                <div class="stack" style="gap:10px;">
                  <div v-for="doc in info.knowledge" :key="doc.id" class="card" style="box-shadow:none; background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="strong small">{{ doc[locale === 'zh' ? 'title_zh' : 'title_en'] }}</div>
                      <p class="muted small" style="margin:6px 0 0;">{{ doc[locale === 'zh' ? 'text_zh' : 'text_en'] }}</p>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 公式 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ap.formulas') }}</div></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div v-for="item in info.formulas" :key="item.key" class="card" style="box-shadow:none; background:var(--surface-2);">
                  <div class="card-body" style="padding:12px 14px;">
                    <div class="strong small">{{ item[locale === 'zh' ? 'title_zh' : 'title_en'] }}</div>
                    <pre class="code mt-8" style="white-space:pre-wrap; margin:8px 0;">{{ item.formula }}</pre>
                    <p class="muted small" style="margin:0;">{{ item[locale === 'zh' ? 'note_zh' : 'note_en'] }}</p>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 分产品指标 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('ap.modelMetrics') }}</div>
              <span class="badge badge-accent">{{ t('ap.holdout') }}</span>
            </div>
            <div class="card-body flush">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('ap.product') }}</th>
                      <th>MAE</th>
                      <th>RMSE</th>
                      <th>R²</th>
                      <th>MAPE</th>
                      <th>{{ t('ap.alpha') }}</th>
                      <th>{{ t('ap.blend') }}</th>
                      <th>{{ t('ap.samples') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="info.products.length === 0">
                      <td colspan="8" class="table-empty">{{ t('ap.noModelText') }}</td>
                    </tr>
                    <tr v-for="row in info.products" :key="row.code">
                      <td>
                        <div class="strong">{{ row[locale === 'zh' ? 'name_zh' : 'name_en'] }}</div>
                        <div class="faint small mono">{{ row.trained_through }}</div>
                      </td>
                      <td class="mono">{{ num((row.metrics.ensemble || {}).mae, 3) }}</td>
                      <td class="mono">{{ num((row.metrics.ensemble || {}).rmse, 3) }}</td>
                      <td class="mono">{{ num((row.metrics.ensemble || {}).r2, 3) }}</td>
                      <td class="mono">{{ pct((row.metrics.ensemble || {}).mape, 2) }}</td>
                      <td class="mono">{{ num(row.alpha, 2) }}</td>
                      <td class="mono">{{ num(row.blend_weight, 2) }}</td>
                      <td class="mono">{{ row.samples }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <!-- ↓ 特征集 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('ap.featureSet') }}</div></div>
            <div class="card-body">
              <div class="row" style="flex-wrap:wrap; gap:6px;">
                <span v-for="name in info.features" :key="name" class="badge mono">{{ name }}</span>
              </div>
              <div class="divider"></div>
              <p class="hint" style="margin:0;">{{ locale === 'zh' ? info.notes_zh : info.notes_en }}</p>
              <p class="hint mt-8" style="margin:0;">{{ t('ap.offlineNote') }}</p>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP, // ↓ 平台 API。
                info: null,      // ↓ 模型信息。
                loading: false,  // ↓ 加载状态。
                error: "",       // ↓ 错误文案。
            };
        },
        // ↓ 计算属性。
        computed: {
            locale() {
                // ↓ 当前语言。
                return window.AIP.state.locale;
            },
            t() {
                // ↓ 翻译。
                return window.AIP.t;
            },
        },
        // ↓ 挂载：加载模型信息。
        mounted() {
            // ↓ 请求。
            this.load();
        },
        // ↓ 方法。
        methods: {
            num: num,
            pct: pct,
            // ↓ 加载 /model。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                try {
                    // ↓ 请求。
                    this.info = await window.AIP.api.get("/api/domain/agri/model");
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入预测页。
        home: "forecast",
        // ↓ 四个业务视图。
        views: [
            {
                key: "forecast",
                icon: "chart",
                label: {en: "Forecast", zh: "价格预测"},
                roles: ["user", "admin"],
                component: ForecastView
            },
            {
                key: "explorer",
                icon: "activity",
                label: {en: "Explorer", zh: "行情探索"},
                roles: ["user", "admin"],
                component: ExplorerView
            },
            {
                key: "import",
                icon: "upload",
                label: {en: "Import", zh: "数据导入"},
                roles: ["user", "admin"],
                component: ImportView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method & About", zh: "方法与关于"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目自定义文案：所有键均提供中英文，避免切换语言时出现空白。
        i18n: {
            en: {
                "ap.forecastTitle": "Price forecast",
                "ap.forecastSub": "Seven-day price outlook with residual-quantile bands, model comparison and harvest timing advice.",
                "ap.loadingForecast": "Running the forecast models…",
                "ap.emptyProductsTitle": "No products yet",
                "ap.emptyProductsText": "Import a daily price series to start forecasting.",
                "ap.goImport": "Go to import",
                "ap.errorTitle": "Something went wrong",
                "ap.retry": "Try again",
                "ap.horizon": "Horizon",
                "ap.days": "days",
                "ap.daysShort": "d",
                "ap.product": "Product",
                "ap.features": "Features",
                "ap.samples": "Samples",
                "ap.available": "available",
                "ap.unavailable": "not available",
                "ap.actual": "Actual",
                "ap.forecast": "Forecast",
                "ap.band": "Confidence band",
                "ap.bandNote": "The shaded area is the 7-day confidence band derived from validation residual quantiles; it widens with the horizon and model disagreement.",
                "ap.trainedModel": "Trained model",
                "ap.onlineModel": "Online fit",
                "ap.modelComparison": "Model comparison",
                "ap.inSample": "In-sample metrics",
                "ap.holdout": "Holdout test window",
                "ap.model": "Model",
                "ap.ensembleMae": "Ensemble MAE",
                "ap.ensembleR2": "Ensemble R²",
                "ap.ensembleMape": "Ensemble MAPE",
                "ap.blendWeight": "Ridge blend weight",
                "ap.blendFoot": "weight on Ridge in the ensemble",
                "ap.higherBetter": "closer to 1 is better",
                "ap.lowerBetter": "lower is better",
                "ap.harvestAdvice": "Harvest timing",
                "ap.wait": "Wait to harvest",
                "ap.sell_now": "Sell now",
                "ap.monitor": "Monitor",
                "ap.store": "Store off-season",
                "ap.peakDate": "Forecast peak",
                "ap.peakGain": "Gain at peak",
                "ap.avgGain": "Average 7-day gain",
                "ap.shelfLife": "Shelf life",
                "ap.inSeason": "In harvest season",
                "ap.yes": "Yes",
                "ap.no": "No",
                "ap.confidence": "Confidence",
                "ap.weatherContext": "Weather context",
                "ap.avgTemp": "Avg temp",
                "ap.totalRain": "Rain",
                "ap.avgSun": "Sun",
                "ap.temperature": "Temperature",
                "ap.rainfall": "Rainfall",
                "ap.sunlight": "Sunlight",
                "ap.weatherNote": "Weather after the last observation uses a smoothed day-of-year climatology, not a random guess.",
                "ap.modelInfo": "Model card",
                "ap.modelSource": "Source",
                "ap.alpha": "Ridge alpha",
                "ap.hidden": "Hidden layers",
                "ap.trainedThrough": "Trained through",
                "ap.intervalMethod": "Interval",
                "ap.residualQuantile": "Residual quantiles (5% / 95%)",
                "ap.lastObserved": "Last observation",
                "ap.holdoutNote": "MAE, RMSE, R² and MAPE are measured on the newest 20% of the series, which never participated in training.",
                "ap.onlineNote": "This imported series has no pre-trained weights. Ridge is fitted on the series itself, so metrics are in-sample and no neural network is available.",
                "ap.explorerTitle": "Market explorer",
                "ap.explorerSub": "Compare products on one scale and inspect their monthly seasonal profile.",
                "ap.selectProducts": "Select products",
                "ap.compareHint": "Pick up to four products. Normalised mode sets the first visible day to 100, so different price levels can share one chart.",
                "ap.normalized": "Normalised",
                "ap.rawPrice": "Raw price",
                "ap.priceComparison": "Price comparison",
                "ap.normalizedNote": "Normalised index: first visible day = 100. Switch to raw price to see absolute levels.",
                "ap.seasonality": "Seasonal profile",
                "ap.seasonalitySub": "Monthly deviation from the trend",
                "ap.seasonalStrength": "Seasonal strength",
                "ap.volatility": "Volatility",
                "ap.change30d": "30-day change",
                "ap.avgPrice": "Average price",
                "ap.lastDate": "Last date",
                "ap.month": "Month",
                "ap.summary": "Summary",
                "ap.needOneProduct": "Keep at least one product selected.",
                "ap.maxProducts": "You can compare at most four products.",
                "ap.noSeries": "No series available",
                "ap.noSeriesText": "Import a CSV series or choose another product.",
                "ap.imported": "Imported",
                "ap.importTitle": "Import price series",
                "ap.importSub": "Upload or paste a daily CSV. Weather columns are optional and are filled from climatology when missing.",
                "ap.uploadFile": "Upload CSV",
                "ap.chooseCsv": "Choose CSV file",
                "ap.orPaste": "Or paste CSV text",
                "ap.pastePlaceholder": "date,price,temperature,rainfall,sunlight\n2026-11-01,8.60,12.4,0.0,5.8\n2026-11-02,8.75,11.8,2.1,3.4",
                "ap.productName": "Product name (Chinese)",
                "ap.productNamePlaceholder": "e.g. 青菜",
                "ap.productNameEn": "Product name (English)",
                "ap.productNameEnPlaceholder": "e.g. Pak choi",
                "ap.unitLabel": "Unit",
                "ap.category": "Category",
                "ap.categoryVegetable": "Vegetable",
                "ap.categoryFruit": "Fruit",
                "ap.categoryTea": "Tea",
                "ap.categoryNut": "Nut",
                "ap.categoryOther": "Other",
                "ap.importButton": "Import series",
                "ap.importing": "Importing…",
                "ap.fillSample": "Fill sample CSV",
                "ap.importSuccess": "Import completed",
                "ap.importRejected": "Import rejected",
                "ap.rowsImported": "Rows imported",
                "ap.rows": "rows",
                "ap.rowsSkipped": "Skipped rows",
                "ap.dateRange": "Date range",
                "ap.errors": "Errors",
                "ap.warnings": "Warnings",
                "ap.noErrors": "No errors.",
                "ap.importHistory": "Import history",
                "ap.noImports": "No imports yet",
                "ap.noImportsText": "Your first imported series will appear here.",
                "ap.filename": "File",
                "ap.detail": "Detail",
                "ap.view": "View",
                "ap.preview": "Preview",
                "ap.deleteConfirm": "Delete this imported series and all of its price points?",
                "ap.forecastNow": "Forecast this series",
                "ap.csvHint": "Header: date, price, temperature, rainfall, sunlight. At least 28 valid rows are required.",
                "ap.sampleLoaded": "Sample CSV loaded. Review it and press Import.",
                "ap.needName": "Please enter a product name.",
                "ap.needData": "Please choose a CSV file or paste CSV text.",
                "ap.badFile": "Only .csv files are accepted.",
                "ap.sampleName": "Sample series",
                "ap.statusSuccess": "Success",
                "ap.statusRejected": "Rejected",
                "ap.importGuide": "How to prepare the CSV",
                "ap.guide1": "Use one row per day, with an ISO date (YYYY-MM-DD).",
                "ap.guide2": "Price must be a positive number in your chosen unit.",
                "ap.guide3": "Temperature, rainfall and sunlight are optional; missing values use the seasonal climatology.",
                "ap.guide4": "Duplicate dates are merged (the last row wins) and the series is sorted before import.",
                "ap.templateCsv": "date,price,temperature,rainfall,sunlight\n2026-11-01,8.60,12.4,0.0,5.8\n2026-11-02,8.75,11.8,2.1,3.4\n…",
                "ap.methodTitle": "Method & about",
                "ap.methodSub": "How the forecast is produced, which formulas are used, and how the model scored on held-out data.",
                "ap.noModel": "Model files not found",
                "ap.noModelText": "Run ml/train_price.py once to generate models/price_models.json and models/price_mlp.json.",
                "ap.aggregateRidge": "Ridge",
                "ap.aggregateMlp": "MLP",
                "ap.aggregateEnsemble": "Ensemble",
                "ap.aggregateBaseline": "Naive baseline",
                "ap.architecture": "Architecture & pipeline",
                "ap.input": "Input",
                "ap.output": "Output",
                "ap.outputText": "Next-day price (recursive for 7 days)",
                "ap.warmup": "Warm-up",
                "ap.alphaGrid": "Alpha grid",
                "ap.pipeline": "Pipeline",
                "ap.step1": "Generate or load daily prices and weather (temperature, rainfall, sunlight).",
                "ap.step2": "Engineer day-of-year sin/cos, lag 1/7/14, moving averages, momentum and weather features.",
                "ap.step3": "Split chronologically into 70% train, 10% validation, 20% test.",
                "ap.step4": "Fit Ridge and a 32-16 regression MLP; choose alpha and the blend weight on validation.",
                "ap.step5": "Estimate bands from validation residual quantiles and produce harvest advice.",
                "ap.formulas": "Formulas",
                "ap.modelMetrics": "Per-product holdout metrics",
                "ap.blend": "Blend",
                "ap.featureSet": "Feature set",
                "ap.knowledgeBase": "Knowledge base",
                "ap.offlineNote": "Everything runs offline: NumPy only, no network calls, no external model APIs.",
                "ap.offline": "Offline",
            },
            zh: {
                "ap.forecastTitle": "价格预测",
                "ap.forecastSub": "未来 7 天价格走势：残差分位数置信带、模型对比与采摘时机建议。",
                "ap.loadingForecast": "正在运行预测模型…",
                "ap.emptyProductsTitle": "还没有可用产品",
                "ap.emptyProductsText": "先导入一条日价格序列，即可开始预测。",
                "ap.goImport": "去导入数据",
                "ap.errorTitle": "出错了",
                "ap.retry": "重试",
                "ap.horizon": "预测步长",
                "ap.days": "天",
                "ap.daysShort": "天",
                "ap.product": "产品",
                "ap.features": "特征数",
                "ap.samples": "样本数",
                "ap.available": "可用",
                "ap.unavailable": "不可用",
                "ap.actual": "实际价格",
                "ap.forecast": "预测价格",
                "ap.band": "置信带",
                "ap.bandNote": "阴影区域由验证集残差的 5%/95% 分位数推导；预测步长越大、两个模型分歧越大，区间越宽。",
                "ap.trainedModel": "预训练模型",
                "ap.onlineModel": "在线拟合",
                "ap.modelComparison": "模型对比",
                "ap.inSample": "样本内指标",
                "ap.holdout": "留出测试窗口",
                "ap.model": "模型",
                "ap.ensembleMae": "融合模型 MAE",
                "ap.ensembleR2": "融合模型 R²",
                "ap.ensembleMape": "融合模型 MAPE",
                "ap.blendWeight": "岭回归融合权重",
                "ap.blendFoot": "融合中岭回归所占权重",
                "ap.higherBetter": "越接近 1 越好",
                "ap.lowerBetter": "越低越好",
                "ap.harvestAdvice": "采摘时机",
                "ap.wait": "等待采收",
                "ap.sell_now": "立即出售",
                "ap.monitor": "继续观察",
                "ap.store": "错季仓储",
                "ap.peakDate": "预测峰值日期",
                "ap.peakGain": "峰值涨幅",
                "ap.avgGain": "7 天平均涨幅",
                "ap.shelfLife": "保质期",
                "ap.inSeason": "处于采收季",
                "ap.yes": "是",
                "ap.no": "否",
                "ap.confidence": "置信度",
                "ap.weatherContext": "气象上下文",
                "ap.avgTemp": "平均气温",
                "ap.totalRain": "降雨",
                "ap.avgSun": "日照",
                "ap.temperature": "气温",
                "ap.rainfall": "降雨",
                "ap.sunlight": "日照",
                "ap.weatherNote": "最后观测日之后的天气使用按日序号平滑的气候态，而不是随机猜测。",
                "ap.modelInfo": "模型卡片",
                "ap.modelSource": "来源",
                "ap.alpha": "岭回归 alpha",
                "ap.hidden": "隐藏层",
                "ap.trainedThrough": "训练截至",
                "ap.intervalMethod": "区间方法",
                "ap.residualQuantile": "残差分位数（5% / 95%）",
                "ap.lastObserved": "最后观测",
                "ap.holdoutNote": "MAE、RMSE、R²、MAPE 均在最新 20% 的留出窗口上计算，该窗口从未参与训练。",
                "ap.onlineNote": "该导入序列没有预训练权重：岭回归在序列自身上在线拟合，因此指标为样本内指标，且不提供神经网络结果。",
                "ap.explorerTitle": "行情探索",
                "ap.explorerSub": "在同一尺度上比较多种产品，并查看它们的月度季节曲线。",
                "ap.selectProducts": "选择产品",
                "ap.compareHint": "最多选择 4 个产品。归一化模式把窗口首日设为 100，使不同价位的产品可以放在同一张图上比较。",
                "ap.normalized": "归一化",
                "ap.rawPrice": "原始价格",
                "ap.priceComparison": "价格对比",
                "ap.normalizedNote": "归一化指数：窗口首日 = 100。切换到原始价格可查看绝对价位。",
                "ap.seasonality": "季节曲线",
                "ap.seasonalitySub": "相对趋势的月度偏离",
                "ap.seasonalStrength": "季节强度",
                "ap.volatility": "波动率",
                "ap.change30d": "30 天涨跌",
                "ap.avgPrice": "平均价格",
                "ap.lastDate": "最新日期",
                "ap.month": "月份",
                "ap.summary": "概要统计",
                "ap.needOneProduct": "请至少保留一个产品。",
                "ap.maxProducts": "最多同时对比 4 个产品。",
                "ap.noSeries": "没有可展示的序列",
                "ap.noSeriesText": "请导入 CSV 序列或选择其它产品。",
                "ap.imported": "已导入",
                "ap.importTitle": "导入价格序列",
                "ap.importSub": "上传或粘贴日度 CSV。气象列可省略，缺失时按气候态自动补齐。",
                "ap.uploadFile": "上传 CSV",
                "ap.chooseCsv": "选择 CSV 文件",
                "ap.orPaste": "或直接粘贴 CSV 文本",
                "ap.pastePlaceholder": "date,price,temperature,rainfall,sunlight\n2026-11-01,8.60,12.4,0.0,5.8\n2026-11-02,8.75,11.8,2.1,3.4",
                "ap.productName": "产品名称（中文）",
                "ap.productNamePlaceholder": "例如：青菜",
                "ap.productNameEn": "产品名称（英文）",
                "ap.productNameEnPlaceholder": "例如：Pak choi",
                "ap.unitLabel": "计价单位",
                "ap.category": "类别",
                "ap.categoryVegetable": "蔬菜",
                "ap.categoryFruit": "水果",
                "ap.categoryTea": "茶叶",
                "ap.categoryNut": "坚果",
                "ap.categoryOther": "其他",
                "ap.importButton": "导入序列",
                "ap.importing": "正在导入…",
                "ap.fillSample": "填入示例 CSV",
                "ap.importSuccess": "导入完成",
                "ap.importRejected": "导入被拒绝",
                "ap.rowsImported": "有效行数",
                "ap.rows": "行",
                "ap.rowsSkipped": "跳过行数",
                "ap.dateRange": "日期范围",
                "ap.errors": "错误",
                "ap.warnings": "警告",
                "ap.noErrors": "没有错误。",
                "ap.importHistory": "导入历史",
                "ap.noImports": "还没有导入记录",
                "ap.noImportsText": "第一次导入的序列会显示在这里。",
                "ap.filename": "文件",
                "ap.detail": "详情",
                "ap.view": "查看",
                "ap.preview": "数据预览",
                "ap.deleteConfirm": "确定删除该导入序列及其全部价格点？",
                "ap.forecastNow": "立即预测该序列",
                "ap.csvHint": "表头：date, price, temperature, rainfall, sunlight；至少需要 28 行有效数据。",
                "ap.sampleLoaded": "示例 CSV 已填入，检查后点击导入。",
                "ap.needName": "请填写产品名称。",
                "ap.needData": "请选择 CSV 文件或粘贴 CSV 文本。",
                "ap.badFile": "只接受 .csv 文件。",
                "ap.sampleName": "示例序列",
                "ap.statusSuccess": "成功",
                "ap.statusRejected": "被拒绝",
                "ap.importGuide": "CSV 准备说明",
                "ap.guide1": "每天一行，日期使用 YYYY-MM-DD 格式。",
                "ap.guide2": "价格必须是正数，单位与页面填写的一致。",
                "ap.guide3": "气温、降雨、日照可省略，缺失时用季节气候态补齐。",
                "ap.guide4": "重复日期会合并（后出现的行覆盖前面的行），导入前会按日期排序。",
                "ap.templateCsv": "date,price,temperature,rainfall,sunlight\n2026-11-01,8.60,12.4,0.0,5.8\n2026-11-02,8.75,11.8,2.1,3.4\n…",
                "ap.methodTitle": "方法与关于",
                "ap.methodSub": "预测如何产生、使用了哪些公式，以及模型在留出数据上的真实表现。",
                "ap.noModel": "未找到模型文件",
                "ap.noModelText": "请先运行一次 ml/train_price.py，生成 models/price_models.json 与 models/price_mlp.json。",
                "ap.aggregateRidge": "岭回归",
                "ap.aggregateMlp": "神经网络",
                "ap.aggregateEnsemble": "融合模型",
                "ap.aggregateBaseline": "朴素基线",
                "ap.architecture": "网络结构与流程",
                "ap.input": "输入",
                "ap.output": "输出",
                "ap.outputText": "次日价格（递归外推 7 天）",
                "ap.warmup": "预热长度",
                "ap.alphaGrid": "alpha 搜索网格",
                "ap.pipeline": "处理流程",
                "ap.step1": "生成或读取日价格与气象（气温、降雨、日照）。",
                "ap.step2": "构造年内正余弦、lag 1/7/14、移动平均、动量与气象特征。",
                "ap.step3": "按时间顺序切分为 70% 训练、10% 验证、20% 测试。",
                "ap.step4": "训练岭回归与 32-16 回归神经网络；在验证集选择 alpha 与融合权重。",
                "ap.step5": "用验证残差分位数估计区间，并结合采收季与保质期生成采摘建议。",
                "ap.formulas": "公式",
                "ap.modelMetrics": "分产品留出指标",
                "ap.blend": "融合权重",
                "ap.featureSet": "特征集",
                "ap.knowledgeBase": "知识库",
                "ap.offlineNote": "全部离线运行：只依赖 NumPy，不访问网络，也不调用外部模型 API。",
                "ap.offline": "离线",
            },
        },
    };
})();
