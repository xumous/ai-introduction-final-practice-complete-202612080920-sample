// app.js —— “罕见病辅助诊断记录分析”前端单页应用（Vue 3 全局构建，零打包工具）。
//
// 结构：双语字典 → Vue 应用（登录 / 鉴别诊断 / 疾病知识库 / 历史 / 设置 / 管理端）。
// 所有请求都走 UI.request（自动附带 Bearer 令牌、统一错误处理、401 回登录页）。

(function () {                                                                   // IIFE：隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navAnalyze: "Differential diagnosis",
            navKnowledge: "Disease library",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            analyzeTitle: "Bayesian differential diagnosis",
            analyzeSub: "Pick phenotypes (or describe them in words). Priors come from prevalence, likelihoods from phenotype frequencies, and the posterior is normalised over 18 rare diseases.",
            selectSymptoms: "Select phenotypes",
            searchSymptoms: "Search a symptom…",
            selected: "Selected phenotypes",
            freeText: "Or describe it in your own words",
            freeTextHint: "e.g. tall, long fingers, lens dislocation (mapped to the phenotype vocabulary)",
            age: "Age (optional)",
            sex: "Sex (optional)",
            analyse: "Run analysis",
            analysing: "Analysing…",
            clear: "Clear",
            topTitle: "Top 5 hypotheses",
            noResult: "No analysis yet",
            noResultHint: "Pick at least one phenotype, then run the analysis.",
            posterior: "Posterior",
            prior: "Prior",
            cosine: "Cosine",
            coverage: "Evidence coverage",
            missingKey: "Missing key phenotypes",
            matched: "Matched phenotypes",
            tests: "Suggested confirmatory tests",
            specialty: "Referral",
            gene: "Gene",
            prevalence: "Prevalence",
            urgencyRules: "Clinical rules triggered",
            related: "Diseases sharing phenotypes",
            graph: "Knowledge-graph paths",
            uncertainty: "Uncertainty",
            disclaimer: "Boundary",
            boundary1: "Hypothesis ranking, not a diagnosis",
            boundary2: "Rare disease confirmation needs a clinician",
            boundary3: "No data leaves this machine",
            methodNote: "prior = prevalence · likelihood = phenotype frequency · posterior = normalised Bayes",
            knowledgeTitle: "Rare disease library",
            knowledgeSub: "18 built-in rare diseases with prevalence, phenotypes, confirmatory tests and referral direction.",
            phenotypes: "phenotypes",
            detail: "Details",
            close: "Close",
            onset: "Typical onset",
            inheritance: "Inheritance",
            sharedWith: "Shares phenotypes with",
            neighbours: "Knowledge-graph neighbours",
            freq: "frequency",
            historyTitle: "Analysis history",
            historySub: "Every analysis is stored with its leading hypothesis and triggered rules.",
            distribution: "Leading hypothesis distribution",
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
            adminAuditSub: "Authentication and analysis events, newest first.",
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detailCol: "Detail",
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
            authTitle: "Bayesian differential diagnosis for atypical presentations.",
            authSub: "18 rare diseases, phenotype frequencies as likelihoods, prevalence as priors, plus a knowledge graph and a clinical rule engine — all offline.",
            authPoint1: "Normalised posterior over 18 rare diseases",
            authPoint2: "Evidence coverage and missing key phenotypes",
            authPoint3: "Knowledge graph and rule-based test suggestions",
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
            guestNote: "Sign in to save your analyses",
            welcomeUser: "Signed in as",
            cancel: "Cancel",
            confirm: "Confirm",
            ok: "OK",
            refresh: "Refresh",
            emergency: "Emergency",
            urgent: "Urgent",
            info: "Info",
            summary: "Summary",
            total: "diseases",
            noData: "No data",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navAnalyze: "鉴别诊断",
            navKnowledge: "疾病知识库",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            analyzeTitle: "贝叶斯鉴别诊断",
            analyzeSub: "选择表型（或用文字描述）。先验来自患病率，似然来自表型频率，后验在 18 种罕见病上归一化。",
            selectSymptoms: "选择表型",
            searchSymptoms: "搜索症状…",
            selected: "已选表型",
            freeText: "或者用自己的话描述",
            freeTextHint: "例如：身材高大、手指细长、晶状体脱位（会映射到表型词表）",
            age: "年龄（可选）",
            sex: "性别（可选）",
            analyse: "开始分析",
            analysing: "分析中…",
            clear: "清空",
            topTitle: "Top 5 假设",
            noResult: "还没有分析",
            noResultHint: "至少选择一个表型，然后开始分析。",
            posterior: "后验概率",
            prior: "先验",
            cosine: "余弦相似",
            coverage: "证据覆盖度",
            missingKey: "缺失的关键表型",
            matched: "命中的表型",
            tests: "建议补充检查",
            specialty: "就诊方向",
            gene: "基因",
            prevalence: "患病率",
            urgencyRules: "触发的临床规则",
            related: "表型重叠的疾病",
            graph: "知识图谱路径",
            uncertainty: "不确定性",
            disclaimer: "边界",
            boundary1: "只是假设排序，不是诊断",
            boundary2: "罕见病确诊必须由医生完成",
            boundary3: "数据不离开本机",
            methodNote: "先验 = 患病率 · 似然 = 表型频率 · 后验 = 归一化贝叶斯",
            knowledgeTitle: "罕见病知识库",
            knowledgeSub: "内置 18 种罕见病，含患病率、表型、确诊检查与就诊方向。",
            phenotypes: "个表型",
            detail: "详情",
            close: "关闭",
            onset: "典型起病",
            inheritance: "遗传方式",
            sharedWith: "表型重叠疾病",
            neighbours: "知识图谱邻居",
            freq: "出现频率",
            historyTitle: "分析历史",
            historySub: "每次分析都会记录首位假设与触发的规则。",
            distribution: "首位假设分布",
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
            adminAuditSub: "登录与分析事件，最新在前。",
            exportCsv: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detailCol: "详情",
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
            authTitle: "面向非典型症状的贝叶斯鉴别诊断。",
            authSub: "18 种罕见病、以表型频率为似然、以患病率为先验，配合知识图谱与临床规则引擎——全部离线运行。",
            authPoint1: "在 18 种罕见病上归一化的后验概率",
            authPoint2: "证据覆盖度与缺失关键表型",
            authPoint3: "知识图谱与规则驱动的检查建议",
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
            guestNote: "登录后可保存分析记录",
            welcomeUser: "当前登录",
            cancel: "取消",
            confirm: "确认",
            ok: "好",
            refresh: "刷新",
            emergency: "急症",
            urgent: "紧急",
            info: "提示",
            summary: "结论",
            total: "疾病",
            noData: "暂无数据",
        },
    };                                                                             // 字典结束

    // 页面 -> 顶栏标题键
    const PAGE_TITLE = {
        analyze: "analyzeTitle", knowledge: "knowledgeTitle", history: "historyTitle",
        settings: "settingsTitle", users: "adminUsers", audit: "adminAudit", stats: "adminStats"
    };

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Rare Disease Assistant",
                name_zh: "罕见病辅助诊断记录分析",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17840,
                version: "1.0.0",
                accent: "#7c3aed",
                accent2: "#ec4899"
            });
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 用户
            const page = ref("analyze");                                                // 当前页
            const authMode = ref("login");                                              // 登录/注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证中

            // ---------------- 分析状态
            const groups = ref([]);                                                     // 症状分组
            const activeCat = ref("skin");                                              // 当前类别
            const search = ref("");                                                     // 搜索词
            const selected = ref([]);                                                   // 已选症状
            const freeText = ref("");                                                   // 自由文本
            const age = ref("");                                                        // 年龄
            const sex = ref("");                                                        // 性别
            const result = ref(null);                                                   // 分析结果
            const busy = ref(false);                                                    // 请求中

            // ---------------- 知识库状态
            const diseases = ref([]);                                                   // 疾病列表
            const detail = ref(null);                                                   // 详情
            const detailOpen = ref(false);                                              // 详情弹窗

            // ---------------- 历史 / 管理状态
            const historyItems = ref([]);                                               // 历史
            const distribution = ref([]);                                               // 分布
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
                return t(PAGE_TITLE[page.value] || "analyzeTitle");
            });  // 顶栏标题
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });   // 管理员
            const navGroups = computed(function () {                                    // 侧边导航
                const items = [                                                           // 业务项
                    {id: "analyze", icon: "⚗", key: "navAnalyze"},                          // 分析
                    {id: "knowledge", icon: "▤", key: "navKnowledge"},                      // 知识库
                    {id: "history", icon: "◷", key: "navHistory"},                          // 历史
                ];
                const groupsList = [{label: t("navAnalyze"), items: items}];             // 第一组
                if (isAdmin.value) {                                                      // 管理组
                    groupsList.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });
                }
                groupsList.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groupsList;                                                        // 返回
            });
            const visibleItems = computed(function () {                                 // 当前类别下的症状
                const text = search.value.trim().toLowerCase();                            // 搜索词
                if (text) {                                                               // 有搜索：跨类别
                    const out = [];                                                         // 结果
                    groups.value.forEach(function (group) {                                  // 遍历分组
                        group.items.forEach(function (item) {                                  // 遍历症状
                            if (item.en.toLowerCase().indexOf(text) >= 0 || item.zh.indexOf(text) >= 0) {
                                out.push(item);
                            }  // 命中
                        });
                    });
                    return out;                                                             // 返回
                }
                const group = groups.value.find(function (g) {
                    return g.id === activeCat.value;
                });  // 当前分组
                return group ? group.items : [];                                           // 返回
            });
            const probabilityChart = computed(function () {                             // Top5 概率柱状图
                if (!result.value) {
                    return "";
                }                                          // 无结果
                const items = result.value.top.map(function (item, index) {                 // 转图表项
                    return {
                        label: localText(item.en, item.zh), value: item.posterior * 100,   // 标签与百分比
                        color: index === 0 ? "var(--accent-2)" : ""
                    };                    // 首位高亮
                });
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            });
            const topOne = computed(function () {                                       // 首位假设
                return result.value && result.value.top.length ? result.value.top[0] : null; // 取第一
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
                if (target === "knowledge") {
                    loadDiseases();
                }                            // 知识库
                if (target === "history") {
                    loadHistory();
                }                               // 历史
                if (target === "users") {
                    loadUsers();
                }                                   // 用户
                if (target === "audit") {
                    loadAudit();
                }                                   // 审计
                if (target === "stats") {
                    loadStats();
                }                                   // 统计
                window.scrollTo({top: 0, behavior: "smooth"});                            // 回顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                         // 首字母
            function symptomName(item) {
                return localText(item.en, item.zh);
            }             // 症状名
            function toggleSymptom(id) {                                                // 选中 / 取消症状
                const index = selected.value.indexOf(id);                                  // 查找
                if (index >= 0) {
                    selected.value.splice(index, 1);
                }                        // 取消
                else {                                                                     // 选中
                    if (selected.value.length >= 20) {
                        UI.toast("At most 20 phenotypes", "warn");
                        return;
                    }  // 上限
                    selected.value.push(id);                                                  // 加入
                }
            }

            function selectedLabel(id) {                                                // 已选症状名
                for (let i = 0; i < groups.value.length; i += 1) {                         // 遍历分组
                    const found = groups.value[i].items.find(function (item) {
                        return item.id === id;
                    });  // 查找
                    if (found) {
                        return localText(found.en, found.zh);
                    }                      // 返回
                }
                return id;                                                                 // 兜底
            }

            function ruleLevelClass(level) {                                            // 规则等级样式
                if (level === "emergency") {
                    return "danger";
                }                            // 急症
                if (level === "urgent") {
                    return "warn";
                }                                 // 紧急
                return "accent";                                                           // 提示
            }

            function pathText(path) {                                                   // 图谱路径文本
                if (!path || !path.nodes || !path.nodes.length) {
                    return "—";
                }             // 空
                return path.nodes.map(function (node) {                                     // 逐节点
                    return String(node).replace("symptom:", "").replace("disease:", "").replace("test:", "");  // 去前缀
                }).join(" → ");                                                            // 连接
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
                page.value = "analyze";                                                   // 首页
                await Promise.all([loadSymptoms(), loadDiseases()]);                       // 预热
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

            // ---------------- 分析
            async function loadSymptoms() {                                             // 读取症状词表
                try {
                    const data = await UI.get("/api/engine/symptoms");                        // 请求
                    groups.value = data.groups;                                               // 分组
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function clearAll() {                                                       // 清空表单
                selected.value = [];                                                       // 清症状
                freeText.value = "";                                                       // 清文本
                age.value = "";
                sex.value = "";                                             // 清人口学
                result.value = null;                                                       // 清结果
            }

            async function runAnalysis() {                                              // 执行分析
                if (!selected.value.length && !freeText.value.trim()) {                      // 空输入
                    UI.toast(t("noResultHint"), "warn");                                     // 提示
                    return;                                                                 // 结束
                }
                busy.value = true;                                                        // 忙碌
                try {
                    result.value = await UI.post("/api/engine/analyze", {                     // 请求
                        symptoms: selected.value, free_text: freeText.value,                     // 症状与文本
                        age: age.value === "" ? null : Number(age.value),                       // 年龄
                        sex: sex.value,                                                        // 性别
                    });
                    UI.toast(t("topTitle") + " ✓", "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    busy.value = false;
                }                                            // 收尾
            }

            function exportResult() {                                                  // 导出 JSON
                if (!result.value) {
                    return;
                }                                             // 无结果
                UI.download("rare-disease-analysis.json", JSON.stringify(result.value, null, 2), "application/json");  // 下载
            }

            // ---------------- 知识库
            async function loadDiseases() {                                            // 读取疾病列表
                try {
                    const data = await UI.get("/api/engine/diseases");                        // 请求
                    diseases.value = data.diseases;                                           // 列表
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function openDisease(id) {                                           // 打开详情
                try {
                    detail.value = await UI.get("/api/engine/diseases/" + encodeURIComponent(id));  // 请求
                    detailOpen.value = true;                                                  // 打开弹窗
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            function closeDetail() {
                detailOpen.value = false;
            }                        // 关闭详情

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
                UI.onUnauthorized = handleUnauthorized;                                   // 401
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
                await loadSymptoms();                                                      // 症状词表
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
                    return "rgba(124,58,237,0.14)";
                }                               // 默认
                const n = parseInt(m[1], 16);                                             // 数字
                return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + ",0.14)";  // 返回
            }

            // ---------------- 暴露给模板
            return {                                                                    // 返回值
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,   // 基础
                groups, activeCat, search, selected, freeText, age, sex, result, busy,            // 分析
                diseases, detail, detailOpen,                                                    // 知识库
                historyItems, distribution,                                                      // 历史
                users, userStats, audit, stats, pwdForm, feedback,                                // 管理
                navGroups, pageTitle, isAdmin, visibleItems, probabilityChart, topOne,            // 计算属性
                toggleLang, toggleTheme, go, initials, symptomName, toggleSymptom, selectedLabel,  // 工具
                ruleLevelClass, pathText,                                                         // 工具
                submitAuth, logout, loadSymptoms, clearAll, runAnalysis, exportResult,            // 分析方法
                loadDiseases, openDisease, closeDetail,                                           // 知识库
                loadHistory, deleteRecord, updatePassword, submitFeedback,                        // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,                // 管理
                loadAudit, exportAudit, loadStats, actionBars,                                    // 管理
            };                                                                          // 结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">RD</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Introduction to AI · Practice 10</div>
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
      <div class="brand-mark">RD</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 10 · Rare disease</div>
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
      <!-- ================= 鉴别诊断 ================= -->
      <section v-if="page === 'analyze'" class="fade-in">
        <div class="page-head"><h2>{{ t('analyzeTitle') }}</h2><p>{{ t('analyzeSub') }}</p></div>
        <div class="boundary">
          <b>{{ t('disclaimer') }}</b><span class="sep">·</span>{{ t('boundary1') }}
          <span class="sep">·</span>{{ t('boundary2') }}<span class="sep">·</span>{{ t('boundary3') }}
        </div>

        <div class="grid side mt-16">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('selectSymptoms') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="clearAll">{{ t('clear') }}</button>
            </div>
            <div class="field">
              <input class="input" v-model="search" :placeholder="t('searchSymptoms')" />
            </div>
            <div class="cat-row">
              <button class="tag" v-for="g in groups" :key="g.id" :class="{ on: activeCat === g.id && !search }" @click="activeCat = g.id; search = ''">
                {{ lang === 'zh' ? g.zh : g.en }}
              </button>
            </div>
            <div class="symptom-grid">
              <button class="symptom" v-for="item in visibleItems" :key="item.id"
                      :class="{ on: selected.indexOf(item.id) >= 0 }" @click="toggleSymptom(item.id)">
                {{ symptomName(item) }}
              </button>
            </div>
            <div class="divider"></div>
            <div class="field">
              <label class="label">{{ t('freeText') }}</label>
              <textarea class="textarea note" v-model="freeText" :placeholder="t('freeTextHint')"></textarea>
            </div>
            <div class="grid cols-2">
              <div class="field">
                <label class="label">{{ t('age') }}</label>
                <input class="input" type="number" min="0" max="110" v-model="age" />
              </div>
              <div class="field">
                <label class="label">{{ t('sex') }}</label>
                <select class="select" v-model="sex">
                  <option value=""></option>
                  <option value="female">female / 女</option>
                  <option value="male">male / 男</option>
                </select>
              </div>
            </div>
            <div class="between">
              <div class="row wrap">
                <span class="chip accent" v-for="id in selected" :key="id" @click="toggleSymptom(id)" style="cursor:pointer">{{ selectedLabel(id) }} ×</span>
              </div>
              <button class="btn primary" @click="runAnalysis" :disabled="busy">{{ busy ? t('analysing') : t('analyse') }}</button>
            </div>
            <div class="tiny faint mt-8">{{ t('methodNote') }}</div>
          </div>

          <div class="card">
            <div class="empty" v-if="!result">
              <div class="big">⚗</div>
              <div class="bold">{{ t('noResult') }}</div>
              <div class="small">{{ t('noResultHint') }}</div>
            </div>
            <div v-else class="fade-in">
              <div class="between mb-8">
                <div class="card-title">{{ t('topTitle') }}</div>
                <button class="btn sm ghost" @click="exportResult">JSON</button>
              </div>
              <div class="top-list">
                <div class="top-item" v-for="(item, i) in result.top" :key="item.id" :class="{ first: i === 0 }" @click="openDisease(item.id)">
                  <div class="between">
                    <div class="row">
                      <span class="rank">{{ i + 1 }}</span>
                      <span class="bold small">{{ localText(item.en, item.zh) }}</span>
                    </div>
                    <div class="row">
                      <span class="chip accent">{{ UI.pct(item.posterior, 1) }}</span>
                      <span class="chip">{{ t('prior') }} {{ UI.pct(item.prior, 2) }}</span>
                      <span class="chip">{{ t('cosine') }} {{ item.cosine }}</span>
                    </div>
                  </div>
                  <div class="bar mt-8"><i :style="{ width: Math.min(100, item.posterior * 100) + '%' }"></i></div>
                  <div class="tiny faint mt-8">{{ t('coverage') }} {{ Math.round(item.coverage * 100) }}% · {{ t('gene') }} {{ item.gene }} · {{ t('prevalence') }} {{ localText(item.prev_en, item.prev_zh) }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('topTitle') }} · chart</div>
              <div v-html="probabilityChart"></div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('uncertainty') }}</div>
              <div class="small warn-text">{{ localText(result.uncertainty_en, result.uncertainty_zh) }}</div>
              <div class="tiny faint mt-8">{{ lang === 'zh' ? result.disclaimer_zh : result.disclaimer_en }}</div>
            </div>
          </div>
        </div>

        <div class="grid cols-2 mt-16" v-if="result">
          <div class="card">
            <div class="card-title mb-8">{{ t('matched') }} · {{ t('missingKey') }}</div>
            <div class="ev-row" v-for="item in result.top.slice(0, 3)" :key="'ev-' + item.id">
              <div class="bold small">{{ localText(item.en, item.zh) }}</div>
              <div class="tag-list mt-8">
                <span class="chip ok" v-for="m in item.matched" :key="'m-' + m.id">{{ symptomName(m) }}</span>
                <span class="chip danger" v-for="m in item.missing_key" :key="'x-' + m.id">{{ symptomName(m) }} · {{ Math.round(m.freq * 100) }}%</span>
              </div>
            </div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('tests') }}</div>
              <div class="test-row" v-for="(test, i) in result.tests" :key="i">
                <span class="small">{{ lang === 'zh' ? test.zh : test.en }}</span>
                <span class="chip">{{ localText(test.from_en, test.from_zh) }}</span>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('urgencyRules') }}</div>
              <div class="empty" v-if="!result.rules.length"><div class="small faint">{{ t('noData') }}</div></div>
              <div class="rule" v-for="rule in result.rules" :key="rule.id" :class="ruleLevelClass(rule.level)">
                <span class="chip" :class="ruleLevelClass(rule.level)">{{ t(rule.level) }}</span>
                <div class="small muted mt-8">{{ lang === 'zh' ? rule.zh : rule.en }}</div>
              </div>
            </div>
          </div>
        </div>

        <div class="grid cols-2 mt-16" v-if="result">
          <div class="card">
            <div class="card-title mb-8">{{ t('graph') }}</div>
            <div class="path-row" v-for="(p, i) in result.graph.paths" :key="i">
              <span class="mono">{{ pathText(p) }}</span>
            </div>
            <div class="tag-list mt-8">
              <span class="chip" v-for="node in result.graph.nodes.slice(0, 14)" :key="node.id">{{ localText(node.label, node.label_zh) }}</span>
            </div>
            <div class="tiny faint mt-8">{{ result.graph.nodes.length }} nodes · {{ result.graph.edges.length }} edges</div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('related') }}</div>
            <div class="empty" v-if="!result.related.length"><div class="small faint">{{ t('noData') }}</div></div>
            <div class="dist-row" v-for="rel in result.related" :key="rel.id" @click="openDisease(rel.id)" style="cursor:pointer">
              <span class="small">{{ localText(rel.en, rel.zh) }}</span>
              <span class="bar"><i :style="{ width: Math.min(100, rel.shared * 12) + '%' }"></i></span>
              <span class="chip">{{ rel.shared }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 疾病知识库 ================= -->
      <section v-if="page === 'knowledge'" class="fade-in">
        <div class="page-head"><h2>{{ t('knowledgeTitle') }}</h2><p>{{ t('knowledgeSub') }}</p></div>
        <div class="grid cols-3">
          <div class="card disease-card" v-for="d in diseases" :key="d.id" @click="openDisease(d.id)">
            <div class="between">
              <div class="bold small">{{ localText(d.en, d.zh) }}</div>
              <span class="chip accent">{{ d.phenotype_count }} {{ t('phenotypes') }}</span>
            </div>
            <div class="tiny faint mt-8">{{ t('gene') }}: {{ d.gene }}</div>
            <div class="tiny faint">{{ t('prevalence') }}: {{ localText(d.prev_en, d.prev_zh) }}</div>
            <div class="tiny faint">{{ t('onset') }}: {{ localText(d.onset_en, d.onset_zh) }}</div>
            <div class="tiny faint">{{ t('specialty') }}: {{ localText(d.specialty_en, d.specialty_zh) }}</div>
            <div class="hl tiny mt-8">{{ t('detail') }} →</div>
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
                  <div class="t">{{ UI.fmtDate(item.at) }} · {{ item.symptom_count }} phenotypes</div>
                  <button class="btn sm ghost" @click="deleteRecord(item)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ localText(item.top_en, item.top_zh) }} · {{ UI.pct(item.posterior, 1) }}</div>
                <div class="tag-list mt-8">
                  <span class="chip" v-for="s in item.symptoms" :key="s.id">{{ symptomName(s) }}</span>
                </div>
                <div class="tiny faint mt-8" v-if="item.rule_ids.length">{{ t('urgencyRules') }}: {{ item.rule_ids.join(', ') }}</div>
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
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('user') }}</th><th>{{ t('action') }}</th><th>{{ t('detailCol') }}</th></tr></thead>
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

