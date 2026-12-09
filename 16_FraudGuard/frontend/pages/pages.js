/* ==========================================================================
   pages.js —— FraudGuard（金融欺诈检测与预警）的业务页面

   页面结构：
   - Monitor：准实时交易流、风险徽标、过滤、详情抽屉（原因 + 雷达/条形图）、
     阈值调节、CSV 导入；
   - Alerts：告警队列、误报/确认复核、备注、调查报告弹窗与打印；
   - Analytics：风险分布、商户类别、小时×星期热力图、模型指标；
   - Method / About：五路模型与融合校准方法、指标表、局限说明。

   平台能力通过 window.AIP 访问；本文件在 shell.js 之前加载，因此只在组件运行时
   读取 AIP，不在模块顶层解构，避免 undefined。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与未声明变量。

    /* ------------------------------------------------------------------
       一、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 风险等级到徽标样式的映射：高=红、中=黄、低=绿。
    function bandClass(key) {
        // ↑ 高。
        if (key === "high") return "badge-danger";
        // ↑ 中。
        if (key === "medium") return "badge-warning";
        // ↑ 低。
        return "badge-success";
    }

    // ↓ 告警状态到徽标样式的映射。
    function statusClass(status) {
        // ↑ 误报：绿色。
        if (status === "false_positive") return "badge-success";
        // ↑ 确认欺诈：红色。
        if (status === "confirmed") return "badge-danger";
        // ↑ 待复核：黄色。
        return "badge-warning";
    }

    // ↓ 风险等级的中英文文案：后端也会返回，但这里用于兜底与图表。
    function bandLabel(key, locale) {
        // ↑ 词典。
        const map = {
            high: {en: "High", zh: "高"},
            medium: {en: "Medium", zh: "中"},
            low: {en: "Low", zh: "低"},
        };
        // ↑ 取对应语言。
        return (map[key] || {en: key, zh: key})[locale] || key;
    }

    // ↓ 告警状态的中英文文案。
    function statusLabel(status, locale) {
        // ↑ 词典。
        const map = {
            open: {en: "Open", zh: "待复核"},
            false_positive: {en: "False positive", zh: "误报"},
            confirmed: {en: "Confirmed fraud", zh: "确认欺诈"},
        };
        // ↑ 取对应语言。
        return (map[status] || {en: status, zh: status})[locale] || status;
    }

    // ↓ 转义 HTML：把报告 Markdown 放进打印窗口时避免被当成标签执行。
    function escapeHtml(text) {
        // ↑ 依次替换关键字符。
        return String(text || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    // ↓ 打印 Markdown：创建隐藏 iframe，写入简单样式后调用浏览器打印。
    function printMarkdown(title, markdown) {
        // ↑ 创建 iframe。
        const frame = document.createElement("iframe");
        // ↑ 隐藏但保留渲染能力。
        frame.style.position = "fixed";
        frame.style.right = "0";
        frame.style.bottom = "0";
        frame.style.width = "0";
        frame.style.height = "0";
        frame.style.border = "0";
        // ↑ 插入文档。
        document.body.appendChild(frame);
        // ↑ 取文档对象。
        const doc = frame.contentWindow.document;
        // ↑ 打开写入流。
        doc.open();
        // ↑ 写入最小 HTML：等宽字体、自动换行、A4 边距。
        doc.write(
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + escapeHtml(title) + "</title>" +
            "<style>body{font-family:Consolas,Menlo,monospace;font-size:12px;line-height:1.6;color:#111;padding:24px;white-space:pre-wrap;}pre{white-space:pre-wrap;word-break:break-word;}</style>" +
            "</head><body><pre>" + escapeHtml(markdown) + "</pre></body></html>"
        );
        // ↑ 关闭写入流。
        doc.close();
        // ↑ 延迟一点再打印，等待 iframe 完成布局。
        setTimeout(function () {
            // ↑ 聚焦并打印。
            frame.contentWindow.focus();
            // ↑ 调用打印。
            frame.contentWindow.print();
            // ↑ 打印后移除 iframe，避免 DOM 泄漏。
            setTimeout(function () {
                // ↑ 移除。
                frame.remove();
            }, 1200);
        }, 260);
    }

    // ↓ 下载 Markdown：用 Blob + 临时链接，不依赖后端文件系统。
    function downloadMarkdown(title, markdown) {
        // ↑ 创建 Blob。
        const blob = new Blob([markdown], {type: "text/markdown;charset=utf-8"});
        // ↑ 临时 URL。
        const url = URL.createObjectURL(blob);
        // ↑ 创建链接。
        const link = document.createElement("a");
        // ↑ 设置地址。
        link.href = url;
        // ↑ 文件名：标题 + 时间。
        link.download = (title || "fraud-report").replace(/[\\/:*?"<>|]/g, "_") + ".md";
        // ↑ 插入文档。
        document.body.appendChild(link);
        // ↑ 触发下载。
        link.click();
        // ↑ 移除。
        link.remove();
        // ↑ 释放 URL。
        setTimeout(function () {
            URL.revokeObjectURL(url);
        }, 1500);
    }

    // ↓ 金额格式化：千分位 + 两位小数。
    function money(value, currency) {
        // ↑ 数字。
        const num = Number(value || 0);
        // ↑ 返回。
        return num.toLocaleString(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        }) + " " + (currency || "USD");
    }

    /* ------------------------------------------------------------------
       二、Monitor：准实时交易流
       ------------------------------------------------------------------ */
    const MonitorView = {
        // ↓ 组件名。
        name: "FraudMonitor",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、CSV 导入、单批拉取、实时开关 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('fg.monitor') }}</h1>
            <p class="page-sub">{{ t('fg.monitorSub') }}</p>
          </div>
          <div class="page-actions">
            <input ref="fileInput" type="file" accept=".csv,text/csv" style="display:none;" @change="onFile" />
            <button class="btn btn-ghost" @click="pickFile"><Icon name="upload" :size="15" /> {{ t('fg.importCsv') }}</button>
            <button class="btn btn-ghost" :disabled="loading || exhausted" @click="fetchBatch(8)">
              <span v-if="loading" class="btn-spinner"></span>
              <Icon v-else name="refresh" :size="15" />
              <span>{{ t('fg.fetch') }}</span>
            </button>
            <button class="btn" :class="live ? 'btn-danger' : 'btn-primary'" @click="toggleLive">
              <Icon :name="live ? 'x' : 'play'" :size="15" />
              <span>{{ live ? t('fg.stopLive') : t('fg.startLive') }}</span>
            </button>
          </div>
        </div>

        <!-- ↓ 错误横幅：网络或后端错误 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="gap:8px;">
            <span class="badge badge-danger">{{ t('fg.error') }}</span>
            <span class="small">{{ error }}</span>
          </div>
        </div>

        <!-- ↓ 四个统计卡：已载入、高风险、告警、平均风险 -->
        <div class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.loaded') }}</div>
            <div class="stat-value">{{ items.length }}</div>
            <div class="stat-foot">{{ cursor }} / {{ total }} {{ t('fg.ofStream') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.highRisk') }}</div>
            <div class="stat-value" style="color:var(--danger);">{{ highCount }}</div>
            <div class="stat-foot">{{ t('fg.threshold') }} {{ tune.alert_threshold }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.alertsShown') }}</div>
            <div class="stat-value">{{ alertCount }}</div>
            <div class="stat-foot">{{ t('fg.queueHint') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.avgRisk') }}</div>
            <div class="stat-value">{{ avgRisk }}</div>
            <div class="stat-foot">{{ t('fg.avgRiskHint') }}</div>
          </div>
        </div>

        <!-- ↓ 过滤器与随机打分 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('fg.filters') }}</div>
            <span class="badge">{{ filtered.length }} / {{ items.length }}</span>
          </div>
          <div class="card-body">
            <div class="grid grid-4">
              <div class="field">
                <label class="label">{{ t('fg.risk') }}</label>
                <select class="select" v-model="filterBand">
                  <option value="">{{ t('fg.all') }}</option>
                  <option value="high">{{ t('fg.high') }}</option>
                  <option value="medium">{{ t('fg.medium') }}</option>
                  <option value="low">{{ t('fg.low') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('fg.category') }}</label>
                <select class="select" v-model="filterCategory">
                  <option value="">{{ t('fg.all') }}</option>
                  <option v-for="cat in categoryOptions" :key="cat" :value="cat">{{ cat }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('fg.channel') }}</label>
                <select class="select" v-model="filterChannel">
                  <option value="">{{ t('fg.all') }}</option>
                  <option v-for="ch in channelOptions" :key="ch" :value="ch">{{ ch }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('fg.search') }}</label>
                <input class="input" v-model="searchText" :placeholder="t('fg.searchPlaceholder')" />
              </div>
            </div>
            <div class="row between mt-8">
              <span class="hint">{{ t('fg.streamHint') }}</span>
              <button class="btn btn-sm btn-ghost" :disabled="analyzing" @click="analyzeRandom">
                <span v-if="analyzing" class="btn-spinner"></span>
                <Icon v-else name="spark" :size="14" />
                <span>{{ t('fg.randomTx') }}</span>
              </button>
            </div>
          </div>
        </section>

        <!-- ↓ 交易表：点击行打开详情抽屉 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('fg.stream') }}</div>
            <span class="badge badge-accent">{{ t('fg.liveLike') }}</span>
          </div>
          <div class="card-body flush">
            <div v-if="loading && items.length === 0" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="filtered.length === 0" class="empty">
              <div class="empty-icon"><Icon name="activity" /></div>
              <div class="empty-title">{{ t('fg.emptyMonitor') }}</div>
              <div class="empty-text">{{ t('fg.emptyMonitorText') }}</div>
              <button class="btn btn-primary" @click="fetchBatch(10)">{{ t('fg.fetch') }}</button>
            </div>
            <div v-else class="table-wrap" style="max-height:560px;overflow-y:auto;">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('fg.time') }}</th>
                    <th>{{ t('fg.account') }}</th>
                    <th>{{ t('fg.amount') }}</th>
                    <th>{{ t('fg.merchant') }}</th>
                    <th>{{ t('fg.category') }}</th>
                    <th>{{ t('fg.channel') }}</th>
                    <th>{{ t('fg.location') }}</th>
                    <th>{{ t('fg.risk') }}</th>
                    <th>{{ t('fg.alert') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in filtered" :key="item.id" style="cursor:pointer;" @click="openDetail(item)">
                    <td class="faint small nowrap">{{ fmtDate(item.ts) }}</td>
                    <td>
                      <div class="mono small">{{ item.account_id }}</div>
                      <div class="faint small">{{ item.holder }}</div>
                    </td>
                    <td class="mono nowrap">{{ money(item.amount, item.currency) }}</td>
                    <td class="small">{{ item.merchant }}</td>
                    <td><span class="chip">{{ item.category }}</span></td>
                    <td><span class="chip">{{ item.channel }}</span></td>
                    <td class="small">
                      <div>{{ item.city }}</div>
                      <div class="faint">{{ item.country }} · {{ item.device }}</div>
                    </td>
                    <td>
                      <span class="badge" :class="bandClass(item.band.key)">{{ item.risk_score }} · {{ item.band[locale] }}</span>
                    </td>
                    <td>
                      <span v-if="item.is_alert" class="badge" :class="item.alert_status === 'confirmed' ? 'badge-danger' : (item.alert_status === 'false_positive' ? 'badge-success' : 'badge-warning')">
                        {{ statusLabel(item.alert_status || 'open', locale) }}
                      </span>
                      <span v-else class="faint small">—</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 阈值调节 + 导入说明 -->
        <div class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('fg.tuning') }}</div>
              <button class="btn btn-sm btn-primary" :disabled="savingRules" @click="saveRules">
                <span v-if="savingRules" class="btn-spinner"></span>
                <span>{{ t('fg.saveRules') }}</span>
              </button>
            </div>
            <div class="card-body">
              <p class="hint" style="margin-top:0;">{{ t('fg.tuningHint') }}</p>
              <div class="grid grid-2">
                <div class="field">
                  <label class="label">{{ t('fg.largeAmount') }}</label>
                  <input class="input" type="number" v-model.number="tune.large_amount" :min="limits.large_amount.min" :max="limits.large_amount.max" />
                </div>
                <div class="field">
                  <label class="label">{{ t('fg.alertThreshold') }}</label>
                  <input class="input" type="number" v-model.number="tune.alert_threshold" :min="limits.alert_threshold.min" :max="limits.alert_threshold.max" />
                </div>
                <div class="field">
                  <label class="label">{{ t('fg.velocityCount') }}</label>
                  <input class="input" type="number" v-model.number="tune.velocity_count" :min="limits.velocity_count.min" :max="limits.velocity_count.max" />
                </div>
                <div class="field">
                  <label class="label">{{ t('fg.velocityWindow') }}</label>
                  <input class="input" type="number" v-model.number="tune.velocity_window_min" :min="limits.velocity_window_min.min" :max="limits.velocity_window_min.max" />
                </div>
                <div class="field">
                  <label class="label">{{ t('fg.geoJump') }}</label>
                  <input class="input" type="number" v-model.number="tune.geo_jump_km" :min="limits.geo_jump_km.min" :max="limits.geo_jump_km.max" />
                </div>
                <div class="field">
                  <label class="label">{{ t('fg.newAccountDays') }}</label>
                  <input class="input" type="number" v-model.number="tune.new_account_days" :min="limits.new_account_days.min" :max="limits.new_account_days.max" />
                </div>
              </div>
              <div class="hint">{{ t('fg.ruleNote') }}</div>
            </div>
          </section>

          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.csvTitle') }}</div></div>
            <div class="card-body">
              <p class="small muted" style="margin-top:0;">{{ t('fg.csvHint') }}</p>
              <pre class="code" style="max-height:170px;">ts,account_id,amount,currency,merchant,category,channel,city,country,device,account_age_days
