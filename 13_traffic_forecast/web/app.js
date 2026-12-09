// app.js —— 智能交通拥堵预测与诱导前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面：路网态势（地图 + 路段表 + 预测曲线 + 路线对比 + 事故注入）/ 历史 / 设置 / 管理端（用户、审计、统计、路网参数）。
// 所有图表都是手写 SVG（UI.lineChart / barChart / donut），离线可用；地图由经纬度投影到 0~100 坐标系绘制。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用 API

    // ---------------------------------------------------------------- 双语字典
    const T = {
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navLive: "Live network",
            navHistory: "History",
            navSettings: "Settings",
            navParams: "Network parameters",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            title: "Forecast the next hour, then find the faster road",
            sub: "A 12-node / 20-link Hangzhou network with 48 speed samples per link. AR prediction, Dijkstra induction, z-score anomalies.",
            routeTitle: "Route induction",
            from: "From",
            to: "To",
            compute: "Compare routes",
            computing: "Computing…",
            nowRoute: "Fastest now",
            futureRoute: "Fastest with forecast",
            gain: "Induction gain",
            same: "Same route",
            different: "Alternative route",
            minutes: "min",
            km: "km",
            speed: "km/h",
            index: "Index",
            edges: "links",
            noRoute: "No route available",
            mapTitle: "Network map",
            legend: "Legend",
            smooth: "Smooth",
            slow: "Slow",
            heavy: "Heavy",
            severe: "Severe",
            closed: "Closed",
            alerts: "Alert stream",
            noAlerts: "No alerts right now.",
            incidentTitle: "Incident injection",
            incidentEdge: "Link",
            closeEdge: "Close link",
            restoreEdge: "Restore",
            incidentHint: "Closing a link forces every route to be recomputed around it.",
            tableTitle: "Link status",
            link: "Link",
            current: "Now",
            predicted: "Next hour",
            level: "Level",
            trend: "Trend",
            detailTitle: "Prediction detail",
            selectEdge: "Select a link on the table",
            observed: "Observed",
            forecast: "Forecast",
            r2: "AR R²",
            coef: "Coefficients",
            residual: "Residual σ",
            anomaly: "Anomalies",
            noAnomaly: "None",
            refresh: "Run forecast",
            refreshing: "Forecasting…",
            summary: "Summary",
            closedChip: "Closed",
            trendUp: "faster",
            trendDown: "slower",
            historyTitle: "History",
            historySub: "Route queries and incident injections are stored for this account.",
            routesTab: "Route queries",
            incidentsTab: "Incidents",
            noHistory: "Nothing here yet.",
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
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            about: "About this build",
            methodTitle: "AI methods used",
            paramsTitle: "Network parameters",
            paramsSub: "Administrators can override the speed limit and lane count of a link; forecasts and routes use the new values immediately.",
            limitLabel: "Speed limit",
            lanesLabel: "Lanes",
            save: "Save",
            savedOk: "Parameters saved",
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
            authTitle: "Forecast the jam before you drive into it.",
            authSub: "Autoregressive speed prediction on 20 links, Dijkstra on top of the prediction, and z-score anomalies that flag incidents before the radio does.",
            authPoint1: "AR(3) speed forecast, 6 steps ahead",
            authPoint2: "Dijkstra on current vs predicted speeds",
            authPoint3: "Z-score anomaly detection",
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
            steps: "steps",
            seriesLen: "samples per link",
            interval: "per step",
            avoid: "Avoid these links",
            clearAvoid: "Clear",
            pathSteps: "Steps",
            indexNow: "Now",
            indexNext: "Next hour",
            updated: "Updated",
            noneSelected: "Nothing selected",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navLive: "路网态势",
            navHistory: "历史记录",
            navSettings: "设置",
            navParams: "路网参数",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            title: "预测未来一小时，并找出更快的路",
            sub: "12 节点 / 20 条边的杭州路网，每条边 48 个速度采样。自回归预测 + Dijkstra 诱导 + z-score 异常检测。",
            routeTitle: "路线诱导",
            from: "起点",
            to: "终点",
            compute: "对比路线",
            computing: "计算中…",
            nowRoute: "当前最快",
            futureRoute: "按预测诱导",
            gain: "诱导收益",
            same: "路线相同",
            different: "推荐改道",
            minutes: "分钟",
            km: "公里",
            speed: "km/h",
            index: "指数",
            edges: "条路段",
            noRoute: "无可通行路线",
            mapTitle: "路网地图",
            legend: "图例",
            smooth: "畅通",
            slow: "缓行",
            heavy: "拥堵",
            severe: "严重",
            closed: "封锁",
            alerts: "告警流",
            noAlerts: "当前没有告警。",
            incidentTitle: "事故注入",
            incidentEdge: "路段",
            closeEdge: "封锁路段",
            restoreEdge: "解除封锁",
            incidentHint: "封锁一条路段后，所有路线都会被重新计算绕行。",
            tableTitle: "路段状态",
            link: "路段",
            current: "当前",
            predicted: "未来一小时",
            level: "等级",
            trend: "趋势",
            detailTitle: "预测明细",
            selectEdge: "在表格中选择一条路段",
            observed: "实测",
            forecast: "预测",
            r2: "AR R²",
            coef: "回归系数",
            residual: "残差 σ",
            anomaly: "异常点",
            noAnomaly: "无",
            refresh: "重新预测",
            refreshing: "预测中…",
            summary: "摘要",
            closedChip: "已封锁",
            trendUp: "变快",
            trendDown: "变慢",
            historyTitle: "历史记录",
            historySub: "路线查询与事故注入都会保存在当前账号下。",
            routesTab: "路线查询",
            incidentsTab: "事故记录",
            noHistory: "暂无记录。",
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
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            about: "关于本应用",
            methodTitle: "用到的 AI 方法",
            paramsTitle: "路网参数",
            paramsSub: "管理员可以覆盖路段的限速与车道数，预测与路线会立即使用新参数。",
            limitLabel: "限速",
            lanesLabel: "车道",
            save: "保存",
            savedOk: "参数已保存",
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
            authTitle: "先预测堵点，再决定走哪条路。",
            authSub: "20 条路段的自回归速度预测、基于预测的 Dijkstra 诱导，以及能提前发现事故的 z-score 异常检测。",
            authPoint1: "AR(3) 速度预测，向前 6 步",
            authPoint2: "当前速度 vs 预测速度的 Dijkstra 对比",
            authPoint3: "Z-Score 异常检测",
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
            steps: "步",
            seriesLen: "个采样点/路段",
            interval: "每步",
            avoid: "避让路段",
            clearAvoid: "清空",
            pathSteps: "途经",
            indexNow: "当前",
            indexNext: "未来",
            updated: "更新时间",
            noneSelected: "未选择",
        },
    };

    // 拥堵等级配色：与地图、表格共用，保证视觉一致。
    const LEVEL_COLOR = {smooth: "#22c55e", slow: "#eab308", heavy: "#f97316", severe: "#ef4444"};

    // ---------------------------------------------------------------- 应用
    const app = createApp({
        setup() {
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Traffic Forecast",
                name_zh: "智能交通拥堵预测与诱导",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17843,
                version: "1.0.0",
                accent: "#f97316",
                accent2: "#0ea5e9"
            });
            const lang = ref(UI.getLang("en"));                                         // 界面语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("live");                                                   // 当前页面
            const authMode = ref("login");                                              // 登录/注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证忙碌

            // ---------------- 路网与预测
            const network = ref(null);                                                  // 路网数据
            const edges = ref([]);                                                      // 预测结果（表格）
            const alerts = ref([]);                                                     // 告警流
            const summary = ref({en: "", zh: ""});                                    // 预测摘要
            const selectedEdge = ref("E04");                                            // 当前查看的路段
            const busy = ref(false);                                                    // 预测中
            const incidentEdge = ref("E08");                                            // 事故注入选中的路段
            const incidents = ref([]);                                                  // 当前封锁列表

            // ---------------- 路线
            const routeForm = reactive({from: "n1", to: "n12", avoid: []});            // 路线表单
            const routeResult = ref(null);                                             // 路线结果
            const routeBusy = ref(false);                                              // 计算中

            // ---------------- 其它页面
            const history = ref({routes: [], incidents: []});                         // 历史
            const histTab = ref("routes");                                             // 历史标签
            const users = ref([]);                                                      // 用户
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈
            const paramForm = reactive({edge: "E04", limit: 60, lanes: 4});             // 参数编辑

            // ---------------- 工具
            const t = function (key) {
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? zh : en;
            };
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });
            const pageTitle = computed(function () {
                const map = {
                    live: "title",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    params: "paramsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };
                return t(map[page.value] || "title");
            });
            const navGroups = computed(function () {
                const groups = [{
                    label: t("navLive"), items: [
                        {id: "live", icon: "◈", key: "navLive"},
                        {id: "history", icon: "◷", key: "navHistory"},
                    ]
                }];
                if (isAdmin.value) {
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "params", icon: "⚙", key: "navParams"},
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});
                return groups;
            });
            const selected = computed(function () {                                     // 当前选中的路段（含预测）
                return edges.value.find(function (e) {
                    return e.id === selectedEdge.value;
                }) || null;
            });
            const nodeName = function (id, which) {                                      // 节点名（按语言）
                if (!network.value) {
                    return id;
                }                                         // 未加载
                const found = network.value.nodes.find(function (n) {
                    return n.id === id;
                });  // 查找
                if (!found) {
                    return id;
                }                                                 // 兜底
                return which === "zh" ? found.zh : found.en;                               // 返回
            };
            const levelColor = function (level) {                                        // 等级配色
                return LEVEL_COLOR[level] || "var(--faint)";                               // 兜底
            };

            // ---------------- 认证
            async function submitAuth() {
                authBusy.value = true;
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";
                    const body = authMode.value === "login"
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };
                    const data = await UI.post(path, body);
                    UI.setToken(data.token);
                    await afterLogin(data.user);
                    UI.toast(t("welcomeBack"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    authBusy.value = false;
                }
            }

            async function afterLogin(userData) {
                user.value = userData;                                                    // 保存用户
                page.value = "live";                                                      // 回路网页
                await Promise.all([loadNetwork(), runForecast()]);                         // 并行加载
            }

            async function logout() {
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");
                user.value = null;
                network.value = null;
                edges.value = [];
                routeResult.value = null;
                page.value = "live";
            }

            function handleUnauthorized() {
                user.value = null;
                UI.toast("Session expired", "warn");
            }

            function toggleLang() {
                lang.value = lang.value === "en" ? "zh" : "en";
                UI.setLang(lang.value);
                document.documentElement.setAttribute("lang", lang.value);
            }

            function toggleTheme() {
                theme.value = theme.value === "dark" ? "light" : "dark";
                UI.setTheme(theme.value);
            }

            function go(targetPage) {
                page.value = targetPage;
                if (targetPage === "history") {
                    loadHistory();
                }
                if (targetPage === "users") {
                    loadUsers();
                }
                if (targetPage === "audit") {
                    loadAudit();
                }
                if (targetPage === "stats") {
                    loadStats();
                }
                window.scrollTo({top: 0, behavior: "smooth"});
            }

            function initials(name) {
                return UI.initials(name);
            }

            // ---------------- 数据加载
            async function loadNetwork() {
                try {
                    const data = await UI.get("/api/engine/network");
                    network.value = data;
                    incidents.value = Object.keys(data.state.incidents || {});              // 当前封锁路段
                    if (!edges.value.length) {
                        fillFromNetwork(data);
                    }                      // 首屏用网络数据填表
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function fillFromNetwork(data) {                                            // 用网络快照填表
                edges.value = data.edges.map(function (e) {
                    return {
                        id: e.id, en: e.en, zh: e.zh, from: e.from, to: e.to, km: e.km, limit: e.limit, lanes: e.lanes,
                        current: e.current, predicted: e.predicted, forecast: [], labels: [],
                        index_now: e.index_now, index_next: e.index_next,
                        level_next_en: e.level_en, level_next_zh: e.level_zh,
                        trend: Math.round((e.predicted - e.current) * 10) / 10,
                        anomalies: e.anomalies || [], closed: e.closed, r2: e.r2,
                    };
                }).sort(function (a, b) {
                    return b.index_next - a.index_next;
                });         // 拥堵优先
                if (!edges.value.find(function (e) {
                    return e.id === selectedEdge.value;
                }) && edges.value.length) {
                    selectedEdge.value = edges.value[0].id;                                 // 选中第一条
                }
            }

            async function runForecast() {                                              // 重新预测
                busy.value = true;
                try {
                    const data = await UI.post("/api/engine/forecast", {});
                    edges.value = data.edges.map(function (e) {
                        return e;
                    });               // 覆盖表格
                    alerts.value = data.alerts;                                             // 告警
                    summary.value = {en: data.summary_en, zh: data.summary_zh};            // 摘要
                    if (!edges.value.find(function (e) {
                        return e.id === selectedEdge.value;
                    }) && edges.value.length) {
                        selectedEdge.value = edges.value[0].id;
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    busy.value = false;
                }
            }

            // ---------------- 地图
            function mapSvg() {                                                         // 生成路网 SVG
                if (!network.value) {
                    return "";
                }                                         // 未加载
                const nodes = network.value.nodes;
                const lats = nodes.map(function (n) {
                    return n.lat;
                });
                const lons = nodes.map(function (n) {
                    return n.lon;
                });
                const latMin = Math.min.apply(null, lats) - 0.01, latMax = Math.max.apply(null, lats) + 0.01;
                const lonMin = Math.min.apply(null, lons) - 0.01, lonMax = Math.max.apply(null, lons) + 0.01;
                const project = function (lat, lon) {                                      // 经纬度 -> 0~100
                    const x = (lon - lonMin) / (lonMax - lonMin) * 100;
                    const y = (latMax - lat) / (latMax - latMin) * 100;
                    return [Math.round(x * 100) / 100, Math.round(y * 100) / 100];
                };
                const routeEdgesNow = {};                                                  // 当前路线用到的边
                const routeEdgesFuture = {};                                               // 诱导路线用到的边
                if (routeResult.value && routeResult.value.comparison) {
                    (routeResult.value.comparison.now.legs || []).forEach(function (l) {
                        routeEdgesNow[l.edge] = true;
                    });
                    (routeResult.value.comparison.future.legs || []).forEach(function (l) {
                        routeEdgesFuture[l.edge] = true;
                    });
                }
                let svg = '<svg class="net-svg" viewBox="0 0 100 100" role="img" aria-label="network map">';
                svg += '<rect x="0" y="0" width="100" height="100" fill="var(--surface-3)" opacity="0.3"/>';
                edges.value.forEach(function (e) {                                         // 先画所有边
                    const a = nodes.find(function (n) {
                        return n.id === e.from;
                    });
                    const b = nodes.find(function (n) {
                        return n.id === e.to;
                    });
                    if (!a || !b) {
                        return;
                    }
                    const p1 = project(a.lat, a.lon), p2 = project(b.lat, b.lon);
                    const isNow = routeEdgesNow[e.id], isFuture = routeEdgesFuture[e.id];
                    const color = e.closed ? "#94a3b8" : levelColor(e.level_next_en === "Smooth" ? "smooth" : (e.level_next_en === "Slow" ? "slow" : (e.level_next_en === "Heavy" ? "heavy" : "severe")));
                    const width = e.closed ? 0.5 : (isNow || isFuture ? 1.7 : 0.9);
                    svg += '<line x1="' + p1[0] + '" y1="' + p1[1] + '" x2="' + p2[0] + '" y2="' + p2[1] + '" stroke="' + color + '" stroke-width="' + width + '" stroke-linecap="round" opacity="0.85"' + (e.closed ? ' stroke-dasharray="2 1.4"' : '') + '><title>' + UI.escape((lang.value === 'zh' ? e.zh : e.en) + ' · ' + e.index_next + '/100') + '</title></line>';
                });
                if (routeResult.value && routeResult.value.comparison) {                    // 叠加路线
                    const pathOf = function (cmpKey, color, dash) {
                        const path = routeResult.value.comparison[cmpKey].path || [];
                        for (let i = 0; i < path.length - 1; i++) {
                            const a = nodes.find(function (n) {
                                return n.id === path[i];
                            });
                            const b = nodes.find(function (n) {
                                return n.id === path[i + 1];
                            });
                            if (!a || !b) {
                                continue;
                            }
                            const p1 = project(a.lat, a.lon), p2 = project(b.lat, b.lon);
                            svg += '<line x1="' + p1[0] + '" y1="' + p1[1] + '" x2="' + p2[0] + '" y2="' + p2[1] + '" stroke="' + color + '" stroke-width="2.2" stroke-linecap="round"' + (dash ? ' stroke-dasharray="3 2"' : '') + ' opacity="0.95"/>';
                        }
                    };
                    pathOf("now", "#f59e0b", false);                                          // 当前路线：琥珀色实线
                    pathOf("future", "#0ea5e9", true);                                        // 诱导路线：天蓝色虚线
                }
                nodes.forEach(function (n) {                                               // 再画节点
                    const p = project(n.lat, n.lon);
                    svg += '<circle cx="' + p[0] + '" cy="' + p[1] + '" r="1.9" fill="var(--surface)" stroke="var(--accent)" stroke-width="0.6"/>';
                    svg += '<text x="' + (p[0] + 2.4) + '" y="' + (p[1] + 1) + '" font-size="2.6" fill="var(--text)">' + UI.escape(lang.value === 'zh' ? n.zh : n.en) + '</text>';
                });
                svg += "</svg>";
                return svg;
            }

            // ---------------- 路线
            async function computeRoute() {
                if (routeForm.from === routeForm.to) {
                    UI.toast("Pick two different nodes", "warn");
                    return;
                }
                routeBusy.value = true;
                try {
                    routeResult.value = await UI.post("/api/engine/route", {
                        from: routeForm.from, to: routeForm.to, avoid: routeForm.avoid,
                    });
                    UI.toast(t("compute") + " ✓", "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                    routeResult.value = null;
                } finally {
                    routeBusy.value = false;
                }
            }

            function toggleAvoid(eid) {                                                 // 切换避让
                const idx = routeForm.avoid.indexOf(eid);
                if (idx >= 0) {
                    routeForm.avoid.splice(idx, 1);
                } else {
                    routeForm.avoid.push(eid);
                }
            }

            function clearAvoid() {
                routeForm.avoid = [];
            }                              // 清空避让

            // ---------------- 事故
            async function injectIncident(action) {
                try {
                    const data = await UI.post("/api/engine/incident", {edge: incidentEdge.value, action: action});
                    alerts.value = data.alerts;                                              // 更新告警
                    incidents.value = Object.keys(data.state.incidents || {});                // 更新封锁列表
                    await loadNetwork();                                                     // 刷新路网
                    if (routeResult.value) {
                        await computeRoute();
                    }                          // 有路线则重算
                    UI.toast(localText(data.nodes_hint_en, data.nodes_hint_zh), "ok");        // 提示影响范围
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            // ---------------- 图表
            function pad2(n) {
                return (n < 10 ? "0" : "") + n;
            }                         // 两位补零
            function backLabels(count, firstFuture) {                                   // 由首个未来时刻反推历史时刻标签
                if (!firstFuture) {
                    return [];
                }                                          // 没有未来标签
                const parts = String(firstFuture).split(":");                             // 拆分 HH:MM
                const base = parseInt(parts[0], 10) * 60 + parseInt(parts[1], 10);         // 换算成分钟
                const out = [];                                                           // 结果
                for (let i = count; i > 0; i--) {                                         // 向前回溯
                    const minute = (base - i * 10 + 1440) % 1440;                           // 每点 10 分钟
                    out.push(pad2(Math.floor(minute / 60)) + ":" + pad2(minute % 60));       // 格式化
                }
                return out;                                                               // 返回
            }

            function forecastChart() {                                                   // 所选路段的实测+预测
                if (!selected.value) {
                    return "";
                }                                        // 未选中
                const observed = (selected.value.smooth || []).map(function (v) {
                    return v;
                });  // 最近 12 个平滑点
                const future = selected.value.forecast || [];                              // 未来 6 个点
                const futureLabels = selected.value.labels || [];                          // 未来时刻
                const labels = backLabels(observed.length, futureLabels[0]).concat(futureLabels);  // 完整时间轴
                const series = observed.concat(future);                                   // 合并序列
                if (series.length < 2) {
                    return "";
                }                                     // 数据不足
                return UI.lineChart(series, {width: 680, height: 220, labels: labels, decimals: 1});  // 画图
            }

            function pathLabel(path) {                                                   // 路径的中文/英文名串
                if (!path || !path.length) {
                    return "";
                }                                  // 空路径
                return path.map(function (id) {
                    return nodeName(id);
                }).join(" → ");       // 拼接
            }

            function indexBars() {                                                       // 拥堵指数柱状图
                const items = edges.value.slice(0, 10).map(function (e) {
                    return {
                        label: (lang.value === 'zh' ? e.zh : e.en).slice(0, 8),
                        value: e.index_next,
                        color: levelColor(e.level_next_en === "Smooth" ? "smooth" : (e.level_next_en === "Slow" ? "slow" : (e.level_next_en === "Heavy" ? "heavy" : "severe"))),
                    };
                });
                if (!items.length) {
                    return "";
                }
                return UI.barChart(items, {width: 640, height: 200});
            }

            function selectRow(e) {
                selectedEdge.value = e.id;
            }                          // 表格点选

            // ---------------- 参数（管理员）
            function loadParams() {                                                      // 用当前值填表单
                const found = (network.value ? network.value.edges : []).find(function (e) {
                    return e.id === paramForm.edge;
                });
                if (found) {
                    paramForm.limit = found.limit;
                    paramForm.lanes = found.lanes;
                }
            }

            async function saveParams() {                                               // 保存参数
                try {
                    await UI.patch("/api/engine/params", {
                        edge: paramForm.edge,
                        limit: paramForm.limit,
                        lanes: paramForm.lanes
                    });
                    UI.toast(t("savedOk"), "ok");
                    await loadNetwork();
                    await runForecast();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            // ---------------- 历史
            async function loadHistory() {
                try {
                    history.value = await UI.get("/api/engine/history");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteHistory(item) {
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");
                if (!ok) {
                    return;
                }
                try {
                    await UI.del("/api/records/" + item.id);
                    if (histTab.value === "routes") {
                        history.value.routes = history.value.routes.filter(function (h) {
                            return h.id !== item.id;
                        });
                    } else {
                        history.value.incidents = history.value.incidents.filter(function (h) {
                            return h.id !== item.id;
                        });
                    }
                    UI.toast(t("deleted"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function reuseRoute(item) {                                                 // 复用历史路线
                routeForm.from = item.from || "n1";
                routeForm.to = item.to || "n12";
                page.value = "live";
                computeRoute();
            }

            // ---------------- 设置
            async function updatePassword() {
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);
                    UI.setToken(data.token);
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";
                    UI.toast(t("passwordUpdated"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function submitFeedback() {
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});
                    feedback.comment = "";
                    UI.toast(t("feedbackThanks"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            // ---------------- 管理端
            async function loadUsers() {
                try {
                    const data = await UI.get("/api/admin/users");
                    users.value = data.users;
                    userStats.value = data.stats;
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function createUser() {
                const payload = {username: "", password: "", display_name: "", role: "user"};
                const id = await UI.modal({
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
                }
                try {
                    await UI.post("/api/admin/users", payload);
                    UI.toast(t("userCreated"), "ok");
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function toggleActive(u) {
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function resetUserPassword(u) {
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");
                if (!value) {
                    return;
                }
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});
                    UI.toast(t("save"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteUser(u) {
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));
                if (!ok) {
                    return;
                }
                try {
                    await UI.del("/api/admin/users/" + u.id);
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadAudit() {
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function exportAudit() {
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});
                    const blob = await resp.blob();
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();
                    URL.revokeObjectURL(url);
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadStats() {
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function actionBars() {
                if (!stats.value) {
                    return "";
                }
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });
                return UI.barChart(items, {width: 640, height: 230});
            }

            // ---------------- 初始化
            onMounted(async function () {
                UI.onUnauthorized = handleUnauthorized;
                UI.setTheme(theme.value);
                document.documentElement.setAttribute("lang", lang.value);
                try {
                    const m = await UI.get("/api/meta");
                    meta.value = m;
                    document.title = localText(m.name_en, m.name_zh);
                    document.documentElement.style.setProperty("--accent", m.accent || "#f97316");
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#0ea5e9");
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                } catch (e) { /* 不阻塞 */
                }
                if (UI.getToken()) {
                    try {
                        const me = await UI.get("/api/auth/me");
                        await afterLogin(me.user);
                    } catch (e) {
                        UI.setToken("");
                    }
                }
            });

            function hexToSoft(hex) {
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
                if (!m) {
                    return "rgba(249,115,22,0.14)";
                }
                const n = parseInt(m[1], 16);
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
                return "rgba(" + r + "," + g + "," + b + ",0.14)";
            }

            // ---------------- 暴露给模板
            return {
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,
                network, edges, alerts, summary, selectedEdge, selected, busy, incidentEdge, incidents,
                routeForm, routeResult, routeBusy, history, histTab, users, userStats, audit, stats,
                pwdForm, feedback, paramForm,
                navGroups, pageTitle, isAdmin, nodeName, levelColor,
                toggleLang, toggleTheme, go, initials, submitAuth, logout,
                loadNetwork, runForecast, mapSvg, computeRoute, toggleAvoid, clearAvoid,
                injectIncident, forecastChart, indexBars, selectRow, loadParams, saveParams, pathLabel,
                loadHistory, deleteHistory, reuseRoute, updatePassword, submitFeedback,
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,
                loadAudit, exportAudit, loadStats, actionBars,
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">TF</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 13</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('seriesLen') }}: 48</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('routeTitle') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('alerts') }}</span></div></div>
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
      <div class="brand-mark">TF</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 13 · Traffic</div>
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
      <!-- ================= 路网态势 ================= -->
      <section v-if="page === 'live'" class="fade-in">
        <div class="page-head"><h2>{{ t('title') }}</h2><p>{{ t('sub') }}</p></div>

        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('routeTitle') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="runForecast" :disabled="busy">{{ busy ? t('refreshing') : t('refresh') }}</button>
            </div>
            <div class="grid cols-2" style="gap:12px">
              <div class="field">
                <label class="label">{{ t('from') }}</label>
                <select class="select" v-model="routeForm.from">
                  <option v-for="n in (network ? network.nodes : [])" :key="n.id" :value="n.id">{{ localText(n.en, n.zh) }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('to') }}</label>
                <select class="select" v-model="routeForm.to">
                  <option v-for="n in (network ? network.nodes : [])" :key="n.id" :value="n.id">{{ localText(n.en, n.zh) }}</option>
                </select>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('avoid') }} <span class="tiny faint">({{ routeForm.avoid.length }})</span></label>
              <div class="tag-list">
                <button class="pill" v-for="e in edges" :key="e.id" :class="{ on: routeForm.avoid.includes(e.id) }" @click="toggleAvoid(e.id)">{{ e.id }}</button>
              </div>
            </div>
            <div class="row wrap mt-12">
              <button class="btn primary" @click="computeRoute" :disabled="routeBusy">{{ routeBusy ? t('computing') : t('compute') }}</button>
              <button class="btn ghost" @click="clearAvoid">{{ t('clearAvoid') }}</button>
            </div>

            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('incidentTitle') }}</div>
            <div class="small faint mb-8">{{ t('incidentHint') }}</div>
            <select class="select mb-8" v-model="incidentEdge">
              <option v-for="e in edges" :key="e.id" :value="e.id">{{ e.id }} · {{ localText(e.en, e.zh) }}</option>
            </select>
            <div class="row">
              <button class="btn danger sm" @click="injectIncident('close')">{{ t('closeEdge') }}</button>
              <button class="btn sm" @click="injectIncident('restore')">{{ t('restoreEdge') }}</button>
            </div>
            <div class="tag-list mt-12" v-if="incidents.length">
              <span class="chip danger" v-for="id in incidents" :key="id">{{ id }} {{ t('closedChip') }}</span>
            </div>
          </div>

          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('mapTitle') }}</div>
              <div class="spacer"></div>
              <div class="legend inline">
                <span class="lg"><i :style="{ background: levelColor('smooth') }"></i>{{ t('smooth') }}</span>
                <span class="lg"><i :style="{ background: levelColor('slow') }"></i>{{ t('slow') }}</span>
                <span class="lg"><i :style="{ background: levelColor('heavy') }"></i>{{ t('heavy') }}</span>
                <span class="lg"><i :style="{ background: levelColor('severe') }"></i>{{ t('severe') }}</span>
              </div>
            </div>
            <div class="map-wrap" v-html="mapSvg()"></div>
            <div class="small muted mt-8" v-if="summary.en">{{ lang === 'zh' ? summary.zh : summary.en }}</div>
          </div>
        </div>

        <!-- 路线对比 -->
        <div class="grid cols-2 mt-16" v-if="routeResult">
          <div class="card route-card now">
            <div class="card-title mb-8">{{ t('nowRoute') }}</div>
            <div class="big-num">{{ routeResult.comparison.now.minutes }} <span class="unit">{{ t('minutes') }}</span></div>
            <div class="small muted">{{ routeResult.comparison.now.km }} {{ t('km') }} · {{ routeResult.comparison.now.legs.length }} {{ t('edges') }}</div>
            <div class="path mono small mt-8">{{ pathLabel(routeResult.comparison.now.path) }}</div>
            <div class="divider"></div>
            <div class="leg" v-for="(l, i) in routeResult.comparison.now.legs" :key="i">
              <span class="lg-name">{{ localText(l.en, l.zh) }}</span>
              <span class="mono tiny">{{ l.km }} {{ t('km') }} · {{ l.speed }} {{ t('speed') }} · {{ l.minutes }} {{ t('minutes') }}</span>
              <span class="chip tiny" :style="{ color: levelColor(l.index >= 72 ? 'severe' : (l.index >= 56 ? 'heavy' : (l.index >= 35 ? 'slow' : 'smooth'))) }">{{ l.index }}</span>
            </div>
          </div>
          <div class="card route-card future">
            <div class="card-title mb-8">{{ t('futureRoute') }}</div>
            <div class="big-num">{{ routeResult.comparison.future.minutes }} <span class="unit">{{ t('minutes') }}</span></div>
            <div class="row">
              <span class="chip" :class="routeResult.comparison.same_route ? 'warn' : 'ok'">{{ routeResult.comparison.same_route ? t('same') : t('different') }}</span>
              <span class="chip accent">{{ t('gain') }} {{ routeResult.comparison.gain_minutes }} {{ t('minutes') }}</span>
            </div>
            <div class="path mono small mt-8">{{ pathLabel(routeResult.comparison.future.path) }}</div>
            <div class="divider"></div>
            <div class="leg" v-for="(l, i) in routeResult.comparison.future.legs" :key="i">
              <span class="lg-name">{{ localText(l.en, l.zh) }}</span>
              <span class="mono tiny">{{ l.km }} {{ t('km') }} · {{ l.speed }} {{ t('speed') }} · {{ l.minutes }} {{ t('minutes') }}</span>
              <span class="chip tiny" :style="{ color: levelColor(l.index >= 72 ? 'severe' : (l.index >= 56 ? 'heavy' : (l.index >= 35 ? 'slow' : 'smooth'))) }">{{ l.index }}</span>
            </div>
          </div>
        </div>

        <!-- 告警 + 指数图 -->
        <div class="grid cols-2 mt-16">
          <div class="card">
            <div class="card-title mb-8">{{ t('alerts') }}</div>
            <div class="empty" v-if="!alerts.length"><div class="small">{{ t('noAlerts') }}</div></div>
            <div class="alert-row" v-for="(a, i) in alerts" :key="i" :class="a.kind">
              <span class="chip" :class="a.severity >= 3 ? 'danger' : (a.severity === 2 ? 'warn' : '')">{{ a.kind }}</span>
              <span class="small">{{ lang === 'zh' ? a.zh : a.en }}</span>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('index') }} · top 10</div>
            <div v-html="indexBars()"></div>
          </div>
        </div>

        <!-- 路段表 -->
        <div class="card flush mt-16">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ t('tableTitle') }}</div>
            <span class="tiny faint">{{ edges.length }} {{ t('edges') }}</span>
          </div>
          <div class="table-scroll">
            <table class="table">
              <thead><tr>
                <th>{{ t('link') }}</th><th>{{ t('km') }}</th><th>{{ t('speed') }}</th><th>{{ t('current') }}</th>
                <th>{{ t('predicted') }}</th><th>{{ t('indexNow') }}</th><th>{{ t('indexNext') }}</th>
                <th>{{ t('level') }}</th><th>{{ t('trend') }}</th><th>{{ t('anomaly') }}</th>
              </tr></thead>
              <tbody>
                <tr v-for="e in edges" :key="e.id" :class="{ selected: selectedEdge === e.id }" @click="selectRow(e)">
                  <td><div class="bold">{{ e.id }} · {{ localText(e.en, e.zh) }}</div><div class="tiny faint">{{ nodeName(e.from) }} → {{ nodeName(e.to) }}</div></td>
                  <td class="mono small">{{ e.km }}</td>
                  <td class="small">{{ e.current }} → {{ e.predicted }}</td>
                  <td><span class="dotv" :style="{ background: levelColor(e.index_now >= 72 ? 'severe' : (e.index_now >= 56 ? 'heavy' : (e.index_now >= 35 ? 'slow' : 'smooth'))) }"></span>{{ e.index_now }}</td>
                  <td><span class="dotv" :style="{ background: levelColor(e.index_next >= 72 ? 'severe' : (e.index_next >= 56 ? 'heavy' : (e.index_next >= 35 ? 'slow' : 'smooth'))) }"></span>{{ e.index_next }}</td>
                  <td class="small">{{ e.limit }}</td>
                  <td><span class="chip" :class="e.closed ? 'danger' : ''">{{ e.closed ? t('closedChip') : (lang === 'zh' ? e.level_next_zh : e.level_next_en) }}</span></td>
                  <td class="small" :class="e.trend >= 0 ? 'ok-text' : 'danger-text'">{{ e.trend > 0 ? '+' : '' }}{{ e.trend }} {{ e.trend >= 0 ? t('trendUp') : t('trendDown') }}</td>
                  <td class="small faint">{{ e.anomalies && e.anomalies.length ? e.anomalies.length : t('noAnomaly') }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 预测明细 -->
        <div class="card mt-16">
          <div class="card-head">
            <div class="card-title">{{ t('detailTitle') }} · {{ selected ? localText(selected.en, selected.zh) : t('noneSelected') }}</div>
            <div class="spacer"></div>
            <div class="legend inline">
              <span class="lg accent">{{ t('observed') }}</span>
              <span class="lg accent2">{{ t('forecast') }}</span>
            </div>
          </div>
          <div v-if="selected">
            <div class="chart-2" v-html="forecastChart()"></div>
            <div class="grid cols-4 mt-12">
              <div class="stat"><div class="k">{{ t('r2') }}</div><div class="v">{{ selected.r2 }}</div></div>
              <div class="stat"><div class="k">{{ t('residual') }}</div><div class="v">{{ selected.residual_std }}</div></div>
              <div class="stat"><div class="k">{{ t('coef') }}</div><div class="v mono" style="font-size:13px">{{ (selected.coef || []).join(', ') }}</div></div>
              <div class="stat"><div class="k">{{ t('forecast') }}</div><div class="v" style="font-size:15px">{{ (selected.forecast || []).join(' · ') }}</div></div>
            </div>
          </div>
          <div class="empty" v-else><div class="small">{{ t('selectEdge') }}</div></div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="seg mb-16">
          <button :class="{ on: histTab === 'routes' }" @click="histTab = 'routes'">{{ t('routesTab') }}</button>
          <button :class="{ on: histTab === 'incidents' }" @click="histTab = 'incidents'">{{ t('incidentsTab') }}</button>
        </div>
        <div class="card" v-if="histTab === 'routes' && !history.routes.length">
          <div class="empty"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
        </div>
        <div class="col" v-if="histTab === 'routes'">
          <div class="card hist" v-for="h in history.routes" :key="h.id">
            <div class="between">
              <div class="small faint">{{ UI.fmtDate(h.at) }} · {{ nodeName(h.from) }} → {{ nodeName(h.to) }}</div>
              <div class="row">
                <button class="btn sm" @click="reuseRoute(h)">{{ t('compute') }}</button>
                <button class="btn sm ghost" @click="deleteHistory(h)">{{ t('delete') }}</button>
              </div>
            </div>
            <div class="mt-8">{{ h.now_minutes }} {{ t('minutes') }} → {{ h.future_minutes }} {{ t('minutes') }} · {{ t('gain') }} {{ h.gain }} {{ t('minutes') }}</div>
          </div>
        </div>
        <div class="card" v-if="histTab === 'incidents' && !history.incidents.length">
          <div class="empty"><div class="big">⚠</div><div class="small">{{ t('noHistory') }}</div></div>
        </div>
        <div class="col" v-if="histTab === 'incidents'">
          <div class="card hist" v-for="h in history.incidents" :key="h.id">
            <div class="between">
              <div class="small faint">{{ UI.fmtDate(h.at) }} · {{ h.edge }} · {{ h.action }}</div>
              <button class="btn sm ghost" @click="deleteHistory(h)">{{ t('delete') }}</button>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 路网参数（管理员） ================= -->
      <section v-if="page === 'params' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('paramsTitle') }}</h2><p>{{ t('paramsSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:220px">
              <label class="label">{{ t('incidentEdge') }}</label>
              <select class="select" v-model="paramForm.edge" @change="loadParams">
                <option v-for="e in edges" :key="e.id" :value="e.id">{{ e.id }} · {{ localText(e.en, e.zh) }}</option>
              </select>
            </div>
            <div class="field" style="margin:0;width:150px">
              <label class="label">{{ t('limitLabel') }}</label>
              <input class="input" type="number" min="10" max="140" v-model.number="paramForm.limit" />
            </div>
            <div class="field" style="margin:0;width:120px">
              <label class="label">{{ t('lanesLabel') }}</label>
              <input class="input" type="number" min="1" max="10" v-model.number="paramForm.lanes" />
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="saveParams">{{ t('save') }}</button>
          </div>
        </div>
        <div class="card flush">
          <table class="table">
            <thead><tr><th>{{ t('link') }}</th><th>{{ t('km') }}</th><th>{{ t('limitLabel') }}</th><th>{{ t('lanesLabel') }}</th><th>{{ t('indexNext') }}</th><th>{{ t('level') }}</th></tr></thead>
            <tbody>
              <tr v-for="e in edges" :key="e.id">
                <td><div class="bold">{{ e.id }} · {{ localText(e.en, e.zh) }}</div></td>
                <td class="mono small">{{ e.km }}</td>
                <td class="mono small">{{ e.limit }}</td>
                <td class="mono small">{{ e.lanes }}</td>
                <td class="mono small">{{ e.index_next }}</td>
                <td class="small">{{ lang === 'zh' ? e.level_next_zh : e.level_next_en }}</td>
              </tr>
            </tbody>
          </table>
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
    });

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
