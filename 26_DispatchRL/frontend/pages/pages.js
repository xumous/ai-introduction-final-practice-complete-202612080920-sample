/* ==========================================================================
   pages.js —— 强化学习资源调度模拟器（DispatchRL）的业务页面

   页面结构：
   - Simulator：地图编辑、拥堵注入、Q-Learning 训练、曲线、路径回放、Q 表导出；
   - Compare：学习策略与 A* 基线在同一批拥堵场景下的指标对比；
   - Maps / Ops：地图库与多目标派件顺序实验（逐段比较总奖励与总长度）；
   - Method / About：MDP、Q-Learning、A*、拥堵模型、奖励函数与限制说明。

   平台能力通过 window.AIP 访问；组件在运行时才使用 AIP，因此文件加载阶段不解构它。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式：尽早暴露拼写错误与意外全局变量。

    /* ------------------------------------------------------------------
       一、样式注入与通用工具
       ------------------------------------------------------------------ */

    // ↓ 样式表元素 id：重复加载 pages.js 时避免插入多份样式。
    var STYLE_ID = "dispatch-rl-styles";

    // ↓ 只在尚未注入时创建 <style>，保证热重载不会叠加样式。
    if (!document.getElementById(STYLE_ID)) {
        // ↓ 创建 style 元素。
        var styleEl = document.createElement("style");
        // ↓ 设置 id，便于检测。
        styleEl.id = STYLE_ID;
        // ↓ 样式文本：每条声明都带中文注释，说明布局目的。
        styleEl.textContent = [
            ".dispatch-board {",
            "  display: grid; /* 网格容器：CSS Grid 自动均分列宽，12×12 也能完整显示 */",
            "  gap: 4px; /* 格子间距 4px，兼顾点击面积与整体尺寸 */",
            "  width: 100%; /* 占满卡片宽度，随容器自适应 */",
            "  user-select: none; /* 拖拽点击时不选中文字，交互更顺滑 */",
            "}",
            ".dispatch-cell {",
            "  aspect-ratio: 1 / 1; /* 正方形格子：宽高自动相等，地图不会变形 */",
            "  border-radius: 5px; /* 小圆角，视觉更柔和 */",
            "  display: flex; /* 用弹性布局让文字居中 */",
            "  align-items: center; /* 垂直居中 */",
            "  justify-content: center; /* 水平居中 */",
            "  border: 1px solid var(--border); /* 默认细边框，区分相邻格子 */",
            "  background: var(--surface-2); /* 默认底色来自平台设计令牌，自动适配深色主题 */",
            "  color: var(--muted); /* 默认文字颜色 */",
            "  transition: transform .12s ease, background .12s ease; /* 悬停与路径变化的过渡动画 */",
            "  cursor: pointer; /* 可点击格子显示手型光标 */",
            "  overflow: hidden; /* 防止标签溢出圆角 */",
            "}",
            ".dispatch-cell:hover {",
            "  transform: scale(1.06); /* 悬停轻微放大，提供明确的点击反馈 */",
            "  z-index: 2; /* 放大时覆盖相邻格子，避免被裁切 */",
            "}",
            ".dispatch-cell.is-obstacle {",
            "  background-image: repeating-linear-gradient(45deg, rgba(255,255,255,.12) 0 4px, transparent 4px 8px); /* 斜纹表示障碍 */",
            "  cursor: not-allowed; /* 障碍不可通行，光标提示禁止 */",
            "}",
            ".dispatch-cell.is-current {",
            "  outline: 3px solid var(--text); /* 当前回放位置用粗描边突出 */",
            "  outline-offset: 1px; /* 描边与格子留 1px 间距，避免贴合 */",
            "}",
            ".dispatch-cell-label {",
            "  font-family: var(--font-mono); /* 使用等宽字体，S 与序号更清晰 */",
            "  font-size: 10px; /* 小号字，12×12 时不挤压 */",
            "  font-weight: 700; /* 加粗提升可读性 */",
            "  line-height: 1; /* 紧凑行高，避免撑高格子 */",
            "}",
            ".dispatch-legend {",
            "  display: flex; /* 图例横向排列 */",
            "  flex-wrap: wrap; /* 空间不足时自动换行 */",
            "  gap: 10px; /* 图例项间距 */",
            "  align-items: center; /* 垂直对齐 */",
            "}",
            ".legend-swatch {",
            "  width: 10px; /* 色块宽度 */",
            "  height: 10px; /* 色块高度 */",
            "  border-radius: 3px; /* 小圆角 */",
            "  display: inline-block; /* 与文字同一行 */",
            "  margin-right: 4px; /* 与文字间距 */",
            "}",
            ".dispatch-toolbar {",
            "  display: flex; /* 工具栏横向排列 */",
            "  flex-wrap: wrap; /* 小屏自动换行 */",
            "  gap: 6px; /* 按钮间距 */",
            "  align-items: center; /* 垂直对齐 */",
            "}",
            ".replay-progress {",
            "  height: 6px; /* 进度条高度 */",
            "  border-radius: 999px; /* 胶囊形 */",
            "  background: var(--surface-2); /* 轨道底色 */",
            "  overflow: hidden; /* 让填充遵循圆角 */",
            "}",
            ".replay-progress > div {",
            "  height: 100%; /* 填充占满轨道高度 */",
            "  background: var(--accent); /* 填充使用主题色 */",
            "  transition: width .18s linear; /* 回放时平滑推进 */",
            "}",
            ".metric-row {",
            "  display: flex; /* 行内两端对齐 */",
            "  justify-content: space-between; /* 指标名在左、数值在右 */",
            "  align-items: baseline; /* 基线对齐，数字更稳 */",
            "  padding: 7px 0; /* 行内上下留白 */",
            "  border-bottom: 1px dashed var(--border); /* 细分隔线 */",
            "}",
            ".metric-row:last-child {",
            "  border-bottom: none; /* 最后一行不画分隔线 */",
            "}",
            ".ops-map-card {",
            "  cursor: pointer; /* 地图卡片可点击 */",
            "  transition: transform .15s ease, border-color .15s ease; /* 悬停动画 */",
            "}",
            ".ops-map-card:hover {",
            "  transform: translateY(-2px); /* 悬停上浮，强调可选中 */",
            "  border-color: var(--accent); /* 边框变成主题色 */",
            "}",
            ".ops-map-card.active {",
            "  border-color: var(--accent); /* 选中状态高亮边框 */",
            "  box-shadow: 0 0 0 2px var(--accent-soft); /* 外圈柔光 */",
            "}",
            ".order-chip {",
            "  display: inline-flex; /* 序号与坐标横向排列 */",
            "  align-items: center; /* 垂直居中 */",
            "  gap: 6px; /* 序号与坐标间距 */",
            "  padding: 5px 9px; /* 内边距 */",
            "  border-radius: 999px; /* 胶囊形 */",
            "  background: var(--surface-2); /* 背景底色 */",
            "  border: 1px solid var(--border); /* 细边框 */",
            "  font-family: var(--font-mono); /* 坐标使用等宽字体 */",
            "  font-size: 11px; /* 小号字 */",
            "}",
            ".formula-block {",
            "  font-family: var(--font-mono); /* 公式使用等宽字体 */",
            "  font-size: 12px; /* 小号字 */",
            "  line-height: 1.8; /* 行距宽松，便于阅读 */",
            "  padding: 12px 14px; /* 内边距 */",
            "  border-radius: 8px; /* 圆角 */",
            "  background: var(--surface-2); /* 背景底色 */",
            "  border: 1px solid var(--border); /* 细边框 */",
            "  overflow-x: auto; /* 长公式可横向滚动 */",
            "}",
        ].join("\n"); // ↑ 用换行拼接每一条 CSS，保持可读性。
        // ↓ 插入 <head>。
        document.head.appendChild(styleEl);
    }

    /**
     * 把 #RRGGBB 颜色转成 rgba 字符串，用于路径与拥堵的半透明底色。
     */
    function rgba(hex, alpha) {
        // ↓ 去掉 # 并兜底默认主题色。
        var value = (hex || "#047857").replace("#", "");
        // ↓ 三位缩写补成六位。
        if (value.length === 3) {
            // ↓ 逐字符复制。
            value = value.split("").map(function (ch) {
                return ch + ch;
            }).join("");
        }
        // ↓ 红通道。
        var r = parseInt(value.slice(0, 2), 16) || 0;
        // ↓ 绿通道。
        var g = parseInt(value.slice(2, 4), 16) || 0;
        // ↓ 蓝通道。
        var b = parseInt(value.slice(4, 6), 16) || 0;
        // ↓ 返回 rgba。
        return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
    }

    /**
     * 把比例转成百分比文本；非数字返回占位符。
     */
    function pct(value) {
        // ↓ 数字才格式化。
        if (value === null || value === undefined || isNaN(Number(value))) {
            // ↓ 占位。
            return "—";
        }
        // ↓ 四舍五入到整数百分比。
        return Math.round(Number(value) * 100) + "%";
    }

    /**
     * 计算简单滑动平均；用于在奖励曲线上叠加平滑线。
     */
    function movingAverage(values, window) {
        // ↓ 非数组返回空。
        if (!Array.isArray(values)) {
            // ↓ 空数组。
            return [];
        }
        // ↓ 窗口至少 1。
        var size = Math.max(1, Number(window) || 1);
        // ↓ 结果。
        var out = [];
        // ↓ 累计和。
        var total = 0;
        // ↓ 逐点。
        for (var i = 0; i < values.length; i += 1) {
            // ↓ 加入当前值。
            total += Number(values[i]) || 0;
            // ↓ 超出窗口减去最旧值。
            if (i >= size) {
                // ↓ 减去。
                total -= Number(values[i - size]) || 0;
            }
            // ↓ 实际窗口长度。
            var length = Math.min(i + 1, size);
            // ↓ 平均值保留两位。
            out.push(Number((total / length).toFixed(2)));
        }
        // ↓ 返回。
        return out;
    }

    /**
     * 坐标数组转成 "r,c" 集合，便于 O(1) 判断路径是否经过某格。
     */
    function cellSet(cells) {
        // ↓ 结果对象。
        var out = {};
        // ↓ 遍历坐标。
        (cells || []).forEach(function (cell) {
            // ↓ 只接受 [r,c]。
            if (cell && cell.length >= 2) {
                // ↓ 记录。
                out[cell[0] + "," + cell[1]] = true;
            }
        });
        // ↓ 返回。
        return out;
    }

    /* ------------------------------------------------------------------
       二、网格棋盘组件
       ------------------------------------------------------------------ */

    // ↓ 棋盘组件：Simulator 交互编辑与 Ops 只读预览共用同一套渲染逻辑。
    var GridBoard = {
        // ↓ 组件名，便于 Vue 调试工具识别。
        name: "DispatchGrid",
        // ↓ 属性：所有布局与路径都由父组件传入，组件本身不持有业务状态。
        props: {
            // ↓ 行数。
            rows: {type: Number, default: 12},
            // ↓ 列数。
            cols: {type: Number, default: 12},
            // ↓ 起点。
            start: {
                type: Array, default: function () {
                    return [0, 0];
                }
            },
            // ↓ 按顺序访问的目标。
            targets: {
                type: Array, default: function () {
                    return [];
                }
            },
            // ↓ 障碍坐标列表。
            obstacles: {
                type: Array, default: function () {
                    return [];
                }
            },
            // ↓ 拥堵列表 [{r,c,severity}]。
            congestion: {
                type: Array, default: function () {
                    return [];
                }
            },
            // ↓ Q 策略路径。
            qPath: {
                type: Array, default: function () {
                    return [];
                }
            },
            // ↓ A* 路径。
            astarPath: {
                type: Array, default: function () {
                    return [];
                }
            },
            // ↓ 回放当前位置 [r,c]。
            current: {type: Array, default: null},
            // ↓ 是否允许点击编辑。
            interactive: {type: Boolean, default: false},
        },
        // ↓ 计算属性：把数组转成集合，再生成每个格子的样式与标签。
        computed: {
            // ↓ 棋盘容器样式：列数由地图决定。
            boardStyle: function () {
                // ↓ 用 repeat 均分列宽。
                return {gridTemplateColumns: "repeat(" + this.cols + ", minmax(0, 1fr))"};
            },
            // ↓ 格子列表。
            cells: function () {
                // ↓ 障碍集合。
                var obstacles = cellSet(this.obstacles);
                // ↓ 目标序号映射。
                var targets = {};
                // ↓ 遍历目标。
                (this.targets || []).forEach(function (cell, index) {
                    // ↓ 序号从 1 开始。
                    targets[cell[0] + "," + cell[1]] = index + 1;
                });
                // ↓ 拥堵严重度映射。
                var congestion = {};
                // ↓ 遍历拥堵列表。
                (this.congestion || []).forEach(function (item) {
                    // ↓ 记录严重度。
                    congestion[item.r + "," + item.c] = item.severity;
                });
                // ↓ Q 路径集合。
                var qSet = cellSet(this.qPath);
                // ↓ A* 路径集合。
                var aSet = cellSet(this.astarPath);
                // ↓ 当前回放位置键。
                var currentKey = this.current ? this.current[0] + "," + this.current[1] : "";
                // ↓ 当前主题色。
                var accent = window.AIP.accent();
                // ↓ 起点键。
                var startKey = (this.start && this.start.length >= 2) ? this.start[0] + "," + this.start[1] : "";
                // ↓ 结果。
                var cells = [];
                // ↓ 逐行。
                for (var r = 0; r < this.rows; r += 1) {
                    // ↓ 逐列。
                    for (var c = 0; c < this.cols; c += 1) {
                        // ↓ 键。
                        var key = r + "," + c;
                        // ↓ 默认样式。
                        var style = {background: "var(--surface-2)", color: "var(--muted)"};
                        // ↓ 默认标签。
                        var label = "";
                        // ↓ 默认类名。
                        var classes = ["dispatch-cell"];
                        // ↓ 悬停提示。
                        var title = "row " + r + ", col " + c;
                        // ↓ 障碍优先渲染。
                        if (obstacles[key]) {
                            // ↓ 类名。
                            classes.push("is-obstacle");
                            // ↓ 深色底。
                            style.background = "var(--text)";
                            // ↓ 提示。
                            title += " · obstacle";
                            // ↓ 非障碍。
                        } else {
                            // ↓ 拥堵底色：严重度越高越接近橙色。
                            if (congestion[key]) {
                                // ↓ 半透明橙色。
                                style.background = rgba("#f59e0b", 0.16 + Number(congestion[key]) * 0.14);
                                // ↓ 提示。
                                title += " · congestion " + congestion[key];
                            }
                            // ↓ A* 路径：灰色虚线。
                            if (aSet[key]) {
                                // ↓ 虚线边框。
                                style.border = "2px dashed #94a3b8";
                            }
                            // ↓ Q 路径：主题色底与描边。
                            if (qSet[key]) {
                                // ↓ 半透明主题色。
                                style.background = rgba(accent, 0.24);
                                // ↓ 内描边。
                                style.boxShadow = "inset 0 0 0 2px " + rgba(accent, 0.9);
                            }
                            // ↓ 目标：强调色底并显示序号。
                            if (targets[key]) {
                                // ↓ 更明显的主题色。
                                style.background = rgba(accent, 0.38);
                                // ↓ 序号标签。
                                label = String(targets[key]);
                                // ↓ 提示。
                                title += " · target " + targets[key];
                            }
                            // ↓ 拥堵格显示严重度数字（目标格优先显示序号）。
                            if (congestion[key] && !targets[key]) {
                                // ↓ 标签。
                                label = String(congestion[key]);
                            }
                            // ↓ 起点最高优先级。
                            if (key === startKey) {
                                // ↓ 深色底。
                                style.background = "var(--text)";
                                // ↓ 反色文字。
                                style.color = "var(--surface)";
                                // ↓ 标签 S。
                                label = "S";
                                // ↓ 提示。
                                title += " · start";
                            }
                            // ↓ 当前回放位置。
                            if (currentKey === key) {
                                // ↓ 类名。
                                classes.push("is-current");
                            }
                        }
                        // ↓ 追加格子。
                        cells.push({key: key, r: r, c: c, label: label, style: style, classes: classes, title: title});
                    }
                }
                // ↓ 返回。
                return cells;
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 点击格子：只在可编辑模式下向父组件派发事件。
            pick: function (r, c) {
                // ↓ 不可编辑直接返回。
                if (!this.interactive) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 派发。
                this.$emit("pick", r, c);
            },
        },
        // ↓ 模板：每个格子用 div 渲染，样式与标签来自 computed。
        template: `
      <div class="dispatch-board" :style="boardStyle">
        <!-- ↓ 逐个格子：点击时把行列号抛给父组件 -->
        <div v-for="cell in cells" :key="cell.key" :class="cell.classes" :style="cell.style" :title="cell.title" @click="pick(cell.r, cell.c)">
          <!-- ↓ 格子文字：S、目标序号或拥堵严重度 -->
          <span class="dispatch-cell-label">{{ cell.label }}</span>
        </div>
      </div>
    `,
    };

    /* ------------------------------------------------------------------
       三、模拟器视图
       ------------------------------------------------------------------ */

    // ↓ 模拟器组件：地图编辑 + 训练 + 回放。
    var SimulatorView = {
        // ↓ 组件名。
        name: "DispatchSimulator",
        // ↓ 注册棋盘组件。
        components: {GridBoard: GridBoard},
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dr.title') }}</h1>
            <p class="page-sub">{{ t('dr.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('dr.offline') }}</span>
            <span class="badge" v-if="runId">#{{ runId }}</span>
            <button class="btn btn-ghost" @click="exportQtable" :disabled="!selected">
              <Icon name="download" :size="15" /> {{ t('dr.export') }}
            </button>
          </div>
        </div>

        <!-- ↓ 加载地图失败提示 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body">
            <div class="error-text">{{ error }}</div>
            <button class="btn btn-sm btn-ghost mt-8" @click="loadMaps">{{ t('dr.retry') }}</button>
          </div>
        </div>

        <!-- ↓ 顶部指标卡 -->
        <div class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.successRate') }}</div>
            <div class="stat-value">{{ pct(displayMetrics.success_rate) }}</div>
            <div class="stat-foot">{{ t('dr.rlPolicy') }} · {{ evalLabel }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.avgReward') }}</div>
            <div class="stat-value">{{ fmtNum(displayMetrics.avg_reward) }}</div>
            <div class="stat-foot">{{ t('dr.rewardFoot') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.avgSteps') }}</div>
            <div class="stat-value">{{ fmtNum(displayMetrics.avg_steps) }}</div>
            <div class="stat-foot">{{ t('dr.stepsFoot') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.qStates') }}</div>
            <div class="stat-value">{{ displayMetrics.q_states || '—' }}</div>
            <div class="stat-foot">{{ t('dr.qStatesFoot') }}</div>
          </div>
        </div>

        <div class="split mt-16">
          <!-- ↓ 左栏：地图编辑器与训练参数 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.mapEditor') }}</div>
                <div class="row" style="gap:6px;flex-wrap:wrap;">
                  <select class="select" v-model="selected" @change="useMap(selected)" style="width:auto;min-width:150px;">
                    <option v-for="map in maps" :key="map.key" :value="map.key">{{ map.name[locale] || map.name.en }}</option>
                  </select>
                </div>
              </div>
              <div class="card-body">
                <!-- ↓ 工具栏：选择编辑对象 -->
                <div class="dispatch-toolbar" style="margin-bottom:10px;">
                  <button class="chip" :class="{ 'badge-accent': tool === 'obstacle' }" @click="tool = 'obstacle'">{{ t('dr.toolObstacle') }}</button>
                  <button class="chip" :class="{ 'badge-accent': tool === 'congestion' }" @click="tool = 'congestion'">{{ t('dr.toolCongestion') }}</button>
                  <button class="chip" :class="{ 'badge-accent': tool === 'start' }" @click="tool = 'start'">{{ t('dr.toolStart') }}</button>
                  <button class="chip" :class="{ 'badge-accent': tool === 'target' }" @click="tool = 'target'">{{ t('dr.toolTarget') }}</button>
                  <button class="chip" :class="{ 'badge-accent': tool === 'erase' }" @click="tool = 'erase'">{{ t('dr.toolErase') }}</button>
                </div>

                <!-- ↓ 交互棋盘：点击编辑障碍、拥堵、起点与目标 -->
                <GridBoard
                  :rows="rows" :cols="cols" :start="start" :targets="targets" :obstacles="obstacles"
                  :congestion="congestionList" :q-path="qPath" :astar-path="astarPath"
                  :current="currentCell" :interactive="true" @pick="onCell" />

                <!-- ↓ 图例 -->
                <div class="dispatch-legend mt-16">
                  <span class="small muted"><span class="legend-swatch" style="background:var(--text);"></span>{{ t('dr.legendStart') }}</span>
                  <span class="small muted"><span class="legend-swatch" style="background:var(--accent);"></span>{{ t('dr.legendTarget') }}</span>
                  <span class="small muted"><span class="legend-swatch" style="background:var(--text);opacity:.65;"></span>{{ t('dr.legendObstacle') }}</span>
                  <span class="small muted"><span class="legend-swatch" style="background:#f59e0b;"></span>{{ t('dr.legendCongestion') }}</span>
                  <span class="small muted"><span class="legend-swatch" style="background:var(--accent);opacity:.45;"></span>{{ t('dr.legendQ') }}</span>
                  <span class="small muted"><span class="legend-swatch" style="background:#94a3b8;"></span>{{ t('dr.legendA') }}</span>
                </div>

                <!-- ↓ 拥堵操作与布局重置 -->
                <div class="dispatch-toolbar mt-16">
                  <button class="btn btn-sm btn-ghost" @click="randomCongestion" :disabled="training">
                    <Icon name="spark" :size="14" /> {{ t('dr.randomCongestion') }}
                  </button>
                  <button class="btn btn-sm btn-ghost" @click="clearCongestion" :disabled="training || congestionList.length === 0">
                    <Icon name="x" :size="14" /> {{ t('dr.clearCongestion') }}
                  </button>
                  <button class="btn btn-sm btn-ghost" @click="resetLayout" :disabled="training">
                    <Icon name="refresh" :size="14" /> {{ t('dr.resetLayout') }}
                  </button>
                  <span class="badge" v-if="congestionList.length">{{ congestionList.length }} {{ t('dr.congestionCells') }}</span>
                </div>
                <div class="hint mt-8">{{ t('dr.cellHint') }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.training') }}</div>
                <span class="badge" v-if="training">{{ t('dr.trainingRun') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 预设：一键填入常用参数 -->
                <div class="dispatch-toolbar" style="margin-bottom:10px;">
                  <button v-for="preset in presets" :key="preset.key" class="chip" @click="applyPreset(preset)">
                    {{ preset.name[locale] || preset.name.en }}
                  </button>
                </div>
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('dr.episodes') }}</label>
                    <input class="input" type="number" min="20" max="1500" step="10" v-model.number="episodes" :disabled="training">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('dr.alpha') }}</label>
                    <input class="input" type="number" min="0.01" max="0.9" step="0.01" v-model.number="alpha" :disabled="training">
                  </div>
                </div>
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('dr.gamma') }}</label>
                    <input class="input" type="number" min="0.5" max="0.99" step="0.01" v-model.number="gamma" :disabled="training">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('dr.epsilon') }}</label>
                    <input class="input" type="number" min="0" max="1" step="0.01" v-model.number="epsilon" :disabled="training">
                  </div>
                </div>
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('dr.density') }}</label>
                    <input class="input" type="number" min="0" max="0.12" step="0.005" v-model.number="density" :disabled="training">
                  </div>
                  <div class="field">
                    <label class="label">{{ t('dr.maxSteps') }}</label>
                    <input class="input" type="number" min="30" max="400" step="10" v-model.number="maxSteps" :disabled="training">
                  </div>
                </div>
                <div class="row between mt-16">
                  <span class="hint">{{ t('dr.trainHint') }}</span>
                  <div class="row" style="gap:8px;">
                    <button class="btn btn-ghost" @click="simulate" :disabled="training || simulating || !selected">
                      <span v-if="simulating" class="btn-spinner"></span>
                      <Icon v-else name="play" :size="15" />
                      <span>{{ t('dr.simulate') }}</span>
                    </button>
                    <button class="btn btn-primary" @click="train" :disabled="training || !selected">
                      <span v-if="training" class="btn-spinner"></span>
                      <Icon v-else name="spark" :size="15" />
                      <span>{{ training ? t('dr.trainingRun') : t('dr.train') }}</span>
                    </button>
                  </div>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：曲线与路径回放 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.curves') }}</div>
                <span class="badge" v-if="curves">{{ curves.rewards.length }} {{ t('dr.episodesUnit') }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 无曲线时的空状态 -->
                <div v-if="!curves" class="empty" style="padding:28px 16px;">
                  <div class="empty-icon"><Icon name="chart" /></div>
                  <div class="empty-title">{{ t('dr.noCurves') }}</div>
                  <div class="empty-text">{{ t('dr.noCurvesText') }}</div>
                </div>
                <!-- ↓ 两张曲线图 -->
                <template v-else>
                  <div class="label">{{ t('dr.rewardCurve') }}</div>
                  <div ref="rewardChart" class="chart sm"></div>
                  <div class="label mt-16">{{ t('dr.learningCurve') }}</div>
                  <div ref="trainChart" class="chart sm"></div>
                  <div class="dispatch-legend mt-8">
                    <span class="small muted"><span class="legend-swatch" style="background:var(--accent);"></span>{{ t('dr.successRate') }}</span>
                    <span class="small muted"><span class="legend-swatch" style="background:#f59e0b;"></span>{{ t('dr.epsilon') }}</span>
                  </div>
                </template>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.policy') }}</div>
                <span class="badge" v-if="source">{{ sourceLabel }}</span>
              </div>
              <div class="card-body">
                <!-- ↓ 无策略时的空状态 -->
                <div v-if="!policy" class="empty" style="padding:28px 16px;">
                  <div class="empty-icon"><Icon name="grid" /></div>
                  <div class="empty-title">{{ t('dr.noPolicy') }}</div>
                  <div class="empty-text">{{ t('dr.noPolicyText') }}</div>
                </div>
                <!-- ↓ 策略与 A* 指标 -->
                <template v-else>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.rlPolicy') }}</span>
                    <span class="mono small">{{ policy.q.success ? t('dr.reached') : t('dr.timeout') }} · {{ policy.q.steps }} {{ t('dr.stepsUnit') }} · {{ fmtNum(policy.q.reward) }}</span>
                  </div>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.astarBaseline') }}</span>
                    <span class="mono small">{{ policy.astar.success ? t('dr.reached') : t('dr.timeout') }} · {{ policy.astar.steps }} {{ t('dr.stepsUnit') }} · {{ fmtNum(policy.astar.reward) }}</span>
                  </div>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.lengthGap') }}</span>
                    <span class="mono small">{{ policy.totals.length_gap > 0 ? '+' : '' }}{{ policy.totals.length_gap }} {{ t('dr.stepsUnit') }}</span>
                  </div>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.rewardGap') }}</span>
                    <span class="mono small">{{ policy.totals.reward_gap > 0 ? '+' : '' }}{{ fmtNum(policy.totals.reward_gap) }}</span>
                  </div>

                  <!-- ↓ 回放控制 -->
                  <div class="row between mt-16" style="flex-wrap:wrap;gap:8px;">
                    <div class="row" style="gap:6px;">
                      <button class="btn btn-sm btn-primary" @click="togglePlay" :disabled="qPath.length === 0">
                        <Icon :name="playing ? 'x' : 'play'" :size="14" />
                        <span>{{ playing ? t('dr.pause') : t('dr.play') }}</span>
                      </button>
                      <select class="select" v-model.number="speed" @change="setSpeed(speed)" style="width:auto;">
                        <option :value="0.5">0.5×</option>
                        <option :value="1">1×</option>
                        <option :value="2">2×</option>
                        <option :value="4">4×</option>
                      </select>
                    </div>
                    <span class="mono small">{{ playIndex + 1 }} / {{ qPath.length }}</span>
                  </div>
                  <div class="replay-progress mt-8">
                    <div :style="{ width: progressWidth }"></div>
                  </div>
                  <div class="hint mt-8">{{ t('dr.playHint') }}</div>
                </template>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 组件数据。
        data: function () {
            // ↓ 返回状态对象。
            return {
                // ↓ 平台对象，模板中可直接用 AIP.icons 等。
                AIP: window.AIP,
                // ↓ 地图列表。
                maps: [],
                // ↓ 训练预设。
                presets: [],
                // ↓ 默认参数。
                defaults: {},
                // ↓ 用户每张地图的最新训练。
                latestRuns: [],
                // ↓ 当前地图 key。
                selected: "",
                // ↓ 当前地图尺寸。
                rows: 12,
                // ↓ 列数。
                cols: 12,
                // ↓ 起点。
                start: [0, 0],
                // ↓ 目标序列。
                targets: [],
                // ↓ 障碍列表。
                obstacles: [],
                // ↓ 拥堵映射：key -> severity。
                congestionMap: {},
                // ↓ 当前编辑工具。
                tool: "obstacle",
                // ↓ 训练参数。
                episodes: 400,
                // ↓ 学习率。
                alpha: 0.2,
                // ↓ 折扣因子。
                gamma: 0.95,
                // ↓ 初始探索率。
                epsilon: 0.3,
                // ↓ 训练拥堵密度。
                density: 0.05,
                // ↓ 每回合步数上限。
                maxSteps: 170,
                // ↓ 训练中标记。
                training: false,
                // ↓ 模拟中标记。
                simulating: false,
                // ↓ 错误文本。
                error: "",
                // ↓ 训练统计。
                stats: null,
                // ↓ 训练曲线。
                curves: null,
                // ↓ 评估指标。
                evalStats: null,
                // ↓ 策略路径。
                policy: null,
                // ↓ 策略来源。
                source: "",
                // ↓ 当前训练记录 id。
                runId: 0,
                // ↓ 回放播放中。
                playing: false,
                // ↓ 回放速度。
                speed: 1,
                // ↓ 回放位置下标。
                playIndex: 0,
                // ↓ 定时器句柄。
                timer: null,
                // ↓ 奖励图实例。
                rewardChart: null,
                // ↓ 学习曲线图实例。
                trainChart: null,
                // ↓ 预训练摘要。
                pretrainedSummary: {},
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 当前语言。
            locale: function () {
                // ↓ 取平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译函数。
            t: function () {
                // ↓ 绑定平台翻译。
                return window.AIP.t;
            },
            // ↓ 当前地图对象。
            selectedMap: function () {
                // ↓ 在列表中查找。
                var self = this;
                // ↓ find 返回第一个匹配。
                return this.maps.find(function (map) {
                    return map.key === self.selected;
                }) || null;
            },
            // ↓ 拥堵列表：把映射转成棋盘组件需要的数组。
            congestionList: function () {
                // ↓ 结果。
                var out = [];
                // ↓ 遍历键。
                Object.keys(this.congestionMap).forEach(function (key) {
                    // ↓ 解析行列。
                    var parts = key.split(",");
                    // ↓ 追加。
                    out.push({r: Number(parts[0]), c: Number(parts[1]), severity: Number(this.congestionMap[key])});
                }, this);
                // ↓ 返回。
                return out;
            },
            // ↓ Q 路径。
            qPath: function () {
                // ↓ 无策略返回空。
                return (this.policy && this.policy.q && this.policy.q.path) ? this.policy.q.path : [];
            },
            // ↓ A* 路径。
            astarPath: function () {
                // ↓ 无策略返回空。
                return (this.policy && this.policy.astar && this.policy.astar.path) ? this.policy.astar.path : [];
            },
            // ↓ 当前回放格子。
            currentCell: function () {
                // ↓ 路径为空返回 null。
                if (!this.qPath.length) {
                    // ↓ 空。
                    return null;
                }
                // ↓ 取当前下标；越界时取最后一个。
                return this.qPath[Math.min(this.playIndex, this.qPath.length - 1)];
            },
            // ↓ 回放进度百分比。
            progressWidth: function () {
                // ↓ 路径为空显示 0。
                if (!this.qPath.length) {
                    // ↓ 0%。
                    return "0%";
                }
                // ↓ 当前比例。
                return Math.round(((this.playIndex + 1) / this.qPath.length) * 100) + "%";
            },
            // ↓ 指标卡显示的数据：优先实时评估，其次本次路径，最后预训练。
            displayMetrics: function () {
                // ↓ 训练/模拟返回的评估。
                if (this.evalStats && this.evalStats.q) {
                    // ↓ 使用评估。
                    return {
                        success_rate: this.evalStats.q.success_rate,
                        avg_reward: this.evalStats.q.avg_reward,
                        avg_steps: this.evalStats.q.avg_steps,
                        q_states: this.stats ? this.stats.q_states : 0,
                    };
                }
                // ↓ 本次策略路径。
                if (this.policy && this.policy.q) {
                    // ↓ 使用单条路径。
                    return {
                        success_rate: this.policy.q.success ? 1 : 0,
                        avg_reward: this.policy.q.reward,
                        avg_steps: this.policy.q.steps,
                        q_states: this.stats ? this.stats.q_states : 0,
                    };
                }
                // ↓ 预训练摘要。
                var pre = (this.selectedMap && this.selectedMap.pretrained) ? this.selectedMap.pretrained : null;
                // ↓ 有预训练评估。
                if (pre && pre.q) {
                    // ↓ 使用。
                    return {
                        success_rate: pre.q.success_rate,
                        avg_reward: pre.q.avg_reward,
                        avg_steps: pre.q.avg_steps,
                        q_states: (this.selectedMap.pretrained_train || {}).q_states || 0,
                    };
                }
                // ↓ 都没有。
                return {success_rate: null, avg_reward: null, avg_steps: null, q_states: 0};
            },
            // ↓ 评估标签。
            evalLabel: function () {
                // ↓ 训练评估。
                if (this.evalStats) {
                    // ↓ 文本。
                    return this.t('dr.evalLabel');
                }
                // ↓ 单条路径。
                if (this.policy) {
                    // ↓ 文本。
                    return this.t('dr.pathLabel');
                }
                // ↓ 预训练。
                return this.t('dr.pretrained');
            },
            // ↓ 策略来源文案。
            sourceLabel: function () {
                // ↓ 映射表。
                var map = {
                    // ↓ 当前记录。
                    run: 'dr.sourceRun',
                    // ↓ 最新记录。
                    latest: 'dr.sourceLatest',
                    // ↓ 预训练。
                    pretrained: 'dr.sourcePretrained',
                    // ↓ 自动训练。
                    auto: 'dr.sourceAuto',
                    // ↓ 布局变化后自动训练。
                    auto_layout: 'dr.sourceAuto',
                };
                // ↓ 返回翻译；未知时原样显示。
                return map[this.source] ? this.t(map[this.source]) : this.source;
            },
        },
        // ↓ 挂载：加载地图。
        mounted: function () {
            // ↓ 加载。
            this.loadMaps();
        },
        // ↓ 卸载：清理定时器与图表。
        beforeUnmount: function () {
            // ↓ 停止回放。
            this.stopTimer();
            // ↓ 销毁奖励图。
            if (this.rewardChart) {
                // ↓ 释放。
                this.rewardChart.dispose();
                // ↓ 清空引用。
                this.rewardChart = null;
            }
            // ↓ 销毁学习曲线。
            if (this.trainChart) {
                // ↓ 释放。
                this.trainChart.dispose();
                // ↓ 清空引用。
                this.trainChart = null;
            }
        },
        // ↓ 监听语言变化：图表标签需要重绘。
        watch: {
            // ↓ 语言。
            locale: function () {
                // ↓ 重绘。
                this.renderCharts();
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比格式化。
            pct: pct,
            // ↓ 数字格式化：保留 1 位小数。
            fmtNum: function (value) {
                // ↓ 非数字显示占位。
                if (value === null || value === undefined || isNaN(Number(value))) {
                    // ↓ 占位。
                    return "—";
                }
                // ↓ 保留一位小数。
                return Number(value).toFixed(1);
            },
            // ↓ 加载地图、预设与最新记录。
            loadMaps: async function () {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 接口。
                    var data = await window.AIP.api.get("/api/domain/rl/maps");
                    // ↓ 保存地图。
                    this.maps = data.maps || [];
                    // ↓ 保存预设。
                    this.presets = data.presets || [];
                    // ↓ 保存默认参数。
                    this.defaults = data.defaults || {};
                    // ↓ 保存最新记录。
                    this.latestRuns = data.latest_runs || [];
                    // ↓ 保存预训练摘要。
                    this.pretrainedSummary = data.pretrained || {};
                    // ↓ 若尚未选择地图且存在地图，则选中第一张。
                    if (this.maps.length && !this.selected) {
                        // ↓ 切换。
                        this.useMap(this.maps[0].key);
                        // ↓ 已选择则刷新当前地图（预设或拥堵可能变化）。
                    } else if (this.selected) {
                        // ↓ 刷新。
                        this.useMap(this.selected);
                    }
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录错误。
                    this.error = err.message || String(err);
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.loadFailed'), "error");
                }
            },
            // ↓ 切换地图并把布局写入编辑状态。
            useMap: function (key) {
                // ↓ 查找地图。
                var map = this.maps.find(function (item) {
                    return item.key === key;
                });
                // ↓ 未找到直接返回。
                if (!map) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 记录 key。
                this.selected = key;
                // ↓ 行数。
                this.rows = map.rows;
                // ↓ 列数。
                this.cols = map.cols;
                // ↓ 起点。
                this.start = map.start.slice();
                // ↓ 目标。
                this.targets = (map.targets || []).map(function (cell) {
                    return cell.slice();
                });
                // ↓ 障碍。
                this.obstacles = (map.obstacles || []).map(function (cell) {
                    return cell.slice();
                });
                // ↓ 拥堵映射。
                this.congestionMap = {};
                // ↓ 遍历当前用户场景。
                (map.active_congestion || []).forEach(function (item) {
                    // ↓ 记录。
                    this.congestionMap[item.r + "," + item.c] = item.severity;
                }, this);
                // ↓ 清空本次训练结果。
                this.resetResults();
                // ↓ 查该地图最新记录。
                var latest = this.latestRuns.find(function (item) {
                    return item.map_key === key;
                });
                // ↓ 有记录则保存 id，模拟时优先复用。
                this.runId = latest ? latest.id : 0;
                // ↓ 参数默认值：仅当用户未修改过时使用；这里直接按预设默认填充。
                if (this.defaults) {
                    // ↓ 回合数。
                    if (!this.episodes) {
                        // ↓ 使用默认。
                        this.episodes = this.defaults.episodes || 400;
                    }
                }
            },
            // ↓ 清空训练与策略结果。
            resetResults: function () {
                // ↓ 停止回放。
                this.stopTimer();
                // ↓ 播放标记。
                this.playing = false;
                // ↓ 回放下标。
                this.playIndex = 0;
                // ↓ 统计。
                this.stats = null;
                // ↓ 曲线。
                this.curves = null;
                // ↓ 评估。
                this.evalStats = null;
                // ↓ 策略。
                this.policy = null;
                // ↓ 来源。
                this.source = "";
                // ↓ 销毁旧图。
                if (this.rewardChart) {
                    // ↓ 释放。
                    this.rewardChart.dispose();
                    // ↓ 置空。
                    this.rewardChart = null;
                }
                // ↓ 销毁学习曲线。
                if (this.trainChart) {
                    // ↓ 释放。
                    this.trainChart.dispose();
                    // ↓ 置空。
                    this.trainChart = null;
                }
            },
            // ↓ 恢复模板布局。
            resetLayout: function () {
                // ↓ 重新应用地图。
                this.useMap(this.selected);
                // ↓ 提示。
                window.AIP.toast(this.t('dr.layoutReset'), "info");
            },
            // ↓ 判断格子是否被占用（起点或目标）。
            isProtected: function (r, c) {
                // ↓ 起点。
                if (this.start && this.start[0] === r && this.start[1] === c) {
                    // ↓ 受保护。
                    return true;
                }
                // ↓ 目标。
                return this.targets.some(function (cell) {
                    return cell[0] === r && cell[1] === c;
                });
            },
            // ↓ 点击棋盘：根据当前工具修改布局。
            onCell: function (r, c) {
                // ↓ 训练中禁止编辑。
                if (this.training) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 键。
                var key = r + "," + c;
                // ↓ 障碍工具。
                if (this.tool === "obstacle") {
                    // ↓ 起点与目标不能变成障碍。
                    if (this.isProtected(r, c)) {
                        // ↓ 提示。
                        window.AIP.toast(this.t('dr.protectedCell'), "info");
                        // ↓ 结束。
                        return;
                    }
                    // ↓ 已存在则删除。
                    var index = this.obstacles.findIndex(function (cell) {
                        return cell[0] === r && cell[1] === c;
                    });
                    // ↓ 找到则删除。
                    if (index >= 0) {
                        // ↓ 删除。
                        this.obstacles.splice(index, 1);
                        // ↓ 否则新增。
                    } else {
                        // ↓ 新增。
                        this.obstacles.push([r, c]);
                    }
                    // ↓ 拥堵工具：0 → 1 → 2 → 3 → 0 循环。
                } else if (this.tool === "congestion") {
                    // ↓ 当前严重度。
                    var current = Number(this.congestionMap[key] || 0);
                    // ↓ 下一个严重度。
                    var next = (current + 1) % 4;
                    // ↓ 0 表示清除。
                    if (next === 0) {
                        // ↓ 删除。
                        delete this.congestionMap[key];
                        // ↓ 否则写入。
                    } else {
                        // ↓ 写入。
                        this.congestionMap[key] = next;
                    }
                    // ↓ 同步到后端场景。
                    this.saveCongestion("set");
                    // ↓ 拥堵变化不改变布局，保留训练记录；只让旧路径失效。
                    this.invalidatePolicy(false);
                    // ↓ 结束本次点击。
                    return;
                    // ↓ 起点工具。
                } else if (this.tool === "start") {
                    // ↓ 起点不能放在障碍或目标上。
                    if (this.obstacles.some(function (cell) {
                        return cell[0] === r && cell[1] === c;
                    })) {
                        // ↓ 提示。
                        window.AIP.toast(this.t('dr.blockedCell'), "error");
                        // ↓ 结束。
                        return;
                    }
                    // ↓ 设置起点。
                    this.start = [r, c];
                    // ↓ 目标工具：点击新增/删除目标。
                } else if (this.tool === "target") {
                    // ↓ 起点与障碍不能作为目标。
                    if ((this.start[0] === r && this.start[1] === c) || this.obstacles.some(function (cell) {
                        return cell[0] === r && cell[1] === c;
                    })) {
                        // ↓ 提示。
                        window.AIP.toast(this.t('dr.blockedCell'), "error");
                        // ↓ 结束。
                        return;
                    }
                    // ↓ 查找现有目标。
                    var targetIndex = this.targets.findIndex(function (cell) {
                        return cell[0] === r && cell[1] === c;
                    });
                    // ↓ 存在则删除。
                    if (targetIndex >= 0) {
                        // ↓ 至少保留一个目标。
                        if (this.targets.length <= 1) {
                            // ↓ 提示。
                            window.AIP.toast(this.t('dr.needTarget'), "error");
                            // ↓ 结束。
                            return;
                        }
                        // ↓ 删除。
                        this.targets.splice(targetIndex, 1);
                        // ↓ 不存在则追加。
                    } else {
                        // ↓ 最多 4 个目标。
                        if (this.targets.length >= 4) {
                            // ↓ 提示。
                            window.AIP.toast(this.t('dr.maxTargets'), "error");
                            // ↓ 结束。
                            return;
                        }
                        // ↓ 追加。
                        this.targets.push([r, c]);
                    }
                    // ↓ 橡皮擦：删除障碍与拥堵。
                } else if (this.tool === "erase") {
                    // ↓ 删除障碍。
                    this.obstacles = this.obstacles.filter(function (cell) {
                        return !(cell[0] === r && cell[1] === c);
                    });
                    // ↓ 删除拥堵。
                    if (this.congestionMap[key]) {
                        // ↓ 删除。
                        delete this.congestionMap[key];
                        // ↓ 同步。
                        this.saveCongestion("set");
                    }
                }
                // ↓ 布局变化后旧策略失效。
                this.invalidatePolicy(true);
            },
            // ↓ 布局变化：清空策略并停止回放；clearRun=false 时保留当前训练记录（仅拥堵变化）。
            invalidatePolicy: function (clearRun) {
                // ↓ 停止回放。
                this.stopTimer();
                // ↓ 播放标记。
                this.playing = false;
                // ↓ 下标。
                this.playIndex = 0;
                // ↓ 策略。
                this.policy = null;
                // ↓ 评估。
                this.evalStats = null;
                // ↓ 来源。
                this.source = "";
                // ↓ 只有布局真正变化才丢弃训练记录 id。
                if (clearRun !== false) {
                    // ↓ 记录 id 失效。
                    this.runId = 0;
                }
            },
            // ↓ 保存拥堵场景到后端。
            saveCongestion: async function (mode) {
                // ↓ 组装列表。
                var cells = Object.keys(this.congestionMap).map(function (key) {
                    // ↓ 解析。
                    var parts = key.split(",");
                    // ↓ 返回对象。
                    return {r: Number(parts[0]), c: Number(parts[1]), severity: Number(this.congestionMap[key])};
                }, this);
                // ↓ 请求。
                try {
                    // ↓ 发送。
                    await window.AIP.api.post("/api/domain/rl/congestion", {
                        map: this.selected,
                        mode: mode || "set",
                        cells: cells,
                    });
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 随机注入拥堵。
            randomCongestion: async function () {
                // ↓ 候选格：可通行且不是起点/目标。
                var candidates = [];
                // ↓ 遍历地图。
                for (var r = 0; r < this.rows; r += 1) {
                    // ↓ 列。
                    for (var c = 0; c < this.cols; c += 1) {
                        // ↓ 跳过障碍。
                        if (this.obstacles.some(function (cell) {
                            return cell[0] === r && cell[1] === c;
                        })) {
                            // ↓ 继续。
                            continue;
                        }
                        // ↓ 跳过起点与目标。
                        if (this.isProtected(r, c)) {
                            // ↓ 继续。
                            continue;
                        }
                        // ↓ 追加。
                        candidates.push([r, c]);
                    }
                }
                // ↓ 打乱。
                candidates.sort(function () {
                    return Math.random() - 0.5;
                });
                // ↓ 清空旧场景。
                this.congestionMap = {};
                // ↓ 最多 6 个拥堵格。
                candidates.slice(0, 6).forEach(function (cell) {
                    // ↓ 严重度 1..3。
                    this.congestionMap[cell[0] + "," + cell[1]] = 1 + Math.floor(Math.random() * 3);
                }, this);
                // ↓ 保存。
                await this.saveCongestion("set");
                // ↓ 提示。
                window.AIP.toast(this.t('dr.congestionInjected'), "success");
                // ↓ 布局变化。
                this.invalidatePolicy(false);
            },
            // ↓ 清空拥堵。
            clearCongestion: async function () {
                // ↓ 请求。
                try {
                    // ↓ 删除。
                    await window.AIP.api.del("/api/domain/rl/congestion?map=" + encodeURIComponent(this.selected));
                    // ↓ 本地清空。
                    this.congestionMap = {};
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.congestionCleared'), "success");
                    // ↓ 策略失效。
                    this.invalidatePolicy(false);
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
            // ↓ 应用预设参数。
            applyPreset: function (preset) {
                // ↓ 回合数。
                this.episodes = preset.episodes;
                // ↓ 学习率。
                this.alpha = preset.alpha;
                // ↓ 折扣因子。
                this.gamma = preset.gamma;
                // ↓ 探索率。
                this.epsilon = preset.epsilon;
                // ↓ 密度。
                this.density = preset.density;
                // ↓ 步数上限。
                this.maxSteps = preset.max_steps;
                // ↓ 提示。
                window.AIP.toast(this.t('dr.presetApplied'), "info");
            },
            // ↓ 训练。
            train: async function () {
                // ↓ 防重复。
                if (this.training || !this.selected) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 参数校验：回合数范围。
                if (!this.episodes || this.episodes < 20) {
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.badEpisodes'), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 清空错误。
                this.error = "";
                // ↓ 开始。
                this.training = true;
                // ↓ 停止回放。
                this.stopTimer();
                // ↓ 播放标记。
                this.playing = false;
                // ↓ 请求。
                try {
                    // ↓ 发送参数。
                    var data = await window.AIP.api.post("/api/domain/rl/train", {
                        map: this.selected,
                        layout: {start: this.start, targets: this.targets, obstacles: this.obstacles},
                        episodes: this.episodes,
                        alpha: this.alpha,
                        gamma: this.gamma,
                        epsilon: this.epsilon,
                        density: this.density,
                        max_steps: this.maxSteps,
                        eval_episodes: 30,
                        congestion: this.congestionList,
                    });
                    // ↓ 保存记录 id。
                    this.runId = data.run_id;
                    // ↓ 保存统计。
                    this.stats = data.stats;
                    // ↓ 保存曲线。
                    this.curves = data.curves;
                    // ↓ 保存评估。
                    this.evalStats = data.eval;
                    // ↓ 保存策略。
                    this.policy = data.policy;
                    // ↓ 来源。
                    this.source = "run";
                    // ↓ 更新本地图的最新记录，切换地图后仍能复用这次训练。
                    this.latestRuns = this.latestRuns.filter(function (item) {
                        return item.map_key !== this.selected;
                    }, this).concat([{
                        id: data.run_id,
                        map_key: this.selected,
                        success_rate: data.eval.q.success_rate,
                        avg_reward: data.eval.q.avg_reward,
                        avg_steps: data.eval.q.avg_steps,
                        episodes: data.stats.episodes,
                        created_at: new Date().toISOString(),
                        source: "live",
                    }]);
                    // ↓ 同步拥堵。
                    this.applyCongestion(data.congestion);
                    // ↓ 回放下标归零。
                    this.playIndex = 0;
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderCharts);
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.trained'), "success");
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message || String(err);
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                    // ↓ 结束。
                } finally {
                    // ↓ 关闭加载态。
                    this.training = false;
                }
            },
            // ↓ 把后端返回的拥堵列表写入本地映射。
            applyCongestion: function (list) {
                // ↓ 清空。
                this.congestionMap = {};
                // ↓ 遍历。
                (list || []).forEach(function (item) {
                    // ↓ 写入。
                    this.congestionMap[item.r + "," + item.c] = item.severity;
                }, this);
            },
            // ↓ 模拟：Q 策略 vs A*。
            simulate: async function () {
                // ↓ 防重复。
                if (this.simulating || this.training || !this.selected) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 开始。
                this.simulating = true;
                // ↓ 请求。
                try {
                    // ↓ 发送。
                    var data = await window.AIP.api.post("/api/domain/rl/simulate", {
                        map: this.selected,
                        layout: {start: this.start, targets: this.targets, obstacles: this.obstacles},
                        run_id: this.runId || 0,
                        congestion: this.congestionList,
                        max_steps: this.maxSteps,
                    });
                    // ↓ 策略。
                    this.policy = data.policy;
                    // ↓ 小规模评估结果：成功率等指标以评估为准，路径图只展示一次具体回放。
                    this.evalStats = data.eval || null;
                    // ↓ 来源。
                    this.source = data.source || "pretrained";
                    // ↓ 拥堵同步。
                    this.applyCongestion(data.congestion);
                    // ↓ 回放归零。
                    this.playIndex = 0;
                    // ↓ 停止计时。
                    this.stopTimer();
                    // ↓ 播放标记。
                    this.playing = false;
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.simulated'), "success");
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                    // ↓ 结束。
                } finally {
                    // ↓ 关闭加载态。
                    this.simulating = false;
                }
            },
            // ↓ 渲染两张训练曲线。
            renderCharts: function () {
                // ↓ 无曲线直接返回。
                if (!this.curves || !this.curves.rewards) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 确认容器已渲染。
                this.$nextTick(function () {
                    // ↓ 主题色。
                    var accent = window.AIP.accent();
                    // ↓ 回合数。
                    var total = this.curves.rewards.length;
                    // ↓ x 轴数据。
                    var xs = [];
                    // ↓ 生成 1..N。
                    for (var i = 0; i < total; i += 1) {
                        // ↓ 推入。
                        xs.push(i + 1);
                    }
                    // ↓ 奖励平滑线。
                    var rewardAvg = movingAverage(this.curves.rewards, 20);
                    // ↓ 奖励图配置。
                    var rewardOption = {
                        // ↓ 透明背景，跟随页面主题。
                        backgroundColor: "transparent",
                        // ↓ 网格边距。
                        grid: {left: 46, right: 16, top: 16, bottom: 30},
                        // ↓ 提示框。
                        tooltip: {trigger: "axis"},
                        // ↓ x 轴。
                        xAxis: {
                            type: "category",
                            data: xs,
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            axisLine: {lineStyle: {color: "#cbd5e1"}}
                        },
                        // ↓ y 轴。
                        yAxis: {
                            type: "value",
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            splitLine: {lineStyle: {color: "rgba(148,163,184,.18)"}}
                        },
                        // ↓ 系列：原始奖励 + 滑动平均。
                        series: [
                            {
                                name: this.t('dr.reward'),
                                type: "line",
                                data: this.curves.rewards,
                                showSymbol: false,
                                lineStyle: {width: 1, color: rgba(accent, 0.35)},
                                itemStyle: {color: accent}
                            },
                            {
                                name: this.t('dr.smoothed'),
                                type: "line",
                                data: rewardAvg,
                                showSymbol: false,
                                smooth: true,
                                lineStyle: {width: 2, color: accent},
                                areaStyle: {color: rgba(accent, 0.12)},
                                itemStyle: {color: accent}
                            },
                        ],
                    };
                    // ↓ 学习曲线配置。
                    var trainOption = {
                        // ↓ 透明背景。
                        backgroundColor: "transparent",
                        // ↓ 网格边距。
                        grid: {left: 46, right: 46, top: 16, bottom: 30},
                        // ↓ 提示框。
                        tooltip: {trigger: "axis"},
                        // ↓ 图例。
                        legend: {top: 0, textStyle: {fontSize: 10, color: "#94a3b8"}},
                        // ↓ x 轴。
                        xAxis: {
                            type: "category",
                            data: xs,
                            axisLabel: {fontSize: 10, color: "#94a3b8"},
                            axisLine: {lineStyle: {color: "#cbd5e1"}}
                        },
                        // ↓ 双 y 轴：成功率 % 与探索率。
                        yAxis: [
                            {
                                type: "value",
                                min: 0,
                                max: 100,
                                axisLabel: {fontSize: 10, color: "#94a3b8", formatter: "{value}%"},
                                splitLine: {lineStyle: {color: "rgba(148,163,184,.18)"}}
                            },
                            {
                                type: "value",
                                min: 0,
                                max: 1,
                                axisLabel: {fontSize: 10, color: "#94a3b8"},
                                splitLine: {show: false}
                            },
                        ],
                        // ↓ 系列。
                        series: [
                            {
                                name: this.t('dr.successRate'),
                                type: "line",
                                yAxisIndex: 0,
                                data: this.curves.success_curve,
                                showSymbol: false,
                                smooth: true,
                                lineStyle: {width: 2, color: accent},
                                itemStyle: {color: accent}
                            },
                            {
                                name: this.t('dr.epsilon'),
                                type: "line",
                                yAxisIndex: 1,
                                data: this.curves.epsilon,
                                showSymbol: false,
                                lineStyle: {width: 2, color: "#f59e0b", type: "dashed"},
                                itemStyle: {color: "#f59e0b"}
                            },
                        ],
                    };
                    // ↓ 销毁旧奖励图。
                    if (this.rewardChart) {
                        // ↓ 释放。
                        this.rewardChart.dispose();
                    }
                    // ↓ 初始化奖励图。
                    this.rewardChart = window.AIP.chart(this.$refs.rewardChart, rewardOption);
                    // ↓ 销毁旧学习曲线。
                    if (this.trainChart) {
                        // ↓ 释放。
                        this.trainChart.dispose();
                    }
                    // ↓ 初始化学习曲线。
                    this.trainChart = window.AIP.chart(this.$refs.trainChart, trainOption);
                });
            },
            // ↓ 播放/暂停切换。
            togglePlay: function () {
                // ↓ 无路径直接返回。
                if (!this.qPath.length) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 正在播放则暂停。
                if (this.playing) {
                    // ↓ 暂停。
                    this.pause();
                    // ↓ 否则开始。
                } else {
                    // ↓ 开始。
                    this.play();
                }
            },
            // ↓ 开始播放。
            play: function () {
                // ↓ 已到末尾则从头开始。
                if (this.playIndex >= this.qPath.length - 1) {
                    // ↓ 归零。
                    this.playIndex = 0;
                }
                // ↓ 标记。
                this.playing = true;
                // ↓ 启动计时器。
                this.schedule();
            },
            // ↓ 暂停。
            pause: function () {
                // ↓ 标记。
                this.playing = false;
                // ↓ 清理计时器。
                this.stopTimer();
            },
            // ↓ 根据速度安排定时器。
            schedule: function () {
                // ↓ 先清理。
                this.stopTimer();
                // ↓ 速度至少 0.5。
                var speed = Math.max(0.5, Number(this.speed) || 1);
                // ↓ 间隔：基础 700ms。
                var interval = Math.max(120, Math.round(700 / speed));
                // ↓ 定时器。
                this.timer = setInterval(function () {
                    // ↓ 已暂停则停止。
                    if (!this.playing) {
                        // ↓ 清理。
                        this.stopTimer();
                        // ↓ 结束。
                        return;
                    }
                    // ↓ 已到末尾。
                    if (this.playIndex >= this.qPath.length - 1) {
                        // ↓ 停止。
                        this.playing = false;
                        // ↓ 清理。
                        this.stopTimer();
                        // ↓ 结束。
                        return;
                    }
                    // ↓ 前进一格。
                    this.playIndex += 1;
                }.bind(this), interval);
            },
            // ↓ 设置速度：播放中则重新安排定时器。
            setSpeed: function (value) {
                // ↓ 保存。
                this.speed = Number(value) || 1;
                // ↓ 播放中则重排。
                if (this.playing) {
                    // ↓ 重排。
                    this.schedule();
                }
            },
            // ↓ 清理定时器。
            stopTimer: function () {
                // ↓ 有句柄则清除。
                if (this.timer) {
                    // ↓ 清除。
                    clearInterval(this.timer);
                    // ↓ 置空。
                    this.timer = null;
                }
            },
            // ↓ 导出 Q 表 JSON。
            exportQtable: async function () {
                // ↓ 未选地图。
                if (!this.selected) {
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.needMap'), "error");
                    // ↓ 结束。
                    return;
                }
                // ↓ 请求下载。
                try {
                    // ↓ 构造地址：指定 run_id 时导出该次训练，否则导出预训练。
                    var url = "/api/domain/rl/qtable?map=" + encodeURIComponent(this.selected) + "&run_id=" + (this.runId || 0) + "&full=1";
                    // ↓ 下载。
                    await window.AIP.api.download(url, "dispatchrl_" + this.selected + "_qtable.json");
                    // ↓ 提示。
                    window.AIP.toast(this.t('dr.exported'), "success");
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       四、对比视图
       ------------------------------------------------------------------ */

    // ↓ 对比组件：学习策略与 A* 的成功率、步数、奖励对比。
    var CompareView = {
        // ↓ 组件名。
        name: "DispatchCompare",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dr.compareTitle') }}</h1>
            <p class="page-sub">{{ t('dr.compareSub') }}</p>
          </div>
          <div class="page-actions">
            <!-- ↓ 地图选择：切换后立即重新对比 -->
            <select class="select" v-model="selected" @change="runComparison" style="width:auto;min-width:140px;" :disabled="loading">
              <option v-for="map in maps" :key="map.key" :value="map.key">{{ map.name[locale] || map.name.en }}</option>
            </select>
            <button class="btn btn-ghost" @click="loadAll">
              <Icon name="refresh" :size="15" /> {{ t('common.refresh') }}
            </button>
            <button class="btn btn-primary" @click="runComparison" :disabled="loading || !selected">
              <span v-if="loading" class="btn-spinner"></span>
              <Icon v-else name="play" :size="15" />
              <span>{{ t('dr.runComparison') }}</span>
            </button>
          </div>
        </div>

        <!-- ↓ 错误提示 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body"><div class="error-text">{{ error }}</div></div>
        </div>

        <!-- ↓ 指标卡 -->
        <div class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.rlSuccess') }}</div>
            <div class="stat-value">{{ pct(qSuccess) }}</div>
            <div class="stat-foot">{{ t('dr.rlPolicy') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.astarSuccess') }}</div>
            <div class="stat-value">{{ pct(aSuccess) }}</div>
            <div class="stat-foot">{{ t('dr.astarBaseline') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.stepsGap') }}</div>
            <div class="stat-value" style="font-size:22px;">{{ signed(stepsGap) }}</div>
            <div class="stat-foot">{{ t('dr.positiveMeansLonger') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.rewardGap') }}</div>
            <div class="stat-value" style="font-size:22px;">{{ signed(rewardGap) }}</div>
            <div class="stat-foot">{{ t('dr.positiveMeansBetter') }}</div>
          </div>
        </div>

        <div class="grid grid-2 mt-16">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('dr.successVsSteps') }}</div></div>
            <div class="card-body">
              <div v-if="!policy" class="empty" style="padding:24px;">
                <div class="empty-title">{{ t('dr.noComparison') }}</div>
                <div class="empty-text">{{ t('dr.noComparisonText') }}</div>
              </div>
              <div v-else ref="successChart" class="chart sm"></div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('dr.rewardCompare') }}</div></div>
            <div class="card-body">
              <div v-if="!policy" class="empty" style="padding:24px;">
                <div class="empty-title">{{ t('dr.noComparison') }}</div>
                <div class="empty-text">{{ t('dr.noComparisonText') }}</div>
              </div>
              <div v-else ref="rewardChart" class="chart sm"></div>
            </div>
          </section>
        </div>

        <section class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('dr.perMap') }}</div>
            <span class="badge" v-if="source">{{ sourceText }}</span>
          </div>
          <div class="card-body flush">
            <div v-if="loadingEmpty" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="!rows.length" class="empty">
              <div class="empty-title">{{ t('dr.noRuns') }}</div>
              <div class="empty-text">{{ t('dr.noRunsText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('dr.map') }}</th>
                    <th>{{ t('dr.rlSuccess') }}</th>
                    <th>{{ t('dr.rlSteps') }}</th>
                    <th>{{ t('dr.rlReward') }}</th>
                    <th>{{ t('dr.astarSteps') }}</th>
                    <th>{{ t('dr.astarReward') }}</th>
                    <th class="right">{{ t('dr.lengthGap') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in rows" :key="row.map_key">
                    <td><span class="badge badge-accent">{{ mapName(row.map_name) }}</span></td>
                    <td class="mono">{{ pct(row.eval.q.success_rate) }}</td>
                    <td class="mono">{{ fmt(row.eval.q.avg_steps) }}</td>
                    <td class="mono">{{ fmt(row.eval.q.avg_reward) }}</td>
                    <td class="mono">{{ fmt(row.eval.astar.avg_steps) }}</td>
                    <td class="mono">{{ fmt(row.eval.astar.avg_reward) }}</td>
                    <td class="mono right">{{ signed(row.gap) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('dr.latestRuns') }}</div></div>
          <div class="card-body flush">
            <div v-if="!runs.length" class="empty" style="padding:24px;">
              <div class="empty-text">{{ t('dr.noRunsText') }}</div>
            </div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>{{ t('dr.map') }}</th>
                    <th>{{ t('dr.episodes') }}</th>
                    <th>{{ t('dr.rlSuccess') }}</th>
                    <th>{{ t('dr.avgReward') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="run in runs" :key="run.id">
                    <td class="mono">{{ run.id }}</td>
                    <td>{{ mapName(run.map_name) }}</td>
                    <td class="mono">{{ run.episodes }}</td>
                    <td class="mono">{{ pct(run.success_rate) }}</td>
                    <td class="mono">{{ fmt(run.avg_reward) }}</td>
                    <td class="faint small">{{ AIP.fmtDate(run.created_at) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            // ↓ 状态。
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 预训练模型指标。
                model: null,
                // ↓ 个人统计。
                stats: null,
                // ↓ 历史记录。
                runs: [],
                // ↓ 每张地图的对比行。
                rows: [],
                // ↓ 地图列表。
                maps: [],
                // ↓ 当前地图 key。
                selected: "",
                // ↓ 当前策略对比结果。
                policy: null,
                // ↓ 小规模评估结果。
                evalStats: null,
                // ↓ 当前来源。
                source: "",
                // ↓ 加载态。
                loading: false,
                // ↓ 错误。
                error: "",
                // ↓ 成功率图实例。
                successChart: null,
                // ↓ 奖励图实例。
                rewardChart: null,
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                // ↓ 平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                // ↓ 绑定。
                return window.AIP.t;
            },
            // ↓ Q 成功率。
            qSuccess: function () {
                // ↓ 优先使用模拟接口返回的小规模评估，其次单条路径，最后预训练摘要。
                if (this.evalStats && this.evalStats.q) {
                    // ↓ 评估成功率。
                    return this.evalStats.q.success_rate;
                }
                // ↓ 有策略用策略。
                if (this.policy) {
                    // ↓ 单条路径成功为 1/0。
                    return this.policy.q.success ? 1 : 0;
                }
                // ↓ 模型平均值。
                return (this.model && this.model.summary) ? this.model.summary.avg_q_success : null;
            },
            // ↓ A* 成功率。
            aSuccess: function () {
                // ↓ 优先评估。
                if (this.evalStats && this.evalStats.astar) {
                    // ↓ 评估成功率。
                    return this.evalStats.astar.success_rate;
                }
                // ↓ 有策略用策略。
                if (this.policy) {
                    // ↓ 1/0。
                    return this.policy.astar.success ? 1 : 0;
                }
                // ↓ 模型平均值。
                return (this.model && this.model.summary) ? this.model.summary.avg_astar_success : null;
            },
            // ↓ 步数差（Q - A*）。
            stepsGap: function () {
                // ↓ 优先评估差值。
                if (this.evalStats && this.evalStats.gap) {
                    // ↓ 差值。
                    return this.evalStats.gap.steps;
                }
                // ↓ 有策略。
                if (this.policy) {
                    // ↓ 差值。
                    return this.policy.totals.length_gap;
                }
                // ↓ 模型平均差。
                if (this.model && this.model.summary) {
                    // ↓ 差值。
                    return Number(this.model.summary.avg_q_steps) - Number(this.model.summary.avg_astar_steps);
                }
                // ↓ 无数据。
                return null;
            },
            // ↓ 奖励差（Q - A*）。
            rewardGap: function () {
                // ↓ 优先评估差值。
                if (this.evalStats && this.evalStats.gap) {
                    // ↓ 差值。
                    return this.evalStats.gap.reward;
                }
                // ↓ 有策略。
                if (this.policy) {
                    // ↓ 差值。
                    return this.policy.totals.reward_gap;
                }
                // ↓ 模型平均差。
                if (this.model && this.model.summary) {
                    // ↓ 差值。
                    return Number(this.model.summary.avg_q_reward) - Number(this.model.summary.avg_astar_reward);
                }
                // ↓ 无数据。
                return null;
            },
            // ↓ 来源徽标的可读文案。
            sourceText: function () {
                // ↓ 来源映射。
                var map = {
                    // ↓ 当前记录。
                    run: 'dr.sourceRun',
                    // ↓ 最新记录。
                    latest: 'dr.sourceLatest',
                    // ↓ 预训练。
                    pretrained: 'dr.sourcePretrained',
                    // ↓ 现场训练。
                    auto: 'dr.sourceAuto',
                    // ↓ 布局变化后自动训练。
                    auto_layout: 'dr.sourceAuto',
                };
                // ↓ 未知来源原样显示。
                return map[this.source] ? this.t(map[this.source]) : this.source;
            },
            // ↓ 加载中且还没有对比行：用于表格空状态；避免在模板属性里写 &&（当前 Vue 编译器会误判实体）。
            loadingEmpty: function () {
                // ↓ 两个条件同时成立。
                return this.loading && this.rows.length === 0;
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载全部数据。
            this.loadAll();
        },
        // ↓ 卸载。
        beforeUnmount: function () {
            // ↓ 释放图表。
            if (this.successChart) {
                // ↓ 释放。
                this.successChart.dispose();
            }
            // ↓ 释放奖励图。
            if (this.rewardChart) {
                // ↓ 释放。
                this.rewardChart.dispose();
            }
        },
        // ↓ 语言切换时重绘图表。
        watch: {
            // ↓ 语言。
            locale: function () {
                // ↓ 重绘。
                this.renderCharts();
            },
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            pct: pct,
            // ↓ 数字格式化。
            fmt: function (value) {
                // ↓ 非数字占位。
                if (value === null || value === undefined || isNaN(Number(value))) {
                    // ↓ 占位。
                    return "—";
                }
                // ↓ 保留一位。
                return Number(value).toFixed(1);
            },
            // ↓ 带符号数字。
            signed: function (value) {
                // ↓ 非数字占位。
                if (value === null || value === undefined || isNaN(Number(value))) {
                    // ↓ 占位。
                    return "—";
                }
                // ↓ 正数加 +。
                return (Number(value) > 0 ? "+" : "") + Number(value).toFixed(1);
            },
            // ↓ 地图名按语言显示。
            mapName: function (name) {
                // ↓ 兜底对象。
                var value = name || {};
                // ↓ 返回。
                return value[this.locale] || value.en || value.zh || "—";
            },
            // ↓ 加载模型、统计、地图与历史。
            loadAll: async function () {
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行请求四类数据。
                    var results = await Promise.all([
                        window.AIP.api.get("/api/domain/rl/model"),
                        window.AIP.api.get("/api/domain/rl/stats"),
                        window.AIP.api.get("/api/domain/rl/maps"),
                        window.AIP.api.get("/api/domain/rl/history"),
                    ]);
                    // ↓ 模型。
                    this.model = results[0];
                    // ↓ 统计。
                    this.stats = results[1];
                    // ↓ 地图。
                    this.maps = results[2].maps || [];
                    // ↓ 历史。
                    this.runs = (results[3].items || []).slice(0, 8);
                    // ↓ 目标地图：保留已选择的，否则第一张。
                    if (!this.selected && this.maps.length) {
                        // ↓ 第一张。
                        this.selected = this.maps[0].key;
                    }
                    // ↓ 生成每张地图的对比行。
                    this.buildRows();
                    // ↓ 自动跑一次对比。
                    await this.runComparison();
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message || String(err);
                }
            },
            // ↓ 用预训练指标生成地图对比表。
            buildRows: function () {
                // ↓ 结果。
                var rows = [];
                // ↓ 遍历模型中的地图。
                var maps = (this.model && this.model.maps) ? this.model.maps : {};
                // ↓ 逐张。
                Object.keys(maps).forEach(function (key) {
                    // ↓ 指标。
                    var item = maps[key];
                    // ↓ 必须有评估。
                    if (item && item.eval && item.eval.q && item.eval.astar) {
                        // ↓ 追加。
                        rows.push({
                            map_key: key,
                            map_name: item.name || {en: key, zh: key},
                            eval: item.eval,
                            gap: Number(item.eval.q.avg_steps) - Number(item.eval.astar.avg_steps),
                        });
                    }
                });
                // ↓ 保存。
                this.rows = rows;
            },
            // ↓ 对当前地图跑一次实时对比。
            runComparison: async function () {
                // ↓ 无地图返回。
                if (!this.selected) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 找该地图最新记录。
                    var latest = this.runs.find(function (run) {
                        return run.map_key === this.selected;
                    }, this);
                    // ↓ 发送模拟请求。
                    var data = await window.AIP.api.post("/api/domain/rl/simulate", {
                        map: this.selected,
                        run_id: latest ? latest.id : 0,
                        max_steps: 170,
                    });
                    // ↓ 当前策略对比结果。
                    this.policy = data.policy;
                    // ↓ 小规模评估：用于成功率、步数与奖励的稳定对比。
                    this.evalStats = data.eval || null;
                    // ↓ 来源。
                    this.source = data.source || "pretrained";
                    // ↓ 渲染图表。
                    this.$nextTick(this.renderCharts);
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message || String(err);
                    // ↓ 结束。
                } finally {
                    // ↓ 关闭加载。
                    this.loading = false;
                }
            },
            // ↓ 渲染对比图。
            renderCharts: function () {
                // ↓ 无策略返回。
                if (!this.policy) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 主题色。
                var accent = window.AIP.accent();
                // ↓ 等待 DOM。
                this.$nextTick(function () {
                    // ↓ 成功率 + 步数图。
                    if (this.$refs.successChart) {
                        // ↓ 销毁旧图。
                        if (this.successChart) {
                            // ↓ 释放。
                            this.successChart.dispose();
                        }
                        // ↓ 配置：两个系列，成功率用左轴、步数用右轴。
                        this.successChart = window.AIP.chart(this.$refs.successChart, {
                            // ↓ 透明背景。
                            backgroundColor: "transparent",
                            // ↓ 网格。
                            grid: {left: 46, right: 46, top: 24, bottom: 30},
                            // ↓ 提示。
                            tooltip: {trigger: "axis"},
                            // ↓ 图例。
                            legend: {top: 0, textStyle: {fontSize: 10, color: "#94a3b8"}},
                            // ↓ x 轴。
                            xAxis: {
                                type: "category",
                                data: [this.t('dr.rlPolicy'), this.t('dr.astarBaseline')],
                                axisLabel: {fontSize: 11, color: "#94a3b8"}
                            },
                            // ↓ 双 y 轴。
                            yAxis: [
                                {
                                    type: "value",
                                    min: 0,
                                    max: 100,
                                    axisLabel: {fontSize: 10, color: "#94a3b8", formatter: "{value}%"}
                                },
                                {
                                    type: "value",
                                    min: 0,
                                    axisLabel: {fontSize: 10, color: "#94a3b8"},
                                    splitLine: {show: false}
                                },
                            ],
                            // ↓ 系列。
                            series: [
                                {
                                    name: this.t('dr.successRate'),
                                    type: "bar",
                                    barWidth: 26,
                                    data: [Number(this.qSuccess || 0) * 100, Number(this.aSuccess || 0) * 100],
                                    itemStyle: {color: accent, borderRadius: [4, 4, 0, 0]}
                                },
                                {
                                    name: this.t('dr.avgSteps'),
                                    type: "line",
                                    yAxisIndex: 1,
                                    data: [
                                        this.evalStats ? this.evalStats.q.avg_steps : this.policy.q.steps,
                                        this.evalStats ? this.evalStats.astar.avg_steps : this.policy.astar.steps
                                    ],
                                    symbolSize: 8,
                                    lineStyle: {color: "#f59e0b", width: 2},
                                    itemStyle: {color: "#f59e0b"}
                                },
                            ],
                        });
                    }
                    // ↓ 奖励图。
                    if (this.$refs.rewardChart) {
                        // ↓ 销毁旧图。
                        if (this.rewardChart) {
                            // ↓ 释放。
                            this.rewardChart.dispose();
                        }
                        // ↓ 配置。
                        this.rewardChart = window.AIP.chart(this.$refs.rewardChart, {
                            // ↓ 透明背景。
                            backgroundColor: "transparent",
                            // ↓ 网格。
                            grid: {left: 46, right: 16, top: 24, bottom: 30},
                            // ↓ 提示。
                            tooltip: {trigger: "axis"},
                            // ↓ x 轴。
                            xAxis: {
                                type: "category",
                                data: [this.t('dr.rlPolicy'), this.t('dr.astarBaseline')],
                                axisLabel: {fontSize: 11, color: "#94a3b8"}
                            },
                            // ↓ y 轴。
                            yAxis: {type: "value", axisLabel: {fontSize: 10, color: "#94a3b8"}},
                            // ↓ 系列。
                            series: [
                                {
                                    name: this.t('dr.avgReward'), type: "bar", barWidth: 30, data: [
                                        this.evalStats ? this.evalStats.q.avg_reward : this.policy.q.reward,
                                        this.evalStats ? this.evalStats.astar.avg_reward : this.policy.astar.reward
                                    ], itemStyle: {color: accent, borderRadius: [4, 4, 0, 0]}
                                },
                            ],
                        });
                    }
                });
            },
        },
    };

    /* ------------------------------------------------------------------
       五、地图库 / 多目标派送视图
       ------------------------------------------------------------------ */

    // ↓ 运营视图：地图库 + 派送顺序实验。
    var OpsView = {
        // ↓ 组件名。
        name: "DispatchOps",
        // ↓ 注册棋盘。
        components: {GridBoard: GridBoard},
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dr.opsTitle') }}</h1>
            <p class="page-sub">{{ t('dr.opsSub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('dr.multiOrder') }}</span>
          </div>
        </div>

        <!-- ↓ 地图库 -->
        <div class="grid grid-3">
          <div v-for="map in maps" :key="map.key" class="card ops-map-card" :class="{ active: selected === map.key }" @click="useMap(map.key)">
            <div class="card-body">
              <div class="between">
                <div class="strong">{{ map.name[locale] || map.name.en }}</div>
                <span class="badge" v-if="selected === map.key">{{ t('dr.selected') }}</span>
              </div>
              <p class="small muted" style="margin:8px 0;">{{ map.description[locale] || map.description.en }}</p>
              <div class="row" style="gap:6px;flex-wrap:wrap;">
                <span class="badge">{{ map.targets.length }} {{ t('dr.targets') }}</span>
                <span class="badge">{{ map.obstacles.length }} {{ t('dr.obstacles') }}</span>
                <span class="badge">{{ map.rows }}×{{ map.cols }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- ↓ 错误提示 -->
        <div v-if="error" class="card mt-16" style="border-color:var(--danger);">
          <div class="card-body"><div class="error-text">{{ error }}</div></div>
        </div>

        <div class="split mt-16">
          <!-- ↓ 左栏：派送顺序 -->
          <div class="stack">
            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.deliveryOrder') }}</div>
                <span class="badge" v-if="selectedMap">{{ selectedMap.name[locale] || selectedMap.name.en }}</span>
              </div>
              <div class="card-body">
                <div class="hint" style="margin-bottom:10px;">{{ t('dr.orderHint') }}</div>
                <!-- ↓ 目标顺序：按访问顺序列出 -->
                <div class="row" style="gap:8px;flex-wrap:wrap;">
                  <span v-for="(target, index) in order" :key="index" class="order-chip">
                    <span class="badge badge-accent">{{ index + 1 }}</span>
                    <span>r{{ target[0] }} c{{ target[1] }}</span>
                  </span>
                </div>
                <div class="dispatch-toolbar mt-16">
                  <button class="btn btn-sm btn-ghost" @click="reverseOrder">
                    <Icon name="refresh" :size="14" /> {{ t('dr.reverse') }}
                  </button>
                  <button class="btn btn-sm btn-ghost" @click="rotateOrder">
                    <Icon name="refresh" :size="14" /> {{ t('dr.rotate') }}
                  </button>
                  <button class="btn btn-sm btn-ghost" @click="resetOrder">
                    <Icon name="refresh" :size="14" /> {{ t('dr.reset') }}
                  </button>
                </div>
                <div class="row between mt-16">
                  <span class="hint">{{ t('dr.dispatchHint') }}</span>
                  <button class="btn btn-primary" @click="runDispatch" :disabled="loading">
                    <span v-if="loading" class="btn-spinner"></span>
                    <Icon v-else name="send" :size="15" />
                    <span>{{ t('dr.dispatch') }}</span>
                  </button>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.mapPreview') }}</div>
                <span class="badge" v-if="result">{{ t('dr.resultPaths') }}</span>
              </div>
              <div class="card-body">
                <GridBoard
                  :rows="rows" :cols="cols" :start="start" :targets="order" :obstacles="obstacles"
                  :congestion="congestion" :q-path="qPath" :astar-path="astarPath" :interactive="false" />
                <div class="dispatch-legend mt-12">
                  <span class="small muted"><span class="legend-swatch" style="background:var(--accent);opacity:.45;"></span>{{ t('dr.legendQ') }}</span>
                  <span class="small muted"><span class="legend-swatch" style="background:#94a3b8;"></span>{{ t('dr.legendA') }}</span>
                </div>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：对比结果 -->
          <div class="stack">
            <div class="grid grid-2">
              <div class="card stat-card">
                <div class="stat-label">{{ t('dr.rlTotal') }}</div>
                <div class="stat-value" style="font-size:22px;">{{ result ? result.totals.q_steps : '—' }}</div>
                <div class="stat-foot">{{ t('dr.stepsUnit') }} · {{ result ? fmt(result.totals.q_reward) : '—' }} {{ t('dr.rewardUnit') }}</div>
              </div>
              <div class="card stat-card">
                <div class="stat-label">{{ t('dr.astarTotal') }}</div>
                <div class="stat-value" style="font-size:22px;">{{ result ? result.totals.astar_steps : '—' }}</div>
                <div class="stat-foot">{{ t('dr.stepsUnit') }} · {{ result ? fmt(result.totals.astar_reward) : '—' }} {{ t('dr.rewardUnit') }}</div>
              </div>
            </div>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.legComparison') }}</div>
                <span class="badge" v-if="result">{{ result.legs.length }} {{ t('dr.legs') }}</span>
              </div>
              <div class="card-body flush">
                <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
                <div v-else-if="!result" class="empty" style="padding:24px;">
                  <div class="empty-title">{{ t('dr.noDispatch') }}</div>
                  <div class="empty-text">{{ t('dr.noDispatchText') }}</div>
                </div>
                <div v-else class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('dr.leg') }}</th>
                        <th>{{ t('dr.target') }}</th>
                        <th>{{ t('dr.rlSteps') }}</th>
                        <th>{{ t('dr.rlReward') }}</th>
                        <th>{{ t('dr.astarSteps') }}</th>
                        <th>{{ t('dr.astarReward') }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="leg in result.legs" :key="leg.leg">
                        <td><span class="badge">{{ leg.leg }}</span></td>
                        <td class="mono">r{{ leg.to[0] }} c{{ leg.to[1] }}</td>
                        <td class="mono">{{ leg.q_steps }}</td>
                        <td class="mono">{{ fmt(leg.q_reward) }}</td>
                        <td class="mono">{{ leg.astar_steps }}</td>
                        <td class="mono">{{ fmt(leg.astar_reward) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dr.dispatchSummary') }}</div></div>
              <div class="card-body">
                <div v-if="!result" class="muted small">{{ t('dr.noDispatchText') }}</div>
                <template v-else>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.lengthGap') }}</span>
                    <span class="mono small">{{ result.totals.length_gap > 0 ? '+' : '' }}{{ result.totals.length_gap }} {{ t('dr.stepsUnit') }}</span>
                  </div>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.rewardGap') }}</span>
                    <span class="mono small">{{ result.totals.reward_gap > 0 ? '+' : '' }}{{ fmt(result.totals.reward_gap) }}</span>
                  </div>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.congestion') }}</span>
                    <span class="mono small">{{ result.congestion.length }}</span>
                  </div>
                  <div class="metric-row">
                    <span class="muted small">{{ t('dr.strategySource') }}</span>
                    <span class="badge badge-accent">{{ sourceText }}</span>
                  </div>
                </template>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            // ↓ 状态。
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 地图列表。
                maps: [],
                // ↓ 当前地图。
                selected: "",
                // ↓ 目标顺序。
                order: [],
                // ↓ 当前地图尺寸。
                rows: 12,
                // ↓ 列数。
                cols: 12,
                // ↓ 起点。
                start: [0, 0],
                // ↓ 障碍。
                obstacles: [],
                // ↓ 拥堵。
                congestion: [],
                // ↓ 派送结果。
                result: null,
                // ↓ 加载态。
                loading: false,
                // ↓ 错误。
                error: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                // ↓ 平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                // ↓ 绑定。
                return window.AIP.t;
            },
            // ↓ 当前地图对象。
            selectedMap: function () {
                // ↓ 查找。
                var self = this;
                // ↓ 返回。
                return this.maps.find(function (map) {
                    return map.key === self.selected;
                }) || null;
            },
            // ↓ Q 路径。
            qPath: function () {
                // ↓ 无结果返回空。
                return (this.result && this.result.policy && this.result.policy.q) ? this.result.policy.q.path : [];
            },
            // ↓ A* 路径。
            astarPath: function () {
                // ↓ 无结果返回空。
                return (this.result && this.result.policy && this.result.policy.astar) ? this.result.policy.astar.path : [];
            },
            // ↓ 来源徽标的可读文案。
            sourceText: function () {
                // ↓ 来源映射。
                var map = {
                    // ↓ 当前记录。
                    run: 'dr.sourceRun',
                    // ↓ 最新记录。
                    latest: 'dr.sourceLatest',
                    // ↓ 预训练。
                    pretrained: 'dr.sourcePretrained',
                    // ↓ 现场训练。
                    auto: 'dr.sourceAuto',
                    // ↓ 布局变化后自动训练。
                    auto_layout: 'dr.sourceAuto',
                };
                // ↓ 读取结果来源。
                var source = (this.result && this.result.source) ? this.result.source : '';
                // ↓ 未知来源原样显示。
                return map[source] ? this.t(map[source]) : source;
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载地图。
            this.loadMaps();
        },
        // ↓ 方法。
        methods: {
            // ↓ 数字格式化。
            fmt: function (value) {
                // ↓ 非数字占位。
                if (value === null || value === undefined || isNaN(Number(value))) {
                    // ↓ 占位。
                    return "—";
                }
                // ↓ 保留一位。
                return Number(value).toFixed(1);
            },
            // ↓ 加载地图。
            loadMaps: async function () {
                // ↓ 请求。
                try {
                    // ↓ 接口。
                    var data = await window.AIP.api.get("/api/domain/rl/maps");
                    // ↓ 保存。
                    this.maps = data.maps || [];
                    // ↓ 选择第一张。
                    if (this.maps.length) {
                        // ↓ 应用。
                        this.useMap(this.maps[0].key);
                    }
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message || String(err);
                }
            },
            // ↓ 切换地图。
            useMap: function (key) {
                // ↓ 查找。
                var map = this.maps.find(function (item) {
                    return item.key === key;
                });
                // ↓ 未找到。
                if (!map) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 记录。
                this.selected = key;
                // ↓ 尺寸。
                this.rows = map.rows;
                // ↓ 列数。
                this.cols = map.cols;
                // ↓ 起点。
                this.start = map.start.slice();
                // ↓ 障碍。
                this.obstacles = (map.obstacles || []).map(function (cell) {
                    return cell.slice();
                });
                // ↓ 拥堵。
                this.congestion = map.active_congestion || [];
                // ↓ 目标顺序。
                this.order = (map.targets || []).map(function (cell) {
                    return cell.slice();
                });
                // ↓ 清空结果。
                this.result = null;
            },
            // ↓ 反转顺序。
            reverseOrder: function () {
                // ↓ 反转。
                this.order = this.order.slice().reverse();
                // ↓ 结果失效。
                this.result = null;
            },
            // ↓ 轮换顺序：第一个移到最后。
            rotateOrder: function () {
                // ↓ 至少两个目标才有意义。
                if (this.order.length < 2) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 切片重排。
                this.order = this.order.slice(1).concat([this.order[0]]);
                // ↓ 结果失效。
                this.result = null;
            },
            // ↓ 重置顺序。
            resetOrder: function () {
                // ↓ 重新应用地图。
                this.useMap(this.selected);
            },
            // ↓ 运行多目标派送。
            runDispatch: async function () {
                // ↓ 未选地图。
                if (!this.selected || this.loading) {
                    // ↓ 结束。
                    return;
                }
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 发送：用 order 覆盖 targets。
                    var data = await window.AIP.api.post("/api/domain/rl/dispatch", {
                        map: this.selected,
                        layout: {start: this.start, targets: this.order, obstacles: this.obstacles},
                        congestion: this.congestion,
                        max_steps: 220,
                    });
                    // ↓ 保存结果。
                    this.result = data;
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message || String(err);
                    // ↓ 提示。
                    window.AIP.toast(err.message, "error");
                    // ↓ 结束。
                } finally {
                    // ↓ 关闭加载。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       六、方法 / 关于视图
       ------------------------------------------------------------------ */

    // ↓ 方法页：算法、奖励、指标与限制。
    var AboutView = {
        // ↓ 组件名。
        name: "DispatchAbout",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('dr.aboutTitle') }}</h1>
            <p class="page-sub">{{ t('dr.aboutSub') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ t('dr.offline') }}</span>
          </div>
        </div>

        <!-- ↓ 错误提示 -->
        <div v-if="error" class="card" style="border-color:var(--danger);">
          <div class="card-body"><div class="error-text">{{ error }}</div></div>
        </div>

        <!-- ↓ 摘要卡 -->
        <div class="grid grid-4">
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.maps') }}</div>
            <div class="stat-value">{{ summary.maps || '—' }}</div>
            <div class="stat-foot">{{ t('dr.mapCountFoot') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.rlSuccess') }}</div>
            <div class="stat-value">{{ pct(summary.avg_q_success) }}</div>
            <div class="stat-foot">{{ t('dr.pretrainedEval') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.astarSuccess') }}</div>
            <div class="stat-value">{{ pct(summary.avg_astar_success) }}</div>
            <div class="stat-foot">{{ t('dr.pretrainedEval') }}</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">{{ t('dr.trainingTime') }}</div>
            <div class="stat-value" style="font-size:22px;">{{ fmt(summary.total_seconds) }}s</div>
            <div class="stat-foot">{{ t('dr.offlineTraining') }}</div>
          </div>
        </div>

        <div class="split mt-16">
          <!-- ↓ 左栏：算法与公式 -->
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dr.formulas') }}</div></div>
              <div class="card-body">
                <div class="label">{{ t('dr.qUpdate') }}</div>
                <div class="formula-block">{{ formulas.q_update }}</div>
                <div class="label mt-16">{{ t('dr.epsilonRule') }}</div>
                <div class="formula-block">{{ formulas.epsilon_greedy }}</div>
                <div class="label mt-16">{{ t('dr.astarRule') }}</div>
                <div class="formula-block">{{ formulas.astar }}</div>
                <div class="label mt-16">{{ t('dr.congestionRule') }}</div>
                <div class="formula-block">{{ formulas.congestion_cost }}</div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dr.rewardModel') }}</div></div>
              <div class="card-body">
                <div class="metric-row">
                  <span class="muted small">{{ t('dr.rewardStep') }}</span>
                  <span class="mono small">{{ rewardModel.step }}</span>
                </div>
                <div class="metric-row">
                  <span class="muted small">{{ t('dr.rewardCollision') }}</span>
                  <span class="mono small">{{ rewardModel.collision }}</span>
                </div>
                <div class="metric-row">
                  <span class="muted small">{{ t('dr.rewardWaypoint') }}</span>
                  <span class="mono small">{{ rewardModel.waypoint }}</span>
                </div>
                <div class="metric-row">
                  <span class="muted small">{{ t('dr.rewardFinish') }}</span>
                  <span class="mono small">{{ rewardModel.finish }}</span>
                </div>
                <div class="metric-row">
                  <span class="muted small">{{ t('dr.rewardCongestion') }}</span>
                  <span class="mono small">{{ rewardModel.congestion_per_severity }}</span>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dr.limitations') }}</div></div>
              <div class="card-body">
                <ul class="muted small" style="padding-left:18px;margin:0;line-height:1.9;">
                  <li>{{ t('dr.limit1') }}</li>
                  <li>{{ t('dr.limit2') }}</li>
                  <li>{{ t('dr.limit3') }}</li>
                  <li>{{ t('dr.limit4') }}</li>
                </ul>
              </div>
            </section>
          </div>

          <!-- ↓ 右栏：离线语料与模型卡 -->
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('dr.concepts') }}</div></div>
              <div class="card-body">
                <div v-if="loading" class="muted small">{{ t('common.loading') }}</div>
                <div v-else class="stack">
                  <div v-for="doc in corpus" :key="doc.id" class="card" style="box-shadow:none;background:var(--surface-2);">
                    <div class="card-body" style="padding:12px 14px;">
                      <div class="strong">{{ locale === 'zh' ? doc.title_zh : doc.title_en }}</div>
                      <p class="small muted" style="margin:6px 0 0;line-height:1.75;">{{ locale === 'zh' ? doc.text_zh : doc.text_en }}</p>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <section class="card">
              <div class="card-head">
                <div class="card-title">{{ t('dr.modelCard') }}</div>
                <span class="badge" v-if="model.generated_at">{{ AIP.fmtDate(model.generated_at) }}</span>
              </div>
              <div class="card-body">
                <div class="kv"><span class="faint">{{ t('dr.algorithm') }}</span><span class="mono small">{{ model.algorithm || '—' }}</span></div>
                <div class="kv"><span class="faint">{{ t('dr.actionSpace') }}</span><span class="mono small">{{ (model.action_space || []).join(' / ') || '—' }}</span></div>
                <div class="kv"><span class="faint">{{ t('dr.pretrainedEpisodes') }}</span><span class="mono small">{{ (model.training || {}).episodes || '—' }}</span></div>
                <div class="kv"><span class="faint">{{ t('dr.pretrainedStates') }}</span><span class="mono small">{{ summary.total_q_states || '—' }}</span></div>
                <div class="divider"></div>
                <div class="table-wrap">
                  <table class="table">
                    <thead>
                      <tr>
                        <th>{{ t('dr.map') }}</th>
                        <th>{{ t('dr.rlSteps') }}</th>
                        <th>{{ t('dr.astarSteps') }}</th>
                        <th>{{ t('dr.rlReward') }}</th>
                        <th>{{ t('dr.astarReward') }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in mapRows" :key="row.key">
                        <td>{{ locale === 'zh' ? row.name.zh : row.name.en }}</td>
                        <td class="mono">{{ fmt(row.eval.q.avg_steps) }}</td>
                        <td class="mono">{{ fmt(row.eval.astar.avg_steps) }}</td>
                        <td class="mono">{{ fmt(row.eval.q.avg_reward) }}</td>
                        <td class="mono">{{ fmt(row.eval.astar.avg_reward) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data: function () {
            // ↓ 状态。
            return {
                // ↓ 平台对象。
                AIP: window.AIP,
                // ↓ 方法语料。
                corpus: [],
                // ↓ 模型信息。
                model: {},
                // ↓ 公式。
                formulas: {},
                // ↓ 奖励模型。
                rewardModel: {},
                // ↓ 加载态。
                loading: false,
                // ↓ 错误。
                error: "",
            };
        },
        // ↓ 计算属性。
        computed: {
            // ↓ 语言。
            locale: function () {
                // ↓ 平台语言。
                return window.AIP.state.locale;
            },
            // ↓ 翻译。
            t: function () {
                // ↓ 绑定。
                return window.AIP.t;
            },
            // ↓ 汇总。
            summary: function () {
                // ↓ 模型摘要。
                return this.model.summary || {};
            },
            // ↓ 地图指标行。
            mapRows: function () {
                // ↓ 结果。
                var rows = [];
                // ↓ 地图指标。
                var maps = this.model.maps || {};
                // ↓ 遍历。
                Object.keys(maps).forEach(function (key) {
                    // ↓ 有评估才追加。
                    if (maps[key] && maps[key].eval) {
                        // ↓ 追加。
                        rows.push({key: key, name: maps[key].name || {en: key, zh: key}, eval: maps[key].eval});
                    }
                });
                // ↓ 返回。
                return rows;
            },
        },
        // ↓ 挂载。
        mounted: function () {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            // ↓ 百分比。
            pct: pct,
            // ↓ 数字格式化。
            fmt: function (value) {
                // ↓ 非数字占位。
                if (value === null || value === undefined || isNaN(Number(value))) {
                    // ↓ 占位。
                    return "—";
                }
                // ↓ 保留一位。
                return Number(value).toFixed(1);
            },
            // ↓ 加载方法页数据。
            load: async function () {
                // ↓ 加载态。
                this.loading = true;
                // ↓ 清空错误。
                this.error = "";
                // ↓ 请求。
                try {
                    // ↓ 并行。
                    var results = await Promise.all([
                        window.AIP.api.get("/api/domain/rl/about"),
                        window.AIP.api.get("/api/domain/rl/model"),
                    ]);
                    // ↓ 语料。
                    this.corpus = results[0].corpus || [];
                    // ↓ 公式。
                    this.formulas = results[0].formulas || {};
                    // ↓ 奖励模型。
                    this.rewardModel = results[0].reward_model || {};
                    // ↓ 模型。
                    this.model = results[1] || {};
                    // ↓ 错误。
                } catch (err) {
                    // ↓ 记录。
                    this.error = err.message || String(err);
                    // ↓ 结束。
                } finally {
                    // ↓ 关闭加载。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       七、页面注册与双语文案
       ------------------------------------------------------------------ */

    // ↓ 注册项目页面。
    window.ProjectPages = {
        // ↓ 登录后默认进入模拟器。
        home: "simulator",
        // ↓ 四个视图。
        views: [
            // ↓ 模拟器。
            {
                key: "simulator",
                icon: "grid",
                label: {en: "Simulator", zh: "模拟器"},
                roles: ["user", "admin"],
                component: SimulatorView
            },
            // ↓ 对比。
            {
                key: "compare",
                icon: "chart",
                label: {en: "Compare", zh: "策略对比"},
                roles: ["user", "admin"],
                component: CompareView
            },
            // ↓ 地图与运营。
            {
                key: "ops",
                icon: "home",
                label: {en: "Maps / Ops", zh: "地图与派送"},
                roles: ["user", "admin"],
                component: OpsView
            },
            // ↓ 方法。
            {
                key: "about",
                icon: "book",
                label: {en: "Method", zh: "方法说明"},
                roles: ["user", "admin"],
                component: AboutView
            },
        ],
        // ↓ 双语文案。
        i18n: {
            en: {
                "dr.title": "RL Dispatch Simulator",
                "dr.subtitle": "Edit the grid, inject congestion, train a tabular Q-Learning courier, and replay the learned route against A*.",
                "dr.offline": "Offline model",
                "dr.export": "Export Q-table",
                "dr.retry": "Retry",
                "dr.successRate": "Success rate",
                "dr.avgReward": "Avg reward",
                "dr.avgSteps": "Avg steps",
                "dr.qStates": "Q states",
                "dr.rewardFoot": "identical reward scale",
                "dr.stepsFoot": "moves per episode",
                "dr.qStatesFoot": "visited states",
                "dr.rlPolicy": "Learned policy",
                "dr.astarBaseline": "A* baseline",
                "dr.evalLabel": "evaluation",
                "dr.pathLabel": "this path",
                "dr.pretrained": "pre-trained",
                "dr.mapEditor": "Map editor",
                "dr.toolObstacle": "Obstacle",
                "dr.toolCongestion": "Congestion",
                "dr.toolStart": "Start",
                "dr.toolTarget": "Target",
                "dr.toolErase": "Erase",
                "dr.legendStart": "Start",
                "dr.legendTarget": "Target order",
                "dr.legendObstacle": "Obstacle",
                "dr.legendCongestion": "Congestion",
                "dr.legendQ": "Learned path",
                "dr.legendA": "A* path",
                "dr.randomCongestion": "Inject random congestion",
                "dr.clearCongestion": "Clear congestion",
                "dr.resetLayout": "Reset layout",
                "dr.congestionCells": "congested cells",
                "dr.cellHint": "Pick a tool, then click cells. Congestion changes are stored on the server immediately.",
                "dr.training": "Q-Learning training",
                "dr.trainingRun": "Training…",
                "dr.episodes": "Episodes",
                "dr.alpha": "Learning rate α",
                "dr.gamma": "Discount γ",
                "dr.epsilon": "Exploration ε",
                "dr.density": "Congestion density",
                "dr.maxSteps": "Max steps",
                "dr.trainHint": "Tabular Q-Learning with ε-greedy exploration. Default training finishes in well under one second.",
                "dr.train": "Train agent",
                "dr.simulate": "Replay policy vs A*",
                "dr.simulated": "Policy replay is ready.",
                "dr.trained": "Training finished and the Q-table was saved.",
                "dr.curves": "Training curves",
                "dr.episodesUnit": "episodes",
                "dr.noCurves": "No training curves yet",
                "dr.noCurvesText": "Press Train agent to run Q-Learning and see reward, success and ε curves.",
                "dr.rewardCurve": "Episode reward",
                "dr.learningCurve": "Success rate and exploration",
                "dr.reward": "Reward",
                "dr.smoothed": "Moving average",
                "dr.policy": "Policy replay",
                "dr.noPolicy": "No policy path yet",
                "dr.noPolicyText": "Train the agent, then replay the learned route against A* on the current congestion map.",
                "dr.reached": "reached",
                "dr.timeout": "timeout",
                "dr.stepsUnit": "steps",
                "dr.lengthGap": "Length gap",
                "dr.rewardGap": "Reward gap",
                "dr.play": "Play",
                "dr.pause": "Pause",
                "dr.playHint": "The outline marks the current position. A* is drawn as a dashed grey path.",
                "dr.sourceRun": "this training run",
                "dr.sourceLatest": "latest training run",
                "dr.sourcePretrained": "pre-trained baseline",
                "dr.sourceAuto": "trained on the fly",
                "dr.loadFailed": "Could not load the map library.",
                "dr.layoutReset": "Layout restored from the map template.",
                "dr.protectedCell": "Start and targets cannot become obstacles.",
                "dr.blockedCell": "That cell is blocked or already in use.",
                "dr.needTarget": "Keep at least one delivery target.",
                "dr.maxTargets": "At most four targets in the editor.",
                "dr.congestionInjected": "Random congestion injected.",
                "dr.congestionCleared": "Congestion cleared.",
                "dr.presetApplied": "Preset parameters applied.",
                "dr.badEpisodes": "Episodes must be at least 20.",
                "dr.needMap": "Select a map first.",
                "dr.exported": "Q-table exported as JSON.",
                "dr.compareTitle": "Policy vs A*",
                "dr.compareSub": "Both route the same courier over the same congestion map. A* sees the whole map; the learned policy only uses its Q-values plus one-step congestion.",
                "dr.runComparison": "Run comparison",
                "dr.rlSuccess": "RL success",
                "dr.astarSuccess": "A* success",
                "dr.stepsGap": "Steps gap",
                "dr.positiveMeansLonger": "positive means RL is longer",
                "dr.positiveMeansBetter": "positive means RL earns more",
                "dr.successVsSteps": "Success and path length",
                "dr.rewardCompare": "Total reward",
                "dr.noComparison": "No comparison yet",
                "dr.noComparisonText": "Run a comparison or train an agent in the simulator.",
                "dr.perMap": "Pre-trained map comparison",
                "dr.noRuns": "No training runs yet",
                "dr.noRunsText": "Train an agent in the simulator to populate your history.",
                "dr.map": "Map",
                "dr.rlSteps": "RL steps",
                "dr.rlReward": "RL reward",
                "dr.astarSteps": "A* steps",
                "dr.astarReward": "A* reward",
                "dr.latestRuns": "Latest training runs",
                "dr.opsTitle": "Maps and multi-order dispatch",
                "dr.opsSub": "Pick a map, reorder the delivery targets, and compare the learned multi-stop route with the A* plan leg by leg.",
                "dr.multiOrder": "Multi-order routing",
                "dr.selected": "Selected",
                "dr.targets": "targets",
                "dr.obstacles": "obstacles",
                "dr.deliveryOrder": "Delivery order",
                "dr.orderHint": "Targets are visited strictly in this sequence. Reordering changes the total reward and total length.",
                "dr.reverse": "Reverse",
                "dr.rotate": "Rotate",
                "dr.reset": "Reset",
                "dr.dispatchHint": "The learned policy and A* both visit every target in the shown order.",
                "dr.dispatch": "Run dispatch",
                "dr.mapPreview": "Route preview",
                "dr.resultPaths": "paths",
                "dr.rlTotal": "RL total",
                "dr.astarTotal": "A* total",
                "dr.rewardUnit": "reward",
                "dr.legComparison": "Leg-by-leg comparison",
                "dr.legs": "legs",
                "dr.leg": "Leg",
                "dr.target": "Target",
                "dr.noDispatch": "No dispatch run yet",
                "dr.noDispatchText": "Choose an order and run the multi-order dispatch to compare totals.",
                "dr.dispatchSummary": "Dispatch summary",
                "dr.congestion": "Congestion",
                "dr.strategySource": "Strategy source",
                "dr.aboutTitle": "Method and evaluation",
                "dr.aboutSub": "How the dispatch task is modelled as an MDP, how the Q-table is learned, how A* is used as a baseline, and what the metrics mean.",
                "dr.maps": "Maps",
                "dr.mapCountFoot": "12×12 grid worlds",
                "dr.pretrainedEval": "pre-trained evaluation",
                "dr.trainingTime": "Training time",
                "dr.offlineTraining": "offline, reproducible",
                "dr.formulas": "Formulas",
                "dr.qUpdate": "Bellman update (Q-Learning)",
                "dr.epsilonRule": "ε-greedy action selection",
                "dr.astarRule": "A* evaluation",
                "dr.congestionRule": "Congestion cost",
                "dr.rewardModel": "Reward model",
                "dr.rewardStep": "Each step",
                "dr.rewardCollision": "Collision / wall",
                "dr.rewardWaypoint": "Middle waypoint",
                "dr.rewardFinish": "Final target",
                "dr.rewardCongestion": "Congestion per severity",
                "dr.limitations": "Limitations",
                "dr.limit1": "This is a teaching prototype on a 12×12 grid, not a city-scale routing engine.",
                "dr.limit2": "The Q-table is tabular and does not generalise to unseen map sizes or arbitrary obstacle layouts without retraining.",
                "dr.limit3": "At execution the policy adds a one-step congestion lookahead; it is not a full POMDP solver.",
                "dr.limit4": "A* is assumed to know the whole congestion map, so it is a strong upper baseline for total reward.",
                "dr.concepts": "Concept notes",
                "dr.modelCard": "Model card",
                "dr.algorithm": "Algorithm",
                "dr.actionSpace": "Actions",
                "dr.pretrainedEpisodes": "Pre-trained episodes",
                "dr.pretrainedStates": "Total Q states",
                "dr.needMapRetry": "Select a map and try again.",
            },
            zh: {
                "dr.title": "强化学习资源调度模拟器",
                "dr.subtitle": "编辑网格、注入拥堵，训练表格型 Q-Learning 快递员，并与 A* 回放对比学习到的路线。",
                "dr.offline": "离线模型",
                "dr.export": "导出 Q 表",
                "dr.retry": "重试",
                "dr.successRate": "成功率",
                "dr.avgReward": "平均奖励",
                "dr.avgSteps": "平均步数",
                "dr.qStates": "Q 状态数",
                "dr.rewardFoot": "使用同一套奖励",
                "dr.stepsFoot": "每回合移动次数",
                "dr.qStatesFoot": "实际访问状态",
                "dr.rlPolicy": "学习策略",
                "dr.astarBaseline": "A* 基线",
                "dr.evalLabel": "评估",
                "dr.pathLabel": "本次路径",
                "dr.pretrained": "预训练",
                "dr.mapEditor": "地图编辑器",
                "dr.toolObstacle": "障碍",
                "dr.toolCongestion": "拥堵",
                "dr.toolStart": "起点",
                "dr.toolTarget": "目标",
                "dr.toolErase": "橡皮擦",
                "dr.legendStart": "起点",
                "dr.legendTarget": "目标顺序",
                "dr.legendObstacle": "障碍",
                "dr.legendCongestion": "拥堵",
                "dr.legendQ": "学习路径",
                "dr.legendA": "A* 路径",
                "dr.randomCongestion": "随机注入拥堵",
                "dr.clearCongestion": "清空拥堵",
                "dr.resetLayout": "恢复布局",
                "dr.congestionCells": "个拥堵格",
                "dr.cellHint": "先选工具，再点击格子。拥堵修改会立即保存到后端。",
                "dr.training": "Q-Learning 训练",
                "dr.trainingRun": "训练中…",
                "dr.episodes": "训练回合",
                "dr.alpha": "学习率 α",
                "dr.gamma": "折扣因子 γ",
                "dr.epsilon": "探索率 ε",
                "dr.density": "拥堵密度",
                "dr.maxSteps": "步数上限",
                "dr.trainHint": "表格型 Q-Learning + ε-贪婪探索；默认参数训练耗时远低于 1 秒。",
                "dr.train": "训练智能体",
                "dr.simulate": "回放策略对比 A*",
                "dr.simulated": "策略回放已生成。",
                "dr.trained": "训练完成，Q 表已保存。",
                "dr.curves": "训练曲线",
                "dr.episodesUnit": "回合",
                "dr.noCurves": "还没有训练曲线",
                "dr.noCurvesText": "点击“训练智能体”运行 Q-Learning，即可查看奖励、成功率与 ε 曲线。",
                "dr.rewardCurve": "每回合奖励",
                "dr.learningCurve": "成功率与探索率",
                "dr.reward": "奖励",
                "dr.smoothed": "滑动平均",
                "dr.policy": "策略回放",
                "dr.noPolicy": "还没有策略路径",
                "dr.noPolicyText": "先训练智能体，再在当前拥堵图上回放学习路线并与 A* 对比。",
                "dr.reached": "已到达",
                "dr.timeout": "超时",
                "dr.stepsUnit": "步",
                "dr.lengthGap": "长度差",
                "dr.rewardGap": "奖励差",
                "dr.play": "播放",
                "dr.pause": "暂停",
                "dr.playHint": "粗描边表示当前回放位置；A* 路线用灰色虚线表示。",
                "dr.sourceRun": "本次训练",
                "dr.sourceLatest": "最新训练",
                "dr.sourcePretrained": "预训练基线",
                "dr.sourceAuto": "现场快速训练",
                "dr.loadFailed": "地图库加载失败。",
                "dr.layoutReset": "已恢复地图模板布局。",
                "dr.protectedCell": "起点与目标不能改成障碍。",
                "dr.blockedCell": "该格被占用或不可用。",
                "dr.needTarget": "至少保留一个派送目标。",
                "dr.maxTargets": "编辑器最多支持 4 个目标。",
                "dr.congestionInjected": "已随机注入拥堵。",
                "dr.congestionCleared": "拥堵已清空。",
                "dr.presetApplied": "预设参数已填入。",
                "dr.badEpisodes": "训练回合至少为 20。",
                "dr.needMap": "请先选择地图。",
                "dr.exported": "Q 表已导出为 JSON。",
                "dr.compareTitle": "策略与 A* 对比",
                "dr.compareSub": "两种策略在相同拥堵图上为同一快递员规划路线。A* 能看到整张地图；学习策略只使用 Q 值与一步拥堵前瞻。",
                "dr.runComparison": "运行对比",
                "dr.rlSuccess": "RL 成功率",
                "dr.astarSuccess": "A* 成功率",
                "dr.stepsGap": "步数差",
                "dr.positiveMeansLonger": "正数表示 RL 更长",
                "dr.positiveMeansBetter": "正数表示 RL 奖励更高",
                "dr.successVsSteps": "成功率与路径长度",
                "dr.rewardCompare": "总奖励",
                "dr.noComparison": "还没有对比结果",
                "dr.noComparisonText": "运行一次对比，或先在模拟器中训练智能体。",
                "dr.perMap": "预训练地图对比",
                "dr.noRuns": "还没有训练记录",
                "dr.noRunsText": "在模拟器中训练智能体后，这里会显示历史记录。",
                "dr.map": "地图",
                "dr.rlSteps": "RL 步数",
                "dr.rlReward": "RL 奖励",
                "dr.astarSteps": "A* 步数",
                "dr.astarReward": "A* 奖励",
                "dr.latestRuns": "最近训练记录",
                "dr.opsTitle": "地图库与多目标派送",
                "dr.opsSub": "选择地图、调整目标顺序，逐段比较学习策略与 A* 的多目标路线。",
                "dr.multiOrder": "多目标派送",
                "dr.selected": "已选择",
                "dr.targets": "个目标",
                "dr.obstacles": "个障碍",
                "dr.deliveryOrder": "派送顺序",
                "dr.orderHint": "目标严格按此顺序访问；改变顺序会改变总奖励与总长度。",
                "dr.reverse": "反转",
                "dr.rotate": "轮换",
                "dr.reset": "重置",
                "dr.dispatchHint": "学习策略与 A* 都会按当前顺序访问全部目标。",
                "dr.dispatch": "运行派送",
                "dr.mapPreview": "路线预览",
                "dr.resultPaths": "路径",
                "dr.rlTotal": "RL 总计",
                "dr.astarTotal": "A* 总计",
                "dr.rewardUnit": "奖励",
                "dr.legComparison": "逐段对比",
                "dr.legs": "段",
                "dr.leg": "段",
                "dr.target": "目标",
                "dr.noDispatch": "还没有派送结果",
                "dr.noDispatchText": "选择顺序并运行多目标派送，即可比较总奖励与总长度。",
                "dr.dispatchSummary": "派送汇总",
                "dr.congestion": "拥堵格",
                "dr.strategySource": "策略来源",
                "dr.aboutTitle": "方法说明与评估",
                "dr.aboutSub": "派件任务如何建模为 MDP、Q 表如何学习、A* 如何作为基线，以及各项指标的含义。",
                "dr.maps": "地图",
                "dr.mapCountFoot": "12×12 网格世界",
                "dr.pretrainedEval": "预训练评估",
                "dr.trainingTime": "训练耗时",
                "dr.offlineTraining": "离线、可复现",
                "dr.formulas": "公式",
                "dr.qUpdate": "贝尔曼更新（Q-Learning）",
                "dr.epsilonRule": "ε-贪婪动作选择",
                "dr.astarRule": "A* 评估",
                "dr.congestionRule": "拥堵代价",
                "dr.rewardModel": "奖励模型",
                "dr.rewardStep": "每走一步",
                "dr.rewardCollision": "撞墙/越界",
                "dr.rewardWaypoint": "中间目标",
                "dr.rewardFinish": "最终目标",
                "dr.rewardCongestion": "拥堵每级严重度",
                "dr.limitations": "限制说明",
                "dr.limit1": "本项目是 12×12 网格上的教学原型，不是城市级路径规划引擎。",
                "dr.limit2": "Q 表是表格型表示，不重新训练无法泛化到未见过尺寸或任意障碍布局。",
                "dr.limit3": "执行时策略只叠加一步拥堵前瞻，并不是完整的 POMDP 求解器。",
                "dr.limit4": "A* 被假设知道完整拥堵图，因此它是总奖励的强上界基线。",
                "dr.concepts": "概念说明",
                "dr.modelCard": "模型卡片",
                "dr.algorithm": "算法",
                "dr.actionSpace": "动作",
                "dr.pretrainedEpisodes": "预训练回合",
                "dr.pretrainedStates": "Q 状态总数",
                "dr.needMapRetry": "请选择地图后重试。",
            },
        },
    };
})();
