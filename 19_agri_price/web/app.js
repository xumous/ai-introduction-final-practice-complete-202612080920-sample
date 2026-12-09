// app.js —— 项目 19「农产品价格波动预测」前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
// 1. 登录 / 注册；
// 2. 价格预测：作物 / 市场 / 数量选择 → 7 天预测折线（带 95% 区间带）→ 建议卡 → 明细表 → 回测指标；
// 3. 历史、设置；
// 4. 管理端：用户、审计、统计。
//
// 图表全部是手写 SVG：折线图需要“区间带 + 历史/预测分界”，通用 lineChart 画不出来，
// 所以这里单独实现 bandChart 与 compareChart，保证离线、无第三方图表库。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                 // 解构 Vue 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navForecast: "Forecast",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            fcTitle: "Seven-day price forecast",
            fcSub: "Pick a crop and a market. A weather-aware linear regression predicts the next seven days with a 95% interval.",
            crop: "Crop",
            market: "Market",
            volume: "Volume (kg)",
            run: "Forecast",
            running: "Forecasting…",
            latest: "Latest price",
            day7: "Day-7 forecast",
            change7: "7-day change",
            volatility: "Daily volatility",
            chartTitle: "History and forecast",
            chartSub: "Solid line is history, dashed line is the forecast, the shaded band is the 95% interval.",
            history: "History",
            forecast: "Forecast",
            interval: "95% interval",
            today: "Today",
            adviceTitle: "What to do",
            bestSell: "Best selling day",
            bestHarvest: "Harvest window",
            revenueToday: "Revenue if sold today",
            revenueBest: "Revenue on the best day",
            extra: "Extra revenue",
            tableTitle: "Daily detail",
            date: "Date",
            price: "Price",
            lower: "Lower",
            upper: "Upper",
            dayChange: "Day change",
            weather: "Weather",
            temp: "Temp",
            rain: "Rain",
            humidity: "Humidity",
            btTitle: "Backtest",
            btSub: "Train on days 1–50, then predict days 51–60 one step ahead with true lags.",
            runBacktest: "Run backtest",
            btRunning: "Running…",
            trainSize: "Train days",
            testSize: "Test days",
            metricR2: "R²",
            metricMae: "MAE",
            metricMape: "MAPE",
            metricRmse: "RMSE",
            residual: "Residual σ",
            annualVol: "Annualised volatility",
            btNote: "A good R² on the test window means the model generalises, not just memorises.",
            actual: "Actual",
            predicted: "Predicted",
            compareTitle: "Actual vs predicted (test window)",
            summary: "Summary",
            disclaimer: "Disclaimer",
            export: "Export result (JSON)",
            noResult: "No forecast yet",
            noResultHint: "Choose a crop and market, then press Forecast.",
            historyTitle: "Forecast history",
            historySub: "Every forecast you run while signed in is stored locally.",
            noHistory: "No forecasts yet.",
            delete: "Delete",
            deleted: "Deleted",
            view: "Load",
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
            createdAt: "Created",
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
            authTitle: "Seven days ahead, with a range you can plan around.",
            authSub: "Weather-aware regression and autoregressive lags turn sixty days of prices into a seven-day forecast with a 95% band.",
            authPoint1: "Weather + lag features in one regression",
            authPoint2: "Recursive seven-day forecast with interval",
            authPoint3: "Backtest R² / MAE so you know how much to trust it",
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
            guestNote: "Sign in to keep your forecast history",
            loading: "Loading…",
            cny: "CNY/kg",
            perKg: "CNY/kg",
            days: "days",
            sample: "sample",
            exportDone: "Result exported",
            langUnit: "kg",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navForecast: "价格预测",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            fcTitle: "未来七天价格预测",
            fcSub: "选择作物与市场，带天气特征的线性回归预测未来七天，并给出 95% 区间。",
            crop: "作物",
            market: "市场",
            volume: "数量（公斤）",
            run: "开始预测",
            running: "预测中…",
            latest: "最新价格",
            day7: "第 7 天预测",
            change7: "7 日涨跌",
            volatility: "日波动率",
            chartTitle: "历史与预测",
            chartSub: "实线为历史，虚线为预测，阴影带为 95% 区间。",
            history: "历史",
            forecast: "预测",
            interval: "95% 区间",
            today: "今天",
            adviceTitle: "决策建议",
            bestSell: "最佳出售日",
            bestHarvest: "采摘窗口",
            revenueToday: "今天出售收入",
            revenueBest: "最佳日收入",
            extra: "增收",
            tableTitle: "逐日明细",
            date: "日期",
            price: "价格",
            lower: "下界",
            upper: "上界",
            dayChange: "日环比",
            weather: "天气",
            temp: "温度",
            rain: "降雨",
            humidity: "湿度",
            btTitle: "回测",
            btSub: "前 50 天训练，再用真实滞后值对第 51–60 天做一步预测。",
            runBacktest: "运行回测",
            btRunning: "回测中…",
            trainSize: "训练天数",
            testSize: "测试天数",
            metricR2: "R²",
            metricMae: "MAE",
            metricMape: "MAPE",
            metricRmse: "RMSE",
            residual: "残差 σ",
            annualVol: "年化波动率",
            btNote: "测试窗口上的 R² 说明模型能泛化，而不是只记住了训练集。",
            actual: "真实值",
            predicted: "预测值",
            compareTitle: "真实值 vs 预测值（测试窗口）",
            summary: "摘要",
            disclaimer: "免责声明",
            export: "导出结果（JSON）",
            noResult: "还没有预测",
            noResultHint: "选择作物与市场，点击“开始预测”。",
            historyTitle: "预测历史",
            historySub: "登录状态下每次预测都会保存在本地数据库。",
            noHistory: "暂无预测记录。",
            delete: "删除",
            deleted: "已删除",
            view: "载入",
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
            createdAt: "创建于",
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
            authTitle: "提前七天，看见可以据此决策的价格区间。",
            authSub: "带天气特征的回归与自回归滞后项，把 60 天价格变成未来 7 天预测与 95% 区间。",
            authPoint1: "天气 + 滞后特征的多元回归",
            authPoint2: "递推七天预测与区间估计",
            authPoint3: "回测 R² / MAE，知道该信多少",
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
            guestNote: "登录后可保存预测历史",
            loading: "加载中…",
            cny: "元/公斤",
            perKg: "元/公斤",
            days: "天",
            sample: "样本",
            exportDone: "结果已导出",
            langUnit: "公斤",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Agri Price Forecast",
                name_zh: "农产品价格波动预测",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17849,
                version: "1.0.0",
                accent: "#ca8a04",
                accent2: "#16a34a"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("forecast");                                               // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 预测状态
            const crops = ref([]);                                                      // 作物列表
            const markets = ref([]);                                                    // 市场列表
            const combos = ref([]);                                                     // 15 个组合行情
            const cropId = ref("greens");                                               // 当前作物
            const marketId = ref("hz");                                                 // 当前市场
            const volume = ref(500);                                                    // 数量（公斤）
            const result = ref(null);                                                   // 预测结果
            const busy = ref(false);                                                    // 预测中
            const bt = ref(null);                                                       // 回测结果
            const btBusy = ref(false);                                                  // 回测中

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
                    forecast: "fcTitle", history: "historyTitle", settings: "settingsTitle",
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };        // 映射
                return t(map[page.value] || "fcTitle");                                   // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{
                    label: t("navForecast"), items: [
                        {id: "forecast", icon: "◈", key: "navForecast"},                       // 预测
                        {id: "history", icon: "◷", key: "navHistory"},                         // 历史
                    ]
                }];                                                                     // 第一组
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                           // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                           // 审计
                            {id: "stats", icon: "◕", key: "navStats"},                           // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const currentCombo = computed(function () {                                 // 当前组合行情
                return combos.value.find(function (c) {
                    return c.crop === cropId.value && c.market === marketId.value;
                }) || null;  // 查找
            });
            const bestRow = computed(function () {                                      // 预测最高价那天
                if (!result.value) {
                    return null;
                }                                       // 无结果
                return result.value.recommendation.best_sell;                             // 建议里已经算好
            });

            // ---------------- 通用方法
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
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母
            function hexToSoft(hex) {                                                   // 16 进制转淡色底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(202,138,4,0.14)";
                }                                // 默认金
                const n = parseInt(m[1], 16);                                             // 转数字
                return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + ",0.14)";  // 组装
            }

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
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    authBusy.value = false;                                                 // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "forecast";                                                  // 回预测页
                await loadCrops();                                                        // 加载作物
                if (!result.value) {
                    await runForecast();
                }                                // 首次自动预测
            }

            async function logout() {                                                   // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                result.value = null;                                                      // 清结果
                bt.value = null;                                                          // 清回测
                page.value = "forecast";                                                  // 回预测页
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 作物 / 预测
            async function loadCrops() {                                                // 加载作物与市场
                try {
                    const data = await UI.get("/api/engine/crops");                          // 请求
                    crops.value = data.crops || [];                                         // 作物
                    markets.value = data.markets || [];                                     // 市场
                    combos.value = data.combos || [];                                       // 组合行情
                    if (!crops.value.find(function (c) {
                        return c.id === cropId.value;
                    })) {  // 默认作物是否存在
                        cropId.value = crops.value.length ? crops.value[0].id : "greens";      // 修正
                    }
                    if (!markets.value.find(function (m) {
                        return m.id === marketId.value;
                    })) {  // 默认市场是否存在
                        marketId.value = markets.value.length ? markets.value[0].id : "hz";     // 修正
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function runForecast() {                                              // 执行预测
                const vol = Number(volume.value);                                         // 数量
                if (!isFinite(vol) || vol < 1 || vol > 1000000) {                          // 校验
                    UI.toast(t("volume") + " 1 – 1,000,000", "warn");                       // 提示
                    return;                                                                 // 结束
                }
                busy.value = true;                                                        // 忙碌
                try {
                    result.value = await UI.post("/api/engine/forecast", {                   // 请求
                        crop: cropId.value, market: marketId.value, volume: vol,
                    });
                    UI.toast(t("saved"), "ok");                                             // 提示
                    await runBacktest();                                                    // 顺便刷新回测
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    busy.value = false;                                                     // 解除忙碌
                }
            }

            async function runBacktest() {                                              // 执行回测
                btBusy.value = true;                                                      // 忙碌
                try {
                    bt.value = await UI.post("/api/engine/backtest", {crop: cropId.value, market: marketId.value});  // 请求
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    btBusy.value = false;                                                   // 解除忙碌
                }
            }

            function exportResult() {                                                   // 导出结果
                if (!result.value) {
                    return;
                }                                            // 无结果
                UI.download("agri-price-forecast.json", JSON.stringify(result.value, null, 2), "application/json");  // 下载
                UI.toast(t("exportDone"), "ok");                                          // 提示
            }

            function loadHistoryItem(item) {                                            // 载入历史参数并重新预测
                cropId.value = item.crop_id;
                marketId.value = item.market_id;             // 参数
                volume.value = item.volume || 500;                                        // 数量
                page.value = "forecast";                                                  // 切页
                runForecast();                                                            // 重新预测
            }

            // ---------------- 手写 SVG 图表
            function bandChart() {                                                      // 历史 + 预测 + 区间带
                const r = result.value;                                                   // 结果
                if (!r) {
                    return "";
                }                                                    // 无结果
                const hist = r.history.map(function (h) {
                    return {d: h.date, v: h.price};
                });   // 历史点
                const fc = r.forecast.map(function (f) {
                    return {d: f.date, v: f.price, lo: f.lower, hi: f.upper};
                });  // 预测点
                const all = hist.concat(fc.map(function (f) {
                    return {d: f.d, v: f.v};
                }));      // 全部点
                const ys = hist.map(function (h) {
                    return h.v;
                })                                   // 历史值
                    .concat(fc.map(function (f) {
                        return f.lo;
                    }), fc.map(function (f) {
                        return f.hi;
                    }));  // 区间上下界
                let min = Math.min.apply(null, ys), max = Math.max.apply(null, ys);                  // 极值
                if (!isFinite(min) || !isFinite(max)) {
                    min = 0;
                    max = 1;
                }                          // 防 NaN
                const pad = (max - min) * 0.12 || 1;                                                // 上下留白
                min -= pad;
                max += pad;                                                             // 扩展范围
                const W = 780, H = 310, padL = 56, padR = 16, padT = 14, padB = 30;                   // 画布与边距
                const innerW = W - padL - padR, innerH = H - padT - padB;                            // 绘图区
                const n = all.length;                                                               // 点数
                const xAt = function (i) {
                    return padL + (innerW * i) / (n - 1);
                };                   // x 映射
                const yAt = function (v) {
                    return padT + innerH - ((v - min) / (max - min)) * innerH;
                };  // y 映射
                const histPts = hist.map(function (h, i) {
                    return xAt(i).toFixed(2) + "," + yAt(h.v).toFixed(2);
                }).join(" ");  // 历史折线
                const fcPts = fc.map(function (f, i) {
                    return xAt(hist.length - 1 + i).toFixed(2) + "," + yAt(f.v).toFixed(2);
                }).join(" ");  // 预测折线
                const upper = fc.map(function (f, i) {
                    return xAt(hist.length - 1 + i).toFixed(2) + "," + yAt(f.hi).toFixed(2);
                });  // 上界点
                const lower = fc.map(function (f, i) {
                    return xAt(hist.length - 1 + i).toFixed(2) + "," + yAt(f.lo).toFixed(2);
                }).reverse();  // 下界点（反序）
                const band = upper.concat(lower).join(" ");                                          // 区间多边形
                let grid = "";                                                                       // 网格
                for (let g = 0; g <= 4; g++) {                                                        // 5 条水平线
                    const y = padT + (innerH * g) / 4;                                                  // 位置
                    const val = max - ((max - min) * g) / 4;                                            // 对应值
                    grid += '<line class="grid-line" x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '"/>';  // 线
                    grid += '<text x="' + (padL - 7) + '" y="' + (y + 3).toFixed(1) + '" text-anchor="end">' + UI.fmt(val, 1) + "</text>";  // 刻度
                }
                let labels = "";                                                                     // x 轴标签
                all.forEach(function (p, i) {                                                         // 每隔 10 个点显示
                    if (i % 10 !== 0 && i !== n - 1) {
                        return;
                    }                                        // 稀疏显示
                    labels += '<text x="' + xAt(i).toFixed(1) + '" y="' + (H - 9) + '" text-anchor="middle">' + UI.escape(p.d.slice(5)) + "</text>";  // 日期
                });
                const dots = fc.map(function (f, i) {                                                 // 预测点带 tooltip
                    const x = xAt(hist.length - 1 + i), y = yAt(f.v);                                   // 坐标
                    return '<circle class="point" cx="' + x.toFixed(2) + '" cy="' + y.toFixed(2) + '" r="3"><title>' + UI.escape(f.d) + ": " + UI.fmt(f.v, 2) + " [" + UI.fmt(f.lo, 2) + ", " + UI.fmt(f.hi, 2) + ']</title></circle>';  // 点
                }).join("");                                                                          // 拼接
                const divider = xAt(hist.length - 1).toFixed(1);                                      // 历史/预测分界
                return '<svg class="chart" viewBox="0 0 ' + W + " " + H + '" role="img">' + grid
                    + '<line class="axis" x1="' + padL + '" y1="' + (padT + innerH) + '" x2="' + (W - padR) + '" y2="' + (padT + innerH) + '"/>'  // x 轴
                    + '<line class="axis" x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (padT + innerH) + '"/>'                 // y 轴
                    + '<polygon points="' + band + '" fill="var(--accent-2)" opacity="0.18"/>'            // 区间带
                    + '<line x1="' + divider + '" y1="' + padT + '" x2="' + divider + '" y2="' + (padT + innerH) + '" stroke="var(--line)" stroke-dasharray="4 4"/>'  // 分界线
                    + '<polyline class="series" points="' + histPts + '"/>'                               // 历史折线
                    + '<polyline points="' + fcPts + '" fill="none" stroke="var(--accent-2)" stroke-width="2.4" stroke-dasharray="6 4"/>'  // 预测折线
                    + dots + labels + "</svg>";                                                          // 返回
            }

            function compareChart() {                                                   // 回测对比图
                if (!bt.value) {
                    return "";
                }                                             // 无数据
                const a = bt.value.series.map(function (s) {
                    return s.actual;
                });          // 真值
                const p = bt.value.series.map(function (s) {
                    return s.predicted;
                });       // 预测
                const all = a.concat(p);                                                   // 全部
                let min = Math.min.apply(null, all), max = Math.max.apply(null, all);       // 极值
                if (min === max) {
                    min -= 1;
                    max += 1;
                }                                   // 常数序列
                const pad = (max - min) * 0.15;                                            // 留白
                min -= pad;
                max += pad;                                                    // 扩展
                const W = 640, H = 240, padL = 56, padR = 14, padT = 12, padB = 26;         // 画布
                const innerW = W - padL - padR, innerH = H - padT - padB;                   // 绘图区
                const n = a.length;                                                        // 点数
                const xAt = function (i) {
                    return padL + (innerW * i) / Math.max(1, n - 1);
                };  // x
                const yAt = function (v) {
                    return padT + innerH - ((v - min) / (max - min)) * innerH;
                };  // y
                const line = function (arr) {
                    return arr.map(function (v, i) {
                        return xAt(i).toFixed(2) + "," + yAt(v).toFixed(2);
                    }).join(" ");
                };  // 折线
                let grid = "";                                                             // 网格
                for (let g = 0; g <= 4; g++) {                                             // 5 条线
                    const y = padT + (innerH * g) / 4;                                       // 位置
                    const val = max - ((max - min) * g) / 4;                                  // 值
                    grid += '<line class="grid-line" x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '"/>';  // 线
                    grid += '<text x="' + (padL - 7) + '" y="' + (y + 3).toFixed(1) + '" text-anchor="end">' + UI.fmt(val, 1) + "</text>";  // 刻度
                }
                const labels = bt.value.series.map(function (s, i) {                        // x 轴
                    if (i % 2 !== 0 && i !== n - 1) {
                        return "";
                    }                           // 稀疏
                    return '<text x="' + xAt(i).toFixed(1) + '" y="' + (H - 9) + '" text-anchor="middle">' + UI.escape(s.date.slice(5)) + "</text>";  // 日期
                }).join("");                                                               // 拼接
                return '<svg class="chart" viewBox="0 0 ' + W + " " + H + '" role="img">' + grid
                    + '<line class="axis" x1="' + padL + '" y1="' + (padT + innerH) + '" x2="' + (W - padR) + '" y2="' + (padT + innerH) + '"/>'  // x 轴
                    + '<polyline class="series" points="' + line(a) + '"/>'                    // 真值
                    + '<polyline points="' + line(p) + '" fill="none" stroke="var(--accent-2)" stroke-width="2" stroke-dasharray="5 3"/>'  // 预测
                    + labels + "</svg>";                                                       // 返回
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                       // 请求
                    history.value = data.items || [];                                       // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteRecord(item) {                                         // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                // 请求
                    history.value = history.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                           // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                           // 改密
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                    // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function submitFeedback() {                                           // 反馈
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
                    users.value = data.users;
                    userStats.value = data.stats;                 // 保存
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

            async function loadAudit() {                                                // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function exportAudit() {                                              // 导出审计
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                         // 二进制
                    const url = URL.createObjectURL(blob);                                  // 地址
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();  // 下载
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

            function actionBars() {                                                     // 动作分布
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
                document.documentElement.setAttribute("lang", lang.value);                 // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                    // 元信息
                    meta.value = m;                                                         // 保存
                    document.title = localText(m.name_en, m.name_zh);                       // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#ca8a04");  // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#16a34a");  // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 元信息失败不阻塞 */
                }
                await loadCrops();                                                        // 公开数据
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
                crops, markets, combos, cropId, marketId, volume, result, busy, bt, btBusy, // 预测
                history, users, userStats, audit, stats, pwdForm, feedback,               // 历史 / 管理
                isAdmin, pageTitle, navGroups, currentCombo, bestRow,                     // 计算属性
                toggleLang, toggleTheme, go, initials, localText,                         // 工具
                submitAuth, logout, loadCrops, runForecast, runBacktest, exportResult,    // 认证 / 预测
                loadHistoryItem, bandChart, compareChart,                                 // 图表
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
      <div class="brand-mark">AP</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 19</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('fcSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('chartSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('btSub') }}</span></div></div>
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
      <div class="brand-mark">AP</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 19 · Agri Price</div>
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
      <!-- ================= 价格预测 ================= -->
      <section v-if="page === 'forecast'" class="fade-in">
        <div class="page-head"><h2>{{ t('fcTitle') }}</h2><p>{{ t('fcSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:180px">
              <label class="label">{{ t('crop') }}</label>
              <select class="select" v-model="cropId" @change="runForecast">
                <option v-for="c in crops" :key="c.id" :value="c.id">{{ lang === 'zh' ? c.zh : c.en }}</option>
              </select>
            </div>
            <div class="field" style="margin:0;min-width:200px">
              <label class="label">{{ t('market') }}</label>
              <select class="select" v-model="marketId" @change="runForecast">
                <option v-for="m in markets" :key="m.id" :value="m.id">{{ lang === 'zh' ? m.zh : m.en }}</option>
              </select>
            </div>
            <div class="field" style="margin:0;max-width:160px">
              <label class="label">{{ t('volume') }}</label>
              <input class="input mono" type="number" min="1" max="1000000" step="50" v-model.number="volume" />
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="runForecast" :disabled="busy">{{ busy ? t('running') : t('run') }}</button>
            <button class="btn ghost" @click="exportResult" :disabled="!result">{{ t('export') }}</button>
          </div>
        </div>

        <div class="card" v-if="!result">
          <div class="empty"><div class="big">◈</div><div class="bold">{{ t('noResult') }}</div><div class="small">{{ t('noResultHint') }}</div></div>
        </div>
        <div v-else>
          <div class="grid cols-4 mb-16">
            <div class="stat"><div class="k">{{ t('latest') }}</div><div class="v">{{ result.history[result.history.length - 1].price }}<span class="small faint"> {{ t('perKg') }}</span></div><div class="d">{{ result.history[result.history.length - 1].date }}</div></div>
            <div class="stat"><div class="k">{{ t('day7') }}</div><div class="v">{{ result.forecast[6].price }}<span class="small faint"> {{ t('perKg') }}</span></div><div class="d">{{ result.forecast[6].date }}</div></div>
            <div class="stat"><div class="k">{{ t('change7') }}</div><div class="v" :class="(result.forecast[6].price - result.history[result.history.length - 1].price) >= 0 ? 'ok-text' : 'danger-text'">{{ ((result.forecast[6].price / result.history[result.history.length - 1].price - 1) * 100).toFixed(1) }}%</div><div class="d">R² {{ result.metrics.r2 }}</div></div>
            <div class="stat"><div class="k">{{ t('volatility') }}</div><div class="v">{{ UI.pct(result.metrics.volatility_daily) }}</div><div class="d">{{ t('annualVol') }} {{ UI.pct(result.metrics.volatility_annual) }}</div></div>
          </div>

          <div class="card mb-16">
            <div class="card-head">
              <div class="card-title">{{ t('chartTitle') }}</div>
              <div class="spacer"></div>
              <span class="chip accent">{{ lang === 'zh' ? result.crop.zh : result.crop.en }}</span>
              <span class="chip">{{ lang === 'zh' ? result.market.zh : result.market.en }}</span>
            </div>
            <div class="card-sub mb-8">{{ t('chartSub') }}</div>
            <div v-html="bandChart()"></div>
            <div class="legend">
              <span><i style="background:var(--accent)"></i>{{ t('history') }}</span>
              <span><i style="background:var(--accent-2)"></i>{{ t('forecast') }}</span>
              <span><i style="background:var(--accent-2);opacity:.3"></i>{{ t('interval') }}</span>
              <span><i style="background:var(--line)"></i>{{ t('today') }}</span>
            </div>
          </div>

          <div class="grid side mb-16">
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('tableTitle') }}</div><div class="spacer"></div><span class="chip">{{ result.forecast.length }} {{ t('days') }}</span></div>
              <div class="table-wrap">
                <table class="table">
                  <thead><tr><th>{{ t('date') }}</th><th>{{ t('price') }}</th><th>{{ t('lower') }}</th><th>{{ t('upper') }}</th><th>{{ t('dayChange') }}</th><th>{{ t('weather') }}</th></tr></thead>
                  <tbody>
                    <tr v-for="f in result.forecast" :key="f.date" :class="{ best: f.date === bestRow.date }">
                      <td class="mono small">{{ f.date }}</td>
                      <td class="num bold">{{ f.price }}</td>
                      <td class="num faint">{{ f.lower }}</td>
                      <td class="num faint">{{ f.upper }}</td>
                      <td class="num" :class="f.change_pct >= 0 ? 'ok-text' : 'danger-text'">{{ (f.change_pct * 100).toFixed(1) }}%</td>
                      <td class="small faint">{{ f.temp }}℃ · {{ f.rain }}mm · {{ f.humidity }}%</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="small faint mt-8">{{ lang === 'zh' ? result.summary_zh : result.summary_en }}</div>
            </div>
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('adviceTitle') }}</div><div class="spacer"></div><span class="chip ok">{{ bestRow.date }}</span></div>
              <div class="advice-hero">
                <div>
                  <div class="tiny faint">{{ t('bestSell') }}</div>
                  <div class="advice-date">{{ bestRow.date }}</div>
                  <div class="advice-price">{{ bestRow.price }} <span class="small faint">{{ t('perKg') }}</span></div>
                </div>
                <div class="right">
                  <div class="tiny faint">{{ t('interval') }}</div>
                  <div class="mono">{{ bestRow.lower }} – {{ bestRow.upper }}</div>
                  <div class="chip" :class="bestRow.gain_pct >= 0 ? 'ok' : 'danger'">{{ (bestRow.gain_pct * 100).toFixed(1) }}%</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('bestHarvest') }}</div>
              <div class="small muted">{{ lang === 'zh' ? result.recommendation.best_harvest.advice_zh : result.recommendation.best_harvest.advice_en }}</div>
              <div class="divider"></div>
              <div class="grid cols-3">
                <div class="mini-stat"><div class="k">{{ t('revenueToday') }}</div><div class="v">{{ UI.fmt(result.recommendation.revenue_today, 0) }}</div></div>
                <div class="mini-stat"><div class="k">{{ t('revenueBest') }}</div><div class="v">{{ UI.fmt(result.recommendation.revenue_best, 0) }}</div></div>
                <div class="mini-stat"><div class="k">{{ t('extra') }}</div><div class="v ok-text">{{ UI.fmt(result.recommendation.delta, 0) }}</div></div>
              </div>
              <div class="small muted mt-12">{{ lang === 'zh' ? result.recommendation.advice_zh : result.recommendation.advice_en }}</div>
              <div class="divider"></div>
              <div class="small faint">{{ lang === 'zh' ? result.disclaimer_zh : result.disclaimer_en }}</div>
            </div>
          </div>

          <div class="grid cols-2 mb-16">
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('btTitle') }}</div><div class="spacer"></div><button class="btn sm" @click="runBacktest" :disabled="btBusy">{{ btBusy ? t('btRunning') : t('runBacktest') }}</button></div>
              <div class="card-sub mb-8">{{ t('btSub') }}</div>
              <div v-if="bt">
                <div class="grid cols-4 mb-12">
                  <div class="mini-stat"><div class="k">{{ t('metricR2') }}</div><div class="v">{{ bt.metrics.r2 }}</div></div>
                  <div class="mini-stat"><div class="k">{{ t('metricMae') }}</div><div class="v">{{ bt.metrics.mae }}</div></div>
                  <div class="mini-stat"><div class="k">{{ t('metricMape') }}</div><div class="v">{{ bt.metrics.mape }}%</div></div>
                  <div class="mini-stat"><div class="k">{{ t('metricRmse') }}</div><div class="v">{{ bt.metrics.rmse }}</div></div>
                </div>
                <div v-html="compareChart()"></div>
                <div class="legend">
                  <span><i style="background:var(--accent)"></i>{{ t('actual') }}</span>
                  <span><i style="background:var(--accent-2)"></i>{{ t('predicted') }}</span>
                  <span class="faint">{{ bt.metrics.train_size }} / {{ bt.metrics.test_size }} {{ t('days') }}</span>
                </div>
                <div class="small faint mt-8">{{ lang === 'zh' ? bt.note_zh : bt.note_en }}</div>
              </div>
              <div class="empty small" v-else>{{ t('btNote') }}</div>
            </div>
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('summary') }}</div><div class="spacer"></div><span class="chip">R² {{ result.metrics.r2 }}</span></div>
              <div class="kv small">
                <dt>{{ t('metricR2') }}</dt><dd>{{ result.metrics.r2 }}</dd>
                <dt>{{ t('residual') }}</dt><dd>{{ result.metrics.residual_std }}</dd>
                <dt>{{ t('metricMae') }}</dt><dd>{{ result.metrics.mae }}</dd>
                <dt>{{ t('volatility') }}</dt><dd>{{ UI.pct(result.metrics.volatility_daily) }}</dd>
                <dt>{{ t('annualVol') }}</dt><dd>{{ UI.pct(result.metrics.volatility_annual) }}</dd>
                <dt>{{ t('btTitle') }} R²</dt><dd>{{ result.metrics.backtest.r2 }}</dd>
                <dt>{{ t('btTitle') }} MAE</dt><dd>{{ result.metrics.backtest.mae }}</dd>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('weather') }}</div>
              <div class="table-wrap">
                <table class="table">
                  <thead><tr><th>{{ t('date') }}</th><th>{{ t('temp') }}</th><th>{{ t('rain') }}</th><th>{{ t('humidity') }}</th></tr></thead>
                  <tbody>
                    <tr v-for="f in result.forecast" :key="'w' + f.date">
                      <td class="mono small">{{ f.date }}</td>
                      <td class="num">{{ f.temp }}℃</td>
                      <td class="num">{{ f.rain }}mm</td>
                      <td class="num">{{ f.humidity }}%</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card" v-if="!history.length">
          <div class="empty"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div><button class="btn mt-12" @click="go('forecast')">{{ t('navForecast') }}</button></div>
        </div>
        <div class="grid cols-3" v-else>
          <div class="card" v-for="h in history" :key="h.id">
            <div class="between">
              <div class="bold">{{ lang === 'zh' ? h.crop_zh : h.crop_en }}</div>
              <span class="chip accent">R² {{ h.r2 }}</span>
            </div>
            <div class="tiny faint">{{ lang === 'zh' ? h.market_zh : h.market_en }} · {{ UI.fmtDate(h.created_at) }}</div>
            <div class="small muted mt-8">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
            <div class="row wrap mt-12">
              <span class="chip">{{ t('latest') }} {{ h.latest }}</span>
              <span class="chip">{{ t('day7') }} {{ h.day7 }}</span>
              <span class="chip ok">{{ h.best_date }}</span>
            </div>
            <div class="between mt-12">
              <span class="tiny faint">{{ h.volume }} {{ t('langUnit') }} · MAE {{ h.backtest_mae }}</span>
              <div class="row">
                <button class="btn sm ghost" @click="loadHistoryItem(h)">{{ t('view') }}</button>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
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
