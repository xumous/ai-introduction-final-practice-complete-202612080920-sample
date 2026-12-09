// app.js —— “金融欺诈检测与预警智能体”前端单页应用（Vue 3 全局构建，零打包、离线运行）。
//
// 页面结构：
// 1. 登录 / 注册（默认英文，可切换中文）；
// 2. 预警队列：KPI 卡 + 待处理预警列表 + 状态流转 + 一键生成报告；
// 3. 交易流水：筛选 / 搜索 / 排序 + 详情弹窗（特征贡献、命中规则、客群画像）；
// 4. 数据洞察：模型权重、混淆矩阵、金额-时段散点、风险分布、类别与分群；
// 5. 历史、设置、管理端（用户 / 审计 / 统计）。
//
// 设计原则：风控界面最重要的不是“好看”，而是“证据密度”——
// 每个分数旁边都必须能看到它是怎么算出来的（权重、规则、z 分数、同群对比）。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                 // 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navQueue: "Alert queue",
            navTxns: "Transactions",
            navAnalytics: "Analytics",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "System stats",
            overviewTitle: "Fraud watch",
            overviewSub: "Model probability, rule hits and z-scores are fused into one risk score. Investigate from the queue, not from the spreadsheet.",
            kpiTotal: "Transactions",
            kpiFlagged: "High risk",
            kpiAmount: "Total amount",
            kpiAvgRisk: "Average risk",
            kpiOpenAlerts: "Open alerts",
            kpiZ: "Z-score outliers",
            queueTitle: "Priority queue",
            queueSub: "Only transactions above 0.60 risk enter the queue. Status changes are persisted locally.",
            statusOpen: "Open",
            statusInvestigating: "Investigating",
            statusClosed: "Closed",
            markOpen: "Reopen",
            markInvestigating: "Investigating",
            markClosed: "Close",
            txnTitle: "Transaction ledger",
            txnSub: "Filter by risk level, merchant category or search for an id.",
            search: "Search id / category",
            filterLevel: "Risk level",
            filterCategory: "Category",
            allLevels: "All levels",
            allCategories: "All categories",
            reset: "Reset",
            amount: "Amount",
            time: "Time",
            category: "Category",
            distance: "Distance",
            deviceAge: "Device age",
            failed: "Failures",
            risk: "Risk",
            level: "Level",
            action: "Action",
            view: "Inspect",
            emptyTxns: "No transaction matches these filters.",
            detailTitle: "Transaction detail",
            modelScore: "Model probability",
            ruleScore: "Rule score",
            zScore: "Amount z-score",
            contributions: "Feature contributions",
            contributing: "Weight × value",
            rules: "Rules triggered",
            noRules: "No rule triggered",
            cluster: "Behavioural cluster",
            customers: "transactions",
            nightShare: "night share",
            fraudShare: "fraud share",
            report: "Investigation report",
            genReport: "Generate report",
            generating: "Generating…",
            copy: "Copy",
            download: "Download",
            close: "Close",
            alertTitle: "Alert",
            note: "Investigator note",
            saveNote: "Save note",
            noteSaved: "Note saved",
            analyticsTitle: "Model and data insights",
            analyticsSub: "Everything the risk score is made of, including what it gets wrong.",
            modelTitle: "Logistic regression",
            weightsTitle: "Learned weights",
            accuracy: "Accuracy",
            precision: "Precision",
            recall: "Recall",
            f1: "F1",
            confusion: "Confusion matrix",
            legit: "Legit",
            fraud: "Fraud",
            riskDist: "Risk distribution",
            scatterTitle: "Amount vs hour",
            scatterHint: "Each dot is a transaction; red dots are critical, amber high, blue medium, green low.",
            clusterTitle: "K-Means clusters (k = 4)",
            categoryTitle: "Merchant categories",
            silhouette: "Silhouette",
            alertsByStatus: "Alerts by status",
            bias: "Bias",
            historyTitle: "History",
            historySub: "Detections and reports you generated are stored for this account.",
            detections: "Detections",
            reports: "Reports",
            noHistory: "Nothing here yet.",
            delete: "Delete",
            deleted: "Deleted",
            saved: "Saved",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and feedback.",
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            methodTitle: "AI methods used",
            about: "About this build",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Analyst",
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",
            auditAction: "Action",
            detailLabel: "Detail",
            noAudit: "No events.",
            adminStats: "System analytics",
            adminStatsSub: "Usage, accounts and recent activity.",
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",
            authTitle: "Catch the odd transaction before the money leaves.",
            authSub: "Seven interpretable features, one transparent logistic regression, six hard rules and a z-score test — fused into a score a human can defend to an auditor.",
            authPoint1: "Logistic regression with visible weights",
            authPoint2: "Rule engine + z-score second opinion",
            authPoint3: "K-Means clusters explain who this transaction looks like",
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
            guestNote: "Sign in to keep your history",
            createdAt: "Created",
            welcomeUser: "Signed in as",
            confidenceNote: "Risk = 0.5 × model + 0.2 × z-score + 0.3 × rules.",
            flaggedNote: "Synthetic data, 10 fraudulent transactions out of 120.",
            reportFor: "Report for",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navQueue: "预警队列",
            navTxns: "交易流水",
            navAnalytics: "数据洞察",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "系统统计",
            overviewTitle: "欺诈监控台",
            overviewSub: "模型概率、规则命中与 Z 分数融合成单一风险分。调查从队列开始，而不是从表格的第一行开始。",
            kpiTotal: "交易总数",
            kpiFlagged: "高风险",
            kpiAmount: "交易总额",
            kpiAvgRisk: "平均风险",
            kpiOpenAlerts: "待处理预警",
            kpiZ: "Z 分数异常",
            queueTitle: "优先级队列",
            queueSub: "风险 ≥ 0.60 的交易才会进入队列；状态修改会持久化到本地。",
            statusOpen: "待处理",
            statusInvestigating: "调查中",
            statusClosed: "已结案",
            markOpen: "重新打开",
            markInvestigating: "标记调查中",
            markClosed: "结案",
            txnTitle: "交易流水",
            txnSub: "按风险等级、商户类别筛选，或直接搜索交易号。",
            search: "搜索交易号 / 类别",
            filterLevel: "风险等级",
            filterCategory: "商户类别",
            allLevels: "全部等级",
            allCategories: "全部类别",
            reset: "重置",
            amount: "金额",
            time: "时间",
            category: "类别",
            distance: "距离",
            deviceAge: "设备天数",
            failed: "失败次数",
            risk: "风险",
            level: "等级",
            action: "操作",
            view: "查看",
            emptyTxns: "没有符合条件的交易。",
            detailTitle: "交易详情",
            modelScore: "模型概率",
            ruleScore: "规则得分",
            zScore: "金额 Z 分数",
            contributions: "特征贡献",
            contributing: "权重 × 取值",
            rules: "命中规则",
            noRules: "没有命中规则",
            cluster: "行为分群",
            customers: "笔",
            nightShare: "夜间占比",
            fraudShare: "欺诈占比",
            report: "调查报告",
            genReport: "生成调查报告",
            generating: "生成中…",
            copy: "复制",
            download: "下载",
            close: "关闭",
            alertTitle: "预警",
            note: "调查备注",
            saveNote: "保存备注",
            noteSaved: "备注已保存",
            analyticsTitle: "模型与数据洞察",
            analyticsSub: "风险分的全部来源，包括它犯错的地方。",
            modelTitle: "逻辑回归",
            weightsTitle: "学到的权重",
            accuracy: "准确率",
            precision: "精确率",
            recall: "召回率",
            f1: "F1",
            confusion: "混淆矩阵",
            legit: "正常",
            fraud: "欺诈",
            riskDist: "风险分布",
            scatterTitle: "金额 - 时段散点",
            scatterHint: "每个点是一笔交易：红色极高、橙色高、蓝色中、绿色低。",
            clusterTitle: "K-Means 分群（k = 4）",
            categoryTitle: "商户类别",
            silhouette: "轮廓系数",
            alertsByStatus: "预警状态分布",
            bias: "偏置",
            historyTitle: "历史记录",
            historySub: "你做过的检测与生成的报告都会保存在当前账号下。",
            detections: "检测记录",
            reports: "调查报告",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            saved: "已保存",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与反馈。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已被强制下线。",
            feedback: "体验反馈",
            rating: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "风控分析员",
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",
            exportCsv: "导出 CSV",
            auditAction: "动作",
            detailLabel: "详情",
            noAudit: "暂无事件。",
            adminStats: "系统统计",
            adminStatsSub: "使用情况、账号与近期活跃度。",
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",
            authTitle: "在资金转走之前，抓住那笔异常交易。",
            authSub: "7 个可解释特征、1 个透明的逻辑回归、6 条硬规则和 1 个 Z 检验，融合成调查员敢拿去和审计解释的风险分。",
            authPoint1: "权重可见的逻辑回归",
            authPoint2: "规则引擎 + Z 分数双重把关",
            authPoint3: "K-Means 分群解释“这笔交易像谁”",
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
            guestNote: "登录后可保存历史",
            createdAt: "创建于",
            welcomeUser: "当前登录",
            confidenceNote: "风险分 = 0.5 × 模型 + 0.2 × Z 分数 + 0.3 × 规则。",
            flaggedNote: "合成数据：120 笔交易中有 10 笔欺诈。",
            reportFor: "报告对象",
        },
    };                                                                             // 字典结束

    const LEVEL_COLOR = {critical: "danger", high: "warn", medium: "accent", low: "ok"};  // 等级 -> 徽章样式

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ------------------------------ 基础状态
            const meta = ref({
                name_en: "Fraud Detection Agent", name_zh: "金融欺诈检测与预警",
                tagline_en: "", tagline_zh: "", methods: [], port: 17846, version: "1.0.0"
            });  // 元信息兜底
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("queue");                                                  // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证忙碌

            // ------------------------------ 业务状态
            const stats = ref(null);                                                    // 统计与图表数据
            const alerts = ref([]);                                                     // 预警队列
            const alertCounts = ref({open: 0, investigating: 0, closed: 0});           // 状态计数
            const txns = ref([]);                                                       // 交易列表
            const searching = ref(false);                                               // 查询中
            const filters = reactive({q: "", level: "", category: ""});                // 筛选条件
            const detail = ref(null);                                                   // 当前交易详情（含 detection / cluster）
            const busy = ref(false);                                                    // 详情 / 报告生成中

            // ------------------------------ 历史 / 管理状态
            const history = ref({detections: [], reports: [], guest: true});            // 历史
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                   // 用户统计
            const audit = ref([]);                                                      // 审计
            const sysStats = ref(null);                                                 // 系统统计
            const pwdForm = reactive({old_password: "", new_password: ""});             // 改密
            const feedback = reactive({rating: 5, comment: ""});                        // 反馈

            // ------------------------------ 工具
            const t = function (key) {                                                   // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;           // 三级回退
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? zh : en;
            };  // 二选一文本
            const initials = function (name) {
                return UI.initials(name);
            };               // 头像首字母
            const money = function (value) {                                              // 金额格式
                return UI.fmt(value, 2);                                                    // 千分位两位小数
            };
            const pct = function (value) {
                return UI.pct(value, 0);
            };                     // 百分比

            // ------------------------------ 计算属性
            const pageTitle = computed(function () {                                       // 顶栏标题
                const map = {
                    queue: "overviewTitle", txns: "txnTitle", analytics: "analyticsTitle",
                    history: "historyTitle", settings: "settingsTitle",
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };  // 页面 -> 键
                return t(map[page.value] || "overviewTitle");                                // 返回文案
            });
            const isAdmin = computed(function () {                                          // 是否管理员
                return !!user.value && user.value.role === "admin";                           // 角色判断
            });
            const navGroups = computed(function () {                                        // 导航分组
                const groups = [{
                    label: t("navQueue"), items: [
                        {id: "queue", icon: "⚠", key: "navQueue"},
                        {id: "txns", icon: "≡", key: "navTxns"},
                        {id: "analytics", icon: "◔", key: "navAnalytics"},
                        {id: "history", icon: "◷", key: "navHistory"},
                    ]
                }];                                                                          // 第一组
                if (isAdmin.value) {                                                           // 管理组
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◈", key: "navStats"},
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                                  // 返回
            });
            const categories = computed(function () {                                        // 类别下拉选项
                if (!stats.value) {
                    return [];
                }                                                // 无数据
                return stats.value.categories;                                                   // 返回
            });
            const weightBars = computed(function () {                                         // 权重条形图（按绝对值排序）
                if (!stats.value) {
                    return [];
                }                                                 // 无数据
                const list = stats.value.model.weights.slice();                                   // 复制
                const max = Math.max.apply(null, list.map(function (w) {
                    return Math.abs(w.weight);
                })) || 1;  // 最大绝对值
                list.sort(function (a, b) {
                    return Math.abs(b.weight) - Math.abs(a.weight);
                });   // 从大到小
                return list.map(function (w) {                                                    // 转成展示结构
                    return {
                        key: w.key, en: w.en, zh: w.zh, weight: w.weight, width: Math.abs(w.weight) / max * 100,
                        positive: w.weight >= 0
                    };                                              // 正负号用于配色
                });
            });
            const riskChart = computed(function () {                                            // 风险分布柱状图
                if (!stats.value) {
                    return "";
                }                                                    // 无数据
                return UI.barChart(stats.value.risk_buckets, {width: 640, height: 200});           // 画图
            });
            const scatterChart = computed(function () {                                           // 金额-时段散点
                if (!stats.value) {
                    return "";
                }                                                     // 无数据
                return UI.scatter(stats.value.scatter, {width: 660, height: 280});                  // 画图
            });
            const categoryChart = computed(function () {                                            // 类别交易量
                if (!stats.value) {
                    return "";
                }                                                      // 无数据
                const items = stats.value.categories.map(function (c) {
                    return {label: c.en, value: c.count};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 220});                                // 画图
            });
            const confusionChart = computed(function () {                                            // 混淆矩阵热力图
                if (!stats.value) {
                    return "";
                }                                                        // 无数据
                return UI.heatmap(stats.value.model.confusion.matrix, {cell: 64, labels: [t("legit"), t("fraud")]});  // 画图
            });

            // ------------------------------ 通用方法
            function toggleLang() {                                                                   // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                                         // 取反
                UI.setLang(lang.value);                                                                 // 保存
                document.documentElement.setAttribute("lang", lang.value);                               // 更新 html lang
            }

            function toggleTheme() {                                                                  // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                                 // 取反
                UI.setTheme(theme.value);                                                                // 应用
            }

            function go(target) {                                                                      // 页面跳转
                page.value = target;                                                                     // 设置
                if (target === "queue") {
                    loadAlerts();
                }                                                 // 队列
                if (target === "txns") {
                    loadTransactions();
                }                                            // 流水
                if (target === "analytics") {
                    loadStats();
                }                                              // 洞察
                if (target === "history") {
                    loadHistory();
                }                                              // 历史
                if (target === "users") {
                    loadUsers();
                }                                                  // 用户
                if (target === "audit") {
                    loadAudit();
                }                                                   // 审计
                if (target === "stats") {
                    loadSysStats();
                }                                                // 系统统计
                window.scrollTo({top: 0, behavior: "smooth"});                                            // 回顶部
            }

            function hexToSoft(hex) {                                                                     // 主题色淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                                            // 匹配
                if (!m) {
                    return "rgba(220,38,38,0.14)";
                }                                                  // 兜底
                const n = parseInt(m[1], 16);                                                               // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                                  // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                                            // 淡色
            }

            function levelClass(level) {
                return LEVEL_COLOR[level] || "accent";
            }                            // 等级样式

            // ------------------------------ 认证
            async function submitAuth() {                                                                    // 登录 / 注册
                authBusy.value = true;                                                                          // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";            // 接口
                    const body = authMode.value === "login"                                                       // 请求体
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };
                    const data = await UI.post(path, body);                                                       // 请求
                    UI.setToken(data.token);                                                                      // 保存令牌
                    await afterLogin(data.user);                                                                  // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                    // 错误
                finally {
                    authBusy.value = false;
                }                                                              // 收尾
            }

            async function afterLogin(userData) {                                                              // 登录后初始化
                user.value = userData;                                                                           // 保存用户
                page.value = "queue";                                                                            // 默认页
                await Promise.all([loadStats(), loadAlerts(), loadTransactions()]);                               // 并行拉数据
            }

            async function logout() {                                                                          // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }                            // 通知后端
                UI.setToken("");                                                                                 // 清令牌
                user.value = null;                                                                               // 清用户
                page.value = "queue";                                                                            // 回默认页
            }

            function handleUnauthorized() {                                                                     // 401
                user.value = null;                                                                               // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                                               // 提示
            }

            // ------------------------------ 数据加载
            async function loadStats() {                                                                        // 统计
                try {
                    stats.value = await UI.get("/api/engine/stats");
                }                                          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误
            }

            async function loadAlerts() {                                                                        // 预警队列
                try {
                    const data = await UI.get("/api/engine/alerts");                                                 // 请求
                    alerts.value = data.items;                                                                       // 列表
                    alertCounts.value = data.counts;                                                                 // 计数
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误
            }

            async function loadTransactions() {                                                                  // 交易流水
                searching.value = true;                                                                             // 加载中
                try {
                    const query = [];                                                                                  // 查询串片段
                    if (filters.q) {
                        query.push("q=" + encodeURIComponent(filters.q));
                    }                                 // 关键词
                    if (filters.level) {
                        query.push("level=" + filters.level);
                    }                                         // 等级
                    if (filters.category) {
                        query.push("category=" + filters.category);
                    }                                // 类别
                    const data = await UI.get("/api/engine/transactions" + (query.length ? "?" + query.join("&") : ""));  // 请求
                    txns.value = data.items;                                                                            // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                          // 错误
                finally {
                    searching.value = false;
                }                                                                   // 收尾
            }

            function resetFilters() {                                                                                // 重置筛选
                filters.q = "";
                filters.level = "";
                filters.category = "";                                              // 清空
                loadTransactions();                                                                                    // 重新加载
            }

            // ------------------------------ 详情与报告
            function contributionRows(data) {                                                                        // 生成贡献条 HTML
                const list = data.detection.contributions.slice(0, 5);                                                  // 取前五
                const max = Math.max.apply(null, list.map(function (c) {
                    return Math.abs(c.contribution);
                })) || 1;       // 最大绝对值
                return list.map(function (c) {                                                                           // 逐项
                    const width = Math.abs(c.contribution) / max * 100;                                                     // 条形宽度
                    const color = c.contribution >= 0 ? "var(--danger)" : "var(--ok)";                                      // 正贡献红、负贡献绿
                    return '<div class="contrib"><div class="between"><span class="small">' + UI.escape(localText(c.en, c.zh)) +
                        '</span><span class="small mono">' + c.contribution.toFixed(2) + '</span></div>' +
                        '<div class="contrib-bar"><i style="width:' + width.toFixed(1) + '%;background:' + color + '"></i></div>' +
                        '<div class="tiny faint">' + t("contributing") + ": " + c.weight + " × " + c.value + '</div></div>';  // 一行
                }).join("");                                                                                              // 拼接
            }

            function rulesHtml(data) {                                                                                  // 规则证据 HTML
                if (!data.detection.rules.length) {
                    return '<div class="small faint">' + t("noRules") + '</div>';
                }        // 无命中
                return data.detection.rules.map(function (r) {                                                             // 逐条
                    return '<div class="rule-row"><span class="chip warn">' + r.weight + '</span><div>' +
                        '<div class="small bold">' + UI.escape(localText(r.en, r.zh)) + '</div>' +
                        '<div class="tiny faint">' + UI.escape(localText(r.evidence_en, r.evidence_zh)) + '</div></div></div>';  // 内容
                }).join("");                                                                                              // 拼接
            }

            function detailHtml(data) {                                                                                  // 详情弹窗 HTML
                const txn = data.transaction;                                                                              // 交易
                const det = data.detection;                                                                                // 检测
                const cluster = data.cluster;                                                                              // 客群
                return '<div class="detail-grid">' +
                    '<div class="row wrap"><span class="chip accent">' + UI.escape(txn.id) + '</span>' +
                    '<span class="chip">' + UI.escape(txn.ts) + '</span>' +
                    '<span class="chip ' + levelClass(det.level) + '">' + localText(det.level_en, det.level_zh) + ' · ' + det.risk.toFixed(2) + '</span></div>' +
                    '<div class="kv small mt-12">' +
                    '<dt>' + t("amount") + '</dt><dd class="mono">' + money(txn.amount) + '</dd>' +
                    '<dt>' + t("category") + '</dt><dd>' + UI.escape(localText(txn.category_en, txn.category_zh)) + '</dd>' +
                    '<dt>' + t("distance") + '</dt><dd>' + txn.distance_km + ' km</dd>' +
                    '<dt>' + t("deviceAge") + '</dt><dd>' + txn.device_age_days + ' d</dd>' +
                    '<dt>' + t("failed") + '</dt><dd>' + txn.failed_attempts + '</dd>' +
                    '<dt>' + t("modelScore") + '</dt><dd>' + det.model_score.toFixed(3) + '</dd>' +
                    '<dt>' + t("ruleScore") + '</dt><dd>' + det.rule_score.toFixed(2) + '</dd>' +
                    '<dt>' + t("zScore") + '</dt><dd>' + det.z_score.toFixed(2) + '</dd></div>' +
                    '<h4 class="mt-16">' + t("contributions") + '</h4>' + contributionRows(data) +
                    '<h4 class="mt-16">' + t("rules") + '</h4>' + rulesHtml(data) +
                    '<h4 class="mt-16">' + t("cluster") + '</h4>' +
                    '<div class="small muted">#' + cluster.id + ' · ' + UI.escape(localText(cluster.label_en, cluster.label_zh)) +
                    ' · ' + cluster.size + ' ' + t("customers") + ' · ' + t("nightShare") + ' ' + Math.round(cluster.night_share * 100) + '%' +
                    ' · ' + t("fraudShare") + ' ' + Math.round(cluster.fraud_share * 100) + '%</div>' +
                    '</div>';                                                                                                 // 返回 HTML
            }

            async function openTxn(txnId) {                                                                               // 打开详情
                busy.value = true;                                                                                          // 忙碌
                try {
                    detail.value = await UI.post("/api/engine/detect", {transaction_id: txnId});                              // 请求
                    const result = await UI.modal({                                                                            // 弹窗
                        title: t("detailTitle") + " · " + txnId,                                                                 // 标题
                        wide: true,                                                                                              // 宽版
                        html: detailHtml(detail.value),                                                                            // 正文
                        actions: [
                            {
                                id: "report", label: t("genReport"), kind: "primary", onClick: function () {
                                    generateReport(txnId);
                                }
                            },  // 生成报告
                            {id: "close", label: t("close"), kind: "ghost"},                                                        // 关闭
                        ],
                    });
                    if (result === "report") { /* 报告已在 onClick 中打开 */
                    }                                                     // 说明保留
                    loadAlerts();                                                                                                 // 刷新队列（可能新建预警）
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                    // 错误
                finally {
                    busy.value = false;
                }                                                                                   // 收尾
            }

            async function generateReport(txnId) {                                                                            // 生成报告
                busy.value = true;                                                                                             // 忙碌
                try {
                    const data = await UI.post("/api/engine/report", {transaction_id: txnId});                                    // 请求
                    const text = lang.value === "zh" ? data.report_zh : data.report_en;                                             // 按语言取
                    UI.modal({                                                                                                      // 报告弹窗
                        title: t("report") + " · " + txnId,
                        wide: true,
                        html: '<pre class="report">' + UI.escape(text) + '</pre>',                                                     // 等宽文本
                        actions: [
                            {
                                id: "copy", label: t("copy"), kind: "ghost", onClick: function () {
                                    UI.copy(text);
                                    return false;
                                }
                            },       // 复制
                            {
                                id: "download", label: t("download"), kind: "ghost", onClick: function () {
                                    UI.download("fraud-report-" + txnId + ".txt", text, "text/plain");
                                    return false;
                                }
                            },                       // 下载
                            {id: "close", label: t("close"), kind: "primary"},                                                             // 关闭
                        ],
                    });
                    loadHistory();                                                                                                      // 刷新历史
                    UI.toast(t("saved"), "ok");                                                                                          // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                           // 错误
                finally {
                    busy.value = false;
                }                                                                                          // 收尾
            }

            async function setStatus(item, status) {                                                                                    // 更新预警状态
                try {
                    await UI.patch("/api/engine/alerts/" + item.alert_id, {status: status});                                              // 请求
                    UI.toast(t("saved"), "ok");                                                                                             // 提示
                    await loadAlerts();                                                                                                     // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                             // 错误
            }

            async function editNote(item) {                                                                                              // 编辑备注
                const value = await UI.prompt(t("note"), t("note"), item.note || "");                                                       // 输入
                if (value === null) {
                    return;
                }                                                                                            // 取消
                try {
                    await UI.patch("/api/engine/alerts/" + item.alert_id, {note: value});                                                   // 请求
                    UI.toast(t("noteSaved"), "ok");                                                                                            // 提示
                    await loadAlerts();                                                                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                // 错误
            }

            // ------------------------------ 历史 / 设置 / 管理
            async function loadHistory() {                                                                                                  // 历史
                try {
                    history.value = await UI.get("/api/engine/history");
                }                                                                   // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                     // 错误
            }

            async function deleteRecord(item) {                                                                                              // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");                                                  // 确认
                if (!ok) {
                    return;
                }                                                                                                           // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                                                                     // 删除
                    history.value.detections = history.value.detections.filter(function (r) {
                        return r.id !== item.id;
                    });                        // 本地移除
                    history.value.reports = history.value.reports.filter(function (r) {
                        return r.id !== item.id;
                    });                              // 本地移除
                    UI.toast(t("deleted"), "ok");                                                                                                 // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                     // 错误
            }

            async function updatePassword() {                                                                                                   // 改密
                if (!pwdForm.old_password || pwdForm.new_password.length < 6) {                                                                     // 校验
                    UI.toast(t("newPassword"), "warn");                                                                                              // 提示
                    return;                                                                                                                          // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                                                                       // 请求
                    UI.setToken(data.token);                                                                                                          // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                                                                              // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                                                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                         // 错误
            }

            async function submitFeedback() {                                                                                                      // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});                                            // 请求
                    feedback.comment = "";                                                                                                              // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                                                                 // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                            // 错误
            }

            async function loadUsers() {                                                                                                             // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                                                                        // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                                                                                 // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                             // 错误
            }

            async function createUser() {                                                                                                              // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};                                                           // 暂存
                const id = await UI.modal({                                                                                                                // 弹窗
                    title: t("createUser"),
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {
                                payload.username = box.querySelector("#cu-name").value;
                                payload.password = box.querySelector("#cu-pass").value;
                                payload.display_name = box.querySelector("#cu-display").value;
                                payload.role = box.querySelector("#cu-role").value;
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                                                                               // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                                                                              // 请求
                    UI.toast(t("userCreated"), "ok");                                                                                                         // 提示
                    await loadUsers();                                                                                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                // 错误
            }

            async function toggleActive(u) {                                                                                                                // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});                                                                           // 请求
                    await loadUsers();                                                                                                                            // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                    // 错误
            }

            async function resetUserPassword(u) {                                                                                                             // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                                                                             // 输入
                if (!value) {
                    return;
                }                                                                                                                          // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});                                                                     // 请求
                    UI.toast(t("saved"), "ok");                                                                                                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                     // 错误
            }

            async function deleteUser(u) {                                                                                                                     // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                                                                                 // 确认
                if (!ok) {
                    return;
                }                                                                                                                              // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                                                                                       // 请求
                    await loadUsers();                                                                                                                               // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                      // 错误
            }

            async function loadAudit() {                                                                                                                        // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                                                                                 // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                       // 错误
            }

            async function exportAudit() {                                                                                                                      // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});                                     // 带令牌
                    const blob = await resp.blob();                                                                                                                  // 二进制
                    const url = URL.createObjectURL(blob);                                                                                                           // 临时地址
                    const a = document.createElement("a");                                                                                                           // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                                                                                               // 下载
                    URL.revokeObjectURL(url);                                                                                                                        // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                      // 错误
            }

            async function loadSysStats() {                                                                                                                       // 系统统计
                try {
                    sysStats.value = await UI.get("/api/admin/stats");
                }                                                                                          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                                                                        // 错误
            }

            function actionBars() {                                                                                                                               // 动作分布
                if (!sysStats.value) {
                    return "";
                }                                                                                                                  // 无数据
                const items = (sysStats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });                                     // 转换
                return UI.barChart(items, {width: 640, height: 230});                                                                                              // 画图
            }

            // ------------------------------ 初始化
            onMounted(async function () {                                                                                                                          // 挂载
                UI.onUnauthorized = handleUnauthorized;                                                                                                              // 401 回调
                UI.setTheme(theme.value);                                                                                                                            // 主题
                document.documentElement.setAttribute("lang", lang.value);                                                                                            // 语言
                try {
                    const m = await UI.get("/api/meta");                                                                                                               // 元信息
                    meta.value = m;                                                                                                                                     // 保存
                    document.title = localText(m.name_en, m.name_zh);                                                                                                    // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#dc2626");                                                                        // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");                                                                     // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));                                                                      // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                                                                                                     // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                                                                            // 校验
                        await afterLogin(me.user);                                                                                                                           // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                                                                                                       // 失效清除
                }
            });

            // ------------------------------ 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,          // 基础
                stats, alerts, alertCounts, txns, searching, filters, detail, busy,           // 业务
                history, users, userStats, audit, sysStats, pwdForm, feedback,                 // 历史 / 管理
                navGroups, pageTitle, isAdmin, categories, weightBars,                         // 计算属性
                riskChart, scatterChart, categoryChart, confusionChart,                        // 图表
                toggleLang, toggleTheme, go, initials, localText, money, pct, levelClass,      // 工具
                submitAuth, logout, loadStats, loadAlerts, loadTransactions, resetFilters,      // 数据
                openTxn, generateReport, setStatus, editNote,                                   // 详情 / 报告 / 队列
                loadHistory, deleteRecord, updatePassword, submitFeedback,                      // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,             // 管理
                loadAudit, exportAudit, loadSysStats, actionBars,                                // 管理
            };                                                                                   // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">FD</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 16</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('confidenceNote') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('flaggedNote') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('clusterTitle') }}</span></div></div>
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
      <div class="brand-mark">FD</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 16 · Fraud</div>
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
      <!-- ================= 预警队列 ================= -->
      <section v-if="page === 'queue'" class="fade-in">
        <div class="page-head"><h2>{{ t('overviewTitle') }}</h2><p>{{ t('overviewSub') }}</p></div>

        <div class="grid cols-4 mb-16" v-if="stats">
          <div class="stat"><div class="k">{{ t('kpiTotal') }}</div><div class="v">{{ stats.kpi.total }}</div><div class="d">{{ t('flaggedNote') }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiFlagged') }}</div><div class="v">{{ stats.kpi.flagged }}</div><div class="d">{{ t('kpiOpenAlerts') }} {{ stats.kpi.alerts_open }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiAmount') }}</div><div class="v">{{ money(stats.kpi.amount_total) }}</div><div class="d">{{ t('kpiZ') }} {{ stats.kpi.z_flagged }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiAvgRisk') }}</div><div class="v">{{ stats.kpi.avg_risk.toFixed(3) }}</div><div class="d">{{ t('confidenceNote') }}</div></div>
        </div>

        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div>
              <div class="card-title">{{ t('queueTitle') }}</div>
              <div class="small faint">{{ t('queueSub') }}</div>
            </div>
            <div class="row">
              <span class="chip warn">{{ t('statusOpen') }} {{ alertCounts.open }}</span>
              <span class="chip accent">{{ t('statusInvestigating') }} {{ alertCounts.investigating }}</span>
              <span class="chip ok">{{ t('statusClosed') }} {{ alertCounts.closed }}</span>
            </div>
          </div>
          <table class="table">
            <thead><tr>
              <th>{{ t('alertTitle') }}</th><th>{{ t('time') }}</th><th>{{ t('amount') }}</th>
              <th>{{ t('category') }}</th><th>{{ t('risk') }}</th><th>{{ t('level') }}</th>
              <th>{{ t('note') }}</th><th>{{ t('action') }}</th>
            </tr></thead>
            <tbody>
              <tr v-for="a in alerts" :key="a.alert_id">
                <td class="mono small">{{ a.alert_id }}<div class="tiny faint">{{ a.id }}</div></td>
                <td class="small faint nowrap">{{ a.ts }}</td>
                <td class="mono">{{ money(a.amount) }}</td>
                <td class="small">{{ localText(a.category_en, a.category_zh) }}</td>
                <td><span class="mono bold">{{ a.risk.toFixed(2) }}</span></td>
                <td><span class="chip" :class="levelClass(a.level)">{{ localText(a.level_en, a.level_zh) }}</span></td>
                <td class="small muted">{{ a.note || '-' }}<div class="tiny faint">{{ a.status }}</div></td>
                <td><div class="row" style="justify-content:flex-end;flex-wrap:wrap">
                  <button class="btn sm ghost" @click="openTxn(a.id)">{{ t('view') }}</button>
                  <button class="btn sm ghost" @click="setStatus(a, 'investigating')">{{ t('markInvestigating') }}</button>
                  <button class="btn sm ghost" @click="setStatus(a, 'closed')">{{ t('markClosed') }}</button>
                  <button class="btn sm ghost" @click="editNote(a)">{{ t('note') }}</button>
                </div></td>
              </tr>
              <tr v-if="!alerts.length"><td colspan="8" class="center faint" style="padding:28px">{{ t('emptyTxns') }}</td></tr>
            </tbody>
          </table>
        </div>

        <div class="card mt-16" v-if="stats">
          <div class="card-head"><div class="card-title">{{ t('scatterTitle') }}</div><div class="spacer"></div><span class="tiny faint">{{ t('scatterHint') }}</span></div>
          <div v-html="scatterChart"></div>
        </div>
      </section>

      <!-- ================= 交易流水 ================= -->
      <section v-if="page === 'txns'" class="fade-in">
        <div class="page-head"><h2>{{ t('txnTitle') }}</h2><p>{{ t('txnSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:220px">
              <label class="label">{{ t('search') }}</label>
              <input class="input" v-model="filters.q" @keydown.enter="loadTransactions" placeholder="TXN-0001" />
            </div>
            <div class="field" style="margin:0">
              <label class="label">{{ t('filterLevel') }}</label>
              <select class="select" v-model="filters.level">
                <option value="">{{ t('allLevels') }}</option>
                <option value="critical">critical</option>
                <option value="high">high</option>
                <option value="medium">medium</option>
                <option value="low">low</option>
              </select>
            </div>
            <div class="field" style="margin:0">
              <label class="label">{{ t('filterCategory') }}</label>
              <select class="select" v-model="filters.category">
                <option value="">{{ t('allCategories') }}</option>
                <option v-for="c in categories" :key="c.code" :value="c.code">{{ lang === 'zh' ? c.zh : c.en }}</option>
              </select>
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="loadTransactions" :disabled="searching">{{ searching ? t('pleaseWait') : t('search') }}</button>
            <button class="btn ghost" @click="resetFilters">{{ t('reset') }}</button>
          </div>
        </div>

        <div class="card flush">
          <table class="table">
            <thead><tr>
              <th>{{ t('alertTitle') }}</th><th>{{ t('time') }}</th><th>{{ t('amount') }}</th>
              <th>{{ t('category') }}</th><th>{{ t('distance') }}</th><th>{{ t('deviceAge') }}</th>
              <th>{{ t('failed') }}</th><th>{{ t('risk') }}</th><th>{{ t('level') }}</th><th></th>
            </tr></thead>
            <tbody>
              <tr v-for="x in txns" :key="x.id" :class="{ hot: x.risk >= 0.6 }">
                <td class="mono small">{{ x.id }}</td>
                <td class="small faint nowrap">{{ x.ts }}</td>
                <td class="mono">{{ money(x.amount) }}</td>
                <td class="small">{{ localText(x.category_en, x.category_zh) }}</td>
                <td class="small mono">{{ x.distance_km }} km</td>
                <td class="small mono">{{ x.device_age_days }} d</td>
                <td class="small mono">{{ x.failed_attempts }}</td>
                <td><span class="mono bold">{{ x.risk.toFixed(2) }}</span></td>
                <td><span class="chip" :class="levelClass(x.level)">{{ localText(x.level_en, x.level_zh) }}</span></td>
                <td class="right"><button class="btn sm ghost" @click="openTxn(x.id)">{{ t('view') }}</button></td>
              </tr>
              <tr v-if="!txns.length"><td colspan="10" class="center faint" style="padding:28px">{{ t('emptyTxns') }}</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 数据洞察 ================= -->
      <section v-if="page === 'analytics'" class="fade-in">
        <div class="page-head"><h2>{{ t('analyticsTitle') }}</h2><p>{{ t('analyticsSub') }}</p></div>

        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('modelTitle') }} · {{ t('weightsTitle') }}</div>
            <div class="small faint mb-16">{{ t('confidenceNote') }}</div>
            <div class="wbar" v-for="w in weightBars" :key="w.key">
              <div class="between">
                <span class="small">{{ localText(w.en, w.zh) }}</span>
                <span class="mono small" :class="w.positive ? 'danger-text' : 'ok-text'">{{ w.weight.toFixed(3) }}</span>
              </div>
              <div class="contrib-bar"><i :style="{ width: w.width + '%', background: w.positive ? 'var(--danger)' : 'var(--ok)' }"></i></div>
            </div>
            <div class="divider"></div>
            <div class="kv small" v-if="stats">
              <dt>{{ t('bias') }}</dt><dd class="mono">{{ stats.model.bias }}</dd>
              <dt>{{ t('accuracy') }}</dt><dd>{{ pct(stats.model.accuracy) }}</dd>
              <dt>{{ t('precision') }}</dt><dd>{{ pct(stats.model.precision) }}</dd>
              <dt>{{ t('recall') }}</dt><dd>{{ pct(stats.model.recall) }}</dd>
              <dt>{{ t('f1') }}</dt><dd>{{ stats.model.f1 }}</dd>
              <dt>{{ t('silhouette') }}</dt><dd>{{ stats.model.silhouette }}</dd>
            </div>
          </div>

          <div class="card">
            <div class="card-title mb-8">{{ t('confusion') }}</div>
            <div v-html="confusionChart"></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('riskDist') }}</div>
            <div v-html="riskChart"></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('alertsByStatus') }}</div>
            <div class="row">
              <span class="chip warn">{{ t('statusOpen') }} {{ alertCounts.open }}</span>
              <span class="chip accent">{{ t('statusInvestigating') }} {{ alertCounts.investigating }}</span>
              <span class="chip ok">{{ t('statusClosed') }} {{ alertCounts.closed }}</span>
            </div>
          </div>
        </div>

        <div class="card mt-16">
          <div class="card-head"><div class="card-title">{{ t('scatterTitle') }}</div><div class="spacer"></div><span class="tiny faint">{{ t('scatterHint') }}</span></div>
          <div v-html="scatterChart"></div>
        </div>

        <div class="grid cols-2 mt-16">
          <div class="card">
            <div class="card-title mb-8">{{ t('clusterTitle') }}</div>
            <div class="cluster" v-for="c in (stats ? stats.clusters : [])" :key="c.id">
              <div class="between">
                <span class="bold small">#{{ c.id }} · {{ localText(c.label_en, c.label_zh) }}</span>
                <span class="chip">{{ c.size }} {{ t('customers') }}</span>
              </div>
              <div class="tiny faint">
                {{ t('amount') }} {{ money(c.avg_amount) }} ·
                {{ t('nightShare') }} {{ Math.round(c.night_share * 100) }}% ·
                {{ t('distance') }} {{ c.avg_distance }} km ·
                {{ t('fraudShare') }} {{ Math.round(c.fraud_share * 100) }}%
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('categoryTitle') }}</div>
            <div v-html="categoryChart"></div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('detections') }}</div>
            <div class="empty" v-if="!history.detections.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in history.detections" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.payload.txn }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}</div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('reports') }}</div>
            <div class="empty" v-if="!history.reports.length"><div class="big">▤</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in history.reports" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.payload.txn }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ t('reportFor') }} {{ h.payload.txn }} · {{ h.payload.risk }} · {{ h.payload.level }}</div>
                <div class="tiny faint">{{ h.payload.generated_at }}</div>
              </div>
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
            <thead><tr><th>{{ t('navUsers') }}</th><th>{{ t('role') }}</th><th>{{ t('active') }}</th><th>{{ t('createdAt') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="u in users" :key="u.id">
                <td><div class="row"><div class="user-avatar">{{ initials(u.display_name) }}</div><div><div class="bold">{{ u.display_name }}</div><div class="tiny faint mono">{{ u.username }}</div></div></div></td>
                <td><span class="chip" :class="u.role === 'admin' ? 'accent' : ''">{{ u.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="u.active ? 'ok' : 'danger'">{{ u.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ u.created_at }}</td>
                <td class="right"><div class="row" style="justify-content:flex-end">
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
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('navUsers') }}</th><th>{{ t('auditAction') }}</th><th>{{ t('detailLabel') }}</th></tr></thead>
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

      <!-- ================= 管理：系统统计 ================= -->
      <section v-if="page === 'stats' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminStats') }}</h2><p>{{ t('adminStatsSub') }}</p></div>
        <div class="grid cols-4 mb-16" v-if="sysStats">
          <div class="stat"><div class="k">{{ t('totalUsers') }}</div><div class="v">{{ sysStats.users.total }}</div><div class="d">{{ t('activeUsers') }} {{ sysStats.users.active }}</div></div>
          <div class="stat"><div class="k">{{ t('totalRecords') }}</div><div class="v">{{ sysStats.records.total }}</div><div class="d">{{ Object.keys(sysStats.records.kinds).length }} kinds</div></div>
          <div class="stat"><div class="k">{{ t('auditEvents') }}</div><div class="v">{{ sysStats.audit.total }}</div><div class="d">{{ t('todayEvents') }} {{ sysStats.audit.today }}</div></div>
          <div class="stat"><div class="k">{{ t('uptime') }}</div><div class="v">{{ Math.floor(sysStats.uptime / 60) }}m</div><div class="d">{{ meta.port }}</div></div>
        </div>
        <div class="card" v-if="sysStats">
          <div class="card-title mb-8">{{ t('actionsDist') }}</div>
          <div v-html="actionBars()"></div>
        </div>
      </section>
    </main>
  </div>
</div>
`,
    });                                                                             // 应用配置结束

    app.mount("#app");                                                              // 挂载
})();                                                                              // IIFE 结束
