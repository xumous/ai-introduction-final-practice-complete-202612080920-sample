// app.js —— “医疗报告解读助手”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，右上角一键切换）；
// 2. Vue 应用：登录 / 解读 / 指标词典 / 历史趋势 / 设置 / 管理端；
// 3. 所有请求通过 UI.request，统一处理令牌、错误与 401；
// 4. 安全边界：结果页常驻免责声明，首次解读弹一次确认框，紧急信号用醒目横幅。
//
// 为什么用 in-DOM 模板：EXE 必须“双击即用”，不能依赖 Node 构建链，
// 因此模板写成字符串，由本地 vue.global.prod.js 的运行时编译器解析。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 解构组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navInterpret: "Interpret a report",
            navCatalog: "Indicator dictionary",
            navHistory: "History & trends",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            interpretTitle: "Paste a lab report",
            interpretSub: "Paste blood routine, liver or metabolic results. The assistant recognises indicators, flags values outside the range, and explains them in plain language.",
            reportLabel: "Report text",
            reportPlaceholder: "WBC 12.8 10^9/L reference 3.5-9.5\nALT 86 U/L reference 7-40",
            examples: "Built-in examples",
            interpret: "Interpret",
            interpreting: "Interpreting…",
            clear: "Clear",
            saveReport: "Save to history",
            savedReport: "Saved to history",
            privacy: "Runs offline. Nothing is uploaded.",
            emptyTitle: "No interpretation yet",
            emptyHint: "Pick a built-in example on the left, or paste your own report lines, then press Interpret.",
            step1: "Paste the report",
            step2: "Check the parsed table",
            step3: "Read the plain-language cards",
            summary: "Summary",
            recognised: "Indicators recognised",
            abnormal: "Outside range",
            urgent: "Needs urgent care",
            riskTitle: "Metabolic risk",
            riskProb: "Probability",
            riskLevel: "Level",
            riskModel: "Logistic regression",
            riskNote: "Trained on 400 synthetic samples generated from a physiological model; missing features fall back to population medians and are marked.",
            contributions: "Feature contributions",
            imputed: "imputed",
            accuracy: "Training accuracy",
            samplesUsed: "Samples",
            treeRules: "Risk-level decision tree",
            treeNote: "ID3 tree on abnormal count, glucose, HbA1c and triglycerides.",
            safetyTitle: "Safety guard",
            safetyOk: "No emergency threshold triggered by the pasted text. Routine review is still recommended.",
            safetyUrgent: "Urgent signal detected — seek medical care immediately.",
            criticalItems: "Critical values",
            symptoms: "Red-flag symptoms mentioned",
            parsedTable: "Parsed indicators",
            indicator: "Indicator",
            value: "Value",
            range: "Reference range",
            status: "Status",
            sourceLine: "Line",
            within: "Within range",
            above: "Above range",
            below: "Below range",
            unknown: "Unknown",
            explanations: "Plain-language explanations",
            what: "What it is",
            meaning: "What this value means",
            advice: "What to do",
            adviceTitle: "Lifestyle suggestions",
            panels: "Affected systems",
            noAbnormal: "No value is outside its reference range.",
            disclaimer: "Disclaimer",
            disclaimerOpen: "Read the safety disclaimer",
            disclaimerOk: "I understand",
            refusedTitle: "I will not guess",
            refusedHint: "No known indicator was found in the text, so no interpretation is produced.",
            unrecognized: "Lines the parser could not attribute",
            noUnrecognized: "Every numeric line was attributed to a known indicator.",
            historyTitle: "History & trends",
            historySub: "Saved reports for this account and the trend of each indicator.",
            entries: "Saved reports",
            trends: "Indicator trends",
            noHistory: "Nothing saved yet.",
            noTrends: "Save at least one report to see trends.",
            selectTrend: "Indicator",
            points: "points",
            delete: "Delete",
            deleted: "Deleted",
            at: "At",
            catalogTitle: "Indicator dictionary",
            catalogSub: "The 20 indicators the recogniser knows, with reference ranges and bilingual explanations.",
            panel: "Panel",
            unit: "Unit",
            model: "Model card",
            engine: "Engine",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",
            feedback: "Feedback",
            rating: "Rating",
            commentLabel: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "User",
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
            authTitle: "Plain language, hard safety boundaries.",
            authSub: "It recognises 20 common lab indicators, estimates metabolic risk with a logistic regression on synthetic data, and refuses to invent values that are not in your text.",
            authPoint1: "Dictionary + regex medical NER with source line numbers",
            authPoint2: "Logistic regression and decision tree on synthetic data",
            authPoint3: "Emergency thresholds, red flags and a permanent disclaimer",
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
            guestNote: "Sign in to save reports and see trends",
            methodTitle: "AI methods used",
            about: "About this build",
            createdAt: "Created",
            required: "This field is required",
            saved: "Saved",
            loading: "Loading…",
            noCatalog: "Catalog not loaded",
            trendHint: "Reference range",
            imputedNote: "Features without a value in the report were filled with population medians (marked “imputed”).",
            riskLow: "Low",
            riskMedium: "Moderate",
            riskHigh: "High",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navInterpret: "报告解读",
            navCatalog: "指标词典",
            navHistory: "历史与趋势",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            interpretTitle: "粘贴一份检验报告",
            interpretSub: "粘贴血常规、肝功能或代谢指标。助手会识别指标、标出超出参考范围的数值，并用通俗语言解释。",
            reportLabel: "报告文本",
            reportPlaceholder: "WBC 12.8 10^9/L reference 3.5-9.5\nALT 86 U/L reference 7-40",
            examples: "内置示例",
            interpret: "开始解读",
            interpreting: "解读中…",
            clear: "清空",
            saveReport: "保存到历史",
            savedReport: "已保存到历史",
            privacy: "全程离线计算，不会上传任何内容。",
            emptyTitle: "还没有解读结果",
            emptyHint: "点击左侧示例，或粘贴自己的报告行，然后点击“开始解读”。",
            step1: "粘贴报告",
            step2: "核对解析表",
            step3: "阅读通俗解释",
            summary: "摘要",
            recognised: "识别指标数",
            abnormal: "超范围项",
            urgent: "需紧急就医",
            riskTitle: "代谢风险",
            riskProb: "风险概率",
            riskLevel: "等级",
            riskModel: "逻辑回归",
            riskNote: "模型用 400 条按生理规律生成的合成样本训练；报告中缺失的特征用人群常见中位数填充并标注。",
            contributions: "特征贡献",
            imputed: "已填充",
            accuracy: "训练准确率",
            samplesUsed: "样本数",
            treeRules: "风险等级决策树",
            treeNote: "在“异常项数 / 血糖 / 糖化血红蛋白 / 甘油三酯”上训练的 ID3 决策树。",
            safetyTitle: "安全守卫",
            safetyOk: "您粘贴的文本未触发紧急阈值，但仍建议门诊复核。",
            safetyUrgent: "检测到紧急信号，请立即就医。",
            criticalItems: "危险数值",
            symptoms: "提到的红旗症状",
            parsedTable: "解析出的指标",
            indicator: "指标",
            value: "数值",
            range: "参考范围",
            status: "状态",
            sourceLine: "行号",
            within: "正常",
            above: "偏高",
            below: "偏低",
            unknown: "未知",
            explanations: "通俗解释",
            what: "这是什么",
            meaning: "这个数值意味着什么",
            advice: "该怎么做",
            adviceTitle: "生活建议",
            panels: "受影响系统",
            noAbnormal: "所有数值都在参考范围内。",
            disclaimer: "免责声明",
            disclaimerOpen: "查看安全免责声明",
            disclaimerOk: "我已了解",
            refusedTitle: "我不会凭空猜测",
            refusedHint: "文本中没有识别到已知指标，因此不生成任何解释。",
            unrecognized: "无法归属的行",
            noUnrecognized: "每一行含数字的内容都归属到了已知指标。",
            historyTitle: "历史与趋势",
            historySub: "本账号保存的报告，以及各指标的变化趋势。",
            entries: "已保存报告",
            trends: "指标趋势",
            noHistory: "还没有保存记录。",
            noTrends: "至少保存一份报告才能看到趋势。",
            selectTrend: "指标",
            points: "个点",
            delete: "删除",
            deleted: "已删除",
            at: "时间",
            catalogTitle: "指标词典",
            catalogSub: "识别器支持的 20 项指标，含参考范围与双语解释。",
            panel: "所属大类",
            unit: "单位",
            model: "模型卡片",
            engine: "引擎",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已下线。",
            feedback: "体验反馈",
            rating: "评分",
            commentLabel: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "普通用户",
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
            authTitle: "用通俗语言解释指标，并守住安全边界。",
            authSub: "识别 20 项常见检验指标，用合成数据训练的逻辑回归估计代谢风险，并拒绝编造文本中没有的数值。",
            authPoint1: "词典 + 正则的医学 NER，保留来源行号",
            authPoint2: "合成数据上的逻辑回归与决策树",
            authPoint3: "紧急阈值、红旗症状与常驻免责声明",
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
            guestNote: "登录后可保存报告并查看趋势",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            createdAt: "创建于",
            required: "此项必填",
            saved: "已保存",
            loading: "加载中…",
            noCatalog: "词典尚未加载",
            trendHint: "参考范围",
            imputedNote: "报告里缺失的特征已用人群常见中位数填充（标记为“已填充”）。",
            riskLow: "低",
            riskMedium: "中等",
            riskHigh: "高",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                       // 创建应用
        setup() {                                                                   // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Medical Report Interpreter",
                name_zh: "医疗报告解读助手",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17836,
                version: "1.0.0",
                accent: "#10b981",
                accent2: "#3b82f6"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                        // 语言
            const theme = ref(UI.getTheme());                                          // 主题
            const user = ref(null);                                                    // 用户
            const page = ref("interpret");                                             // 当前页面
            const authMode = ref("login");                                             // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                               // 请求中

            // ---------------- 解读状态
            const text = ref("");                                                      // 报告文本
            const result = ref(null);                                                  // 解读结果
            const busy = ref(false);                                                   // 解读中
            const formError = ref("");                                                 // 表单错误
            const examples = ref([]);                                                  // 内置示例
            const catalog = ref([]);                                                   // 指标词典
            const modelInfo = ref({accuracy: 0, samples: 0, features: []});           // 模型信息
            const disclaimerShown = ref(false);                                        // 免责声明是否已弹过

            // ---------------- 历史 / 趋势状态
            const historyEntries = ref([]);                                            // 历史记录
            const trends = ref([]);                                                    // 趋势序列
            const trendKey = ref("");                                                  // 当前趋势指标

            // ---------------- 管理状态
            const users = ref([]);                                                     // 用户列表
            const userStats = ref({});                                                 // 用户统计
            const audit = ref([]);                                                     // 审计
            const stats = ref(null);                                                   // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});           // 改密
            const feedback = reactive({rating: 5, comment: ""});                      // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 双语二选一
                return lang.value === "zh" ? zh : en;                                    // 按语言
            };
            const isAdmin = computed(function () {                                      // 管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    interpret: "interpretTitle", catalog: "catalogTitle", history: "historyTitle",
                    settings: "settingsTitle", users: "adminUsers", audit: "adminAudit", stats: "adminStats",
                };                                                                        // 页面映射
                return t(map[page.value] || "interpretTitle");                            // 返回
            });
            const navGroups = computed(function () {                                    // 导航结构
                const groups = [                                                          // 工作区
                    {
                        label: t("navInterpret"),                                              // 分组名
                        items: [
                            {id: "interpret", icon: "✚", key: "navInterpret"},                  // 解读
                            {id: "catalog", icon: "◫", key: "navCatalog"},                      // 词典
                            {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                        ],
                    },
                ];
                if (isAdmin.value) {                                                      // 管理端
                    groups.push({
                        label: t("navAdmin"),
                        items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const riskPct = computed(function () {                                      // 风险百分比
                return result.value && result.value.risk ? Math.round(result.value.risk.probability * 100) : 0;  // 0~100
            });
            const riskColor = computed(function () {                                    // 风险颜色
                if (!result.value || !result.value.risk) {
                    return "var(--accent)";
                }        // 无结果
                return result.value.risk.level === "high" ? "var(--danger)"
                    : (result.value.risk.level === "medium" ? "var(--warn)" : "var(--ok)");  // 三档
            });
            const activeTrend = computed(function () {                                  // 当前趋势
                return trends.value.find(function (item) {
                    return item.key === trendKey.value;
                }) || null;  // 查找
            });
            const trendChart = computed(function () {                                   // 趋势图 SVG
                const item = activeTrend.value;                                            // 当前序列
                if (!item || !item.points.length) {
                    return "";
                }                           // 无数据
                const values = item.points.map(function (p) {
                    return p.value;
                });          // 数值
                const labels = item.points.map(function (p) {
                    return UI.fmtDate(p.at);
                });  // 时间标签
                return UI.lineChart(values, {width: 680, height: 240, labels: labels});   // 折线图
            });
            const statusClass = function (status) {                                     // 状态颜色类
                if (status === "high") {
                    return "danger";
                }                               // 偏高红
                if (status === "low") {
                    return "warn";
                }                                   // 偏低黄
                if (status === "normal") {
                    return "ok";
                }                                  // 正常绿
                return "";                                                                // 未知
            };
            const statusText = function (status) {                                      // 状态文案
                const map = {high: "above", low: "below", normal: "within"};             // 映射
                return t(map[status] || "unknown");                                       // 返回
            };
            const riskLevelText = function (level) {                                    // 风险等级文案
                const map = {low: "riskLow", medium: "riskMedium", high: "riskHigh"};    // 映射
                return t(map[level] || "riskLow");                                        // 返回
            };

            // ---------------- 通用
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 持久化
                document.documentElement.setAttribute("lang", lang.value);                 // html lang
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                 // 应用
            }

            function go(target) {                                                       // 页面跳转
                page.value = target;                                                      // 设置页面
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
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                if (!authForm.username.trim()) {                                          // 校验
                    UI.toast(t("required"), "warn");                                        // 提示
                    return;                                                                 // 结束
                }
                authBusy.value = true;                                                    // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"
                        ? {username: authForm.username, password: authForm.password}        // 登录体
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                 // 请求
                    UI.setToken(data.token);                                                // 令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    authBusy.value = false;                                                 // 解除
                }
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 用户
                page.value = "interpret";                                                 // 回主功能
                await loadCatalog();                                                      // 拉词典与示例
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                page.value = "interpret";                                                 // 回主功能
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 词典与示例
            async function loadCatalog() {                                              // 拉取词典
                try {
                    const data = await UI.get("/api/engine/catalog");                       // 请求
                    catalog.value = data.catalog;                                           // 词典
                    examples.value = data.examples;                                         // 示例
                    modelInfo.value = data.model;                                           // 模型信息
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            function loadExample(ex) {                                                  // 载入示例
                text.value = ex.text;                                                     // 填文本
                result.value = null;                                                      // 清结果
                formError.value = "";                                                     // 清错误
            }

            function clearAll() {                                                       // 清空
                text.value = "";                                                          // 清文本
                result.value = null;                                                      // 清结果
                formError.value = "";                                                     // 清错误
            }

            // ---------------- 解读
            function showDisclaimer() {                                                 // 打开免责声明弹窗
                UI.modal({
                    title: t("disclaimer"),                                                 // 标题
                    wide: true,                                                             // 宽弹窗
                    html: '<p style="margin:0 0 10px">' + UI.escape(result.value ? (lang.value === "zh" ? result.value.disclaimer_zh : result.value.disclaimer_en) : "") + "</p>" +
                        '<p style="margin:0;color:var(--faint);font-size:12px">' + UI.escape(t("riskNote")) + "</p>",  // 正文
                    actions: [{id: "ok", label: t("disclaimerOk"), kind: "primary"}],       // 确认按钮
                });
            }

            async function runInterpret() {                                             // 执行解读
                formError.value = "";                                                     // 清错误
                if (text.value.trim().length < 5) {                                       // 校验
                    formError.value = t("required");                                        // 就地提示
                    return;                                                                 // 结束
                }
                busy.value = true;                                                        // 忙碌
                try {
                    result.value = await UI.post("/api/engine/interpret", {text: text.value});  // 请求
                    if (!disclaimerShown.value && !result.value.refused) {                   // 首次成功解读
                        disclaimerShown.value = true;                                          // 标记已提醒
                        showDisclaimer();                                                     // 弹出免责声明
                    }
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    busy.value = false;                                                     // 解除
                }
            }

            async function saveReport() {                                               // 保存到历史
                if (!result.value || result.value.refused) {
                    return;
                }                     // 无可保存内容
                try {
                    await UI.post("/api/engine/report", {text: text.value});               // 请求
                    UI.toast(t("savedReport"), "ok");                                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 历史与趋势
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                        // 请求
                    historyEntries.value = data.entries;                                    // 记录
                    trends.value = data.trends;                                             // 趋势
                    if (!trendKey.value && data.trends.length) {                             // 默认选中第一条
                        trendKey.value = data.trends[0].key;                                  // 设置
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteRecord(item) {                                          // 删除记录
                const ok = await UI.confirm(t("delete"), "#" + item.id + "?");             // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 删除
                    await loadHistory();                                                    // 重新加载
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 修改密码
                if (pwdForm.new_password.length < 6) {                                     // 长度
                    UI.toast(t("newPassword"), "warn");                                      // 提示
                    return;                                                                 // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(data.token);                                                 // 新令牌
                    pwdForm.old_password = "";                                               // 清表单
                    pwdForm.new_password = "";                                               // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function submitFeedback() {                                            // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                 // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                           // 请求
                    users.value = data.users;                                                // 用户
                    userStats.value = data.stats;                                            // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function createUser() {                                                // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                   // 确认
                            onClick: function (box) {                                            // 读取表单
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;       // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
                            },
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
                }
            }

            async function toggleActive(u) {                                             // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function resetUserPassword(u) {                                        // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");         // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value}); // 请求
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteUser(u) {                                               // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));           // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadAudit() {                                                 // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function exportAudit() {                                               // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;                                                            // 地址
                    a.download = "audit.csv";                                                // 文件名
                    a.click();                                                               // 下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadStats() {                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function actionBars() {                                                      // 动作分布图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {          // 转换
                    return {label: a.action, value: a.c};                                  // 标签与值
                });
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                // 挂载
                UI.onUnauthorized = handleUnauthorized;                                    // 401 回调
                UI.setTheme(theme.value);                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                  // 语言
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#10b981");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#3b82f6");  // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 不阻塞登录 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效清掉
                } else {
                    await loadCatalog();                                                     // 游客也能看到示例
                }
            });

            function hexToSoft(hex) {                                                    // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(16,185,129,0.14)";
                }                                // 默认
                const n = parseInt(m[1], 16);                                              // 数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回
            }

            // ---------------- 暴露
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                text, result, busy, formError, examples, catalog, modelInfo,               // 解读
                historyEntries, trends, trendKey, activeTrend, trendChart,                 // 历史
                users, userStats, audit, stats, pwdForm, feedback,                         // 管理
                navGroups, pageTitle, isAdmin, riskPct, riskColor,                         // 计算
                localText, toggleLang, toggleTheme, go, initials,                          // 工具
                statusClass, statusText, riskLevelText,                                    // 文案
                submitAuth, logout, loadCatalog, loadExample, clearAll,                    // 方法
                runInterpret, saveReport, showDisclaimer, loadHistory, deleteRecord,       // 方法
                updatePassword, submitFeedback, loadUsers, createUser, toggleActive,       // 管理
                resetUserPassword, deleteUser, loadAudit, exportAudit, loadStats, actionBars, // 管理
            };                                                                           // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">MR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Introduction to AI · Practice 06</div>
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
      <div class="brand-mark">MR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 06 · Report reader</div>
      </div>
    </div>
    <div class="nav-group" v-for="group in navGroups" :key="group.label + group.items.length">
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
      <span class="chip">{{ user.username }}</span>
    </header>

    <main class="content">
      <!-- ================= 解读 ================= -->
      <section v-if="page === 'interpret'" class="fade-in">
        <div class="page-head"><h2>{{ t('interpretTitle') }}</h2><p>{{ t('interpretSub') }}</p></div>
        <div class="interpret-grid">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('reportLabel') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="clearAll">{{ t('clear') }}</button>
            </div>
            <textarea class="editor med" v-model="text" :placeholder="t('reportPlaceholder')"></textarea>
            <div class="hint danger-text" v-if="formError">{{ formError }}</div>
            <div class="row wrap mt-12">
              <button class="btn primary" @click="runInterpret" :disabled="busy">{{ busy ? t('interpreting') : t('interpret') }}</button>
              <button class="btn ghost" @click="saveReport" :disabled="!result || result.refused">{{ t('saveReport') }}</button>
              <span class="faint small">{{ t('privacy') }}</span>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('examples') }}</div>
            <div class="example" v-for="ex in examples" :key="ex.id" @click="loadExample(ex)">
              <div class="bold small">{{ lang === 'zh' ? ex.title_zh : ex.title_en }}</div>
              <div class="tiny faint mono">{{ ex.text.split('\n')[1] }}</div>
            </div>
            <div class="empty" v-if="!examples.length"><div class="small">{{ t('noCatalog') }}</div></div>
          </div>

          <div class="card result-col">
            <div class="empty" v-if="!result">
              <div class="big">✚</div>
              <div class="bold">{{ t('emptyTitle') }}</div>
              <div class="small">{{ t('emptyHint') }}</div>
              <div class="col mt-16" style="width:100%;max-width:320px;text-align:left">
                <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
                <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
                <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
              </div>
            </div>
            <div v-else-if="result.refused" class="fade-in">
              <div class="refused">
                <div class="big">⛔</div>
                <div class="bold">{{ t('refusedTitle') }}</div>
                <div class="small muted mt-8">{{ lang === 'zh' ? result.message_zh : result.message_en }}</div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('unrecognized') }}</div>
              <div class="code" v-for="(u, i) in result.unrecognized" :key="i">L{{ u.line }}: {{ u.text }}</div>
              <div class="disclaimer mt-16">{{ lang === 'zh' ? result.disclaimer_zh : result.disclaimer_en }}</div>
            </div>
            <div v-else class="fade-in">
              <div class="between">
                <div class="card-title">{{ t('summary') }}</div>
                <button class="btn sm ghost" @click="showDisclaimer">{{ t('disclaimerOpen') }}</button>
              </div>
              <p class="small mt-8">{{ lang === 'zh' ? result.summary_zh : result.summary_en }}</p>

              <div class="safety" :class="result.safety.urgent ? 'danger' : 'ok'">
                <div class="bold small">{{ t('safetyTitle') }}</div>
                <div class="small mt-8">{{ result.safety.urgent ? t('safetyUrgent') : t('safetyOk') }}</div>
                <div class="small mt-8" v-if="result.safety.critical.length">
                  <b>{{ t('criticalItems') }}:</b>
                  <span v-for="(c, i) in result.safety.critical" :key="c.key">
                    {{ (lang === 'zh' ? c.name_zh : c.name_en) }} {{ c.value }} {{ c.unit }}{{ i < result.safety.critical.length - 1 ? ' · ' : '' }}
                  </span>
                </div>
                <div class="small mt-8" v-if="result.safety.symptoms.length">
                  <b>{{ t('symptoms') }}:</b> {{ result.safety.symptoms.join(' · ') }}
                </div>
                <div class="small mt-8">{{ lang === 'zh' ? result.safety.action_zh : result.safety.action_en }}</div>
              </div>

              <div class="risk-block mt-16">
                <div class="ring" v-html="UI.donut(result.risk.probability, { size: 118, stroke: 11, color: riskColor })"></div>
                <div style="min-width:0">
                  <div class="card-title">{{ t('riskTitle') }}</div>
                  <div class="row mt-8">
                    <span class="chip" :class="result.risk.level === 'high' ? 'danger' : (result.risk.level === 'medium' ? 'warn' : 'ok')">
                      {{ t('riskLevel') }}: {{ riskLevelText(result.risk.level) }}
                    </span>
                    <span class="chip">{{ t('abnormal') }}: {{ result.risk.abnormal_count }}</span>
                  </div>
                  <div class="tiny faint mt-8">{{ t('riskNote') }}</div>
                  <div class="tiny faint mt-8">
                    {{ t('accuracy') }} {{ UI.pct(result.risk.model.accuracy, 1) }} · {{ t('samplesUsed') }} {{ result.risk.model.samples }}
                  </div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('contributions') }}</div>
              <div class="contrib" v-for="c in result.risk.contributions" :key="c.key">
                <div class="between">
                  <span class="small">{{ lang === 'zh' ? c.name_zh : c.name_en }} <span class="mono faint">{{ c.value }}</span></span>
                  <span class="mono small">{{ c.contribution }}</span>
                </div>
                <div class="bar mt-8"><i :style="{ width: Math.min(100, Math.abs(c.contribution) * 160) + '%' }"></i></div>
                <div class="tiny faint mt-8" v-if="c.imputed">{{ t('imputed') }}</div>
              </div>
              <div class="small faint mt-8">{{ t('imputedNote') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('parsedTable') }}</div>
              <table class="table compact">
                <thead><tr><th>{{ t('indicator') }}</th><th>{{ t('value') }}</th><th>{{ t('range') }}</th><th>{{ t('status') }}</th><th>{{ t('sourceLine') }}</th></tr></thead>
                <tbody>
                  <tr v-for="it in result.items" :key="it.key">
                    <td>{{ lang === 'zh' ? it.name_zh : it.name_en }}</td>
                    <td class="mono">{{ it.value }} <span class="tiny faint">{{ it.unit }}</span></td>
                    <td class="mono tiny">{{ it.low }} – {{ it.high }}</td>
                    <td><span class="chip" :class="statusClass(it.status)">{{ statusText(it.status) }}</span></td>
                    <td class="mono tiny faint">L{{ it.source_line }}</td>
                  </tr>
                </tbody>
              </table>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('explanations') }}</div>
              <div class="explain-card" v-for="card in result.explanations" :key="card.key">
                <div class="between">
                  <div class="bold small">{{ lang === 'zh' ? card.name_zh : card.name_en }}</div>
                  <span class="chip" :class="statusClass(card.status)">{{ statusText(card.status) }}</span>
                </div>
                <div class="mono tiny mt-8">{{ card.value }} {{ card.unit }} · {{ card.low }}–{{ card.high }} · L{{ card.source_line }}</div>
                <div class="small mt-8"><b>{{ t('what') }}:</b> {{ lang === 'zh' ? card.what_zh : card.what_en }}</div>
                <div class="small mt-8"><b>{{ t('meaning') }}:</b> {{ lang === 'zh' ? card.meaning_zh : card.meaning_en }}</div>
                <div class="small mt-8"><b>{{ t('advice') }}:</b> {{ lang === 'zh' ? card.advice_zh : card.advice_en }}</div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('adviceTitle') }}</div>
              <div class="advice" v-for="(a, i) in result.advice" :key="i">
                <span class="chip accent">{{ i + 1 }}</span>
                <div class="small">{{ lang === 'zh' ? a.zh : a.en }}</div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('panels') }}</div>
              <div class="tag-list" v-if="result.panels.length">
                <span class="chip warn" v-for="p in result.panels" :key="p.panel">{{ lang === 'zh' ? p.panel_zh : p.panel_en }} · {{ p.count }}</span>
              </div>
              <div class="small faint" v-else>{{ t('noAbnormal') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('unrecognized') }}</div>
              <div class="code" v-for="(u, i) in result.unrecognized" :key="i">L{{ u.line }}: {{ u.text }}</div>
              <div class="small faint" v-if="!result.unrecognized.length">{{ t('noUnrecognized') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('treeRules') }}</div>
              <div class="small muted mb-8">{{ t('treeNote') }}</div>
              <div class="code rule" v-for="(r, i) in result.risk.tree_rules" :key="i">{{ r }}</div>

              <div class="disclaimer mt-16">
                <b>{{ t('disclaimer') }}:</b> {{ lang === 'zh' ? result.disclaimer_zh : result.disclaimer_en }}
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 指标词典 ================= -->
      <section v-if="page === 'catalog'" class="fade-in">
        <div class="page-head"><h2>{{ t('catalogTitle') }}</h2><p>{{ t('catalogSub') }}</p></div>
        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('recognised') }}</div><div class="v">{{ catalog.length }}</div></div>
          <div class="stat"><div class="k">{{ t('accuracy') }}</div><div class="v">{{ UI.pct(modelInfo.accuracy, 1) }}</div></div>
          <div class="stat"><div class="k">{{ t('samplesUsed') }}</div><div class="v">{{ modelInfo.samples }}</div></div>
          <div class="stat"><div class="k">{{ t('engine') }}</div><div class="v" style="font-size:16px">{{ t('riskModel') }}</div></div>
        </div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ t('catalogTitle') }}</div>
            <div class="tag-list">
              <span class="chip" v-for="(f, i) in modelInfo.features" :key="i">{{ f }}</span>
            </div>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('indicator') }}</th><th>{{ t('panel') }}</th><th>{{ t('range') }}</th><th>{{ t('unit') }}</th><th>{{ t('what') }}</th></tr></thead>
            <tbody>
              <tr v-for="it in catalog" :key="it.key">
                <td class="bold">{{ lang === 'zh' ? it.zh : it.en }}</td>
                <td><span class="chip">{{ it.panel }}</span></td>
                <td class="mono small">{{ it.low }} – {{ it.high }}</td>
                <td class="mono small">{{ it.unit }}</td>
                <td class="small muted">{{ lang === 'zh' ? it.what_zh : it.what_en }}</td>
              </tr>
              <tr v-if="!catalog.length"><td colspan="5" class="center faint" style="padding:26px">{{ t('noCatalog') }}</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 历史与趋势 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="between mb-8">
              <div class="card-title">{{ t('trends') }}</div>
              <select class="select" style="width:220px" v-model="trendKey" v-if="trends.length">
                <option v-for="tr in trends" :key="tr.key" :value="tr.key">{{ lang === 'zh' ? tr.name_zh : tr.name_en }} ({{ tr.points.length }})</option>
              </select>
            </div>
            <div v-if="activeTrend">
              <div class="row wrap mb-8">
                <span class="chip accent">{{ lang === 'zh' ? activeTrend.name_zh : activeTrend.name_en }}</span>
                <span class="chip">{{ t('trendHint') }} {{ activeTrend.low }} – {{ activeTrend.high }} {{ activeTrend.unit }}</span>
                <span class="chip">{{ activeTrend.points.length }} {{ t('points') }}</span>
              </div>
              <div v-html="trendChart"></div>
            </div>
            <div class="empty" v-else><div class="big">◷</div><div class="small">{{ t('noTrends') }}</div></div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('entries') }}</div>
            <div class="empty" v-if="!historyEntries.length"><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in historyEntries" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.recognised || h.recognized }} / {{ h.abnormal }} · {{ h.risk }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="tiny faint">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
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
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n" :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '18px' }">★</button>
            </div>
            <textarea class="textarea" v-model="feedback.comment" :placeholder="t('commentLabel')"></textarea>
            <button class="btn mt-12" @click="submitFeedback">{{ t('submitFeedback') }}</button>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('disclaimer') }}</div>
            <div class="small muted">{{ result && !result.refused ? (lang === 'zh' ? result.disclaimer_zh : result.disclaimer_en) : t('safetyOk') }}</div>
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
                <td>
                  <div class="user-cell">
                    <div class="user-avatar">{{ initials(u.display_name) }}</div>
                    <div><div class="bold">{{ u.display_name }}</div><div class="tiny faint mono">{{ u.username }}</div></div>
                  </div>
                </td>
                <td><span class="chip" :class="u.role === 'admin' ? 'accent' : ''">{{ u.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="u.active ? 'ok' : 'danger'">{{ u.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ u.created_at }}</td>
                <td class="right">
                  <div class="actions">
                    <button class="btn sm ghost" @click="toggleActive(u)">{{ u.active ? t('inactive') : t('active') }}</button>
                    <button class="btn sm ghost" @click="resetUserPassword(u)">{{ t('resetPwd') }}</button>
                    <button class="btn sm danger" @click="deleteUser(u)">{{ t('deleteUser') }}</button>
                  </div>
                </td>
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
    });                                                                           // 应用配置结束

    app.mount("#app");                                                            // 挂载
})();                                                                            // IIFE 结束