2026-12-08T10:00:00Z,ACC-1001,4200.00,USD,FreshMart,retail,online,Hangzhou,CN,iPhone 13,420</pre>
              <div v-if="importInfo" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:10px 12px;">
                  <div class="small">{{ importInfo }}</div>
                </div>
              </div>
              <button class="btn btn-ghost mt-8" @click="pickFile"><Icon name="upload" :size="15" /> {{ t('fg.importCsv') }}</button>
            </div>
          </section>
        </div>

        <!-- ↓ 详情抽屉：风险、原因、雷达图、特征条形图 -->
        <div v-if="drawer" class="modal-mask" @click.self="closeDetail">
          <div class="modal" style="width:min(720px,100%);max-height:94vh;overflow-y:auto;margin-left:auto;margin-right:0;border-radius:18px 0 0 18px;">
            <div class="modal-head">
              <div class="modal-title">{{ t('fg.detailTitle') }} · {{ detailTransaction ? detailTransaction.id : '' }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <div v-else-if="detailError" class="empty">
                <div class="empty-icon"><Icon name="alert" /></div>
                <div class="empty-title">{{ t('fg.error') }}</div>
                <div class="empty-text">{{ detailError }}</div>
              </div>
              <template v-else-if="detail">
                <!-- ↓ 交易摘要 -->
                <div class="grid grid-4">
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('fg.amount') }}</div>
                    <div class="stat-value" style="font-size:19px;">{{ money(detail.transaction.amount, detail.transaction.currency) }}</div>
                  </div>
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('fg.riskScore') }}</div>
                    <div class="stat-value" :style="{ fontSize: '19px', color: detail.analysis.band.color }">{{ detail.analysis.risk_score }}</div>
                  </div>
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('fg.probability') }}</div>
                    <div class="stat-value" style="font-size:19px;">{{ detail.analysis.probability }}%</div>
                  </div>
                  <div class="stat-card card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="stat-label">{{ t('fg.accountAge') }}</div>
                    <div class="stat-value" style="font-size:19px;">{{ detail.transaction.account_age_days }}</div>
                  </div>
                </div>

                <!-- ↓ 风险条与等级 -->
                <div class="row between mt-16">
                  <div>
                    <span class="badge" :class="bandClass(detail.analysis.band.key)">{{ detail.analysis.band[locale] }}</span>
                    <span class="small faint" style="margin-left:8px;">{{ t('fg.threshold') }} {{ detail.analysis.alert_threshold }}</span>
                  </div>
                  <span v-if="detail.analysis.is_alert" class="badge badge-warning">{{ t('fg.inQueue') }}</span>
                  <span v-else class="badge">{{ t('fg.monitorOnly') }}</span>
                </div>
                <div class="bar mt-8"><div class="bar-fill" :style="{ width: detail.analysis.risk_score + '%', background: detail.analysis.band.color }"></div></div>

                <!-- ↓ 交易字段 -->
                <div class="grid grid-2 mt-16">
                  <div class="kv"><span class="faint">{{ t('fg.account') }}</span><span class="mono">{{ detail.transaction.account_id }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.merchant') }}</span><span>{{ detail.transaction.merchant }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.category') }}</span><span>{{ detail.transaction.category }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.channel') }}</span><span>{{ detail.transaction.channel }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.location') }}</span><span>{{ detail.transaction.city }} · {{ detail.transaction.country }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.device') }}</span><span>{{ detail.transaction.device }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.time') }}</span><span>{{ fmtDate(detail.transaction.ts) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('fg.source') }}</span><span>{{ detail.transaction.source }}</span></div>
                </div>

                <!-- ↓ 触发原因 -->
                <div class="card-title mt-16">{{ t('fg.why') }}</div>
                <div v-if="detail.analysis.reasons.length === 0" class="hint">{{ t('fg.noReasons') }}</div>
                <div v-else class="stack mt-8" style="gap:8px;">
                  <div v-for="reason in detail.analysis.reasons" :key="reason.code" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:10px 12px;">
                      <div class="between">
                        <span class="strong small">{{ reason[locale] }}</span>
                        <span class="badge badge-danger">+{{ reason.points }}</span>
                      </div>
                      <div class="small muted mt-8">{{ reason[locale === 'zh' ? 'evidence_zh' : 'evidence_en'] }}</div>
                    </div>
                  </div>
                </div>

                <!-- ↓ 雷达图与特征偏离条形图 -->
                <div class="grid grid-2 mt-16">
                  <div class="card" style="box-shadow:none;">
                    <div class="card-head" style="padding:10px 12px 0;"><div class="card-title" style="font-size:13px;">{{ t('fg.components') }}</div></div>
                    <div class="card-body" style="padding:6px 8px 8px;"><div ref="detailRadar" style="height:240px;"></div></div>
                  </div>
                  <div class="card" style="box-shadow:none;">
                    <div class="card-head" style="padding:10px 12px 0;"><div class="card-title" style="font-size:13px;">{{ t('fg.featureDeviation') }}</div></div>
                    <div class="card-body" style="padding:6px 8px 8px;"><div ref="detailBars" style="height:240px;"></div></div>
                  </div>
                </div>

                <!-- ↓ 模型证据 -->
                <div class="card-title mt-16">{{ t('fg.modelEvidence') }}</div>
                <div class="stack mt-8" style="gap:6px;">
                  <div v-for="note in detail.analysis.model_notes" :key="note.key" class="small muted" style="line-height:1.55;">
                    <span class="badge" style="margin-right:6px;">{{ note.key }}</span>{{ note[locale] || note.en }}
                  </div>
                </div>

                <!-- ↓ 聚类与建议 -->
                <div class="grid grid-2 mt-16">
                  <div class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px;">
                      <div class="stat-label">{{ t('fg.cluster') }}</div>
                      <div class="strong">{{ detail.analysis.cluster.label[locale] }}</div>
                      <div class="small muted mt-8">{{ t('fg.fraudRate') }} {{ (detail.analysis.cluster.fraud_rate * 100).toFixed(1) }}% · {{ t('fg.distance') }} {{ detail.analysis.cluster.distance }}</div>
                    </div>
                  </div>
                  <div class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px;">
                      <div class="stat-label">{{ t('fg.recommendation') }}</div>
                      <div class="small">{{ detail.analysis.action[locale] || detail.analysis.action.en }}</div>
                    </div>
                  </div>
                </div>

                <!-- ↓ 详情底部操作 -->
                <div class="modal-foot" style="padding:16px 0 0;border:none;">
                  <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
                  <button v-if="detail.alert" class="btn btn-primary" @click="goAlerts">
                    <Icon name="alert" :size="15" /> {{ t('fg.openAlert') }}
                  </button>
                </div>
              </template>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],
                loading: false,
                analyzing: false,
                savingRules: false,
                live: false,
                timer: null,
                cursor: 0,
                total: 221,
                exhausted: false,
                error: "",
                filterBand: "",
                filterCategory: "",
                filterChannel: "",
                searchText: "",
                thresholds: {},
                tune: {
                    large_amount: 5000,
                    alert_threshold: 55,
                    velocity_count: 3,
                    velocity_window_min: 10,
                    geo_jump_km: 500,
                    new_account_days: 7
                },
                limits: {
                    large_amount: {min: 500, max: 50000},
                    alert_threshold: {min: 30, max: 90},
                    velocity_count: {min: 2, max: 8},
                    velocity_window_min: {min: 2, max: 60},
                    geo_jump_km: {min: 100, max: 3000},
                    new_account_days: {min: 1, max: 90},
                },
                importInfo: "",
                drawer: false,
                detailLoading: false,
                detailError: "",
                detail: null,
                radarChart: null,
                barChart: null,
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
            filtered() {
                // ↓ 逐项过滤。
                return this.items.filter((item) => {
                    // ↑ 风险等级。
                    if (this.filterBand && item.band.key !== this.filterBand) return false;
                    // ↑ 类别。
                    if (this.filterCategory && item.category !== this.filterCategory) return false;
                    // ↑ 渠道。
                    if (this.filterChannel && item.channel !== this.filterChannel) return false;
                    // ↑ 关键词。
                    if (this.searchText) {
                        // ↑ 统一小写。
                        const needle = this.searchText.toLowerCase();
                        // ↑ 拼接可搜索文本。
                        const haystack = (item.merchant + " " + item.account_id + " " + item.city + " " + item.device + " " + item.holder).toLowerCase();
                        // ↑ 不包含则排除。
                        if (haystack.indexOf(needle) < 0) return false;
                    }
                    // ↑ 保留。
                    return true;
                });
            },
            categoryOptions() {
                // ↓ 去重类别。
                return Array.from(new Set(this.items.map((item) => item.category))).filter(Boolean).sort();
            },
            channelOptions() {
                // ↓ 去重渠道。
                return Array.from(new Set(this.items.map((item) => item.channel))).filter(Boolean).sort();
            },
            highCount() {
                // ↓ 高风险数量。
                return this.items.filter((item) => item.band.key === "high").length;
            },
            alertCount() {
                // ↓ 告警数量。
                return this.items.filter((item) => item.is_alert).length;
            },
            avgRisk() {
                // ↓ 无数据。
                if (!this.items.length) return "0.0";
                // ↑ 平均值。
                const sum = this.items.reduce((acc, item) => acc + Number(item.risk_score || 0), 0);
                // ↑ 保留一位。
                return (sum / this.items.length).toFixed(1);
            },
            detailTransaction() {
                // ↓ 详情中的交易。
                return this.detail ? this.detail.transaction : null;
            },
        },
        // ↓ 监听语言变化：图表文字需要重绘。
        watch: {
            locale() {
                // ↑ 抽屉打开时重绘。
                if (this.drawer && this.detail) {
                    // ↑ 等待 DOM 更新。
                    this.$nextTick(this.renderDetailCharts);
                }
            },
        },
        // ↓ 挂载。
        async mounted() {
            // ↑ 加载规则阈值。
            await this.loadRules();
            // ↑ 载入已有交易。
            await this.loadExisting();
            // ↑ 若为空则自动拉取一批，保证首屏有内容。
            if (this.items.length === 0) {
                // ↑ 拉取 10 条。
                await this.fetchBatch(10);
            }
        },
        // ↓ 卸载：清理定时器与图表。
        beforeUnmount() {
            // ↑ 停止实时。
            this.stopTimer();
            // ↑ 销毁雷达图。
            if (this.radarChart) {
                this.radarChart.dispose();
                this.radarChart = null;
            }
            // ↑ 销毁条形图。
            if (this.barChart) {
                this.barChart.dispose();
                this.barChart = null;
            }
        },
        // ↓ 方法。
        methods: {
            // ↓ 暴露辅助函数给模板。
            bandClass: bandClass,
            statusLabel: statusLabel,
            money: money,
            // ↓ 日期格式化。
            fmtDate(value) {
                // ↑ 复用平台。
                return window.AIP.fmtDate(value);
            },
            // ↓ 读取规则与阈值。
            async loadRules() {
                // ↑ try 包裹。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.get("/api/domain/rules");
                    // ↑ 保存阈值。
                    this.thresholds = data.thresholds || {};
                    // ↑ 复制到表单。
                    this.tune = Object.assign({}, this.tune, data.thresholds || {});
                    // ↑ 保存范围。
                    if (data.limits) this.limits = Object.assign({}, this.limits, data.limits);
                } catch (err) {
                    // ↑ 错误提示。
                    this.error = err.message;
                }
            },
            // ↓ 载入数据库中已有的交易。
            async loadExisting() {
                // ↑ 防重复。
                if (this.loading) return;
                // ↑ 标记。
                this.loading = true;
                // ↑ 清空错误。
                this.error = "";
                // ↑ try。
                try {
                    // ↑ 请求最多 300 条。
                    const data = await window.AIP.api.get("/api/domain/transactions?limit=300");
                    // ↑ 保存。
                    this.items = data.items || [];
                    // ↑ 更新阈值。
                    if (data.thresholds) this.tune = Object.assign({}, this.tune, data.thresholds);
                    // ↑ 如果已有交易，游标至少为条数（只用于显示）。
                    this.cursor = Math.max(this.cursor, this.items.length);
                } catch (err) {
                    // ↑ 错误。
                    this.error = err.message;
                } finally {
                    // ↑ 结束。
                    this.loading = false;
                }
            },
            // ↓ 拉取下一批。
            async fetchBatch(count) {
                // ↑ 防重复。
                if (this.loading) return;
                // ↑ 已耗尽。
                if (this.exhausted) {
                    // ↑ 提示并停止实时。
                    window.AIP.toast(this.t("fg.streamEnd"), "info");
                    // ↑ 停止。
                    this.stopLive();
                    // ↑ 返回。
                    return;
                }
                // ↑ 标记。
                this.loading = true;
                // ↑ 清错。
                this.error = "";
                // ↑ try。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.post("/api/domain/stream", {batch: count || 8});
                    // ↑ 新条目倒序后放到最上面（最新在顶部）。
                    const incoming = (data.items || []).slice().reverse();
                    // ↑ 合并。
                    this.items = incoming.concat(this.items);
                    // ↑ 游标。
                    this.cursor = data.cursor || this.cursor;
                    // ↑ 总数。
                    this.total = data.total || this.total;
                    // ↑ 是否耗尽。
                    this.exhausted = !!data.exhausted;
                    // ↑ 更新阈值。
                    if (data.thresholds) this.thresholds = data.thresholds;
                    // ↑ 新增告警提示。
                    if (data.alerts_created) {
                        // ↑ 提示。
                        window.AIP.toast(this.t("fg.newAlerts") + " " + data.alerts_created, "info");
                    }
                    // ↑ 耗尽处理。
                    if (this.exhausted) {
                        // ↑ 停止。
                        this.stopLive();
                    }
                } catch (err) {
                    // ↑ 错误。
                    this.error = err.message;
                    // ↑ 提示。
                    window.AIP.toast(err.message, "error");
                    // ↑ 停止实时，避免刷屏。
                    this.stopLive();
                } finally {
                    // ↑ 结束。
                    this.loading = false;
                }
            },
            // ↓ 开始/停止实时。
            toggleLive() {
                // ↑ 已开启则停止。
                if (this.live) {
                    // ↑ 停止。
                    this.stopLive();
                    // ↑ 返回。
                    return;
                }
                // ↑ 标记。
                this.live = true;
                // ↑ 每 4 秒拉一批 6 条。
                this.timer = setInterval(() => this.fetchBatch(6), 4000);
            },
            // ↓ 停止实时。
            stopLive() {
                // ↑ 标记。
                this.live = false;
                // ↑ 清定时器。
                this.stopTimer();
            },
            // ↓ 清理定时器。
            stopTimer() {
                // ↑ 存在则清除。
                if (this.timer) {
                    // ↑ 清除。
                    clearInterval(this.timer);
                    // ↑ 置空。
                    this.timer = null;
                }
            },
            // ↓ 打开文件选择。
            pickFile() {
                // ↑ 触发隐藏 input。
                if (this.$refs.fileInput) this.$refs.fileInput.click();
            },
            // ↓ 读取 CSV 并上传。
            async onFile(event) {
                // ↑ 文件。
                const file = event.target.files && event.target.files[0];
                // ↑ 没有文件。
                if (!file) return;
                // ↑ 读取文本。
                const text = await file.text();
                // ↑ try。
                try {
                    // ↑ 请求导入。
                    const data = await window.AIP.api.post("/api/domain/import", {csv: text});
                    // ↑ 摘要。
                    this.importInfo = this.t("fg.imported") + " " + data.imported + " · " + this.t("fg.newAlerts") + " " + data.alerts;
                    // ↑ 提示。
                    window.AIP.toast(this.t("fg.imported") + " " + data.imported, "success");
                    // ↑ 刷新列表。
                    await this.loadExisting();
                } catch (err) {
                    // ↑ 错误。
                    this.importInfo = err.message;
                    // ↑ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↑ 清空 input，允许重复选择同一文件。
                    event.target.value = "";
                }
            },
            // ↓ 随机打分一条交易。
            async analyzeRandom() {
                // ↑ 防重复。
                if (this.analyzing) return;
                // ↑ 标记。
                this.analyzing = true;
                // ↑ try。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.post("/api/domain/analyze", {random: true});
                    // ↑ 提示。
                    window.AIP.toast(this.t("fg.scored"), "success");
                    // ↑ 刷新列表。
                    await this.loadExisting();
                    // ↑ 打开详情。
                    this.openDetail({id: data.transaction_id, alert_id: data.alert_id});
                } catch (err) {
                    // ↑ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↑ 结束。
                    this.analyzing = false;
                }
            },
            // ↓ 打开详情。
            async openDetail(item) {
                // ↑ 无 ID。
                if (!item || !item.id) return;
                // ↑ 打开抽屉。
                this.drawer = true;
                // ↑ 加载中。
                this.detailLoading = true;
                // ↑ 清错。
                this.detailError = "";
                // ↑ 清空旧数据。
                this.detail = null;
                // ↑ try。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.get("/api/domain/transactions/" + item.id);
                    // ↑ 保存。
                    this.detail = data;
                    // ↑ 等待渲染后画图。
                    this.$nextTick(this.renderDetailCharts);
                } catch (err) {
                    // ↑ 错误。
                    this.detailError = err.message;
                } finally {
                    // ↑ 结束。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                // ↑ 关闭。
                this.drawer = false;
                // ↑ 清数据。
                this.detail = null;
                // ↑ 销毁雷达图。
                if (this.radarChart) {
                    this.radarChart.dispose();
                    this.radarChart = null;
                }
                // ↑ 销毁条形图。
                if (this.barChart) {
                    this.barChart.dispose();
                    this.barChart = null;
                }
            },
            // ↓ 跳转到告警页。
            goAlerts() {
                // ↑ 关闭抽屉。
                this.closeDetail();
                // ↑ 导航。
                window.AIP.go("alerts");
            },
            // ↓ 保存阈值。
            async saveRules() {
                // ↑ 防重复。
                if (this.savingRules) return;
                // ↑ 标记。
                this.savingRules = true;
                // ↑ try。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.post("/api/domain/rules", {thresholds: this.tune});
                    // ↑ 保存返回。
                    this.thresholds = data.thresholds || this.tune;
                    // ↑ 同步表单。
                    this.tune = Object.assign({}, this.tune, data.thresholds || {});
                    // ↑ 提示。
                    window.AIP.toast(this.t("fg.rulesSaved"), "success");
                } catch (err) {
                    // ↑ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↑ 结束。
                    this.savingRules = false;
                }
            },
            // ↓ 绘制详情图表。
            renderDetailCharts() {
                // ↑ 没有详情则返回。
                if (!this.detail || !this.detail.analysis) return;
                // ↑ 分析。
                const analysis = this.detail.analysis;
                // ↑ 语言。
                const locale = this.locale;
                // ↓ 雷达图：五路模型得分。
                if (this.$refs.detailRadar) {
                    // ↑ 维度。
                    const indicators = analysis.components.map((comp) => ({
                        name: comp.label[locale] || comp.label.en,
                        max: 100,
                    }));
                    // ↑ 数据。
                    const values = analysis.components.map((comp) => Number(comp.score || 0));
                    // ↑ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {},
                        radar: {
                            indicator: indicators,
                            radius: "62%",
                            axisName: {fontSize: 10, color: "#64748b"},
                            splitLine: {lineStyle: {color: "#e2e8f0"}},
                            splitArea: {areaStyle: {color: ["transparent", "rgba(148,163,184,0.06)"]}},
                        },
                        series: [{
                            type: "radar",
                            data: [{
                                value: values,
                                name: this.t("fg.components"),
                                areaStyle: {opacity: 0.22, color: window.AIP.accent()},
                                lineStyle: {color: window.AIP.accent(), width: 2},
                                itemStyle: {color: window.AIP.accent()},
                            }],
                        }],
                    };
                    // ↑ 销毁旧图。
                    if (this.radarChart) this.radarChart.dispose();
                    // ↑ 创建。
                    this.radarChart = window.AIP.chart(this.$refs.detailRadar, option);
                }
                // ↓ 条形图：特征 z 分数，正=异常偏高，负=偏低。
                if (this.$refs.detailBars) {
                    // ↑ 取前 10 个偏离最大的特征，避免拥挤。
                    const rows = analysis.features.slice().sort((a, b) => Math.abs(b.z) - Math.abs(a.z)).slice(0, 10).reverse();
                    // ↑ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        grid: {left: 118, right: 16, top: 10, bottom: 20},
                        tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                        xAxis: {
                            type: "value",
                            axisLabel: {fontSize: 9, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        yAxis: {
                            type: "category",
                            data: rows.map((row) => row.label[locale] || row.label.en),
                            axisLabel: {fontSize: 9, color: "#64748b"},
                            axisTick: {show: false},
                            axisLine: {show: false},
                        },
                        series: [{
                            type: "bar",
                            data: rows.map((row) => ({
                                value: row.z,
                                itemStyle: {color: row.z >= 0 ? "#DC2626" : "#0F766E", borderRadius: 3},
                            })),
                            barWidth: 10,
                        }],
                    };
                    // ↑ 销毁旧图。
                    if (this.barChart) this.barChart.dispose();
                    // ↑ 创建。
                    this.barChart = window.AIP.chart(this.$refs.detailBars, option);
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、Alerts：告警队列与复核
       ------------------------------------------------------------------ */
    const AlertsView = {
        // ↓ 组件名。
        name: "FraudAlerts",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('fg.alerts') }}</h1>
            <p class="page-sub">{{ t('fg.alertsSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误横幅 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="gap:8px;"><span class="badge badge-danger">{{ t('fg.error') }}</span><span class="small">{{ error }}</span></div>
        </div>

        <!-- ↓ 状态统计 -->
        <div class="grid grid-3">
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.open') }}</div>
            <div class="stat-value" style="color:var(--warning);">{{ summary.open }}</div>
            <div class="stat-foot">{{ t('fg.openHint') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.confirmed') }}</div>
            <div class="stat-value" style="color:var(--danger);">{{ summary.confirmed }}</div>
            <div class="stat-foot">{{ t('fg.confirmedHint') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.falsePositive') }}</div>
            <div class="stat-value" style="color:var(--success);">{{ summary.false_positive }}</div>
            <div class="stat-foot">{{ t('fg.fpHint') }}</div>
          </div>
        </div>

        <!-- ↓ 状态过滤器 -->
        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('fg.queue') }}</div>
            <div class="row">
              <button class="chip" :class="statusFilter === '' ? 'badge-accent' : ''" @click="setStatus('')">{{ t('fg.all') }}</button>
              <button class="chip" :class="statusFilter === 'open' ? 'badge-accent' : ''" @click="setStatus('open')">{{ t('fg.open') }}</button>
              <button class="chip" :class="statusFilter === 'confirmed' ? 'badge-accent' : ''" @click="setStatus('confirmed')">{{ t('fg.confirmed') }}</button>
              <button class="chip" :class="statusFilter === 'false_positive' ? 'badge-accent' : ''" @click="setStatus('false_positive')">{{ t('fg.falsePositive') }}</button>
            </div>
          </div>
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="empty">
              <div class="empty-icon"><Icon name="shield" /></div>
              <div class="empty-title">{{ t('fg.noAlerts') }}</div>
              <div class="empty-text">{{ t('fg.noAlertsText') }}</div>
            </div>
            <div v-else class="table-wrap" style="max-height:560px;overflow-y:auto;">
              <table class="table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>{{ t('fg.time') }}</th>
                    <th>{{ t('fg.account') }}</th>
                    <th>{{ t('fg.amount') }}</th>
                    <th>{{ t('fg.merchant') }}</th>
                    <th>{{ t('fg.risk') }}</th>
                    <th>{{ t('fg.reasons') }}</th>
                    <th>{{ t('fg.status') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in items" :key="item.id">
                    <td class="mono small">{{ item.id }}</td>
                    <td class="faint small nowrap">{{ fmtDate(item.ts) }}</td>
                    <td class="mono small">{{ item.account_id }}</td>
                    <td class="mono nowrap">{{ money(item.amount, item.currency) }}</td>
                    <td class="small">
                      <div>{{ item.merchant }}</div>
                      <div class="faint">{{ item.category }} · {{ item.channel }}</div>
                    </td>
                    <td><span class="badge" :class="bandClass(item.band.key)">{{ item.risk_score }}</span></td>
                    <td class="small faint">{{ item.top_reasons && item.top_reasons.length ? item.top_reasons[0][locale] : '—' }}</td>
                    <td><span class="badge" :class="statusClass(item.status)">{{ statusLabel(item.status, locale) }}</span></td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(item)">{{ t('fg.review') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="report(item)">{{ t('fg.report') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- ↓ 详情与复核弹窗 -->
        <div v-if="detail" class="modal-mask" @click.self="closeDetail">
          <div class="modal wide">
            <div class="modal-head">
              <div class="modal-title">{{ t('fg.alertDetail') }} #{{ detail.alert.id }} · {{ detail.alert.risk_score }}</div>
              <button class="icon-btn" @click="closeDetail"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div v-if="detailLoading" class="table-empty">{{ t('common.loading') }}</div>
              <template v-else>
                <div class="grid grid-2">
                  <div>
                    <!-- ↓ 交易摘要 -->
                    <div class="grid grid-2">
                      <div class="kv"><span class="faint">{{ t('fg.account') }}</span><span class="mono">{{ detail.transaction.account_id }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.amount') }}</span><span class="mono">{{ money(detail.transaction.amount, detail.transaction.currency) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.merchant') }}</span><span>{{ detail.transaction.merchant }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.category') }}</span><span>{{ detail.transaction.category }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.channel') }}</span><span>{{ detail.transaction.channel }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.location') }}</span><span>{{ detail.transaction.city }} · {{ detail.transaction.country }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.device') }}</span><span>{{ detail.transaction.device }}</span></div>
                      <div class="kv"><span class="faint">{{ t('fg.accountAge') }}</span><span>{{ detail.transaction.account_age_days }}</span></div>
                    </div>
                    <!-- ↓ 风险与原因 -->
                    <div class="row between mt-16">
                      <span class="badge" :class="bandClass(detail.alert.band.key)">{{ detail.alert.band[locale] }} · {{ detail.alert.risk_score }}</span>
                      <span class="badge" :class="statusClass(detail.alert.status)">{{ statusLabel(detail.alert.status, locale) }}</span>
                    </div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: detail.alert.risk_score + '%', background: detail.alert.band.color }"></div></div>
                    <div class="card-title mt-16">{{ t('fg.why') }}</div>
                    <div class="stack mt-8" style="gap:6px;">
                      <div v-for="reason in detail.alert.reasons" :key="reason.code" class="small">
                        <span class="badge badge-danger">+{{ reason.points }}</span>
                        <span class="strong" style="margin-left:6px;">{{ reason[locale] }}</span>
                        <div class="muted">{{ reason[locale === 'zh' ? 'evidence_zh' : 'evidence_en'] }}</div>
                      </div>
                    </div>
                  </div>
                  <div>
                    <!-- ↓ 模型证据 -->
                    <div class="card-title">{{ t('fg.modelEvidence') }}</div>
                    <div class="stack mt-8" style="gap:6px;max-height:260px;overflow-y:auto;">
                      <div v-for="note in detail.analysis.model_notes" :key="note.key" class="small muted" style="line-height:1.5;">
                        <span class="badge" style="margin-right:6px;">{{ note.key }}</span>{{ note[locale] || note.en }}
                      </div>
                    </div>
                    <!-- ↓ 复核备注 -->
                    <div class="field mt-16">
                      <label class="label">{{ t('fg.note') }}</label>
                      <textarea class="textarea" rows="5" v-model="reviewNote" :placeholder="t('fg.notePlaceholder')"></textarea>
                    </div>
                    <div class="row" style="gap:8px;flex-wrap:wrap;">
                      <button class="btn btn-sm btn-ghost" :disabled="reviewBusy" @click="submitReview('false_positive')">
                        <Icon name="check" :size="14" /> {{ t('fg.markFalse') }}
                      </button>
                      <button class="btn btn-sm btn-danger" :disabled="reviewBusy" @click="submitReview('confirmed')">
                        <Icon name="alert" :size="14" /> {{ t('fg.markConfirmed') }}
                      </button>
                      <button class="btn btn-sm btn-primary" @click="report(detail.alert)">
                        <Icon name="file" :size="14" /> {{ t('fg.report') }}
                      </button>
                    </div>
                    <!-- ↓ 复核历史 -->
                    <div class="card-title mt-16">{{ t('fg.history') }}</div>
                    <div v-if="detail.reviews.length === 0" class="hint">{{ t('fg.noReviews') }}</div>
                    <div v-else class="stack" style="gap:6px;max-height:180px;overflow-y:auto;">
                      <div v-for="review in detail.reviews" :key="review.id" class="small">
                        <span class="badge" :class="statusClass(review.verdict)">{{ statusLabel(review.verdict, locale) }}</span>
                        <span class="faint" style="margin-left:6px;">{{ fmtDate(review.created_at) }}</span>
                        <div class="muted">{{ review.note || '—' }}</div>
                      </div>
                    </div>
                  </div>
                </div>
              </template>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeDetail">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>

        <!-- ↓ 报告弹窗 -->
        <div v-if="reportData" class="modal-mask" @click.self="closeReport">
          <div class="modal wide">
            <div class="modal-head">
              <div class="modal-title">{{ reportData.title }}</div>
              <button class="icon-btn" @click="closeReport"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <pre class="code" style="white-space:pre-wrap;max-height:62vh;overflow-y:auto;">{{ reportData.markdown }}</pre>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="closeReport">{{ t('common.close') }}</button>
              <button class="btn btn-ghost" @click="downloadReport"><Icon name="download" :size="15" /> {{ t('fg.download') }}</button>
              <button class="btn btn-primary" @click="printReport"><Icon name="file" :size="15" /> {{ t('fg.print') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                items: [],
                summary: {open: 0, false_positive: 0, confirmed: 0},
                statusFilter: "",
                loading: false,
                error: "",
                detail: null,
                detailLoading: false,
                reviewNote: "",
                reviewBusy: false,
                reportData: null,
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
            this.load();
        },
        // ↓ 方法。
        methods: {
            bandClass: bandClass,
            statusClass: statusClass,
            statusLabel: statusLabel,
            money: money,
            fmtDate(value) {
                // ↓ 日期。
                return window.AIP.fmtDate(value);
            },
            // ↓ 加载告警。
            async load() {
                // ↑ 标记。
                this.loading = true;
                // ↑ 清错。
                this.error = "";
                // ↑ try。
                try {
                    // ↑ 拼接状态参数。
                    const suffix = this.statusFilter ? "?status=" + encodeURIComponent(this.statusFilter) : "";
                    // ↑ 请求。
                    const data = await window.AIP.api.get("/api/domain/alerts" + suffix);
                    // ↑ 保存。
                    this.items = data.items || [];
                    // ↑ 汇总。
                    this.summary = data.summary || this.summary;
                } catch (err) {
                    // ↑ 错误。
                    this.error = err.message;
                } finally {
                    // ↑ 结束。
                    this.loading = false;
                }
            },
            // ↓ 切换状态过滤。
            setStatus(status) {
                // ↑ 保存。
                this.statusFilter = status;
                // ↑ 重新加载。
                this.load();
            },
            // ↓ 打开详情。
            async open(item) {
                // ↑ 标记加载。
                this.detailLoading = true;
                // ↑ 先占位，让弹窗立即出现。
                this.detail = {alert: item, transaction: {}, analysis: {model_notes: [], reasons: []}, reviews: []};
                // ↑ 清空备注。
                this.reviewNote = "";
                // ↑ try。
                try {
                    // ↑ 请求详情。
                    const data = await window.AIP.api.get("/api/domain/alerts/" + item.id);
                    // ↑ 保存。
                    this.detail = data;
                    // ↑ 用最近一条备注填充输入框。
                    if (data.reviews && data.reviews.length) this.reviewNote = data.reviews[0].note || "";
                } catch (err) {
                    // ↑ 提示。
                    window.AIP.toast(err.message, "error");
                    // ↑ 关闭。
                    this.detail = null;
                } finally {
                    // ↑ 结束。
                    this.detailLoading = false;
                }
            },
            // ↓ 关闭详情。
            closeDetail() {
                // ↑ 清空。
                this.detail = null;
            },
            // ↓ 提交复核。
            async submitReview(verdict) {
                // ↑ 防重复。
                if (!this.detail || this.reviewBusy) return;
                // ↑ 标记。
                this.reviewBusy = true;
                // ↑ try。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.post("/api/domain/alerts/" + this.detail.alert.id + "/review", {
                        verdict: verdict,
                        note: this.reviewNote,
                    });
                    // ↑ 更新本地状态。
                    this.detail.alert.status = data.status;
                    // ↑ 提示。
                    window.AIP.toast(this.t("fg.reviewSaved"), "success");
                    // ↑ 重新加载详情（带复核历史）。
                    await this.open(this.detail.alert);
                    // ↑ 刷新队列。
                    await this.load();
                } catch (err) {
                    // ↑ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↑ 结束。
                    this.reviewBusy = false;
                }
            },
            // ↓ 生成报告。
            async report(item) {
                // ↑ 无 ID。
                if (!item || !item.id) return;
                // ↑ try。
                try {
                    // ↑ 请求（语言跟随界面）。
                    const data = await window.AIP.api.get("/api/domain/report?alert_id=" + item.id + "&locale=" + this.locale);
                    // ↑ 保存。
                    this.reportData = data;
                } catch (err) {
                    // ↑ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭报告。
            closeReport() {
                // ↑ 清空。
                this.reportData = null;
            },
            // ↓ 打印报告。
            printReport() {
                // ↑ 没有数据。
                if (!this.reportData) return;
                // ↑ 调用打印。
                printMarkdown(this.reportData.title, this.reportData.markdown);
            },
            // ↓ 下载报告。
            downloadReport() {
                // ↑ 没有数据。
                if (!this.reportData) return;
                // ↑ 下载。
                downloadMarkdown(this.reportData.title, this.reportData.markdown);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、Analytics：统计与图表
       ------------------------------------------------------------------ */
    const AnalyticsView = {
        // ↓ 组件名。
        name: "FraudAnalytics",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('fg.analytics') }}</h1>
            <p class="page-sub">{{ t('fg.analyticsSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 错误 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body row" style="gap:8px;"><span class="badge badge-danger">{{ t('fg.error') }}</span><span class="small">{{ error }}</span></div>
        </div>

        <!-- ↓ KPI -->
        <div class="grid grid-4" v-if="stats">
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.totalTx') }}</div>
            <div class="stat-value">{{ stats.totals.transactions }}</div>
            <div class="stat-foot">{{ stats.totals.seed_total }} {{ t('fg.inSeed') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.totalAlerts') }}</div>
            <div class="stat-value">{{ stats.totals.alerts }}</div>
            <div class="stat-foot">{{ t('fg.alertRate') }} {{ (stats.totals.alert_rate * 100).toFixed(1) }}%</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.highRisk') }}</div>
            <div class="stat-value" style="color:var(--danger);">{{ stats.totals.high_risk }}</div>
            <div class="stat-foot">{{ t('fg.avgRisk') }} {{ stats.totals.avg_risk }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('fg.f1') }}</div>
            <div class="stat-value">{{ ((stats.model && stats.model.f1) || 0).toFixed(3) }}</div>
            <div class="stat-foot">{{ t('fg.precision') }} {{ ((stats.model && stats.model.precision) || 0).toFixed(3) }} · {{ t('fg.recall') }} {{ ((stats.model && stats.model.recall) || 0).toFixed(3) }}</div>
          </div>
        </div>

        <!-- ↓ 无数据 -->
        <div v-if="!loading && stats && stats.totals.transactions === 0" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="chart" /></div>
            <div class="empty-title">{{ t('fg.noData') }}</div>
            <div class="empty-text">{{ t('fg.noDataText') }}</div>
          </div>
        </div>

        <!-- ↓ 风险分布 + 商户类别 -->
        <div class="grid grid-2 mt-16" v-if="stats && stats.totals.transactions > 0">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.riskDistribution') }}</div></div>
            <div class="card-body"><div ref="riskChart" class="chart"></div></div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.byCategory') }}</div></div>
            <div class="card-body"><div ref="categoryChart" class="chart"></div></div>
          </section>
        </div>

        <!-- ↓ 小时×星期热力图 -->
        <section class="card mt-16" v-if="stats && stats.totals.transactions > 0">
          <div class="card-head">
            <div class="card-title">{{ t('fg.hourHeatmap') }}</div>
            <span class="badge">{{ t('fg.heatHint') }}</span>
          </div>
          <div class="card-body"><div ref="heatChart" class="chart lg"></div></div>
        </section>

        <!-- ↓ 模型指标 + 渠道/商户 -->
        <div class="grid grid-2 mt-16" v-if="stats">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.modelMetrics') }}</div></div>
            <div class="card-body"><div ref="metricsChart" class="chart"></div></div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.byChannel') }}</div></div>
            <div class="card-body">
              <div v-for="row in stats.by_channel" :key="row.channel" class="row between" style="padding:6px 0;border-bottom:1px solid var(--line);">
                <span class="chip">{{ row.channel }}</span>
                <span class="mono small">{{ row.count }}</span>
              </div>
              <div class="card-title mt-16">{{ t('fg.topMerchants') }}</div>
              <div v-for="row in stats.merchants.slice(0, 6)" :key="row.merchant" class="row between" style="padding:5px 0;">
                <span class="small">{{ row.merchant }}</span>
                <span class="small faint">{{ row.count }} · {{ row.avg_risk }}</span>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP,
                stats: null,
                model: null,
                loading: false,
                error: "",
                charts: {},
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
        // ↓ 监听语言变化以重绘。
        watch: {
            locale() {
                // ↑ 重绘。
                this.$nextTick(this.renderCharts);
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↑ 加载。
            this.load();
        },
        // ↓ 卸载清理。
        beforeUnmount() {
            // ↑ 遍历图表。
            Object.keys(this.charts).forEach((key) => {
                // ↑ 存在则销毁。
                if (this.charts[key]) this.charts[key].dispose();
            });
            // ↑ 清空。
            this.charts = {};
        },
        // ↓ 方法。
        methods: {
            // ↓ 加载统计与模型。
            async load() {
                // ↑ 标记。
                this.loading = true;
                // ↑ 清错。
                this.error = "";
                // ↑ try。
                try {
                    // ↑ 并发请求。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/stats"),
                        window.AIP.api.get("/api/domain/model"),
                    ]);
                    // ↑ 保存。
                    this.stats = results[0];
                    // ↑ 模型。
                    this.model = results[1];
                    // ↑ 等待 DOM 后画图。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↑ 错误。
                    this.error = err.message;
                } finally {
                    // ↑ 结束。
                    this.loading = false;
                }
            },
            // ↓ 绘制全部图表。
            renderCharts() {
                // ↑ 无数据则返回。
                if (!this.stats || this.stats.totals.transactions === 0) return;
                // ↑ 语言。
                const locale = this.locale;
                // ↓ 风险分布。
                if (this.$refs.riskChart) {
                    // ↑ 数据。
                    const rows = this.stats.risk_distribution || [];
                    // ↑ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        grid: {left: 40, right: 16, top: 20, bottom: 28},
                        tooltip: {trigger: "axis"},
                        xAxis: {
                            type: "category",
                            data: rows.map((row) => row.label),
                            axisLabel: {fontSize: 10, color: "#64748b"}
                        },
                        yAxis: {
                            type: "value",
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        series: [{
                            type: "bar",
                            data: rows.map((row, index) => ({
                                value: row.count,
                                itemStyle: {
                                    color: index >= 3 ? "#DC2626" : (index === 2 ? "#D97706" : "#0F766E"),
                                    borderRadius: [4, 4, 0, 0]
                                },
                            })),
                            barWidth: "48%",
                        }],
                    };
                    // ↑ 销毁旧图。
                    if (this.charts.risk) this.charts.risk.dispose();
                    // ↑ 创建。
                    this.charts.risk = window.AIP.chart(this.$refs.riskChart, option);
                }
                // ↓ 商户类别。
                if (this.$refs.categoryChart) {
                    // ↑ 取前 10。
                    const rows = (this.stats.by_category || []).slice(0, 10).reverse();
                    // ↑ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        grid: {left: 96, right: 22, top: 12, bottom: 24},
                        tooltip: {trigger: "axis", axisPointer: {type: "shadow"}},
                        xAxis: {
                            type: "value",
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        yAxis: {
                            type: "category",
                            data: rows.map((row) => row.category),
                            axisLabel: {fontSize: 10, color: "#64748b"},
                            axisTick: {show: false},
                            axisLine: {show: false}
                        },
                        series: [{
                            type: "bar",
                            data: rows.map((row) => ({
                                value: row.count,
                                itemStyle: {color: window.AIP.accent(), borderRadius: 3}
                            })),
                            barWidth: 11,
                        }],
                    };
                    // ↑ 销毁。
                    if (this.charts.category) this.charts.category.dispose();
                    // ↑ 创建。
                    this.charts.category = window.AIP.chart(this.$refs.categoryChart, option);
                }
                // ↓ 热力图。
                if (this.$refs.heatChart && this.stats.heatmap) {
                    // ↑ 小时标签。
                    const hours = this.stats.heatmap.hours.map((hour) => (hour < 10 ? "0" + hour : String(hour)));
                    // ↑ 星期标签。
                    const weekdays = this.stats.heatmap.weekdays;
                    // ↑ 最大值。
                    const values = this.stats.heatmap.data.map((row) => row[2]);
                    // ↑ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        tooltip: {
                            position: "top",
                            formatter: (params) => (params.value[1] + " " + params.value[0] + ":00 · " + params.value[2]),
                        },
                        grid: {left: 50, right: 20, top: 16, bottom: 46},
                        xAxis: {
                            type: "category",
                            data: hours,
                            splitArea: {show: true},
                            axisLabel: {fontSize: 9, color: "#64748b"}
                        },
                        yAxis: {
                            type: "category",
                            data: weekdays,
                            splitArea: {show: true},
                            axisLabel: {fontSize: 10, color: "#64748b"}
                        },
                        visualMap: {
                            min: 0,
                            max: Math.max(1, Math.max.apply(null, values)),
                            calculable: true,
                            orient: "horizontal",
                            left: "center",
                            bottom: 0,
                            itemHeight: 80,
                            textStyle: {fontSize: 9, color: "#64748b"},
                            inRange: {color: ["#E6FFFA", "#99F6E4", "#2DD4BF", "#0F766E", "#134E4A"]},
                        },
                        series: [{
                            type: "heatmap",
                            data: this.stats.heatmap.data,
                            label: {show: false},
                            emphasis: {itemStyle: {shadowBlur: 6, shadowColor: "rgba(0,0,0,0.3)"}},
                        }],
                    };
                    // ↑ 销毁。
                    if (this.charts.heat) this.charts.heat.dispose();
                    // ↑ 创建。
                    this.charts.heat = window.AIP.chart(this.$refs.heatChart, option);
                }
                // ↓ 模型指标。
                if (this.$refs.metricsChart && this.model) {
                    // ↑ 指标。
                    const metrics = this.model.metrics || {};
                    // ↑ 模型顺序。
                    const keys = ["fusion", "adaboost", "lda", "autoencoder", "rules"];
                    // ↑ 名称。
                    const names = keys.map((key) => key);
                    // ↑ 系列。
                    const series = [
                        {name: this.t("fg.precision"), key: "precision", color: "#0F766E"},
                        {name: this.t("fg.recall"), key: "recall", color: "#2563EB"},
                        {name: this.t("fg.f1"), key: "f1", color: "#D97706"},
                    ];
                    // ↑ 配置。
                    const option = {
                        backgroundColor: "transparent",
                        grid: {left: 44, right: 16, top: 30, bottom: 30},
                        tooltip: {trigger: "axis"},
                        legend: {top: 0, textStyle: {fontSize: 10, color: "#64748b"}},
                        xAxis: {type: "category", data: names, axisLabel: {fontSize: 10, color: "#64748b"}},
                        yAxis: {
                            type: "value",
                            min: 0,
                            max: 1,
                            axisLabel: {fontSize: 9, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "#eef2f7"}}
                        },
                        series: series.map((item) => ({
                            name: item.name,
                            type: "bar",
                            barWidth: 10,
                            itemStyle: {color: item.color, borderRadius: [3, 3, 0, 0]},
                            data: keys.map((key) => Number((metrics[key] || {})[item.key] || 0)),
                        })),
                    };
                    // ↑ 销毁。
                    if (this.charts.metrics) this.charts.metrics.dispose();
                    // ↑ 创建。
                    this.charts.metrics = window.AIP.chart(this.$refs.metricsChart, option);
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、Method / About：方法与局限
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "FraudMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('fg.method') }}</h1>
            <p class="page-sub">{{ t('fg.methodSub') }}</p>
          </div>
          <span class="badge badge-accent">{{ t('fg.offline') }}</span>
        </div>

        <!-- ↓ 流水线 -->
        <section class="card">
          <div class="card-head"><div class="card-title">{{ t('fg.pipeline') }}</div></div>
          <div class="card-body">
            <div class="grid grid-4">
              <div class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body">
                  <div class="stat-label">{{ t('fg.step1Title') }}</div>
                  <div class="small muted mt-8">{{ t('fg.step1Text') }}</div>
                </div>
              </div>
              <div class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body">
                  <div class="stat-label">{{ t('fg.step2Title') }}</div>
                  <div class="small muted mt-8">{{ t('fg.step2Text') }}</div>
                </div>
              </div>
              <div class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body">
                  <div class="stat-label">{{ t('fg.step3Title') }}</div>
                  <div class="small muted mt-8">{{ t('fg.step3Text') }}</div>
                </div>
              </div>
              <div class="card" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body">
                  <div class="stat-label">{{ t('fg.step4Title') }}</div>
                  <div class="small muted mt-8">{{ t('fg.step4Text') }}</div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 算法说明 -->
        <div class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.algorithms') }}</div></div>
            <div class="card-body">
              <div class="kv"><span class="strong">AdaBoost</span><span class="small muted">{{ t('fg.adaText') }}</span></div>
              <div class="kv"><span class="strong">LDA</span><span class="small muted">{{ t('fg.ldaText') }}</span></div>
              <div class="kv"><span class="strong">K-Means</span><span class="small muted">{{ t('fg.kmeansText') }}</span></div>
              <div class="kv"><span class="strong">Autoencoder</span><span class="small muted">{{ t('fg.aeText') }}</span></div>
              <div class="kv"><span class="strong">{{ t('fg.fusion') }}</span><span class="small muted">{{ t('fg.fusionText') }}</span></div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('fg.modelCard') }}</div></div>
            <div class="card-body">
              <div v-if="!model" class="hint">{{ t('common.loading') }}</div>
              <template v-else>
                <div class="kv"><span class="faint">{{ t('fg.trained') }}</span><span class="mono small">{{ model.trained_at || '—' }}</span></div>
                <div class="kv"><span class="faint">{{ t('fg.samples') }}</span><span class="mono">{{ model.samples.total }} ({{ model.samples.frauds }} {{ t('fg.frauds') }})</span></div>
                <div class="kv"><span class="faint">{{ t('fg.precision') }}</span><span class="mono">{{ ((model.metrics.fusion || {}).precision || 0).toFixed(3) }}</span></div>
                <div class="kv"><span class="faint">{{ t('fg.recall') }}</span><span class="mono">{{ ((model.metrics.fusion || {}).recall || 0).toFixed(3) }}</span></div>
                <div class="kv"><span class="faint">{{ t('fg.f1') }}</span><span class="mono">{{ ((model.metrics.fusion || {}).f1 || 0).toFixed(3) }}</span></div>
                <div class="kv"><span class="faint">AUC</span><span class="mono">{{ ((model.metrics.fusion || {}).auc || 0).toFixed(3) }}</span></div>
                <div class="kv"><span class="faint">{{ t('fg.calibration') }}</span><span class="mono">a={{ (model.calibration || {}).a }} · b={{ (model.calibration || {}).b }}</span></div>
                <div class="kv"><span class="faint">{{ t('fg.alertThreshold') }}</span><span class="mono">{{ model.thresholds.alert_threshold }}</span></div>
              </template>
            </div>
          </section>
        </div>

        <!-- ↓ 特征列表 -->
        <section class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('fg.features') }}</div></div>
          <div class="card-body">
            <div class="grid grid-3">
              <div v-for="feature in features" :key="feature.key" class="kv">
                <span class="mono small">{{ feature.key }}</span>
                <span class="small muted">{{ feature.label[locale] || feature.label.en }}</span>
              </div>
            </div>
          </div>
        </section>

        <!-- ↓ 局限性 -->
        <section class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('fg.limitations') }}</div></div>
          <div class="card-body">
            <ol class="small muted" style="padding-left:18px;margin:0;line-height:1.8;">
              <li>{{ t('fg.limit1') }}</li>
              <li>{{ t('fg.limit2') }}</li>
              <li>{{ t('fg.limit3') }}</li>
              <li>{{ t('fg.limit4') }}</li>
            </ol>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {AIP: window.AIP, model: null, features: []};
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
            // ↑ 加载模型卡片。
            this.load();
        },
        // ↓ 方法。
        methods: {
            async load() {
                // ↑ try。
                try {
                    // ↑ 请求。
                    const data = await window.AIP.api.get("/api/domain/model");
                    // ↑ 保存。
                    this.model = data;
                    // ↑ 特征。
                    this.features = data.features || [];
                } catch (err) {
                    // ↑ 错误提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册视图与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 默认进入监控台。
        home: "monitor",
        // ↓ 四个视图。
        views: [
            {
                key: "monitor",
                icon: "activity",
                label: {en: "Monitor", zh: "交易监控"},
                roles: ["user", "admin"],
                component: MonitorView
            },
            {
                key: "alerts",
                icon: "alert",
                label: {en: "Alerts", zh: "告警复核"},
                roles: ["user", "admin"],
                component: AlertsView
            },
            {
                key: "analytics",
                icon: "chart",
                label: {en: "Analytics", zh: "统计分析"},
                roles: ["user", "admin"],
                component: AnalyticsView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method", zh: "方法说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 文案：英文为默认，中文一一对应。
        i18n: {
            en: {
                // 页面标题与副标题
                "fg.monitor": "Transaction monitor",
                "fg.monitorSub": "A live-like stream scored by rules, AdaBoost, LDA, behaviour clusters and an autoencoder. Click any row to see why it was flagged.",
                "fg.alerts": "Alert review queue",
                "fg.alertsSub": "Work the queue: mark false positives, confirm fraud, write a note and generate an investigation report.",
                "fg.analytics": "Risk analytics",
                "fg.analyticsSub": "Risk distribution, merchant categories, hour-of-week patterns and model quality.",
                "fg.method": "Method & limitations",
                "fg.methodSub": "How the five signals are trained, fused and calibrated, and what this demo cannot do.",
                // Monitor
                "fg.importCsv": "Import CSV",
                "fg.fetch": "Fetch next batch",
                "fg.startLive": "Start live stream",
                "fg.stopLive": "Stop live stream",
                "fg.randomTx": "Score a random transaction",
                "fg.loaded": "Transactions loaded",
                "fg.ofStream": "of the seeded stream",
                "fg.highRisk": "High-risk rows",
                "fg.alertsShown": "Alerts in view",
                "fg.queueHint": "above the current threshold",
                "fg.avgRisk": "Average risk",
                "fg.avgRiskHint": "0-100 operational score",
                "fg.filters": "Filters",
                "fg.risk": "Risk",
                "fg.all": "All",
                "fg.high": "High",
                "fg.medium": "Medium",
                "fg.low": "Low",
                "fg.category": "Merchant category",
                "fg.channel": "Channel",
                "fg.search": "Search",
                "fg.searchPlaceholder": "Merchant, account, city or device",
                "fg.streamHint": "Rows arrive in seeded time order. Enable the live stream to append a batch every 4 seconds.",
                "fg.stream": "Transaction stream",
                "fg.liveLike": "Live-like feed",
                "fg.time": "Time",
                "fg.account": "Account",
                "fg.amount": "Amount",
                "fg.merchant": "Merchant",
                "fg.location": "Location",
                "fg.device": "Device",
                "fg.age": "Account age",
                "fg.alert": "Alert",
                "fg.emptyMonitor": "No transactions yet",
                "fg.emptyMonitorText": "Fetch the first batch from the seeded stream to start monitoring.",
                "fg.tuning": "Rule & threshold tuning",
                "fg.tuningHint": "Changes apply to future scoring. Existing rows keep the score they were analysed with.",
                "fg.largeAmount": "Large amount",
                "fg.alertThreshold": "Alert threshold",
                "fg.velocityCount": "Velocity count",
                "fg.velocityWindow": "Velocity window (min)",
                "fg.geoJump": "Geo jump (km)",
                "fg.newAccountDays": "New account (days)",
                "fg.saveRules": "Save thresholds",
                "fg.rulesSaved": "Thresholds saved.",
                "fg.ruleNote": "Eight rules cover late-night large amounts, velocity, geo jumps, impossible travel, new accounts, risky merchants, new devices abroad and structuring.",
                "fg.csvTitle": "CSV import",
                "fg.csvHint": "Upload a CSV with the columns shown below. Rows are scored immediately and alerts are created for this account.",
                "fg.imported": "Imported rows:",
                "fg.newAlerts": "New alerts:",
                "fg.streamEnd": "The seeded stream has ended.",
                "fg.error": "Error",
                "fg.source": "Source",
                "fg.inQueue": "In review queue",
                "fg.monitorOnly": "Monitor only",
                // Detail drawer
                "fg.detailTitle": "Transaction detail",
                "fg.riskScore": "Risk score",
                "fg.probability": "Calibrated probability",
                "fg.threshold": "Threshold",
                "fg.why": "Why this was flagged",
                "fg.noReasons": "No rule fired. The risk comes from the model ensemble.",
                "fg.components": "Model contributions",
                "fg.featureDeviation": "Feature deviation (z-score)",
                "fg.modelEvidence": "Model evidence",
                "fg.cluster": "Behaviour cluster",
                "fg.fraudRate": "historical fraud rate",
                "fg.distance": "distance",
                "fg.recommendation": "Recommended action",
                "fg.openAlert": "Open in alert queue",
                "fg.scored": "Transaction scored.",
                "fg.accountAge": "Account age (days)",
                // Alerts
                "fg.open": "Open",
                "fg.confirmed": "Confirmed",
                "fg.falsePositive": "False positive",
                "fg.openHint": "waiting for an analyst",
                "fg.confirmedHint": "investigated and confirmed",
                "fg.fpHint": "legitimate after review",
                "fg.queue": "Queue",
                "fg.noAlerts": "No alerts here",
                "fg.noAlertsText": "Fetch more transactions in Monitor or change the status filter.",
                "fg.reasons": "Top reason",
                "fg.status": "Status",
                "fg.review": "Review",
                "fg.alertDetail": "Alert detail",
                "fg.note": "Analyst note",
                "fg.notePlaceholder": "What did you check? Why is this legitimate or fraudulent?",
                "fg.markFalse": "Mark false positive",
                "fg.markConfirmed": "Confirm fraud",
                "fg.history": "Review history",
                "fg.noReviews": "No reviews yet.",
                "fg.reviewSaved": "Review saved.",
                "fg.report": "Report",
                "fg.download": "Download .md",
                "fg.print": "Print",
                // Analytics
                "fg.totalTx": "Transactions",
                "fg.totalAlerts": "Alerts",
                "fg.alertRate": "Alert rate",
                "fg.f1": "F1 score",
                "fg.precision": "Precision",
                "fg.recall": "Recall",
                "fg.inSeed": "seeded transactions",
                "fg.noData": "No transactions yet",
                "fg.noDataText": "Open Monitor and fetch a batch first.",
                "fg.riskDistribution": "Risk distribution",
                "fg.byCategory": "Merchant category volume",
                "fg.hourHeatmap": "Transactions by hour × weekday",
                "fg.heatHint": "UTC hours",
                "fg.modelMetrics": "Model quality",
                "fg.byChannel": "Channel share",
                "fg.topMerchants": "Top merchants",
                // Method
                "fg.offline": "Offline models",
                "fg.pipeline": "Detection pipeline",
                "fg.step1Title": "1 · Rules",
                "fg.step1Text": "Eight transparent transaction rules produce points and human-readable evidence.",
                "fg.step2Title": "2 · ML models",
                "fg.step2Text": "AdaBoost, LDA, K-Means and an autoencoder score the same 12 engineered features.",
                "fg.step3Title": "3 · Fusion & calibration",
                "fg.step3Text": "Weighted fusion is calibrated with Platt scaling, then mapped to a 0-100 operational score.",
                "fg.step4Title": "4 · Human review",
                "fg.step4Text": "Analysts confirm or reject alerts; the decision and note are stored for auditing.",
                "fg.algorithms": "Algorithms",
                "fg.adaText": "35 decision stumps, each reweighted toward mistakes. Captures non-linear rule interactions.",
                "fg.ldaText": "Shared-covariance linear discriminant. Its weights show which feature pushed the risk up or down.",
                "fg.kmeansText": "Five behaviour clusters. Risk uses the cluster's historical fraud rate plus distance from its nearest centre.",
                "fg.aeText": "12 → 8 → 3 → 8 → 12 tanh network trained only on normal rows. High reconstruction error means unusual behaviour.",
                "fg.fusion": "Fusion",
                "fg.fusionText": "Rule 34%, AdaBoost 24%, autoencoder 20%, behaviour cluster 12%, LDA 10% (configurable in rules.json).",
                "fg.modelCard": "Model card",
                "fg.trained": "Trained",
                "fg.samples": "Samples",
                "fg.frauds": "frauds",
                "fg.calibration": "Calibration",
                "fg.features": "Features",
                "fg.limitations": "Limitations",
                "fg.limit1": "Training data is synthetic. The reported metrics show that the pipeline learns the synthetic patterns, not that it will catch real-world fraud at the same rate.",
                "fg.limit2": "The autoencoder is small (271 parameters) and CPU-only, by design for offline packaging.",
                "fg.limit3": "Threshold tuning affects future scores only; historical rows keep their original scores until re-analysed.",
                "fg.limit4": "A high risk score is a prioritisation signal, not proof. Always verify with the customer and the money flow.",
            },
            zh: {
                "fg.monitor": "交易监控台",
                "fg.monitorSub": "规则、AdaBoost、LDA、行为聚类与自编码器共同打分的准实时交易流；点击任意一行查看触发原因。",
                "fg.alerts": "告警复核队列",
                "fg.alertsSub": "处理告警：标记误报、确认欺诈、填写备注并生成调查报告。",
                "fg.analytics": "风险分析",
                "fg.analyticsSub": "风险分布、商户类别、小时×星期模式与模型质量。",
                "fg.method": "方法与局限",
                "fg.methodSub": "五路信号如何训练、融合与校准，以及这个演示不能做什么。",
                "fg.importCsv": "导入 CSV",
                "fg.fetch": "拉取下一批",
                "fg.startLive": "开始实时流",
                "fg.stopLive": "停止实时流",
                "fg.randomTx": "随机打分一笔交易",
                "fg.loaded": "已载入交易",
                "fg.ofStream": "条演示流",
                "fg.highRisk": "高风险行",
                "fg.alertsShown": "当前告警",
                "fg.queueHint": "超过当前阈值",
                "fg.avgRisk": "平均风险",
                "fg.avgRiskHint": "0-100 运营风险分",
                "fg.filters": "过滤器",
                "fg.risk": "风险",
                "fg.all": "全部",
                "fg.high": "高",
                "fg.medium": "中",
                "fg.low": "低",
                "fg.category": "商户类别",
                "fg.channel": "渠道",
                "fg.search": "搜索",
                "fg.searchPlaceholder": "商户、账户、城市或设备",
                "fg.streamHint": "交易按种子时间顺序到达；开启实时流后每 4 秒追加一批。",
                "fg.stream": "交易流",
                "fg.liveLike": "准实时",
                "fg.time": "时间",
                "fg.account": "账户",
                "fg.amount": "金额",
                "fg.merchant": "商户",
                "fg.location": "地点",
                "fg.device": "设备",
                "fg.age": "账户年龄",
                "fg.alert": "告警",
                "fg.emptyMonitor": "还没有交易",
                "fg.emptyMonitorText": "从演示流拉取第一批交易即可开始监控。",
                "fg.tuning": "规则与阈值调节",
                "fg.tuningHint": "修改只影响后续打分；已有交易保留分析时的分数。",
                "fg.largeAmount": "大额阈值",
                "fg.alertThreshold": "告警阈值",
                "fg.velocityCount": "连续交易笔数",
                "fg.velocityWindow": "速率窗口（分钟）",
                "fg.geoJump": "地理跳跃（公里）",
                "fg.newAccountDays": "新账户（天）",
                "fg.saveRules": "保存阈值",
                "fg.rulesSaved": "阈值已保存。",
                "fg.ruleNote": "八条规则覆盖深夜大额、连续交易、地理跳跃、不可能位移、新账户、高风险商户、新设备境外与拆分金额。",
                "fg.csvTitle": "CSV 导入",
                "fg.csvHint": "上传包含下列列的 CSV；系统会立即打分，并为当前账户创建告警。",
                "fg.imported": "导入行数：",
                "fg.newAlerts": "新增告警：",
                "fg.streamEnd": "演示交易流已经结束。",
                "fg.error": "错误",
                "fg.source": "来源",
                "fg.inQueue": "已进入复核队列",
                "fg.monitorOnly": "仅监控",
                "fg.detailTitle": "交易详情",
                "fg.riskScore": "风险分",
                "fg.probability": "校准概率",
                "fg.threshold": "阈值",
                "fg.why": "触发原因",
                "fg.noReasons": "没有规则被触发，风险来自模型组合信号。",
                "fg.components": "模型贡献",
                "fg.featureDeviation": "特征偏离（z 分数）",
                "fg.modelEvidence": "模型证据",
                "fg.cluster": "行为聚类",
                "fg.fraudRate": "历史欺诈率",
                "fg.distance": "距离",
                "fg.recommendation": "处置建议",
                "fg.openAlert": "在告警队列中查看",
                "fg.scored": "交易已打分。",
                "fg.accountAge": "账户年龄（天）",
                "fg.open": "待复核",
                "fg.confirmed": "确认欺诈",
                "fg.falsePositive": "误报",
                "fg.openHint": "等待分析员处理",
                "fg.confirmedHint": "调查后确认欺诈",
                "fg.fpHint": "复核后确认合法",
                "fg.queue": "队列",
                "fg.noAlerts": "这里没有告警",
                "fg.noAlertsText": "在监控台拉取更多交易，或切换状态过滤。",
                "fg.reasons": "首要原因",
                "fg.status": "状态",
                "fg.review": "复核",
                "fg.alertDetail": "告警详情",
                "fg.note": "分析员备注",
                "fg.notePlaceholder": "你核实了什么？为什么这笔交易合法或欺诈？",
                "fg.markFalse": "标记为误报",
                "fg.markConfirmed": "确认欺诈",
                "fg.history": "复核历史",
                "fg.noReviews": "还没有复核记录。",
                "fg.reviewSaved": "复核已保存。",
                "fg.report": "报告",
                "fg.download": "下载 .md",
                "fg.print": "打印",
                "fg.totalTx": "交易数",
                "fg.totalAlerts": "告警数",
                "fg.alertRate": "告警率",
                "fg.f1": "F1",
                "fg.precision": "精确率",
                "fg.recall": "召回率",
                "fg.inSeed": "条种子交易",
                "fg.noData": "还没有交易",
                "fg.noDataText": "请先在监控台拉取一批交易。",
                "fg.riskDistribution": "风险分布",
                "fg.byCategory": "商户类别交易量",
                "fg.hourHeatmap": "小时 × 星期交易热力图",
                "fg.heatHint": "UTC 小时",
                "fg.modelMetrics": "模型质量",
                "fg.byChannel": "渠道占比",
                "fg.topMerchants": "热门商户",
                "fg.offline": "离线模型",
                "fg.pipeline": "检测流水线",
                "fg.step1Title": "1 · 规则",
                "fg.step1Text": "八条透明规则给出分值与可读证据。",
                "fg.step2Title": "2 · 机器学习",
                "fg.step2Text": "AdaBoost、LDA、K-Means 与自编码器对同一组 12 维特征打分。",
                "fg.step3Title": "3 · 融合与校准",
                "fg.step3Text": "加权融合后用 Platt 校准，再映射为 0-100 的运营风险分。",
                "fg.step4Title": "4 · 人工复核",
                "fg.step4Text": "分析员确认或否决告警，结论与备注写入审计。",
                "fg.algorithms": "算法说明",
                "fg.adaText": "35 个决策树桩，每轮提高误分类样本权重，捕捉规则之间的非线性交互。",
                "fg.ldaText": "共享协方差的线性判别分析，权重可直接看出哪个特征推高了风险。",
                "fg.kmeansText": "五个行为簇；风险由簇历史欺诈率与到最近中心的距离共同决定。",
                "fg.aeText": "12 → 8 → 3 → 8 → 12 的 tanh 网络，只用正常样本训练；重构误差越大越异常。",
                "fg.fusion": "融合",
                "fg.fusionText": "规则 34%、AdaBoost 24%、自编码器 20%、行为聚类 12%、LDA 10%（可在 rules.json 调整）。",
                "fg.modelCard": "模型卡片",
                "fg.trained": "训练时间",
                "fg.samples": "样本数",
                "fg.frauds": "条欺诈",
                "fg.calibration": "校准参数",
                "fg.features": "特征",
                "fg.limitations": "局限性",
                "fg.limit1": "训练数据是合成数据。指标说明流水线学会了合成模式，不代表真实欺诈也能达到同样效果。",
                "fg.limit2": "自编码器只有 271 个参数，且仅用 CPU，这是为了离线打包与快速启动做的取舍。",
                "fg.limit3": "阈值调节只影响后续打分；历史交易保留原分数，除非重新分析。",
                "fg.limit4": "高风险分只是优先级信号，不是证据；仍需结合客户沟通与资金流向核实。",
            },
        },
    };
})();
