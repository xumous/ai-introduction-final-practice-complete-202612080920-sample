/* ==========================================================================
   pages.js —— 智能家居中央控制大脑的业务页面

   四个视图：
   1. Control center：自然语言指令栏、房间标签、设备卡片（开关/滑块）、场景按钮、
      冲突横幅、活动日志与能耗快照；
   2. Scene builder：创建/编辑/删除自定义场景，内置场景只读；
   3. Energy：ECharts 24 小时曲线、设备分解、Q-Learning 节能建议；
   4. Method：意图分类、槽位填充、设备知识图谱、规则引擎与 Q-Learning 指标。

   平台能力通过 window.AIP 访问（shell.js 在页面运行后才创建这些对象，
   因此组件内不能提前解构，只能在方法/计算属性中读取）。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：拼写错误、隐式全局变量会立即报错。

    /* ------------------------------------------------------------------
       通用辅助函数
       ------------------------------------------------------------------ */

    // ↓ 把小时数字格式化成 “08:00” 形式。
    function hourLabel(hour) {
        // ↓ 补零到两位。
        const text = String(hour);
        // ↓ 拼接。
        return (text.length < 2 ? "0" + text : text) + ":00";
    }

    // ↓ 保留一位小数的数字格式（接口返回值可能是字符串）。
    function one(value) {
        // ↓ 转数字。
        const num = Number(value);
        // ↓ 非数字兜底。
        if (isNaN(num)) return "—";
        // ↓ 保留一位。
        return num.toFixed(1);
    }

    // ↓ 活动类型对应的徽标样式。
    function kindBadge(kind) {
        // ↓ 冲突红色。
        if (kind === "conflict") return "badge-danger";
        // ↓ 场景强调色。
        if (kind === "scene") return "badge-accent";
        // ↓ 设备蓝色。
        if (kind === "device") return "badge-info";
        // ↓ 系统成功色。
        return "badge-success";
    }

    // ↓ 规则/冲突严重度对应的徽标样式。
    function severityBadge(severity) {
        // ↓ 危险。
        if (severity === "danger") return "badge-danger";
        // ↓ 警告。
        if (severity === "warning") return "badge-warning";
        // ↓ 其它为信息。
        return "badge-info";
    }

    // ↓ 允许在场景编辑器中出现的设备类型（传感器只读，不参与场景动作）。
    const SCENE_DEVICE_TYPES = ["light", "ac", "curtain", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge", "door_lock"];

    // ↓ 场景可选图标（必须是平台内置图标名）。
    const SCENE_ICONS = ["spark", "play", "moon", "sun", "home", "book", "key", "shield", "clock"];

    /* ------------------------------------------------------------------
       一、控制中心
       ------------------------------------------------------------------ */
    const ControlCenter = {
        // ↓ 组件名。
        name: "SmartHomeControl",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('sh.title') }}</h1>
            <p class="page-sub">{{ t('sh.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('sh.modelBadge') }} {{ Math.round((stats?.model.intent_accuracy || 0) * 100) }}%</span>
            <button class="btn btn-ghost" @click="loadAll"><Icon name="refresh" :size="15" /> {{ t('sh.refresh') }}</button>
          </div>
        </div>

        <!-- ↓ 加载状态 -->
        <div v-if="loading" class="card">
          <div class="card-body muted small">{{ t('sh.loadingDevices') }}</div>
        </div>
        <!-- ↓ 加载失败 -->
        <div v-else-if="loadError" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('sh.loadFailed') }}</div>
            <div class="empty-text">{{ loadError }}</div>
            <button class="btn btn-primary" @click="loadAll">{{ t('sh.retry') }}</button>
          </div>
        </div>

        <template v-else>
          <!-- ↓ 自然语言指令栏 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('sh.commandTitle') }}</div>
              <span class="badge">{{ t('sh.offline') }}</span>
            </div>
            <div class="card-body">
              <div class="row" style="gap:8px;align-items:stretch;">
                <input class="input" style="flex:1;" v-model="commandText" @keydown.enter="sendCommand" :placeholder="t('sh.commandPlaceholder')" :disabled="sending" />
                <button class="btn btn-primary" :disabled="sending || !commandText.trim()" @click="sendCommand">
                  <span v-if="sending" class="btn-spinner"></span>
                  <Icon v-else name="send" :size="15" />
                  <span>{{ t('sh.send') }}</span>
                </button>
              </div>

              <!-- ↓ 推荐指令 -->
              <div class="row" style="flex-wrap:wrap;gap:6px;margin-top:10px;">
                <span class="faint small">{{ t('sh.try') }}</span>
                <button v-for="item in suggestions" :key="item.text_en" class="chip" :disabled="sending" @click="useSuggestion(item)">
                  {{ locale === 'zh' ? item.text_zh : item.text_en }}
                </button>
              </div>

              <!-- ↓ 解析结果 -->
              <div v-if="parsed" class="card mt-16" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:12px 14px;">
                  <div class="row between" style="flex-wrap:wrap;gap:8px;">
                    <div class="row" style="gap:8px;">
                      <span class="badge badge-accent">{{ parsed.label[locale] || parsed.label.en }}</span>
                      <span class="mono small faint">{{ parsed.intent }}</span>
                      <span class="badge" :class="parsed.source === 'model' ? 'badge-success' : 'badge-warning'">{{ sourceLabel(parsed.source) }}</span>
                    </div>
                    <span class="mono small">{{ t('sh.confidence') }} {{ Math.round(parsed.confidence * 100) }}%</span>
                  </div>
                  <div class="bar mt-8"><div class="bar-fill" :style="{ width: Math.round(parsed.confidence * 100) + '%' }"></div></div>
                  <div class="row" style="flex-wrap:wrap;gap:6px;margin-top:8px;">
                    <span class="chip">{{ t('sh.room') }}: {{ slotsText.room }}</span>
                    <span class="chip">{{ t('sh.device') }}: {{ slotsText.device }}</span>
                    <span class="chip">{{ t('sh.value') }}: {{ slotsText.value }}</span>
                    <span class="chip" v-if="parsed.probabilities && parsed.probabilities.length">
                      {{ t('sh.secondGuess') }}: {{ parsed.probabilities[1] ? (parsed.probabilities[1].label[locale] || parsed.probabilities[1].label.en) : '—' }} {{ parsed.probabilities[1] ? Math.round(parsed.probabilities[1].probability * 100) + '%' : '' }}
                    </span>
                  </div>
                  <p v-if="lastMessage" class="small mt-8" style="margin-bottom:0;">{{ lastMessage }}</p>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 冲突横幅 -->
          <section v-if="conflicts.length" class="card mt-16" style="border-color:var(--danger);">
            <div class="card-head">
              <div class="card-title" style="color:var(--danger);"><Icon name="alert" :size="16" /> {{ t('sh.conflictTitle') }}</div>
              <button class="btn btn-sm btn-ghost" @click="conflicts = []">{{ t('sh.dismiss') }}</button>
            </div>
            <div class="card-body">
              <div v-for="(item, i) in conflicts" :key="item.id + '-' + i" class="row" style="align-items:flex-start;gap:8px;margin-bottom:6px;">
                <span class="badge" :class="severityBadge(item.severity)">{{ item.severity }}</span>
                <span class="small">{{ locale === 'zh' ? item.message_zh : item.message_en }}</span>
              </div>
            </div>
          </section>

          <!-- ↓ 规则说明 -->
          <section v-if="notes.length" class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('sh.ruleNotes') }}</div></div>
            <div class="card-body">
              <div v-for="(item, i) in notes" :key="item.id + '-' + i" class="row" style="align-items:flex-start;gap:8px;margin-bottom:6px;">
                <span class="badge badge-info">{{ t('sh.automation') }}</span>
                <span class="small muted">{{ locale === 'zh' ? item.message_zh : item.message_en }}</span>
              </div>
            </div>
          </section>

          <!-- ↓ 场景快捷按钮 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('sh.scenes') }}</div>
              <button class="btn btn-sm btn-ghost" @click="goBuilder"><Icon name="edit" :size="14" /> {{ t('sh.builder') }}</button>
            </div>
            <div class="card-body">
              <div v-if="scenes.length === 0" class="muted small">{{ t('sh.noScenes') }}</div>
              <div v-else class="row" style="flex-wrap:wrap;gap:8px;">
                <button v-for="scene in scenes" :key="scene.key" class="btn btn-ghost btn-sm" :disabled="sceneBusy === scene.key" @click="applyScene(scene)">
                  <span v-if="sceneBusy === scene.key" class="btn-spinner"></span>
                  <Icon v-else :name="scene.icon" :size="14" />
                  <span>{{ locale === 'zh' ? scene.name_zh : scene.name_en }}</span>
                  <span class="badge">{{ scene.action_count }}</span>
                </button>
              </div>
            </div>
          </section>

          <div class="split mt-16">
            <!-- ↓ 左栏：房间与设备 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('sh.devices') }}</div>
                <span class="badge">{{ activeCount }} / {{ devices.length }} {{ t('sh.active') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 房间标签 -->
                <div class="row" style="flex-wrap:wrap;gap:6px;margin-bottom:14px;">
                  <button v-for="room in rooms" :key="room.id" class="btn btn-sm" :class="activeRoom === room.id ? 'btn-primary' : 'btn-ghost'" @click="activeRoom = room.id">
                    <Icon :name="room.icon" :size="14" />
                    <span>{{ locale === 'zh' ? room.name_zh : room.name_en }}</span>
                    <span class="badge">{{ room.active_count }}/{{ room.device_count }}</span>
                  </button>
                </div>

                <!-- ↓ 设备卡片 -->
                <div v-if="roomDevices.length === 0" class="empty">
                  <div class="empty-icon"><Icon name="grid" /></div>
                  <div class="empty-title">{{ t('sh.noDevices') }}</div>
                </div>
                <div v-else class="grid grid-2">
                  <div v-for="d in roomDevices" :key="d.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 13px;">
                      <div class="row between" style="align-items:flex-start;">
                        <div class="row" style="gap:9px;align-items:flex-start;">
                          <span class="badge" style="padding:6px;"><Icon :name="d.icon" :size="15" /></span>
                          <div>
                            <div class="strong small">{{ deviceName(d) }}</div>
                            <div class="faint small">{{ roomName(d) }}</div>
                          </div>
                        </div>
                        <span class="badge" :class="d.online ? (d.active ? 'badge-success' : '') : 'badge-danger'">{{ d.online ? stateText(d) : 'offline' }}</span>
                      </div>

                      <!-- ↓ 灯光：开关 + 亮度滑块 -->
                      <template v-if="d.type === 'light'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="isOn(d) ? 'btn-primary' : 'btn-ghost'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="power" :size="13" /> {{ isOn(d) ? t('sh.on') : t('sh.off') }}
                          </button>
                          <span class="mono small">{{ d.state.brightness }}%</span>
                        </div>
                        <input type="range" min="1" max="100" :value="d.state.brightness" :disabled="busy[d.id] || !isOn(d)" @change="setField(d, 'brightness', $event.target.value)" style="width:100%;margin-top:8px;accent-color:var(--accent);" />
                      </template>

                      <!-- ↓ 空调：开关 + 温度 + 模式 -->
                      <template v-else-if="d.type === 'ac'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="isOn(d) ? 'btn-primary' : 'btn-ghost'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="power" :size="13" /> {{ isOn(d) ? t('sh.on') : t('sh.off') }}
                          </button>
                          <span class="mono small">{{ d.state.temperature }}°C · {{ modeLabel(d.state.mode) }}</span>
                        </div>
                        <input type="range" min="16" max="30" :value="d.state.temperature" :disabled="busy[d.id] || !isOn(d)" @change="setField(d, 'temperature', $event.target.value)" style="width:100%;margin-top:8px;accent-color:var(--accent);" />
                        <div class="row" style="gap:5px;margin-top:6px;">
                          <button v-for="m in ['cool','heat','fan']" :key="m" class="chip" :class="d.state.mode === m ? 'badge-accent' : ''" :disabled="busy[d.id] || !isOn(d)" @click="setField(d, 'mode', m)">{{ modeLabel(m) }}</button>
                        </div>
                      </template>

                      <!-- ↓ 窗帘：打开/关闭 + 位置 -->
                      <template v-else-if="d.type === 'curtain'">
                        <div class="row between mt-8">
                          <div class="row" style="gap:5px;">
                            <button class="btn btn-sm btn-ghost" :disabled="busy[d.id]" @click="setField(d, 'position', 100)">{{ t('sh.open') }}</button>
                            <button class="btn btn-sm btn-ghost" :disabled="busy[d.id]" @click="setField(d, 'position', 0)">{{ t('sh.closed') }}</button>
                          </div>
                          <span class="mono small">{{ d.state.position }}%</span>
                        </div>
                        <input type="range" min="0" max="100" :value="d.state.position" :disabled="busy[d.id]" @change="setField(d, 'position', $event.target.value)" style="width:100%;margin-top:8px;accent-color:var(--accent);" />
                      </template>

                      <!-- ↓ 电视 / 音箱：开关 + 音量 -->
                      <template v-else-if="d.type === 'tv' || d.type === 'speaker'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="isOn(d) ? 'btn-primary' : 'btn-ghost'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="power" :size="13" /> {{ isOn(d) ? t('sh.on') : t('sh.off') }}
                          </button>
                          <span class="mono small">{{ t('sh.volume') }} {{ d.state.volume }}%</span>
                        </div>
                        <input type="range" min="0" max="100" :value="d.state.volume" :disabled="busy[d.id] || !isOn(d)" @change="setField(d, 'volume', $event.target.value)" style="width:100%;margin-top:8px;accent-color:var(--accent);" />
                      </template>

                      <!-- ↓ 净化器：开关 + 档位 -->
                      <template v-else-if="d.type === 'purifier'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="isOn(d) ? 'btn-primary' : 'btn-ghost'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="power" :size="13" /> {{ isOn(d) ? t('sh.on') : t('sh.off') }}
                          </button>
                          <span class="mono small">PM2.5 {{ d.state.pm25 }} · {{ d.state.fan }}</span>
                        </div>
                        <div class="row" style="gap:5px;margin-top:6px;">
                          <button v-for="f in ['low','auto','high']" :key="f" class="chip" :class="d.state.fan === f ? 'badge-accent' : ''" :disabled="busy[d.id] || !isOn(d)" @click="setField(d, 'fan', f)">{{ fanLabel(f) }}</button>
                        </div>
                      </template>

                      <!-- ↓ 热水器：开关 + 温度 -->
                      <template v-else-if="d.type === 'water_heater'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="isOn(d) ? 'btn-primary' : 'btn-ghost'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="power" :size="13" /> {{ isOn(d) ? t('sh.on') : t('sh.off') }}
                          </button>
                          <span class="mono small">{{ d.state.temperature }}°C</span>
                        </div>
                        <input type="range" min="35" max="75" :value="d.state.temperature" :disabled="busy[d.id] || !isOn(d)" @change="setField(d, 'temperature', $event.target.value)" style="width:100%;margin-top:8px;accent-color:var(--accent);" />
                      </template>

                      <!-- ↓ 风扇 / 油烟机：开关 + 档位 -->
                      <template v-else-if="d.type === 'fan' || d.type === 'hood'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="isOn(d) ? 'btn-primary' : 'btn-ghost'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="power" :size="13" /> {{ isOn(d) ? t('sh.on') : t('sh.off') }}
                          </button>
                          <span class="mono small">{{ t('sh.speed') }} {{ d.state.speed }}</span>
                        </div>
                        <div class="row" style="gap:5px;margin-top:6px;">
                          <button v-for="s in [1,2,3]" :key="s" class="chip" :class="d.state.speed === s ? 'badge-accent' : ''" :disabled="busy[d.id] || !isOn(d)" @click="setField(d, 'speed', s)">{{ s }}</button>
                        </div>
                      </template>

                      <!-- ↓ 门锁 -->
                      <template v-else-if="d.type === 'door_lock'">
                        <div class="row between mt-8">
                          <button class="btn btn-sm" :class="d.state.locked ? 'btn-primary' : 'btn-danger'" :disabled="busy[d.id]" @click="toggleDevice(d)">
                            <Icon name="key" :size="13" /> {{ d.state.locked ? t('sh.locked') : t('sh.unlocked') }}
                          </button>
                          <span class="faint small">{{ t('sh.battery') }} {{ d.state.battery }}%</span>
                        </div>
                      </template>

                      <!-- ↓ 冰箱：只读温度 -->
                      <template v-else-if="d.type === 'fridge'">
                        <div class="row between mt-8">
                          <span class="badge badge-success">{{ t('sh.protected') }}</span>
                          <span class="mono small">{{ d.state.temperature }}°C</span>
                        </div>
                      </template>

                      <!-- ↓ 传感器：读数 + 模拟开关 -->
                      <template v-else-if="d.type === 'sensor'">
                        <div class="row between mt-8">
                          <span class="small muted">{{ sensorText(d) }}</span>
                          <span class="faint small">{{ t('sh.battery') }} {{ d.state.battery }}%</span>
                        </div>
                        <div v-if="d.simulate" class="row" style="gap:5px;margin-top:6px;">
                          <template v-if="d.sensor_kind === 'window'">
                            <button class="btn btn-sm btn-ghost" :disabled="busy[d.id] || d.state.value === 'open'" @click="setField(d, 'value', 'open')">{{ t('sh.open') }}</button>
                            <button class="btn btn-sm btn-ghost" :disabled="busy[d.id] || d.state.value === 'closed'" @click="setField(d, 'value', 'closed')">{{ t('sh.closed') }}</button>
                          </template>
                          <template v-else-if="d.sensor_kind === 'smoke'">
                            <button class="btn btn-sm btn-danger" :disabled="busy[d.id] || d.state.value === 'alarm'" @click="setField(d, 'value', 'alarm')">{{ t('sh.alarm') }}</button>
                            <button class="btn btn-sm btn-ghost" :disabled="busy[d.id] || d.state.value === 'clear'" @click="setField(d, 'value', 'clear')">{{ t('sh.clear') }}</button>
                          </template>
                        </div>
                      </template>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 右栏：活动与能耗 -->
            <div class="stack">
              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('sh.activity') }}</div>
                  <span class="badge">{{ activity.length }}</span>
                </div>
                <div class="card-body" style="max-height:360px;overflow-y:auto;">
                  <div v-if="activity.length === 0" class="muted small">{{ t('sh.noActivity') }}</div>
                  <div v-for="item in activity" :key="item.id" class="row" style="align-items:flex-start;gap:8px;margin-bottom:10px;">
                    <span class="badge" :class="kindBadge(item.kind)">{{ kindLabel(item.kind) }}</span>
                    <div>
                      <div class="small">{{ locale === 'zh' ? item.message_zh : item.message_en }}</div>
                      <div class="faint small">{{ fmtDate(item.created_at) }}</div>
                    </div>
                  </div>
                </div>
              </section>

              <section class="card">
                <div class="card-head">
                  <div class="card-title">{{ t('sh.energySnapshot') }}</div>
                  <button class="btn btn-sm btn-ghost" @click="goEnergy"><Icon name="chart" :size="14" /> {{ t('sh.viewEnergy') }}</button>
                </div>
                <div class="card-body">
                  <div v-if="!stats" class="muted small">{{ t('sh.loading') }}</div>
                  <template v-else>
                    <div class="kv"><span class="faint">{{ t('sh.baseline') }}</span><span class="mono">{{ one(stats.energy.baseline_kwh) }} kWh</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.current') }}</span><span class="mono">{{ one(stats.energy.current_kwh) }} kWh</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.policy') }}</span><span class="mono">{{ one(stats.energy.policy_kwh) }} kWh</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.savings') }}</span><span class="mono" style="color:var(--success);">{{ one(stats.energy.savings_pct) }}%</span></div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: Math.max(0, Math.min(100, stats.energy.savings_pct)) + '%' }"></div></div>
                    <div class="row between mt-8">
                      <span class="faint small">{{ t('sh.active') }} {{ stats.active_devices }} / {{ stats.devices }}</span>
                      <span class="faint small">{{ t('sh.conflictsCount') }} {{ stats.conflicts }}</span>
                    </div>
                  </template>
                </div>
              </section>

              <section class="card">
                <div class="card-head"><div class="card-title">{{ t('sh.quickStats') }}</div></div>
                <div class="card-body">
                  <div v-if="!stats" class="muted small">{{ t('sh.loading') }}</div>
                  <template v-else>
                    <div class="kv"><span class="faint">{{ t('sh.commands') }}</span><span class="mono">{{ stats.commands }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.sceneRuns') }}</span><span class="mono">{{ stats.scene_runs }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.customScenes') }}</span><span class="mono">{{ stats.custom_scenes }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.intentAccuracy') }}</span><span class="mono">{{ Math.round(stats.model.intent_accuracy * 100) }}%</span></div>
                  </template>
                </div>
              </section>
            </div>
          </div>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 指令输入。
                commandText: "",
                // ↓ 是否正在发送指令。
                sending: false,
                // ↓ 最近一次解析结果。
                parsed: null,
                // ↓ 最近一次反馈消息。
                lastMessage: "",
                // ↓ 冲突列表。
                conflicts: [],
                // ↓ 规则联动说明。
                notes: [],
                // ↓ 推荐指令。
                suggestions: [],
                // ↓ 场景列表。
                scenes: [],
                // ↓ 正在执行的场景 key。
                sceneBusy: "",
                // ↓ 房间。
                rooms: [],
                // ↓ 扁平设备列表。
                devices: [],
                // ↓ 当前房间。
                activeRoom: "living_room",
                // ↓ 活动日志。
                activity: [],
                // ↓ 统计与能耗快照。
                stats: null,
                // ↓ 设备操作忙碌表（device id → bool）。
                busy: {},
                // ↓ 页面加载状态。
                loading: true,
                // ↓ 加载错误。
                loadError: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 当前房间的设备。
            roomDevices() {
                // ↓ 过滤。
                return this.devices.filter((d) => d.room === this.activeRoom);
            },
            // ↓ 正在耗电的设备数量。
            activeCount() {
                // ↓ 可耗电类型。
                const types = ["light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge"];
                // ↓ 过滤并计数。
                return this.devices.filter((d) => types.indexOf(d.type) >= 0 && d.state.power === "on").length;
            },
            // ↓ 槽位展示文本。
            slotsText() {
                // ↓ 空值兜底。
                if (!this.parsed) return {room: "—", device: "—", value: "—"};
                // ↓ 槽位。
                const slots = this.parsed.slots || {};
                // ↓ 房间名。
                const room = slots.room ? this.roomLabel(slots.room) : this.t("sh.any");
                // ↓ 设备类型。
                const device = slots.device_type ? this.typeLabel(slots.device_type) : this.t("sh.any");
                // ↓ 数值。
                const value = slots.value !== null && slots.value !== undefined ? String(slots.value) + (slots.unit === "temperature" ? "°C" : (slots.unit === "percent" || slots.unit === "volume" ? "%" : "")) : "—";
                // ↓ 返回。
                return {room: room, device: device, value: value};
            },
        },
        // ↓ 挂载：加载全部数据。
        mounted() {
            // ↓ 加载。
            this.loadAll();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用辅助函数。
            one: one,
            // ↓ 活动徽标。
            kindBadge: kindBadge,
            // ↓ 严重度徽标。
            severityBadge: severityBadge,
            // ↓ 时间格式化。
            fmtDate() {
                // ↓ 复用平台实现。
                return window.AIP.fmtDate.apply(null, arguments);
            },
            // ↓ 设备显示名。
            deviceName(device) {
                // ↓ 语言。
                return this.locale === "zh" ? device.name_zh : device.name_en;
            },
            // ↓ 房间显示名。
            roomName(device) {
                // ↓ 语言。
                return this.locale === "zh" ? device.room_name_zh : device.room_name_en;
            },
            // ↓ 房间 id → 名称。
            roomLabel(roomId) {
                // ↓ 查找。
                const room = this.rooms.find((r) => r.id === roomId);
                // ↓ 返回。
                return room ? (this.locale === "zh" ? room.name_zh : room.name_en) : roomId;
            },
            // ↓ 设备类型标签。
            typeLabel(type) {
                // ↓ 翻译键。
                return this.t("sh.type." + type);
            },
            // ↓ 模式标签。
            modeLabel(mode) {
                // ↓ 翻译键。
                return this.t("sh.mode." + mode);
            },
            // ↓ 风扇档位标签。
            fanLabel(fan) {
                // ↓ 翻译键。
                return this.t("sh.fan." + fan);
            },
            // ↓ 来源标签。
            sourceLabel(source) {
                // ↓ 模型。
                if (source === "model") return this.t("sh.sourceModel");
                // ↓ 规则。
                if (source === "rule") return this.t("sh.sourceRule");
                // ↓ 混合。
                if (source === "model+rule") return this.t("sh.sourceMixed");
                // ↓ 兜底。
                return this.t("sh.sourceFallback");
            },
            // ↓ 活动类型标签。
            kindLabel(kind) {
                // ↓ 翻译键。
                return this.t("sh.kind." + kind);
            },
            // ↓ 是否开启。
            isOn(device) {
                // ↓ 功率设备。
                if (["light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge"].indexOf(device.type) >= 0) {
                    // ↓ 看 power。
                    return device.state.power === "on";
                }
                // ↓ 窗帘。
                if (device.type === "curtain") {
                    // ↓ 位置大于 0。
                    return Number(device.state.position) > 0;
                }
                // ↓ 门锁。
                if (device.type === "door_lock") {
                    // ↓ 上锁。
                    return !!device.state.locked;
                }
                // ↓ 传感器始终在线。
                return true;
            },
            // ↓ 设备状态摘要。
            stateText(device) {
                // ↓ 状态。
                const st = device.state || {};
                // ↓ 语言。
                const zh = this.locale === "zh";
                // ↓ 灯光。
                if (device.type === "light") return st.power === "on" ? (zh ? "开 · " : "On · ") + st.brightness + "%" : this.t("sh.off");
                // ↓ 空调。
                if (device.type === "ac") return st.power === "on" ? this.modeLabel(st.mode) + " · " + st.temperature + "°C" : this.t("sh.off");
                // ↓ 窗帘。
                if (device.type === "curtain") return this.t("sh.position") + " " + st.position + "%";
                // ↓ 电视/音箱。
                if (device.type === "tv" || device.type === "speaker") return st.power === "on" ? (zh ? "开 · 音量 " : "On · vol ") + st.volume + "%" : this.t("sh.off");
                // ↓ 净化器。
                if (device.type === "purifier") return st.power === "on" ? this.fanLabel(st.fan) : this.t("sh.off");
                // ↓ 热水器。
                if (device.type === "water_heater") return st.power === "on" ? st.temperature + "°C" : this.t("sh.off");
                // ↓ 风扇/油烟机。
                if (device.type === "fan" || device.type === "hood") return st.power === "on" ? this.t("sh.speed") + " " + st.speed : this.t("sh.off");
                // ↓ 冰箱。
                if (device.type === "fridge") return st.temperature + "°C";
                // ↓ 门锁。
                if (device.type === "door_lock") return st.locked ? this.t("sh.locked") : this.t("sh.unlocked");
                // ↓ 传感器。
                return this.sensorText(device);
            },
            // ↓ 传感器读数。
            sensorText(device) {
                // ↓ 状态。
                const st = device.state || {};
                // ↓ 窗户。
                if (device.sensor_kind === "window") return st.value === "open" ? this.t("sh.open") : this.t("sh.closed");
                // ↓ 烟雾。
                if (device.sensor_kind === "smoke") return st.value === "alarm" ? this.t("sh.alarm") : this.t("sh.clear");
                // ↓ 水浸。
                if (device.sensor_kind === "leak") return st.value === "wet" ? this.t("sh.wet") : this.t("sh.dry");
                // ↓ 人体。
                if (device.sensor_kind === "motion") return st.motion === "active" ? this.t("sh.motion") : this.t("sh.idle");
                // ↓ 温湿度。
                if (device.sensor_kind === "climate") return (st.temperature || "—") + "°C · " + (st.humidity || "—") + "%";
                // ↓ 湿度。
                if (device.sensor_kind === "humidity") return (st.humidity || "—") + "%";
                // ↓ CO2。
                if (device.sensor_kind === "co2") return (st.co2 || "—") + " ppm";
                // ↓ 兜底。
                return st.value || "—";
            },
            // ↓ 加载全部数据。
            async loadAll() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清错误。
                this.loadError = "";
                // ↓ 并行请求。
                try {
                    // ↓ 设备、建议、场景、活动、统计。
                    await Promise.all([this.loadDevices(), this.loadSuggestions(), this.loadScenes(), this.loadActivity(), this.loadStats()]);
                } catch (err) {
                    // ↓ 记录错误。
                    this.loadError = err.message;
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
            // ↓ 加载设备。
            async loadDevices() {
                // ↓ 请求。
                const data = await window.AIP.api.get("/api/domain/home/devices");
                // ↓ 房间。
                this.rooms = data.rooms || [];
                // ↓ 设备。
                this.devices = data.devices || [];
                // ↓ 当前房间不存在则回退到第一个。
                if (this.rooms.length && !this.rooms.some((r) => r.id === this.activeRoom)) {
                    // ↓ 回退。
                    this.activeRoom = this.rooms[0].id;
                }
            },
            // ↓ 加载推荐指令。
            async loadSuggestions() {
                // ↓ 请求。
                const data = await window.AIP.api.get("/api/domain/home/suggestions");
                // ↓ 保存。
                this.suggestions = data.items || [];
            },
            // ↓ 加载场景。
            async loadScenes() {
                // ↓ 请求。
                const data = await window.AIP.api.get("/api/domain/home/scenes");
                // ↓ 保存。
                this.scenes = data.items || [];
            },
            // ↓ 加载活动。
            async loadActivity() {
                // ↓ 请求。
                const data = await window.AIP.api.get("/api/domain/home/activity?limit=30");
                // ↓ 保存。
                this.activity = data.items || [];
            },
            // ↓ 加载统计。
            async loadStats() {
                // ↓ 请求。
                this.stats = await window.AIP.api.get("/api/domain/home/stats");
            },
            // ↓ 使用推荐指令。
            useSuggestion(item) {
                // ↓ 填入输入框。
                this.commandText = this.locale === "zh" ? item.text_zh : item.text_en;
                // ↓ 立即发送。
                this.sendCommand();
            },
            // ↓ 发送指令。
            async sendCommand() {
                // ↓ 空文本或正在发送则返回。
                if (!this.commandText.trim() || this.sending) return;
                // ↓ 保存文本。
                const text = this.commandText.trim();
                // ↓ 进入发送状态。
                this.sending = true;
                // ↓ 清空上次冲突。
                this.conflicts = [];
                // ↓ 清空说明。
                this.notes = [];
                // ↓ 请求。
                try {
                    // ↓ 调用接口。
                    const data = await window.AIP.api.post("/api/domain/home/command", {text: text});
                    // ↓ 保存解析。
                    this.parsed = data.parsed;
                    // ↓ 保存消息（按语言）。
                    this.lastMessage = this.locale === "zh" ? data.message.zh : data.message.en;
                    // ↓ 保存冲突。
                    this.conflicts = data.conflicts || [];
                    // ↓ 保存说明。
                    this.notes = data.notes || [];
                    // ↓ 清空输入。
                    this.commandText = "";
                    // ↓ 刷新设备与日志。
                    await Promise.all([this.loadDevices(), this.loadActivity(), this.loadStats(), this.loadScenes()]);
                    // ↓ 初始化当前房间为场景涉及的房间（更直观）。
                    const slotRoom = data.parsed.slots && data.parsed.slots.room;
                    // ↓ 有房间则切换。
                    if (slotRoom && this.rooms.some((r) => r.id === slotRoom)) {
                        // ↓ 切换。
                        this.activeRoom = slotRoom;
                    }
                    // ↓ 提示。
                    if (data.status === "blocked") {
                        // ↓ 阻断用错误提示。
                        window.AIP.toast(this.lastMessage, "error");
                    } else if (data.not_found || data.status === "noop") {
                        // ↓ 未找到/无动作。
                        window.AIP.toast(this.lastMessage, "info");
                    } else {
                        // ↓ 成功。
                        window.AIP.toast(this.lastMessage, "success");
                    }
                } catch (err) {
                    // ↓ 错误提示。
                    window.AIP.toast(err.message, "error");
                    // ↓ 清空解析。
                    this.parsed = null;
                } finally {
                    // ↓ 结束。
                    this.sending = false;
                }
            },
            // ↓ 切换设备开关。
            async toggleDevice(device) {
                // ↓ 标记忙碌。
                this.busy = Object.assign({}, this.busy, {[device.id]: true});
                // ↓ 请求体。
                const body = device.type === "door_lock" ? {set: {locked: !device.state.locked}} : {set: {power: this.isOn(device) ? "off" : "on"}};
                // ↓ 请求。
                try {
                    // ↓ 更新。
                    await window.AIP.api.patch("/api/domain/home/devices/" + device.id, body);
                    // ↓ 刷新。
                    await Promise.all([this.loadDevices(), this.loadActivity(), this.loadStats()]);
                    // ↓ 提示。
                    window.AIP.toast(this.t("sh.deviceUpdated"), "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 解除忙碌。
                    this.busy = Object.assign({}, this.busy, {[device.id]: false});
                }
            },
            // ↓ 写入单个字段。
            async setField(device, key, value) {
                // ↓ 数值字段转数字。
                const numeric = ["brightness", "temperature", "position", "volume", "speed"];
                // ↓ 转换。
                const parsedValue = numeric.indexOf(key) >= 0 ? Number(value) : value;
                // ↓ 忙碌。
                this.busy = Object.assign({}, this.busy, {[device.id]: true});
                // ↓ 请求。
                try {
                    // ↓ 更新。
                    await window.AIP.api.patch("/api/domain/home/devices/" + device.id, {set: {[key]: parsedValue}});
                    // ↓ 刷新。
                    await Promise.all([this.loadDevices(), this.loadActivity(), this.loadStats()]);
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 解除。
                    this.busy = Object.assign({}, this.busy, {[device.id]: false});
                }
            },
            // ↓ 执行场景。
            async applyScene(scene) {
                // ↓ 防重复。
                if (this.sceneBusy) return;
                // ↓ 标记。
                this.sceneBusy = scene.key;
                // ↓ 清空冲突。
                this.conflicts = [];
                // ↓ 清空说明。
                this.notes = [];
                // ↓ 请求。
                try {
                    // ↓ 执行。
                    const data = await window.AIP.api.post("/api/domain/home/scenes/" + encodeURIComponent(scene.key) + "/apply", {});
                    // ↓ 保存。
                    this.conflicts = data.conflicts || [];
                    // ↓ 说明。
                    this.notes = data.notes || [];
                    // ↓ 消息。
                    const message = this.locale === "zh" ? data.message.zh : data.message.en;
                    // ↓ 刷新。
                    await Promise.all([this.loadDevices(), this.loadActivity(), this.loadStats(), this.loadScenes()]);
                    // ↓ 提示。
                    window.AIP.toast(message, data.status === "blocked" ? "error" : "success");
                    // ↓ 切换到场景所在房间。
                    if (scene.id === "movie" || scene.id === "home" || scene.id === "away") {
                        // ↓ 客厅。
                        this.activeRoom = "living_room";
                    } else if (scene.id === "sleep" || scene.id === "morning") {
                        // ↓ 卧室。
                        this.activeRoom = "bedroom";
                    } else if (scene.id === "cooking") {
                        // ↓ 厨房。
                        this.activeRoom = "kitchen";
                    } else if (scene.id === "focus") {
                        // ↓ 书房。
                        this.activeRoom = "study";
                    }
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 解除。
                    this.sceneBusy = "";
                }
            },
            // ↓ 跳转场景编辑器。
            goBuilder() {
                // ↓ 平台路由。
                window.AIP.go("builder");
            },
            // ↓ 跳转能源页。
            goEnergy() {
                // ↓ 平台路由。
                window.AIP.go("energy");
            },
        },
    };

    /* ------------------------------------------------------------------
       二、场景编排
       ------------------------------------------------------------------ */
    const SceneBuilder = {
        // ↓ 组件名。
        name: "SmartHomeBuilder",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('sh.builderTitle') }}</h1>
            <p class="page-sub">{{ t('sh.builderSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('sh.refresh') }}</button>
            <button class="btn btn-primary" @click="newScene"><Icon name="plus" :size="15" /> {{ t('sh.newScene') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="card-body muted small">{{ t('sh.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('sh.loadFailed') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="load">{{ t('sh.retry') }}</button>
          </div>
        </div>

        <div v-else class="split">
          <!-- ↓ 场景列表 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ t('sh.sceneList') }}</div>
              <span class="badge">{{ scenes.length }}</span>
            </div>
            <div class="card-body">
              <div v-if="scenes.length === 0" class="muted small">{{ t('sh.noScenes') }}</div>
              <div class="stack" v-else>
                <div v-for="scene in scenes" :key="scene.key" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:11px 12px;">
                    <div class="row between" style="align-items:flex-start;">
                      <div class="row" style="gap:8px;align-items:flex-start;">
                        <span class="badge" style="padding:6px;"><Icon :name="scene.icon" :size="14" /></span>
                        <div>
                          <div class="strong small">{{ locale === 'zh' ? scene.name_zh : scene.name_en }}</div>
                          <div class="faint small">{{ scene.action_count }} {{ t('sh.actionCount') }}</div>
                        </div>
                      </div>
                      <span class="badge" :class="scene.builtin ? 'badge-accent' : 'badge-success'">{{ scene.builtin ? t('sh.builtin') : t('sh.custom') }}</span>
                    </div>
                    <p class="faint small" style="margin:6px 0 0;">{{ locale === 'zh' ? scene.description_zh : scene.description_en }}</p>
                    <div class="row" style="gap:5px;margin-top:8px;">
                      <button class="btn btn-sm btn-primary" :disabled="busy === scene.key" @click="applyScene(scene)">
                        <span v-if="busy === scene.key" class="btn-spinner"></span>
                        <Icon v-else name="play" :size="13" /> {{ t('sh.apply') }}
                      </button>
                      <template v-if="!scene.builtin">
                        <button class="btn btn-sm btn-ghost" @click="editScene(scene)"><Icon name="edit" :size="13" /> {{ t('sh.edit') }}</button>
                        <button class="btn btn-sm btn-danger" @click="removeScene(scene)"><Icon name="trash" :size="13" /> {{ t('sh.delete') }}</button>
                      </template>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ 编辑器 -->
          <section class="card">
            <div class="card-head">
              <div class="card-title">{{ editor.key ? t('sh.editScene') : t('sh.newScene') }}</div>
              <span class="badge" v-if="editor.key">{{ editor.key }}</span>
            </div>
            <div class="card-body">
              <div class="grid grid-2">
                <div class="field">
                  <label class="label">{{ t('sh.nameEn') }}</label>
                  <input class="input" v-model="editor.name_en" maxlength="60" :placeholder="t('sh.nameEn')" />
                </div>
                <div class="field">
                  <label class="label">{{ t('sh.nameZh') }}</label>
                  <input class="input" v-model="editor.name_zh" maxlength="60" :placeholder="t('sh.nameZh')" />
                </div>
              </div>
              <div class="field">
                <label class="label">{{ t('sh.icon') }}</label>
                <select class="select" v-model="editor.icon">
                  <option v-for="icon in icons" :key="icon" :value="icon">{{ icon }}</option>
                </select>
              </div>

              <div class="row between" style="margin-bottom:8px;">
                <div class="label" style="margin:0;">{{ t('sh.actions') }} ({{ editor.actions.length }})</div>
                <button class="btn btn-sm btn-ghost" @click="addAction"><Icon name="plus" :size="13" /> {{ t('sh.addAction') }}</button>
              </div>

              <div v-if="editor.actions.length === 0" class="empty" style="padding:26px 10px;">
                <div class="empty-title">{{ t('sh.noActions') }}</div>
              </div>
              <div v-else class="stack">
                <div v-for="(action, index) in editor.actions" :key="index" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="row between">
                      <span class="badge">{{ index + 1 }}</span>
                      <button class="btn btn-sm btn-danger" @click="removeAction(index)"><Icon name="trash" :size="13" /></button>
                    </div>
                    <div class="field mt-8" style="margin-bottom:8px;">
                      <label class="label">{{ t('sh.device') }}</label>
                      <select class="select" v-model="action.device" @change="resetAction(action)">
                        <option v-for="d in actionsDevices" :key="d.id" :value="d.id">{{ deviceName(d) }} · {{ roomName(d) }}</option>
                      </select>
                    </div>

                    <!-- ↓ 电源 -->
                    <div class="form-row" v-if="supportsPower(action)">
                      <div class="field">
                        <label class="label">{{ t('sh.actionPower') }}</label>
                        <select class="select" v-model="action.set.power">
                          <option value="on">{{ t('sh.on') }}</option>
                          <option value="off">{{ t('sh.off') }}</option>
                        </select>
                      </div>
                      <div class="field" v-if="typeOf(action) === 'ac'">
                        <label class="label">{{ t('sh.actionTemp') }}</label>
                        <input class="input" type="number" min="16" max="30" v-model.number="action.set.temperature" />
                      </div>
                      <div class="field" v-if="typeOf(action) === 'water_heater'">
                        <label class="label">{{ t('sh.actionTemp') }}</label>
                        <input class="input" type="number" min="35" max="75" v-model.number="action.set.temperature" />
                      </div>
                      <div class="field" v-if="typeOf(action) === 'light'">
                        <label class="label">{{ t('sh.actionBrightness') }}</label>
                        <input class="input" type="number" min="1" max="100" v-model.number="action.set.brightness" />
                      </div>
                      <div class="field" v-if="typeOf(action) === 'speaker' || typeOf(action) === 'tv'">
                        <label class="label">{{ t('sh.actionVolume') }}</label>
                        <input class="input" type="number" min="0" max="100" v-model.number="action.set.volume" />
                      </div>
                      <div class="field" v-if="typeOf(action) === 'purifier'">
                        <label class="label">{{ t('sh.mode') }}</label>
                        <select class="select" v-model="action.set.fan">
                          <option value="low">{{ t('sh.fan.low') }}</option>
                          <option value="auto">{{ t('sh.fan.auto') }}</option>
                          <option value="high">{{ t('sh.fan.high') }}</option>
                        </select>
                      </div>
                      <div class="field" v-if="typeOf(action) === 'fan' || typeOf(action) === 'hood'">
                        <label class="label">{{ t('sh.speed') }}</label>
                        <select class="select" v-model.number="action.set.speed">
                          <option :value="1">1</option>
                          <option :value="2">2</option>
                          <option :value="3">3</option>
                        </select>
                      </div>
                    </div>

                    <!-- ↓ 窗帘位置 -->
                    <div class="field" v-if="typeOf(action) === 'curtain'">
                      <label class="label">{{ t('sh.actionPosition') }}</label>
                      <input class="input" type="number" min="0" max="100" v-model.number="action.set.position" />
                    </div>

                    <!-- ↓ 门锁 -->
                    <div class="field" v-if="typeOf(action) === 'door_lock'">
                      <label class="label">{{ t('sh.actionLock') }}</label>
                      <select class="select" v-model="action.set.locked">
                        <option :value="true">{{ t('sh.locked') }}</option>
                        <option :value="false">{{ t('sh.unlocked') }}</option>
                      </select>
                    </div>
                  </div>
                </div>
              </div>

              <div class="row between mt-16">
                <span class="hint">{{ t('sh.sceneHint') }}</span>
                <div class="row" style="gap:6px;">
                  <button class="btn btn-ghost" @click="newScene">{{ t('sh.cancel') }}</button>
                  <button class="btn btn-primary" :disabled="saving || !editor.actions.length" @click="saveScene">
                    <span v-if="saving" class="btn-spinner"></span>
                    <Icon v-else name="check" :size="15" /> {{ t('sh.save') }}
                  </button>
                </div>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 场景列表。
                scenes: [],
                // ↓ 可选设备。
                devices: [],
                // ↓ 编辑中的场景。
                editor: {key: null, name_en: "", name_zh: "", icon: "spark", actions: []},
                // ↓ 可选图标。
                icons: SCENE_ICONS,
                // ↓ 加载状态。
                loading: true,
                // ↓ 错误。
                error: "",
                // ↓ 保存状态。
                saving: false,
                // ↓ 正在执行的场景。
                busy: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 可加入场景的设备（排除传感器）。
            actionsDevices() {
                // ↓ 过滤。
                return this.devices.filter((d) => SCENE_DEVICE_TYPES.indexOf(d.type) >= 0);
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 设备名。
            deviceName(device) {
                // ↓ 语言。
                return this.locale === "zh" ? device.name_zh : device.name_en;
            },
            // ↓ 房间名。
            roomName(device) {
                // ↓ 语言。
                return this.locale === "zh" ? device.room_name_zh : device.room_name_en;
            },
            // ↓ 加载场景与设备。
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/home/scenes"),
                        window.AIP.api.get("/api/domain/home/devices"),
                    ]);
                    // ↓ 场景。
                    this.scenes = results[0].items || [];
                    // ↓ 设备。
                    this.devices = results[1].devices || [];
                    // ↓ 没有编辑内容时自动打开第一个自定义场景或新建。
                    if (!this.editor.key && !this.editor.actions.length) {
                        // ↓ 找自定义。
                        const custom = this.scenes.find((s) => !s.builtin);
                        // ↓ 有则编辑。
                        if (custom) {
                            // ↓ 编辑。
                            this.editScene(custom);
                        }
                    }
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 新建场景。
            newScene() {
                // ↓ 第一个可用设备。
                const first = this.actionsDevices[0];
                // ↓ 初始化。
                this.editor = {
                    key: null,
                    name_en: "",
                    name_zh: "",
                    icon: "spark",
                    actions: first ? [{device: first.id, set: this.defaultSet(first.type)}] : [],
                };
            },
            // ↓ 编辑场景。
            editScene(scene) {
                // ↓ 深拷贝动作，避免未保存就修改列表。
                const actions = (scene.actions || []).map((a) => ({device: a.device, set: Object.assign({}, a.set)}));
                // ↓ 赋值。
                this.editor = {
                    key: scene.key,
                    name_en: scene.name_en,
                    name_zh: scene.name_zh,
                    icon: scene.icon || "spark",
                    actions: actions
                };
                // ↓ 滚动到编辑器（移动端友好）。
                window.scrollTo({top: 0, behavior: "smooth"});
            },
            // ↓ 默认动作字段。
            defaultSet(type) {
                // ↓ 按类型。
                if (type === "light") return {power: "on", brightness: 60};
                // ↓ 空调。
                if (type === "ac") return {power: "on", temperature: 24, mode: "cool"};
                // ↓ 窗帘。
                if (type === "curtain") return {position: 100};
                // ↓ 电视。
                if (type === "tv") return {power: "on", volume: 30};
                // ↓ 音箱。
                if (type === "speaker") return {power: "on", volume: 35};
                // ↓ 净化器。
                if (type === "purifier") return {power: "on", fan: "auto"};
                // ↓ 热水器。
                if (type === "water_heater") return {power: "on", temperature: 55};
                // ↓ 风扇/油烟机。
                if (type === "fan" || type === "hood") return {power: "on", speed: 1};
                // ↓ 冰箱。
                if (type === "fridge") return {power: "on", temperature: 4};
                // ↓ 门锁。
                if (type === "door_lock") return {locked: true};
                // ↓ 兜底。
                return {power: "on"};
            },
            // ↓ 添加动作。
            addAction() {
                // ↓ 设备。
                const device = this.actionsDevices[0];
                // ↓ 没有设备。
                if (!device) return;
                // ↓ 追加。
                this.editor.actions.push({device: device.id, set: this.defaultSet(device.type)});
            },
            // ↓ 删除动作。
            removeAction(index) {
                // ↓ 删除一条。
                this.editor.actions.splice(index, 1);
            },
            // ↓ 动作设备类型。
            typeOf(action) {
                // ↓ 查找设备。
                const device = this.devices.find((d) => d.id === action.device);
                // ↓ 返回类型。
                return device ? device.type : "";
            },
            // ↓ 是否支持 power 字段。
            supportsPower(action) {
                // ↓ 支持的类型。
                return ["light", "ac", "tv", "speaker", "purifier", "water_heater", "fan", "hood", "fridge", "curtain"].indexOf(this.typeOf(action)) >= 0 && this.typeOf(action) !== "curtain";
            },
            // ↓ 切换设备后重置字段。
            resetAction(action) {
                // ↓ 新类型。
                const type = this.typeOf(action);
                // ↓ 重置。
                action.set = this.defaultSet(type);
            },
            // ↓ 保存场景。
            async saveScene() {
                // ↓ 校验名称。
                if (!this.editor.name_en.trim() || !this.editor.name_zh.trim()) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("sh.nameRequired"), "error");
                    // ↓ 返回。
                    return;
                }
                // ↓ 校验动作。
                if (!this.editor.actions.length) {
                    // ↓ 提示。
                    window.AIP.toast(this.t("sh.actionsRequired"), "error");
                    // ↓ 返回。
                    return;
                }
                // ↓ 保存状态。
                this.saving = true;
                // ↓ 请求体。
                const payload = {
                    name_en: this.editor.name_en.trim(),
                    name_zh: this.editor.name_zh.trim(),
                    icon: this.editor.icon,
                    actions: this.editor.actions.map((a) => ({device: a.device, set: a.set})),
                };
                // ↓ 请求。
                try {
                    // ↓ 有 key 则更新，否则创建。
                    const data = this.editor.key
                        ? await window.AIP.api.patch("/api/domain/home/scenes/" + encodeURIComponent(this.editor.key), payload)
                        : await window.AIP.api.post("/api/domain/home/scenes", payload);
                    // ↓ 提示。
                    window.AIP.toast(this.t("sh.sceneSaved"), "success");
                    // ↓ 刷新列表。
                    await this.load();
                    // ↓ 编辑刚保存的场景。
                    if (data.scene) {
                        // ↓ 打开。
                        this.editScene(data.scene);
                    }
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            // ↓ 删除场景。
            async removeScene(scene) {
                // ↓ 确认。
                const ok = await window.AIP.confirm(this.t("sh.delete"), this.t("sh.confirmDeleteScene"), true);
                // ↓ 取消。
                if (!ok) return;
                // ↓ 请求。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/home/scenes/" + encodeURIComponent(scene.key));
                    // ↓ 提示。
                    window.AIP.toast(this.t("sh.sceneDeleted"), "success");
                    // ↓ 清空编辑器（如果删的是当前）。
                    if (this.editor.key === scene.key) {
                        // ↓ 新建。
                        this.newScene();
                    }
                    // ↓ 刷新。
                    await this.load();
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 执行场景。
            async applyScene(scene) {
                // ↓ 防重复。
                if (this.busy) return;
                // ↓ 标记。
                this.busy = scene.key;
                // ↓ 请求。
                try {
                    // ↓ 执行。
                    const data = await window.AIP.api.post("/api/domain/home/scenes/" + encodeURIComponent(scene.key) + "/apply", {});
                    // ↓ 提示。
                    window.AIP.toast(this.locale === "zh" ? data.message.zh : data.message.en, data.status === "blocked" ? "error" : "success");
                } catch (err) {
                    // ↓ 错误。
                    window.AIP.toast(err.message, "error");
                } finally {
                    // ↓ 解除。
                    this.busy = "";
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       三、能源仪表盘
       ------------------------------------------------------------------ */
    const EnergyView = {
        // ↓ 组件名。
        name: "SmartHomeEnergy",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('sh.energyTitle') }}</h1>
            <p class="page-sub">{{ t('sh.energySub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent" v-if="policy">{{ policy.source === 'q_learning' ? t('sh.qLearning') : t('sh.heuristic') }}</span>
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('sh.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="card-body muted small">{{ t('sh.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('sh.loadFailed') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="load">{{ t('sh.retry') }}</button>
          </div>
        </div>

        <template v-else-if="energy">
          <!-- ↓ 汇总卡片 -->
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('sh.baselineKwh') }}</div>
              <div class="stat-value">{{ one(energy.totals.baseline_kwh) }}</div>
              <div class="stat-foot">kWh · {{ t('sh.baselineFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('sh.currentKwh') }}</div>
              <div class="stat-value">{{ one(energy.totals.current_kwh) }}</div>
              <div class="stat-foot">kWh · {{ t('sh.currentFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('sh.policyKwh') }}</div>
              <div class="stat-value">{{ one(energy.totals.policy_kwh) }}</div>
              <div class="stat-foot">kWh · {{ t('sh.policyFoot') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('sh.savingsPct') }}</div>
              <div class="stat-value" style="color:var(--success);">{{ one(energy.totals.savings_pct) }}%</div>
              <div class="stat-foot">{{ t('sh.costSave') }} {{ one(energy.totals.baseline_cost - energy.totals.policy_cost) }} {{ currency }}</div>
            </div>
          </div>

          <!-- ↓ 24 小时曲线 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('sh.hourlyCurve') }}</div>
              <div class="row" style="gap:6px;">
                <span class="badge">{{ t('sh.peak') }} {{ tariffText.peak }}</span>
                <span class="badge badge-success">{{ t('sh.offpeak') }} {{ tariffText.offpeak }}</span>
              </div>
            </div>
            <div class="card-body">
              <div ref="lineChart" class="chart lg"></div>
            </div>
          </section>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 设备分解 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('sh.deviceBreakdown') }}</div></div>
              <div class="card-body">
                <div ref="pieChart" class="chart"></div>
                <div class="stack mt-8" style="max-height:260px;overflow-y:auto;">
                  <div v-for="item in energy.breakdown" :key="item.device">
                    <div class="row between">
                      <span class="small">{{ locale === 'zh' ? item.name_zh : item.name_en }}</span>
                      <span class="mono small">{{ one(item.kwh) }} kWh · {{ item.share }}%</span>
                    </div>
                    <div class="bar mt-8"><div class="bar-fill" :style="{ width: item.share + '%' }"></div></div>
                  </div>
                </div>
              </div>
            </section>

            <!-- ↓ 策略建议 -->
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('sh.policyTips') }}</div>
                <span class="badge badge-accent">{{ policy ? policy.algorithm : '—' }}</span>
              </div>
              <div class="card-body">
                <div v-if="!policy" class="muted small">{{ t('sh.loading') }}</div>
                <template v-else>
                  <div class="grid grid-2">
                    <div class="kv"><span class="faint">{{ t('sh.episodes') }}</span><span class="mono">{{ policy.episodes }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.states') }}</span><span class="mono">{{ policy.states }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.alpha') }}</span><span class="mono">{{ policy.alpha }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.gamma') }}</span><span class="mono">{{ policy.gamma }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.avgComfort') }}</span><span class="mono">{{ one(policy.metrics.avg_comfort) }}</span></div>
                    <div class="kv"><span class="faint">{{ t('sh.peakEco') }}</span><span class="mono">{{ Math.round((policy.metrics.peak_eco_rate || 0) * 100) }}%</span></div>
                  </div>
                  <div class="divider"></div>
                  <div class="stack" style="max-height:300px;overflow-y:auto;">
                    <div v-for="item in policy.highlights" :key="item.hour" class="card" style="box-shadow:none;background:var(--surface-2);">
                      <div class="card-body" style="padding:10px 12px;">
                        <div class="row between">
                          <span class="badge" :class="item.action === 'eco' ? 'badge-success' : (item.action === 'comfort' ? 'badge-warning' : 'badge-accent')">{{ hourLabel(item.hour) }} · {{ locale === 'zh' ? item.label_zh : item.label_en }}</span>
                          <span class="mono small">{{ item.target }}°C</span>
                        </div>
                        <p class="faint small" style="margin:6px 0 0;">{{ locale === 'zh' ? item.tip_zh : item.tip_en }}</p>
                      </div>
                    </div>
                  </div>
                  <div class="hint mt-8">{{ t('sh.energyNote') }}</div>
                </template>
              </div>
            </section>
          </div>

          <!-- ↓ 24 小时策略表 -->
          <section class="card mt-16" v-if="policy">
            <div class="card-head">
              <div class="card-title">{{ t('sh.policy24') }}</div>
              <span class="badge">{{ t('sh.savingsPct') }} {{ one(policy.totals.savings_pct) }}%</span>
            </div>
            <div class="card-body" style="max-height:420px;overflow-y:auto;">
              <div class="table-wrap">
                <table class="table">
                  <thead>
                    <tr>
                      <th>{{ t('sh.hour') }}</th>
                      <th>{{ t('sh.action') }}</th>
                      <th>{{ t('sh.target') }}</th>
                      <th>{{ t('sh.kwh') }}</th>
                      <th>{{ t('sh.price') }}</th>
                      <th>{{ t('sh.tip') }}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in policy.actions" :key="item.hour">
                      <td class="mono">{{ hourLabel(item.hour) }}</td>
                      <td><span class="badge" :class="item.action === 'eco' ? 'badge-success' : (item.action === 'comfort' ? 'badge-warning' : 'badge-accent')">{{ locale === 'zh' ? item.label_zh : item.label_en }}</span></td>
                      <td class="mono">{{ item.target }}°C</td>
                      <td class="mono">{{ one(item.energy) }}</td>
                      <td class="mono">{{ item.price.toFixed(2) }}</td>
                      <td class="small muted">{{ locale === 'zh' ? item.tip_zh : item.tip_en }}</td>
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
                // ↓ 能源数据。
                energy: null,
                // ↓ 策略数据。
                policy: null,
                // ↓ 加载状态。
                loading: true,
                // ↓ 错误。
                error: "",
                // ↓ 折线图实例。
                line: null,
                // ↓ 饼图实例。
                pie: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 货币标签。
            currency() {
                // ↓ 空值兜底。
                if (!this.energy) return "";
                // ↓ 按语言。
                return this.locale === "zh" ? this.energy.totals.currency_zh : this.energy.totals.currency;
            },
            // ↓ 峰谷时段文本。
            tariffText() {
                // ↓ 空值。
                if (!this.energy) return {peak: "—", offpeak: "—"};
                // ↓ 峰时。
                const peak = (this.energy.tariff.peak_hours || []).map(hourLabel).join(", ");
                // ↓ 谷时。
                const offpeak = (this.energy.tariff.offpeak_hours || []).map(hourLabel).join(", ");
                // ↓ 返回。
                return {peak: peak, offpeak: offpeak};
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载：销毁图表。
        beforeUnmount() {
            // ↓ 折线图。
            if (this.line) this.line.dispose();
            // ↓ 饼图。
            if (this.pie) this.pie.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用辅助。
            one: one,
            // ↓ 小时格式。
            hourLabel: hourLabel,
            // ↓ 加载能源与策略。
            async load() {
                // ↓ 进入加载。
                this.loading = true;
                // ↓ 清错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/home/energy"),
                        window.AIP.api.get("/api/domain/home/energy/policy"),
                    ]);
                    // ↓ 保存。
                    this.energy = results[0];
                    // ↓ 策略。
                    this.policy = results[1];
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderCharts);
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 渲染两张图。
            renderCharts() {
                // ↓ 渲染折线。
                this.renderLine();
                // ↓ 渲染饼图。
                this.renderPie();
            },
            // ↓ 24 小时折线图。
            renderLine() {
                // ↓ 容器。
                if (!this.$refs.lineChart || !this.energy) return;
                // ↓ 横轴。
                const hours = this.energy.hours.map(hourLabel);
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "axis"},
                    legend: {
                        data: [this.t("sh.baseline"), this.t("sh.current"), this.t("sh.policy")],
                        bottom: 0,
                        textStyle: {fontSize: 11}
                    },
                    grid: {left: 42, right: 18, top: 20, bottom: 46},
                    xAxis: {
                        type: "category",
                        data: hours,
                        axisLabel: {fontSize: 10},
                        axisLine: {lineStyle: {color: "#cbd5e1"}}
                    },
                    yAxis: {
                        type: "value",
                        name: "kWh",
                        nameTextStyle: {fontSize: 10},
                        axisLabel: {fontSize: 10},
                        splitLine: {lineStyle: {color: "#eef2f6"}}
                    },
                    series: [
                        {
                            name: this.t("sh.baseline"),
                            type: "line",
                            smooth: true,
                            symbol: "none",
                            data: this.energy.baseline,
                            lineStyle: {width: 2, type: "dashed", color: "#94a3b8"},
                            itemStyle: {color: "#94a3b8"}
                        },
                        {
                            name: this.t("sh.current"),
                            type: "line",
                            smooth: true,
                            symbol: "none",
                            data: this.energy.current,
                            lineStyle: {width: 2, color: window.AIP.accent()},
                            itemStyle: {color: window.AIP.accent()},
                            areaStyle: {opacity: 0.08}
                        },
                        {
                            name: this.t("sh.policy"),
                            type: "line",
                            smooth: true,
                            symbol: "none",
                            data: this.energy.policy,
                            lineStyle: {width: 2, color: "#0F766E"},
                            itemStyle: {color: "#0F766E"},
                            markArea: {
                                itemStyle: {color: "rgba(180,83,9,0.08)"},
                                data: [[{xAxis: hours[18]}, {xAxis: hours[21]}]]
                            }
                        },
                    ],
                };
                // ↓ 销毁旧图。
                if (this.line) this.line.dispose();
                // ↓ 创建。
                this.line = window.AIP.chart(this.$refs.lineChart, option);
            },
            // ↓ 设备占比饼图。
            renderPie() {
                // ↓ 容器。
                if (!this.$refs.pieChart || !this.energy) return;
                // ↓ 取前 8 个设备。
                const rows = this.energy.breakdown.slice(0, 8).map((item) => ({
                    name: this.locale === "zh" ? item.name_zh : item.name_en,
                    value: item.kwh,
                }));
                // ↓ 空数据。
                if (!rows.length) return;
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {trigger: "item", formatter: "{b}: {c} kWh ({d}%)"},
                    series: [{
                        type: "pie",
                        radius: ["46%", "72%"],
                        itemStyle: {borderColor: "transparent", borderWidth: 2},
                        label: {fontSize: 10, color: "#64748b"},
                        data: rows,
                    }],
                };
                // ↓ 销毁旧图。
                if (this.pie) this.pie.dispose();
                // ↓ 创建。
                this.pie = window.AIP.chart(this.$refs.pieChart, option);
            },
        },
    };

    /* ------------------------------------------------------------------
       四、方法说明
       ------------------------------------------------------------------ */
    const MethodView = {
        // ↓ 组件名。
        name: "SmartHomeMethod",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('sh.methodTitle') }}</h1>
            <p class="page-sub">{{ t('sh.methodSub') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('sh.refresh') }}</button>
          </div>
        </div>

        <div v-if="loading" class="card"><div class="card-body muted small">{{ t('sh.loading') }}</div></div>
        <div v-else-if="error" class="card">
          <div class="empty">
            <div class="empty-icon"><Icon name="alert" /></div>
            <div class="empty-title">{{ t('sh.loadFailed') }}</div>
            <div class="empty-text">{{ error }}</div>
            <button class="btn btn-primary" @click="load">{{ t('sh.retry') }}</button>
          </div>
        </div>

        <template v-else-if="model">
          <!-- ↓ 方法概览 -->
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('sh.pipeline') }}</div></div>
            <div class="card-body">
              <div class="grid grid-4">
                <div class="card stat-card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="stat-label">1 · {{ t('sh.stepIntent') }}</div>
                  <div class="stat-value" style="font-size:18px;">{{ Math.round(model.intent.accuracy * 100) }}%</div>
                  <div class="stat-foot">{{ model.intent.algorithm }}</div>
                </div>
                <div class="card stat-card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="stat-label">2 · {{ t('sh.stepSlots') }}</div>
                  <div class="stat-value" style="font-size:18px;">{{ Math.round((model.slots.metrics.overall || 0) * 100) }}%</div>
                  <div class="stat-foot">{{ model.slots.algorithm }}</div>
                </div>
                <div class="card stat-card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="stat-label">3 · {{ t('sh.stepGraph') }}</div>
                  <div class="stat-value" style="font-size:18px;">{{ model.kg.nodes }}</div>
                  <div class="stat-foot">{{ model.kg.rooms }} {{ t('sh.roomsCount') }} · {{ model.kg.devices }} {{ t('sh.devicesCount') }}</div>
                </div>
                <div class="card stat-card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="stat-label">4 · {{ t('sh.stepPolicy') }}</div>
                  <div class="stat-value" style="font-size:18px;">{{ one(model.q.metrics.savings_pct) }}%</div>
                  <div class="stat-foot">{{ model.q.algorithm }}</div>
                </div>
              </div>
            </div>
          </section>

          <div class="grid grid-2 mt-16">
            <!-- ↓ 意图分类 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('sh.intentModel') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('sh.algorithm') }}</span><span class="mono">{{ model.intent.algorithm }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.accuracy') }}</span><span class="mono">{{ Math.round(model.intent.accuracy * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('sh.mlpAccuracy') }}</span><span class="mono">{{ Math.round(model.intent.mlp_accuracy * 100) }}% ({{ model.intent.mlp_hidden.join(' → ') }})</span></div>
                <div class="kv"><span class="faint">{{ t('sh.macroF1') }}</span><span class="mono">{{ one(model.intent.macro_f1) }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.samples') }}</span><span class="mono">{{ model.intent.samples }} ({{ t('sh.train') }} {{ model.intent.train_samples }} / {{ t('sh.test') }} {{ model.intent.test_samples }})</span></div>
                <div class="kv"><span class="faint">{{ t('sh.features') }}</span><span class="mono">{{ model.intent.features }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.classes') }}</span><span class="mono">{{ model.intent.classes.length }}</span></div>
                <div class="divider"></div>
                <div class="table-wrap" style="max-height:260px;overflow-y:auto;">
                  <table class="table">
                    <thead><tr><th>{{ t('sh.class') }}</th><th>{{ t('sh.support') }}</th><th>{{ t('sh.f1') }}</th><th>{{ t('sh.precision') }}</th><th>{{ t('sh.recall') }}</th></tr></thead>
                    <tbody>
                      <tr v-for="item in topClasses" :key="item.id">
                        <td class="small">{{ locale === 'zh' ? item.label.zh : item.label.en }}</td>
                        <td class="mono">{{ item.support }}</td>
                        <td class="mono">{{ one(item.f1) }}</td>
                        <td class="mono">{{ one(item.precision) }}</td>
                        <td class="mono">{{ one(item.recall) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>

            <!-- ↓ 槽位填充 -->
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('sh.slotModel') }}</div></div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('sh.algorithm') }}</span><span class="mono">{{ model.slots.algorithm }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.room') }}</span><span class="mono">{{ Math.round((model.slots.metrics.room_accuracy || 0) * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('sh.device') }}</span><span class="mono">{{ Math.round((model.slots.metrics.device_accuracy || 0) * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('sh.value') }}</span><span class="mono">{{ Math.round((model.slots.metrics.value_accuracy || 0) * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('sh.unit') }}</span><span class="mono">{{ Math.round((model.slots.metrics.unit_accuracy || 0) * 100) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('sh.overall') }}</span><span class="mono">{{ Math.round((model.slots.metrics.overall || 0) * 100) }}%</span></div>
                <div class="divider"></div>
                <div class="kv"><span class="faint">{{ t('sh.slotSamples') }}</span><span class="mono">{{ model.slots.metrics.samples }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.roomsLexicon') }}</span><span class="mono">{{ model.slots.rooms }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.deviceLexicon') }}</span><span class="mono">{{ model.slots.device_types }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.synonyms') }}</span><span class="mono">{{ model.slots.synonyms }}</span></div>
                <div class="hint mt-8">{{ t('sh.slotNote') }}</div>
              </div>
            </section>
          </div>

          <!-- ↓ 知识图谱 -->
          <section class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('sh.graphModel') }}</div>
              <span class="badge">{{ model.kg.nodes }} {{ t('sh.nodes') }} · {{ model.kg.edges }} {{ t('sh.edges') }} · {{ model.kg.dependencies }} {{ t('sh.dependencies') }}</span>
            </div>
            <div class="card-body">
              <div ref="graphChart" class="chart lg"></div>
              <div v-if="selectedNode" class="card mt-8" style="box-shadow:none;background:var(--surface-2);">
                <div class="card-body" style="padding:10px 12px;">
                  <div class="strong small">{{ locale === 'zh' ? selectedNode.label_zh : selectedNode.label_en }}</div>
                  <div class="faint small">{{ selectedNode.kind }} · {{ selectedNode.device_type || selectedNode.id }}</div>
                </div>
              </div>
              <div class="hint mt-8">{{ t('sh.graphNote') }}</div>
            </div>
          </section>

          <!-- ↓ 规则引擎 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('sh.rulesEngine') }}</div><span class="badge">{{ model.rules.length }}</span></div>
            <div class="card-body">
              <div class="grid grid-2">
                <div v-for="rule in model.rules" :key="rule.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:11px 12px;">
                    <div class="row between">
                      <span class="strong small">{{ locale === 'zh' ? rule.title_zh : rule.title_en }}</span>
                      <span class="badge" :class="severityBadge(rule.severity)">{{ rule.severity }}</span>
                    </div>
                    <p class="faint small" style="margin:6px 0 0;">{{ locale === 'zh' ? rule.detail_zh : rule.detail_en }}</p>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- ↓ Q-Learning -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('sh.qModel') }}</div><span class="badge badge-accent">{{ model.q.algorithm }}</span></div>
            <div class="card-body">
              <div class="grid grid-4">
                <div class="kv"><span class="faint">{{ t('sh.episodes') }}</span><span class="mono">{{ model.q.episodes }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.states') }}</span><span class="mono">{{ model.q.states }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.alpha') }}</span><span class="mono">{{ model.q.alpha }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.gamma') }}</span><span class="mono">{{ model.q.gamma }}</span></div>
                <div class="kv"><span class="faint">{{ t('sh.dailyEnergy') }}</span><span class="mono">{{ one(model.q.metrics.daily_energy_kwh) }} kWh</span></div>
                <div class="kv"><span class="faint">{{ t('sh.baselineEnergy') }}</span><span class="mono">{{ one(model.q.metrics.baseline_energy_kwh) }} kWh</span></div>
                <div class="kv"><span class="faint">{{ t('sh.savingsPct') }}</span><span class="mono" style="color:var(--success);">{{ one(model.q.metrics.savings_pct) }}%</span></div>
                <div class="kv"><span class="faint">{{ t('sh.avgComfort') }}</span><span class="mono">{{ one(model.q.metrics.avg_comfort) }}</span></div>
              </div>
              <div class="divider"></div>
              <div class="label">{{ t('sh.actionSpace') }}</div>
              <div class="grid grid-3 mt-8">
                <div v-for="act in model.q.actions" :key="act.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                  <div class="card-body" style="padding:10px 12px;">
                    <div class="strong small">{{ locale === 'zh' ? act.label_zh : act.label_en }}</div>
                    <div class="faint small">{{ t('sh.target') }} {{ act.target }}°C · {{ t('sh.lightFactor') }} {{ act.light }}</div>
                  </div>
                </div>
              </div>
              <div class="label mt-16">{{ t('sh.policy24') }}</div>
              <div class="row" style="flex-wrap:wrap;gap:5px;margin-top:6px;">
                <span v-for="(action, hour) in model.q.policy" :key="hour" class="chip" :class="action === 0 ? 'badge-success' : (action === 2 ? 'badge-warning' : 'badge-accent')">{{ hourLabel(hour) }} · {{ actionLabel(action) }}</span>
              </div>
              <div class="hint mt-8">{{ t('sh.qNote') }}</div>
            </div>
          </section>

          <!-- ↓ 局限性 -->
          <section class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('sh.limitations') }}</div></div>
            <div class="card-body">
              <ul class="muted small" style="padding-left:18px;margin:0;">
                <li>{{ t('sh.limit1') }}</li>
                <li>{{ t('sh.limit2') }}</li>
                <li>{{ t('sh.limit3') }}</li>
              </ul>
            </div>
          </section>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                // ↓ 模型数据。
                model: null,
                // ↓ 图数据。
                graph: {nodes: [], edges: []},
                // ↓ 选中节点。
                selectedNode: null,
                // ↓ 加载状态。
                loading: true,
                // ↓ 错误。
                error: "",
                // ↓ 图表实例。
                chart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale() {
                // ↓ 平台状态。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t() {
                // ↓ 平台翻译。
                return window.AIP.t;
            },
            // ↓ 支持数最多的 8 个类别。
            topClasses() {
                // ↓ 空模型。
                if (!this.model) return [];
                // ↓ 复制并排序。
                return this.model.intent.classes.slice().sort((a, b) => b.support - a.support).slice(0, 8);
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 卸载：销毁图。
        beforeUnmount() {
            // ↓ 销毁。
            if (this.chart) this.chart.dispose();
        },
        // ↓ 方法。
        methods: {
            // ↓ 复用辅助。
            one: one,
            // ↓ 小时格式。
            hourLabel: hourLabel,
            // ↓ 严重度。
            severityBadge: severityBadge,
            // ↓ 动作标签。
            actionLabel(index) {
                // ↓ 动作定义。
                if (!this.model) return String(index);
                // ↓ 取定义。
                const act = this.model.q.actions[index];
                // ↓ 返回。
                return act ? (this.locale === "zh" ? act.label_zh : act.label_en) : String(index);
            },
            // ↓ 加载模型与图谱。
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                // ↓ 清错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行。
                    const results = await Promise.all([
                        window.AIP.api.get("/api/domain/home/model"),
                        window.AIP.api.get("/api/domain/home/graph"),
                    ]);
                    // ↓ 保存。
                    this.model = results[0];
                    // ↓ 图。
                    this.graph = results[1];
                    // ↓ 渲染。
                    this.$nextTick(this.renderGraph);
                } catch (err) {
                    // ↓ 错误。
                    this.error = err.message;
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            // ↓ 渲染知识图谱。
            renderGraph() {
                // ↓ 容器。
                if (!this.$refs.graphChart || !this.graph) return;
                // ↓ 房间颜色。
                const palette = {
                    living_room: "#0369A1",
                    bedroom: "#7C3AED",
                    kitchen: "#B45309",
                    bathroom: "#0F766E",
                    study: "#4F46E5"
                };
                // ↓ 节点。
                const nodes = (this.graph.nodes || []).map((node) => ({
                    id: node.id,
                    name: this.locale === "zh" ? node.label_zh : node.label_en,
                    symbolSize: node.kind === "room" ? 38 : 18,
                    itemStyle: {color: node.kind === "room" ? window.AIP.accent() : (palette[node.room] || "#94a3b8")},
                    raw: node,
                }));
                // ↓ 边。
                const links = (this.graph.edges || []).map((edge) => ({
                    source: edge.source,
                    target: edge.target,
                    value: edge.relation,
                    lineStyle: edge.relation === "contains" ? {color: "#e2e8f0", width: 1} : {
                        color: "#f59e0b",
                        width: 1.4,
                        curveness: 0.12,
                        type: "dashed"
                    },
                }));
                // ↓ 配置。
                const option = {
                    backgroundColor: "transparent",
                    tooltip: {formatter: (params) => params.dataType === "edge" ? params.data.value : params.name},
                    series: [{
                        type: "graph",
                        layout: "force",
                        roam: true,
                        draggable: true,
                        data: nodes,
                        links: links,
                        label: {show: true, fontSize: 9, color: "#64748b"},
                        force: {repulsion: 210, edgeLength: [60, 130], gravity: 0.08},
                        emphasis: {focus: "adjacency", lineStyle: {width: 2}},
                    }],
                };
                // ↓ 销毁旧图。
                if (this.chart) this.chart.dispose();
                // ↓ 创建。
                this.chart = window.AIP.chart(this.$refs.graphChart, option);
                // ↓ 点击节点。
                if (this.chart) {
                    // ↓ 监听。
                    this.chart.on("click", (params) => {
                        // ↓ 只处理节点。
                        if (params.dataType !== "node") return;
                        // ↓ 找到原始节点。
                        const node = (this.graph.nodes || []).find((item) => item.id === params.data.id);
                        // ↓ 保存。
                        this.selectedNode = node || null;
                    });
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       五、视图注册与双语文案
       ------------------------------------------------------------------ */
    window.ProjectPages = {
        // ↓ 登录后默认进入控制中心。
        home: "control",
        // ↓ 四个视图。
        views: [
            {
                key: "control",
                icon: "home",
                label: {en: "Control center", zh: "控制中心"},
                roles: ["user", "admin"],
                component: ControlCenter
            },
            {
                key: "builder",
                icon: "edit",
                label: {en: "Scene builder", zh: "场景编排"},
                roles: ["user", "admin"],
                component: SceneBuilder
            },
            {
                key: "energy",
                icon: "chart",
                label: {en: "Energy", zh: "能源"},
                roles: ["user", "admin"],
                component: EnergyView
            },
            {
                key: "method",
                icon: "book",
                label: {en: "Method", zh: "方法说明"},
                roles: ["user", "admin"],
                component: MethodView
            },
        ],
        // ↓ 项目文案：所有页面字符串都在这里集中维护，保证中英文一一对应。
        i18n: {
            en: {
                "sh.title": "Smart Home Brain",
                "sh.subtitle": "Type or pick a command. The intent classifier, device graph, rule engine and Q-learning policy turn it into coordinated device actions.",
                "sh.modelBadge": "Intent model",
                "sh.offline": "Offline",
                "sh.refresh": "Refresh",
                "sh.loading": "Loading…",
                "sh.loadingDevices": "Loading devices and models…",
                "sh.loadFailed": "Could not load the home",
                "sh.retry": "Retry",
                "sh.commandTitle": "Natural-language command",
                "sh.commandPlaceholder": "Try “I want to watch a movie”, “I am cold”, “Good night”…",
                "sh.send": "Send",
                "sh.try": "Try:",
                "sh.confidence": "Confidence",
                "sh.secondGuess": "Next guess",
                "sh.room": "Room",
                "sh.device": "Device",
                "sh.value": "Value",
                "sh.any": "any",
                "sh.sourceModel": "model",
                "sh.sourceRule": "rule",
                "sh.sourceMixed": "model + rule",
                "sh.sourceFallback": "fallback",
                "sh.conflictTitle": "Conflicts detected",
                "sh.dismiss": "Dismiss",
                "sh.ruleNotes": "Automation log",
                "sh.automation": "rule",
                "sh.scenes": "Scenes",
                "sh.builder": "Scene builder",
                "sh.noScenes": "No scenes yet.",
                "sh.devices": "Devices",
                "sh.active": "active",
                "sh.noDevices": "No devices in this room.",
                "sh.on": "On",
                "sh.off": "Off",
                "sh.open": "Open",
                "sh.closed": "Closed",
                "sh.locked": "Locked",
                "sh.unlocked": "Unlocked",
                "sh.volume": "Volume",
                "sh.speed": "Speed",
                "sh.mode": "Mode",
                "sh.position": "Position",
                "sh.battery": "Battery",
                "sh.protected": "Protected",
                "sh.alarm": "Alarm",
                "sh.clear": "Clear",
                "sh.wet": "Wet",
                "sh.dry": "Dry",
                "sh.motion": "Motion",
                "sh.idle": "Idle",
                "sh.activity": "Activity",
                "sh.noActivity": "No activity yet.",
                "sh.energySnapshot": "Energy snapshot",
                "sh.viewEnergy": "Energy page",
                "sh.baseline": "Baseline",
                "sh.current": "Live estimate",
                "sh.policy": "Q policy",
                "sh.savings": "Savings",
                "sh.conflictsCount": "Conflicts",
                "sh.quickStats": "Quick stats",
                "sh.commands": "Commands",
                "sh.sceneRuns": "Scene runs",
                "sh.customScenes": "Custom scenes",
                "sh.intentAccuracy": "Intent accuracy",
                "sh.deviceUpdated": "Device updated.",
                "sh.builderTitle": "Scene builder",
                "sh.builderSub": "Compose your own multi-device scenes. Built-in scenes are read-only; custom scenes are private to your account.",
                "sh.sceneList": "All scenes",
                "sh.sceneEditor": "Editor",
                "sh.editScene": "Edit scene",
                "sh.newScene": "New scene",
                "sh.nameEn": "English name",
                "sh.nameZh": "Chinese name",
                "sh.icon": "Icon",
                "sh.actions": "Device actions",
                "sh.actionCount": "actions",
                "sh.addAction": "Add action",
                "sh.remove": "Remove",
                "sh.selectDevice": "Select device",
                "sh.actionPower": "Power",
                "sh.actionTemp": "Temperature (°C)",
                "sh.actionBrightness": "Brightness (%)",
                "sh.actionPosition": "Position (%)",
                "sh.actionVolume": "Volume (%)",
                "sh.actionSpeed": "Speed",
                "sh.actionLock": "Lock",
                "sh.noActions": "Add at least one device action.",
                "sh.nameRequired": "Please fill both names.",
                "sh.actionsRequired": "Please add at least one action.",
                "sh.sceneHint": "Changes take effect immediately when you apply the scene.",
                "sh.sceneSaved": "Scene saved.",
                "sh.sceneDeleted": "Scene deleted.",
                "sh.confirmDeleteScene": "Delete this custom scene? This cannot be undone.",
                "sh.builtin": "Built-in",
                "sh.custom": "Custom",
                "sh.apply": "Apply",
                "sh.edit": "Edit",
                "sh.delete": "Delete",
                "sh.save": "Save",
                "sh.cancel": "Cancel",
                "sh.energyTitle": "Energy and Q-learning",
                "sh.energySub": "Compare the typical baseline, the live estimate from current device states, and the energy-saving schedule learned by tabular Q-learning.",
                "sh.baselineKwh": "Baseline day",
                "sh.currentKwh": "Live estimate",
                "sh.policyKwh": "Q policy day",
                "sh.savingsPct": "Simulated savings",
                "sh.baselineFoot": "typical household day",
                "sh.currentFoot": "scaled by current states",
                "sh.policyFoot": "greedy Q schedule",
                "sh.costSave": "cost saved",
                "sh.hourlyCurve": "24-hour load curve",
                "sh.peak": "Peak",
                "sh.offpeak": "Off-peak",
                "sh.shoulder": "Shoulder",
                "sh.deviceBreakdown": "Device breakdown",
                "sh.policyTips": "Q-policy tips",
                "sh.episodes": "Episodes",
                "sh.states": "States",
                "sh.alpha": "Alpha",
                "sh.gamma": "Gamma",
                "sh.avgComfort": "Avg comfort",
                "sh.peakEco": "Peak eco rate",
                "sh.energyNote": "The reward trades comfort, electricity cost and a bonus for beating the baseline; peak tariff is 18:00–21:00.",
                "sh.policy24": "24-hour policy",
                "sh.hour": "Hour",
                "sh.action": "Action",
                "sh.target": "Target",
                "sh.kwh": "kWh",
                "sh.price": "Price",
                "sh.tip": "Tip",
                "sh.qLearning": "Q-learning",
                "sh.heuristic": "Heuristic fallback",
                "sh.methodTitle": "Method and metrics",
                "sh.methodSub": "How a sentence becomes coordinated device actions, and what the offline training actually measured.",
                "sh.pipeline": "Pipeline",
                "sh.stepIntent": "Intent",
                "sh.stepSlots": "Slots",
                "sh.stepGraph": "Device graph",
                "sh.stepPolicy": "Energy policy",
                "sh.roomsCount": "rooms",
                "sh.devicesCount": "devices",
                "sh.intentModel": "Intent classifier",
                "sh.slotModel": "Slot filling",
                "sh.graphModel": "Device knowledge graph",
                "sh.rulesEngine": "Rule engine and conflicts",
                "sh.qModel": "Q-learning energy policy",
                "sh.limitations": "Limitations",
                "sh.algorithm": "Algorithm",
                "sh.accuracy": "Accuracy",
                "sh.mlpAccuracy": "MLP comparison",
                "sh.macroF1": "Macro F1",
                "sh.samples": "Samples",
                "sh.train": "train",
                "sh.test": "test",
                "sh.features": "Features",
                "sh.classes": "Classes",
                "sh.class": "Class",
                "sh.support": "Support",
                "sh.f1": "F1",
                "sh.precision": "Precision",
                "sh.recall": "Recall",
                "sh.unit": "Unit",
                "sh.overall": "Overall",
                "sh.slotSamples": "Slot test samples",
                "sh.roomsLexicon": "Room groups",
                "sh.deviceLexicon": "Device groups",
                "sh.synonyms": "Synonyms",
                "sh.slotNote": "Slot filling is deterministic: longest-match lexicon for rooms/devices, then temperature, percentage and volume regexes.",
                "sh.nodes": "nodes",
                "sh.edges": "edges",
                "sh.dependencies": "dependencies",
                "sh.graphNote": "Rooms contain devices (light edges); dashed orange edges are dependency relations such as pairs_with, requires_closed and reads.",
                "sh.dailyEnergy": "Daily energy",
                "sh.baselineEnergy": "Baseline energy",
                "sh.actionSpace": "Action space",
                "sh.lightFactor": "light",
                "sh.qNote": "Each episode is a simulated 24-hour day. The policy is greedy over the learned Q table; away hours are naturally low-energy.",
                "sh.limit1": "The energy model is a teaching simulation: it uses a fixed weather, occupancy and tariff profile, not live meter data.",
                "sh.limit2": "The intent classifier is trained on synthetic bilingual templates; unusual phrasing may fall back to keyword rules.",
                "sh.limit3": "Devices are simulated in SQLite. Sensor values can be toggled for demonstration, but no real hardware is connected.",
                "sh.type.light": "Light",
                "sh.type.ac": "Air conditioner",
                "sh.type.curtain": "Curtain",
                "sh.type.tv": "TV",
                "sh.type.speaker": "Speaker",
                "sh.type.purifier": "Purifier",
                "sh.type.water_heater": "Water heater",
                "sh.type.fridge": "Fridge",
                "sh.type.door_lock": "Door lock",
                "sh.type.sensor": "Sensor",
                "sh.type.fan": "Fan",
                "sh.type.hood": "Range hood",
                "sh.mode.cool": "Cool",
                "sh.mode.heat": "Heat",
                "sh.mode.fan": "Fan",
                "sh.mode.auto": "Auto",
                "sh.fan.low": "Low",
                "sh.fan.auto": "Auto",
                "sh.fan.mid": "Mid",
                "sh.fan.high": "High",
                "sh.kind.command": "Command",
                "sh.kind.scene": "Scene",
                "sh.kind.device": "Device",
                "sh.kind.conflict": "Conflict",
                "sh.kind.system": "System",
            },
            zh: {
                "sh.title": "智能家居中央控制大脑",
                "sh.subtitle": "输入或点选一句自然语言指令，意图分类、设备图谱、规则引擎与 Q-Learning 节能策略会把它变成多设备联动。",
                "sh.modelBadge": "意图模型",
                "sh.offline": "离线运行",
                "sh.refresh": "刷新",
                "sh.loading": "加载中…",
                "sh.loadingDevices": "正在加载设备与模型…",
                "sh.loadFailed": "无法加载家庭数据",
                "sh.retry": "重试",
                "sh.commandTitle": "自然语言指令",
                "sh.commandPlaceholder": "试试“我要看电影了”“我有点冷”“晚安”…",
                "sh.send": "发送",
                "sh.try": "试试：",
                "sh.confidence": "置信度",
                "sh.secondGuess": "次优猜测",
                "sh.room": "房间",
                "sh.device": "设备",
                "sh.value": "数值",
                "sh.any": "任意",
                "sh.sourceModel": "模型",
                "sh.sourceRule": "规则",
                "sh.sourceMixed": "模型 + 规则",
                "sh.sourceFallback": "兜底",
                "sh.conflictTitle": "检测到冲突",
                "sh.dismiss": "关闭",
                "sh.ruleNotes": "自动化联动",
                "sh.automation": "规则",
                "sh.scenes": "场景",
                "sh.builder": "场景编排",
                "sh.noScenes": "还没有场景。",
                "sh.devices": "设备",
                "sh.active": "运行中",
                "sh.noDevices": "这个房间没有设备。",
                "sh.on": "开",
                "sh.off": "关",
                "sh.open": "打开",
                "sh.closed": "关闭",
                "sh.locked": "已上锁",
                "sh.unlocked": "已解锁",
                "sh.volume": "音量",
                "sh.speed": "档位",
                "sh.mode": "模式",
                "sh.position": "开合度",
                "sh.battery": "电量",
                "sh.protected": "受保护",
                "sh.alarm": "报警",
                "sh.clear": "正常",
                "sh.wet": "漏水",
                "sh.dry": "干燥",
                "sh.motion": "有人",
                "sh.idle": "无人",
                "sh.activity": "活动日志",
                "sh.noActivity": "还没有活动记录。",
                "sh.energySnapshot": "能耗快照",
                "sh.viewEnergy": "能源页",
                "sh.baseline": "基线",
                "sh.current": "实时估算",
                "sh.policy": "Q 策略",
                "sh.savings": "节省",
                "sh.conflictsCount": "冲突",
                "sh.quickStats": "快捷统计",
                "sh.commands": "指令数",
                "sh.sceneRuns": "场景执行",
                "sh.customScenes": "自定义场景",
                "sh.intentAccuracy": "意图准确率",
                "sh.deviceUpdated": "设备已更新。",
                "sh.builderTitle": "场景编排",
                "sh.builderSub": "自由组合多设备场景。内置场景只读；自定义场景只属于当前账号。",
                "sh.sceneList": "全部场景",
                "sh.sceneEditor": "编辑器",
                "sh.editScene": "编辑场景",
                "sh.newScene": "新建场景",
                "sh.nameEn": "英文名",
                "sh.nameZh": "中文名",
                "sh.icon": "图标",
                "sh.actions": "设备动作",
                "sh.actionCount": "个动作",
                "sh.addAction": "添加动作",
                "sh.remove": "移除",
                "sh.selectDevice": "选择设备",
                "sh.actionPower": "电源",
                "sh.actionTemp": "温度（°C）",
                "sh.actionBrightness": "亮度（%）",
                "sh.actionPosition": "开合度（%）",
                "sh.actionVolume": "音量（%）",
                "sh.actionSpeed": "档位",
                "sh.actionLock": "门锁",
                "sh.noActions": "至少添加一个设备动作。",
                "sh.nameRequired": "请填写中英文名称。",
                "sh.actionsRequired": "请至少添加一个动作。",
                "sh.sceneHint": "应用场景后修改立即生效。",
                "sh.sceneSaved": "场景已保存。",
                "sh.sceneDeleted": "场景已删除。",
                "sh.confirmDeleteScene": "确定删除这个自定义场景？此操作不可撤销。",
                "sh.builtin": "内置",
                "sh.custom": "自定义",
                "sh.apply": "执行",
                "sh.edit": "编辑",
                "sh.delete": "删除",
                "sh.save": "保存",
                "sh.cancel": "取消",
                "sh.energyTitle": "能源与 Q-Learning",
                "sh.energySub": "对比典型基线、按当前设备状态缩放的实时估算，以及表格型 Q-Learning 学到的节能日程。",
                "sh.baselineKwh": "基线日耗电",
                "sh.currentKwh": "实时估算",
                "sh.policyKwh": "Q 策略日耗电",
                "sh.savingsPct": "模拟节省",
                "sh.baselineFoot": "典型家庭日",
                "sh.currentFoot": "按当前状态缩放",
                "sh.policyFoot": "Q 贪心日程",
                "sh.costSave": "节省电费",
                "sh.hourlyCurve": "24 小时负荷曲线",
                "sh.peak": "峰时",
                "sh.offpeak": "谷时",
                "sh.shoulder": "平时",
                "sh.deviceBreakdown": "设备能耗分解",
                "sh.policyTips": "Q 策略建议",
                "sh.episodes": "训练回合",
                "sh.states": "状态数",
                "sh.alpha": "学习率 α",
                "sh.gamma": "折扣 γ",
                "sh.avgComfort": "平均舒适度",
                "sh.peakEco": "峰时节能率",
                "sh.energyNote": "奖励同时考虑舒适度、电费和相对基线的节能奖励；峰时电价为 18:00–21:00。",
                "sh.policy24": "24 小时策略",
                "sh.hour": "小时",
                "sh.action": "动作",
                "sh.target": "目标",
                "sh.kwh": "电量",
                "sh.price": "电价",
                "sh.tip": "建议",
                "sh.qLearning": "Q-Learning",
                "sh.heuristic": "启发式兜底",
                "sh.methodTitle": "方法与指标",
                "sh.methodSub": "一句话如何变成多设备联动，以及离线训练真实测得的指标。",
                "sh.pipeline": "处理流程",
                "sh.stepIntent": "意图分类",
                "sh.stepSlots": "槽位填充",
                "sh.stepGraph": "设备图谱",
                "sh.stepPolicy": "节能策略",
                "sh.roomsCount": "个房间",
                "sh.devicesCount": "台设备",
                "sh.intentModel": "意图分类器",
                "sh.slotModel": "槽位填充",
                "sh.graphModel": "设备知识图谱",
                "sh.rulesEngine": "规则引擎与冲突",
                "sh.qModel": "Q-Learning 节能策略",
                "sh.limitations": "局限性",
                "sh.algorithm": "算法",
                "sh.accuracy": "准确率",
                "sh.mlpAccuracy": "MLP 对比",
                "sh.macroF1": "宏平均 F1",
                "sh.samples": "样本数",
                "sh.train": "训练",
                "sh.test": "测试",
                "sh.features": "特征数",
                "sh.classes": "类别数",
                "sh.class": "类别",
                "sh.support": "支持数",
                "sh.f1": "F1",
                "sh.precision": "精确率",
                "sh.recall": "召回率",
                "sh.unit": "单位",
                "sh.overall": "总体",
                "sh.slotSamples": "槽位测试样本",
                "sh.roomsLexicon": "房间词组",
                "sh.deviceLexicon": "设备词组",
                "sh.synonyms": "同义词",
                "sh.slotNote": "槽位填充是确定性的：房间/设备用最长匹配词表，数值用温度、百分比、音量正则。",
                "sh.nodes": "节点",
                "sh.edges": "边",
                "sh.dependencies": "依赖关系",
                "sh.graphNote": "房间包含设备（浅色边）；橙色虚线是 pairs_with、requires_closed、reads 等依赖关系。",
                "sh.dailyEnergy": "日耗电",
                "sh.baselineEnergy": "基线耗电",
                "sh.actionSpace": "动作空间",
                "sh.lightFactor": "灯光系数",
                "sh.qNote": "每个回合模拟 24 小时；策略在学到的 Q 表上做贪心选择，无人时段自然变成低能耗。",
                "sh.limit1": "能源模型是教学仿真：使用固定的天气、占用与电价曲线，不读取真实电表。",
                "sh.limit2": "意图分类器由中英文模板合成训练；非常规说法可能退化为关键词规则。",
                "sh.limit3": "设备状态保存在 SQLite 中；传感器可手动模拟，但没有连接真实硬件。",
                "sh.type.light": "灯光",
                "sh.type.ac": "空调",
                "sh.type.curtain": "窗帘",
                "sh.type.tv": "电视",
                "sh.type.speaker": "音箱",
                "sh.type.purifier": "净化器",
                "sh.type.water_heater": "热水器",
                "sh.type.fridge": "冰箱",
                "sh.type.door_lock": "门锁",
                "sh.type.sensor": "传感器",
                "sh.type.fan": "风扇",
                "sh.type.hood": "抽油烟机",
                "sh.mode.cool": "制冷",
                "sh.mode.heat": "制热",
                "sh.mode.fan": "送风",
                "sh.mode.auto": "自动",
                "sh.fan.low": "低",
                "sh.fan.auto": "自动",
                "sh.fan.mid": "中",
                "sh.fan.high": "高",
                "sh.kind.command": "指令",
                "sh.kind.scene": "场景",
                "sh.kind.device": "设备",
                "sh.kind.conflict": "冲突",
                "sh.kind.system": "系统",
            },
        },
    };
})();
