// app.js —— “智能分诊导诊系统”前端单页应用（Vue 3 全局构建，零打包工具）。
//
// 结构：双语字典 → 示例病例 → Vue 应用（登录 / 分诊 / 科室与排队 / 历史 / 设置 / 管理端）。
// 所有请求都走 UI.request（自动附带 Bearer 令牌、统一错误处理、401 回登录页）。

(function () {                                                                   // IIFE：隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 常用组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navTriage: "Triage",
            navDepartments: "Departments & queues",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            triageTitle: "Symptom triage",
            triageSub: "Describe the symptoms in your own words. The naive Bayes model maps them to a department, the decision tree grades urgency, and M/M/c estimates the wait.",
            symptoms: "Symptom description",
            symptomsHint: "Include location, what makes it worse, and anything unusual (3–1200 characters).",
            age: "Age",
            duration: "Duration (days)",
            severity: "Severity (1–10)",
            samples: "Example cases",
            submit: "Run triage",
            analysing: "Analysing…",
            clear: "Clear",
            result: "Triage result",
            noResult: "No result yet",
            noResultHint: "Pick an example case or describe your own symptoms, then run the triage.",
            primary: "Primary department",
            confidence: "Confidence",
            alternatives: "Alternatives",
            probability: "Department probabilities",
            urgency: "Urgency",
            queue: "Queue",
            wait: "Estimated wait",
            total: "Queue + consult",
            utilization: "Utilisation",
            servers: "Open windows",
            arrival: "Arrivals / hour",
            service: "Patients / hour / window",
            evidence: "Matched symptom terms",
            redFlags: "Red-flag symptoms detected",
            noRedFlags: "No red-flag symptom detected",
            decisionPath: "Decision-tree path",
            overridden: "Overridden by the red-flag rule",
            treeRules: "Learned decision-tree rules",
            emergencyBanner: "This looks like an emergency. Go to the emergency department now or call local emergency services.",
            unstable: "Queue unstable — add staff",
            stable: "Stable",
            minutes: "min",
            patients: "patients",
            deptTitle: "Departments and queues",
            deptSub: "Each card uses an M/M/c model with the department's arrival rate, service rate and open windows. Administrators can change the parameters.",
            waitChart: "Estimated wait by department",
            edit: "Edit parameters",
            modelTitle: "What the models learned",
            vocabSize: "Vocabulary size",
            corpusSize: "Training complaints",
            classes: "Classes",
            rules: "Rules",
            saveParams: "Save parameters",
            paramsSaved: "Department parameters saved",
            simulate: "Recalculate",
            historyTitle: "Triage history",
            historySub: "Every triage request is stored under this account with its department and urgency.",
            distribution: "Department distribution",
            noHistory: "Nothing here yet.",
            delete: "Delete",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",
            account: "Account",
            username: "Username",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Member",
            createdAt: "Created",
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
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            deleted: "Deleted",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and triage events, newest first.",
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",
            adminStats: "Analytics",
            adminStatsSub: "Accounts, records and recent activity.",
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
            authTitle: "Route symptoms to the right department, with a realistic wait.",
            authSub: "A naive Bayes text classifier, an ID3 decision tree for urgency, an M/M/c queueing model and a red-flag rule engine — all running offline.",
            authPoint1: "8 departments classified from free-text symptoms",
            authPoint2: "Red-flag rules always win over statistics",
            authPoint3: "M/M/c queueing estimates for every department",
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
            guestNote: "Sign in to save your triage history",
            welcomeUser: "Signed in as",
            cancel: "Cancel",
            confirm: "Confirm",
            ok: "OK",
            refresh: "Refresh",
            routine: "Routine",
            semi_urgent: "Semi-urgent",
            urgent: "Urgent",
            emergency: "Emergency",
            disclaimer: "Boundary",
            boundary1: "Suggestion, not a diagnosis",
            boundary2: "Red flags always override the model",
            boundary3: "No data leaves this machine",
            summary: "Summary",
            fast: "Faster",
            slow: "Slower",
            disclaimerText: "Disclaimer",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navTriage: "分诊",
            navDepartments: "科室与排队",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            triageTitle: "症状分诊",
            triageSub: "用自己的话描述症状：朴素贝叶斯把它映射到科室，决策树给出紧急度，M/M/c 排队模型估算等待时间。",
            symptoms: "症状描述",
            symptomsHint: "写清部位、什么情况下加重，以及任何异常（3–1200 字）。",
            age: "年龄",
            duration: "病程（天）",
            severity: "自评严重度（1–10）",
            samples: "示例病例",
            submit: "开始分诊",
            analysing: "分析中…",
            clear: "清空",
            result: "分诊结果",
            noResult: "还没有结果",
            noResultHint: "点一个示例病例，或描述自己的症状后开始分诊。",
            primary: "主科室",
            confidence: "置信度",
            alternatives: "备选科室",
            probability: "科室概率分布",
            urgency: "紧急度",
            queue: "排队",
            wait: "预计等待",
            total: "排队 + 就诊",
            utilization: "容量利用率",
            servers: "开放窗口",
            arrival: "到达率/小时",
            service: "单窗口服务率/小时",
            evidence: "命中的症状词",
            redFlags: "检测到红旗症状",
            noRedFlags: "未检测到红旗症状",
            decisionPath: "决策树判定路径",
            overridden: "已被红旗规则覆盖",
            treeRules: "决策树学到的规则",
            emergencyBanner: "这看起来是急症，请立即前往急诊或拨打当地急救电话。",
            unstable: "排队不稳定——需要加开窗口",
            stable: "稳定",
            minutes: "分钟",
            patients: "人",
            deptTitle: "科室与排队",
            deptSub: "每张卡片用该科室的到达率、服务率与窗口数做 M/M/c 计算。管理员可以修改参数。",
            waitChart: "各科室预计等待时间",
            edit: "修改参数",
            modelTitle: "模型学到了什么",
            vocabSize: "词表大小",
            corpusSize: "训练主诉条数",
            classes: "类别",
            rules: "规则",
            saveParams: "保存参数",
            paramsSaved: "科室参数已保存",
            simulate: "重新计算",
            historyTitle: "分诊历史",
            historySub: "每次分诊都会连同科室与紧急度保存在当前账号下。",
            distribution: "科室分布",
            noHistory: "暂无记录。",
            delete: "删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            username: "用户名",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "成员",
            createdAt: "创建于",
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
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            deleted: "已删除",
            adminAudit: "审计日志",
            adminAuditSub: "登录与分诊事件，最新在前。",
            exportCsv: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detail: "详情",
            noAudit: "暂无事件。",
            adminStats: "数据统计",
            adminStatsSub: "账号、业务记录与近期活跃度。",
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
            authTitle: "把症状分到正确的科室，并给出真实的等待时间。",
            authSub: "朴素贝叶斯文本分类、ID3 决策树判紧急度、M/M/c 排队模型与红旗规则引擎——全部离线运行。",
            authPoint1: "从自由文本分到 8 个科室",
            authPoint2: "红旗规则永远优先于统计结果",
            authPoint3: "每个科室都有 M/M/c 排队估算",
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
            guestNote: "登录后可保存分诊历史",
            welcomeUser: "当前登录",
            cancel: "取消",
            confirm: "确认",
            ok: "好",
            refresh: "刷新",
            routine: "普通",
            semi_urgent: "次急",
            urgent: "紧急",
            emergency: "危重",
            disclaimer: "边界",
            boundary1: "只是建议，不是诊断",
            boundary2: "红旗症状永远覆盖模型结论",
            boundary3: "数据不离开本机",
            summary: "结论",
            fast: "较快",
            slow: "较慢",
            disclaimerText: "免责声明",
        },
    };                                                                             // 字典结束

    // 内置示例病例：覆盖不同科室与紧急度，保证离线也能完整演示。
    const SAMPLES = [                                                              // 示例数组
        {
            name_en: "Chest pain", name_zh: "胸痛伴气短",                                // 急症
            symptoms: "chest pain with shortness of breath and sweating", age: 58, duration_days: 1, severity: 9
        },
        {
            name_en: "Child with fever",
            name_zh: "儿童发热出疹",                        // 儿科
            symptoms: "my child has fever and a rash all over, crying and refusing milk",
            age: 4,
            duration_days: 2,
            severity: 6
        },
        {
            name_en: "Itchy rash", name_zh: "皮肤瘙痒皮疹",                              // 皮肤科
            symptoms: "itchy rash on both arms for two weeks, worse at night", age: 27, duration_days: 14, severity: 3
        },
        {
            name_en: "Menstrual pain", name_zh: "痛经与月经不调",                        // 妇科
            symptoms: "menstrual pain and irregular period for three months", age: 24, duration_days: 90, severity: 4
        },
        {
            name_en: "Sore throat",
            name_zh: "咽痛鼻塞",                                 // 耳鼻喉
            symptoms: "sore throat and blocked nose with yellow mucus for five days",
            age: 31,
            duration_days: 5,
            severity: 4
        },
    ];                                                                             // 示例结束

    // 页面 -> 顶栏标题键
    const PAGE_TITLE = {
        triage: "triageTitle", departments: "deptTitle", history: "historyTitle",
        settings: "settingsTitle", users: "adminUsers", audit: "adminAudit", stats: "adminStats"
    };

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Smart Triage",
                name_zh: "智能分诊导诊系统",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17839,
                version: "1.0.0",
                accent: "#0284c7",
                accent2: "#f59e0b"
            });
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 用户
            const page = ref("triage");                                                 // 当前页
            const authMode = ref("login");                                              // 登录/注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证中

            // ---------------- 分诊状态
            const form = reactive({symptoms: "", age: 32, duration_days: 3, severity: 5});  // 表单
            const result = ref(null);                                                   // 分诊结果
            const busy = ref(false);                                                    // 请求中
            const sampleIndex = ref(-1);                                                // 选中的示例

            // ---------------- 科室 / 排队状态
            const departments = ref([]);                                                // 科室列表
            const deptMeta = ref({avg_wait: 0, busiest: null});                        // 汇总
            const modelInfo = ref(null);                                                // 模型信息

            // ---------------- 历史 / 管理状态
            const historyItems = ref([]);                                               // 历史
            const distribution = ref([]);                                               // 科室分布
            const users = ref([]);                                                      // 用户
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘
            const pwdForm = reactive({old_password: "", new_password: ""});             // 改密
            const feedback = reactive({rating: 5, comment: ""});                        // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                     // 按语言
            };
            const pageTitle = computed(function () {
                return t(PAGE_TITLE[page.value] || "triageTitle");
            });  // 顶栏标题
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });   // 管理员
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{                                                         // 业务组
                    label: t("navTriage"),                                                  // 组名
                    items: [                                                                // 项目
                        {id: "triage", icon: "✚", key: "navTriage"},                         // 分诊
                        {id: "departments", icon: "▤", key: "navDepartments"},                // 科室
                        {id: "history", icon: "◷", key: "navHistory"},                        // 历史
                    ],
                }];
                if (isAdmin.value) {                                                      // 管理组
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const probabilityChart = computed(function () {                             // 科室概率柱状图
                if (!result.value) {
                    return "";
                }                                          // 无结果
                const items = result.value.probabilities.map(function (p) {                // 转图表项
                    return {
                        label: localText(p.en, p.zh), value: p.prob * 100,                // 标签与百分比
                        color: p.id === result.value.primary.id ? "var(--accent-2)" : ""
                    };  // 主科室高亮
                });
                return UI.barChart(items, {width: 640, height: 240});                     // 画图
            });
            const waitChart = computed(function () {                                    // 各科室等待柱状图
                if (!departments.value.length) {
                    return "";
                }                              // 无数据
                const items = departments.value.map(function (d) {                          // 每个科室
                    const value = d.queue.wait_minutes === null ? 0 : d.queue.wait_minutes;    // 空值转 0
                    return {
                        label: localText(d.en, d.zh), value: value,                      // 标签与数值
                        color: d.id === deptMeta.value.busiest ? "var(--warn)" : ""
                    };     // 最忙高亮
                });
                return UI.barChart(items, {width: 640, height: 250});                     // 画图
            });
            const urgencyClass = computed(function () {                                 // 紧急度徽章样式
                if (!result.value) {
                    return "";
                }                                           // 无结果
                const level = result.value.urgency.level;                                   // 等级
                if (level === "emergency") {
                    return "danger";
                }                             // 危重
                if (level === "urgent") {
                    return "warn";
                }                                  // 紧急
                if (level === "semi_urgent") {
                    return "accent";
                }                            // 次急
                return "ok";                                                               // 普通
            });
            const showEmergency = computed(function () {                                // 是否显示急诊横幅
                return !!result.value && (result.value.urgency.level === "emergency" || result.value.red_flags.length > 0);  // 危重或有红旗
            });

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 html
            }

            function toggleTheme() {                                                    // 切主题
                theme.value = theme.value === "dark" ? "light" : "dark";                    // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function go(target) {                                                       // 跳页
                page.value = target;                                                      // 设置
                if (target === "departments") {
                    loadDepartments();
                }                       // 科室
                if (target === "history") {
                    loadHistory();
                }                               // 历史
                if (target === "users") {
                    loadUsers();
                }                                    // 用户
                if (target === "audit") {
                    loadAudit();
                }                                    // 审计
                if (target === "stats") {
                    loadStats();
                }                                    // 统计
                window.scrollTo({top: 0, behavior: "smooth"});                            // 回顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                         // 首字母
            function riskChip(level) {                                                  // 紧急度徽章
                if (level === "emergency") {
                    return "danger";
                }                            // 危重
                if (level === "urgent") {
                    return "warn";
                }                                 // 紧急
                if (level === "semi_urgent") {
                    return "accent";
                }                           // 次急
                return "ok";                                                               // 普通
            }

            function severityLabel(value) {                                             // 严重度文案
                if (value >= 9) {
                    return "9-10";
                }                                         // 极重
                if (value >= 7) {
                    return "7-8";
                }                                          // 重
                if (value >= 4) {
                    return "4-6";
                }                                          // 中
                return "1-3";                                                              // 轻
            }

            function rulesText(list) {                                                  // 规则列表转多行文本
                return (list || []).join("\n");                                            // 每行一条规则（在 setup 里拼接，避免模板中出现转义）
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                if (!authForm.username.trim()) {
                    UI.toast("Username required", "warn");
                    return;
                }  // 校验
                if (authForm.password.length < 6) {
                    UI.toast("Password must be at least 6 characters", "warn");
                    return;
                }  // 校验
                authBusy.value = true;                                                     // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                  // 登录体
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                // 令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    authBusy.value = false;
                }                                        // 收尾
            }

            async function afterLogin(userData) {                                       // 登录后
                user.value = userData;                                                    // 保存
                page.value = "triage";                                                    // 首页
                await Promise.all([loadDepartments(), loadHistory()]);                     // 预热
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }     // 通知后端
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                result.value = null;                                                      // 清结果
            }

            function handleUnauthorized() {                                             // 401
                user.value = null;                                                        // 回登录页
                UI.toast("Session expired, please sign in again", "warn");                 // 提示
            }

            // ---------------- 分诊
            function loadSample(index) {                                               // 载入示例
                const sample = SAMPLES[index];                                            // 取示例
                sampleIndex.value = index;                                                // 记录
                form.symptoms = sample.symptoms;                                          // 症状
                form.age = sample.age;                                                    // 年龄
                form.duration_days = sample.duration_days;                                // 病程
                form.severity = sample.severity;                                          // 严重度
                result.value = null;                                                      // 清旧结果
            }

            function clearForm() {                                                     // 清空表单
                form.symptoms = "";                                                       // 症状
                form.age = 32;
                form.duration_days = 3;
                form.severity = 5;                  // 默认值
                sampleIndex.value = -1;                                                   // 取消示例
                result.value = null;                                                      // 清结果
            }

            async function submitTriage() {                                            // 执行分诊
                if (form.symptoms.trim().length < 3) {
                    UI.toast(t("symptomsHint"), "warn");
                    return;
                }  // 校验
                if (form.age < 0 || form.age > 110) {
                    UI.toast(t("age") + " 0-110", "warn");
                    return;
                }   // 校验
                busy.value = true;                                                        // 忙碌
                try {
                    result.value = await UI.post("/api/engine/triage", {                     // 请求
                        symptoms: form.symptoms, age: Number(form.age),                        // 文本与年龄
                        duration_days: Number(form.duration_days),                             // 病程
                        severity: Number(form.severity),                                       // 严重度
                    });
                    UI.toast(t("result") + " ✓", "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    busy.value = false;
                }                                            // 收尾
            }

            function copyResult() {                                                    // 复制结果摘要
                if (!result.value) {
                    return;
                }                                             // 无结果
                UI.copy(localText(result.value.summary_en, result.value.summary_zh));       // 复制
            }

            function exportResult() {                                                  // 导出 JSON
                if (!result.value) {
                    return;
                }                                             // 无结果
                UI.download("triage-result.json", JSON.stringify(result.value, null, 2), "application/json");  // 下载
            }

            // ---------------- 科室与排队
            async function loadDepartments() {                                         // 读取科室
                try {
                    const data = await UI.get("/api/engine/departments");                     // 请求
                    departments.value = data.departments;                                     // 列表
                    deptMeta.value = {avg_wait: data.avg_wait, busiest: data.busiest};       // 汇总
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function loadModelInfo() {                                           // 读取模型信息
                try {
                    modelInfo.value = await UI.get("/api/engine/model");
                } catch (e) { /* 静默 */
                }  // 请求
            }

            async function editQueue(dept) {                                           // 修改科室参数
                const payload = {
                    department_id: dept.id, arrival_rate: dept.queue.arrival_rate,  // 初始值
                    service_rate: dept.queue.service_rate, servers: dept.queue.servers
                };
                const id = await UI.modal({                                               // 弹窗
                    title: t("edit") + " · " + localText(dept.en, dept.zh),                  // 标题
                    html: '<div class="field"><label class="label">' + t("arrival") + '</label><input class="input" id="q-lam" type="number" step="0.1" value="' + payload.arrival_rate + '" /></div>' +
                        '<div class="field"><label class="label">' + t("service") + '</label><input class="input" id="q-mu" type="number" step="0.1" value="' + payload.service_rate + '" /></div>' +
                        '<div class="field"><label class="label">' + t("servers") + '</label><input class="input" id="q-c" type="number" step="1" value="' + payload.servers + '" /></div>',  // 表单
                    actions: [                                                              // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                   // 取消
                        {
                            id: "ok", label: t("saveParams"), kind: "primary",                   // 保存
                            onClick: function (box) {                                            // 读表单
                                payload.arrival_rate = Number(box.querySelector("#q-lam").value);   // λ
                                payload.service_rate = Number(box.querySelector("#q-mu").value);    // μ
                                payload.servers = Number(box.querySelector("#q-c").value);          // c
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                               // 取消
                try {
                    const data = await UI.post("/api/engine/queue", {                        // 请求
                        department_id: payload.department_id, arrival_rate: payload.arrival_rate,  // 参数
                        service_rate: payload.service_rate, servers: payload.servers, save: true,   // 保存
                    });
                    departments.value = data.departments;                                     // 刷新列表
                    UI.toast(t("paramsSaved"), "ok");                                         // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 历史
            async function loadHistory() {                                             // 读取历史
                try {
                    const data = await UI.get("/api/engine/history");                         // 请求
                    historyItems.value = data.history;                                        // 列表
                    distribution.value = data.distribution;                                   // 分布
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteRecord(item) {                                        // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                  // 删除
                    historyItems.value = historyItems.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                          // 改密
                if (pwdForm.new_password.length < 6) {
                    UI.toast("New password must be at least 6 characters", "warn");
                    return;
                }  // 校验
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(data.token);                                                  // 新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                      // 清空
                    UI.toast(t("passwordUpdated"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                          // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                    // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                               // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                            // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                    // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function createUser() {                                              // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                               // 弹窗
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                              // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                   // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                   // 确认
                            onClick: function (box) {                                            // 读表单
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

            async function toggleActive(u) {                                           // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});         // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function resetUserPassword(u) {                                      // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");        // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("ok"), "ok");                                                  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteUser(u) {                                             // 删除用户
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

            async function loadAudit() {                                               // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }  // 请求
            }

            async function exportAudit() {                                             // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                    // 地址
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();  // 下载
                    URL.revokeObjectURL(url);                                                 // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadStats() {                                               // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }  // 请求
            }

            function actionBars() {                                                    // 动作分布图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                    // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                              // 挂载后
                UI.onUnauthorized = handleUnauthorized;                                   // 401 回调
                UI.setTheme(theme.value);                                                 // 主题
                document.documentElement.setAttribute("lang", lang.value);                 // 语言
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent", m.accent);
                    }     // 主色
                    if (m.accent2) {
                        document.documentElement.style.setProperty("--accent-2", m.accent2);
                    }  // 辅色
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                    }  // 淡底
                } catch (e) { /* 忽略 */
                }
                await Promise.all([loadDepartments(), loadModelInfo()]);                   // 预加载
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效
                }
            });

            function hexToSoft(hex) {                                                  // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(2,132,199,0.14)";
                }                                // 默认
                const n = parseInt(m[1], 16);                                             // 数字
                return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + ",0.14)";  // 返回
            }

            // ---------------- 暴露给模板
            return {                                                                    // 返回值
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,   // 基础
                form, result, busy, sampleIndex, SAMPLES,                                    // 分诊
                departments, deptMeta, modelInfo,                                            // 科室
                historyItems, distribution,                                                  // 历史
                users, userStats, audit, stats, pwdForm, feedback,                            // 管理
                navGroups, pageTitle, isAdmin, probabilityChart, waitChart,                   // 计算属性
                urgencyClass, showEmergency,                                                  // 状态
                toggleLang, toggleTheme, go, initials, riskChip, severityLabel, rulesText,      // 工具
                submitAuth, logout, loadSample, clearForm, submitTriage, copyResult,          // 分诊方法
                exportResult, loadDepartments, loadModelInfo, editQueue,                      // 科室方法
                loadHistory, deleteRecord, updatePassword, submitFeedback,                    // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,            // 管理
                loadAudit, exportAudit, loadStats, actionBars,                                // 管理
            };                                                                          // 结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">TR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Introduction to AI · Practice 09</div>
      </div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b></div></div>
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
      <div class="brand-mark">TR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 09 · Triage</div>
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
      <!-- ================= 分诊 ================= -->
      <section v-if="page === 'triage'" class="fade-in">
        <div class="page-head"><h2>{{ t('triageTitle') }}</h2><p>{{ t('triageSub') }}</p></div>
        <div class="boundary">
          <b>{{ t('disclaimer') }}</b><span class="sep">·</span>{{ t('boundary1') }}
          <span class="sep">·</span>{{ t('boundary2') }}<span class="sep">·</span>{{ t('boundary3') }}
        </div>

        <div class="grid side mt-16">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('symptoms') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="clearForm">{{ t('clear') }}</button>
            </div>
            <div class="samples">
              <button class="sample" v-for="(s, i) in SAMPLES" :key="i" :class="{ on: sampleIndex === i }" @click="loadSample(i)">
                {{ lang === 'zh' ? s.name_zh : s.name_en }}
              </button>
            </div>
            <div class="field">
              <label class="label">{{ t('symptoms') }}</label>
              <textarea class="textarea" v-model="form.symptoms" maxlength="1200" :placeholder="t('symptomsHint')"></textarea>
              <div class="editor-foot"><span>{{ form.symptoms.length }} / 1200</span><span class="mono" v-if="sampleIndex >= 0">{{ lang === 'zh' ? SAMPLES[sampleIndex].name_zh : SAMPLES[sampleIndex].name_en }}</span></div>
            </div>
            <div class="grid cols-3">
              <div class="field">
                <label class="label">{{ t('age') }}</label>
                <input class="input" type="number" min="0" max="110" v-model.number="form.age" />
              </div>
              <div class="field">
                <label class="label">{{ t('duration') }}</label>
                <input class="input" type="number" min="0" max="3650" v-model.number="form.duration_days" />
              </div>
              <div class="field">
                <label class="label">{{ t('severity') }} · {{ form.severity }}</label>
                <input class="range" type="range" min="1" max="10" step="1" v-model.number="form.severity" />
              </div>
            </div>
            <div class="row">
              <button class="btn primary" @click="submitTriage" :disabled="busy || !form.symptoms.trim()">{{ busy ? t('analysing') : t('submit') }}</button>
              <span class="faint small">{{ t('symptomsHint') }}</span>
            </div>
          </div>

          <div class="card">
            <div class="empty" v-if="!result">
              <div class="big">✚</div>
              <div class="bold">{{ t('noResult') }}</div>
              <div class="small">{{ t('noResultHint') }}</div>
            </div>
            <div v-else class="fade-in">
              <div class="emg-banner" v-if="showEmergency">⚠ {{ t('emergencyBanner') }}</div>
              <div class="result-top">
                <div class="dept-badge">{{ localText(result.primary.en, result.primary.zh) }}</div>
                <div class="result-meta">
                  <span class="chip accent">{{ t('confidence') }} {{ Math.round(result.primary.confidence * 100) }}%</span>
                  <span class="chip" :class="urgencyClass">{{ t('urgency') }}: {{ t(result.urgency.level) }}</span>
                  <span class="chip">{{ t('wait') }} {{ result.primary.queue.wait_minutes === null ? '—' : result.primary.queue.wait_minutes }} {{ t('minutes') }}</span>
                </div>
              </div>
              <div class="summary">{{ localText(result.summary_en, result.summary_zh) }}</div>

              <div class="divider"></div>
              <div class="grid cols-3">
                <div class="stat"><div class="k">{{ t('wait') }}</div><div class="v">{{ result.primary.queue.wait_minutes === null ? '—' : result.primary.queue.wait_minutes }}<span class="unit">{{ t('minutes') }}</span></div><div class="d">{{ t('utilization') }} {{ result.primary.queue.utilization }}</div></div>
                <div class="stat"><div class="k">{{ t('total') }}</div><div class="v">{{ result.primary.queue.total_minutes === null ? '—' : result.primary.queue.total_minutes }}<span class="unit">{{ t('minutes') }}</span></div><div class="d">{{ t('servers') }} {{ result.primary.queue.servers }}</div></div>
                <div class="stat"><div class="k">{{ t('urgency') }}</div><div class="v" style="font-size:20px">{{ t(result.urgency.level) }}</div><div class="d">{{ result.urgency.advice_en ? (lang === 'zh' ? result.urgency.advice_zh : result.urgency.advice_en) : '' }}</div></div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('probability') }}</div>
              <div v-html="probabilityChart"></div>

              <div class="divider"></div>
              <div class="between mb-8">
                <div class="card-title">{{ t('alternatives') }}</div>
                <div class="row">
                  <button class="btn sm ghost" @click="copyResult">{{ t('summary') }}</button>
                  <button class="btn sm ghost" @click="exportResult">JSON</button>
                </div>
              </div>
              <div class="alt-row" v-for="alt in result.alternatives" :key="alt.id">
                <span class="bold small">{{ localText(alt.en, alt.zh) }}</span>
                <span class="bar-wrap"><span class="bar"><i :style="{ width: (alt.confidence * 100) + '%' }"></i></span></span>
                <span class="chip">{{ Math.round(alt.confidence * 100) }}%</span>
                <span class="chip">{{ alt.wait_minutes === null ? '—' : alt.wait_minutes }} {{ t('minutes') }}</span>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('redFlags') }}</div>
              <div class="tag-list" v-if="result.red_flags.length">
                <span class="chip danger" v-for="f in result.red_flags" :key="f.id">{{ lang === 'zh' ? f.zh : f.en }}</span>
              </div>
              <div class="small faint" v-else>✓ {{ t('noRedFlags') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('decisionPath') }}</div>
              <div class="path">
                <div class="path-row" v-for="(p, i) in result.urgency.path" :key="i">
                  <span class="mono">{{ p.feature }}</span>
                  <span class="faint">{{ p.value }} {{ p.direction === 'left' ? '≤' : '>' }} {{ p.threshold }}</span>
                  <span class="chip">{{ p.direction === 'left' ? 'left' : 'right' }}</span>
                </div>
                <div class="chip accent mt-8" v-if="!result.urgency.path.length">leaf</div>
              </div>
              <div class="small warn-text mt-8" v-if="result.urgency.overridden">⚠ {{ t('overridden') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('evidence') }}</div>
              <div class="tag-list">
                <span class="chip" v-for="(e, i) in result.evidence" :key="i">{{ e }}</span>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('treeRules') }}</div>
              <div class="code small">{{ rulesText(result.tree_rules) }}</div>
              <div class="tiny faint mt-8">{{ lang === 'zh' ? result.disclaimer_zh : result.disclaimer_en }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 科室与排队 ================= -->
      <section v-if="page === 'departments'" class="fade-in">
        <div class="page-head"><h2>{{ t('deptTitle') }}</h2><p>{{ t('deptSub') }}</p></div>
        <div class="grid cols-2 mb-16">
          <div class="card">
            <div class="between mb-8">
              <div class="card-title">{{ t('waitChart') }}</div>
              <span class="chip">{{ t('wait') }} · {{ t('minutes') }}</span>
            </div>
            <div v-html="waitChart"></div>
            <div class="legend">
              <span><i style="background: var(--accent)"></i>{{ t('wait') }}</span>
              <span><i style="background: var(--warn)"></i>{{ t('slow') }}</span>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('modelTitle') }}</div>
            <div v-if="modelInfo">
              <div class="kv">
                <dt>{{ t('vocabSize') }}</dt><dd class="mono">{{ modelInfo.vocab_size }}</dd>
                <dt>{{ t('corpusSize') }}</dt><dd class="mono">{{ modelInfo.corpus_size }}</dd>
                <dt>{{ t('classes') }}</dt><dd class="mono">{{ modelInfo.classes.length }}</dd>
                <dt>{{ t('rules') }}</dt><dd class="mono">{{ modelInfo.tree_rules.length }}</dd>
              </div>
              <div class="divider"></div>
              <div class="code small scroll-y" style="max-height:180px">{{ rulesText(modelInfo.tree_rules) }}</div>
            </div>
            <div class="empty" v-else><div class="small faint">{{ t('pleaseWait') }}</div></div>
          </div>
        </div>
        <div class="grid cols-3">
          <div class="card dept-card" v-for="d in departments" :key="d.id">
            <div class="between">
              <div class="bold">{{ localText(d.en, d.zh) }}</div>
              <span class="chip" :class="d.queue.stable ? 'ok' : 'danger'">{{ d.queue.stable ? t('stable') : t('unstable') }}</span>
            </div>
            <div class="small faint dept-desc">{{ localText(d.desc_en, d.desc_zh) }}</div>
            <div class="wait-value">
              {{ d.queue.wait_minutes === null ? '—' : d.queue.wait_minutes }}<span class="unit">{{ t('minutes') }}</span>
            </div>
            <div class="meter-row">
              <span class="name">{{ t('utilization') }}</span>
              <span class="bar"><i :style="{ width: Math.min(100, (d.queue.utilization || 0) * 100) + '%' }"></i></span>
              <span class="val">{{ Math.round((d.queue.utilization || 0) * 100) }}%</span>
            </div>
            <div class="kv small mt-8">
              <dt>{{ t('arrival') }}</dt><dd class="mono">{{ d.queue.arrival_rate }}</dd>
              <dt>{{ t('service') }}</dt><dd class="mono">{{ d.queue.service_rate }}</dd>
              <dt>{{ t('servers') }}</dt><dd class="mono">{{ d.queue.servers }}</dd>
            </div>
            <div class="tiny faint mt-8">{{ localText(d.queue.note_en, d.queue.note_zh) }}</div>
            <button class="btn sm mt-12" v-if="isAdmin" @click="editQueue(d)">{{ t('edit') }}</button>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="empty" v-if="!historyItems.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="item in historyItems" :key="item.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(item.at) }} · <span class="chip" :class="riskChip(item.urgency)">{{ item.urgency }}</span></div>
                  <button class="btn sm ghost" @click="deleteRecord(item)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ localText(item.summary_en, item.summary_zh) }}</div>
                <div class="tiny faint">{{ item.symptoms }}</div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('distribution') }}</div>
            <div class="empty" v-if="!distribution.length"><div class="small faint">{{ t('noHistory') }}</div></div>
            <div class="dist-row" v-for="d in distribution" :key="d.id">
              <span class="small">{{ localText(d.en, d.zh) }}</span>
              <span class="bar"><i :style="{ width: (d.count / Math.max(1, historyItems.length) * 100) + '%' }"></i></span>
              <span class="chip">{{ d.count }}</span>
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
              <div class="seg">
                <button :class="{ on: lang === 'en' }" @click="lang !== 'en' && toggleLang()">English</button>
                <button :class="{ on: lang === 'zh' }" @click="lang !== 'zh' && toggleLang()">中文</button>
              </div>
            </div>
            <div class="between mb-16">
              <span class="small muted">{{ t('theme') }}</span>
              <div class="seg">
                <button :class="{ on: theme === 'dark' }" @click="theme !== 'dark' && toggleTheme()">{{ t('dark') }}</button>
                <button :class="{ on: theme === 'light' }" @click="theme !== 'light' && toggleTheme()">{{ t('light') }}</button>
              </div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('feedback') }}</div>
            <div class="row mb-8">
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n"
                      :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '18px' }">★</button>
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
    });                                                                          // 应用配置结束

    app.mount("#app");                                                            // 挂载
})();                                                                           // IIFE 结束
