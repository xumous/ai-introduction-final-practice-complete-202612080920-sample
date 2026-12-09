// app.js —— 项目 17「智能投顾理财助手」前端单页应用（Vue 3 全局构建，零打包）。
//
// 结构：
// 1. 双语字典 T（英文默认，中文可切换）；
// 2. 风险测评向导（8 题）、组合方案（权重环 / 有效前沿 / 定投投影 / 资讯情绪）、历史、设置、管理端；
// 3. 所有请求通过 UI.request，统一附带令牌并处理 401。
//
// 为什么用 in-DOM 模板：单文件组件需要 Node 构建链，而本项目要求“双击 EXE 就能跑”，
// 所以把模板写成字符串交给 vue.global.prod.js 的运行时编译器解析，部署零依赖。

(function () {                                                                   // IIFE 隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式，提前暴露常见错误

    const {createApp, ref, reactive, computed, onMounted} = Vue;                 // 解构 Vue 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navAssess: "Risk assessment",
            navPlan: "Portfolio",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            assessTitle: "Risk assessment",
            assessSub: "Eight questions turn age, horizon, experience and loss tolerance into a risk score and a Markowitz portfolio.",
            question: "Question",
            of: "of",
            next: "Next",
            back: "Back",
            submit: "Build my portfolio",
            building: "Optimising…",
            restart: "Start over",
            answering: "Answer every question to continue",
            score: "Risk score",
            profile: "Profile",
            riskAversion: "Risk aversion λ",
            riskBudget: "Risk budget",
            conservative: "Conservative",
            balanced: "Balanced",
            aggressive: "Aggressive",
            profileTraits: "What this means",
            explain: "Why this profile",
            planTitle: "Your portfolio",
            planSub: "Weights come from constrained mean-variance optimisation; everything is simulated locally.",
            emptyPlan: "No portfolio yet",
            emptyPlanHint: "Finish the risk assessment and the optimiser will build a plan here.",
            goAssess: "Start the assessment",
            allocation: "Allocation",
            weights: "Weights and reasons",
            asset: "Asset",
            weight: "Weight",
            monthlyAmount: "Monthly",
            expReturn: "Exp. return",
            volatility: "Volatility",
            sentimentDelta: "Sentiment",
            expectedReturn: "Expected return",
            sharpe: "Sharpe",
            var95: "1-year VaR (95%)",
            riskyShare: "Risky assets",
            frontier: "Efficient frontier",
            frontierSub: "Each dot is the optimal mix for one λ. The large dot is your plan.",
            riskAxis: "Risk (annual volatility %)",
            returnAxis: "Expected return %",
            currentPoint: "Your plan",
            projection: "10-year investment projection",
            projectionSub: "Monthly contributions compounded at the portfolio's expected return.",
            invested: "Invested",
            endValue: "End value",
            gain: "Gain",
            cagr: "Return on contributions",
            trendFit: "Linear fit R²",
            perYear: "Year",
            monthly: "Monthly contribution",
            years: "Years",
            sentimentTitle: "Macro headlines and sentiment",
            sentimentSub: "Dictionary-based sentiment nudges expected returns by at most ±1.2pp.",
            sentimentOn: "Use news sentiment",
            sentimentOff: "Ignore news sentiment",
            hits: "Matched words",
            impact: "Impact",
            noNews: "Sentiment is turned off for this plan.",
            pcaTitle: "Risk factors (PCA of the covariance matrix)",
            pcaSub: "Eigen-decomposition shows which common factors drive the five assets.",
            pc1: "Factor 1",
            pc2: "Factor 2",
            explained: "Explained variance",
            loading: "Loading",
            disclaimer: "Disclaimer",
            exportPlan: "Export plan (JSON)",
            summary: "Summary",
            historyTitle: "Plan history",
            historySub: "Every optimisation you run while signed in is stored locally.",
            noHistory: "No plans yet.",
            delete: "Delete",
            deleted: "Deleted",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",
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
            saved: "Saved",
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
            authTitle: "A portfolio you can argue with.",
            authSub: "Risk profiling, mean-variance optimisation and the efficient frontier — every weight has a reason and a number behind it.",
            authPoint1: "8-question risk profile mapped to a real λ",
            authPoint2: "Markowitz weights with the efficient frontier drawn",
            authPoint3: "News sentiment and a 10-year projection",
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
            welcomeUser: "Signed in as",
            methodTitle: "AI methods used",
            about: "About this build",
            guestNote: "Sign in to keep your plan history",
            createdAt: "Created",
            noQuestions: "Loading questions…",
            low: "Low",
            medium: "Medium",
            high: "High",
            total: "Total",
            years10: "years",
            perMonth: "/mo",
            exportDone: "Plan exported",
            planFor: "Plan for",
            riskNote: "Simulation for coursework only — not investment advice.",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navAssess: "风险测评",
            navPlan: "配置方案",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            assessTitle: "风险测评",
            assessSub: "8 道题把年龄、期限、经验与亏损承受度变成风险分数，再交给 Markowitz 模型。",
            question: "第",
            of: "题，共",
            next: "下一题",
            back: "上一题",
            submit: "生成我的配置",
            building: "优化中…",
            restart: "重新测评",
            answering: "请先回答本题再继续",
            score: "风险分数",
            profile: "画像",
            riskAversion: "风险厌恶 λ",
            riskBudget: "风险预算",
            conservative: "保守型",
            balanced: "平衡型",
            aggressive: "激进型",
            profileTraits: "这意味着什么",
            explain: "为什么是这个画像",
            planTitle: "你的配置方案",
            planSub: "权重来自带约束的均值-方差优化，全部在本机模拟计算。",
            emptyPlan: "还没有配置方案",
            emptyPlanHint: "完成风险测评后，优化器会在这里生成方案。",
            goAssess: "开始测评",
            allocation: "资产配置",
            weights: "权重与理由",
            asset: "资产",
            weight: "权重",
            monthlyAmount: "每月投入",
            expReturn: "预期收益",
            volatility: "波动率",
            sentimentDelta: "情绪调整",
            expectedReturn: "预期年化收益",
            sharpe: "夏普比率",
            var95: "一年 95% VaR",
            riskyShare: "风险资产",
            frontier: "有效前沿",
            frontierSub: "每个点是一个 λ 下的最优组合，大点是你的方案。",
            riskAxis: "风险（年化波动 %）",
            returnAxis: "预期收益 %",
            currentPoint: "你的方案",
            projection: "10 年定投投影",
            projectionSub: "按组合预期收益逐月复利，叠加每月定投。",
            invested: "累计投入",
            endValue: "期末市值",
            gain: "累计收益",
            cagr: "投入资金年化",
            trendFit: "线性拟合 R²",
            perYear: "年",
            monthly: "每月定投",
            years: "年限",
            sentimentTitle: "宏观资讯与情感",
            sentimentSub: "基于词典的情感分析对预期收益的影响最多 ±1.2 个百分点。",
            sentimentOn: "使用资讯情感",
            sentimentOff: "忽略资讯情感",
            hits: "命中词",
            impact: "影响",
            noNews: "本方案已关闭资讯情感。",
            pcaTitle: "风险因子（协方差矩阵 PCA）",
            pcaSub: "特征分解展示驱动五类资产的共同因子。",
            pc1: "因子一",
            pc2: "因子二",
            explained: "解释方差",
            loading: "载荷",
            disclaimer: "免责声明",
            exportPlan: "导出方案（JSON）",
            summary: "摘要",
            historyTitle: "方案历史",
            historySub: "登录状态下每次优化都会保存在本地数据库。",
            noHistory: "暂无方案。",
            delete: "删除",
            deleted: "已删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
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
            saved: "已保存",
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
            authTitle: "一个经得起追问的投资组合。",
            authSub: "风险测评、均值-方差优化与有效前沿——每个权重都有理由和数字支撑。",
            authPoint1: "8 题风险测评映射为真实 λ",
            authPoint2: "Markowitz 权重与有效前沿可视化",
            authPoint3: "资讯情感分析与 10 年定投投影",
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
            welcomeUser: "当前登录",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            guestNote: "登录后可保存方案历史",
            createdAt: "创建于",
            noQuestions: "题目加载中…",
            low: "低",
            medium: "中",
            high: "高",
            total: "合计",
            years10: "年",
            perMonth: "/月",
            exportDone: "方案已导出",
            planFor: "方案日期",
            riskNote: "仅用于课程模拟，不构成投资建议。",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建 Vue 应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Robo Advisor",
                name_zh: "智能投顾理财助手",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17847,
                version: "1.0.0",
                accent: "#059669",
                accent2: "#3b82f6"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("assess");                                                 // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 测评状态
            const questions = ref([]);                                                  // 8 道题
            const answers = ref([1, 1, 1, 1, 1, 1, 1, 1]);                              // 每题选中的下标
            const step = ref(0);                                                        // 当前题号
            const profileData = ref(null);                                              // 风险画像
            const plan = ref(null);                                                     // 配置方案
            const busy = ref(false);                                                    // 优化中
            const monthly = ref(2000);                                                  // 每月定投
            const years = ref(10);                                                      // 年限
            const sentiment = ref(true);                                                // 是否启用资讯情感

            // ---------------- 图表 / 资讯
            const headlines = ref([]);                                                  // 资讯情感列表
            const adjustments = ref({});                                                // 资产收益调整
            const frontierPoints = ref([]);                                             // 有效前沿
            const currentPoint = ref(null);                                             // 当前组合点

            // ---------------- 历史 / 管理
            const history = ref([]);                                                    // 历史记录
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 翻译与计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一文本
                return lang.value === "zh" ? zh : en;                                     // 按语言返回
            };
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    assess: "assessTitle",
                    plan: "planTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "assessTitle");                               // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{                                                         // 第一组：业务
                    label: t("navAssess"),                                                  // 分组名
                    items: [
                        {id: "assess", icon: "◎", key: "navAssess"},                        // 风险测评
                        {id: "plan", icon: "◔", key: "navPlan"},                            // 配置方案
                        {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                    ],
                }];                                                                       // 第一组结束
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                          // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                          // 审计
                            {id: "stats", icon: "◕", key: "navStats"},                          // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const currentQuestion = computed(function () {                              // 当前题目
                return questions.value[step.value] || null;                               // 越界返回 null
            });
            const progressPct = computed(function () {                                  // 测评进度
                return Math.round(((step.value + 1) / Math.max(1, questions.value.length)) * 100);  // 百分比
            });
            const profileLabel = computed(function () {                                 // 画像显示名
                if (!profileData.value) {
                    return "-";
                }                                   // 无画像
                return lang.value === "zh" ? profileData.value.profile_zh : profileData.value.profile_en;  // 双语
            });
            const projectionLabels = computed(function () {                             // 投影图横轴
                if (!plan.value) {
                    return [];
                }                                           // 无方案
                return plan.value.projection.series.map(function (s) {
                    return "Y" + s.year;
                });  // Y0..Y10
            });
            const projectionValues = computed(function () {                             // 投影城市值序列
                if (!plan.value) {
                    return [];
                }                                           // 无方案
                return plan.value.projection.series.map(function (s) {
                    return s.value;
                });  // 市值
            });
            const allocationItems = computed(function () {                              // 环形图数据
                if (!plan.value) {
                    return [];
                }                                           // 无方案
                return plan.value.assets.map(function (a) {                               // 每个资产一项
                    return {label: localText(a.en, a.zh), value: a.weight, color: a.color};  // 名称 / 权重 / 颜色
                });
            });
            const scatterPoints = computed(function () {                                // 前沿散点
                const pts = frontierPoints.value.map(function (p) {                        // 每个前沿点
                    return {
                        x: p.risk * 100,
                        y: p.return * 100,
                        r: 3,
                        color: "var(--muted)",
                        label: "λ=" + p.lambda + " risk " + (p.risk * 100).toFixed(1) + "%"
                    };  // 小点
                });
                if (currentPoint.value) {                                                 // 当前方案点
                    pts.push({
                        x: currentPoint.value.risk * 100,
                        y: currentPoint.value.return * 100,
                        r: 7,
                        color: "var(--accent)",
                        label: t("currentPoint")
                    });  // 大点
                }
                return pts;                                                              // 返回
            });

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                   // 记住选择
                document.documentElement.setAttribute("lang", lang.value);                 // 更新 html lang
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                 // 应用
            }

            function go(target) {                                                       // 页面跳转
                page.value = target;                                                      // 设置页面
                if (target === "history") {
                    loadHistory();
                }                              // 历史
                if (target === "users") {
                    loadUsers();
                }                                  // 用户
                if (target === "audit") {
                    loadAudit();
                }                                  // 审计
                if (target === "stats") {
                    loadStats();
                }                                  // 统计
                if (target === "plan" && plan.value) {
                    loadFrontier();
                }                   // 方案页刷新前沿
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母
            function hexToSoft(hex) {                                                   // 16 进制转淡色底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(5,150,105,0.14)";
                }                                // 默认绿
                const n = parseInt(m[1], 16);                                             // 转数字
                return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + ",0.14)";  // 组装
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                authBusy.value = true;                                                    // 标记请求中
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                 // 登录体
                        ? {username: authForm.username, password: authForm.password}        // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误提示
                } finally {
                    authBusy.value = false;                                                 // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "assess";                                                    // 回到测评
                await loadQuestions();                                                    // 加载题目
                await loadHeadlines();                                                    // 加载资讯
                if (plan.value) {
                    loadFrontier();
                }                                        // 有方案则刷新前沿
            }

            async function logout() {                                                   // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                plan.value = null;                                                        // 清方案
                profileData.value = null;                                                 // 清画像
                page.value = "assess";                                                    // 回测评
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回到登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 测评
            async function loadQuestions() {                                            // 拉取题库
                try {
                    const data = await UI.get("/api/engine/questions");                      // 请求
                    questions.value = data.questions || [];                                 // 保存题目
                    if (answers.value.length !== questions.value.length) {                   // 数量不一致
                        answers.value = questions.value.map(function () {
                            return 1;
                        });        // 默认选第二项
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            function chooseOption(optionIndex) {                                        // 选择选项
                const next = answers.value.slice();                                       // 复制当前答案
                next[step.value] = optionIndex;                                            // 写入当前题
                answers.value = next;                                                      // 触发响应式
            }

            function nextStep() {                                                       // 下一题
                if (step.value + 1 < questions.value.length) {
                    step.value += 1;
                }          // 还有下一题
            }

            function prevStep() {                                                       // 上一题
                if (step.value > 0) {
                    step.value -= 1;
                }                                   // 不能小于 0
            }

            async function buildPlan() {                                                // 提交测评并生成方案
                const cash = Number(monthly.value);                                       // 转数字
                if (!isFinite(cash) || cash < 0 || cash > 100000) {                        // 金额校验
                    UI.toast(t("monthly") + " 0 – 100,000", "warn");                        // 提示
                    return;                                                                 // 结束
                }
                const yr = Number(years.value);                                           // 年限
                if (!isFinite(yr) || yr < 5 || yr > 20) {                                  // 年限校验
                    UI.toast(t("years") + " 5 – 20", "warn");                               // 提示
                    return;                                                                 // 结束
                }
                busy.value = true;                                                        // 忙碌
                try {
                    profileData.value = await UI.post("/api/engine/profile", {answers: answers.value});  // 先算画像
                    plan.value = await UI.post("/api/engine/optimize", {                     // 再优化
                        answers: answers.value, monthly: cash, years: yr, sentiment: sentiment.value,
                    });
                    currentPoint.value = plan.value.frontier_point;                          // 当前点
                    page.value = "plan";                                                    // 跳到方案页
                    await loadFrontier();                                                   // 拉取前沿
                    UI.toast(t("saved"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    busy.value = false;                                                     // 解除忙碌
                }
            }

            function restartAssessment() {                                              // 重新测评
                profileData.value = null;                                                 // 清画像
                plan.value = null;                                                        // 清方案
                currentPoint.value = null;                                                // 清点
                step.value = 0;                                                           // 回第一题
                page.value = "assess";                                                    // 切页
            }

            async function loadFrontier() {                                             // 加载有效前沿
                const lam = profileData.value ? profileData.value.risk_aversion : 4.5;     // 用当前 λ
                try {
                    const data = await UI.get("/api/engine/frontier?risk_aversion=" + encodeURIComponent(lam));  // 请求
                    frontierPoints.value = data.points || [];                               // 前沿点
                    currentPoint.value = data.current || currentPoint.value;                // 当前点
                } catch (e) { /* 图表失败不阻塞主流程 */
                }
            }

            async function loadHeadlines() {                                            // 加载资讯情感
                try {
                    const data = await UI.get("/api/engine/headlines");                     // 请求
                    headlines.value = data.items || [];                                     // 列表
                    adjustments.value = data.adjustments || {};                             // 资产调整
                } catch (e) { /* 静默失败 */
                }
            }

            function exportPlan() {                                                     // 导出方案 JSON
                if (!plan.value) {
                    return;
                }                                              // 无方案
                UI.download("robo-advisor-plan.json", JSON.stringify(plan.value, null, 2), "application/json");  // 下载
                UI.toast(t("exportDone"), "ok");                                          // 提示
            }

            function profileClass(profile) {                                            // 画像标签颜色
                if (profile === "conservative") {
                    return "ok";
                }                          // 保守绿
                if (profile === "aggressive") {
                    return "danger";
                }                        // 激进红
                return "warn";                                                            // 平衡黄
            }

            function impactText(impact) {                                               // 资讯影响文本
                if (!impact) {
                    return "-";
                }                                              // 无影响
                return Object.keys(impact).map(function (key) {                           // 遍历资产
                    return key + " " + (impact[key] * 100).toFixed(2) + "pp";               // 形如 csi300 +0.30pp
                }).join(" · ");                                                           // 拼接
            }

            function allocRing(items, label) {                                         // 多段环形图（SVG）
                const size = 172, stroke = 22, r = (size - stroke) / 2, c = 2 * Math.PI * r;  // 尺寸 / 半径 / 周长
                let offset = 0, segs = "";                                                // 当前偏移与片段
                items.forEach(function (it) {                                             // 遍历资产
                    const frac = Math.max(0, Number(it.value) || 0);                         // 权重
                    if (frac <= 0.0005) {
                        return;
                    }                                         // 太小的段跳过
                    const len = c * frac;                                                   // 弧长
                    segs += '<circle cx="' + (size / 2) + '" cy="' + (size / 2) + '" r="' + r + '" fill="none" stroke="' + it.color + '" stroke-width="' + stroke + '" stroke-dasharray="' + len.toFixed(2) + " " + (c - len).toFixed(2) + '" stroke-dashoffset="' + (-offset).toFixed(2) + '" transform="rotate(-90 ' + (size / 2) + " " + (size / 2) + ')"><title>' + UI.escape(it.label) + ": " + UI.pct(frac) + "</title></circle>";  // 画一段
                    offset += len;                                                          // 累加偏移
                });
                return '<svg width="' + size + '" height="' + size + '" viewBox="0 0 ' + size + " " + size + '" role="img">' + segs
                    + '<text x="' + (size / 2) + '" y="' + (size / 2 + 2) + '" text-anchor="middle" style="fill:var(--text);font-size:13px;font-weight:700">' + UI.escape(label || "") + "</text></svg>";  // 中心文字
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 加载方案历史
                try {
                    const data = await UI.get("/api/engine/history");                       // 请求
                    history.value = data.items || [];                                       // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteRecord(item) {                                         // 删除一条记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                // 删除
                    history.value = history.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                           // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                           // 修改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                // 更新令牌
                    pwdForm.old_password = "";                                              // 清表单
                    pwdForm.new_password = "";                                              // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function submitFeedback() {                                           // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                  // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                          // 请求
                    users.value = data.users;                                               // 用户
                    userStats.value = data.stats;                                           // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function createUser() {                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                               // 弹窗
                    title: t("createUser"),                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>'
                        + '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>'
                        + '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>'
                        + '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                     // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {  // 确认
                                payload.username = box.querySelector("#cu-name").value;              // 用户名
                                payload.password = box.querySelector("#cu-pass").value;              // 密码
                                payload.display_name = box.querySelector("#cu-display").value;       // 显示名
                                payload.role = box.querySelector("#cu-role").value;                  // 角色
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                              // 取消
                try {
                    await UI.post("/api/admin/users", payload);                             // 请求
                    UI.toast(t("userCreated"), "ok");                                       // 提示
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function toggleActive(u) {                                            // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});       // 请求
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function resetUserPassword(u) {                                       // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");       // 输入
                if (!value) {
                    return;
                }                                                   // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteUser(u) {                                              // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));         // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                               // 请求
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function loadAudit() {                                                // 审计日志
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function exportAudit() {                                              // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                         // 二进制
                    const url = URL.createObjectURL(blob);                                  // 临时地址
                    const a = document.createElement("a");                                  // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                      // 下载
                    URL.revokeObjectURL(url);                                               // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function loadStats() {                                                // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                    // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function actionBars() {                                                     // 动作分布柱状图
                if (!stats.value) {
                    return "";
                }                                          // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                   // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                               // 页面挂载
                UI.onUnauthorized = handleUnauthorized;                                   // 注册 401 回调
                UI.setTheme(theme.value);                                                 // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                    // 拉元信息
                    meta.value = m;                                                         // 保存
                    document.title = localText(m.name_en, m.name_zh);                       // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#059669");  // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#3b82f6");  // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                await loadQuestions();                                                    // 题库公开，先加载
                await loadHeadlines();                                                    // 资讯公开
                if (UI.getToken()) {                                                      // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                              // 校验会话
                        await afterLogin(me.user);                                            // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                        // 失效则清掉
                }
            });

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                questions, answers, step, profileData, plan, busy, monthly, years, sentiment,  // 测评
                headlines, adjustments, frontierPoints, currentPoint,                     // 资讯 / 图表
                history, users, userStats, audit, stats, pwdForm, feedback,               // 历史 / 管理
                isAdmin, pageTitle, navGroups, currentQuestion, progressPct,              // 计算属性
                profileLabel, projectionLabels, projectionValues, allocationItems, scatterPoints,
                toggleLang, toggleTheme, go, initials, localText,                         // 工具
                submitAuth, logout, loadQuestions, chooseOption, nextStep, prevStep,      // 认证 / 测评
                buildPlan, restartAssessment, loadFrontier, loadHeadlines, exportPlan,    // 方案
                profileClass, impactText, allocRing,                                      // 展示工具
                loadHistory, deleteRecord, updatePassword, submitFeedback,                // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,        // 管理
                loadAudit, exportAudit, loadStats, actionBars,                            // 管理
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">RA</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 17</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('score') }} · {{ t('riskAversion') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('frontier') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('projection') }}</span></div></div>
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
      <div class="brand-mark">RA</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 17 · Robo Advisor</div>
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
      <!-- ================= 风险测评 ================= -->
      <section v-if="page === 'assess'" class="fade-in">
        <div class="page-head"><h2>{{ t('assessTitle') }}</h2><p>{{ t('assessSub') }}</p></div>
        <div class="grid side">
          <div class="card" v-if="currentQuestion">
            <div class="between mb-8">
              <div class="chip accent">{{ t('question') }} {{ step + 1 }} {{ t('of') }} {{ questions.length }}</div>
              <div class="small faint">{{ Math.round(progressPct) }}%</div>
            </div>
            <div class="bar mb-16"><i :style="{ width: progressPct + '%' }"></i></div>
            <div class="q-title">{{ lang === 'zh' ? currentQuestion.zh : currentQuestion.en }}</div>
            <div class="options">
              <div class="option" v-for="(opt, i) in currentQuestion.options" :key="i" :class="{ on: answers[step] === i }" @click="chooseOption(i)">
                <span class="key">{{ String.fromCharCode(65 + i) }}</span>
                <span>{{ lang === 'zh' ? opt.zh : opt.en }}</span>
                <span class="spacer" style="flex:1"></span>
                <span class="tiny faint">{{ ['1','2','3','4'][opt.value - 1] }}</span>
              </div>
            </div>
            <div class="row mt-16">
              <button class="btn ghost" @click="prevStep" :disabled="step === 0">{{ t('back') }}</button>
              <div style="flex:1"></div>
              <button class="btn" v-if="step + 1 < questions.length" @click="nextStep">{{ t('next') }}</button>
              <button class="btn primary" v-else @click="buildPlan" :disabled="busy">{{ busy ? t('building') : t('submit') }}</button>
            </div>
          </div>
          <div class="card" v-else>
            <div class="empty"><div class="big">◎</div><div>{{ t('noQuestions') }}</div></div>
          </div>

          <div class="card">
            <div class="card-title mb-8">{{ t('monthly') }} / {{ t('years') }}</div>
            <div class="field">
              <label class="label">{{ t('monthly') }}</label>
              <input class="input mono" type="number" min="0" max="100000" step="100" v-model.number="monthly" />
              <div class="hint">0 – 100,000 CNY</div>
            </div>
            <div class="field">
              <label class="label">{{ t('years') }}</label>
              <input class="input mono" type="number" min="5" max="20" v-model.number="years" />
              <div class="hint">5 – 20 {{ t('years10') }}</div>
            </div>
            <div class="between mb-8">
              <span class="small muted">{{ t('sentimentTitle') }}</span>
              <div class="switch" :class="{ on: sentiment }" @click="sentiment = !sentiment"></div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('profileTraits') }}</div>
            <div class="col small muted" v-if="profileData">
              <div class="row" v-for="(tr, i) in profileData.traits" :key="i"><span class="chip accent">{{ i + 1 }}</span>{{ lang === 'zh' ? tr.zh : tr.en }}</div>
            </div>
            <div class="small faint" v-else>{{ t('answering') }}</div>
            <div class="divider"></div>
            <div class="small faint">{{ t('riskNote') }}</div>
          </div>
        </div>
      </section>

      <!-- ================= 配置方案 ================= -->
      <section v-if="page === 'plan'" class="fade-in">
        <div class="page-head"><h2>{{ t('planTitle') }}</h2><p>{{ t('planSub') }}</p></div>
        <div class="card" v-if="!plan">
          <div class="empty">
            <div class="big">◔</div>
            <div class="bold">{{ t('emptyPlan') }}</div>
            <div class="small">{{ t('emptyPlanHint') }}</div>
            <button class="btn primary mt-12" @click="go('assess')">{{ t('goAssess') }}</button>
          </div>
        </div>
        <div v-else>
          <div class="grid cols-4 mb-16">
            <div class="stat"><div class="k">{{ t('profile') }}</div><div class="v" style="font-size:20px">{{ profileLabel }}</div><div class="d"><span class="chip" :class="profileClass(plan.profile.profile)">{{ t('score') }} {{ plan.profile.score }}</span></div></div>
            <div class="stat"><div class="k">{{ t('expectedReturn') }}</div><div class="v">{{ UI.pct(plan.portfolio.expected_return) }}</div><div class="d">{{ t('riskAversion') }} {{ plan.profile.risk_aversion }}</div></div>
            <div class="stat"><div class="k">{{ t('volatility') }}</div><div class="v">{{ UI.pct(plan.portfolio.volatility) }}</div><div class="d">{{ t('riskyShare') }} {{ UI.pct(plan.portfolio.risky_share) }}</div></div>
            <div class="stat"><div class="k">{{ t('sharpe') }}</div><div class="v">{{ plan.portfolio.sharpe }}</div><div class="d">VaR95 {{ UI.pct(plan.portfolio.var95) }}</div></div>
          </div>

          <div class="grid side mb-16">
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('allocation') }}</div><div class="spacer"></div><span class="chip accent">{{ plan.inputs.monthly }} {{ t('perMonth') }}</span></div>
              <div class="alloc-wrap">
                <div class="ring" v-html="allocRing(allocationItems, plan.profile.profile === 'conservative' ? t('low') : (plan.profile.profile === 'balanced' ? t('medium') : t('high')))"></div>
                <div class="alloc-legend">
                  <div class="alloc-row" v-for="a in plan.assets" :key="a.id">
                    <i :style="{ background: a.color }"></i>
                    <span class="name">{{ lang === 'zh' ? a.zh : a.en }}</span>
                    <span class="bar-mini"><b :style="{ width: (a.weight * 100) + '%', background: a.color }"></b></span>
                    <span class="val">{{ UI.pct(a.weight) }}</span>
                  </div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="small muted">{{ lang === 'zh' ? plan.summary_zh : plan.summary_en }}</div>
              <div class="row mt-12">
                <button class="btn" @click="exportPlan">{{ t('exportPlan') }}</button>
                <button class="btn ghost" @click="restartAssessment">{{ t('restart') }}</button>
              </div>
            </div>
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('profile') }}</div><div class="spacer"></div><span class="chip" :class="profileClass(plan.profile.profile)">{{ profileLabel }}</span></div>
              <div class="ring-row">
                <div v-html="UI.donut(plan.profile.score / 100, { size: 108, stroke: 10, color: 'var(--accent)' })"></div>
                <div>
                  <div class="k small muted">{{ t('score') }}</div>
                  <div class="score-big">{{ plan.profile.score }}<span class="small faint">/100</span></div>
                  <div class="k small muted mt-8">{{ t('riskAversion') }} {{ plan.profile.risk_aversion }}</div>
                  <div class="k small muted">{{ t('riskBudget') }} {{ UI.pct(plan.profile.target_volatility) }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="small muted">{{ lang === 'zh' ? plan.profile.explain_zh : plan.profile.explain_en }}</div>
            </div>
          </div>

          <div class="card mb-16">
            <div class="card-title mb-8">{{ t('weights') }}</div>
            <div class="table-wrap">
              <table class="table">
                <thead><tr><th>{{ t('asset') }}</th><th>{{ t('weight') }}</th><th>{{ t('monthlyAmount') }}</th><th>{{ t('expReturn') }}</th><th>{{ t('volatility') }}</th><th>{{ t('sentimentDelta') }}</th><th>{{ t('summary') }}</th></tr></thead>
                <tbody>
                  <tr v-for="a in plan.assets" :key="a.id">
                    <td><span class="dot" :style="{ background: a.color, marginRight: '7px' }"></span>{{ lang === 'zh' ? a.zh : a.en }}</td>
                    <td class="num">{{ UI.pct(a.weight) }}</td>
                    <td class="num">{{ UI.fmt(a.amount, 0) }}</td>
                    <td class="num">{{ UI.pct(a.mu_adjusted) }}</td>
                    <td class="num">{{ UI.pct(a.sigma) }}</td>
                    <td class="num" :class="a.sentiment_delta >= 0 ? 'ok-text' : 'danger-text'">{{ (a.sentiment_delta * 100).toFixed(2) }}pp</td>
                    <td class="small muted">{{ lang === 'zh' ? a.reason_zh : a.reason_en }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div class="grid cols-2 mb-16">
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('frontier') }}</div><div class="spacer"></div><span class="chip">{{ t('riskAxis') }}</span></div>
              <div class="card-sub mb-8">{{ t('frontierSub') }}</div>
              <div v-html="UI.scatter(scatterPoints, { width: 620, height: 260 })"></div>
              <div class="legend"><span><i style="background:var(--muted)"></i>λ grid</span><span><i style="background:var(--accent)"></i>{{ t('currentPoint') }}</span></div>
            </div>
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('projection') }}</div><div class="spacer"></div><span class="chip accent">{{ plan.inputs.years }} {{ t('years10') }}</span></div>
              <div class="card-sub mb-8">{{ t('projectionSub') }}</div>
              <div v-html="UI.lineChart(projectionValues, { width: 620, height: 230, labels: projectionLabels, decimals: 0 })"></div>
              <div class="grid cols-4 mt-12">
                <div class="mini-stat"><div class="k">{{ t('invested') }}</div><div class="v">{{ UI.fmt(plan.projection.metrics.invested, 0) }}</div></div>
                <div class="mini-stat"><div class="k">{{ t('endValue') }}</div><div class="v">{{ UI.fmt(plan.projection.metrics.end_value, 0) }}</div></div>
                <div class="mini-stat"><div class="k">{{ t('gain') }}</div><div class="v ok-text">{{ UI.fmt(plan.projection.metrics.gain, 0) }}</div></div>
                <div class="mini-stat"><div class="k">{{ t('trendFit') }}</div><div class="v">{{ plan.projection.metrics.regression_r2 }}</div></div>
              </div>
            </div>
          </div>

          <div class="grid cols-2 mb-16">
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('sentimentTitle') }}</div><div class="spacer"></div><span class="chip" :class="plan.inputs.sentiment ? 'ok' : ''">{{ plan.inputs.sentiment ? t('sentimentOn') : t('sentimentOff') }}</span></div>
              <div class="card-sub mb-8">{{ t('sentimentSub') }}</div>
              <div v-if="!plan.headlines.length" class="empty small">{{ t('noNews') }}</div>
              <div class="news" v-for="h in plan.headlines" :key="h.id">
                <div class="between">
                  <div class="news-title">{{ lang === 'zh' ? h.title_zh : h.title_en }}</div>
                  <span class="chip" :class="h.label === 'positive' ? 'ok' : (h.label === 'negative' ? 'danger' : '')">{{ h.score > 0 ? '+' : '' }}{{ h.score }}</span>
                </div>
                <div class="news-meta">
                  <span class="faint tiny">{{ h.date }}</span>
                  <span class="tiny faint" v-if="h.hits.length">{{ t('hits') }}: {{ h.hits.join(', ') }}</span>
                  <span class="tiny faint">{{ t('impact') }}: {{ impactText(h.impact) }}</span>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('pcaTitle') }}</div><div class="spacer"></div><span class="chip">{{ UI.pct(plan.pca.explained_ratio[0]) }} / {{ UI.pct(plan.pca.explained_ratio[1]) }}</span></div>
              <div class="card-sub mb-8">{{ t('pcaSub') }}</div>
              <div class="table-wrap">
                <table class="table">
                  <thead><tr><th>{{ t('asset') }}</th><th>{{ t('pc1') }}</th><th>{{ t('pc2') }}</th></tr></thead>
                  <tbody>
                    <tr v-for="l in plan.pca.loadings" :key="l.id">
                      <td>{{ lang === 'zh' ? l.zh : l.en }}</td>
                      <td class="num">{{ l.pc1 }}</td>
                      <td class="num">{{ l.pc2 }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="legend mt-12">
                <span><i style="background:var(--accent)"></i>{{ t('pc1') }} · {{ lang === 'zh' ? plan.pca.pc1_zh : plan.pca.pc1_en }} · {{ UI.pct(plan.pca.explained_ratio[0]) }}</span>
                <span><i style="background:var(--accent-2)"></i>{{ t('pc2') }} · {{ lang === 'zh' ? plan.pca.pc2_zh : plan.pca.pc2_en }} · {{ UI.pct(plan.pca.explained_ratio[1]) }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('disclaimer') }}</div>
              <div class="small faint">{{ lang === 'zh' ? plan.disclaimer_zh : plan.disclaimer_en }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card" v-if="!history.length">
          <div class="empty"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div><button class="btn mt-12" @click="go('assess')">{{ t('goAssess') }}</button></div>
        </div>
        <div class="grid cols-3" v-else>
          <div class="card history-card" v-for="h in history" :key="h.id">
            <div class="between">
              <span class="chip" :class="profileClass(h.profile)">{{ h.profile }}</span>
              <span class="tiny faint">{{ UI.fmtDate(h.created_at) }}</span>
            </div>
            <div class="small mt-8">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
            <div class="row wrap mt-12">
              <span class="chip">{{ t('score') }} {{ h.score }}</span>
              <span class="chip">{{ t('expectedReturn') }} {{ UI.pct(h.expected_return) }}</span>
              <span class="chip">{{ t('volatility') }} {{ UI.pct(h.volatility) }}</span>
            </div>
            <div class="between mt-12">
              <span class="tiny faint">{{ h.monthly }} {{ t('perMonth') }} · {{ h.years }} {{ t('years10') }}</span>
              <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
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
          <div class="stat"><div class="k">{{ t('totalRecords') }}</div><div class="v">{{ stats.records.total }}</div><div class="d">{{ Object.keys(stats.records.kinds).length }} kinds</div></div>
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
    });                                                                             // 应用配置结束

    app.mount("#app");                                                              // 挂载到 #app
})();                                                                             // IIFE 结束
