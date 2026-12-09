/* ==========================================================================
   pages.js —— 二手交易砍价助手的业务页面

   四个视图：
   1. Negotiate：选择商品与角色，与 Q-Learning AI 轮流出价，展示让步曲线、
      成交概率、公平度仪表、走开建议、隐私提示与最终成交摘要；
   2. Simulator：AI 与 AI 自动谈判，可调速度并逐条播放时间线；
   3. Strategy lab：Rubinstein / 纳什公平价计算器，含敏感性分析与解释；
   4. History：历史谈判列表、详情回放与删除。

   平台能力通过 window.AIP 访问；页面脚本在 shell.js 之前加载并注册
   window.ProjectPages，组件只在运行时通过 window.AIP 取数据。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误、隐式全局变量会立刻暴露。

    /* ------------------------------------------------------------------
       一、通用小工具
       ------------------------------------------------------------------ */

    // ↓ 按语言取名称：例如 name_en / name_zh；缺失时回退英文。
    function pickName(obj, base, locale) {
        // ↓ 空对象直接返回空串，避免模板报错。
        if (!obj) return "";
        // ↓ 优先当前语言，其次英文，最后中文。
        return obj[base + "_" + locale] || obj[base + "_en"] || obj[base + "_zh"] || "";
    }

    // ↓ 金额格式化：空值显示破折号，其余保留最多两位小数。
    function money(value, locale) {
        // ↓ 空值兜底。
        if (value === null || value === undefined || value === "") return "—";
        // ↓ 转数字。
        const num = Number(value);
        // ↓ 非数字原样返回。
        if (isNaN(num)) return String(value);
        // ↓ 使用浏览器本地化千分位，最多两位小数。
        return "¥" + num.toLocaleString(locale === "zh" ? "zh-CN" : "en-US", {
            minimumFractionDigits: 0, maximumFractionDigits: 2,
        });
    }

    // ↓ 百分比取整。
    function percent(value) {
        // ↓ 空值按 0 处理。
        const num = Number(value || 0);
        // ↓ 转成整数百分比。
        return Math.round(num * 100);
    }

    // ↓ 状态对应的徽标样式。
    function statusBadge(status) {
        // ↓ 成交绿色、走开红色、进行中黄色。
        if (status === "deal") return "badge-success";
        // ↓ 走开。
        if (status === "walked") return "badge-danger";
        // ↓ 进行中。
        return "badge-warning";
    }

    // ↓ 隐私命中类型的中文/英文名称，用于提示“隐藏了哪些信息”。
    function privacyLabel(key, locale) {
        // ↓ 词典。
        const map = {
            phone: {en: "phone", zh: "电话"},
            id_card: {en: "ID card", zh: "身份证"},
            email: {en: "email", zh: "邮箱"},
            student_id: {en: "student ID", zh: "学号"},
            account: {en: "account", zh: "账号"},
            address: {en: "address", zh: "地址"},
            name: {en: "name", zh: "姓名"},
            number: {en: "number", zh: "号码"},
        };
        // ↓ 取对应语言。
        const item = map[key] || {en: key, zh: key};
        // ↓ 返回。
        return item[locale] || item.en || key;
    }

    /* ------------------------------------------------------------------
       二、谈判工作台
       ------------------------------------------------------------------ */
    const NegotiateView = {
        // ↓ 组件名。
        name: "BargainNegotiate",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头：标题、副标题与重置按钮 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('bb.negotiateTitle') }}</h1>
            <p class="page-sub">{{ t('bb.negotiateSub') }}</p>
          </div>
          <div class="page-actions">
            <button v-if="negotiation" class="btn btn-ghost" @click="reset">
              <Icon name="plus" :size="15" /> {{ t('bb.newDeal') }}
            </button>
            <button v-else class="btn btn-ghost" @click="loadItems" :disabled="loadingItems">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 加载与错误状态 -->
        <div v-if="loadingItems" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('bb.error') }}</div>
            <div class="empty-text mono">{{ error }}</div>
            <button class="btn btn-ghost" @click="loadItems">{{ t('bb.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 未开始：左侧选商品/角色/预算，右侧解释规则 -->
        <div v-else-if="!negotiation" class="split">
          <!-- ↓ 左栏：设置 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('bb.pickItem') }}</div>
                <span class="badge badge-accent">{{ items.length }} {{ t('bb.items') }}</span>
              </div>
              <div class="card-body">
                <div class="grid grid-2">
                  <button v-for="item in items" :key="item.id" class="card"
                          :style="item.id === itemId ? { textAlign: 'left', cursor: 'pointer', boxShadow: 'none', outline: '2px solid var(--accent)' } : { textAlign: 'left', cursor: 'pointer', boxShadow: 'none' }"
                          @click="chooseItem(item)">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="between">
                        <span style="font-size:20px;">{{ item.emoji }}</span>
                        <span class="badge">{{ locale === 'zh' ? item.condition.label_zh : item.condition.label_en }}</span>
                      </div>
                      <div class="strong" style="margin-top:6px;">{{ itemName(item) }}</div>
                      <div class="faint small mono">{{ item.category }}</div>
                      <div class="between" style="margin-top:8px;">
                        <span class="mono strong">{{ money(item.ask) }}</span>
                        <span class="faint small">{{ t('bb.floor') }} {{ money(item.floor) }}</span>
                      </div>
                    </div>
                  </button>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('bb.role') }}</div></div>
              <div class="card-body">
                <div class="row" style="gap:8px;">
                  <button class="btn" :class="role === 'buyer' ? 'btn-primary' : 'btn-ghost'" @click="setRole('buyer')">
                    <Icon name="user" :size="15" /> {{ t('bb.roleBuyer') }}
                  </button>
                  <button class="btn" :class="role === 'seller' ? 'btn-primary' : 'btn-ghost'" @click="setRole('seller')">
                    <Icon name="users" :size="15" /> {{ t('bb.roleSeller') }}
                  </button>
                </div>
                <div class="field mt-16">
                  <label class="label">{{ t('bb.budget') }}</label>
                  <input class="input mono" type="number" min="1" step="1" v-model.number="budget" :placeholder="t('bb.budgetPlaceholder')" />
                  <div class="hint">{{ role === 'buyer' ? t('bb.budgetHintBuyer') : t('bb.budgetHintSeller') }}</div>
                </div>
                <div v-if="selectedItem" class="grid grid-2 mt-8">
                  <div class="kv"><span class="faint">{{ t('bb.floor') }}</span><span class="mono">{{ money(selectedItem.floor) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('bb.ceiling') }}</span><span class="mono">{{ money(selectedItem.ceiling) }}</span></div>
                </div>
                <button class="btn btn-primary mt-16" style="width:100%;" :disabled="starting || !itemId" @click="start">
                  <span v-if="starting" class="btn-spinner"></span>
                  <Icon v-else name="play" :size="15" />
                  <span>{{ t('bb.start') }}</span>
                </button>
                <div class="hint mt-8">{{ t('bb.startHint') }}</div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：规则说明 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('bb.howWorks') }}</div>
                <span class="badge badge-accent">{{ t('bb.modelTag') }}</span>
              </div>
              <div class="card-body">
                <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.9;">
                  <li>{{ t('bb.step1') }}</li>
                  <li>{{ t('bb.step2') }}</li>
                  <li>{{ t('bb.step3') }}</li>
                  <li>{{ t('bb.step4') }}</li>
                </ol>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('bb.agents') }}</div></div>
              <div class="card-body">
                <div v-for="p in personas" :key="p.key" class="row" style="align-items:flex-start;margin-bottom:8px;">
                  <span class="badge" :class="p.side === 'seller' ? 'badge-accent' : 'badge-info'">{{ p.side }}</span>
                  <div>
                    <div class="small strong">{{ locale === 'zh' ? p.name_zh : p.name_en }}</div>
                    <div class="faint small">{{ locale === 'zh' ? p.tagline_zh : p.tagline_en }}</div>
                  </div>
                </div>
              </div>
            </section>
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('bb.privacyLabel') }}</div>
                <Icon name="shield" :size="16" />
              </div>
              <div class="card-body">
                <p class="small muted" style="margin:0;">{{ t('bb.privacyText') }}</p>
              </div>
            </section>
          </div>
        </div>

        <!-- ↓ 已开始：左侧聊天，右侧指标 -->
        <template v-else>
          <!-- ↓ 当前谈判摘要条 -->
          <section class="card mb-16" style="margin-bottom:16px;">
            <div class="card-body">
              <div class="between" style="flex-wrap:wrap;gap:12px;">
                <div class="row" style="gap:10px;">
                  <span style="font-size:22px;">{{ state.item.emoji }}</span>
                  <div>
                    <div class="strong">{{ itemName(state.item) }}</div>
                    <div class="faint small">{{ state.item.category }} · {{ t('bb.round') }} {{ state.round - 1 }} / {{ state.max_rounds }}</div>
                  </div>
                </div>
                <div class="row" style="gap:8px;">
                  <span class="badge badge-accent">{{ state.role === 'buyer' ? t('bb.roleBuyer') : t('bb.roleSeller') }}</span>
                  <span class="badge" :class="statusBadge(state.status)">{{ statusLabel(state.status) }}</span>
                  <span class="badge" :class="state.agent.source === 'qtable' ? 'badge-success' : 'badge-warning'">
                    {{ state.agent.source === 'qtable' ? 'Q-table' : t('bb.heuristic') }}
                  </span>
                </div>
              </div>
            </div>
          </section>

          <div class="split">
            <!-- ↓ 左栏：聊天与出价 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('bb.chatTitle') }}</div>
                  <span class="faint small">{{ t('bb.privacyMasked') }} {{ state.privacy.masked_total }}</span>
                </div>
                <div class="card-body">
                  <div class="chat" ref="chatBox">
                    <div v-for="m in messages" :key="m.id" class="bubble" :class="m.actor === 'human' ? 'user' : 'bot'">
                      <div v-if="m.price !== null" class="between" style="margin-bottom:4px;">
                        <span class="badge badge-accent mono">{{ money(m.price) }}</span>
                        <span class="faint small">{{ actionLabel(m.action) }}</span>
                      </div>
                      <div>{{ messageText(m) }}</div>
                      <div class="bubble-meta">{{ actorLabel(m.actor) }} · {{ t('bb.round') }} {{ m.round }}</div>
                    </div>
                    <div v-if="messages.length === 0" class="faint small center">{{ t('bb.chatEmpty') }}</div>
                  </div>

                  <div v-if="state.status === 'active'" class="composer" style="flex-wrap:wrap;">
                    <input class="input mono" type="number" min="1" step="1" style="max-width:150px;"
                           v-model.number="offerPrice" :placeholder="t('bb.offerPlaceholder')" @keydown.enter="sendOffer" />
                    <input class="input" style="flex:1;min-width:160px;" v-model="note" :placeholder="t('bb.notePlaceholder')" />
                    <button class="btn btn-primary" :disabled="sending" @click="sendOffer">
                      <span v-if="sending" class="btn-spinner"></span>
                      <Icon v-else name="send" :size="15" />
                    </button>
                  </div>
                  <div v-if="state.status === 'active'" class="row mt-8" style="gap:8px;flex-wrap:wrap;">
                    <button class="btn btn-ghost" :disabled="state.last_ai_offer === null || sending" @click="acceptOffer">
                      <Icon name="check" :size="14" /> {{ t('bb.accept') }} {{ state.last_ai_offer === null ? '' : money(state.last_ai_offer) }}
                    </button>
                    <button class="btn btn-danger" :disabled="sending" @click="walkAway">
                      <Icon name="x" :size="14" /> {{ t('bb.walk') }}
                    </button>
                    <button v-if="state.walk_away.target_price" class="btn btn-ghost" @click="useTarget">
                      <Icon name="spark" :size="14" /> {{ t('bb.useTarget') }} {{ money(state.walk_away.target_price) }}
                    </button>
                  </div>
                  <div class="hint mt-8">{{ t('bb.composerHint') }}</div>
                </div>
              </section>

              <!-- ↓ 成交摘要 -->
              <section v-if="state.status === 'deal' && state.summary && state.summary.deal_price" class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('bb.summary') }}</div>
                  <span class="badge badge-success">{{ t('bb.deal') }}</span>
                </div>
                <div class="card-body">
                  <div class="between" style="align-items:flex-end;">
                    <div>
                      <div class="stat-label">{{ t('bb.dealPrice') }}</div>
                      <div class="stat-value">{{ money(state.summary.deal_price) }}</div>
                    </div>
                    <div class="right">
                      <div class="stat-label">{{ t('bb.fairness') }}</div>
                      <div class="stat-value" style="font-size:24px;">{{ Math.round(state.summary.fairness) }}</div>
                    </div>
                  </div>
                  <div class="grid grid-2 mt-16">
                    <div class="kv"><span class="faint">{{ t('bb.buyerSurplus') }}</span><span class="mono">{{ money(state.summary.buyer_surplus) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.sellerSurplus') }}</span><span class="mono">{{ money(state.summary.seller_surplus) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.savings') }}</span><span class="mono">{{ money(state.summary.savings_vs_ask) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.rounds') }}</span><span class="mono">{{ state.summary.rounds }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.vsNash') }}</span><span class="mono">{{ money(state.summary.nash_price) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.vsRubinstein') }}</span><span class="mono">{{ money(state.summary.rubinstein_price) }}</span></div>
                  </div>
                  <p class="small muted mt-16" style="margin-bottom:0;">{{ summaryText }}</p>
                </div>
              </section>
            </div>

            <!-- ↓ 右栏：指标 -->
            <div class="stack">
              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('bb.metrics') }}</div></div>
                <div class="card-body">
                  <div class="between">
                    <span class="stat-label">{{ t('bb.dealProb') }}</span>
                    <span class="mono">{{ percent(state.deal_probability) }}%</span>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: percent(state.deal_probability) + '%', background: 'var(--accent)' }"></div></div>

                  <div class="between mt-16">
                    <span class="stat-label">{{ t('bb.fairness') }}</span>
                    <span class="mono">{{ Math.round(state.fairness.score) }} / 100</span>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: state.fairness.score + '%', background: fairnessColor }"></div></div>
                  <div class="faint small mt-8">{{ t('bb.fairnessHint') }}</div>

                  <div class="divider"></div>
                  <div class="between">
                    <span class="stat-label">{{ t('bb.recommendation') }}</span>
                    <span class="badge" :class="decisionBadge(state.walk_away.decision)">{{ decisionLabel(state.walk_away.decision) }}</span>
                  </div>
                  <p class="small muted" style="margin:6px 0 0;">{{ decisionReason }}</p>
                  <div v-if="state.walk_away.target_price" class="kv mt-8">
                    <span class="faint">{{ t('bb.target') }}</span>
                    <span class="mono strong">{{ money(state.walk_away.target_price) }}</span>
                  </div>

                  <div class="divider"></div>
                  <div class="grid grid-2">
                    <div class="kv"><span class="faint">{{ t('bb.floor') }}</span><span class="mono">{{ money(state.seller_reservation) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.ceiling') }}</span><span class="mono">{{ money(state.buyer_reservation) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.aiOffer') }}</span><span class="mono">{{ money(state.last_ai_offer) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.yourOffer') }}</span><span class="mono">{{ money(state.last_human_offer) }}</span></div>
                  </div>
                  <div class="grid grid-2 mt-8">
                    <div class="kv"><span class="faint">{{ t('bb.rubinstein') }}</span><span class="mono">{{ state.rubinstein ? money(state.rubinstein.price) : '—' }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.nash') }}</span><span class="mono">{{ state.nash ? money(state.nash.price) : '—' }}</span></div>
                  </div>
                  <div class="faint small mt-8" v-if="state.zopa">
                    {{ t('bb.zopa') }}: {{ money(state.zopa.low) }} – {{ money(state.zopa.high) }}
                    ({{ t('bb.width') }} {{ money(state.zopa.width) }})
                  </div>
                </div>
              </section>

              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('bb.concession') }}</div>
                  <span class="badge">{{ state.curve.length }} {{ t('bb.points') }}</span>
                </div>
                <div class="card-body">
                  <div ref="chart" class="chart"></div>
                </div>
              </section>

              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('bb.agent') }}</div>
                  <span class="badge badge-accent mono">{{ state.agent.state_key }}</span>
                </div>
                <div class="card-body">
                  <div class="faint small">{{ t('bb.stateKey') }}: {{ state.agent.state_key }}</div>
                  <div class="faint small mt-8">{{ t('bb.source') }}: {{ state.agent.source }}</div>
                  <div class="stack mt-16" style="gap:8px;">
                    <div v-for="(row, i) in qRows" :key="i">
                      <div class="between">
                        <span class="small">{{ row.label }}</span>
                        <span class="mono small">{{ row.value }}</span>
                      </div>
                      <div class="bar mt-8"><div class="bar-fill" :style="{ width: row.width + '%', background: 'var(--accent)' }"></div></div>
                    </div>
                  </div>
                </div>
              </section>

              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('bb.privacyLabel') }}</div><Icon name="shield" :size="16" /></div>
                <div class="card-body">
                  <p class="small muted" style="margin:0;">{{ privacyNotice }}</p>
                  <div v-if="privacyHits.length" class="row mt-8" style="gap:6px;flex-wrap:wrap;">
                    <span v-for="hit in privacyHits" :key="hit.key" class="badge badge-success">{{ hit.label }} × {{ hit.count }}</span>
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
                AIP: window.AIP,          // ↓ 平台 API 引用，便于模板访问。
                items: [],                // ↓ 商品列表。
                personas: [],             // ↓ 人格列表。
                itemId: "",               // ↓ 当前商品 id。
                role: "buyer",            // ↓ 人类角色。
                budget: 0,                // ↓ 人类保留价。
                negotiation: null,        // ↓ 当前谈判。
                loadingItems: true,       // ↓ 商品加载状态。
                starting: false,          // ↓ 开始谈判状态。
                sending: false,           // ↓ 出价请求状态。
                offerPrice: null,         // ↓ 出价输入框。
                note: "",                 // ↓ 备注输入。
                error: "",                // ↓ 错误信息。
                chart: null,              // ↓ ECharts 实例。
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                return window.AIP.t;
            },
            // ↓ 当前状态。
            state() {
                return this.negotiation ? this.negotiation.state : null;
            },
            // ↓ 消息列表。
            messages() {
                return this.negotiation ? (this.negotiation.messages || []) : [];
            },
            // ↓ 选中的商品。
            selectedItem() {
                return this.items.find((x) => x.id === this.itemId) || null;
            },
            // ↓ 公平度颜色。
            fairnessColor() {
                // ↓ 分数越高越绿。
                const score = this.state ? this.state.fairness.score : 0;
                // ↓ 三档颜色。
                if (score >= 60) return "var(--success)";
                // ↓ 中等。
                if (score >= 40) return "var(--warning)";
                // ↓ 偏低。
                return "var(--danger)";
            },
            // ↓ 建议理由按语言取值。
            decisionReason() {
                // ↓ 无状态。
                if (!this.state || !this.state.walk_away) return "";
                // ↓ 取当前语言字段。
                return this.locale === "zh" ? this.state.walk_away.reason_zh : this.state.walk_away.reason_en;
            },
            // ↓ 摘要文本。
            summaryText() {
                // ↓ 无摘要。
                if (!this.state || !this.state.summary) return "";
                // ↓ 优先双语字段。
                const texts = this.state.summary.texts || {};
                // ↓ 当前语言。
                return texts[this.locale] || this.state.summary.text || "";
            },
            // ↓ 隐私提示文本。
            privacyNotice() {
                // ↓ 无状态时用默认文案。
                if (!this.state || !this.state.privacy) return this.t("bb.privacyText");
                // ↓ 取出双语提示。
                const notice = this.state.privacy.notice || {};
                // ↓ 当前语言。
                return notice[this.locale] || notice.en || this.t("bb.privacyText");
            },
            // ↓ 隐私命中摘要。
            privacyHits() {
                // ↓ 收集所有消息的命中类型。
                const totals = {};
                // ↓ 遍历消息。
                this.messages.forEach((m) => {
                    // ↓ 每条消息的命中。
                    const hits = m.privacy_hits || {};
                    // ↓ 累加。
                    Object.keys(hits).forEach((key) => {
                        totals[key] = (totals[key] || 0) + Number(hits[key] || 0);
                    });
                });
                // ↓ 转成数组。
                return Object.keys(totals).map((key) => ({
                    key: key,
                    count: totals[key],
                    label: privacyLabel(key, this.locale)
                }));
            },
            // ↓ Q 值条形数据。
            qRows() {
                // ↓ 无状态。
                if (!this.state) return [];
                // ↓ Q 值。
                const values = this.state.agent.q_values || [0, 0, 0, 0];
                // ↓ 最大绝对值用于归一化。
                const maxAbs = Math.max(1, ...values.map((v) => Math.abs(v)));
                // ↓ 标签。
                const labels = [this.t("bb.qAccept"), this.t("bb.qSmall"), this.t("bb.qLarge"), this.t("bb.qWalk")];
                // ↓ 生成行。
                return values.map((value, index) => ({
                    label: labels[index],
                    value: Number(value).toFixed(3),
                    width: Math.round(Math.abs(Number(value)) / maxAbs * 100),
                }));
            },
        },
        // ↓ 挂载：加载商品。
        mounted() {
            this.loadItems();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 释放实例。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 监听语言变化，重绘图表。
        watch: {
            locale() {
                // ↓ 下一个 tick 后重绘，保证 ECharts 文本更新。
                this.$nextTick(this.renderChart);
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 模板中使用的通用函数。
            money(value) {
                return money(value, this.locale);
            },
            // ↓ 商品名称。
            itemName(item) {
                return pickName(item, "name", this.locale);
            },
            // ↓ 状态样式。
            statusBadge: statusBadge,
            // ↓ 状态文案。
            statusLabel(status) {
                return this.t("bb.status." + status);
            },
            // ↓ 动作文案。
            actionLabel(action) {
                return this.t("bb.action." + action);
            },
            // ↓ 角色文案。
            actorLabel(actor) {
                // ↓ 人类。
                if (actor === "human") return this.t("bb.you");
                // ↓ 系统。
                if (actor === "system") return this.t("bb.system");
                // ↓ AI 角色取决于人类角色。
                return this.state && this.state.role === "buyer" ? this.t("bb.aiSeller") : this.t("bb.aiBuyer");
            },
            // ↓ 建议徽标样式。
            decisionBadge(decision) {
                // ↓ 接受绿色。
                if (decision === "accept") return "badge-success";
                // ↓ 走开红色。
                if (decision === "walk") return "badge-danger";
                // ↓ 继续还价黄色。
                return "badge-warning";
            },
            // ↓ 建议文案。
            decisionLabel(decision) {
                return this.t("bb.decision." + decision);
            },
            // ↓ 消息文本：优先双语对，保证切换语言立即生效。
            messageText(m) {
                // ↓ 双语字段。
                const texts = m.texts || {};
                // ↓ 当前语言，其次原文。
                return texts[this.locale] || m.text || "";
            },
            // ↓ 默认预算。
            defaultBudget() {
                // ↓ 没有商品则为 0。
                if (!this.selectedItem) return 0;
                // ↓ 买家使用上限，卖家使用底价。
                return this.role === "buyer" ? this.selectedItem.default_budget_buyer : this.selectedItem.default_budget_seller;
            },
            // ↓ 加载商品。
            async loadItems() {
                // ↓ 重置错误。
                this.error = "";
                // ↓ 加载状态。
                this.loadingItems = true;
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.get("/api/domain/bargain/items");
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 人格。
                    this.personas = data.personas || [];
                    // ↓ 默认选中第一个商品。
                    if (!this.itemId && this.items.length) {
                        this.itemId = this.items[0].id;
                    }
                    // ↓ 预算默认值。
                    this.budget = this.defaultBudget();
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loadingItems = false;
                }
            },
            // ↓ 选择商品。
            chooseItem(item) {
                // ↓ 已开始谈判时不允许换商品，避免状态混乱。
                if (this.negotiation) return;
                // ↓ 保存 id。
                this.itemId = item.id;
                // ↓ 重置预算。
                this.budget = this.defaultBudget();
            },
            // ↓ 切换角色。
            setRole(role) {
                // ↓ 保存。
                this.role = role;
                // ↓ 重置预算。
                this.budget = this.defaultBudget();
            },
            // ↓ 开始谈判。
            async start() {
                // ↓ 校验预算。
                if (!this.budget || Number(this.budget) <= 0) {
                    window.AIP.toast(this.t("bb.needBudget"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.starting) return;
                // ↓ 状态。
                this.starting = true;
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.post("/api/domain/bargain/start", {
                        item_id: this.itemId,
                        role: this.role,
                        budget: Number(this.budget),
                        locale: this.locale,
                    });
                    // ↓ 保存谈判。
                    this.negotiation = data.negotiation;
                    // ↓ 预填建议还价。
                    this.offerPrice = this.state.walk_away.target_price || Math.round(this.state.last_ai_offer || 1);
                    // ↓ 清空备注。
                    this.note = "";
                    // ↓ 滚动与绘图。
                    this.$nextTick(() => {
                        this.renderChart();
                        this.scrollChat();
                    });
                    // ↓ 提示。
                    window.AIP.toast(this.t("bb.started"), "success");
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.starting = false;
                }
            },
            // ↓ 发送报价。
            async sendOffer() {
                // ↓ 校验。
                if (!this.negotiation || this.state.status !== "active") return;
                // ↓ 价格。
                const price = Number(this.offerPrice);
                // ↓ 正数校验。
                if (!price || price <= 0) {
                    window.AIP.toast(this.t("bb.needOffer"), "error");
                    return;
                }
                // ↓ 防重复。
                if (this.sending) return;
                // ↓ 状态。
                this.sending = true;
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.post("/api/domain/bargain/offer", {
                        negotiation_id: this.negotiation.id,
                        price: price,
                        note: this.note,
                        locale: this.locale,
                    });
                    // ↓ 更新。
                    this.negotiation = data.negotiation;
                    // ↓ 清空备注。
                    this.note = "";
                    // ↓ 预填下一步建议价。
                    const target = this.state.walk_away.target_price;
                    // ↓ 有建议才覆盖。
                    if (target) this.offerPrice = target;
                    // ↓ 滚动与绘图。
                    this.$nextTick(() => {
                        this.renderChart();
                        this.scrollChat();
                    });
                    // ↓ 按结果提示。
                    if (data.deal) {
                        window.AIP.toast(this.t("bb.dealDone"), "success");
                    } else if (data.walked) {
                        window.AIP.toast(this.t("bb.walkDone"), "info");
                    }
                } catch (err) {
                    // ↓ 提示错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sending = false;
                }
            },
            // ↓ 接受 AI 报价。
            async acceptOffer() {
                // ↓ 校验。
                if (!this.negotiation || this.state.status !== "active" || this.state.last_ai_offer === null) return;
                // ↓ 二次确认。
                const ok = await window.AIP.confirm(this.t("bb.accept"), this.t("bb.confirmAccept"), false);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 状态。
                this.sending = true;
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.post("/api/domain/bargain/offer", {
                        negotiation_id: this.negotiation.id,
                        action: "accept",
                        locale: this.locale,
                    });
                    // ↓ 更新。
                    this.negotiation = data.negotiation;
                    // ↓ 滚动与绘图。
                    this.$nextTick(() => {
                        this.renderChart();
                        this.scrollChat();
                    });
                    // ↓ 提示。
                    window.AIP.toast(this.t("bb.dealDone"), "success");
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sending = false;
                }
            },
            // ↓ 走开。
            async walkAway() {
                // ↓ 校验。
                if (!this.negotiation || this.state.status !== "active") return;
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("bb.walk"), this.t("bb.confirmWalk"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 状态。
                this.sending = true;
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.post("/api/domain/bargain/offer", {
                        negotiation_id: this.negotiation.id,
                        action: "walk",
                        locale: this.locale,
                    });
                    // ↓ 更新。
                    this.negotiation = data.negotiation;
                    // ↓ 绘图。
                    this.$nextTick(this.renderChart);
                    // ↓ 提示。
                    window.AIP.toast(this.t("bb.walkDone"), "info");
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.sending = false;
                }
            },
            // ↓ 使用建议目标价。
            useTarget() {
                // ↓ 有建议才填入。
                if (this.state && this.state.walk_away.target_price) {
                    this.offerPrice = this.state.walk_away.target_price;
                }
            },
            // ↓ 新建谈判。
            reset() {
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
                // ↓ 清空状态。
                this.negotiation = null;
                this.offerPrice = null;
                this.note = "";
                // ↓ 恢复默认预算。
                this.budget = this.defaultBudget();
            },
            // ↓ 滚动聊天到底部。
            scrollChat() {
                // ↓ 容器引用。
                const box = this.$refs.chatBox;
                // ↓ 存在则滚动。
                if (box) box.scrollTop = box.scrollHeight;
            },
            // ↓ 绘制让步曲线。
            renderChart() {
                // ↓ 无状态或无容器则返回。
                if (!this.state || !this.$refs.chart) return;
                // ↓ 当前状态。
                const state = this.state;
                // ↓ 曲线。
                const curve = state.curve || [];
                // ↓ 最大轮次。
                const maxRound = Math.max(4, state.round, ...curve.map((p) => p.round || 0));
                // ↓ x 轴。
                const rounds = [];
                // ↓ 生成轮次。
                for (let i = 1; i <= maxRound; i += 1) rounds.push(i);
                // ↓ 人类数据。
                const human = rounds.map((r) => {
                    // ↓ 找该轮人类报价。
                    const point = curve.find((p) => p.round === r && p.actor === "human");
                    // ↓ 返回价格或 null。
                    return point ? point.price : null;
                });
                // ↓ AI 数据。
                const ai = rounds.map((r) => {
                    // ↓ 找该轮 AI 报价。
                    const point = curve.find((p) => p.round === r && p.actor === "ai");
                    // ↓ 返回价格或 null。
                    return point ? point.price : null;
                });
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 参考线。
                const markData = [];
                // ↓ 卖家底价。
                if (state.seller_reservation) markData.push({
                    yAxis: state.seller_reservation,
                    name: this.t("bb.floor"),
                    lineStyle: {color: "#94a3b8", type: "dashed"}
                });
                // ↓ 买家上限。
                if (state.buyer_reservation) markData.push({
                    yAxis: state.buyer_reservation,
                    name: this.t("bb.ceiling"),
                    lineStyle: {color: "#94a3b8", type: "dotted"}
                });
                // ↓ Rubinstein。
                if (state.rubinstein && state.rubinstein.price) markData.push({
                    yAxis: state.rubinstein.price,
                    name: "Rubinstein",
                    lineStyle: {color: "#0f766e", type: "dashed"}
                });
                // ↓ 纳什。
                if (state.nash && state.nash.price) markData.push({
                    yAxis: state.nash.price,
                    name: "Nash",
                    lineStyle: {color: "#b45309", type: "dotted"}
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 44, right: 16, top: 32, bottom: 28},
                    tooltip: {trigger: "axis"},
                    legend: {top: 0, textStyle: {fontSize: 11, color: "#64748b"}},
                    xAxis: {
                        type: "category",
                        data: rounds,
                        axisLabel: {fontSize: 10},
                        name: this.t("bb.round"),
                        nameTextStyle: {fontSize: 10}
                    },
                    yAxis: {
                        type: "value",
                        scale: true,
                        axisLabel: {fontSize: 10},
                        splitLine: {lineStyle: {color: "rgba(148,163,184,0.2)"}}
                    },
                    series: [
                        {
                            name: this.t("bb.you"), type: "line", data: human, connectNulls: true,
                            symbolSize: 7, lineStyle: {width: 2, color: accent}, itemStyle: {color: accent},
                        },
                        {
                            name: this.t("bb.ai"), type: "line", data: ai, connectNulls: true,
                            symbolSize: 7, lineStyle: {width: 2, color: "#0f766e"}, itemStyle: {color: "#0f766e"},
                            markLine: {symbol: "none", label: {fontSize: 9, color: "#64748b"}, data: markData},
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建新实例。
                this.chart = window.AIP.chart(this.$refs.chart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       三、AI 对 AI 模拟器
       ------------------------------------------------------------------ */
    const SimulatorView = {
        // ↓ 组件名。
        name: "BargainSimulator",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('bb.simulatorTitle') }}</h1>
            <p class="page-sub">{{ t('bb.simulatorSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="loadItems" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>

        <!-- ↓ 正常内容 -->
        <template v-else>
          <!-- ↓ 接口错误提示 -->
          <div v-if="error" class="card" style="margin-bottom:16px;">
            <div class="card-body between">
              <span class="small" style="color:var(--danger);">{{ error }}</span>
              <button class="btn btn-ghost btn-sm" @click="loadItems">{{ t('bb.retry') }}</button>
            </div>
          </div>
          <!-- ↓ 控制面板 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('bb.simSettings') }}</div></div>
            <div class="card-body">
              <div class="grid grid-3">
                <div class="field">
                  <label class="label">{{ t('bb.item') }}</label>
                  <select class="select" v-model="itemId" @change="onItemChange">
                    <option v-for="item in items" :key="item.id" :value="item.id">{{ itemName(item) }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('bb.sellerPersona') }}</label>
                  <select class="select" v-model="sellerKey">
                    <option v-for="p in sellers" :key="p.key" :value="p.key">{{ locale === 'zh' ? p.name_zh : p.name_en }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('bb.buyerPersona') }}</label>
                  <select class="select" v-model="buyerKey">
                    <option v-for="p in buyers" :key="p.key" :value="p.key">{{ locale === 'zh' ? p.name_zh : p.name_en }}</option>
                  </select>
                </div>
              </div>
              <div class="between mt-16" style="flex-wrap:wrap;gap:12px;">
                <div class="row" style="gap:8px;flex-wrap:wrap;">
                  <span class="label" style="margin:0;">{{ t('bb.speed') }}</span>
                  <button v-for="s in speeds" :key="s" class="chip"
                          :style="speed === s ? { borderColor: 'var(--accent)', color: 'var(--accent)', fontWeight: '600' } : {}"
                          @click="setSpeed(s)">{{ s }}x</button>
                </div>
                <div class="row">
                  <button class="btn btn-ghost" @click="reset" :disabled="running">{{ t('bb.reset') }}</button>
                  <button class="btn btn-primary" @click="run" :disabled="running || !itemId">
                    <span v-if="running" class="btn-spinner"></span>
                    <Icon v-else name="play" :size="15" />
                    <span>{{ running ? t('bb.running') : t('bb.runSim') }}</span>
                  </button>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 结果为空 -->
          <div v-if="!transcript.length && !running" class="card mt-16">
            <div class="empty">
              <div class="empty-icon"><Icon name="users" :size="26" /></div>
              <div class="empty-title">{{ t('bb.simEmpty') }}</div>
              <div class="empty-text">{{ t('bb.simEmptyText') }}</div>
            </div>
          </div>

          <!-- ↓ 模拟过程 -->
          <div v-else class="split mt-16">
            <!-- ↓ 左栏：时间线 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('bb.transcript') }}</div>
                <span class="faint small">{{ visibleEvents.length }} / {{ transcript.length }}</span>
              </div>
              <div class="card-body">
                <div class="bar"><div class="bar-fill" :style="{ width: progress + '%', background: 'var(--accent)' }"></div></div>
                <div class="chat mt-16">
                  <div v-for="(m, i) in visibleEvents" :key="i" class="bubble" :class="m.actor === 'buyer' ? 'user' : 'bot'">
                    <div v-if="m.price !== null" class="between" style="margin-bottom:4px;">
                      <span class="badge badge-accent mono">{{ money(m.price) }}</span>
                      <span class="faint small">{{ t('bb.action.' + m.action) }}</span>
                    </div>
                    <div>{{ messageText(m) }}</div>
                    <div class="bubble-meta">{{ actorLabel(m.actor) }} · {{ t('bb.round') }} {{ m.round }}</div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 右栏：结果 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('bb.simResult') }}</div>
                  <span v-if="result && finished" class="badge" :class="result.deal ? 'badge-success' : 'badge-danger'">
                    {{ result.deal ? t('bb.deal') : t('bb.noDeal') }}
                  </span>
                </div>
                <div class="card-body">
                  <div v-if="!finished" class="muted small">{{ t('bb.running') }}…</div>
                  <template v-else-if="result">
                    <div class="between">
                      <div>
                        <div class="stat-label">{{ result.deal ? t('bb.dealPrice') : t('bb.noDeal') }}</div>
                        <div class="stat-value">{{ result.deal ? money(result.deal_price) : '—' }}</div>
                      </div>
                      <div class="right">
                        <div class="stat-label">{{ t('bb.fairness') }}</div>
                        <div class="stat-value" style="font-size:24px;">{{ result.deal ? Math.round(result.fairness) : 0 }}</div>
                      </div>
                    </div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: (result.fairness || 0) + '%', background: 'var(--success)' }"></div></div>
                    <div class="grid grid-2 mt-16">
                      <div class="kv"><span class="faint">{{ t('bb.buyerShare') }}</span><span class="mono">{{ percent(result.buyer_share) }}%</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.sellerShare') }}</span><span class="mono">{{ percent(result.seller_share) }}%</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.floor') }}</span><span class="mono">{{ money(result.floor) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.ceiling') }}</span><span class="mono">{{ money(result.ceiling) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.rubinstein') }}</span><span class="mono">{{ money(result.rubinstein_price) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.nash') }}</span><span class="mono">{{ money(result.nash_price) }}</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.rounds') }}</span><span class="mono">{{ result.rounds }}</span></div>
                      <div class="kv"><span class="faint">{{ t('bb.zopa') }}</span><span class="mono">{{ money(result.zopa.low) }} – {{ money(result.zopa.high) }}</span></div>
                    </div>
                  </template>
                </div>
              </section>

              <section v-if="finished && result" class="card">
                <div class="card-head"><div class="card-title">{{ t('bb.concession') }}</div></div>
                <div class="card-body"><div ref="chart" class="chart"></div></div>
              </section>

              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('bb.privacyLabel') }}</div><Icon name="shield" :size="16" /></div>
                <div class="card-body"><p class="small muted" style="margin:0;">{{ t('bb.privacyText') }}</p></div>
              </section>
            </div>
          </div>
        </template>
      </div>
    `,
        // ↓ 组件数据。
        data() {
            return {
                AIP: window.AIP,     // ↓ 平台引用。
                items: [],           // ↓ 商品列表。
                personas: [],        // ↓ 人格列表。
                itemId: "",          // ↓ 商品 id。
                sellerKey: "",       // ↓ 卖家人格。
                buyerKey: "",        // ↓ 买家人格。
                speed: 1,            // ↓ 播放速度。
                speeds: [0.5, 1, 2, 4], // ↓ 可选速度。
                loading: true,       // ↓ 加载状态。
                running: false,      // ↓ 播放状态。
                transcript: [],      // ↓ 完整时间线。
                index: 0,            // ↓ 当前播放到第几条。
                result: null,        // ↓ 结果。
                timer: null,         // ↓ 定时器。
                chart: null,         // ↓ ECharts 实例。
                error: "",           // ↓ 错误信息。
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
            // ↓ 卖家人格列表。
            sellers() {
                return this.personas.filter((p) => p.side === "seller");
            },
            // ↓ 买家人格列表。
            buyers() {
                return this.personas.filter((p) => p.side === "buyer");
            },
            // ↓ 已显示的事件。
            visibleEvents() {
                return this.transcript.slice(0, this.index);
            },
            // ↓ 是否播放完成。
            finished() {
                return this.transcript.length > 0 && this.index >= this.transcript.length;
            },
            // ↓ 进度百分比。
            progress() {
                return this.transcript.length ? Math.round(this.index / this.transcript.length * 100) : 0;
            },
        },
        // ↓ 挂载：加载商品。
        mounted() {
            this.loadItems();
        },
        // ↓ 卸载：清理定时器与图表。
        beforeUnmount() {
            // ↓ 停止定时器。
            if (this.timer) clearInterval(this.timer);
            // ↓ 销毁图表。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 监听速度变化。
        watch: {
            // ↓ 播放中调整速度要立即生效。
            speed() {
                // ↓ 正在播放才重排定时器。
                if (this.running) this.schedule();
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 金额。
            money(value) {
                return money(value, this.locale);
            },
            // ↓ 商品名。
            itemName(item) {
                return pickName(item, "name", this.locale);
            },
            // ↓ 百分比。
            percent: percent,
            // ↓ 角色名。
            actorLabel(actor) {
                // ↓ 卖家。
                if (actor === "seller") return this.t("bb.roleSeller");
                // ↓ 买家。
                if (actor === "buyer") return this.t("bb.roleBuyer");
                // ↓ 系统。
                return this.t("bb.system");
            },
            // ↓ 事件文本。
            messageText(m) {
                // ↓ 双语字段。
                const texts = m.text || {};
                // ↓ 当前语言。
                return texts[this.locale] || texts.en || "";
            },
            // ↓ 加载商品。
            async loadItems() {
                // ↓ 状态。
                this.loading = true;
                // ↓ 错误清空。
                this.error = "";
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.get("/api/domain/bargain/items");
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 人格。
                    this.personas = data.personas || [];
                    // ↓ 默认商品。
                    if (!this.itemId && this.items.length) this.itemId = this.items[0].id;
                    // ↓ 同步人格。
                    this.onItemChange();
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
            // ↓ 商品变化时切换默认人格。
            onItemChange() {
                // ↓ 当前商品。
                const item = this.items.find((x) => x.id === this.itemId);
                // ↓ 不存在返回。
                if (!item) return;
                // ↓ 卖家人格。
                this.sellerKey = item.seller_persona.key;
                // ↓ 买家人格。
                this.buyerKey = item.buyer_persona.key;
            },
            // ↓ 设置速度。
            setSpeed(value) {
                // ↓ 保存。
                this.speed = value;
            },
            // ↓ 开始模拟。
            async run() {
                // ↓ 防止重复。
                if (this.running) return;
                // ↓ 清理旧状态。
                this.resetPlayback();
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.post("/api/domain/bargain/auto", {
                        item_id: this.itemId,
                        seller_persona: this.sellerKey,
                        buyer_persona: this.buyerKey,
                        max_rounds: 10,
                        locale: this.locale,
                    });
                    // ↓ 保存时间线与结果。
                    this.transcript = data.transcript || [];
                    this.result = data.result || null;
                    // ↓ 清空错误。
                    this.error = "";
                    // ↓ 开始播放。
                    this.index = 0;
                    this.running = true;
                    // ↓ 排队。
                    this.schedule();
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 排定下一条事件的播放。
            schedule() {
                // ↓ 清理旧定时器。
                if (this.timer) clearInterval(this.timer);
                // ↓ 间隔：速度越快越短，最少 120ms。
                const delay = Math.max(120, Math.round(900 / this.speed));
                // ↓ 创建定时器。
                this.timer = setInterval(() => {
                    // ↓ 还有事件则推进。
                    if (this.index < this.transcript.length) {
                        this.index += 1;
                    } else {
                        // ↓ 播放结束。
                        this.finish();
                    }
                }, delay);
            },
            // ↓ 结束播放。
            finish() {
                // ↓ 停止定时器。
                if (this.timer) clearInterval(this.timer);
                // ↓ 清空引用。
                this.timer = null;
                // ↓ 标记结束。
                this.running = false;
                // ↓ 显示全部事件。
                this.index = this.transcript.length;
                // ↓ 绘制图表。
                this.$nextTick(this.renderChart);
            },
            // ↓ 重置播放但保留数据。
            resetPlayback() {
                // ↓ 停止定时器。
                if (this.timer) clearInterval(this.timer);
                // ↓ 清空。
                this.timer = null;
                // ↓ 停止。
                this.running = false;
                // ↓ 重置索引。
                this.index = 0;
                // ↓ 清空结果。
                this.result = null;
                // ↓ 清空时间线。
                this.transcript = [];
                // ↓ 销毁图表。
                if (this.chart) {
                    this.chart.dispose();
                    this.chart = null;
                }
            },
            // ↓ 重置全部。
            reset() {
                // ↓ 停止。
                this.resetPlayback();
            },
            // ↓ 绘制模拟曲线。
            renderChart() {
                // ↓ 没有结果或容器则返回。
                if (!this.result || !this.$refs.chart) return;
                // ↓ 报价事件。
                const offers = this.transcript.filter((m) => m.price !== null && (m.action === "offer" || m.action === "accept"));
                // ↓ 最大轮次。
                const maxRound = Math.max(4, this.result.rounds, ...offers.map((m) => m.round));
                // ↓ x 轴。
                const rounds = [];
                // ↓ 生成。
                for (let i = 1; i <= maxRound; i += 1) rounds.push(i);
                // ↓ 卖家序列。
                const sellerData = rounds.map((r) => {
                    // ↓ 找卖家报价。
                    const p = offers.find((m) => m.round === r && m.actor === "seller");
                    // ↓ 返回。
                    return p ? p.price : null;
                });
                // ↓ 买家序列。
                const buyerData = rounds.map((r) => {
                    // ↓ 找买家报价。
                    const p = offers.find((m) => m.round === r && m.actor === "buyer");
                    // ↓ 返回。
                    return p ? p.price : null;
                });
                // ↓ 参考线。
                const markData = [
                    {yAxis: this.result.floor, name: this.t("bb.floor"), lineStyle: {color: "#94a3b8", type: "dashed"}},
                    {
                        yAxis: this.result.ceiling,
                        name: this.t("bb.ceiling"),
                        lineStyle: {color: "#94a3b8", type: "dotted"}
                    },
                ];
                // ↓ Rubinstein。
                if (this.result.rubinstein_price) markData.push({
                    yAxis: this.result.rubinstein_price,
                    name: "Rubinstein",
                    lineStyle: {color: "#0f766e", type: "dashed"}
                });
                // ↓ 纳什。
                if (this.result.nash_price) markData.push({
                    yAxis: this.result.nash_price,
                    name: "Nash",
                    lineStyle: {color: "#b45309", type: "dotted"}
                });
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    grid: {left: 44, right: 16, top: 30, bottom: 28},
                    tooltip: {trigger: "axis"},
                    legend: {top: 0, textStyle: {fontSize: 11, color: "#64748b"}},
                    xAxis: {type: "category", data: rounds, axisLabel: {fontSize: 10}},
                    yAxis: {type: "value", scale: true, axisLabel: {fontSize: 10}},
                    series: [
                        {
                            name: this.t("bb.roleSeller"),
                            type: "line",
                            data: sellerData,
                            connectNulls: true,
                            symbolSize: 7,
                            lineStyle: {width: 2, color: "#0f766e"},
                            itemStyle: {color: "#0f766e"}
                        },
                        {
                            name: this.t("bb.roleBuyer"),
                            type: "line",
                            data: buyerData,
                            connectNulls: true,
                            symbolSize: 7,
                            lineStyle: {width: 2, color: window.AIP.accent()},
                            itemStyle: {color: window.AIP.accent()},
                            markLine: {symbol: "none", label: {fontSize: 9}, data: markData}
                        },
                    ],
                };
                // ↓ 销毁旧实例。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.chart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、策略实验室
       ------------------------------------------------------------------ */
    const StrategyView = {
        // ↓ 组件名。
        name: "BargainStrategy",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('bb.strategyTitle') }}</h1>
            <p class="page-sub">{{ t('bb.strategySub') }}</p>
          </div>
        </div>

        <!-- ↓ 参数面板 -->
        <section class="card">
          <div class="card-head">
            <div class="card-title">{{ t('bb.parameters') }}</div>
            <span class="badge badge-accent">Rubinstein · Nash</span>
          </div>
          <div class="card-body">
            <div class="grid grid-3">
              <div class="field">
                <label class="label">{{ t('bb.item') }}</label>
                <select class="select" v-model="itemId" @change="onItemChange">
                  <option v-for="item in items" :key="item.id" :value="item.id">{{ itemName(item) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('bb.role') }}</label>
                <select class="select" v-model="role" @change="onRoleChange">
                  <option value="buyer">{{ t('bb.roleBuyer') }}</option>
                  <option value="seller">{{ t('bb.roleSeller') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('bb.budget') }}</label>
                <input class="input mono" type="number" min="1" step="1" v-model.number="budget" />
              </div>
            </div>
            <div class="grid grid-2 mt-16">
              <div class="field">
                <label class="label">{{ t('bb.deltaBuyer') }}: <span class="mono">{{ deltaBuyer.toFixed(2) }}</span></label>
                <input class="input" type="range" min="0.5" max="0.99" step="0.01" v-model.number="deltaBuyer" @change="analyze" />
                <div class="hint">{{ t('bb.deltaHint') }}</div>
              </div>
              <div class="field">
                <label class="label">{{ t('bb.deltaSeller') }}: <span class="mono">{{ deltaSeller.toFixed(2) }}</span></label>
                <input class="input" type="range" min="0.5" max="0.99" step="0.01" v-model.number="deltaSeller" @change="analyze" />
                <div class="hint">{{ t('bb.deltaHint') }}</div>
              </div>
            </div>
            <div class="row between mt-16">
              <span class="hint">{{ t('bb.strategyHint') }}</span>
              <button class="btn btn-primary" :disabled="loading" @click="analyze">
                <span v-if="loading" class="btn-spinner"></span>
                <Icon v-else name="chart" :size="15" />
                <span>{{ t('bb.calculate') }}</span>
              </button>
            </div>
          </div>
        </section>

        <!-- ↓ 接口错误提示 -->
        <div v-if="error" class="card mt-16">
          <div class="card-body between">
            <span class="small" style="color:var(--danger);">{{ error }}</span>
            <button class="btn btn-ghost btn-sm" @click="loadItems">{{ t('bb.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 加载 -->
        <div v-if="loading" class="card mt-16"><div class="table-empty">{{ t('common.loading') }}</div></div>

        <!-- ↓ 无 ZOPA -->
        <div v-else-if="result && result.feasible === false" class="card mt-16">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('bb.noZopaTitle') }}</div>
            <div class="empty-text">{{ t('bb.noZopaText') }}</div>
          </div>
        </div>

        <!-- ↓ 结果 -->
        <template v-else-if="result">
          <div class="grid grid-4 mt-16">
            <div class="card stat-card">
              <div class="stat-label">{{ t('bb.rubinsteinPrice') }}</div>
              <div class="stat-value">{{ money(result.rubinstein.price) }}</div>
              <div class="stat-foot">{{ t('bb.formula') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('bb.nashPrice') }}</div>
              <div class="stat-value">{{ money(result.nash.price) }}</div>
              <div class="stat-foot">{{ t('bb.evenSplit') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('bb.fairnessScore') }}</div>
              <div class="stat-value">{{ Math.round(result.fairness.score) }}</div>
              <div class="stat-foot">{{ t('bb.outOf100') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('bb.dealProb') }}</div>
              <div class="stat-value">{{ percent(result.deal_probability) }}%</div>
              <div class="stat-foot">{{ t('bb.referenceOnly') }}</div>
            </div>
          </div>

          <div class="split mt-16">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('bb.priceMap') }}</div>
                <span class="badge">{{ result.zopa.low }} – {{ result.zopa.high }}</span>
              </div>
              <div class="card-body"><div ref="barChart" class="chart"></div></div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('bb.explanation') }}</div></div>
              <div class="card-body">
                <div class="stack" style="gap:10px;">
                  <div v-for="(line, i) in explanation" :key="i" class="row" style="align-items:flex-start;">
                    <span class="badge">{{ i + 1 }}</span>
                    <span class="small muted">{{ line }}</span>
                  </div>
                </div>
                <div class="divider"></div>
                <div class="grid grid-2">
                  <div class="kv"><span class="faint">{{ t('bb.recommendedOpening') }}</span><span class="mono strong">{{ money(result.recommended_opening) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('bb.recommendedTarget') }}</span><span class="mono strong">{{ money(result.recommended_target) }}</span></div>
                  <div class="kv"><span class="faint">{{ t('bb.buyerShare') }}</span><span class="mono">{{ percent(result.rubinstein.buyer_share) }}%</span></div>
                  <div class="kv"><span class="faint">{{ t('bb.sellerShare') }}</span><span class="mono">{{ percent(result.rubinstein.seller_share) }}%</span></div>
                </div>
              </div>
            </section>
          </div>

          <div class="split mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('bb.sensitivity') }}</div></div>
              <div class="card-body"><div ref="lineChart" class="chart"></div></div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('bb.examples') }}</div></div>
              <div class="card-body flush">
                <table class="table">
                  <thead>
                    <tr>
                      <th>δ buyer</th>
                      <th>δ seller</th>
                      <th>{{ t('bb.price') }}</th>
                      <th>{{ t('bb.fairness') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(row, i) in result.examples" :key="i">
                      <td class="mono">{{ row.delta_buyer.toFixed(2) }}</td>
                      <td class="mono">{{ row.delta_seller.toFixed(2) }}</td>
                      <td class="mono">{{ money(row.price) }}</td>
                      <td class="mono">{{ Math.round(row.fairness) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('bb.evidence') }}</div></div>
            <div class="card-body">
              <div v-if="!result.evidence || !result.evidence.length" class="muted small">{{ t('bb.noEvidence') }}</div>
              <div v-else class="stack" style="gap:8px;">
                <div v-for="(e, i) in result.evidence" :key="i" class="small muted">
                  <span class="badge">{{ Math.round((e.score || 0) * 100) }}%</span>
                  {{ e.text }}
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
                AIP: window.AIP,   // ↓ 平台引用。
                items: [],         // ↓ 商品。
                itemId: "",        // ↓ 当前商品。
                role: "buyer",     // ↓ 角色。
                budget: 0,         // ↓ 预算。
                deltaBuyer: 0.90,  // ↓ 买家贴现因子。
                deltaSeller: 0.90, // ↓ 卖家贴现因子。
                result: null,      // ↓ 分析结果。
                loading: false,    // ↓ 加载。
                error: "",         // ↓ 错误信息。
                barChart: null,    // ↓ 柱状图。
                lineChart: null,   // ↓ 敏感性折线图。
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
            // ↓ 解释列表。
            explanation() {
                // ↓ 结果缺失。
                if (!this.result) return [];
                // ↓ 按语言取。
                return this.locale === "zh" ? (this.result.explanation_zh || []) : (this.result.explanation_en || []);
            },
        },
        // ↓ 挂载：加载商品。
        mounted() {
            this.loadItems();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 销毁柱状图。
            if (this.barChart) this.barChart.dispose();
            // ↓ 销毁折线图。
            if (this.lineChart) this.lineChart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 金额。
            money(value) {
                return money(value, this.locale);
            },
            // ↓ 百分比。
            percent: percent,
            // ↓ 商品名。
            itemName(item) {
                return pickName(item, "name", this.locale);
            },
            // ↓ 加载商品并自动分析。
            async loadItems() {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.get("/api/domain/bargain/items");
                    // ↓ 保存。
                    this.items = data.items || [];
                    // ↓ 默认商品。
                    if (!this.itemId && this.items.length) this.itemId = this.items[0].id;
                    // ↓ 预算默认。
                    this.budget = this.defaultBudget();
                    // ↓ 自动分析。
                    await this.analyze();
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 默认预算。
            defaultBudget() {
                // ↓ 当前商品。
                const item = this.items.find((x) => x.id === this.itemId);
                // ↓ 缺失。
                if (!item) return 0;
                // ↓ 买家取上限，卖家取底价。
                return this.role === "buyer" ? item.default_budget_buyer : item.default_budget_seller;
            },
            // ↓ 商品变化。
            onItemChange() {
                // ↓ 重置预算。
                this.budget = this.defaultBudget();
                // ↓ 重新分析。
                this.analyze();
            },
            // ↓ 角色变化。
            onRoleChange() {
                // ↓ 重置预算。
                this.budget = this.defaultBudget();
                // ↓ 重新分析。
                this.analyze();
            },
            // ↓ 分析。
            async analyze() {
                // ↓ 规格校验。
                if (!this.itemId) return;
                // ↓ 状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.post("/api/domain/bargain/analyze", {
                        item_id: this.itemId,
                        role: this.role,
                        budget: Number(this.budget),
                        delta_buyer: Number(this.deltaBuyer),
                        delta_seller: Number(this.deltaSeller),
                        locale: this.locale,
                    });
                    // ↓ 保存。
                    this.result = data.analysis;
                    // ↓ 绘图。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 绘制两张图。
            renderCharts() {
                // ↓ 结果缺失。
                if (!this.result) return;
                // ↓ 无 ZOPA 不画图。
                if (this.result.feasible === false) return;
                // ↓ 结果。
                const r = this.result;
                // ↓ 主题色。
                const accent = window.AIP.accent();
                // ↓ 柱状图数据：底价、纳什、Rubinstein、建议开场、标价。
                const categories = [this.t("bb.floor"), "Nash", "Rubinstein", this.t("bb.opening"), this.t("bb.ask")];
                // ↓ 数值。
                const values = [r.zopa.low, r.nash.price, r.rubinstein.price, r.recommended_opening, r.item.ask];
                // ↓ 柱状图配置。
                const barOption = {
                    backgroundColor: "transparent",
                    grid: {left: 44, right: 16, top: 20, bottom: 28},
                    tooltip: {trigger: "axis"},
                    xAxis: {type: "category", data: categories, axisLabel: {fontSize: 10}},
                    yAxis: {type: "value", scale: true, axisLabel: {fontSize: 10}},
                    series: [{
                        type: "bar",
                        data: values.map((value, index) => ({
                            value: value,
                            itemStyle: {
                                color: index === 2 ? accent : (index === 1 ? "#0f766e" : "#cbd5e1"),
                                borderRadius: [4, 4, 0, 0]
                            },
                        })),
                        barWidth: "46%",
                        label: {
                            show: true,
                            position: "top",
                            fontSize: 10,
                            formatter: (p) => money(p.value, this.locale)
                        },
                    }],
                };
                // ↓ 销毁旧柱状图。
                if (this.barChart) this.barChart.dispose();
                // ↓ 创建。
                if (this.$refs.barChart) this.barChart = window.AIP.chart(this.$refs.barChart, barOption);

                // ↓ 敏感性数据。
                const sensitivity = r.sensitivity || [];
                // ↓ 折线图配置。
                const lineOption = {
                    backgroundColor: "transparent",
                    grid: {left: 48, right: 16, top: 20, bottom: 30},
                    tooltip: {trigger: "axis"},
                    xAxis: {
                        type: "category",
                        data: sensitivity.map((p) => Number(p.delta_buyer).toFixed(2)),
                        axisLabel: {fontSize: 10},
                        name: "δ buyer",
                        nameTextStyle: {fontSize: 10}
                    },
                    yAxis: {type: "value", scale: true, axisLabel: {fontSize: 10}},
                    series: [{
                        type: "line",
                        smooth: true,
                        data: sensitivity.map((p) => p.price),
                        symbolSize: 6,
                        lineStyle: {width: 2, color: accent},
                        itemStyle: {color: accent},
                        areaStyle: {color: "rgba(180,83,9,0.08)"},
                    }],
                };
                // ↓ 销毁旧折线图。
                if (this.lineChart) this.lineChart.dispose();
                // ↓ 创建。
                if (this.$refs.lineChart) this.lineChart = window.AIP.chart(this.$refs.lineChart, lineOption);
            },
        },
    };

    /* ------------------------------------------------------------------
       五、历史记录
       ------------------------------------------------------------------ */
    const HistoryView = {
        // ↓ 组件名。
        name: "BargainHistory",
        // ↓ 模板。
        template: `
      <div class="page">
        <!-- ↓ 页头 -->
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('bb.historyTitle') }}</h1>
            <p class="page-sub">{{ t('bb.historySub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load" :disabled="loading">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
          </div>
        </div>

        <!-- ↓ 列表 -->
        <section class="card">
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="error" class="empty">
              <div class="empty-icon"><Icon name="alert" /></div>
              <div class="empty-title">{{ t('bb.error') }}</div>
              <div class="empty-text mono">{{ error }}</div>
              <button class="btn btn-ghost" @click="load">{{ t('bb.retry') }}</button>
            </div>
            <div v-else-if="rows.length === 0" class="empty">
              <div class="empty-icon"><Icon name="clock" /></div>
              <div class="empty-title">{{ t('bb.historyEmpty') }}</div>
              <div class="empty-text">{{ t('bb.historyEmptyText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('bb.item') }}</th>
                    <th>{{ t('bb.role') }}</th>
                    <th>{{ t('common.status') }}</th>
                    <th>{{ t('bb.dealPrice') }}</th>
                    <th>{{ t('bb.fairness') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in rows" :key="row.id">
                    <td>
                      <div class="row">
                        <span>{{ row.emoji }}</span>
                        <span class="strong">{{ locale === 'zh' ? row.name_zh : row.name_en }}</span>
                      </div>
                      <div class="faint small mono">{{ row.item_id }}</div>
                    </td>
                    <td><span class="badge">{{ row.role === 'buyer' ? t('bb.roleBuyer') : t('bb.roleSeller') }}</span></td>
                    <td><span class="badge" :class="statusBadge(row.status)">{{ t('bb.status.' + row.status) }}</span></td>
                    <td class="mono">{{ money(row.deal_price) }}</td>
                    <td class="mono">{{ row.status === 'deal' ? Math.round(row.fairness) : '—' }}</td>
                    <td class="faint small nowrap">{{ fmtDate(row.created_at) }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="open(row)">{{ t('bb.view') }}</button>
                        <button class="btn btn-sm btn-danger" @click="remove(row)">{{ t('common.delete') }}</button>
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
              <div class="modal-title">{{ detailTitle }}</div>
              <button class="icon-btn" @click="close"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="grid grid-2">
                <!-- ↓ 左侧：摘要与指标 -->
                <div>
                  <div class="row" style="gap:8px;flex-wrap:wrap;">
                    <span class="badge" :class="statusBadge(detail.negotiation.status)">{{ t('bb.status.' + detail.negotiation.status) }}</span>
                    <span class="badge">{{ detail.negotiation.role === 'buyer' ? t('bb.roleBuyer') : t('bb.roleSeller') }}</span>
                    <span class="badge badge-accent">{{ pickName(detail.negotiation.persona, 'name', locale) }}</span>
                  </div>
                  <div v-if="detail.negotiation.summary && detail.negotiation.summary.deal_price" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body">
                      <div class="stat-label">{{ t('bb.dealPrice') }}</div>
                      <div class="stat-value">{{ money(detail.negotiation.summary.deal_price) }}</div>
                      <div class="grid grid-2 mt-8">
                        <div class="kv"><span class="faint">{{ t('bb.buyerSurplus') }}</span><span class="mono">{{ money(detail.negotiation.summary.buyer_surplus) }}</span></div>
                        <div class="kv"><span class="faint">{{ t('bb.sellerSurplus') }}</span><span class="mono">{{ money(detail.negotiation.summary.seller_surplus) }}</span></div>
                        <div class="kv"><span class="faint">{{ t('bb.fairness') }}</span><span class="mono">{{ Math.round(detail.negotiation.summary.fairness) }}</span></div>
                        <div class="kv"><span class="faint">{{ t('bb.rounds') }}</span><span class="mono">{{ detail.negotiation.summary.rounds }}</span></div>
                        <div class="kv"><span class="faint">{{ t('bb.vsNash') }}</span><span class="mono">{{ money(detail.negotiation.summary.nash_price) }}</span></div>
                        <div class="kv"><span class="faint">{{ t('bb.vsRubinstein') }}</span><span class="mono">{{ money(detail.negotiation.summary.rubinstein_price) }}</span></div>
                      </div>
                      <p class="small muted mt-8" style="margin-bottom:0;">{{ summaryText }}</p>
                    </div>
                  </div>
                  <div class="mt-16">
                    <div class="label">{{ t('bb.metrics') }}</div>
                    <div class="kv"><span class="faint">{{ t('bb.zopa') }}</span><span class="mono">{{ money(detail.negotiation.state.zopa.low) }} – {{ money(detail.negotiation.state.zopa.high) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.fairness') }}</span><span class="mono">{{ Math.round(detail.negotiation.state.fairness.score) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('bb.privacyMasked') }}</span><span class="mono">{{ detail.negotiation.state.privacy.masked_total }}</span></div>
                  </div>
                </div>

                <!-- ↓ 右侧：消息回放 -->
                <div>
                  <div class="label">{{ t('bb.messages') }}</div>
                  <div class="chat" style="max-height:360px;">
                    <div v-for="m in detail.negotiation.messages" :key="m.id" class="bubble" :class="m.actor === 'human' ? 'user' : 'bot'">
                      <div v-if="m.price !== null" class="between" style="margin-bottom:4px;">
                        <span class="badge badge-accent mono">{{ money(m.price) }}</span>
                        <span class="faint small">{{ t('bb.action.' + m.action) }}</span>
                      </div>
                      <div>{{ messageText(m) }}</div>
                      <div class="bubble-meta">{{ actorText(m.actor) }} · {{ t('bb.round') }} {{ m.round }}</div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-danger" @click="remove(detail.negotiation)">{{ t('common.delete') }}</button>
              <button class="btn btn-ghost" @click="close">{{ t('common.close') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                AIP: window.AIP, // ↓ 平台引用。
                rows: [],        // ↓ 历史列表。
                loading: false,  // ↓ 加载状态。
                error: "",       // ↓ 错误信息。
                detail: null,    // ↓ 详情。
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
            // ↓ 详情标题。
            detailTitle() {
                // ↓ 无详情。
                if (!this.detail) return "";
                // ↓ 商品名。
                const item = this.detail.negotiation.item;
                // ↓ 拼接名称与轮次。
                return pickName(item, "name", this.locale) + " · " + this.t("bb.round") + " " + (this.detail.negotiation.round - 1);
            },
            // ↓ 摘要文本。
            summaryText() {
                // ↓ 无摘要。
                if (!this.detail || !this.detail.negotiation.summary) return "";
                // ↓ 双语。
                const texts = this.detail.negotiation.summary.texts || {};
                // ↓ 当前语言。
                return texts[this.locale] || this.detail.negotiation.summary.text || "";
            },
        },
        // ↓ 挂载：加载列表。
        mounted() {
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 通用函数。
            pickName: pickName,
            // ↓ 金额。
            money(value) {
                return money(value, this.locale);
            },
            // ↓ 状态样式。
            statusBadge: statusBadge,
            // ↓ 日期格式化。
            fmtDate(value) {
                return window.AIP.fmtDate(value);
            },
            // ↓ 角色文案：历史详情里显示“你 / AI / 系统”。
            actorText(actor) {
                // ↓ 人类。
                if (actor === "human") return this.t("bb.you");
                // ↓ AI。
                if (actor === "ai") return this.t("bb.ai");
                // ↓ 系统。
                return this.t("bb.system");
            },
            // ↓ 消息文本。
            messageText(m) {
                // ↓ 双语。
                const texts = m.texts || {};
                // ↓ 当前语言。
                return texts[this.locale] || m.text || "";
            },
            // ↓ 加载列表。
            async load() {
                // ↓ 状态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    const data = await window.AIP.api.get("/api/domain/bargain/history");
                    // ↓ 保存。
                    this.rows = data.items || [];
                } catch (err) {
                    // ↓ 记录错误并提示。
                    this.error = err.message;
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 打开详情。
            async open(row) {
                // ↓ 请求。
                try {
                    this.detail = await window.AIP.api.get("/api/domain/bargain/history/" + row.id);
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 关闭详情。
            close() {
                // ↓ 清空。
                this.detail = null;
            },
            // ↓ 删除。
            async remove(row) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("common.delete"), this.t("bb.deleteConfirm"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 请求。
                try {
                    await window.AIP.api.del("/api/domain/bargain/history/" + row.id);
                    // ↓ 关闭详情。
                    this.detail = null;
                    // ↓ 刷新。
                    this.load();
                    // ↓ 提示。
                    window.AIP.toast(window.AIP.t("toast.deleted"), "success");
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、注册页面与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入谈判工作台。
        home: "negotiate",
        // ↓ 四个业务视图。
        views: [
            {
                key: "negotiate",
                icon: "message",
                label: {en: "Negotiate", zh: "谈判工作台"},
                roles: ["user", "admin"],
                component: NegotiateView
            },
            {
                key: "simulator",
                icon: "users",
                label: {en: "Simulator", zh: "AI 对 AI 模拟"},
                roles: ["user", "admin"],
                component: SimulatorView
            },
            {
                key: "strategy",
                icon: "chart",
                label: {en: "Strategy lab", zh: "策略实验室"},
                roles: ["user", "admin"],
                component: StrategyView
            },
            {
                key: "history",
                icon: "clock",
                label: {en: "History", zh: "历史记录"},
                roles: ["user", "admin"],
                component: HistoryView
            },
        ],
        // ↓ 项目文案：键名统一以 bb. 开头，避免与平台文案冲突。
        i18n: {
            en: {
                // ↓ 页面标题。
                "bb.negotiateTitle": "Negotiation table",
                "bb.negotiateSub": "Pick a campus item, choose a side, and bargain with a Q-learning agent that protects both budgets and privacy.",
                "bb.simulatorTitle": "AI vs AI simulator",
                "bb.simulatorSub": "Watch two persona-driven Q-learning agents trade offers, adjust the playback speed, and inspect the deal.",
                "bb.strategyTitle": "Strategy lab",
                "bb.strategySub": "Compare the Rubinstein equilibrium with the Nash fair split, test patience levels, and see where the ZOPA lies.",
                "bb.historyTitle": "Negotiation history",
                "bb.historySub": "Every round is stored locally with personal identifiers masked before saving.",
                // ↓ 开始设置。
                "bb.pickItem": "Choose an item",
                "bb.items": "items",
                "bb.role": "Your role",
                "bb.roleBuyer": "I am the buyer",
                "bb.roleSeller": "I am the seller",
                "bb.budget": "Your reservation price",
                "bb.budgetPlaceholder": "Enter a number",
                "bb.budgetHintBuyer": "The maximum you are willing to pay. Offers above this should be rejected.",
                "bb.budgetHintSeller": "The minimum you will accept. Bids below this should be refused.",
                "bb.start": "Start negotiating",
                "bb.startHint": "The AI opens with an anchor offer. Rounds alternate until a deal or a walk-away.",
                "bb.howWorks": "How the table works",
                "bb.modelTag": "Q-table + minimax",
                "bb.step1": "The AI anchors first and you answer with a counter-offer.",
                "bb.step2": "A tabular Q-learning policy chooses accept, small counter, large counter, or walk away.",
                "bb.step3": "Rubinstein and Nash prices show what a fair split looks like at this moment.",
                "bb.step4": "Every message is masked for names, phones, addresses, student IDs, and accounts before storage.",
                "bb.agents": "Personas in this marketplace",
                "bb.privacyLabel": "Privacy",
                "bb.privacyText": "Names, phone numbers, addresses, student IDs, emails and account handles are replaced with typed placeholders before messages are stored or displayed. Data never leaves this machine.",
                // ↓ 聊天与操作。
                "bb.chatTitle": "Offer history",
                "bb.chatEmpty": "The AI is waiting for your first counter-offer.",
                "bb.offerPlaceholder": "Your price",
                "bb.notePlaceholder": "Optional note (it will be privacy-masked before saving)",
                "bb.send": "Send offer",
                "bb.accept": "Accept at",
                "bb.walk": "Walk away",
                "bb.newDeal": "New negotiation",
                "bb.useTarget": "Use target",
                "bb.composerHint": "Ctrl+Enter also sends. Accept closes at the AI's latest ask; walking away ends the session.",
                "bb.confirmAccept": "Close the deal at the AI's current offer?",
                "bb.confirmWalk": "End this negotiation without a deal?",
                "bb.needBudget": "Please enter a positive reservation price.",
                "bb.needOffer": "Please enter a positive offer.",
                "bb.started": "Negotiation started. The AI has made its opening offer.",
                "bb.sent": "Offer sent.",
                "bb.dealDone": "Deal reached. Review the summary.",
                "bb.walkDone": "Negotiation ended without a deal.",
                // ↓ 状态与动作。
                "bb.status.active": "Active",
                "bb.status.deal": "Deal",
                "bb.status.walked": "Walked away",
                "bb.action.offer": "offer",
                "bb.action.accept": "accept",
                "bb.action.walk": "walk away",
                "bb.action.deal": "deal",
                "bb.you": "You",
                "bb.ai": "AI",
                "bb.aiSeller": "AI seller",
                "bb.aiBuyer": "AI buyer",
                "bb.system": "System",
                "bb.round": "Round",
                "bb.price": "Price",
                "bb.ask": "Asking price",
                "bb.floor": "Seller floor",
                "bb.ceiling": "Buyer ceiling",
                "bb.cost": "Original cost",
                "bb.condition": "Condition",
                "bb.item": "Item",
                "bb.width": "width",
                "bb.points": "points",
                // ↓ 指标。
                "bb.metrics": "Live metrics",
                "bb.dealProb": "Deal probability",
                "bb.fairness": "Fairness",
                "bb.fairnessHint": "100 means an even split of the surplus; 0 means one side captured everything.",
                "bb.recommendation": "Walk-away advisor",
                "bb.target": "Target price",
                "bb.zopa": "ZOPA",
                "bb.rubinstein": "Rubinstein",
                "bb.nash": "Nash",
                "bb.aiOffer": "AI offer",
                "bb.yourOffer": "Your offer",
                "bb.concession": "Concession curve",
                "bb.agent": "Negotiation agent",
                "bb.stateKey": "State key",
                "bb.source": "Policy source",
                "bb.heuristic": "heuristic fallback",
                "bb.qAccept": "Accept",
                "bb.qSmall": "Counter small",
                "bb.qLarge": "Counter large",
                "bb.qWalk": "Walk away",
                "bb.decision.accept": "Accept",
                "bb.decision.counter": "Counter",
                "bb.decision.walk": "Walk away",
                "bb.decision.deal": "Deal",
                "bb.privacyMasked": "Masked items",
                // ↓ 摘要。
                "bb.summary": "Deal summary",
                "bb.dealPrice": "Deal price",
                "bb.buyerSurplus": "Buyer surplus",
                "bb.sellerSurplus": "Seller surplus",
                "bb.savings": "Saved vs asking",
                "bb.rounds": "Rounds",
                "bb.buyerShare": "Buyer share",
                "bb.sellerShare": "Seller share",
                "bb.vsNash": "Nash reference",
                "bb.vsRubinstein": "Rubinstein reference",
                "bb.deal": "Deal",
                // ↓ 模拟器。
                "bb.simSettings": "Simulation settings",
                "bb.sellerPersona": "Seller persona",
                "bb.buyerPersona": "Buyer persona",
                "bb.speed": "Speed",
                "bb.runSim": "Run simulation",
                "bb.running": "Running",
                "bb.reset": "Reset",
                "bb.simEmpty": "No simulation yet",
                "bb.simEmptyText": "Pick an item and two personas, then run the simulation to watch every offer.",
                "bb.simResult": "Result",
                "bb.noDeal": "No deal",
                "bb.transcript": "Offer timeline",
                // ↓ 策略实验室。
                "bb.parameters": "Parameters",
                "bb.deltaBuyer": "Buyer patience δ",
                "bb.deltaSeller": "Seller patience δ",
                "bb.deltaHint": "Values near 1 mean a patient player; near 0.5 means the deadline hurts a lot.",
                "bb.strategyHint": "Changing patience changes the Rubinstein split; the Nash price stays at the midpoint.",
                "bb.calculate": "Calculate",
                "bb.rubinsteinPrice": "Rubinstein price",
                "bb.nashPrice": "Nash fair price",
                "bb.fairnessScore": "Fairness score",
                "bb.formula": "(1−δ₂)/(1−δ₁δ₂)",
                "bb.evenSplit": "Even split of the surplus",
                "bb.outOf100": "out of 100",
                "bb.referenceOnly": "Reference only",
                "bb.priceMap": "Price map",
                "bb.explanation": "Why these numbers",
                "bb.sensitivity": "Patience sensitivity",
                "bb.examples": "Equilibrium examples",
                "bb.recommendedOpening": "Recommended opening",
                "bb.recommendedTarget": "Recommended target",
                "bb.opening": "Opening",
                "bb.evidence": "Offline knowledge evidence",
                "bb.noEvidence": "No matching passages were found in the local corpus.",
                "bb.noZopaTitle": "No zone of possible agreement",
                "bb.noZopaText": "The buyer ceiling is below the seller floor. A rational pair should not trade at this budget; try a different reservation price.",
                // ↓ 历史。
                "bb.historyEmpty": "No negotiations yet",
                "bb.historyEmptyText": "Run a negotiation in the bargaining table and it will appear here.",
                "bb.view": "View",
                "bb.deleteConfirm": "Delete this negotiation and all its offers?",
                "bb.messages": "Messages",
                // ↓ 通用状态。
                "bb.error": "Something went wrong",
                "bb.retry": "Try again",
                "bb.loading": "Loading…",
            },
            zh: {
                // ↓ 页面标题。
                "bb.negotiateTitle": "议价谈判桌",
                "bb.negotiateSub": "挑选校园二手物品、选择身份，与 Q-Learning 智能体轮流出价；它同时守住双方预算与隐私。",
                "bb.simulatorTitle": "AI 对 AI 模拟器",
                "bb.simulatorSub": "观看两个人格驱动的 Q-Learning 智能体来回还价，可调播放速度并查看成交结果。",
                "bb.strategyTitle": "策略实验室",
                "bb.strategySub": "对比 Rubinstein 均衡价与纳什公平价，调整耐心程度，观察 ZOPA 的位置。",
                "bb.historyTitle": "谈判历史",
                "bb.historySub": "每一轮都会保存在本地，并在入库前自动隐藏个人信息。",
                // ↓ 开始设置。
                "bb.pickItem": "选择商品",
                "bb.items": "件",
                "bb.role": "你的身份",
                "bb.roleBuyer": "我是买家",
                "bb.roleSeller": "我是卖家",
                "bb.budget": "你的保留价",
                "bb.budgetPlaceholder": "输入金额",
                "bb.budgetHintBuyer": "你愿意支付的最高价。高于它的报价应当拒绝。",
                "bb.budgetHintSeller": "你能接受的最低价。低于它的出价应当拒绝。",
                "bb.start": "开始谈判",
                "bb.startHint": "AI 先给出锚定报价，之后双方轮流还价，直到成交或走开。",
                "bb.howWorks": "谈判桌如何运转",
                "bb.modelTag": "Q 表 + 极小极大",
                "bb.step1": "AI 先锚定报价，你再用还价回应。",
                "bb.step2": "表格型 Q-Learning 策略选择接受、小让步、大让步或走开。",
                "bb.step3": "Rubinstein 与纳什价格告诉你此刻的公平分配大致在哪。",
                "bb.step4": "所有消息在存储前都会对姓名、电话、地址、学号与账号做脱敏。",
                "bb.agents": "这个市场里的人格",
                "bb.privacyLabel": "隐私保护",
                "bb.privacyText": "姓名、电话、地址、学号、邮箱与账号昵称在存储或展示前都会替换为带类型的占位符。数据不会离开本机。",
                // ↓ 聊天与操作。
                "bb.chatTitle": "出价记录",
                "bb.chatEmpty": "AI 正在等你的第一次还价。",
                "bb.offerPlaceholder": "你的报价",
                "bb.notePlaceholder": "可选备注（保存前会自动脱敏）",
                "bb.send": "发送报价",
                "bb.accept": "接受",
                "bb.walk": "放弃谈判",
                "bb.newDeal": "新建谈判",
                "bb.useTarget": "使用建议价",
                "bb.composerHint": "Ctrl+Enter 也可发送。接受会按 AI 最近报价成交；放弃则结束本次谈判。",
                "bb.confirmAccept": "确定按 AI 当前报价成交吗？",
                "bb.confirmWalk": "确定不成交并结束本次谈判吗？",
                "bb.needBudget": "请输入大于 0 的保留价。",
                "bb.needOffer": "请输入大于 0 的报价。",
                "bb.started": "谈判已开始，AI 已给出开场报价。",
                "bb.sent": "报价已发送。",
                "bb.dealDone": "已成交，请查看摘要。",
                "bb.walkDone": "本次谈判已结束，没有成交。",
                // ↓ 状态与动作。
                "bb.status.active": "进行中",
                "bb.status.deal": "已成交",
                "bb.status.walked": "已放弃",
                "bb.action.offer": "报价",
                "bb.action.accept": "接受",
                "bb.action.walk": "走开",
                "bb.action.deal": "成交",
                "bb.you": "你",
                "bb.ai": "AI",
                "bb.aiSeller": "AI 卖家",
                "bb.aiBuyer": "AI 买家",
                "bb.system": "系统",
                "bb.round": "轮次",
                "bb.price": "价格",
                "bb.ask": "标价",
                "bb.floor": "卖家底价",
                "bb.ceiling": "买家上限",
                "bb.cost": "原始成本",
                "bb.condition": "成色",
                "bb.item": "商品",
                "bb.width": "宽度",
                "bb.points": "个点",
                // ↓ 指标。
                "bb.metrics": "实时指标",
                "bb.dealProb": "成交概率",
                "bb.fairness": "公平度",
                "bb.fairnessHint": "100 表示剩余平均分配；0 表示一方拿走了全部剩余。",
                "bb.recommendation": "走开建议",
                "bb.target": "建议目标价",
                "bb.zopa": "ZOPA",
                "bb.rubinstein": "Rubinstein",
                "bb.nash": "纳什",
                "bb.aiOffer": "AI 报价",
                "bb.yourOffer": "你的报价",
                "bb.concession": "让步曲线",
                "bb.agent": "谈判智能体",
                "bb.stateKey": "状态键",
                "bb.source": "策略来源",
                "bb.heuristic": "启发式兜底",
                "bb.qAccept": "接受",
                "bb.qSmall": "小幅还价",
                "bb.qLarge": "大幅还价",
                "bb.qWalk": "走开",
                "bb.decision.accept": "建议接受",
                "bb.decision.counter": "继续还价",
                "bb.decision.walk": "建议走开",
                "bb.decision.deal": "已成交",
                "bb.privacyMasked": "已隐藏",
                // ↓ 摘要。
                "bb.summary": "成交摘要",
                "bb.dealPrice": "成交价",
                "bb.buyerSurplus": "买家剩余",
                "bb.sellerSurplus": "卖家剩余",
                "bb.savings": "相对标价节省",
                "bb.rounds": "轮次",
                "bb.buyerShare": "买家份额",
                "bb.sellerShare": "卖家份额",
                "bb.vsNash": "纳什参考价",
                "bb.vsRubinstein": "Rubinstein 参考价",
                "bb.deal": "成交",
                // ↓ 模拟器。
                "bb.simSettings": "模拟设置",
                "bb.sellerPersona": "卖家人格",
                "bb.buyerPersona": "买家人格",
                "bb.speed": "速度",
                "bb.runSim": "开始模拟",
                "bb.running": "运行中",
                "bb.reset": "重置",
                "bb.simEmpty": "还没有模拟",
                "bb.simEmptyText": "选择商品和两种人格，运行模拟即可逐条观看每次报价。",
                "bb.simResult": "模拟结果",
                "bb.noDeal": "未成交",
                "bb.transcript": "报价时间线",
                // ↓ 策略实验室。
                "bb.parameters": "参数",
                "bb.deltaBuyer": "买家耐心 δ",
                "bb.deltaSeller": "卖家耐心 δ",
                "bb.deltaHint": "越接近 1 表示越有耐心；接近 0.5 表示截止日期压力很大。",
                "bb.strategyHint": "改变耐心会改变 Rubinstein 分配；纳什价格始终在区间中点。",
                "bb.calculate": "计算",
                "bb.rubinsteinPrice": "Rubinstein 均衡价",
                "bb.nashPrice": "纳什公平价",
                "bb.fairnessScore": "公平度评分",
                "bb.formula": "(1−δ₂)/(1−δ₁δ₂)",
                "bb.evenSplit": "剩余平均分配",
                "bb.outOf100": "满分 100",
                "bb.referenceOnly": "仅供参考",
                "bb.priceMap": "价格地图",
                "bb.explanation": "这些数字怎么来的",
                "bb.sensitivity": "耐心敏感性",
                "bb.examples": "均衡示例",
                "bb.recommendedOpening": "建议开场价",
                "bb.recommendedTarget": "建议目标价",
                "bb.opening": "开场",
                "bb.evidence": "离线知识库依据",
                "bb.noEvidence": "本地语料中没有找到匹配段落。",
                "bb.noZopaTitle": "不存在可能达成协议的区间",
                "bb.noZopaText": "买家上限低于卖家底价。理性双方不应在这个预算下成交；请调整保留价。",
                // ↓ 历史。
                "bb.historyEmpty": "还没有谈判记录",
                "bb.historyEmptyText": "去议价谈判桌完成一次谈判，记录就会出现在这里。",
                "bb.view": "查看",
                "bb.deleteConfirm": "确定删除这场谈判及全部报价吗？",
                "bb.messages": "消息回放",
                // ↓ 通用状态。
                "bb.error": "加载失败",
                "bb.retry": "重试",
                "bb.loading": "加载中…",
            },
        },
    };
})();
