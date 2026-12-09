// web/app.js —— “基于强化学习的资源调度模拟器”前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
//   1. 登录 / 注册页（未登录时只显示它）；
//   2. 主壳：左侧导航 + 顶栏 + 内容区；
//   3. 模拟器：超参数、10×10 网格动画、指标卡、训练曲线、回放控制、突发拥堵注入；
//   4. 策略页：策略热力图 + 拥堵模型（24 小时曲线 + 回归系数）；
//   5. 对比页：Q-Learning 与 Dijkstra 的代价 / 步数 / 搜索量对比；
//   6. 历史、设置，以及管理员的用户 / 审计 / 统计页。
//
// 为什么用 in-DOM 模板：Vue 的全局构建自带运行时编译器，模板写成字符串即可，
// 不需要 Node / Vite，打包进 EXE 后双击就能运行。

(function () {                                                                   // IIFE：隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式：提前暴露拼写错误

    const {createApp, ref, reactive, computed, onMounted, onUnmounted} = Vue;    // 解构常用的 Vue API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认语言）
            cancel: "Cancel",
            navSim: "Simulator",
            navPolicy: "Policy & congestion",
            navCompare: "Benchmark",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            simTitle: "Train a delivery agent",
            simSub: "Set the learning hyper-parameters, then watch Q-learning walk the city grid.",
            hyper: "Hyper-parameters",
            episodes: "Episodes",
            alpha: "Learning rate α",
            gamma: "Discount γ",
            epsilon: "Exploration ε",
            hour: "Hour of day",
            train: "Train agent",
            training: "Training…",
            resetInjection: "Clear disruptions",
            injectHint: "Click a cell to mark it, then train again.",
            injectMode: "Click mode",
            modeSlow: "Sudden congestion",
            modeBlocked: "Road closed",
            metricSuccess: "Success rate",
            metricSteps: "Steps (greedy)",
            metricCost: "Path cost",
            metricBase: "Dijkstra cost",
            metricGap: "Gap vs optimal",
            metricStates: "State-action pairs",
            curveTitle: "Learning curve (episode return)",
            policyTitle: "Policy heat map",
            policySub: "Opacity is the state value; the arrow is the greedy action.",
            replay: "Replay route",
            stopReplay: "Stop",
            stepCost: "Step cost",
            totalCost: "Total cost",
            summary: "What just happened",
            baseline: "Optimal baseline",
            gridTitle: "City grid",
            legend: "Legend",
            legendFree: "Clear",
            legendJam: "Congested",
            legendBlocked: "Building / closed",
            legendPath: "Agent route",
            legendAgent: "Courier",
            injectNow: "Inject & replan",
            replan: "Replanned route",
            extraCost: "Extra cost",
            noResult: "No training yet",
            noResultHint: "Press “Train agent”. 300 episodes already finds a near-optimal route.",
            costModel: "Congestion model",
            modelSub: "A linear regression predicts the congestion multiplier from two peak intensities and road-network centrality.",
            r2: "R² on observations",
            samples: "Training samples",
            coefAm: "Morning peak weight",
            coefPm: "Evening peak weight",
            coefCentrality: "Centrality weight",
            intercept: "Intercept",
            curve24: "Average congestion by hour",
            meanFactor: "City average multiplier",
            compareTitle: "Q-learning vs Dijkstra",
            compareSub: "Same city, same hour: one learns by trial and error, the other is exact.",
            compareRun: "Run benchmark",
            rlCost: "RL cost",
            baseCost: "Optimal cost",
            rlSteps: "RL steps",
            baseSteps: "Optimal steps",
            searched: "States updated",
            visited: "Nodes settled",
            winner: "Cheaper route",
            exactNote: "Dijkstra is exact but scans the graph; Q-learning pays a training cost and then answers in O(1).",
            historyTitle: "History",
            historySub: "Training runs and delivery replays stored for this account.",
            trainings: "Training runs",
            replays: "Delivery replays",
            noHistory: "Nothing recorded yet.",
            delete: "Delete",
            deleted: "Deleted",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and the algorithms behind this build.",
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            methodTitle: "AI methods used",
            about: "About this build",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Student",
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",
            adminStats: "Analytics",
            adminStatsSub: "Usage, accounts and recent activity.",
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",
            authTitle: "Reinforcement learning you can watch.",
            authSub: "A courier learns a 10×10 city by trial and error. Congestion changes by the hour, and a Dijkstra baseline tells you how close the agent got.",
            authPoint1: "Q-learning trained from scratch in your browser",
            authPoint2: "Dynamic congestion from a linear regression",
            authPoint3: "Side-by-side benchmark against the exact optimum",
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",
            haveAccount: "Already have an account?",
            noAccount: "New here?",
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",
            guestNote: "Sign in to save your runs",
            createdAt: "Created",
            saved: "Saved",
            welcomeUser: "Signed in as",
            noData: "No data yet",
            trainingDone: "Training finished",
            invalidParams: "Check the hyper-parameters: episodes 50-800, α 0.01-0.9, γ 0.5-0.999, ε 0-0.9.",
            coefNote: "Coefficients recovered from noisy observations — the model is the same one used to price every cell.",
            playSpeed: "Animation",
            step: "Step",
            replayDone: "Route replay finished",
            injectDone: "Disruption injected, route replanned",
            gridAria: "City grid: click a cell to inject congestion",
            policyAria: "Policy heat map",
        },
        zh: {                                                                       // 中文
            cancel: "取消",
            navSim: "模拟器",
            navPolicy: "策略与拥堵",
            navCompare: "算法对比",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            simTitle: "训练一个配送智能体",
            simSub: "先设好学习超参数，再看 Q-Learning 如何自己走完这座网格城市。",
            hyper: "超参数",
            episodes: "训练回合",
            alpha: "学习率 α",
            gamma: "折扣因子 γ",
            epsilon: "探索率 ε",
            hour: "一天中的时刻",
            train: "开始训练",
            training: "训练中…",
            resetInjection: "清除突发路况",
            injectHint: "点击格子做标记，然后重新训练即可看到绕行。",
            injectMode: "点击含义",
            modeSlow: "突发拥堵",
            modeBlocked: "道路封闭",
            metricSuccess: "成功率",
            metricSteps: "贪心路径步数",
            metricCost: "路径代价",
            metricBase: "Dijkstra 代价",
            metricGap: "与最优差距",
            metricStates: "状态-动作对数",
            curveTitle: "学习曲线（每回合回报）",
            policyTitle: "策略热力图",
            policySub: "颜色深浅表示状态价值，箭头是贪心动作。",
            replay: "回放路线",
            stopReplay: "停止",
            stepCost: "单步代价",
            totalCost: "累计代价",
            summary: "刚才发生了什么",
            baseline: "最优基线",
            gridTitle: "城市网格",
            legend: "图例",
            legendFree: "畅通",
            legendJam: "拥堵",
            legendBlocked: "建筑 / 封路",
            legendPath: "智能体路线",
            legendAgent: "快递员",
            injectNow: "注入并重新规划",
            replan: "重规划路线",
            extraCost: "额外代价",
            noResult: "还没有训练结果",
            noResultHint: "点击“开始训练”。300 回合就已经能找到接近最优的路线。",
            costModel: "拥堵模型",
            modelSub: "用早晚高峰强度与路网中心度做特征，线性回归预测每个格子的拥堵倍率。",
            r2: "观测拟合 R²",
            samples: "训练样本数",
            coefAm: "早高峰权重",
            coefPm: "晚高峰权重",
            coefCentrality: "中心度权重",
            intercept: "截距",
            curve24: "24 小时平均拥堵",
            meanFactor: "全城平均倍率",
            compareTitle: "Q-Learning 对比 Dijkstra",
            compareSub: "同一座城市、同一时刻：一个靠试错学习，一个给出精确最优。",
            compareRun: "运行对比",
            rlCost: "RL 代价",
            baseCost: "最优代价",
            rlSteps: "RL 步数",
            baseSteps: "最优步数",
            searched: "更新的状态动作对",
            visited: "确定最短路的节点",
            winner: "代价更低者",
            exactNote: "Dijkstra 精确但需要扫描全图；Q-Learning 付出训练成本，之后每步只需 O(1) 查表。",
            historyTitle: "历史记录",
            historySub: "当前账号的训练与配送回放都保存在本地数据库。",
            trainings: "训练记录",
            replays: "回放记录",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好，以及本项目使用的算法。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已被强制下线。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            feedback: "体验反馈",
            rating: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "学生",
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",
            exportCsv: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detail: "详情",
            noAudit: "暂无事件。",
            adminStats: "数据统计",
            adminStatsSub: "使用情况、账号与近期活跃度。",
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",
            authTitle: "能亲眼看见的强化学习。",
            authSub: "快递员在 10×10 的城市里试错学习；拥堵随时段变化，而 Dijkstra 基线告诉你它离最优有多远。",
            authPoint1: "直接在浏览器里从零训练 Q-Learning",
            authPoint2: "由线性回归驱动的动态拥堵",
            authPoint3: "与精确最优解并排对比",
            username: "用户名",
            password: "密码",
            pleaseWait: "请稍候…",
            demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026",
            haveAccount: "已有账号？",
            noAccount: "第一次来？",
            offline: "离线 · 本地计算",
            online: "在线",
            port: "端口",
            signOut: "退出",
            guestNote: "登录后可保存训练记录",
            createdAt: "创建于",
            saved: "已保存",
            welcomeUser: "当前登录",
            noData: "暂无数据",
            trainingDone: "训练完成",
            invalidParams: "请检查超参数：回合 50-800，α 0.01-0.9，γ 0.5-0.999，ε 0-0.9。",
            coefNote: "系数是从带噪观测中拟合出来的——计价用的正是这个模型。",
            playSpeed: "动画",
            step: "步",
            replayDone: "路线回放结束",
            injectDone: "已注入突发路况并重新规划",
            gridAria: "城市网格：点击格子注入拥堵",
            policyAria: "策略热力图",
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 小工具
    const ARROW = {up: "↑", down: "↓", left: "←", right: "→", "": ""};            // 动作 -> 箭头字符

    const app = createApp({                                                        // 创建 Vue 应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "",
                name_zh: "",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17856,
                version: "1.0.0",
                accent: "#7c3aed",
                accent2: "#22d3a6"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                        // 语言（默认英文）
            const theme = ref(UI.getTheme());                                          // 主题（默认深色）
            const user = ref(null);                                                    // 当前用户
            const page = ref("sim");                                                   // 当前页面
            const authMode = ref("login");                                             // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                               // 认证请求进行中

            // ---------------- 模拟器状态
            const p = reactive({episodes: 300, alpha: 0.15, gamma: 0.92, epsilon: 0.15, hour: 8});  // 超参数（与后端字段一一对应）
            const result = ref(null);                                                  // /train 的返回值
            const busy = ref(false);                                                   // 训练中
            const simBusy = ref(false);                                                // 模拟中
            const injectMode = ref("slow");                                            // 点击格子的含义：拥堵 / 封路
            const blocked = ref([]);                                                   // 被封路的格子 [[r,c],...]
            const slow = ref([]);                                                      // 突发拥堵的格子
            const replanData = ref(null);                                              // 重新规划结果
            const agentCell = ref(null);                                               // 动画中的快递员位置
            const playing = ref(false);                                                // 是否正在播放
            const playIndex = ref(0);                                                  // 播放到第几帧
            const pathCells = ref([]);                                                 // 当前展示的路径（重规划后会被替换）
            let timer = null;                                                          // 定时器句柄

            // ---------------- 策略 / 对比状态
            const congestion = ref(null);                                              // 24 小时拥堵曲线
            const compareData = ref(null);                                             // 对比结果
            const compareBusy = ref(false);                                            // 对比请求中

            // ---------------- 历史 / 管理状态
            const history = ref({items: [], guest: true});                           // 历史
            const users = ref([]);                                                     // 用户列表
            const userStats = ref({});                                                 // 用户统计
            const audit = ref([]);                                                     // 审计
            const stats = ref(null);                                                   // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});           // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                      // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                 // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 缺失时回退英文
            };
            const localText = function (en, zh) {                                      // 双语二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                     // 按语言返回
            };
            const isAdmin = computed(function () {                                     // 是否管理员
                return !!user.value && user.value.role === "admin";                       // 布尔
            });
            const pageTitle = computed(function () {                                   // 顶栏标题
                const map = {                                                            // 页面 -> 字典键
                    sim: "simTitle", policy: "policyTitle", compare: "compareTitle",        // 主功能页
                    history: "historyTitle", settings: "settingsTitle",                    // 通用页
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats",          // 管理页
                };
                return t(map[page.value] || "simTitle");                                 // 返回翻译
            });
            const navGroups = computed(function () {                                   // 侧边导航分组
                const groups = [{                                                        // 第一组：工作区
                    label: t("navSim"),                                                    // 分组名
                    items: [                                                               // 菜单项
                        {id: "sim", icon: "◈", key: "navSim"},                              // 模拟器
                        {id: "policy", icon: "▦", key: "navPolicy"},                        // 策略
                        {id: "compare", icon: "⇄", key: "navCompare"},                      // 对比
                        {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                    ],
                }];
                if (isAdmin.value) {                                                     // 管理员追加
                    groups.push({
                        label: t("navAdmin"),                                                // 分组名
                        items: [
                            {id: "users", icon: "☷", key: "navUsers"},                        // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                        // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                        // 统计
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置单独一组
                return groups;                                                           // 返回
            });
            const grid = computed(function () {                                        // 当前应展示的地图
                return result.value ? result.value.grid : null;                          // 没训练过就是空
            });
            const pathSet = computed(function () {                                     // 路径格子集合（用于高亮）
                const s = {};                                                            // 用对象当集合
                pathCells.value.forEach(function (cell) {
                    s[cell[0] + "," + cell[1]] = true;
                });  // 标记每个格子
                return s;                                                                // 返回
            });
            const rewardLabels = computed(function () {                                // 学习曲线的横轴标签
                if (!result.value) {
                    return [];
                }                                        // 无结果
                const n = result.value.reward_curve.length;                              // 曲线点数
                return result.value.reward_curve.map(function (v, i) {                    // 逐点生成
                    return "#" + Math.round(((i + 1) / n) * result.value.episodes);          // 换算成真实回合号
                });
            });
            const gapText = computed(function () {                                     // “与最优差距”的显示文本
                if (!result.value || result.value.cost_gap === null || result.value.cost_gap === undefined) {
                    return "—";
                }  // 无解
                const g = result.value.cost_gap;                                         // 差距
                return (g > 0 ? "+" : "") + g.toFixed(2);                                // 带符号两位小数
            });
            const metricCards = computed(function () {                                 // 指标卡列表
                if (!result.value) {
                    return [];
                }                                        // 无结果
                const r = result.value;                                                  // 简写
                return [
                    {
                        key: "metricSuccess",
                        value: UI.pct(r.success_rate),
                        tone: r.success_rate > 0.8 ? "ok" : (r.success_rate > 0.5 ? "warn" : "danger")
                    },  // 成功率
                    {key: "metricSteps", value: r.path.steps, tone: ""},                  // 贪心步数
                    {key: "metricCost", value: r.path.cost.toFixed(2), tone: ""},         // 路径代价
                    {key: "metricBase", value: (r.baseline.cost === null ? "—" : r.baseline.cost.toFixed(2)), tone: ""},  // 最优代价
                    {
                        key: "metricGap",
                        value: gapText.value,
                        tone: (r.cost_gap !== null && r.cost_gap <= 0.5) ? "ok" : "warn"
                    },  // 差距
                    {key: "metricStates", value: countStates(r), tone: ""},               // 已学到的状态数
                ];
            });
            const congestionBars = computed(function () {                              // 24 小时拥堵柱状数据
                if (!congestion.value) {
                    return [];
                }                                    // 无数据
                return congestion.value.curve.map(function (x) {                          // 逐小时
                    return {label: String(x.hour), value: Number((x.factor * 100).toFixed(1))};  // 转成百分比便于阅读
                });
            });

            function countStates(r) {                                                   // 统计有策略的格子数
                let n = 0;                                                                // 计数
                r.policy.arrows.forEach(function (row) {                                  // 遍历箭头矩阵
                    row.forEach(function (a) {
                        if (a) {
                            n += 1;
                        }
                    });                        // 有箭头即算学到
                });
                return n;                                                                 // 返回
            }

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换中英文
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 记住选择
                document.documentElement.setAttribute("lang", lang.value);                 // 同步 html lang
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                 // 应用
            }

            function go(target) {                                                       // 页面跳转
                page.value = target;                                                      // 设置页面
                if (target === "history") {
                    loadHistory();
                }                              // 历史需要刷新
                if (target === "users") {
                    loadUsers();
                }                                  // 用户
                if (target === "audit") {
                    loadAudit();
                }                                  // 审计
                if (target === "stats") {
                    loadStats();
                }                                  // 统计
                if (target === "policy") {
                    loadCongestion();
                }                            // 拥堵模型
                window.scrollTo({top: 0, behavior: "smooth"});                          // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                       // 头像首字母
            function hexToSoft(hex) {                                                   // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                           // 匹配六位颜色
                if (!m) {
                    return "rgba(124,58,237,0.14)";
                }                               // 默认淡紫
                const n = parseInt(m[1], 16);                                             // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;               // 三个通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                        // 返回淡色
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                if (!authForm.username.trim() || authForm.password.length < 6) {          // 前端校验
                    UI.toast(t("invalidParams"), "warn");                                   // 提示
                    return;                                                                 // 结束
                }
                authBusy.value = true;                                                    // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                  // 登录体
                        ? {username: authForm.username, password: authForm.password}          // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 发请求
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化界面
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {                                                             // 失败
                    UI.toast(e.message, "error");                                            // 提示错误
                } finally {                                                               // 收尾
                    authBusy.value = false;                                                  // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后的初始化
                user.value = userData;                                                    // 保存用户
                page.value = "sim";                                                       // 回到模拟器
                await loadCongestion();                                                   // 拉拥堵曲线
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                result.value = null;                                                      // 清结果
                stopReplay();                                                             // 停动画
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 地图与注入
            function cellKey(r, c) {
                return r + "," + c;
            }                              // 生成格子的字符串键
            function isBlocked(r, c) {                                                  // 是否是封路格子
                return blocked.value.some(function (x) {
                    return x[0] === r && x[1] === c;
                });  // 线性查找（数量少）
            }

            function isSlow(r, c) {                                                     // 是否是拥堵格子
                return slow.value.some(function (x) {
                    return x[0] === r && x[1] === c;
                });      // 线性查找
            }

            function toggleCell(r, c) {                                                 // 点击格子：加 / 取消标记
                if (r === 0 && c === 0) {
                    return;
                }                                       // 起点不允许封
                if (r === 9 && c === 9) {
                    return;
                }                                       // 终点不允许封
                const target = injectMode.value === "blocked" ? blocked : slow;            // 当前模式对应的数组
                const other = injectMode.value === "blocked" ? slow : blocked;             // 另一个数组
                const idx = target.value.findIndex(function (x) {
                    return x[0] === r && x[1] === c;
                });  // 查找
                if (idx >= 0) {
                    target.value.splice(idx, 1);
                    return;
                }                     // 已标记则取消
                other.value = other.value.filter(function (x) {
                    return !(x[0] === r && x[1] === c);
                });  // 从另一类里移除，避免冲突
                target.value.push([r, c]);                                                // 加入标记
                if (target.value.length > 12) {
                    target.value.shift();
                }                    // 最多 12 个，防止把路全堵死
            }

            function clearInjections() {                                                // 清除全部标记
                blocked.value = [];                                                       // 清封路
                slow.value = [];                                                          // 清拥堵
                replanData.value = null;                                                   // 清重规划
            }

            function injectionPayload() {                                               // 组装请求里的 injections
                return {
                    blocked: blocked.value.map(function (x) {
                        return x.slice();
                    }),    // 深拷贝封路
                    slow: slow.value.map(function (x) {
                        return x.slice();
                    })
                };        // 深拷贝拥堵
            }

            function cellStyle(r, c) {                                                   // 计算格子背景色
                const g = grid.value;                                                      // 当前地图
                if (!g) {
                    return {};
                }                                                     // 无地图
                if (g.blocked_grid[r][c] || isBlocked(r, c)) {
                    return {};
                }                // 障碍用 CSS 类控制
                const cost = g.costs[r][c] === null ? 1 : g.costs[r][c];                   // 代价
                const norm = Math.max(0, Math.min(1, (cost - 1.0) / 2.4));                  // 归一到 0~1
                const alpha = 0.10 + norm * 0.55;                                          // 透明度映射
                return {background: "rgba(124, 58, 237, " + alpha.toFixed(2) + ")"};      // 紫色越深越拥堵
            }

            function cellTitle(r, c) {                                                   // 格子悬浮说明
                const g = grid.value;                                                      // 地图
                if (!g) {
                    return "";
                }                                                     // 无
                if (g.blocked_grid[r][c]) {
                    return "(" + r + "," + c + ") blocked";
                }       // 障碍
                return "(" + r + "," + c + ") cost " + g.costs[r][c];                      // 代价
            }

            // ---------------- 训练
            function validate() {                                                        // 超参数校验
                if (p.episodes < 50 || p.episodes > 800) {
                    return false;
                }                  // 回合（课程要求 50~800）
                if (p.alpha <= 0 || p.alpha > 0.9) {
                    return false;
                }                        // 学习率
                if (p.gamma < 0.5 || p.gamma > 0.999) {
                    return false;
                }                     // 折扣
                if (p.epsilon < 0 || p.epsilon > 0.9) {
                    return false;
                }                     // 探索率
                if (p.hour < 0 || p.hour > 23) {
                    return false;
                }                            // 时刻
                return true;                                                               // 全部合法
            }

            async function train() {                                                    // 调用 /train
                if (!validate()) {
                    UI.toast(t("invalidParams"), "warn");
                    return;
                }          // 校验失败直接返回
                stopReplay();                                                             // 停掉旧动画
                busy.value = true;                                                        // 忙碌
                try {
                    const data = await UI.post("/api/engine/train", {                        // 请求
                        episodes: Number(p.episodes), alpha: Number(p.alpha),                   // 数值化
                        gamma: Number(p.gamma), epsilon: Number(p.epsilon),                     // 数值化
                        hour: Number(p.hour), injections: injectionPayload(),                    // 时刻与突发路况
                    });
                    result.value = data;                                                    // 保存结果
                    replanData.value = null;                                                 // 清上次重规划
                    pathCells.value = data.path.path;                                        // 展示路径
                    agentCell.value = data.path.path.length ? data.path.path[0] : null;       // 快递员回到起点
                    playIndex.value = 0;                                                     // 帧号归零
                    UI.toast(t("trainingDone"), "ok");                                        // 提示
                } catch (e) {                                                             // 失败
                    UI.toast(e.message, "error");                                             // 提示
                } finally {                                                               // 收尾
                    busy.value = false;                                                       // 解除忙碌
                }
            }

            // ---------------- 回放动画
            function stopReplay() {                                                     // 停止动画
                if (timer) {
                    clearInterval(timer);
                    timer = null;
                }                          // 清定时器
                playing.value = false;                                                     // 标记停止
            }

            function startReplay() {                                                    // 播放路径
                const path = pathCells.value;                                             // 当前路径
                if (!path || !path.length) {
                    UI.toast(t("noResult"), "warn");
                    return;
                }      // 无路径
                stopReplay();                                                             // 先停旧的
                playIndex.value = 0;                                                      // 从第 0 帧开始
                agentCell.value = path[0];                                                // 快递员归位
                playing.value = true;                                                     // 开始播放
                timer = setInterval(function () {                                          // 每 320ms 一帧
                    playIndex.value += 1;                                                   // 前进一帧
                    if (playIndex.value >= path.length) {                                    // 播放完
                        playIndex.value = path.length - 1;                                    // 停在最后一帧
                        agentCell.value = path[path.length - 1];                              // 快递员在终点
                        stopReplay();                                                         // 停止
                        UI.toast(t("replayDone"), "ok");                                       // 提示
                        return;                                                               // 结束
                    }
                    agentCell.value = path[playIndex.value];                                // 更新位置
                }, 320);                                                                  // 间隔
            }

            // ---------------- 突发拥堵注入后重新规划
            async function injectAndReplan() {                                          // 调用 /simulate
                if (!blocked.value.length && !slow.value.length) {                         // 没标记
                    UI.toast(t("injectHint"), "warn");                                      // 提示
                    return;                                                                 // 结束
                }
                simBusy.value = true;                                                     // 忙碌
                try {
                    const data = await UI.post("/api/engine/simulate", {                      // 请求
                        episodes: Number(p.episodes), alpha: Number(p.alpha),                    // 参数
                        gamma: Number(p.gamma), epsilon: Number(p.epsilon),                      // 参数
                        hour: Number(p.hour), injections: injectionPayload(),                    // 突发事件
                    });
                    replanData.value = data.replan;                                          // 保存重规划
                    if (data.replan && data.replan.rl_path && data.replan.rl_path.length) {   // 有新路径
                        pathCells.value = data.replan.rl_path;                                 // 换乘新路径
                        agentCell.value = data.replan.rl_path[0];                              // 快递员回起点
                        playIndex.value = 0;                                                   // 帧号归零
                    }
                    UI.toast(t("injectDone"), "ok");                                         // 提示
                } catch (e) {                                                             // 失败
                    UI.toast(e.message, "error");                                             // 提示
                } finally {                                                               // 收尾
                    simBusy.value = false;                                                    // 解除忙碌
                }
            }

            // ---------------- 策略页
            async function loadCongestion() {                                           // 拉 24 小时拥堵曲线
                try {
                    congestion.value = await UI.get("/api/engine/congestion");               // 请求
                } catch (e) { /* 静默失败，不阻塞主流程 */
                }
            }

            function policyStyle(r, c) {                                                // 策略热力图的透明度
                if (!result.value) {
                    return {};
                }                                          // 无结果
                const v = result.value.policy.norm[r][c];                                  // 归一化价值
                return {background: "rgba(34, 211, 166, " + (0.08 + v * 0.62).toFixed(2) + ")"};  // 青绿色越深价值越高
            }

            function policyArrow(r, c) {                                                // 策略箭头字符
                if (!result.value) {
                    return "";
                }                                          // 无结果
                return ARROW[result.value.policy.arrows[r][c]] || "";                       // 映射
            }

            function policyValue(r, c) {                                                // 策略价值（显示在格子里）
                if (!result.value) {
                    return "";
                }                                          // 无结果
                return Number(result.value.policy.values[r][c]).toFixed(1);                 // 一位小数
            }

            // ---------------- 对比页
            async function runCompare() {                                               // 调用 /compare
                if (!validate()) {
                    UI.toast(t("invalidParams"), "warn");
                    return;
                }          // 校验
                compareBusy.value = true;                                                 // 忙碌
                try {
                    const qs = "?hour=" + p.hour + "&episodes=" + p.episodes + "&alpha=" + p.alpha + "&gamma=" + p.gamma + "&epsilon=" + p.epsilon;  // 查询串
                    compareData.value = await UI.get("/api/engine/compare" + qs);             // 请求
                } catch (e) {                                                             // 失败
                    UI.toast(e.message, "error");                                             // 提示
                } finally {                                                               // 收尾
                    compareBusy.value = false;                                                // 解除忙碌
                }
            }

            function compareBars() {                                                    // 对比柱状图
                if (!compareData.value) {
                    return "";
                }                                     // 无数据
                const c = compareData.value;                                              // 简写
                return UI.barChart([                                                      // 画两组柱：代价与步数
                    {label: t("rlCost"), value: c.rl.cost, color: "var(--accent)"},          // RL 代价
                    {label: t("baseCost"), value: c.dijkstra.cost, color: "var(--accent-2)"},// 最优代价
                    {label: t("rlSteps"), value: c.rl.steps, color: "var(--accent)"},        // RL 步数
                    {label: t("baseSteps"), value: c.dijkstra.steps, color: "var(--accent-2)"},  // 最优步数
                ], {width: 660, height: 260});                                           // 尺寸
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 拉历史
                try {
                    history.value = await UI.get("/api/engine/history");                     // 请求
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteRecord(item) {                                          // 删除一条历史
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 删除
                    history.value.items = history.value.items.filter(function (x) {
                        return x.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                           // 修改密码
                if (pwdForm.new_password.length < 6) {                                     // 校验长度
                    UI.toast(t("newPassword"), "warn");                                     // 提示
                    return;                                                                 // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(data.token);                                                 // 更新令牌
                    pwdForm.old_password = "";                                               // 清空
                    pwdForm.new_password = "";                                               // 清空
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                           // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                           // 请求
                    users.value = data.users;                                                // 用户
                    userStats.value = data.stats;                                            // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function createUser() {                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                               // 弹窗
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                               // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {   // 确认
                                payload.username = box.querySelector("#cu-name").value;            // 用户名
                                payload.password = box.querySelector("#cu-pass").value;            // 密码
                                payload.display_name = box.querySelector("#cu-display").value;     // 显示名
                                payload.role = box.querySelector("#cu-role").value;                // 角色
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                               // 取消
                try {
                    await UI.post("/api/admin/users", payload);                              // 请求
                    UI.toast(t("userCreated"), "ok");                                        // 提示
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function toggleActive(u) {                                            // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function resetUserPassword(u) {                                       // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");        // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteUser(u) {                                              // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));          // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadAudit() {                                                // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }           // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function exportAudit() {                                              // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;                                                            // 地址
                    a.download = "audit.csv";                                                 // 文件名
                    a.click();                                                               // 触发下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadStats() {                                                // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                    // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            function actionBars() {                                                     // 动作分布图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            }

            // ---------------- 初始化 / 销毁
            onMounted(async function () {                                               // 页面挂载
                UI.onUnauthorized = handleUnauthorized;                                    // 注册 401 回调
                UI.setTheme(theme.value);                                                  // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                  // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                      // 拉元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                         // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#7c3aed");      // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#22d3a6");   // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));   // 淡底
                } catch (e) { /* 元信息失败不影响登录 */
                }
                if (UI.getToken()) {                                                       // 已有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验会话
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效则清掉
                }
            });
            onUnmounted(function () {
                stopReplay();
            });                                  // 卸载时清定时器

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,         // 基础
                p, result, busy, simBusy, injectMode, blocked, slow, replanData,            // 模拟器
                agentCell, playing, playIndex, pathCells,                                   // 动画
                congestion, compareData, compareBusy, history, users, userStats,            // 数据
                audit, stats, pwdForm, feedback,                                            // 管理 / 设置
                navGroups, pageTitle, isAdmin, grid, pathSet, rewardLabels, gapText,        // 计算属性
                metricCards, congestionBars,                                                // 派生数据
                toggleLang, toggleTheme, go, initials, localText,                           // 工具
                submitAuth, afterLogin, logout,                                             // 认证
                isBlocked, isSlow, toggleCell, clearInjections, cellStyle, cellTitle,        // 地图
                train, startReplay, stopReplay, injectAndReplan,                            // 训练 / 回放
                loadCongestion, policyStyle, policyArrow, policyValue,                      // 策略
                runCompare, compareBars,                                                    // 对比
                loadHistory, deleteRecord,                                                  // 历史
                updatePassword, submitFeedback,                                             // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,          // 管理
                loadAudit, exportAudit, loadStats, actionBars,                              // 管理
            };                                                                           // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">RL</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 26</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('simSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('modelSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('exactNote') }}</span></div></div>
      </div>
      <div class="tag-list mt-24">
        <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ lang === 'zh' ? m.zh : m.en }}</span>
      </div>
    </div>
    <div class="small faint">{{ meta.name_en }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
  </div>
  <div class="auth-form">
    <div class="auth-box">
      <div class="between">
        <div class="seg">
          <button :class="{ on: authMode === 'login' }" @click="authMode = 'login'">{{ t('signIn') }}</button>
          <button :class="{ on: authMode === 'register' }" @click="authMode = 'register'">{{ t('signUp') }}</button>
        </div>
        <button class="icon-btn" @click="toggleLang">{{ lang === 'en' ? '中' : 'EN' }}</button>
      </div>
      <h2 class="mt-16">{{ authMode === 'login' ? t('welcomeBack') : t('createAccount') }}</h2>
      <p class="sub">{{ authMode === 'login' ? t('authSub') : t('guestNote') }}</p>
      <form @submit.prevent="submitAuth">
        <div class="field" v-if="authMode === 'register'">
          <label class="label">{{ t('displayName') }}</label>
          <input class="input" v-model="authForm.display_name" autocomplete="name" />
        </div>
        <div class="field">
          <label class="label">{{ t('username') }}</label>
          <input class="input" v-model="authForm.username" autocomplete="username" required />
        </div>
        <div class="field">
          <label class="label">{{ t('password') }}</label>
          <input class="input" type="password" v-model="authForm.password" autocomplete="current-password" required />
        </div>
        <button class="btn primary block" type="submit" :disabled="authBusy">{{ authBusy ? t('pleaseWait') : (authMode === 'login' ? t('signIn') : t('signUp')) }}</button>
      </form>
      <div class="auth-demo">
        <div class="bold small">{{ t('demoAccounts') }}</div>
        <div class="mono">{{ t('demoHint') }}</div>
      </div>
      <div class="auth-switch">
        {{ authMode === 'login' ? t('noAccount') : t('haveAccount') }}
        <a href="#" @click.prevent="authMode = authMode === 'login' ? 'register' : 'login'">{{ authMode === 'login' ? t('signUp') : t('signIn') }}</a>
      </div>
    </div>
  </div>
</div>

<div class="shell" v-else>
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-mark">RL</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 26 · Q-Learning</div>
      </div>
    </div>
    <div class="nav-group" v-for="group in navGroups" :key="group.label">
      <div class="nav-label">{{ group.label }}</div>
      <div class="nav-item" v-for="item in group.items" :key="item.id" :class="{ active: page === item.id }" @click="go(item.id)">
        <span class="ico">{{ item.icon }}</span><span>{{ t(item.key) }}</span>
      </div>
    </div>
    <div class="nav-spacer"></div>
    <div class="sidebar-foot">
      <div class="row">
        <div class="user-avatar">{{ initials(user.display_name) }}</div>
        <div style="min-width:0">
          <div class="small bold" style="overflow:hidden;text-overflow:ellipsis">{{ user.display_name }}</div>
          <div class="tiny faint">{{ user.role === 'admin' ? t('adminRole') : t('userRole') }}</div>
        </div>
      </div>
      <div class="row mt-8">
        <button class="btn sm ghost" @click="toggleLang">{{ lang === 'en' ? '中文' : 'EN' }}</button>
        <button class="btn sm ghost" @click="toggleTheme">{{ theme === 'dark' ? '☀' : '☾' }}</button>
        <button class="btn sm ghost" @click="logout">{{ t('signOut') }}</button>
      </div>
    </div>
  </aside>

  <div class="main">
    <header class="topbar">
      <div>
        <h1>{{ pageTitle }}</h1>
        <div class="sub">{{ localText(meta.tagline_en, meta.tagline_zh) }}</div>
      </div>
      <div class="topbar-spacer"></div>
      <span class="chip accent"><span class="dot"></span>{{ t('online') }}</span>
      <span class="chip">{{ t('port') }} {{ meta.port }}</span>
      <span class="chip">{{ t('welcomeUser') }} {{ user.username }}</span>
    </header>

    <main class="content">
      <!-- ================= 模拟器 ================= -->
      <section v-if="page === 'sim'" class="fade-in">
        <div class="page-head"><h2>{{ t('simTitle') }}</h2><p>{{ t('simSub') }}</p></div>

        <div class="card mb-16">
          <div class="card-head"><div class="card-title">{{ t('hyper') }}</div><div class="spacer"></div>
            <span class="chip accent">{{ t('injectHint') }}</span>
          </div>
          <div class="param-grid">
            <div class="field">
              <label class="label">{{ t('episodes') }} · {{ p.episodes }}</label>
              <input class="input" type="number" min="50" max="800" step="10" v-model.number="p.episodes" @keyup.enter="train" />
              <input class="range" type="range" min="50" max="800" step="10" v-model.number="p.episodes" />
            </div>
            <div class="field">
              <label class="label">{{ t('alpha') }} · {{ p.alpha }}</label>
              <input class="input" type="number" min="0.01" max="0.9" step="0.01" v-model.number="p.alpha" @keyup.enter="train" />
              <input class="range" type="range" min="0.01" max="0.9" step="0.01" v-model.number="p.alpha" />
            </div>
            <div class="field">
              <label class="label">{{ t('gamma') }} · {{ p.gamma }}</label>
              <input class="input" type="number" min="0.5" max="0.999" step="0.005" v-model.number="p.gamma" @keyup.enter="train" />
              <input class="range" type="range" min="0.5" max="0.999" step="0.005" v-model.number="p.gamma" />
            </div>
            <div class="field">
              <label class="label">{{ t('epsilon') }} · {{ p.epsilon }}</label>
              <input class="input" type="number" min="0" max="0.9" step="0.01" v-model.number="p.epsilon" @keyup.enter="train" />
              <input class="range" type="range" min="0" max="0.9" step="0.01" v-model.number="p.epsilon" />
            </div>
            <div class="field">
              <label class="label">{{ t('hour') }} · {{ p.hour }}:00</label>
              <input class="input" type="number" min="0" max="23" step="1" v-model.number="p.hour" @keyup.enter="train" />
              <input class="range" type="range" min="0" max="23" step="1" v-model.number="p.hour" />
            </div>
            <div class="field">
              <label class="label">{{ t('injectMode') }}</label>
              <div class="seg">
                <button :class="{ on: injectMode === 'slow' }" @click="injectMode = 'slow'">{{ t('modeSlow') }}</button>
                <button :class="{ on: injectMode === 'blocked' }" @click="injectMode = 'blocked'">{{ t('modeBlocked') }}</button>
              </div>
            </div>
          </div>
          <div class="row wrap mt-8">
            <button class="btn primary" @click="train" :disabled="busy">{{ busy ? t('training') : t('train') }}</button>
            <button class="btn" @click="injectAndReplan" :disabled="simBusy || (!blocked.length && !slow.length)">{{ simBusy ? t('pleaseWait') : t('injectNow') }}</button>
            <button class="btn ghost" @click="clearInjections">{{ t('resetInjection') }}</button>
            <span class="small faint">{{ blocked.length + slow.length }} marked</span>
          </div>
        </div>

        <div class="grid side">
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('gridTitle') }}</div><div class="spacer"></div>
              <span class="chip">{{ p.hour }}:00</span>
            </div>
            <div v-if="!grid" class="empty">
              <div class="big">◈</div>
              <div class="bold">{{ t('noResult') }}</div>
              <div class="small">{{ t('noResultHint') }}</div>
            </div>
            <div v-else class="grid-wrap">
              <div class="city-grid" role="grid" :aria-label="t('gridAria')">
                <div class="cell" v-for="cell in grid.rows * grid.cols" :key="cell"
                     :style="cellStyle(Math.floor((cell - 1) / grid.cols), (cell - 1) % grid.cols)"
                     :class="{
                       blocked: grid.blocked_grid[Math.floor((cell - 1) / grid.cols)][(cell - 1) % grid.cols],
                       path: pathSet[Math.floor((cell - 1) / grid.cols) + ',' + ((cell - 1) % grid.cols)],
                       start: (cell - 1) === 0,
                       goal: (cell - 1) === grid.rows * grid.cols - 1,
                       agent: agentCell && agentCell[0] === Math.floor((cell - 1) / grid.cols) && agentCell[1] === ((cell - 1) % grid.cols),
                       slow: isSlow(Math.floor((cell - 1) / grid.cols), (cell - 1) % grid.cols)
                     }"
                     :title="cellTitle(Math.floor((cell - 1) / grid.cols), (cell - 1) % grid.cols)"
                     @click="toggleCell(Math.floor((cell - 1) / grid.cols), (cell - 1) % grid.cols)">
                  <span class="cell-label" v-if="(cell - 1) === 0">S</span>
                  <span class="cell-label" v-if="(cell - 1) === grid.rows * grid.cols - 1">G</span>
                  <span class="agent-dot" v-if="agentCell && agentCell[0] === Math.floor((cell - 1) / grid.cols) && agentCell[1] === ((cell - 1) % grid.cols)"></span>
                </div>
              </div>
              <div class="legend">
                <span><i class="sw free"></i>{{ t('legendFree') }}</span>
                <span><i class="sw jam"></i>{{ t('legendJam') }}</span>
                <span><i class="sw blocked"></i>{{ t('legendBlocked') }}</span>
                <span><i class="sw path"></i>{{ t('legendPath') }}</span>
              </div>
              <div class="row wrap mt-12">
                <button class="btn" @click="startReplay" :disabled="playing || !pathCells.length">{{ t('replay') }}</button>
                <button class="btn ghost" @click="stopReplay" :disabled="!playing">{{ t('stopReplay') }}</button>
                <span class="chip">{{ t('step') }} {{ playIndex + 1 }} / {{ pathCells.length }}</span>
              </div>
            </div>
          </div>

          <div class="col">
            <div class="stat-grid" v-if="result">
              <div class="stat" v-for="m in metricCards" :key="m.key">
                <div class="k">{{ t(m.key) }}</div>
                <div class="v" :class="m.tone">{{ m.value }}</div>
              </div>
            </div>
            <div class="card" v-if="result">
              <div class="card-title mb-8">{{ t('summary') }}</div>
              <p class="small muted">{{ lang === 'zh' ? result.summary_zh : result.summary_en }}</p>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('baseline') }}</div>
              <div class="kv">
                <dt>{{ t('baseSteps') }}</dt><dd>{{ result.baseline.steps }}</dd>
                <dt>{{ t('metricBase') }}</dt><dd>{{ result.baseline.cost }}</dd>
                <dt>{{ t('visited') }}</dt><dd>{{ result.baseline.visited }}</dd>
              </div>
            </div>
            <div class="card" v-if="replanData">
              <div class="card-title mb-8">{{ t('replan') }}</div>
              <div class="kv">
                <dt>{{ t('rlCost') }}</dt><dd>{{ replanData.rl_cost }}</dd>
                <dt>{{ t('baseCost') }}</dt><dd>{{ replanData.dijkstra_cost }}</dd>
                <dt>{{ t('extraCost') }}</dt><dd>{{ replanData.extra_cost === null ? '—' : replanData.extra_cost }}</dd>
              </div>
              <p class="small muted mt-8">{{ lang === 'zh' ? replanData.note_zh : replanData.note_en }}</p>
            </div>
          </div>
        </div>

        <div class="card mt-16" v-if="result">
          <div class="card-head"><div class="card-title">{{ t('curveTitle') }}</div><div class="spacer"></div>
            <span class="chip">{{ result.episodes }} episodes</span>
          </div>
          <div v-html="UI.lineChart(result.reward_curve, { labels: rewardLabels, width: 900, height: 240 })"></div>
        </div>
      </section>

      <!-- ================= 策略与拥堵 ================= -->
      <section v-if="page === 'policy'" class="fade-in">
        <div class="page-head"><h2>{{ t('policyTitle') }}</h2><p>{{ t('policySub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div v-if="!result" class="empty"><div class="big">▦</div><div class="bold">{{ t('noResult') }}</div><div class="small">{{ t('noResultHint') }}</div></div>
            <div v-else class="policy-grid" :aria-label="t('policyAria')">
              <div class="cell" v-for="cell in 100" :key="cell" :style="policyStyle(Math.floor((cell - 1) / 10), (cell - 1) % 10)">
                <span class="arrow">{{ policyArrow(Math.floor((cell - 1) / 10), (cell - 1) % 10) }}</span>
                <span class="value">{{ policyValue(Math.floor((cell - 1) / 10), (cell - 1) % 10) }}</span>
              </div>
            </div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('costModel') }}</div>
              <p class="small muted">{{ t('modelSub') }}</p>
              <div class="kv mt-12" v-if="congestion">
                <dt>{{ t('r2') }}</dt><dd>{{ congestion.r2 }}</dd>
                <dt>{{ t('samples') }}</dt><dd>{{ congestion.samples }}</dd>
                <dt>{{ t('coefAm') }}</dt><dd>{{ congestion.coefficients.am }}</dd>
                <dt>{{ t('coefPm') }}</dt><dd>{{ congestion.coefficients.pm }}</dd>
                <dt>{{ t('coefCentrality') }}</dt><dd>{{ congestion.coefficients.centrality }}</dd>
                <dt>{{ t('intercept') }}</dt><dd>{{ congestion.coefficients.intercept }}</dd>
              </div>
              <p class="tiny faint mt-8">{{ t('coefNote') }}</p>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('curve24') }}</div>
              <div v-html="UI.barChart(congestionBars, { width: 620, height: 230 })" v-if="congestionBars.length"></div>
              <div class="small faint" v-else>{{ t('noData') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 对比 ================= -->
      <section v-if="page === 'compare'" class="fade-in">
        <div class="page-head"><h2>{{ t('compareTitle') }}</h2><p>{{ t('compareSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <span class="chip">{{ t('hour') }} {{ p.hour }}:00</span>
            <span class="chip">{{ t('episodes') }} {{ p.episodes }}</span>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="runCompare" :disabled="compareBusy">{{ compareBusy ? t('pleaseWait') : t('compareRun') }}</button>
          </div>
        </div>
        <div class="card" v-if="compareData">
          <div class="grid cols-4 mb-16">
            <div class="stat"><div class="k">{{ t('rlCost') }}</div><div class="v">{{ compareData.rl.cost }}</div></div>
            <div class="stat"><div class="k">{{ t('baseCost') }}</div><div class="v">{{ compareData.dijkstra.cost }}</div></div>
            <div class="stat"><div class="k">{{ t('searched') }}</div><div class="v">{{ compareData.rl.states_learned }}</div></div>
            <div class="stat"><div class="k">{{ t('visited') }}</div><div class="v">{{ compareData.dijkstra.visited }}</div></div>
          </div>
          <div v-html="compareBars()"></div>
          <div class="row mt-12">
            <span class="chip ok">{{ t('winner') }}: {{ compareData.winner === 'rl' ? 'Q-Learning' : 'Dijkstra' }}</span>
            <span class="small faint">{{ lang === 'zh' ? compareData.note_zh : compareData.note_en }}</span>
          </div>
        </div>
        <div class="card" v-else>
          <div class="empty"><div class="big">⇄</div><div class="bold">{{ t('noData') }}</div><div class="small">{{ t('exactNote') }}</div></div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.items.length">
            <div class="big">◷</div><div class="bold">{{ t('noHistory') }}</div>
            <button class="btn primary mt-12" @click="go('sim')">{{ t('navSim') }}</button>
          </div>
          <div class="timeline" v-else>
            <div class="tl-item" v-for="h in history.items" :key="h.kind + '-' + h.id">
              <div class="between">
                <div class="t">{{ UI.fmtDate(h.at) }} · {{ lang === 'zh' ? h.title_zh : h.title_en }}</div>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
              </div>
              <div class="c">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 设置 ================= -->
      <section v-if="page === 'settings'" class="fade-in">
        <div class="page-head"><h2>{{ t('settingsTitle') }}</h2><p>{{ t('settingsSub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('account') }}</div>
            <div class="kv mb-16">
              <dt>{{ t('username') }}</dt><dd class="mono">{{ user.username }}</dd>
              <dt>{{ t('displayName') }}</dt><dd>{{ user.display_name }}</dd>
              <dt>{{ t('role') }}</dt><dd>{{ user.role === 'admin' ? t('adminRole') : t('userRole') }}</dd>
              <dt>{{ t('createdAt') }}</dt><dd>{{ user.created_at }}</dd>
            </div>
            <div class="field"><label class="label">{{ t('oldPassword') }}</label><input class="input" type="password" v-model="pwdForm.old_password" /></div>
            <div class="field"><label class="label">{{ t('newPassword') }}</label><input class="input" type="password" v-model="pwdForm.new_password" /></div>
            <button class="btn primary" @click="updatePassword">{{ t('updatePassword') }}</button>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('preferences') }}</div>
            <div class="between mb-16">
              <span class="small muted">{{ t('language') }}</span>
              <div class="seg"><button :class="{ on: lang === 'en' }" @click="lang !== 'en' && toggleLang()">English</button><button :class="{ on: lang === 'zh' }" @click="lang !== 'zh' && toggleLang()">中文</button></div>
            </div>
            <div class="between mb-16">
              <span class="small muted">{{ t('theme') }}</span>
              <div class="seg"><button :class="{ on: theme === 'dark' }" @click="theme !== 'dark' && toggleTheme()">{{ t('dark') }}</button><button :class="{ on: theme === 'light' }" @click="theme !== 'light' && toggleTheme()">{{ t('light') }}</button></div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('feedback') }}</div>
            <div class="row mb-8">
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n" :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '18px' }">★</button>
            </div>
            <textarea class="textarea" v-model="feedback.comment" :placeholder="t('comment')"></textarea>
            <button class="btn mt-12" @click="submitFeedback">{{ t('submitFeedback') }}</button>
          </div>
        </div>
        <div class="card mt-16">
          <div class="card-title mb-8">{{ t('methodTitle') }}</div>
          <div class="tag-list">
            <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ lang === 'zh' ? m.zh : m.en }}</span>
          </div>
          <div class="divider"></div>
          <div class="small faint">{{ t('about') }}: {{ localText(meta.name_en, meta.name_zh) }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
        </div>
      </section>

      <!-- ================= 管理：用户 ================= -->
      <section v-if="page === 'users' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminUsers') }}</h2><p>{{ t('adminUsersSub') }}</p></div>
        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('totalUsers') }}</div><div class="v">{{ userStats.total || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('admins') }}</div><div class="v">{{ userStats.admins || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('activeUsers') }}</div><div class="v">{{ userStats.active || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('todayNew') }}</div><div class="v">{{ userStats.today_new || 0 }}</div></div>
        </div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ t('navUsers') }}</div>
            <button class="btn primary sm" @click="createUser">{{ t('createUser') }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('user') }}</th><th>{{ t('role') }}</th><th>{{ t('active') }}</th><th>{{ t('createdAt') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="u in users" :key="u.id">
                <td><div class="user-cell"><div class="user-avatar">{{ initials(u.display_name) }}</div><div><div class="bold">{{ u.display_name }}</div><div class="tiny faint mono">{{ u.username }}</div></div></div></td>
                <td><span class="chip" :class="u.role === 'admin' ? 'accent' : ''">{{ u.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="u.active ? 'ok' : 'danger'">{{ u.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ u.created_at }}</td>
                <td class="right"><div class="actions">
                  <button class="btn sm ghost" @click="toggleActive(u)">{{ u.active ? t('inactive') : t('active') }}</button>
                  <button class="btn sm ghost" @click="resetUserPassword(u)">{{ t('resetPwd') }}</button>
                  <button class="btn sm danger" @click="deleteUser(u)">{{ t('deleteUser') }}</button>
                </div></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 管理：审计 ================= -->
      <section v-if="page === 'audit' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminAudit') }}</h2><p>{{ t('adminAuditSub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ audit.length }} {{ t('auditEvents') }}</div>
            <button class="btn sm" @click="exportAudit">{{ t('exportCsv') }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('user') }}</th><th>{{ t('action') }}</th><th>{{ t('detail') }}</th></tr></thead>
            <tbody>
              <tr v-for="a in audit" :key="a.id">
                <td class="small faint nowrap">{{ a.ts }}</td>
                <td class="mono small">{{ a.username }}</td>
                <td><span class="chip">{{ a.action }}</span></td>
                <td class="small muted" style="word-break:break-word">{{ a.detail }}</td>
              </tr>
              <tr v-if="!audit.length"><td colspan="4" class="center faint" style="padding:28px">{{ t('noAudit') }}</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 管理：统计 ================= -->
      <section v-if="page === 'stats' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminStats') }}</h2><p>{{ t('adminStatsSub') }}</p></div>
        <div class="grid cols-4 mb-16" v-if="stats">
          <div class="stat"><div class="k">{{ t('totalUsers') }}</div><div class="v">{{ stats.users.total }}</div><div class="d">{{ t('activeUsers') }} {{ stats.users.active }}</div></div>
          <div class="stat"><div class="k">{{ t('totalRecords') }}</div><div class="v">{{ stats.records.total }}</div></div>
          <div class="stat"><div class="k">{{ t('auditEvents') }}</div><div class="v">{{ stats.audit.total }}</div><div class="d">{{ t('todayEvents') }} {{ stats.audit.today }}</div></div>
          <div class="stat"><div class="k">{{ t('uptime') }}</div><div class="v">{{ Math.floor(stats.uptime / 60) }}m</div><div class="d">{{ meta.port }}</div></div>
        </div>
        <div class="card" v-if="stats">
          <div class="card-title mb-8">{{ t('actionsDist') }}</div>
          <div v-html="actionBars()"></div>
        </div>
      </section>
    </main>
  </div>
</div>
`,
    });                                                                            // 应用配置结束

    app.mount("#app");                                                             // 挂载到 #app
})();                                                                             // IIFE 结束
