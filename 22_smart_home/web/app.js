// app.js —— 项目 22《智能家居中央控制大脑》前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面：
// 1. 中央控制台：一句话指令栏 + NLU 解析结果 + 场景快捷块 + 分房间设备卡 + 定时任务；
// 2. 自动化：规则列表、条件预览、行内新建表单、用模拟传感器值评估并执行；
// 3. 能耗：今日总量、分设备占比、分时曲线、一周趋势；
// 4. 历史：每条指令的意图、槽位与设备变化；
// 5. 设置；管理员额外有设备管理、用户管理、审计与统计。
//
// 为什么设备开关也保留“状态机”语义：面板上的开关与滑杆调用 /api/engine/device，
// 走的仍是同一个 transition()，因此“灯调到 0% 自动关闭”“窗帘没有电源只有开合度”
// 这些规则在两条入口上完全一致。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 界面文案（英文默认）
        en: {                                                                        // 英文
            cancel: "Cancel",
            navControl: "Control",
            navAutomation: "Automations",
            navEnergy: "Energy",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navDevices: "Devices",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            authTitle: "One sentence, every device in the right state.",
            authSub: "Type or pick a command. A Naive Bayes intent model plus regex/dictionary slot filling turns it into device transitions, validated by a finite state machine.",
            authPoint1: "Natural-language commands with explainable slots",
            authPoint2: "Finite state machine per device type",
            authPoint3: "Rule engine for time / temperature / humidity triggers",
            controlTitle: "Central control",
            controlSub: "Say what you want. The parser shows the intent, the slots and every device transition it made.",
            cmdPlaceholder: "Try: I want to watch a movie / I feel a bit cold / dim the living room light / turn off the AC in 30 minutes",
            run: "Run",
            running: "Running…",
            quick: "Quick commands",
            parsed: "Parsed command",
            confidence: "confidence",
            slots: "Slots",
            device: "Device",
            action: "Action",
            value: "Value",
            time: "Time",
            sceneSlot: "Scene",
            matched: "matched",
            none: "none",
            nluRules: "Corrections applied",
            changes: "Device transitions",
            noChange: "No device state changed.",
            scenarios: "Scenes",
            devices: "Devices",
            on: "on",
            off: "off",
            pending: "Scheduled tasks",
            noPending: "No scheduled tasks.",
            at: "at",
            sensors: "Simulated sensors",
            temperature: "Temperature",
            humidity: "Humidity",
            applySensors: "Apply sensors",
            sensorHint: "The rule engine evaluates these values on every refresh.",
            triggeredRules: "Rules fired",
            autoTitle: "Automation rules",
            autoSub: "IF a condition holds THEN run one device action. Rules are evaluated on every device refresh and on demand.",
            newRule: "New rule",
            ruleName: "Name (optional)",
            triggerType: "Trigger",
            operator: "Operator",
            threshold: "Threshold",
            targetDevice: "Target device",
            targetAction: "Action",
            addRule: "Add rule",
            deleting: "Deleting…",
            evaluate: "Evaluate now",
            evaluating: "Evaluating…",
            enabled: "Enabled",
            disabled: "Disabled",
            previewMatched: "condition true",
            previewNot: "condition false",
            deleteRule: "Delete",
            energyTitle: "Energy",
            energySub: "Estimated from rated wattage and a fixed hourly usage profile. Demo data, not metered readings.",
            today: "Today",
            cost: "Cost",
            price: "Price",
            share: "Share",
            byDevice: "By device",
            hourly: "Hourly profile",
            week: "Last 7 days",
            totalKwh: "kWh",
            historyTitle: "History",
            historySub: "Every command is stored locally for this account.",
            noHistory: "No commands yet.",
            delete: "Delete",
            deleted: "Deleted",
            scheduled: "Scheduled",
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
            methodTitle: "AI methods used",
            about: "About this build",
            deviceAdmin: "Device management",
            deviceAdminSub: "Rename a device or change its rated wattage; the energy estimate uses the value immediately.",
            deviceNameZh: "Name (Chinese)",
            deviceNameEn: "Name (English)",
            watt: "Watt",
            save: "Save",
            saved: "Saved",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Resident",
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",
            user: "User",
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
            guestNote: "Sign in to keep your home state",
            createdAt: "Created",
            welcomeUser: "Signed in as",
            commandEmpty: "Type a command first",
            sceneApplied: "Scene applied",
            deviceUpdated: "Device updated",
            autoTriggered: "Rules evaluated",
            ruleAdded: "Rule added",
            ruleDeleted: "Rule deleted",
            noRules: "No rules yet.",
            room: "Room",
            light: "Light",
            ac: "Air conditioner",
            curtain: "Curtain",
            tv: "Television",
            speaker: "Speaker",
            humidifier: "Humidifier",
            brightness: "Brightness",
            position: "Open ratio",
            volume: "Volume",
            level: "Level",
            mode: "Mode",
            cooling: "cooling",
            heating: "heating",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navControl: "中央控制",
            navAutomation: "自动化",
            navEnergy: "能耗",
            navHistory: "历史",
            navSettings: "设置",
            navAdmin: "管理",
            navDevices: "设备管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            authTitle: "一句话，让所有设备进入正确状态。",
            authSub: "输入或点选一句话，朴素贝叶斯判断意图、正则与词典抽取槽位，再由有限状态机校验并执行。",
            authPoint1: "自然语言指令，槽位可解释",
            authPoint2: "每类设备一台有限状态机",
            authPoint3: "时间 / 温度 / 湿度触发的规则引擎",
            controlTitle: "中央控制",
            controlSub: "说出你的想法：解析结果会显示意图、槽位，以及每一台设备的状态转移。",
            cmdPlaceholder: "试试：我要看电影了 / 我有点冷 / 把客厅灯调暗 / 半小时后关空调",
            run: "执行",
            running: "执行中…",
            quick: "快捷指令",
            parsed: "指令解析",
            confidence: "置信度",
            slots: "槽位",
            device: "设备",
            action: "动作",
            value: "数值",
            time: "时间",
            sceneSlot: "场景",
            matched: "命中",
            none: "无",
            nluRules: "规则纠正",
            changes: "设备状态转移",
            noChange: "没有设备状态发生变化。",
            scenarios: "一键场景",
            devices: "设备",
            on: "开",
            off: "关",
            pending: "定时任务",
            noPending: "暂无定时任务。",
            at: "时间",
            sensors: "模拟传感器",
            temperature: "温度",
            humidity: "湿度",
            applySensors: "应用传感器值",
            sensorHint: "每次刷新时，规则引擎都会用这组数值做一次评估。",
            triggeredRules: "命中的规则",
            autoTitle: "自动化规则",
            autoSub: "如果条件成立，就对某台设备执行一个动作；刷新设备与手动评估时都会运行。",
            newRule: "新建规则",
            ruleName: "名称（可选）",
            triggerType: "触发类型",
            operator: "比较符",
            threshold: "阈值",
            targetDevice: "目标设备",
            targetAction: "动作",
            addRule: "添加规则",
            deleting: "删除中…",
            evaluate: "立即评估",
            evaluating: "评估中…",
            enabled: "启用",
            disabled: "已停用",
            previewMatched: "条件成立",
            previewNot: "条件不成立",
            deleteRule: "删除",
            energyTitle: "能耗统计",
            energySub: "按额定功率与固定的小时使用曲线估算，属演示数据，非真实电表读数。",
            today: "今日",
            cost: "电费",
            price: "电价",
            share: "占比",
            byDevice: "分设备能耗",
            hourly: "分时曲线",
            week: "近 7 天",
            totalKwh: "度",
            historyTitle: "历史记录",
            historySub: "每条指令都会保存在当前账号的本地数据库中。",
            noHistory: "暂无指令记录。",
            delete: "删除",
            deleted: "已删除",
            scheduled: "已定时",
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
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            deviceAdmin: "设备管理",
            deviceAdminSub: "修改设备名称或额定功率，能耗估算会立即使用新数值。",
            deviceNameZh: "名称（中文）",
            deviceNameEn: "名称（英文）",
            watt: "功率（W）",
            save: "保存",
            saved: "已保存",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "住户",
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",
            exportCsv: "导出 CSV",
            user: "用户",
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
            guestNote: "登录后可保存设备状态",
            createdAt: "创建于",
            welcomeUser: "当前登录",
            commandEmpty: "请先输入一条指令",
            sceneApplied: "场景已执行",
            deviceUpdated: "设备已更新",
            autoTriggered: "规则已评估",
            ruleAdded: "规则已添加",
            ruleDeleted: "规则已删除",
            noRules: "暂无规则。",
            room: "房间",
            light: "灯",
            ac: "空调",
            curtain: "窗帘",
            tv: "电视",
            speaker: "音箱",
            humidifier: "加湿器",
            brightness: "亮度",
            position: "开合度",
            volume: "音量",
            level: "档位",
            mode: "模式",
            cooling: "制冷",
            heating: "制热",
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 快捷指令
    const QUICK_COMMANDS = [                                                        // 指令栏下方的快捷短语（双语各有）
        {en: "I want to watch a movie", zh: "我要看电影了"},                          // 场景
        {en: "I feel a bit cold", zh: "我有点冷"},                                    // 温度感受
        {en: "Dim the living room light", zh: "把客厅灯调暗"},                        // 调暗
        {en: "Turn off the AC in 30 minutes", zh: "半小时后关空调"},                  // 延时
        {en: "Open the bedroom curtain", zh: "打开卧室窗帘"},                         // 窗帘
        {en: "Is the light on?", zh: "灯亮着吗"},                                     // 查询
        {en: "I am going to sleep", zh: "准备睡觉"},                                  // 场景
        {en: "I am leaving home", zh: "出门了"},                                      // 场景
    ];                                                                             // 结束

    // ---------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Smart Home Brain",
                name_zh: "智能家居中央控制大脑",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17852,
                version: "1.0.0",
                accent: "#6366f1",
                accent2: "#22d3a6"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("control");                                                // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证中

            // ---------------- 控制台
            const rooms = ref([]);                                                      // 分房间设备
            const scenes = ref([]);                                                     // 场景列表
            const pending = ref([]);                                                    // 定时任务
            const applied = ref([]);                                                    // 本次到点执行
            const automationFired = ref([]);                                            // 命中的规则
            const sensors = reactive({temperature: 26.5, humidity: 48, time: ""});      // 模拟传感器
            const command = ref("");                                                    // 指令输入
            const result = ref(null);                                                   // 解析结果
            const cmdBusy = ref(false);                                                 // 指令执行中
            const sceneBusy = ref("");                                                  // 正在执行的场景
            const devBusy = ref("");                                                    // 正在操作的设备

            // ---------------- 自动化
            const automations = ref([]);                                                // 规则列表
            const preview = ref([]);                                                    // 条件预览
            const deviceOptions = ref([]);                                              // 可选设备
            const ruleBusy = ref(false);                                                // 规则保存中
            const evalBusy = ref(false);                                                // 评估中
            const ruleForm = reactive({
                triggerType: "temperature",
                op: ">",
                value: 28,
                device_id: "ac_living",
                action: "set",
                actionValue: 25,
                name: ""
            });  // 新建规则表单

            // ---------------- 能耗 / 历史
            const energy = ref(null);                                                   // 能耗数据
            const history = ref([]);                                                    // 指令历史
            const historyGuest = ref(false);                                            // 是否游客

            // ---------------- 管理
            const devicesAdmin = ref([]);                                               // 设备目录（管理员）
            const users = ref([]);                                                      // 用户
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈

            // ---------------- 翻译与计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? (zh || en) : (en || zh);
            };  // 二选一
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    control: "controlTitle",
                    automation: "autoTitle",
                    energy: "energyTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    devices: "deviceAdmin",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "controlTitle");                              // 返回
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{
                    label: t("navControl"), items: [                        // 第一组
                        {id: "control", icon: "⌂", key: "navControl"},                         // 控制台
                        {id: "automation", icon: "⚙", key: "navAutomation"},                  // 自动化
                        {id: "energy", icon: "◔", key: "navEnergy"},                          // 能耗
                        {id: "history", icon: "◷", key: "navHistory"},                        // 历史
                    ]
                }];                                                                    // 结束
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "☰", key: "navSettings"}]});  // 设置
                if (user.value && user.value.role === "admin") {                           // 管理员
                    groups.push({
                        label: t("navAdmin"), items: [                             // 管理
                            {id: "devices", icon: "◈", key: "navDevices"},                       // 设备
                            {id: "users", icon: "☷", key: "navUsers"},                           // 用户
                            {id: "audit", icon: "≡", key: "navAudit"},                           // 审计
                            {id: "stats", icon: "◍", key: "navStats"},                           // 统计
                        ]
                    });                                                                   // 结束
                }
                return groups;                                                            // 返回
            });
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 管理员
            const quickCommands = computed(function () {                                 // 快捷指令（按语言）
                return QUICK_COMMANDS.map(function (c) {
                    return {en: c.en, zh: c.zh, text: localText(c.en, c.zh)};
                });  // 转换
            });
            const intentBars = computed(function () {                                    // 意图概率条
                if (!result.value) {
                    return [];
                }                                           // 无结果
                const probs = result.value.intent.probs || {};                              // 概率
                const rows = Object.keys(probs).map(function (k) {                           // 遍历键
                    return {id: k, label: intentLabel(k), value: probs[k]};                  // 组装
                });
                rows.sort(function (a, b) {
                    return b.value - a.value;
                });                    // 降序
                return rows;                                                                // 返回
            });
            const energyChart = computed(function () {                                   // 分时能耗折线
                if (!energy.value) {
                    return "";
                }                                           // 无数据
                const labels = [];                                                          // 标签
                for (let h = 0; h < 24; h++) {
                    labels.push(String(h).padStart(2, "0"));
                }     // 0~23
                return UI.lineChart(energy.value.hourly, {width: 720, height: 230, labels: labels, decimals: 2});  // 折线
            });
            const deviceChart = computed(function () {                                   // 分设备能耗柱状
                if (!energy.value) {
                    return "";
                }                                           // 无数据
                const items = energy.value.by_device.slice(0, 8).map(function (d) {          // 前 8 个
                    return {label: localText(d.name_en, d.name_zh).slice(0, 8), value: d.kwh};  // 转换
                });
                return UI.barChart(items, {width: 620, height: 230});                     // 柱状图
            });
            const weekChart = computed(function () {                                     // 一周柱状
                if (!energy.value) {
                    return "";
                }                                           // 无数据
                const items = energy.value.week.map(function (d, i) {                        // 7 天
                    return {label: "D" + (i + 1), value: d.kwh};                             // 标签
                });
                return UI.barChart(items, {width: 420, height: 190});                     // 柱状图
            });

            // ---------------- 工具
            function toggleLang() {                                                      // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住
                document.documentElement.setAttribute("lang", lang.value);                  // html lang
            }

            function toggleTheme() {                                                     // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function go(target) {                                                        // 跳转
                page.value = target;                                                       // 切换
                if (target === "control") {
                    loadDevices();
                }                               // 刷新设备
                if (target === "automation") {
                    loadAutomations();
                }                        // 规则
                if (target === "energy") {
                    loadEnergy();
                }                                 // 能耗
                if (target === "history") {
                    loadHistory();
                }                               // 历史
                if (target === "devices") {
                    loadDevices();
                }                               // 设备管理复用设备数据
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
            }                        // 头像首字母
            function hexToSoft(hex) {                                                    // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(99,102,241,0.14)";
                }                                // 默认
                const n = parseInt(m[1], 16);                                              // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回
            }

            function intentLabel(id) {                                                   // 意图显示名
                const map = {
                    power_on: ["Switch on", "打开"],
                    power_off: ["Switch off", "关闭"],
                    brighter: ["Increase", "调高"],
                    dimmer: ["Decrease", "调低"],
                    set_value: ["Set value", "设定"],
                    scene: ["Scene", "场景"],
                    query: ["Query", "查询"],
                    delayed: ["Delayed", "延时"]
                };  // 映射
                const item = map[id] || [id, id];                                           // 取
                return localText(item[0], item[1]);                                         // 返回
            }

            function devIcon(type) {                                                     // 设备图标字符
                const map = {light: "☀", ac: "❄", curtain: "▤", tv: "▭", speaker: "♪", humidifier: "≈"};  // 映射
                return map[type] || "◈";                                                   // 默认
            }

            function isOn(dev) {                                                         // 设备是否开启
                if (!dev) {
                    return false;
                }                                                // 空
                if (dev.type === "curtain") {
                    return Number(dev.state.position || 0) > 0;
                }  // 窗帘看开合度
                return !!dev.state.power;                                                   // 其它看电源
            }

            function sliderValue(dev) {                                                  // 滑杆当前值
                const s = dev.state || {};                                                  // 状态
                if (dev.type === "light") {
                    return s.brightness || 0;
                }                      // 亮度
                if (dev.type === "ac") {
                    return s.temp || 26;
                }                              // 温度
                if (dev.type === "curtain") {
                    return s.position || 0;
                }                      // 开合度
                if (dev.type === "humidifier") {
                    return s.level || 2;
                }                      // 档位
                return s.volume || 0;                                                       // 音量
            }

            function sliderRange(dev) {                                                  // 滑杆范围
                if (dev.type === "ac") {
                    return {min: 16, max: 30, step: 1};
                }              // 空调 16~30
                if (dev.type === "curtain") {
                    return {min: 0, max: 100, step: 5};
                }         // 窗帘 0~100
                if (dev.type === "humidifier") {
                    return {min: 1, max: 3, step: 1};
                }        // 档位 1~3
                return {min: 0, max: 100, step: 5};                                       // 亮度/音量
            }

            function sliderLabel(dev) {                                                  // 滑杆标签
                if (dev.type === "light") {
                    return t("brightness");
                }                        // 亮度
                if (dev.type === "ac") {
                    return t("temperature");
                }                          // 温度
                if (dev.type === "curtain") {
                    return t("position");
                }                        // 开合度
                if (dev.type === "humidifier") {
                    return t("level");
                }                        // 档位
                return t("volume");                                                          // 音量
            }

            function deviceBusy(id) {
                return devBusy.value === id;
            }                       // 该设备是否在请求中
            function typeLabel(dev) {
                return localText(dev.type_en, dev.type_zh);
            }         // 类型名
            function ruleTriggerText(rule) {                                              // 规则 IF 文本
                const trig = rule.trigger || {};                                             // 条件
                const unit = trig.type === "time" ? "" : (trig.type === "temperature" ? "°C" : "%");  // 单位
                return trig.type + " " + (trig.op || "") + " " + trig.value + unit;            // 拼文本
            }

            function ruleActionText(rule) {                                               // 规则 THEN 文本
                const act = rule.action || {};                                                // 动作
                const dev = deviceOptions.value.find(function (d) {
                    return d.id === act.device_id;
                });  // 找设备
                const name = dev ? localText(dev.name_en, dev.name_zh) : act.device_id;         // 名称
                return name + " ← " + act.action + (act.value !== null && act.value !== undefined ? " " + act.value : "");  // 拼文本
            }

            function previewOf(id) {                                                      // 规则的预览状态
                const row = preview.value.find(function (p) {
                    return p.id === id;
                });          // 查找
                return row ? row.matched : false;                                             // 返回
            }

            // ---------------- 认证
            async function submitAuth() {                                                // 登录 / 注册
                if (!authForm.username.trim() || authForm.password.length < 6) {           // 校验
                    UI.toast(lang.value === "zh" ? "用户名必填，密码至少 6 位" : "Username required, password at least 6 characters", "warn");  // 提示
                    return;                                                                  // 结束
                }
                authBusy.value = true;                                                     // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 路径
                    const body = authMode.value === "login"                                  // 请求体
                        ? {username: authForm.username, password: authForm.password}          // 登录
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                 // 令牌
                    await afterLogin(data.user);                                             // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    authBusy.value = false;
                }                                        // 收尾
            }

            async function afterLogin(userData) {                                        // 登录后初始化
                user.value = userData;                                                     // 保存用户
                page.value = "control";                                                    // 回控制台
                sensors.time = new Date().toTimeString().slice(0, 5);                       // 默认当前时刻
                await loadDevices();                                                       // 设备
            }

            async function logout() {                                                    // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }     // 通知
                UI.setToken("");                                                           // 清令牌
                user.value = null;                                                         // 清用户
                rooms.value = [];
                result.value = null;                                      // 清状态
            }

            function handleUnauthorized() {
                user.value = null;
                UI.toast(t("pleaseWait"), "warn");
            }  // 401

            // ---------------- 设备与控制
            async function loadDevices() {                                               // 拉设备
                try {
                    const q = "?temperature=" + sensors.temperature + "&humidity=" + sensors.humidity + "&time=" + (sensors.time || "");  // 查询参数
                    const data = await UI.get("/api/engine/devices" + q);                    // 请求
                    rooms.value = data.rooms || [];                                          // 设备
                    scenes.value = data.scenes || [];                                        // 场景
                    pending.value = data.pending || [];                                      // 定时任务
                    applied.value = data.applied_now || [];                                  // 到点执行
                    automationFired.value = (data.automation && data.automation.triggered) || [];  // 命中规则
                    sensors.time = (data.sensors && data.sensors.time) || sensors.time;        // 同步时刻
                    if (!devicesAdmin.value.length) {                                        // 首次
                        devicesAdmin.value = [];                                               // 清空
                        (data.rooms || []).forEach(function (r) {                              // 摊平设备
                            (r.devices || []).forEach(function (d) {
                                devicesAdmin.value.push(d);
                            });  // 加入
                        });
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function sendCommand(text) {                                           // 执行自然语言指令
                const cmd = (text !== undefined ? text : command.value).trim();             // 取文本
                if (!cmd) {
                    UI.toast(t("commandEmpty"), "warn");
                    return;
                }                  // 空指令
                cmdBusy.value = true;                                                       // 忙碌
                try {
                    result.value = await UI.post("/api/engine/command", {                     // 请求
                        text: cmd, temperature: sensors.temperature, humidity: sensors.humidity, time: sensors.time,  // 传感器
                    });
                    rooms.value = result.value.devices || rooms.value;                         // 更新设备
                    pending.value = result.value.pending || [];                                // 定时任务
                    command.value = "";                                                        // 清输入
                    UI.toast(localText(result.value.message_en, result.value.message_zh), "ok");  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    cmdBusy.value = false;
                }                                          // 收尾
            }

            async function runScene(id) {                                                // 执行场景
                sceneBusy.value = id;                                                       // 标记
                try {
                    const data = await UI.post("/api/engine/scene", {scene: id});            // 请求
                    rooms.value = data.rooms || rooms.value;                                   // 更新
                    UI.toast(localText(data.message_en, data.message_zh), "ok");               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    sceneBusy.value = "";
                }                                           // 收尾
            }

            async function controlDevice(dev, action, value) {                           // 直接控制设备
                devBusy.value = dev.id;                                                     // 标记
                try {
                    const data = await UI.post("/api/engine/device", {device_id: dev.id, action: action, value: value});  // 请求
                    rooms.value = data.rooms || rooms.value;                                   // 更新
                    if (!data.changed) {
                        UI.toast(localText(data.message_en, data.message_zh), "warn");
                    }  // 无变化时提示原因
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    devBusy.value = "";
                }                                             // 收尾
            }

            function toggleDevice(dev) {                                                 // 开关切换
                controlDevice(dev, isOn(dev) ? "power_off" : "power_on");                   // 反向执行
            }

            function adjustDevice(dev, dir) {                                            // 调高 / 调低
                controlDevice(dev, dir > 0 ? "brighter" : "dimmer");                        // 执行
            }

            function slideDevice(dev, event) {                                           // 滑杆变化
                const value = Number(event.target.value);                                   // 读取值
                controlDevice(dev, "set", value);                                           // 设定
            }

            function applySensors() {                                                    // 应用传感器值
                loadDevices();                                                              // 重新拉取（会触发规则评估）
                UI.toast(t("autoTriggered"), "ok");                                         // 提示
            }

            // ---------------- 自动化
            async function loadAutomations() {                                           // 拉规则
                try {
                    const q = "?temperature=" + sensors.temperature + "&humidity=" + sensors.humidity + "&time=" + (sensors.time || "");  // 参数
                    const data = await UI.get("/api/engine/automations" + q);                 // 请求
                    automations.value = data.automations || [];                               // 规则
                    preview.value = data.preview || [];                                       // 预览
                    deviceOptions.value = data.devices || [];                                 // 设备选项
                    if (!ruleForm.device_id && deviceOptions.value.length) {
                        ruleForm.device_id = deviceOptions.value[0].id;
                    }  // 默认设备
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function addRule() {                                                   // 新建规则
                if (!ruleForm.device_id) {
                    UI.toast(t("targetDevice"), "warn");
                    return;
                }   // 需要设备
                ruleBusy.value = true;                                                      // 忙碌
                try {
                    await UI.post("/api/engine/automations", {                                // 请求
                        name_zh: ruleForm.name, name_en: ruleForm.name,                         // 名称
                        trigger: {type: ruleForm.triggerType, op: ruleForm.op, value: ruleForm.value},  // 条件
                        action: {device_id: ruleForm.device_id, action: ruleForm.action, value: ruleForm.actionValue},  // 动作
                    });
                    await loadAutomations();                                                  // 刷新
                    UI.toast(t("ruleAdded"), "ok");                                          // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    ruleBusy.value = false;
                }                                         // 收尾
            }

            async function deleteRule(rule) {                                            // 删除规则
                const ok = await UI.confirm(t("deleteRule"), t("deleteRule") + " #" + rule.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/engine/automations/" + rule.id);                       // 删除
                    await loadAutomations();                                                  // 刷新
                    UI.toast(t("ruleDeleted"), "ok");                                         // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function evaluateRules() {                                             // 立即评估
                evalBusy.value = true;                                                      // 忙碌
                try {
                    const data = await UI.post("/api/engine/automations/evaluate", {          // 请求
                        temperature: sensors.temperature, humidity: sensors.humidity, time: sensors.time,  // 传感器
                    });
                    rooms.value = data.rooms || rooms.value;                                  // 更新设备
                    automationFired.value = data.triggered || [];                             // 命中
                    await loadAutomations();                                                  // 刷新预览
                    UI.toast(localText(data.message_en, data.message_zh), "ok");               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    evalBusy.value = false;
                }                                         // 收尾
            }

            // ---------------- 能耗 / 历史
            async function loadEnergy() {                                                // 拉能耗
                try {
                    energy.value = await UI.get("/api/engine/energy");
                }                  // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function loadHistory() {                                               // 拉历史
                try {
                    const data = await UI.get("/api/engine/history");                         // 请求
                    history.value = data.items || [];                                         // 列表
                    historyGuest.value = !!data.guest;                                        // 游客
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteRecord(item) {                                          // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 删除
                    history.value = history.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                 // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                     // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                            // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理：设备
            async function saveDevice(dev) {                                             // 保存设备名称与功率
                try {
                    await UI.patch("/api/engine/devices/" + dev.id, {
                        name_en: dev.name_en,
                        name_zh: dev.name_zh,
                        watt: dev.watt
                    });  // 请求
                    await loadDevices();                                                     // 刷新
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理：用户 / 审计 / 统计
            async function loadUsers() {                                                 // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                           // 请求
                    users.value = data.users;                                                // 用户
                    userStats.value = data.stats;                                            // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function createUser() {                                                // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                                // 弹窗
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                               // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                    // 确认
                            onClick: function (box) {                                            // 读取
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;      // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
                            }
                        },                                                                 // 结束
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

            async function toggleActive(u) {                                             // 启用/停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function resetUserPassword(u) {                                        // 重置密码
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

            async function deleteUser(u) {                                               // 删除用户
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

            async function loadAudit() {                                                 // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function exportAudit() {                                               // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 请求
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                        // 下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadStats() {                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                    // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            function actionBars() {                                                      // 动作分布图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                    // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                // 挂载
                UI.onUnauthorized = handleUnauthorized;                                    // 401
                UI.setTheme(theme.value);                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                 // 语言
                sensors.time = new Date().toTimeString().slice(0, 5);                       // 默认时间
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#6366f1");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#22d3a6");  // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效清理
                }
            });

            // ---------------- 暴露给模板
            return {                                                                     // setup 返回
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                rooms, scenes, pending, applied, automationFired, sensors, command, result, cmdBusy, sceneBusy,  // 控制台
                automations, preview, deviceOptions, ruleBusy, evalBusy, ruleForm,          // 自动化
                energy, history, historyGuest,                                              // 能耗与历史
                devicesAdmin, users, userStats, audit, stats, pwdForm, feedback,             // 管理
                pageTitle, navGroups, isAdmin, quickCommands, intentBars,                    // 计算属性
                energyChart, deviceChart, weekChart,                                        // 图表
                toggleLang, toggleTheme, go, initials, localText, intentLabel,               // 工具
                devIcon, isOn, sliderValue, sliderRange, sliderLabel, deviceBusy, typeLabel, // 设备小工具
                ruleTriggerText, ruleActionText, previewOf,                                 // 规则小工具
                submitAuth, logout, loadDevices, sendCommand, runScene, controlDevice,       // 认证与控制
                toggleDevice, adjustDevice, slideDevice, applySensors,                       // 设备操作
                loadAutomations, addRule, deleteRule, evaluateRules,                         // 自动化
                loadEnergy, loadHistory, deleteRecord,                                       // 能耗 / 历史
                updatePassword, submitFeedback, saveDevice,                                  // 设置 / 设备管理
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,          // 用户
                loadAudit, exportAudit, loadStats, actionBars,                               // 审计与统计
            };                                                                          // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">SH</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 22</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('controlSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('devices') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('autoSub') }}</span></div></div>
      </div>
      <div class="tag-list mt-24">
        <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ localText(m.en, m.zh) }}</span>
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
      <div class="brand-mark">SH</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 22 · Smart home</div>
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
      <span class="chip">{{ t('welcomeUser') }} {{ user.username }}</span>
    </header>

    <main class="content">
      <!-- ================= 中央控制台 ================= -->
      <section v-if="page === 'control'" class="fade-in">
        <div class="page-head"><h2>{{ t('controlTitle') }}</h2><p>{{ t('controlSub') }}</p></div>

        <div class="cmd-bar">
          <span class="chip accent">⌘</span>
          <input class="input" v-model="command" @keyup.enter="sendCommand()" :placeholder="t('cmdPlaceholder')" />
          <button class="btn primary" @click="sendCommand()" :disabled="cmdBusy">{{ cmdBusy ? t('running') : t('run') }}</button>
        </div>
        <div class="row wrap mb-16">
          <span class="tiny faint">{{ t('quick') }}</span>
          <button class="cmd-chip" v-for="(c, i) in quickCommands" :key="i" @click="sendCommand(c.text)">{{ c.text }}</button>
        </div>

        <div class="parse-card" v-if="result">
          <div class="between">
            <div>
              <div class="card-title">{{ t('parsed') }} · {{ localText(result.intent.en, result.intent.zh) }}</div>
              <div class="small faint">{{ result.command }}</div>
            </div>
            <span class="chip accent">{{ t('confidence') }} {{ Math.round(result.intent.confidence * 100) }}%</span>
          </div>
          <div class="parse-msg mt-8">{{ localText(result.message_en, result.message_zh) }}</div>
          <div class="slot-grid">
            <div class="slot-box"><div class="k">{{ t('device') }}</div><div class="v">{{ result.slots.device_hint || result.slots.device || t('none') }}</div></div>
            <div class="slot-box"><div class="k">{{ t('action') }}</div><div class="v">{{ localText(result.intent.en, result.intent.zh) }}</div></div>
            <div class="slot-box"><div class="k">{{ t('value') }}</div><div class="v">{{ result.slots.value === null ? t('none') : result.slots.value }}</div></div>
            <div class="slot-box"><div class="k">{{ t('time') }}</div><div class="v">{{ result.slots.minutes ? (result.slots.minutes + ' min') : (result.slots.at_time || t('none')) }}</div></div>
          </div>
          <div class="intent-bars">
            <div class="intent-row" v-for="r in intentBars" :key="r.id" :class="{ hit: r.id === result.intent.id }">
              <span class="name">{{ r.label }}</span>
              <div class="bar"><i :style="{ width: (r.value * 100).toFixed(0) + '%' }"></i></div>
              <span class="right tiny">{{ (r.value * 100).toFixed(0) }}%</span>
            </div>
          </div>
          <div class="row wrap mt-8" v-if="result.rules_fired.length">
            <span class="chip warn" v-for="(r, i) in result.rules_fired" :key="i">{{ localText(r.en, r.zh) }}</span>
          </div>
          <div class="divider"></div>
          <div class="card-title mb-8">{{ t('changes') }}</div>
          <div class="small muted" v-if="!result.changes.length && !(result.scene_changes && result.scene_changes.length)">{{ t('noChange') }}</div>
          <div class="family-item" v-for="(ch, i) in (result.scene_changes && result.scene_changes.length ? result.scene_changes : result.changes)" :key="i">
            <span class="ts">{{ localText(ch.device_en, ch.device_zh) }}</span>
            <span>{{ localText(ch.from_en, ch.from_zh) }} → {{ localText(ch.to_en, ch.to_zh) }}</span>
          </div>
          <div class="small faint mt-8">{{ localText(result.explain_en, result.explain_zh) }}</div>
        </div>

        <div class="scene-grid">
          <button class="scene-tile" v-for="s in scenes" :key="s.id" @click="runScene(s.id)" :disabled="sceneBusy === s.id">
            <div class="ico">✦</div>
            <div class="name">{{ localText(s.en, s.zh) }}</div>
            <div class="desc">{{ localText(s.desc_en, s.desc_zh) }}</div>
          </button>
        </div>

        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('devices') }}</div>
              <div class="spacer"></div>
              <span class="chip" v-if="automationFired.length">{{ t('triggeredRules') }} {{ automationFired.length }}</span>
            </div>
            <div class="room-block" v-for="room in rooms" :key="room.room_en">
              <div class="room-title"><span>{{ localText(room.room_en, room.room_zh) }}</span><span class="line"></span></div>
              <div class="device-grid">
                <div class="device-card" v-for="d in room.devices" :key="d.id" :class="{ on: isOn(d) }">
                  <div class="device-head">
                    <div class="device-ico">{{ devIcon(d.type) }}</div>
                    <div style="min-width:0;flex:1">
                      <div class="device-name">{{ localText(d.name_en, d.name_zh) }}</div>
                      <div class="device-type">{{ typeLabel(d) }} · {{ d.watt }} W</div>
                    </div>
                    <div class="switch" :class="{ on: isOn(d) }" @click="toggleDevice(d)" :title="isOn(d) ? t('off') : t('on')"></div>
                  </div>
                  <div class="device-state">{{ localText(d.desc_en, d.desc_zh) }}</div>
                  <div class="device-ops">
                    <button class="mini-btn" @click="adjustDevice(d, -1)" :disabled="deviceBusy(d.id)">−</button>
                    <input class="slider" type="range" :min="sliderRange(d).min" :max="sliderRange(d).max" :step="sliderRange(d).step"
                           :value="sliderValue(d)" @change="slideDevice(d, $event)" :aria-label="sliderLabel(d)" />
                    <button class="mini-btn" @click="adjustDevice(d, 1)" :disabled="deviceBusy(d.id)">+</button>
                    <span class="device-val">{{ sliderValue(d) }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('pending') }}</div>
              <div class="empty" v-if="!pending.length"><div class="small">{{ t('noPending') }}</div></div>
              <div v-else>
                <div class="pending-item" v-for="task in pending" :key="task.id">
                  <span>{{ localText(task.label_en, task.label_zh) }}</span>
                  <span class="chip">{{ task.at }}</span>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('sensors') }}</div>
              <div class="field">
                <label class="label">{{ t('temperature') }} (°C)</label>
                <input class="input" type="number" step="0.5" v-model.number="sensors.temperature" />
              </div>
              <div class="field">
                <label class="label">{{ t('humidity') }} (%)</label>
                <input class="input" type="number" v-model.number="sensors.humidity" />
              </div>
              <div class="field">
                <label class="label">{{ t('time') }}</label>
                <input class="input" type="time" v-model="sensors.time" />
              </div>
              <button class="btn block" @click="applySensors">{{ t('applySensors') }}</button>
              <div class="small faint mt-8">{{ t('sensorHint') }}</div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('triggeredRules') }}</div>
              <div class="empty" v-if="!automationFired.length"><div class="small">{{ t('noRules') }}</div></div>
              <div v-else>
                <div class="small" v-for="(r, i) in automationFired" :key="i">
                  <b>{{ localText(r.name_en, r.name_zh) }}</b>
                  <div class="tiny faint">{{ localText(r.detail_en, r.detail_zh) }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <button class="btn block ghost" @click="go('automation')">{{ t('navAutomation') }} →</button>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 自动化 ================= -->
      <section v-if="page === 'automation'" class="fade-in">
        <div class="page-head"><h2>{{ t('autoTitle') }}</h2><p>{{ t('autoSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('autoTitle') }}</div>
              <div class="spacer"></div>
              <button class="btn sm primary" @click="evaluateRules" :disabled="evalBusy">{{ evalBusy ? t('evaluating') : t('evaluate') }}</button>
            </div>
            <div class="empty" v-if="!automations.length"><div class="small">{{ t('noRules') }}</div></div>
            <div v-else>
              <div class="rule-card" v-for="rule in automations" :key="rule.id" :class="{ off: !rule.enabled }">
                <div class="between">
                  <div>
                    <div class="rule-name">{{ localText(rule.name_en, rule.name_zh) }}</div>
                    <div class="rule-if mt-8">IF {{ ruleTriggerText(rule) }} THEN {{ ruleActionText(rule) }}</div>
                    <div class="small faint mt-8">{{ localText(rule.desc_en, rule.desc_zh) }}</div>
                  </div>
                  <div class="col" style="align-items:flex-end">
                    <span class="chip" :class="previewOf(rule.id) ? 'ok' : ''">{{ previewOf(rule.id) ? t('previewMatched') : t('previewNot') }}</span>
                    <button class="btn sm danger" @click="deleteRule(rule)">{{ t('deleteRule') }}</button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('newRule') }}</div>
              <div class="field">
                <label class="label">{{ t('ruleName') }}</label>
                <input class="input" v-model="ruleForm.name" :placeholder="lang === 'zh' ? '客厅太热开空调' : 'Cool the room when hot'" />
              </div>
              <div class="rule-form">
                <div class="field">
                  <label class="label">{{ t('triggerType') }}</label>
                  <select class="select" v-model="ruleForm.triggerType">
                    <option value="temperature">{{ t('temperature') }}</option>
                    <option value="humidity">{{ t('humidity') }}</option>
                    <option value="time">{{ t('time') }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('operator') }}</label>
                  <select class="select" v-model="ruleForm.op">
                    <option value=">">&gt;</option>
                    <option value=">=">&ge;</option>
                    <option value="<">&lt;</option>
                    <option value="<=">&le;</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('threshold') }}</label>
                  <input class="input" v-model="ruleForm.value" :placeholder="ruleForm.triggerType === 'time' ? '23:00' : '28'" />
                </div>
                <div class="field">
                  <label class="label">{{ t('targetDevice') }}</label>
                  <select class="select" v-model="ruleForm.device_id">
                    <option v-for="d in deviceOptions" :key="d.id" :value="d.id">{{ localText(d.name_en, d.name_zh) }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('targetAction') }}</label>
                  <select class="select" v-model="ruleForm.action">
                    <option value="power_on">{{ t('on') }}</option>
                    <option value="power_off">{{ t('off') }}</option>
                    <option value="brighter">+</option>
                    <option value="dimmer">−</option>
                    <option value="set">{{ t('value') }}</option>
                  </select>
                </div>
                <div class="field">
                  <label class="label">{{ t('value') }}</label>
                  <input class="input" type="number" v-model.number="ruleForm.actionValue" />
                </div>
              </div>
              <button class="btn primary block mt-12" @click="addRule" :disabled="ruleBusy">{{ ruleBusy ? t('pleaseWait') : t('addRule') }}</button>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('sensors') }}</div>
              <div class="field"><label class="label">{{ t('temperature') }} (°C)</label><input class="input" type="number" step="0.5" v-model.number="sensors.temperature" /></div>
              <div class="field"><label class="label">{{ t('humidity') }} (%)</label><input class="input" type="number" v-model.number="sensors.humidity" /></div>
              <div class="field"><label class="label">{{ t('time') }}</label><input class="input" type="time" v-model="sensors.time" /></div>
              <div class="row">
                <button class="btn" @click="loadAutomations">{{ t('applySensors') }}</button>
                <button class="btn primary" @click="evaluateRules" :disabled="evalBusy">{{ t('evaluate') }}</button>
              </div>
              <div class="small faint mt-8">{{ t('sensorHint') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 能耗 ================= -->
      <section v-if="page === 'energy'" class="fade-in">
        <div class="page-head"><h2>{{ t('energyTitle') }}</h2><p>{{ t('energySub') }}</p></div>
        <div class="grid cols-4 mb-16" v-if="energy">
          <div class="stat"><div class="k">{{ t('today') }}</div><div class="v">{{ energy.today_kwh }}</div><div class="d">{{ t('totalKwh') }}</div></div>
          <div class="stat"><div class="k">{{ t('cost') }}</div><div class="v">¥{{ energy.cost }}</div><div class="d">{{ t('price') }} ¥{{ energy.price }}/kWh</div></div>
          <div class="stat"><div class="k">{{ t('devices') }}</div><div class="v">{{ energy.by_device.length }}</div><div class="d">{{ t('byDevice') }}</div></div>
          <div class="stat"><div class="k">{{ t('week') }}</div><div class="v">{{ energy.week[6].kwh }}</div><div class="d">{{ t('totalKwh') }}</div></div>
        </div>
        <div class="energy-grid">
          <div class="card">
            <div class="card-title mb-8">{{ t('hourly') }}</div>
            <div v-html="energyChart"></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('byDevice') }}</div>
            <div class="energy-row" v-for="d in (energy ? energy.by_device : [])" :key="d.id">
              <div>{{ localText(d.name_en, d.name_zh) }}</div>
              <div class="bar"><i :style="{ width: (d.share * 100).toFixed(1) + '%' }"></i></div>
              <div class="right tiny">{{ d.kwh }} kWh</div>
            </div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('byDevice') }}</div>
              <div v-html="deviceChart"></div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('week') }}</div>
              <div v-html="weekChart"></div>
              <div class="small faint mt-8" v-if="energy">{{ localText(energy.note_en, energy.note_zh) }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
          <div v-else>
            <div class="rule-card" v-for="item in history" :key="item.id">
              <div class="between">
                <div>
                  <div class="rule-name">{{ item.text }}</div>
                  <div class="rule-if mt-8">{{ localText(item.intent_en, item.intent_zh) }} · {{ UI.fmtDate(item.created_at) }}</div>
                </div>
                <div class="row">
                  <span class="chip" v-if="item.scheduled">{{ t('scheduled') }}</span>
                  <span class="chip" v-if="item.changes.length">{{ item.changes.length }} {{ t('changes') }}</span>
                  <button class="btn sm danger" @click="deleteRecord(item)">{{ t('delete') }}</button>
                </div>
              </div>
              <div class="small muted mt-8">{{ localText(item.message_en, item.message_zh) }}</div>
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
            <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ localText(m.en, m.zh) }}</span>
          </div>
          <div class="divider"></div>
          <div class="small faint">{{ t('about') }}: {{ localText(meta.name_en, meta.name_zh) }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
        </div>
      </section>

      <!-- ================= 管理：设备 ================= -->
      <section v-if="page === 'devices' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('deviceAdmin') }}</h2><p>{{ t('deviceAdminSub') }}</p></div>
        <div class="card flush">
          <table class="table">
            <thead><tr><th>{{ t('device') }}</th><th>{{ t('room') }}</th><th>{{ t('deviceNameZh') }}</th><th>{{ t('deviceNameEn') }}</th><th>{{ t('watt') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="d in devicesAdmin" :key="d.id">
                <td class="mono small">{{ d.id }}</td>
                <td class="small faint">{{ localText(d.room_en, d.room_zh) }}</td>
                <td><input class="input" v-model="d.name_zh" style="min-width:110px" /></td>
                <td><input class="input" v-model="d.name_en" style="min-width:130px" /></td>
                <td><input class="input" type="number" v-model.number="d.watt" style="width:90px" /></td>
                <td class="right"><button class="btn sm primary" @click="saveDevice(d)">{{ t('save') }}</button></td>
              </tr>
            </tbody>
          </table>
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