<!-- ================= 疾病详情弹窗 ================= -->
<div class="modal-mask" v-if="detailOpen" @click.self="closeDetail">
  <div class="modal wide">
    <div class="between">
      <h3>{{ detail ? localText(detail.en, detail.zh) : '' }}</h3>
      <button class="icon-btn" @click="closeDetail">✕</button>
    </div>
    <div class="body" v-if="detail">
      <div class="kv mb-16">
        <dt>{{ t('gene') }}</dt><dd class="mono">{{ detail.gene }}</dd>
        <dt>{{ t('prevalence') }}</dt><dd>{{ localText(detail.prev_en, detail.prev_zh) }}</dd>
        <dt>{{ t('onset') }}</dt><dd>{{ localText(detail.onset_en, detail.onset_zh) }}</dd>
        <dt>{{ t('inheritance') }}</dt><dd>{{ localText(detail.inheritance_en, detail.inheritance_zh) }}</dd>
        <dt>{{ t('specialty') }}</dt><dd>{{ localText(detail.specialty_en, detail.specialty_zh) }}</dd>
      </div>
      <div class="card-title mb-8">{{ t('phenotypes') }}</div>
      <div class="pheno-row" v-for="p in detail.phenotypes" :key="p.id">
        <span class="small">{{ localText(p.en, p.zh) }}</span>
        <span class="bar"><i :style="{ width: (p.freq * 100) + '%' }"></i></span>
        <span class="chip">{{ Math.round(p.freq * 100) }}%</span>
      </div>
      <div class="divider"></div>
      <div class="card-title mb-8">{{ t('tests') }}</div>
      <div class="col small muted">
        <div v-for="(test, i) in detail.tests" :key="i">• {{ lang === 'zh' ? test.zh : test.en }}</div>
      </div>
      <div class="divider"></div>
      <div class="card-title mb-8">{{ t('sharedWith') }}</div>
      <div class="tag-list">
        <span class="chip" v-for="s in detail.shared" :key="s.id">{{ localText(s.en, s.zh) }} · {{ s.overlap }}</span>
      </div>
      <div class="divider"></div>
      <div class="small muted">{{ localText(detail.note_en, detail.note_zh) }}</div>
      <div class="tiny faint mt-8">{{ lang === 'zh' ? detail.disclaimer_zh : detail.disclaimer_en }}</div>
    </div>
    <div class="foot">
      <button class="btn" @click="closeDetail">{{ t('close') }}</button>
    </div>
  </div>
</div>
`,
    });                                                                          // 应用配置结束

    app.mount("#app");                                                            // 挂载
})();                                                                           // IIFE 结束
