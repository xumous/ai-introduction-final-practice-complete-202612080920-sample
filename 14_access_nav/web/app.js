// app.js —— “无障碍出行导航助手”前端单页应用（Vue 3 全局构建，零打包、离线运行）。
//
// 页面结构：
// 1. 登录 / 注册页（默认英文，可一键切中文）；
// 2. 路线规划：SVG 12×12 地图 + 身份切换 + A* 结果 + 逐步语音指令 + 约束验收；
// 3. 无障碍设施：卡片列表与详情弹窗；
// 4. 历史记录：路线与障碍上报两类时间线；
// 5. 设置：账号、偏好、清空障碍、方法说明；
// 6. 管理端：用户 / 审计 / 统计（仅管理员可见）。
//
// 为什么用 in-DOM 模板字符串：项目要求“双击 EXE 即可运行”，不能依赖 Node 构建链，
// 所以模板直接写成字符串，由 vue.global.prod.js 自带的运行时编译器解析。

(function () {                                                                   // IIFE 隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式，尽早暴露拼写错误

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用的组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象：所有界面文案都在这里
        en: {                                                                        // 英文（默认语言）
            cancel: "Cancel",
            navPlan: "Route planner",
            navFacilities: "Facilities",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            planTitle: "Plan a step-free route",
            planSub: "Pick a traveller profile. The planner then searches the cheapest route that still satisfies that profile's hard constraints.",
            persona: "Traveller profile",
            plan: "Plan route",
            planning: "Planning…",
            mapTitle: "Campus map · 12 × 12",
            legend: "Legend",
            start: "Entrance",
            goal: "Destination",
            reported: "Reported obstacles",
            clearObstacles: "Clear obstacles",
            randomObstacle: "Simulate sensor obstacle",
            reportTitle: "Report an obstacle",
            selectedCell: "Selected cell",
            noCell: "tap a walkable cell first",
            description: "What did you find?",
            descPlaceholder: "e.g. broken tile with a 10 cm hole, or a scooter parked across the guide path",
            severity: "Severity",
            submit: "Submit report",
            severity1: "1 · cosmetic",
            severity2: "2 · annoying",
            severity3: "3 · blocks some users",
            severity4: "4 · blocks wheelchairs",
            severity5: "5 · dangerous",
            stepsTitle: "Turn-by-turn guidance",
            readAloud: "Read aloud",
            stopReading: "Stop",
            readStep: "Read",
            distance: "Distance",
            expanded: "Nodes expanded",
            cost: "Path cost",
            baseline: "Able-bodied baseline",
            constraints: "Constraint check",
            passed: "passed",
            failed: "failed",
            noRoute: "No route under the current obstacles",
            emptySteps: "Plan a route to see step-by-step guidance.",
            surface: "Surface",
            landmark: "Landmark",
            summary: "Planner summary",
            explored: "Nodes explored",
            cellSize: "One cell = {n} m",
            obstacleClassified: "Obstacle classified",
            confidence: "Confidence",
            team: "Assigned team",
            action: "Recommended action",
            signals: "Signal words",
            reportSaved: "Report saved and route re-planned",
            facTitle: "Accessible facilities",
            facSub: "Restrooms, elevators, guide paths and rest areas verified for step-free access.",
            floor: "Floor",
            hours: "Open",
            fromEntrance: "From the entrance",
            details: "Details",
            close: "Close",
            facEmpty: "No facilities registered.",
            facility: "Facility",
            historyTitle: "History",
            historySub: "Routes you planned and obstacles you reported are stored for this account.",
            routeHistory: "Planned routes",
            obstacleHistory: "Obstacle reports",
            noHistory: "Nothing here yet.",
            delete: "Delete",
            deleted: "Deleted",
            saved: "Saved",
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
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            dangerZone: "Local data",
            resetObstacles: "Remove every reported obstacle",
            resetConfirm: "Remove all reported obstacles and return to the original map?",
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
            userRole: "Traveller",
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
            auditAction: "Action",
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
            authTitle: "A map that knows the difference between a step and a wall.",
            authSub: "Pick a persona and the planner weights every cell for that body: stairs disappear for wheelchairs, tactile paving attracts visually impaired users, rest areas matter for older adults.",
            authPoint1: "A* search with persona-specific costs",
            authPoint2: "Hard constraints verified after planning",
            authPoint3: "Obstacle reports auto-classified by naive Bayes",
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
            speechUnsupported: "This browser has no speech synthesis.",
            kpiFacilities: "Facilities",
            kpiObstacles: "Open obstacles",
            kpiDistance: "Step-free distance",
            kpiConstraints: "Constraints passed",
            mapHint: "Tap a walkable cell to place an obstacle there.",
            personaNote: "Costs and constraints change instantly with the persona.",
            obstacleOnRoute: "This obstacle blocks the current route — the planner already re-routed.",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navPlan: "路线规划",
            navFacilities: "无障碍设施",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            planTitle: "规划一条无台阶路线",
            planSub: "先选择出行身份，规划器会在满足该身份硬约束的前提下搜索代价最低的路线。",
            persona: "出行身份",
            plan: "开始规划",
            planning: "规划中…",
            mapTitle: "园区地图 · 12 × 12",
            legend: "图例",
            start: "入口",
            goal: "目的地",
            reported: "已上报障碍",
            clearObstacles: "清空障碍",
            randomObstacle: "模拟传感器障碍",
            reportTitle: "上报障碍",
            selectedCell: "已选格子",
            noCell: "请先点选一个可通行格子",
            description: "你发现了什么？",
            descPlaceholder: "例如：地砖翘起、直径 10 厘米的坑洞，或共享单车横在盲道上",
            severity: "严重程度",
            submit: "提交上报",
            severity1: "1 · 仅影响观感",
            severity2: "2 · 略有不便",
            severity3: "3 · 部分人无法通过",
            severity4: "4 · 轮椅无法通过",
            severity5: "5 · 存在危险",
            stepsTitle: "逐步导航指令",
            readAloud: "语音朗读",
            stopReading: "停止",
            readStep: "朗读",
            distance: "距离",
            expanded: "扩展节点",
            cost: "路径代价",
            baseline: "普通成年人基线",
            constraints: "约束验收",
            passed: "项通过",
            failed: "项未通过",
            noRoute: "当前障碍下没有可行路线",
            emptySteps: "先规划一次路线，这里会显示逐条指令。",
            surface: "路面",
            landmark: "地标",
            summary: "规划摘要",
            explored: "搜索访问节点",
            cellSize: "每格约 {n} 米",
            obstacleClassified: "障碍分类结果",
            confidence: "置信度",
            team: "责任部门",
            action: "处理建议",
            signals: "命中信号词",
            reportSaved: "上报已保存，并已重新规划路线",
            facTitle: "无障碍设施",
            facSub: "卫生间、电梯、盲道与休息区，均按无台阶可达标准核对。",
            floor: "楼层",
            hours: "开放时间",
            fromEntrance: "距入口",
            details: "详情",
            close: "关闭",
            facEmpty: "暂无设施数据。",
            facility: "设施",
            historyTitle: "历史记录",
            historySub: "你规划的路线与上报的障碍都会保存在当前账号下。",
            routeHistory: "已规划路线",
            obstacleHistory: "障碍上报",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            saved: "已保存",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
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
            dangerZone: "本地数据",
            resetObstacles: "清除全部已上报障碍",
            resetConfirm: "确定清除全部障碍，回到初始地图？",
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
            userRole: "出行用户",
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
            auditAction: "动作",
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
            authTitle: "一张分得清“台阶”和“墙”的地图。",
            authSub: "选择出行身份后，规划器会为这种身体重新给每个格子定价：台阶对轮椅消失，盲道对视障者有吸引力，休息区对老人很重要。",
            authPoint1: "A* 搜索 + 身份代价函数",
            authPoint2: "规划后逐条验收硬约束",
            authPoint3: "障碍上报由朴素贝叶斯自动归类",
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
            speechUnsupported: "当前浏览器不支持语音合成。",
            kpiFacilities: "设施数量",
            kpiObstacles: "待处理障碍",
            kpiDistance: "无台阶距离",
            kpiConstraints: "约束通过",
            mapHint: "点选一个可通行格子即可在最难处放障碍。",
            personaNote: "切换身份会立即改变代价函数与约束集。",
            obstacleOnRoute: "该障碍阻断了原路线，规划器已自动改道。",
        },
    };                                                                             // 字典结束

    // 地形颜色只用于表达“这是什么”，不做装饰；具体值写在 style.css 的 .t-xxx 里。
    const CELL = 60;                                                               // 每个格子的像素边长（SVG 坐标）
    const BOARD = 12 * CELL;                                                       // 棋盘总边长

    const app = createApp({                                                        // 创建 Vue 应用
        setup() {                                                                    // 组合式 API 入口
            // ------------------------------ 基础状态
            const meta = ref({
                name_en: "Accessible Navigation", name_zh: "无障碍出行导航助手",
                tagline_en: "", tagline_zh: "", methods: [], port: 17844, version: "1.0.0"
            });  // 元信息兜底
            const lang = ref(UI.getLang("en"));                                         // 语言偏好（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题偏好
            const user = ref(null);                                                     // 当前登录用户
            const page = ref("plan");                                                   // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求进行中

            // ------------------------------ 地图与规划状态
            const cells = ref([]);                                                      // 扁平格子列表
            const rows = ref(12);                                                       // 行数
            const cols = ref(12);                                                       // 列数
            const terrainLegend = ref([]);                                              // 图例
            const profileList = ref([]);                                                // 可选身份
            const profile = ref("wheelchair");                                          // 当前身份
            const facilities = ref([]);                                                 // 设施
            const obstacles = ref([]);                                                  // 当前障碍
            const startCell = ref([0, 0]);                                              // 起点
            const goalCell = ref([11, 10]);                                             // 终点
            const cellMeters = ref(6);                                                  // 每格米数
            const route = ref(null);                                                    // 规划结果
            const routing = ref(false);                                                 // 规划中
            const selectedCell = ref(null);                                             // 准备放障碍的格子
            const description = ref("");                                                // 障碍描述
            const severity = ref(3);                                                    // 严重度
            const classification = ref(null);                                           // 最近一次分类结果
            const speakOn = ref(true);                                                  // 是否自动朗读
            const summary = ref(null);                                                  // 概览指标

            // ------------------------------ 历史 / 管理状态
            const history = ref({routes: [], obstacles: [], guest: true});             // 历史记录
            const users = ref([]);                                                       // 用户列表
            const userStats = ref({});                                                   // 用户统计
            const audit = ref([]);                                                       // 审计
            const stats = ref(null);                                                     // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});             // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                        // 反馈表单

            // ------------------------------ 工具函数
            const t = function (key) {                                                   // 翻译：找不到就回退英文，再回退键名
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;           // 三级回退
            };
            const localText = function (en, zh) {                                        // 二选一文本
                return lang.value === "zh" ? zh : en;                                      // 按当前语言返回
            };
            const initials = function (name) {
                return UI.initials(name);
            };              // 头像首字母

            // ------------------------------ 计算属性
            const pageTitle = computed(function () {                                     // 顶栏标题
                const map = {
                    plan: "planTitle", facilities: "facTitle", history: "historyTitle",
                    settings: "settingsTitle", users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };  // 页面 -> 键
                return t(map[page.value] || "planTitle");                                  // 返回对应文案
            });
            const isAdmin = computed(function () {                                       // 是否管理员
                return !!user.value && user.value.role === "admin";                         // 角色判断
            });
            const navGroups = computed(function () {                                     // 侧边导航分组
                const groups = [{
                    label: t("navPlan"), items: [                            // 第一组：业务页面
                        {id: "plan", icon: "⌖", key: "navPlan"},                                // 路线规划
                        {id: "facilities", icon: "♿", key: "navFacilities"},                   // 设施
                        {id: "history", icon: "◷", key: "navHistory"},                          // 历史
                    ]
                }];                                                                       // 第一组结束
                if (isAdmin.value) {                                                       // 管理员追加管理组
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });                                                                     // 管理组结束
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置单独一组
                return groups;                                                              // 返回
            });
            const routeSet = computed(function () {                                       // 路径格子的快速查找集合
                const set = new Set();                                                      // 用 Set 做 O(1) 查询
                if (route.value && route.value.path) {                                      // 有路径
                    route.value.path.forEach(function (p) {
                        set.add(p[0] + "-" + p[1]);
                    });    // 拼成 "r-c"
                }
                return set;                                                                 // 返回集合
            });
            const exploredCells = computed(function () {                                  // 搜索访问过的节点（前 400 个）
                if (!route.value || !route.value.explored) {
                    return [];
                }                    // 无结果
                return route.value.explored.map(function (p) {
                    return {r: p[0], c: p[1]};
                });  // 转成对象便于模板使用
            });
            const routePoints = computed(function () {                                    // 路线折线的 SVG 坐标串
                if (!route.value || !route.value.path || !route.value.path.length) {
                    return "";
                }  // 无路径
                return route.value.path.map(function (p) {                                  // 每格中心点
                    return (p[1] * CELL + CELL / 2) + "," + (p[0] * CELL + CELL / 2);          // x,y
                }).join(" ");                                                                // 空格分隔
            });
            const stepsToRead = computed(function () {                                    // 拼成一段可朗读文本
                if (!route.value || !route.value.steps) {
                    return "";
                }                       // 无指令
                return route.value.steps.map(function (s) {                                  // 每条指令
                    return lang.value === "zh" ? s.voice_zh : s.voice_en;                      // 按语言取整句
                }).join(" ");                                                                // 拼成一段
            });
            const passedCount = computed(function () {                                    // 通过的约束数量
                if (!route.value) {
                    return 0;
                }                                              // 无结果
                return route.value.constraints.filter(function (c) {
                    return c.ok;
                }).length; // 过滤统计
            });
            const currentProfile = computed(function () {                                 // 当前身份元信息
                return profileList.value.find(function (p) {
                    return p.id === profile.value;
                }) || null;  // 查找
            });

            // ------------------------------ 通用方法
            function toggleLang() {                                                        // 切换中英文
                lang.value = lang.value === "en" ? "zh" : "en";                              // 取反
                UI.setLang(lang.value);                                                      // 记住选择
                document.documentElement.setAttribute("lang", lang.value);                    // 更新 html lang（影响朗读与断行）
            }

            function toggleTheme() {                                                       // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                      // 取反
                UI.setTheme(theme.value);                                                     // 应用并保存
            }

            function go(target) {                                                          // 页面跳转
                page.value = target;                                                         // 设置当前页
                if (target === "history") {
                    loadHistory();
                }                                  // 历史需要刷新
                if (target === "users") {
                    loadUsers();
                }                                      // 用户
                if (target === "audit") {
                    loadAudit();
                }                                      // 审计
                if (target === "stats") {
                    loadStats();
                }                                      // 统计
                if (target === "facilities") {
                    loadFacilities();
                }                            // 设施
                window.scrollTo({top: 0, behavior: "smooth"});                              // 回到顶部
            }

            function hexToSoft(hex) {                                                      // 把主题色转成淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                              // 匹配 6 位十六进制
                if (!m) {
                    return "rgba(22,163,74,0.14)";
                }                                   // 兜底色
                const n = parseInt(m[1], 16);                                                // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                   // 拆三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                            // 返回淡色
            }

            // ------------------------------ 语音合成
            function speak(text) {                                                          // 朗读一段文字
                if (!text) {
                    return;
                }                                                         // 空文本忽略
                if (!("speechSynthesis" in window)) {                                          // 浏览器不支持
                    UI.toast(t("speechUnsupported"), "warn");                                    // 提示
                    return;                                                                     // 结束
                }
                window.speechSynthesis.cancel();                                               // 先停掉上一段，避免排队
                const utter = new SpeechSynthesisUtterance(text);                              // 创建朗读对象
                utter.lang = lang.value === "zh" ? "zh-CN" : "en-US";                          // 语音语言
                utter.rate = 0.92;                                                             // 稍慢一点，方便听清
                window.speechSynthesis.speak(utter);                                           // 开始朗读
            }

            function stopSpeaking() {                                                        // 停止朗读
                if ("speechSynthesis" in window) {
                    window.speechSynthesis.cancel();
                }           // 取消全部队列
            }

            // ------------------------------ 认证
            async function submitAuth() {                                                    // 登录 / 注册
                authBusy.value = true;                                                         // 进入忙碌态
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 选择接口
                    const body = authMode.value === "login"                                      // 登录体
                        ? {username: authForm.username, password: authForm.password}              // 两字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                      // 请求
                    UI.setToken(data.token);                                                     // 保存令牌
                    await afterLogin(data.user);                                                 // 初始化数据
                    UI.toast(t("welcomeBack"), "ok");                                            // 成功提示
                } catch (e) {                                                                  // 失败
                    UI.toast(e.message, "error");                                                // 显示错误
                } finally {                                                                    // 收尾
                    authBusy.value = false;                                                      // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                            // 登录后的初始化
                user.value = userData;                                                          // 保存用户
                page.value = "plan";                                                            // 回到规划页
                await loadMap();                                                                // 拉地图
                await loadRoute(false);                                                         // 默认规划一次（不自动朗读）
                loadSummary();                                                                  // 概览指标
            }

            async function logout() {                                                        // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 网络错误忽略 */
                }   // 通知后端
                UI.setToken("");                                                                // 清令牌
                user.value = null;                                                              // 清用户
                stopSpeaking();                                                                 // 停止朗读
                page.value = "plan";                                                            // 回默认页
            }

            function handleUnauthorized() {                                                   // 401 回调
                user.value = null;                                                              // 回到登录页
                UI.toast(t("pleaseWait"), "warn");                                              // 温和提示
            }

            // ------------------------------ 地图与规划
            async function loadMap() {                                                        // 拉取地图
                try {
                    const data = await UI.get("/api/engine/map");                                 // 请求
                    rows.value = data.rows;
                    cols.value = data.cols;                               // 尺寸
                    cells.value = data.cells;                                                     // 格子
                    terrainLegend.value = data.terrain;                                           // 图例
                    profileList.value = data.profiles;                                            // 身份
                    facilities.value = data.facilities;                                           // 设施
                    obstacles.value = data.obstacles;                                             // 障碍
                    startCell.value = data.start;
                    goalCell.value = data.goal;                     // 起终点
                    cellMeters.value = data.cell_meters;                                          // 每格米数
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                   // 错误提示
            }

            async function loadRoute(autoSpeak) {                                             // 规划路线
                routing.value = true;                                                           // 忙碌
                try {
                    const data = await UI.post("/api/engine/route", {                             // 请求
                        profile: profile.value, start: startCell.value, goal: goalCell.value,       // 参数
                    });
                    route.value = data;                                                           // 保存结果
                    loadSummary();                                                                // 刷新统计
                    if (!data.ok_route) {
                        UI.toast(t("noRoute"), "warn");
                    }                        // 无路提示
                    if (autoSpeak !== false && speakOn.value && data.ok_route) {
                        speak(stepsToRead.value);
                    }  // 自动朗读
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                   // 错误
                finally {
                    routing.value = false;
                }                                              // 解除忙碌
            }

            function switchProfile(id) {                                                      // 切换身份
                profile.value = id;                                                             // 更新身份
                loadRoute(true);                                                                // 立即重规划并朗读
            }

            function selectCell(cell) {                                                       // 选中格子（用于上报障碍）
                if (!cell.walk || cell.type === "wall") {                                       // 墙不可上报
                    UI.toast(t("noCell"), "warn");                                                // 提示
                    return;                                                                       // 结束
                }
                selectedCell.value = {r: cell.r, c: cell.c};                                  // 记录选择
            }

            async function reportObstacle() {                                                 // 提交障碍上报
                if (!selectedCell.value) {
                    UI.toast(t("noCell"), "warn");
                    return;
                }              // 必须选格子
                if (!description.value.trim()) {
                    UI.toast(t("descPlaceholder"), "warn");
                    return;
                }  // 必须写描述
                try {
                    const data = await UI.post("/api/engine/obstacle", {                          // 请求
                        cell: [selectedCell.value.r, selectedCell.value.c],                          // 坐标
                        description: description.value,                                              // 描述
                        severity: severity.value,                                                    // 严重度
                        profile: profile.value, start: startCell.value, goal: goalCell.value,        // 上下文
                    });
                    classification.value = data.classification;                                    // 分类结果
                    route.value = data.route;                                                      // 新路线
                    description.value = "";                                                        // 清空输入
                    await loadMap();                                                               // 刷新障碍图层
                    loadSummary();                                                                 // 刷新统计
                    UI.toast(t("reportSaved"), "ok");                                              // 成功提示
                    if (!data.route.ok_route) {
                        UI.toast(t("noRoute"), "warn");
                    }                   // 无路提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                    // 错误
            }

            async function randomObstacle() {                                                  // 模拟传感器障碍
                try {
                    const data = await UI.post("/api/engine/obstacle/random", {                    // 请求
                        profile: profile.value, start: startCell.value, goal: goalCell.value,        // 上下文
                    });
                    classification.value = data.classification;                                     // 分类结果
                    route.value = data.route;                                                       // 新路线
                    await loadMap();                                                                // 刷新图层
                    loadSummary();                                                                  // 刷新统计
                    UI.toast(t("reportSaved"), "ok");                                               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                     // 错误
            }

            async function clearObstacles() {                                                   // 清空障碍
                const ok = await UI.confirm(t("resetObstacles"), t("resetConfirm"));               // 确认
                if (!ok) {
                    return;
                }                                                               // 取消
                try {
                    const data = await UI.post("/api/engine/obstacle/clear", {});                    // 请求
                    route.value = data.route;                                                        // 恢复默认路线
                    classification.value = null;                                                     // 清分类卡片
                    await loadMap();                                                                 // 刷新地图
                    loadSummary();                                                                   // 刷新统计
                    UI.toast(t("deleted"), "ok");                                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                      // 错误
            }

            async function loadSummary() {                                                       // 概览指标
                try {
                    summary.value = await UI.get("/api/engine/summary");
                }                        // 请求
                catch (e) { /* 概览失败不影响主流程 */
                }                                             // 静默
            }

            // ------------------------------ 设施
            async function loadFacilities() {                                                     // 拉设施列表
                try {
                    const data = await UI.get("/api/engine/facilities");                              // 请求
                    facilities.value = data.facilities;                                                // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                        // 错误
            }

            function openFacility(fac) {                                                          // 设施详情弹窗
                UI.modal({                                                                           // 通用弹窗
                    title: localText(fac.name_en, fac.name_zh),                                         // 标题
                    html: '<div class="fac-detail">' +
                        '<div class="row"><span class="chip accent">' + UI.escape(localText(fac.type, fac.type)) + '</span>' +
                        '<span class="chip">' + t("floor") + " " + fac.floor + '</span>' +
                        '<span class="chip">' + t("hours") + ": " + UI.escape(fac.hours) + '</span></div>' +
                        '<p style="margin:12px 0">' + UI.escape(localText(fac.detail_en, fac.detail_zh)) + '</p>' +
                        '<div class="small faint mono">cell (' + fac.cell[0] + ', ' + fac.cell[1] + ')</div></div>',  // 详情 HTML
                    actions: [{id: "close", label: t("close"), kind: "ghost"}],                        // 关闭按钮
                });
            }

            // ------------------------------ 历史
            async function loadHistory() {                                                         // 拉历史
                try {
                    const data = await UI.get("/api/engine/history");                                  // 请求
                    history.value = data;                                                              // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                        // 错误
            }

            async function deleteRecord(item) {                                                    // 删除一条记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");        // 确认
                if (!ok) {
                    return;
                }                                                                 // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                           // 删除
                    history.value.routes = history.value.routes.filter(function (r) {
                        return r.id !== item.id;
                    });        // 本地移除路线
                    history.value.obstacles = history.value.obstacles.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除障碍
                    UI.toast(t("deleted"), "ok");                                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                          // 错误
            }

            // ------------------------------ 设置
            async function updatePassword() {                                                        // 修改密码
                if (!pwdForm.old_password || pwdForm.new_password.length < 6) {                         // 前端校验
                    UI.toast(t("newPassword"), "warn");                                                  // 提示
                    return;                                                                              // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                            // 请求
                    UI.setToken(data.token);                                                              // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                                  // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                                  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                            // 错误
            }

            async function submitFeedback() {                                                          // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                                  // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                              // 错误
            }

            // ------------------------------ 管理端
            async function loadUsers() {                                                                // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                          // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                                 // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                             // 错误
            }

            async function createUser() {                                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};            // 暂存
                const id = await UI.modal({                                                                // 弹窗表单
                    title: t("createUser"),                                                                   // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                                                // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                                      // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {           // 确认
                                payload.username = box.querySelector("#cu-name").value;                             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;                             // 口令
                                payload.display_name = box.querySelector("#cu-display").value;                       // 显示名
                                payload.role = box.querySelector("#cu-role").value;                                 // 角色
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                                // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                                // 请求
                    UI.toast(t("userCreated"), "ok");                                                          // 提示
                    await loadUsers();                                                                         // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                 // 错误
            }

            async function toggleActive(u) {                                                                // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});                           // 请求
                    await loadUsers();                                                                           // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                   // 错误
            }

            async function resetUserPassword(u) {                                                            // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                            // 输入
                if (!value) {
                    return;
                }                                                                        // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});                    // 请求
                    UI.toast(t("saved"), "ok");                                                                   // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                    // 错误
            }

            async function deleteUser(u) {                                                                    // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                                // 确认
                if (!ok) {
                    return;
                }                                                                             // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                                      // 请求
                    await loadUsers();                                                                             // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                     // 错误
            }

            async function loadAudit() {                                                                       // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                                 // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误
            }

            async function exportAudit() {                                                                     // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                                                 // 二进制
                    const url = URL.createObjectURL(blob);                                                          // 临时地址
                    const a = document.createElement("a");                                                          // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                                              // 触发下载
                    URL.revokeObjectURL(url);                                                                       // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                      // 错误
            }

            async function loadStats() {                                                                        // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                                            // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                        // 错误
            }

            function actionBars() {                                                                              // 动作分布图
                if (!stats.value) {
                    return "";
                }                                                                   // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                                             // 画柱状图
            }

            // ------------------------------ 初始化
            onMounted(async function () {                                                                        // 页面挂载后
                UI.onUnauthorized = handleUnauthorized;                                                            // 注册 401 回调
                UI.setTheme(theme.value);                                                                          // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                                          // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                                             // 元信息
                    meta.value = m;                                                                                  // 保存
                    document.title = localText(m.name_en, m.name_zh);                                                 // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#16a34a");                     // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#2563eb");                  // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));                   // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                                                // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                        // 校验会话
                        await afterLogin(me.user);                                                                      // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                                                  // 失效则清除
                }
            });

            // ------------------------------ 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                rows, cols, cells, terrainLegend, profileList, profile, facilities, obstacles,  // 地图
                startCell, goalCell, cellMeters, route, routing, selectedCell, description,        // 规划
                severity, classification, speakOn, summary, currentProfile,                       // 状态
                history, users, userStats, audit, stats, pwdForm, feedback,                        // 历史 / 管理
                navGroups, pageTitle, isAdmin, routeSet, exploredCells, routePoints,               // 计算属性
                stepsToRead, passedCount, CELL, BOARD,                                             // 常量
                toggleLang, toggleTheme, go, initials, localText,                                  // 工具
                submitAuth, logout, speak, stopSpeaking,                                           // 认证 / 语音
                loadMap, loadRoute, switchProfile, selectCell, reportObstacle,                     // 地图方法
                randomObstacle, clearObstacles, loadSummary, loadFacilities, openFacility,          // 设施
                loadHistory, deleteRecord, updatePassword, submitFeedback,                          // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,                  // 管理
                loadAudit, exportAudit, loadStats, actionBars,                                       // 管理
            };                                                                                     // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">AN</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 14</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('planSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('constraints') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('obstacleClassified') }}</span></div></div>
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
      <div class="brand-mark">AN</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 14 · Step-free</div>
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
      <!-- ================= 路线规划 ================= -->
      <section v-if="page === 'plan'" class="fade-in">
        <div class="page-head"><h2>{{ t('planTitle') }}</h2><p>{{ t('planSub') }}</p></div>

        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('kpiFacilities') }}</div><div class="v">{{ summary ? summary.facility_count : '-' }}</div><div class="d">{{ t('cellSize').replace('{n}', cellMeters) }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiObstacles') }}</div><div class="v">{{ summary ? summary.obstacles : '-' }}</div><div class="d">{{ t('reported') }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiDistance') }}</div><div class="v">{{ route ? route.distance_m : '-' }}<span class="small faint"> m</span></div><div class="d">{{ t('persona') }}: {{ currentProfile ? localText(currentProfile.en, currentProfile.zh) : '-' }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiConstraints') }}</div><div class="v">{{ passedCount }}/{{ route ? route.constraints.length : 0 }}</div><div class="d">{{ t('constraints') }}</div></div>
        </div>

        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:220px">
              <label class="label">{{ t('persona') }}</label>
              <div class="seg">
                <button v-for="p in profileList" :key="p.id" :class="{ on: profile === p.id }" @click="switchProfile(p.id)">
                  {{ p.icon }} {{ localText(p.en, p.zh) }}
                </button>
              </div>
            </div>
            <div class="field" style="margin:0">
              <label class="label">{{ t('readAloud') }}</label>
              <div class="row">
                <div class="switch" :class="{ on: speakOn }" @click="speakOn = !speakOn" role="switch" :aria-checked="speakOn" tabindex="0" @keydown.enter="speakOn = !speakOn"></div>
                <span class="small muted">{{ speakOn ? 'on' : 'off' }}</span>
              </div>
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="loadRoute(true)" :disabled="routing">{{ routing ? t('planning') : t('plan') }}</button>
            <button class="btn ghost" @click="randomObstacle">{{ t('randomObstacle') }}</button>
            <button class="btn ghost" @click="clearObstacles">{{ t('clearObstacles') }}</button>
          </div>
          <div class="small faint mt-8">{{ currentProfile ? localText(currentProfile.desc_en, currentProfile.desc_zh) : t('personaNote') }}</div>
        </div>

        <div class="grid side">
          <!-- 左：地图 -->
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('mapTitle') }}</div>
              <div class="spacer"></div>
              <span class="chip">{{ t('start') }} ({{ startCell[0] }},{{ startCell[1] }})</span>
              <span class="chip accent">{{ t('goal') }} ({{ goalCell[0] }},{{ goalCell[1] }})</span>
            </div>
            <svg class="map" :viewBox="'0 0 ' + BOARD + ' ' + BOARD" role="img" aria-label="campus map">
              <g v-for="cell in cells" :key="cell.r + '-' + cell.c">
                <rect class="cell" :class="['t-' + cell.type, { sel: selectedCell && selectedCell.r === cell.r && selectedCell.c === cell.c, onroute: routeSet.has(cell.r + '-' + cell.c) }]"
                      :x="cell.c * CELL" :y="cell.r * CELL" :width="CELL" :height="CELL"
                      :tabindex="cell.walk ? 0 : -1" role="button"
                      @click="selectCell(cell)" @keydown.enter="selectCell(cell)">
                  <title>{{ localText(cell.label_en, cell.label_zh) }} ({{ cell.r }},{{ cell.c }})</title>
                </rect>
                <text class="cell-icon" :x="cell.c * CELL + CELL / 2" :y="cell.r * CELL + CELL / 2 + 5" text-anchor="middle">{{ cell.icon }}</text>
              </g>
              <rect v-for="(p, i) in exploredCells" :key="'e' + i" class="explored" :x="p.c * CELL + 6" :y="p.r * CELL + 6" :width="CELL - 12" :height="CELL - 12" rx="6"></rect>
              <polyline v-if="routePoints" class="route-line" :points="routePoints"></polyline>
              <circle :cx="startCell[1] * CELL + CELL / 2" :cy="startCell[0] * CELL + CELL / 2" r="15" class="pin-start"></circle>
              <circle :cx="goalCell[1] * CELL + CELL / 2" :cy="goalCell[0] * CELL + CELL / 2" r="15" class="pin-goal"></circle>
            </svg>
            <div class="legend mt-8">
              <span v-for="item in terrainLegend" :key="item.type" class="legend-item">
                <i :class="'lg t-' + item.type"></i>{{ localText(item.en, item.zh) }}
              </span>
            </div>
            <div class="small faint mt-8">{{ t('mapHint') }}</div>
          </div>

          <!-- 右：指令 / 约束 -->
          <div class="col" style="gap:16px">
            <div class="card">
              <div class="card-head">
                <div class="card-title">{{ t('stepsTitle') }}</div>
                <div class="spacer"></div>
                <button class="btn sm ghost" @click="speak(stepsToRead)">{{ t('readAloud') }}</button>
                <button class="btn sm ghost" @click="stopSpeaking">{{ t('stopReading') }}</button>
              </div>
              <div class="empty" v-if="!route || !route.steps.length">
                <div class="big">⌖</div>
                <div class="small">{{ route && !route.ok_route ? t('noRoute') : t('emptySteps') }}</div>
                <div class="small faint" v-if="route && route.reason_en">{{ lang === 'zh' ? route.reason_zh : route.reason_en }}</div>
              </div>
              <div class="steps" v-else>
                <div class="step" v-for="s in route.steps" :key="s.n">
                  <div class="step-no">{{ s.n }}</div>
                  <div class="step-body">
                    <div class="step-head">
                      <span class="step-dir">{{ s.dir === 'N' ? '↑' : (s.dir === 'S' ? '↓' : (s.dir === 'E' ? '→' : '←')) }}</span>
                      <span class="bold">{{ localText(s.turn_en, s.turn_zh) }}</span>
                      <span class="chip">{{ s.distance_m }} m</span>
                      <span class="spacer" style="flex:1"></span>
                      <button class="btn sm ghost" @click="speak(lang === 'zh' ? s.voice_zh : s.voice_en)">{{ t('readStep') }}</button>
                    </div>
                    <div class="small muted">{{ lang === 'zh' ? s.voice_zh : s.voice_en }}</div>
                    <div class="tiny faint" v-if="s.landmark_en">{{ t('landmark') }}: {{ lang === 'zh' ? s.landmark_zh : s.landmark_en }}</div>
                  </div>
                </div>
              </div>
            </div>

            <div class="card" v-if="route">
              <div class="card-title mb-8">{{ t('constraints') }}</div>
              <div class="check" v-for="c in route.constraints" :key="c.id">
                <span class="badge" :class="c.ok ? 'ok' : 'danger'">{{ c.ok ? '✓' : '✕' }}</span>
                <div>
                  <div class="small bold">{{ localText(c.en, c.zh) }}</div>
                  <div class="tiny faint">{{ localText(c.evidence_en, c.evidence_zh) }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="kv small">
                <dt>{{ t('distance') }}</dt><dd>{{ route.distance_m }} m</dd>
                <dt>{{ t('cost') }}</dt><dd>{{ route.cost }}</dd>
                <dt>{{ t('expanded') }}</dt><dd>{{ route.expanded }}</dd>
                <dt>{{ t('baseline') }}</dt><dd>{{ route.baseline_cells }} {{ t('cellSize').replace('{n}', cellMeters) }}</dd>
              </div>
              <div class="hint mt-8">{{ lang === 'zh' ? route.summary_zh : route.summary_en }}</div>
            </div>

            <div class="card">
              <div class="card-title mb-8">{{ t('reportTitle') }}</div>
              <div class="row small mb-8">
                <span class="faint">{{ t('selectedCell') }}:</span>
                <span class="mono">{{ selectedCell ? '(' + selectedCell.r + ',' + selectedCell.c + ')' : t('noCell') }}</span>
              </div>
              <div class="field">
                <label class="label">{{ t('description') }}</label>
                <textarea class="textarea" v-model="description" :placeholder="t('descPlaceholder')"></textarea>
              </div>
              <div class="field">
                <label class="label">{{ t('severity') }}</label>
                <select class="select" v-model.number="severity">
                  <option :value="1">{{ t('severity1') }}</option>
                  <option :value="2">{{ t('severity2') }}</option>
                  <option :value="3">{{ t('severity3') }}</option>
                  <option :value="4">{{ t('severity4') }}</option>
                  <option :value="5">{{ t('severity5') }}</option>
                </select>
              </div>
              <button class="btn primary block" @click="reportObstacle" :disabled="!selectedCell">{{ t('submit') }}</button>

              <div class="classification mt-16" v-if="classification">
                <div class="between">
                  <div class="small bold">{{ t('obstacleClassified') }}</div>
                  <span class="chip" :class="classification.priority === 'high' ? 'danger' : (classification.priority === 'medium' ? 'warn' : 'ok')">{{ classification.priority }}</span>
                </div>
                <div class="bold mt-8">{{ localText(classification.category_en, classification.category_zh) }}</div>
                <div class="meter-row mt-8">
                  <span class="name">{{ t('confidence') }}</span>
                  <div class="bar"><i :style="{ width: (classification.confidence * 100) + '%' }"></i></div>
                  <span class="val">{{ Math.round(classification.confidence * 100) }}%</span>
                </div>
                <div class="small muted">{{ t('team') }}: {{ localText(classification.team_en, classification.team_zh) }}</div>
                <div class="small muted">{{ t('action') }}: {{ localText(classification.action_en, classification.action_zh) }}</div>
                <div class="tag-list mt-8" v-if="classification.keywords && classification.keywords.length">
                  <span class="chip warn" v-for="(k, i) in classification.keywords" :key="i">{{ k }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 设施 ================= -->
      <section v-if="page === 'facilities'" class="fade-in">
        <div class="page-head"><h2>{{ t('facTitle') }}</h2><p>{{ t('facSub') }}</p></div>
        <div class="grid cols-3" v-if="facilities.length">
          <div class="card fac-card" v-for="f in facilities" :key="f.id" @click="openFacility(f)">
            <div class="between">
              <div class="row"><span class="fac-icon">{{ f.type === 'toilet' ? '♿' : (f.type === 'elevator' ? '⇗' : (f.type === 'rest' ? '▤' : '⠿')) }}</span>
                <div class="bold">{{ localText(f.name_en, f.name_zh) }}</div></div>
              <span class="chip accent">{{ f.floor }}F</span>
            </div>
            <div class="small muted mt-8">{{ localText(f.detail_en, f.detail_zh) }}</div>
            <div class="between mt-12">
              <span class="tiny faint">{{ t('hours') }}: {{ f.hours }}</span>
              <span class="tiny hl">{{ t('details') }} →</span>
            </div>
          </div>
        </div>
        <div class="card" v-else><div class="empty"><div class="big">♿</div><div>{{ t('facEmpty') }}</div></div></div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('routeHistory') }}</div>
            <div class="empty" v-if="!history.routes.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in history.routes" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.payload.distance_m }} m · {{ h.payload.profile }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}</div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('obstacleHistory') }}</div>
            <div class="empty" v-if="!history.obstacles.length"><div class="big">✕</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in history.obstacles" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · ({{ h.payload.cell[0] }},{{ h.payload.cell[1] }})</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}
                  <span class="chip" :class="h.payload.priority === 'high' ? 'danger' : 'warn'">{{ h.payload.priority }}</span>
                </div>
                <div class="tiny faint">{{ t('confidence') }} {{ Math.round((h.payload.confidence || 0) * 100) }}% · {{ h.payload.description }}</div>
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
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('dangerZone') }}</div>
            <button class="btn danger" @click="clearObstacles">{{ t('resetObstacles') }}</button>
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
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('user') }}</th><th>{{ t('auditAction') }}</th><th>{{ t('detail') }}</th></tr></thead>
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
})();                                                                              // IIFE 结束
