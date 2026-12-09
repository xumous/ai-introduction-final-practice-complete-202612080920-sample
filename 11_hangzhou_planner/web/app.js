// app.js —— 个性化杭州文旅规划师前端单页应用（Vue 3 全局构建，零打包）。
//
// 结构：
// 1. 双语字典 T（英文默认，中文一键切换）；
// 2. Vue 应用：登录 / 规划 / 人流预测 / 历史 / 设置 / 管理端（用户、审计、统计）；
// 3. 所有请求走 UI.request（自动附带令牌、统一错误、401 回登录页）；
// 4. 地图、人流折线、预算柱状图全部用 UI 里的手写 SVG 工具，离线可用。
//
// 为什么模板写成字符串：桌面版 EXE 单文件分发，没有 Node 构建链，
// 由 vue.global.prod.js 自带的运行时编译器解析模板，部署零构建。

(function () {                                                                   // IIFE 隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用 API

    // ---------------------------------------------------------------- 双语字典
    const T = {
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navPlan: "Trip planner",
            navCrowd: "Crowd forecast",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            planTitle: "Plan a Hangzhou trip",
            planSub: "Tell us your days, pace and interests. The planner searches A* routes, orders stops with TSP and shifts visits away from peak crowds.",
            prefs: "Your preferences",
            days: "Days",
            pace: "Pace",
            companions: "Travelling with",
            interests: "Interests",
            budget: "Budget per person (CNY)",
            hotel: "Start hotel",
            startTime: "Leave hotel at",
            generate: "Generate itinerary",
            regenerate: "Regenerate",
            planning: "Planning…",
            resetForm: "Reset",
            privacy: "Everything runs offline — no maps API, no weather API.",
            noPlan: "No itinerary yet",
            noPlanHint: "Choose your preferences on the left, then generate a plan. You will get a day-by-day timeline, an SVG map, crowd warnings and a budget breakdown.",
            step1: "Pick days, pace and companions",
            step2: "Generate the optimised route",
            step3: "Check crowds and budget",
            summary: "Plan summary",
            day: "Day",
            stops: "stops",
            travel: "travel",
            avgCrowd: "avg crowd",
            timeline: "Day-by-day timeline",
            map: "Route map",
            budgetTitle: "Budget",
            alerts: "Crowd & opening alerts",
            tips: "Local tips",
            algoTitle: "How it was computed",
            exportJson: "Export JSON",
            exportCsv: "Export CSV",
            total: "Total",
            remaining: "Remaining",
            over: "Over budget",
            perDay: "per day",
            left: "left",
            visit: "Visit",
            travelEv: "Transfer",
            meal: "Meal",
            wait: "Wait",
            rest: "Break",
            ticket: "Ticket",
            crowd: "Crowd",
            km: "km",
            minutes: "min",
            bestWindow: "Quietest window",
            astar: "A* nodes expanded",
            tspGain: "TSP 2-opt gain",
            variants: "Schedules compared",
            r2: "Regression R²",
            crowdTitle: "Hourly crowd forecast",
            crowdSub: "A harmonic linear regression fits the built-in 24-hour crowd curve of each attraction, then predicts any hour you ask for.",
            pickAttraction: "Attraction",
            hourLabel: "Hour",
            predict: "Predict",
            predicted: "Predicted index",
            seriesTitle: "Observed vs predicted (24 h)",
            observed: "Observed",
            modelled: "Model",
            modelTitle: "Regression model",
            coeffs: "Coefficients",
            openHours: "Opening hours",
            indoors: "Indoor",
            audience: "Best for",
            walkLoad: "Walking load",
            rating: "Rating",
            peak: "Peak hour",
            historyTitle: "History",
            historySub: "Every generated itinerary is stored locally for this account.",
            noHistory: "Nothing here yet.",
            open: "Open",
            delete: "Delete",
            deleted: "Deleted",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            feedback: "Feedback",
            ratingStar: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            about: "About this build",
            methodTitle: "AI methods used",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts.",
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
            exportCsvBtn: "Export CSV",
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
            authTitle: "A planner that respects your legs, not just your wish list.",
            authSub: "A* finds the real roads, TSP orders the stops, regression avoids the crowds — then everything is checked against your budget.",
            authPoint1: "A* grid routing around West Lake",
            authPoint2: "TSP + 2-opt stop ordering",
            authPoint3: "Regression-based crowd avoidance",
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
            guestNote: "Sign in to keep your itineraries",
            createdAt: "Created",
            saved: "Saved",
            welcomeUser: "Signed in as",
            relax: "Relaxed",
            standard: "Standard",
            packed: "Packed",
            elder: "Seniors",
            kids: "Children",
            couple: "Couple",
            solo: "Solo",
            dayTitle: "Day",
            validation: "Please choose at least one interest and a valid budget.",
            guestHistory: "Sign in to see your saved itineraries.",
            view: "View",
            applied: "Loaded into the form",
            notFound: "Nothing to show yet",
            objective: "Scheduler objective",
            gridSize: "Grid cells searched",
            times: "times",
            hotel2: "Hotel",
            backHotel: "Back to hotel",
            ticketTotal: "tickets",
            alertCrowd: "crowd",
            alertClose: "opening hours",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navPlan: "行程规划",
            navCrowd: "人流预测",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            planTitle: "规划一次杭州之行",
            planSub: "告诉我们要玩几天、什么节奏、喜欢什么。系统用 A* 找真实道路、TSP 排出最优顺序，并把游览时间错开人流高峰。",
            prefs: "你的偏好",
            days: "天数",
            pace: "节奏",
            companions: "同行人",
            interests: "兴趣",
            budget: "人均预算（元）",
            hotel: "起点酒店",
            startTime: "每天几点出发",
            generate: "生成行程",
            regenerate: "重新生成",
            planning: "规划中…",
            resetForm: "重置表单",
            privacy: "全程离线计算，不调用任何地图 / 天气接口。",
            noPlan: "还没有生成行程",
            noPlanHint: "在左侧选择偏好后点击生成，你会得到逐日时间线、SVG 路线图、拥挤提示与预算明细。",
            step1: "选择天数、节奏与同行人",
            step2: "生成优化后的路线",
            step3: "核对人流与预算",
            summary: "方案摘要",
            day: "第",
            stops: "个景点",
            travel: "交通",
            avgCrowd: "平均人流",
            timeline: "逐日时间线",
            map: "路线地图",
            budgetTitle: "预算",
            alerts: "人流与开放时间提示",
            tips: "本地贴士",
            algoTitle: "算法是怎么算的",
            exportJson: "导出 JSON",
            exportCsv: "导出 CSV",
            total: "合计",
            remaining: "剩余",
            over: "超出预算",
            perDay: "日均",
            left: "可用",
            visit: "游览",
            travelEv: "交通",
            meal: "用餐",
            wait: "等待",
            rest: "休息",
            ticket: "门票",
            crowd: "人流",
            km: "公里",
            minutes: "分钟",
            bestWindow: "最清静时段",
            astar: "A* 展开节点",
            tspGain: "TSP 2-opt 改进",
            variants: "比较过的方案",
            r2: "回归 R²",
            crowdTitle: "逐时人流预测",
            crowdSub: "用谐波基线性回归拟合内置的 24 小时人流曲线，再预测你指定的小时。",
            pickAttraction: "景点",
            hourLabel: "小时",
            predict: "预测",
            predicted: "预测指数",
            seriesTitle: "观测 vs 预测（24 小时）",
            observed: "观测",
            modelled: "模型",
            modelTitle: "回归模型",
            coeffs: "系数",
            openHours: "开放时间",
            indoors: "室内",
            audience: "适合人群",
            walkLoad: "步行强度",
            rating: "口碑",
            peak: "峰值时刻",
            historyTitle: "历史记录",
            historySub: "每次生成的行程都保存在当前账号下（本地数据库）。",
            noHistory: "暂无记录。",
            open: "打开",
            delete: "删除",
            deleted: "已删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            feedback: "体验反馈",
            ratingStar: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            about: "关于本应用",
            methodTitle: "用到的 AI 方法",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号。",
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
            exportCsvBtn: "导出 CSV",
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
            authTitle: "尊重你体力的规划师，而不只是满足愿望清单。",
            authSub: "A* 找真实道路，TSP 排出顺序，回归模型避开人流，最后还要算得过预算。",
            authPoint1: "绕西湖的 A* 栅格寻路",
            authPoint2: "TSP + 2-opt 顺序优化",
            authPoint3: "基于回归的人流规避",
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
            guestNote: "登录后可保存行程",
            createdAt: "创建于",
            saved: "已保存",
            welcomeUser: "当前登录",
            relax: "轻松",
            standard: "标准",
            packed: "紧凑",
            elder: "老人",
            kids: "亲子",
            couple: "情侣",
            solo: "独自",
            dayTitle: "第",
            validation: "请至少选择一个兴趣，并填写合理的预算。",
            guestHistory: "登录后才能查看已保存的行程。",
            view: "查看",
            applied: "已载入表单",
            notFound: "还没有内容",
            objective: "调度目标值",
            gridSize: "搜索栅格",
            times: "次",
            hotel2: "酒店",
            backHotel: "返回酒店",
            ticketTotal: "门票",
            alertCrowd: "人流",
            alertClose: "开放时间",
        },
    };

    // ---------------------------------------------------------------- 应用
    const app = createApp({
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Hangzhou Trip Planner",
                name_zh: "个性化杭州文旅规划师",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17841,
                version: "1.0.0",
                accent: "#0d9488",
                accent2: "#f59e0b"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("plan");                                                   // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 规划表单
            const options = ref({hotels: [], interests: [], paces: [], companions: []}); // 表单选项
            const attractions = ref([]);                                                // 景点列表（含人流曲线）
            const form = reactive({                                                     // 用户偏好
                days: 2, pace: "standard", companions: ["couple"], interests: ["lake", "culture"],
                budget: 1800, hotel: "h1", start_hour: 8.5, nonce: 0,
            });
            const plan = ref(null);                                                     // 规划结果
            const busy = ref(false);                                                    // 规划中
            const formError = ref("");                                                  // 表单校验错误

            // ---------------- 人流预测页
            const crowdAttraction = ref("west_lake");                                   // 当前景点
            const crowdHour = ref(10);                                                  // 当前小时
            const crowdData = ref(null);                                                // 接口返回
            const crowdBusy = ref(false);                                               // 请求中

            // ---------------- 历史 / 设置 / 管理
            const history = ref([]);                                                    // 历史记录
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 工具函数
            const t = function (key) {                                                  // 翻译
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
                    plan: "planTitle", crowd: "crowdTitle", history: "historyTitle", settings: "settingsTitle",
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats",
                };                                                                        // 页面 -> 键
                return t(map[page.value] || "planTitle");                                  // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{
                    label: t("navPlan"),                                                    // 第一组
                    items: [
                        {id: "plan", icon: "◇", key: "navPlan"},                            // 行程规划
                        {id: "crowd", icon: "◈", key: "navCrowd"},                          // 人流预测
                        {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                    ],
                }];                                                                       // 结束
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                          // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                          // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                          // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const typeLabel = function (type) {                                         // 事件类型文案
                const map = {visit: "visit", travel: "travelEv", meal: "meal", wait: "wait", rest: "rest"};  // 映射
                return t(map[type] || "visit");                                           // 返回
            };
            const paceLabel = function (id) {                                           // 节奏文案
                const found = options.value.paces.find(function (p) {
                    return p.id === id;
                });  // 查找
                return found ? localText(found.en, found.zh) : id;                         // 兜底原值
            };

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                authBusy.value = true;                                                    // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 请求体
                    const data = await UI.post(path, body);                                 // 请求
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误提示
                } finally {
                    authBusy.value = false;                                                 // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后的初始化
                user.value = userData;                                                    // 保存用户
                page.value = "plan";                                                      // 回规划页
                await Promise.all([loadOptions(), loadAttractions()]);                     // 并行加载数据
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                plan.value = null;                                                        // 清结果
                page.value = "plan";                                                      // 回首页
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast("Session expired", "warn");                                      // 提示
            }

            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                   // 记住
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
                if (target === "crowd" && !crowdData.value) {
                    queryCrowd();
                }             // 人流页首次进入自动查询
                window.scrollTo({top: 0, behavior: "smooth"});                          // 回顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                       // 头像首字母

            // ---------------- 数据加载
            async function loadOptions() {                                              // 表单选项
                try {
                    options.value = await UI.get("/api/engine/options");                    // 请求
                    if (!form.hotel && options.value.hotels.length) {
                        form.hotel = options.value.hotels[0].id;
                    }  // 默认酒店
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误提示
            }

            async function loadAttractions() {                                          // 景点数据
                try {
                    const data = await UI.get("/api/engine/attractions");                   // 请求
                    attractions.value = data.attractions;                                   // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 规划
            function toggleList(list, value) {                                          // 多选切换
                const idx = list.indexOf(value);                                          // 查找
                if (idx >= 0) {
                    list.splice(idx, 1);
                } else {
                    list.push(value);
                }         // 增删
            }

            async function runPlan(regen) {                                             // 生成 / 重新生成
                formError.value = "";                                                     // 清错误
                if (!form.interests.length) {
                    formError.value = t("validation");
                    return;
                } // 兴趣必选
                if (!form.budget || form.budget < 200) {
                    formError.value = t("validation");
                    return;
                }  // 预算校验
                if (regen) {
                    form.nonce += 1;
                }                                           // 重新生成时扰动
                busy.value = true;                                                       // 忙碌
                try {
                    plan.value = await UI.post("/api/engine/plan", {
                        days: form.days, pace: form.pace, companions: form.companions,
                        interests: form.interests, budget: form.budget, hotel: form.hotel,
                        start_hour: form.start_hour, nonce: form.nonce,
                    });                                                                     // 请求
                    UI.toast(t("saved"), "ok");                                             // 提示成功
                    nextTick(function () {
                        window.scrollTo({top: 0, behavior: "smooth"});
                    });  // 回顶部看摘要
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误提示
                } finally {
                    busy.value = false;                                                     // 解除忙碌
                }
            }

            function resetForm() {                                                      // 重置表单
                form.days = 2;
                form.pace = "standard";
                form.companions = ["couple"];
                form.interests = ["lake", "culture"];
                form.budget = 1800;
                form.hotel = "h1";
                form.start_hour = 8.5;
                form.nonce = 0;                                    // 恢复默认值
                plan.value = null;                                                        // 清结果
                formError.value = "";                                                     // 清错误
            }

            const timeValue = computed(function () {                                    // 出发时刻 <input type="time"> 的值
                const hour = Math.floor(form.start_hour);                                 // 取小时
                const minute = form.start_hour % 1 ? "30" : "00";                          // 只支持整点或半点
                return (hour < 10 ? "0" : "") + hour + ":" + minute;                       // 补零
            });

            function setStartTime(event) {                                              // 处理时间输入
                const parts = String(event.target.value || "08:30").split(":");            // 拆分
                const hour = parseInt(parts[0], 10);                                       // 小时
                const minute = parseInt(parts[1] || "0", 10);                              // 分钟
                if (!isNaN(hour)) {
                    form.start_hour = hour + (minute >= 30 ? 0.5 : 0);
                }   // 换算成小数小时
            }

            // ---------------- 地图 SVG
            const MAP_COLORS = ["#0d9488", "#f59e0b", "#3b82f6", "#f43f5e", "#8b5cf6"];  // 每天一种颜色
            function mapSvg() {                                                         // 生成路线地图 SVG
                if (!plan.value) {
                    return "";
                }                                            // 无方案
                const m = plan.value.map;                                                  // 地图数据
                let svg = '<svg class="map-svg" viewBox="0 0 100 100" role="img" aria-label="route map">';  // 开始
                svg += '<rect x="0" y="0" width="100" height="100" fill="var(--surface-3)" opacity="0.35"/>';  // 底色
                svg += '<ellipse cx="' + m.lake.cx + '" cy="' + m.lake.cy + '" rx="' + m.lake.rx + '" ry="' + m.lake.ry + '" fill="rgba(56,189,248,0.25)" stroke="rgba(56,189,248,0.6)" stroke-width="0.4"/>';  // 西湖水面
                svg += '<text x="' + m.lake.cx + '" y="' + m.lake.cy + '" text-anchor="middle" font-size="2.6" fill="rgba(56,189,248,0.9)">West Lake</text>';  // 湖面标注
                m.legs.forEach(function (leg, i) {                                        // 每天的折线
                    if (!leg.points || leg.points.length < 2) {
                        return;
                    }                    // 单点跳过
                    const pts = leg.points.map(function (p) {
                        return p[0] + "," + p[1];
                    }).join(" ");  // 拼点串
                    svg += '<polyline points="' + pts + '" fill="none" stroke="' + MAP_COLORS[i % 5] + '" stroke-width="0.55" stroke-dasharray="1.6 1.1" opacity="0.85"/>';  // 路线
                });
                m.nodes.forEach(function (n) {                                            // 景点节点
                    const color = MAP_COLORS[(n.day - 1) % 5];                              // 颜色
                    const label = UI.escape(lang.value === "zh" ? n.zh : n.en);             // 名称
                    svg += '<circle cx="' + n.x + '" cy="' + n.y + '" r="' + (1.5 + n.crowd / 90) + '" fill="' + color + '"/>';  // 圆点，人流越大越大
                    svg += '<text x="' + (n.x + 2.1) + '" y="' + (n.y + 1) + '" font-size="2.5" fill="var(--text)">' + n.order + ". " + label + '</text>';  // 标签
                });
                svg += "</svg>";                                                          // 结束
                return svg;                                                               // 返回
            }

            // ---------------- 预算图
            function budgetBars() {                                                     // 预算柱状图
                if (!plan.value) {
                    return "";
                }                                           // 无方案
                const items = plan.value.budget.items.map(function (it) {
                    return {label: lang.value === "zh" ? it.key_zh : it.key_en, value: it.amount};  // 转换
                });
                return UI.barChart(items, {width: 620, height: 200});                    // 画图
            }

            // ---------------- 人流预测页
            async function queryCrowd() {                                               // 查询指定小时
                crowdBusy.value = true;                                                  // 忙碌
                try {
                    crowdData.value = await UI.get("/api/engine/crowd?attraction=" + encodeURIComponent(crowdAttraction.value) + "&hour=" + crowdHour.value);  // 请求
                } catch (e) {
                    UI.toast(e.message, "error");                                          // 错误
                } finally {
                    crowdBusy.value = false;                                               // 解除忙碌
                }
            }

            function crowdChart() {                                                     // 24 小时折线
                if (!crowdData.value) {
                    return "";
                }                                      // 无数据
                const series = crowdData.value.series;                                    // 序列
                const labels = series.map(function (s) {
                    return s.label;
                });              // x 轴
                return UI.lineChart(series.map(function (s) {
                    return s.pred;
                }), {width: 660, height: 220, labels: labels, decimals: 0});  // 预测曲线
            }

            function observedChart() {                                                  // 观测曲线
                if (!crowdData.value) {
                    return "";
                }                                      // 无数据
                const series = crowdData.value.series;                                    // 序列
                const labels = series.map(function (s) {
                    return s.label;
                });              // x 轴
                return UI.lineChart(series.map(function (s) {
                    return s.raw;
                }), {width: 660, height: 220, labels: labels, decimals: 0});  // 观测曲线
            }

            const crowdDonut = computed(function () {                                   // 人流环形图
                if (!crowdData.value) {
                    return "";
                }                                      // 无数据
                const v = (crowdData.value.index || 0) / 100;                             // 0~1
                const color = v >= 0.75 ? "var(--danger)" : (v >= 0.5 ? "var(--warn)" : "var(--ok)");  // 三档颜色
                return UI.donut(v, {size: 120, stroke: 11, color: color});              // 返回 SVG
            });
            const selectedAttraction = computed(function () {                           // 当前景点对象
                return attractions.value.find(function (a) {
                    return a.id === crowdAttraction.value;
                }) || null;  // 查找
            });

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                       // 请求
                    history.value = data.items || [];                                       // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteHistory(item) {                                        // 删除历史
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                // 删除
                    history.value = history.value.filter(function (h) {
                        return h.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                           // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function reuseHistory(item) {                                         // 载入历史到表单
                const input = item.input || {};                                           // 原始输入
                form.days = input.days || 2;                                              // 天数
                form.pace = input.pace || "standard";                                     // 节奏
                form.companions = input.companions || ["couple"];                          // 同行人
                form.interests = input.interests || ["lake"];                             // 兴趣
                form.budget = input.budget || 1800;                                       // 预算
                form.hotel = input.hotel || "h1";                                         // 酒店
                form.start_hour = input.start_hour || 8.5;                                // 出发时刻
                page.value = "plan";                                                      // 切回规划页
                UI.toast(t("applied"), "ok");                                             // 提示
            }

            // ---------------- 导出
            function exportJson() {                                                     // 导出 JSON
                if (!plan.value) {
                    return;
                }                                              // 无方案
                UI.download("hangzhou-itinerary.json", JSON.stringify(plan.value, null, 2), "application/json");  // 下载
            }

            function exportCsv() {                                                      // 导出 CSV
                if (!plan.value) {
                    return;
                }                                              // 无方案
                const rows = [["day", "start", "end", "type", "name_en", "name_zh", "minutes", "detail"]];  // 表头
                plan.value.days.forEach(function (d) {                                    // 每天
                    d.events.forEach(function (ev) {                                        // 每个事件
                        rows.push([d.day, ev.start, ev.end, ev.type, ev.to_en || "", ev.to_zh || "",
                            ev.minutes || 0, (ev.tip_en || "").replace(/,/g, ";")]);            // 一行
                    });
                });
                UI.download("hangzhou-itinerary.csv", rows.map(function (r) {
                    return r.join(",");
                }).join("\n"), "text/csv");  // 下载
            }

            // ---------------- 设置
            async function updatePassword() {                                           // 修改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);              // 请求
                    UI.setToken(data.token);                                                // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                   // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                   // 提示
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
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 表单容器
                const id = await UI.modal({
                    title: t("createUser"),                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},               // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;      // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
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
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));          // 确认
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

            async function loadAudit() {                                                // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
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
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function actionBars() {                                                     // 动作分布图
                if (!stats.value) {
                    return "";
                }                                          // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                   // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                               // 挂载后执行
                UI.onUnauthorized = handleUnauthorized;                                   // 注册 401 回调
                UI.setTheme(theme.value);                                                 // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                 // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                    // 拉元信息
                    meta.value = m;                                                         // 保存
                    document.title = localText(m.name_en, m.name_zh);                       // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#0d9488");       // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");    // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));    // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                      // 已有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                              // 校验会话
                        await afterLogin(me.user);                                            // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                        // 失效则清掉
                }
            });

            function hexToSoft(hex) {                                                   // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                           // 匹配
                if (!m) {
                    return "rgba(13,148,136,0.14)";
                }                               // 默认
                const n = parseInt(m[1], 16);                                             // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;               // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                        // 淡色
            }

            // ---------------- 暴露给模板
            return {
                UI,
                t,
                localText,
                lang,
                theme,
                meta,
                user,
                page,
                authMode,
                authForm,
                authBusy,
                options,
                attractions,
                form,
                plan,
                busy,
                formError,
                crowdAttraction,
                crowdHour,
                crowdData,
                crowdBusy,
                selectedAttraction,
                crowdDonut,
                history,
                users,
                userStats,
                audit,
                stats,
                pwdForm,
                feedback,
                navGroups,
                pageTitle,
                isAdmin,
                typeLabel,
                paceLabel,
                toggleLang,
                toggleTheme,
                go,
                initials,
                submitAuth,
                logout,
                afterLogin,
                loadOptions,
                loadAttractions,
                toggleList,
                runPlan,
                resetForm,
                timeValue,
                setStartTime,
                mapSvg,
                budgetBars,
                queryCrowd,
                crowdChart,
                observedChart,
                loadHistory,
                deleteHistory,
                reuseHistory,
                exportJson,
                exportCsv,
                updatePassword,
                submitFeedback,
                loadUsers,
                createUser,
                toggleActive,
                resetUserPassword,
                deleteUser,
                loadAudit,
                exportAudit,
                loadStats,
                actionBars,
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">HZ</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 11</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('planSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('step2') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('crowdSub') }}</span></div></div>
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
      <div class="brand-mark">HZ</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 11 · Trip planner</div>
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
      <!-- ================= 行程规划 ================= -->
      <section v-if="page === 'plan'" class="fade-in">
        <div class="page-head"><h2>{{ t('planTitle') }}</h2><p>{{ t('planSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('prefs') }}</div></div>
            <div class="field">
              <label class="label">{{ t('days') }}</label>
              <div class="seg">
                <button v-for="n in 5" :key="n" :class="{ on: form.days === n }" @click="form.days = n">{{ n }}</button>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('pace') }}</label>
              <div class="col">
                <div class="opt" v-for="p in options.paces" :key="p.id" :class="{ on: form.pace === p.id }" @click="form.pace = p.id">
                  <b>{{ localText(p.en, p.zh) }}</b>
                  <span class="tiny faint">{{ localText(p.label_en, p.label_zh) }}</span>
                </div>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('companions') }}</label>
              <div class="tag-list">
                <button class="pill" v-for="c in options.companions" :key="c.id" :class="{ on: form.companions.includes(c.id) }" @click="toggleList(form.companions, c.id)">{{ localText(c.en, c.zh) }}</button>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('interests') }}</label>
              <div class="tag-list">
                <button class="pill" v-for="i in options.interests" :key="i.id" :class="{ on: form.interests.includes(i.id) }" @click="toggleList(form.interests, i.id)">{{ localText(i.en, i.zh) }}</button>
              </div>
            </div>
            <div class="grid cols-2" style="gap:12px">
              <div class="field">
                <label class="label">{{ t('budget') }}</label>
                <input class="input" type="number" min="200" step="100" v-model.number="form.budget" />
              </div>
              <div class="field">
                <label class="label">{{ t('startTime') }}</label>
                <input class="input" type="time" :value="timeValue" @change="setStartTime" />
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('hotel') }}</label>
              <select class="select" v-model="form.hotel">
                <option v-for="h in options.hotels" :key="h.id" :value="h.id">{{ localText(h.en, h.zh) }}</option>
              </select>
            </div>
            <div class="error-text" v-if="formError">{{ formError }}</div>
            <div class="row wrap mt-12">
              <button class="btn primary" @click="runPlan(false)" :disabled="busy">{{ busy ? t('planning') : t('generate') }}</button>
              <button class="btn ghost" @click="resetForm">{{ t('resetForm') }}</button>
              <span class="faint small">{{ t('privacy') }}</span>
            </div>
          </div>

          <div>
            <div class="card" v-if="!plan">
              <div class="empty">
                <div class="big">◇</div>
                <div class="bold">{{ t('noPlan') }}</div>
                <div class="small">{{ t('noPlanHint') }}</div>
                <div class="col mt-16" style="width:100%;max-width:360px;text-align:left">
                  <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
                  <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
                  <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
                </div>
              </div>
            </div>
            <div class="card fade-in" v-else>
              <div class="card-head">
                <div class="card-title">{{ t('summary') }}</div>
                <div class="spacer"></div>
                <button class="btn sm ghost" @click="runPlan(true)" :disabled="busy">{{ t('regenerate') }}</button>
              </div>
              <p class="small" style="margin-top:0">{{ lang === 'zh' ? plan.summary_zh : plan.summary_en }}</p>
              <div class="tag-list">
                <span class="chip accent">{{ plan.prefs.days }} {{ t('days') }}</span>
                <span class="chip">{{ paceLabel(plan.prefs.pace) }}</span>
                <span class="chip">{{ plan.prefs.companions.length }} × {{ t('companions') }}</span>
                <span class="chip" :class="plan.budget.over ? 'danger' : 'ok'">{{ t('total') }} ¥{{ UI.fmt(plan.budget.total, 0) }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('map') }}</div>
              <div class="map-wrap" v-html="mapSvg()"></div>
              <div class="row mt-12">
                <button class="btn sm" @click="exportJson">{{ t('exportJson') }}</button>
                <button class="btn sm ghost" @click="exportCsv">{{ t('exportCsv') }}</button>
              </div>
            </div>
          </div>
        </div>

        <div v-if="plan" class="fade-in">
          <div class="grid cols-2 mt-16">
            <div class="card">
              <div class="card-title mb-8">{{ t('budgetTitle') }}</div>
              <div class="budget-head">
                <div>
                  <div class="tiny faint">{{ t('total') }}</div>
                  <div class="budget-total">¥{{ UI.fmt(plan.budget.total, 0) }}</div>
                </div>
                <div>
                  <div class="tiny faint">{{ t('remaining') }}</div>
                  <div class="bold" :class="plan.budget.over ? 'danger-text' : 'ok-text'">¥{{ UI.fmt(plan.budget.remaining, 0) }}</div>
                </div>
                <div>
                  <div class="tiny faint">{{ t('perDay') }}</div>
                  <div class="bold">¥{{ UI.fmt(plan.budget.per_day, 0) }}</div>
                </div>
              </div>
              <div class="budget-rows mt-12">
                <div class="brow" v-for="it in plan.budget.items" :key="it.key_en">
                  <span>{{ lang === 'zh' ? it.key_zh : it.key_en }}</span>
                  <span class="mono">¥{{ UI.fmt(it.amount, 0) }}</span>
                  <div class="bar"><i :style="{ width: Math.min(100, it.amount / Math.max(1, plan.budget.total) * 100) + '%' }"></i></div>
                </div>
              </div>
              <div v-html="budgetBars()" class="mt-12"></div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('alerts') }}</div>
              <div class="empty" v-if="!plan.alerts.length"><div class="small">{{ t('notFound') }}</div></div>
              <div class="alert" v-for="(a, i) in plan.alerts" :key="i" :class="a.kind">
                <span class="chip" :class="a.kind === 'crowd' ? 'warn' : 'danger'">{{ a.kind === 'crowd' ? t('alertCrowd') : t('alertClose') }}</span>
                <span class="small">{{ t('dayTitle') }} {{ a.day }} · {{ lang === 'zh' ? a.zh : a.en }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('tips') }}</div>
              <ul class="tips">
                <li v-for="(tip, i) in (lang === 'zh' ? plan.tips_zh : plan.tips_en)" :key="i">{{ tip }}</li>
              </ul>
            </div>
          </div>

          <div class="card mt-16">
            <div class="card-head"><div class="card-title">{{ t('timeline') }}</div></div>
            <div class="day-card" v-for="d in plan.days" :key="d.day">
              <div class="day-head">
                <div class="day-badge">{{ d.day }}</div>
                <div style="min-width:0">
                  <div class="bold">{{ lang === 'zh' ? d.title_zh : d.title_en }}</div>
                  <div class="tiny faint">{{ d.start }} – {{ d.end }} · {{ d.stops }} {{ t('stops') }} · {{ d.travel_km }} {{ t('km') }} · {{ t('avgCrowd') }} {{ d.crowd_avg }}/100</div>
                </div>
                <div class="spacer" style="flex:1"></div>
                <div class="tag-list">
                  <span class="chip">TSP {{ d.tsp_nn }} → {{ d.tsp_opt }} {{ t('minutes') }}</span>
                  <span class="chip ok">+{{ d.tsp_improvement }}%</span>
                </div>
              </div>
              <div class="timeline">
                <div class="ev" v-for="(ev, i) in d.events" :key="i" :class="ev.type">
                  <div class="ev-time mono">{{ ev.start }}<br>{{ ev.end }}</div>
                  <div class="ev-dot"></div>
                  <div class="ev-body">
                    <div class="ev-title">
                      <span>{{ localText(ev.to_en, ev.to_zh) }}</span>
                      <span class="chip">{{ typeLabel(ev.type) }}</span>
                      <span class="chip" v-if="ev.type === 'visit' && ev.crowd >= 70" :class="ev.crowd >= 78 ? 'danger' : 'warn'">{{ t('crowd') }} {{ ev.crowd }}</span>
                      <span class="chip" v-if="ev.type === 'visit' && ev.ticket">{{ t('ticket') }} ¥{{ ev.ticket }}</span>
                    </div>
                    <div class="ev-meta small faint">
                      <span>{{ ev.minutes }} {{ t('minutes') }}</span>
                      <span v-if="ev.type === 'travel'">{{ ev.mode_en }} · {{ ev.km }} {{ t('km') }}</span>
                      <span v-if="ev.type === 'travel'">{{ localText(ev.from_en, ev.from_zh) }} → {{ localText(ev.to_en, ev.to_zh) }}</span>
                    </div>
                    <div class="ev-tip tiny">{{ localText(ev.tip_en, ev.tip_zh) }}</div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="card mt-16">
            <div class="card-title mb-8">{{ t('algoTitle') }}</div>
            <div class="grid cols-4">
              <div class="stat"><div class="k">{{ t('astar') }}</div><div class="v">{{ plan.algo.astar_expanded }}</div><div class="d">{{ t('gridSize') }} {{ plan.algo.astar_nodes }}</div></div>
              <div class="stat"><div class="k">{{ t('tspGain') }}</div><div class="v">{{ plan.algo.tsp_improvement }}%</div><div class="d">2-opt</div></div>
              <div class="stat"><div class="k">{{ t('variants') }}</div><div class="v">{{ plan.algo.schedule_variants }}</div><div class="d">{{ t('times') }}</div></div>
              <div class="stat"><div class="k">{{ t('r2') }}</div><div class="v">{{ Object.values(plan.algo.regression_r2)[0] }}</div><div class="d">Harmonic regression</div></div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 人流预测 ================= -->
      <section v-if="page === 'crowd'" class="fade-in">
        <div class="page-head"><h2>{{ t('crowdTitle') }}</h2><p>{{ t('crowdSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:220px">
              <label class="label">{{ t('pickAttraction') }}</label>
              <select class="select" v-model="crowdAttraction" @change="queryCrowd">
                <option v-for="a in attractions" :key="a.id" :value="a.id">{{ localText(a.en, a.zh) }}</option>
              </select>
            </div>
            <div class="field" style="margin:0;min-width:180px">
              <label class="label">{{ t('hourLabel') }}: {{ crowdHour }}:00</label>
              <input class="range" type="range" min="0" max="23" v-model.number="crowdHour" @change="queryCrowd" />
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="queryCrowd" :disabled="crowdBusy">{{ crowdBusy ? t('pleaseWait') : t('predict') }}</button>
          </div>
        </div>
        <div class="grid cols-2" v-if="crowdData">
          <div class="card">
            <div class="card-title mb-8">{{ t('predicted') }}</div>
            <div class="row">
              <div v-html="crowdDonut"></div>
              <div style="min-width:0">
                <div class="bold" style="font-size:22px">{{ crowdData.index }} <span class="small faint">/100</span></div>
                <div class="sub">{{ lang === 'zh' ? crowdData.level_zh : crowdData.level_en }}</div>
                <div class="tiny faint">{{ localText(crowdData.en, crowdData.zh) }} · {{ crowdData.hour }}:00</div>
              </div>
            </div>
            <div class="divider"></div>
            <div class="kv">
              <dt>{{ t('bestWindow') }}</dt><dd>{{ crowdData.best.start }}:00 – {{ crowdData.best.end }}:00 · {{ crowdData.best.index }}/100</dd>
              <dt>{{ t('peak') }}</dt><dd>{{ crowdData.peak_hour }}:00</dd>
              <dt>{{ t('r2') }}</dt><dd class="mono">{{ crowdData.model.r2 }}</dd>
              <dt>{{ t('openHours') }}</dt><dd>{{ selectedAttraction ? selectedAttraction.open_text + ' – ' + selectedAttraction.close_text : '-' }}</dd>
              <dt>{{ t('audience') }}</dt><dd>{{ selectedAttraction ? selectedAttraction.audience.join(' / ') : '-' }}</dd>
              <dt>{{ t('indoors') }}</dt><dd>{{ selectedAttraction && selectedAttraction.indoor ? '✔' : '✘' }}</dd>
              <dt>{{ t('rating') }}</dt><dd>{{ selectedAttraction ? selectedAttraction.rating : '-' }}</dd>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('coeffs') }}</div>
            <div class="mono small faint">[{{ crowdData.model.coef.join(', ') }}]</div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('seriesTitle') }}</div>
            <div class="legend">
              <span class="lg accent">{{ t('modelled') }}</span>
              <span class="lg accent2">{{ t('observed') }}</span>
            </div>
            <div class="chart-2" v-html="crowdChart()"></div>
            <div class="chart-2" v-html="observedChart()"></div>
          </div>
        </div>
        <div class="card" v-else>
          <div class="empty"><div class="big">◈</div><div class="small">{{ t('notFound') }}</div></div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card" v-if="!history.length">
          <div class="empty"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
        </div>
        <div class="col" v-else>
          <div class="card hist" v-for="h in history" :key="h.id">
            <div class="between">
              <div>
                <div class="bold">{{ t('dayTitle') }} {{ h.days }} · {{ h.pace }} · ¥{{ UI.fmt(h.budget, 0) }}</div>
                <div class="tiny faint">{{ UI.fmtDate(h.at) }}</div>
              </div>
              <div class="row">
                <button class="btn sm" @click="reuseHistory(h)">{{ t('open') }}</button>
                <button class="btn sm ghost" @click="deleteHistory(h)">{{ t('delete') }}</button>
              </div>
            </div>
            <div class="small muted mt-8">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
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
            <button class="btn sm" @click="exportAudit">{{ t('exportCsvBtn') }}</button>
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
    });                                                                            // 应用配置结束

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
