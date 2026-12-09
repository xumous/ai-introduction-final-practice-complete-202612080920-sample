// app.js —— “校园二手交易砍价助手”前端单页应用（Vue 3 全局构建，零打包）。
//
// 结构：
// 1. 双语字典 T（英文默认，可一键切换中文）；
// 2. 内置议价预设（显示器 / 自行车 / 吉他 / 出售 iPad），离线演示用；
// 3. Vue 应用：登录 / 议价工作台 / 历史 / 设置 / 管理端；
// 4. 所有请求通过 UI.request 发出，自动附带令牌并解包 {ok,data}。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navWorkspace: "Negotiation",                                               // 分组
            navBargain: "Bargain table",                                               // 议价页
            navHistory: "History",                                                     // 历史
            navAdmin: "Administration",                                                // 管理
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",           // 管理子项
            navSettings: "Settings",                                                   // 设置
            setupTitle: "Set up the deal",                                             // 设置标题
            setupSub: "Your role, the asking price, your private bottom line and your patience. The model turns them into an equilibrium price and a round-by-round strategy.",  // 说明
            role: "Your role",
            buyer: "Buyer",
            seller: "Seller",                       // 角色
            listPrice: "Asking price",
            reserve: "Your bottom line (private)",
            budget: "Budget",
            patience: "Patience (rounds)",
            condition: "Condition",  // 参数
            reserveHint: "Never shown to the counterparty",                            // 底价说明
            hideReserve: "Hide my bottom line",                                        // 隐私开关
            start: "Start negotiation",
            starting: "Starting…",                         // 按钮
            presets: "Campus presets",                                                 // 预设
            needPrice: "Asking price must be greater than 0.",                          // 校验
            needReserve: "Bottom line must be greater than 0.",                         // 校验
            table: "Bargain table",                                                    // 议价桌
            noSession: "No negotiation yet",                                            // 空
            noSessionHint: "Pick a preset or fill in the setup, then press Start negotiation.",  // 空提示
            yourOffer: "Your offer",
            offerPlaceholder: "e.g. 2100",                    // 出价
            sendOffer: "Send offer",
            sending: "Sending…",                               // 按钮
            acceptCounter: "Accept counter",
            rejectCounter: "Reject and hold",          // 还价回应
            counterOffer: "Counter-offer",                                             // 还价
            aiSaid: "Counterparty",
            youSaid: "You",                                    // 聊天角色
            newDeal: "New negotiation",                                                // 重开
            summaryBtn: "Get summary",                                                  // 总结
            model: "Bargaining model",                                                  // 模型卡
            equilibrium: "Rubinstein equilibrium",
            zopa: "Bargaining zone (ZOPA)",      // 模型项
            surplus: "Surplus",
            discount: "Your discount factor",
            share: "Buyer share",  // 模型项
            aiFloor: "Counterparty reservation (teaching only)",                        // 对手底线
            revealed: "revealed",                                                       // 展示
            plan: "Round-by-round plan",                                                // 策略表
            round: "Round",
            target: "Target price",
            note: "Why",                        // 表头
            theory: "Game theory behind the numbers",                                   // 解释
            buyerCurve: "Buyer utility curve",
            sellerCurve: "Seller utility curve",       // 曲线
            pricePath: "Offer path",                                                     // 报价轨迹
            historyTable: "Offer history",                                               // 报价表
            side: "Side",
            price: "Price",
            accepted: "Accepted",                          // 表头
            summaryTitle: "Negotiation summary",                                         // 总结
            deal: "Deal",
            breakdown: "No deal",
            open: "In progress",                     // 状态
            dealPrice: "Deal price",
            rounds: "Rounds",
            buyerU: "Buyer utility",
            sellerU: "Seller utility",  // 字段
            buyerShare: "Buyer surplus share",
            sellerShare: "Seller surplus share",       // 份额
            deviation: "Deviation from equilibrium",                                      // 偏离
            exportReport: "Export report (JSON)",                                         // 导出
            blocked: "Blocked: that price breaks your own bottom line",                   // 越界提示
            historyTitle: "History",
            historySub: "Finished negotiations stored locally for this account.",  // 历史
            noHistory: "Nothing here yet.",                                                // 空
            delete: "Delete",                                                              // 删除
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",  // 设置
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated.",  // 改密
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",  // 偏好
            feedback: "Feedback",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",  // 反馈
            methodTitle: "AI methods used",
            about: "About this build",                       // 关于
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",  // 用户
            createUser: "Create user",
            displayName: "Display name",
            roleLabel: "Role",
            adminRole: "Administrator",
            userRole: "User",  // 字段
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",  // 操作
            userCreated: "User created",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",  // 审计
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detailCol: "Detail",
            noAudit: "No events.",  // 审计表
            adminStats: "Analytics",
            adminStatsSub: "Usage, accounts and recent activity.",  // 统计
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",  // 统计卡
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",  // 登录
            authTitle: "Negotiate with game theory, not with nerves.",                       // 登录页
            authSub: "Rubinstein bargaining gives you the equilibrium price, Monte Carlo search picks the counter-offer, and a utility curve shows who really wins.",  // 说明
            authPoint1: "Rubinstein equilibrium share",
            authPoint2: "MCTS counter-offers",
            authPoint3: "Utility curves for both sides",  // 卖点
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",           // 字段
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 演示
            haveAccount: "Already have an account?",
            noAccount: "New here?",                   // 切换
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",  // 状态
            welcomeUser: "Signed in as",
            guestNote: "Sign in to keep your negotiation history",  // 顶栏
            saved: "Saved",
            deleted: "Deleted",
            roundShort: "R",                               // 短标签
            sample1: "Monitor",
            sample2: "Bicycle",
            sample3: "Guitar",
            sample4: "Selling iPad",  // 预设名
            messageOpen: "Counterparty opens the negotiation.",                                  // 提示
            noPending: "No counter-offer to respond to yet.",                                     // 提示
            offerTooLow: "Enter an offer greater than 0.",                                        // 校验
            theoryHidden: "Figures are hidden while the negotiation is running - click to reveal.",  // 隐私
            privacyOn: "Bottom line hidden",
            privacyOff: "Bottom line visible",                   // 隐私状态
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navWorkspace: "议价",                                                       // 分组
            navBargain: "议价桌",                                                        // 议价
            navHistory: "历史记录",                                                      // 历史
            navAdmin: "管理",                                                            // 管理
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",               // 管理子项
            navSettings: "设置",                                                         // 设置
            setupTitle: "设置这次议价",                                                   // 标题
            setupSub: "你的角色、标价、私有底价与耐心，模型会把它们换算成均衡价与逐轮策略。",      // 说明
            role: "你的角色",
            buyer: "买家",
            seller: "卖家",                               // 角色
            listPrice: "标价",
            reserve: "你的底价（隐私）",
            budget: "预算",
            patience: "耐心（轮数）",
            condition: "成色",  // 参数
            reserveHint: "不会展示给对手",                                                 // 说明
            hideReserve: "隐藏我的底价",                                                   // 隐私
            start: "开始议价",
            starting: "初始化中…",                                       // 按钮
            presets: "校园常见场景",                                                       // 预设
            needPrice: "标价必须大于 0。",                                                  // 校验
            needReserve: "底价必须大于 0。",                                                // 校验
            table: "议价桌",                                                              // 议价桌
            noSession: "还没有开始议价",                                                    // 空
            noSessionHint: "选一个预设或填写参数，然后点“开始议价”。",                          // 空提示
            yourOffer: "你的出价",
            offerPlaceholder: "例如 2100",                           // 出价
            sendOffer: "提交出价",
            sending: "提交中…",                                       // 按钮
            acceptCounter: "接受还价",
            rejectCounter: "拒绝并守住",                          // 还价
            counterOffer: "还价",                                                          // 还价
            aiSaid: "对手",
            youSaid: "你",                                                 // 聊天角色
            newDeal: "重新议价",                                                            // 重开
            summaryBtn: "查看总结",                                                         // 总结
            model: "议价模型",                                                              // 模型卡
            equilibrium: "鲁宾斯坦均衡价",
            zopa: "议价区间（ZOPA）",                          // 模型项
            surplus: "剩余",
            discount: "你的贴现因子",
            share: "买家份额",                      // 模型项
            aiFloor: "对手底价（仅教学展示）",                                                // 对手底线
            revealed: "已揭示",                                                             // 展示
            plan: "逐轮报价策略",                                                            // 策略
            round: "轮次",
            target: "目标价",
            note: "理由",                                   // 表头
            theory: "数字背后的博弈论",                                                       // 解释
            buyerCurve: "买家效用曲线",
            sellerCurve: "卖家效用曲线",                           // 曲线
            pricePath: "报价轨迹",                                                           // 轨迹
            historyTable: "报价记录",                                                        // 报价表
            side: "一方",
            price: "价格",
            accepted: "成交",                                   // 表头
            summaryTitle: "议价总结",                                                        // 总结
            deal: "已成交",
            breakdown: "已谈崩",
            open: "进行中",                              // 状态
            dealPrice: "成交价",
            rounds: "轮数",
            buyerU: "买家效用",
            sellerU: "卖家效用",       // 字段
            buyerShare: "买家剩余占比",
            sellerShare: "卖家剩余占比",                            // 份额
            deviation: "相对均衡价偏离",                                                       // 偏离
            exportReport: "导出报告（JSON）",                                                  // 导出
            blocked: "已拦截：该价格会突破你自己的底价",                                        // 越界
            historyTitle: "历史记录",
            historySub: "结束的议价都保存在当前账号下（本地数据库）。",  // 历史
            noHistory: "暂无记录。",                                                          // 空
            delete: "删除",                                                                  // 删除
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",                        // 设置
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新。",  // 改密
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",  // 偏好
            feedback: "体验反馈",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",  // 反馈
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",                                  // 关于
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",  // 用户
            createUser: "新建用户",
            displayName: "显示名",
            roleLabel: "角色",
            adminRole: "管理员",
            userRole: "普通用户",  // 字段
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",  // 操作
            userCreated: "用户已创建",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",  // 审计
            exportCsv: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detailCol: "详情",
            noAudit: "暂无事件。",  // 表头
            adminStats: "数据统计",
            adminStatsSub: "使用情况、账号与近期活跃度。",                  // 统计
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",  // 统计卡
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",  // 登录
            authTitle: "用博弈论议价，而不是靠紧张。",                                          // 标题
            authSub: "鲁宾斯坦模型给出均衡价，蒙特卡罗搜索选出还价，效用曲线告诉你到底谁赚了。",   // 说明
            authPoint1: "鲁宾斯坦均衡份额",
            authPoint2: "MCTS 自动还价",
            authPoint3: "双方效用曲线",  // 卖点
            username: "用户名",
            password: "密码",
            pleaseWait: "请稍候…",                        // 字段
            demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 演示
            haveAccount: "已有账号？",
            noAccount: "第一次来？",                                  // 切换
            offline: "离线 · 本地计算",
            online: "在线",
            port: "端口",
            signOut: "退出",           // 状态
            welcomeUser: "当前登录",
            guestNote: "登录后可保存议价历史",                            // 顶栏
            saved: "已保存",
            deleted: "已删除",
            roundShort: "轮",                               // 短标签
            sample1: "显示器",
            sample2: "自行车",
            sample3: "吉他",
            sample4: "出售 iPad",          // 预设
            messageOpen: "对手先开口了。",                                                       // 提示
            noPending: "当前没有等待回应的还价。",                                                // 提示
            offerTooLow: "请输入大于 0 的出价。",                                                // 校验
            theoryHidden: "议价进行中隐藏关键数字——点击可临时查看。",                              // 隐私
            privacyOn: "底价已隐藏",
            privacyOff: "底价可见",                                      // 状态
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 内置预设
    const PRESETS = [
        {
            name_en: "Monitor", name_zh: "显示器",                                     // 名称
            role: "buyer", list_price: 1200, reserve: 900, budget: 1000,              // 买家参数
            patience: 6, condition: "good",                                           // 耐心与成色
            note_en: "A used 27-inch monitor listed at 1200; you would pay at most 900.",
            note_zh: "二手 27 寸显示器，标价 1200，你最多愿意出 900。",
        },
        {
            name_en: "Bicycle", name_zh: "自行车",                                     // 名称
            role: "buyer", list_price: 800, reserve: 560, budget: 600,                // 参数
            patience: 4, condition: "fair",                                           // 耐心与成色
            note_en: "A campus bike with visible wear; your ceiling is 560.",
            note_zh: "校园代步自行车，有明显使用痕迹，你的上限是 560。",
        },
        {
            name_en: "Guitar", name_zh: "吉他",                                        // 名称
            role: "buyer", list_price: 1500, reserve: 1150, budget: 1200,             // 参数
            patience: 8, condition: "like_new",                                       // 耐心与成色
            note_en: "A like-new acoustic guitar; you are patient and can wait.",
            note_zh: "几乎全新的民谣吉他，你很有耐心，可以慢慢磨。",
        },
        {
            name_en: "Selling iPad", name_zh: "出售 iPad",                              // 名称
            role: "seller", list_price: 2500, reserve: 1900, budget: 0,                // 卖家参数
            patience: 6, condition: "like_new",                                        // 耐心与成色
            note_en: "You are the seller: an iPad listed at 2500, your floor is 1900.",
            note_zh: "你是卖家：iPad 标价 2500，你的底线是 1900。",
        },
    ];                                                                             // 预设结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Bargain Assistant",
                name_zh: "校园二手交易砍价助手",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17855,
                version: "1.0.0",
                accent: "#0d9488",
                accent2: "#f43f5e"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 用户
            const page = ref("bargain");                                                // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证中

            // ---------------- 议价状态
            const setup = reactive({
                role: "buyer",
                list_price: 1200,
                reserve: 900,
                budget: 1000,
                patience: 6,
                condition: "good"
            });  // 设置
            const hideReserve = ref(false);                                             // 隐私开关
            const session = ref(null);                                                  // 会话视图
            const model = ref(null);                                                    // 模型数据
            const curves = ref(null);                                                   // 效用曲线
            const theory = ref([]);                                                     // 博弈论解释
            const warnings = ref([]);                                                   // 预警
            const messages = ref([]);                                                   // 聊天消息
            const offerInput = ref(null);                                               // 出价输入
            const pendingCounter = ref(null);                                           // 待回应的还价
            const busy = ref(false);                                                    // 请求中
            const formError = ref("");                                                  // 校验错误
            const summary = ref(null);                                                  // 总结
            const buyerChart = ref("");                                                 // 买家效用曲线 SVG
            const sellerChart = ref("");                                                // 卖家效用曲线 SVG
            const pathChart = ref("");                                                  // 报价轨迹 SVG
            const chatBox = ref(null);                                                  // 聊天容器
            const presetIndex = ref(-1);                                                // 选中的预设

            // ---------------- 历史 / 设置 / 管理
            const history = ref([]);                                                    // 历史
            const users = ref([]);                                                      // 用户
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一
                return lang.value === "zh" ? zh : en;                                     // 按语言
            };
            const isAdmin = computed(function () {                                      // 管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    bargain: "table",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "table");                                      // 取翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{
                    label: t("navWorkspace"), items: [
                        {id: "bargain", icon: "⇄", key: "navBargain"},                        // 议价
                        {id: "history", icon: "◷", key: "navHistory"},                        // 历史
                    ]
                }];
                if (isAdmin.value) {                                                       // 管理员
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                          // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                          // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                          // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                             // 返回
            });
            const reserveDisplay = computed(function () {                                // 底价显示（隐私开关）
                if (!session.value) {
                    return "-";
                }                                        // 无会话
                if (hideReserve.value) {
                    return "••••";
                }                                  // 隐藏
                return UI.fmt(session.value.reserve, 2);                                   // 正常显示
            });
            const statusLabel = computed(function () {                                   // 状态标签
                if (!session.value) {
                    return t("open");
                }                                  // 无会话
                if (session.value.status === "deal") {
                    return t("deal");
                }                 // 成交
                if (session.value.status === "breakdown") {
                    return t("breakdown");
                }       // 破裂
                return t("open");                                                          // 进行中
            });

            // ---------------- 通用方法
            function toggleLang() {                                                      // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 lang
                rebuildCharts();                                                           // 图表标签也要换语言
            }

            function toggleTheme() {                                                     // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                    // 取反
                UI.setTheme(theme.value);                                                   // 应用
            }

            function go(target) {                                                        // 切页
                page.value = target;                                                       // 设置
                if (target === "history") {
                    loadHistory();
                }                                // 历史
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
            }                         // 头像
            function lines(text) {
                return String(text || "").split("\n");
            }                // 按行拆分
            function conditionName(id) {                                                  // 成色显示名
                const map = {
                    new: ["Brand new", "全新"],
                    like_new: ["Like new", "几乎全新"],
                    good: ["Good", "成色良好"],
                    fair: ["Fair", "有明显使用痕迹"],
                    poor: ["Poor", "成色较差"]
                };  // 映射
                const pair = map[id] || [id, id];                                           // 默认
                return lang.value === "zh" ? pair[1] : pair[0];                            // 按语言
            }

            function scrollChat() {                                                       // 聊天滚到底
                nextTick(function () {                                                      // 等 DOM
                    if (chatBox.value) {
                        chatBox.value.scrollTop = chatBox.value.scrollHeight;
                    }  // 设置滚动
                });
            }

            // ---------------- 图表
            function rebuildCharts() {                                                    // 重建三个图表
                if (!curves.value) {
                    return;
                }                                              // 没有数据
                const labels = curves.value.prices.map(function (p) {
                    return String(p);
                });  // x 轴标签
                buyerChart.value = UI.lineChart(curves.value.buyer, {
                    width: 520,
                    height: 190,
                    labels: labels,
                    decimals: 2
                });  // 买家效用
                sellerChart.value = UI.lineChart(curves.value.seller, {
                    width: 520,
                    height: 190,
                    labels: labels,
                    decimals: 2
                });  // 卖家效用
                const tracked = (session.value && session.value.history ? session.value.history : []).map(function (h) {
                    return h.price;
                });  // 报价序列
                const pathLabels = tracked.map(function (p, i) {
                    return localText("R", "第") + (i + 1);
                });  // 轮次标签
                pathChart.value = UI.lineChart(tracked.length ? tracked : [0], {
                    width: 620,
                    height: 200,
                    labels: pathLabels
                });  // 报价轨迹
            }

            // ---------------- 认证
            async function submitAuth() {                                                 // 登录 / 注册
                if (!authForm.username.trim() || !authForm.password) {                       // 校验
                    UI.toast(t("username") + " / " + t("password"), "warn");                   // 提示
                    return;                                                                   // 结束
                }
                authBusy.value = true;                                                       // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                       // 登录体
                        ? {username: authForm.username, password: authForm.password}              // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                       // 请求
                    UI.setToken(data.token);                                                      // 保存令牌
                    await afterLogin(data.user);                                                  // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    authBusy.value = false;
                }  // 收尾
            }

            async function afterLogin(userData) {                                            // 登录后
                user.value = userData;                                                         // 用户
                page.value = "bargain";                                                        // 回议价页
                await loadHistory();                                                           // 历史
            }

            async function logout() {                                                        // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                               // 清令牌
                user.value = null;                                                             // 清用户
                session.value = null;                                                          // 清会话
                messages.value = [];                                                           // 清聊天
                summary.value = null;                                                          // 清总结
                page.value = "bargain";                                                        // 回首页
            }

            function handleUnauthorized() {                                                   // 401
                user.value = null;                                                              // 回登录
                UI.toast(t("pleaseWait"), "warn");                                               // 提示
            }

            // ---------------- 议价
            function loadPreset(index) {                                                      // 载入预设
                const preset = PRESETS[index];                                                  // 取预设
                presetIndex.value = index;                                                      // 记录
                setup.role = preset.role;                                                       // 角色
                setup.list_price = preset.list_price;                                           // 标价
                setup.reserve = preset.reserve;                                                 // 底价
                setup.budget = preset.budget;                                                   // 预算
                setup.patience = preset.patience;                                               // 耐心
                setup.condition = preset.condition;                                             // 成色
                UI.toast(localText(preset.note_en, preset.note_zh), "ok");                       // 提示场景
            }

            function pushMessage(role, text, extra) {                                          // 追加一条聊天消息
                const message = {role: role, text: text};                                      // 基础字段
                if (extra) {
                    Object.keys(extra).forEach(function (k) {
                        message[k] = extra[k];
                    });
                }  // 合并附加字段
                messages.value.push(message);                                                    // 入列
                scrollChat();                                                                    // 滚动
            }

            async function startNegotiation() {                                                // 开始议价
                formError.value = "";                                                            // 清错误
                if (!setup.list_price || setup.list_price <= 0) {
                    formError.value = t("needPrice");
                    return;
                }  // 校验标价
                if (!setup.reserve || setup.reserve <= 0) {
                    formError.value = t("needReserve");
                    return;
                }      // 校验底价
                busy.value = true;                                                                // 忙碌
                try {
                    const data = await UI.post("/api/engine/session", {                              // 请求
                        role: setup.role, list_price: setup.list_price, reserve: setup.reserve,         // 基础参数
                        budget: setup.budget, patience: setup.patience, condition: setup.condition,      // 其余参数
                    });
                    session.value = data.session;                                                    // 会话
                    model.value = data.model;                                                        // 模型
                    curves.value = data.curves;                                                      // 曲线数据
                    theory.value = data.theory;                                                      // 解释
                    warnings.value = data.warnings || [];                                            // 预警
                    summary.value = null;                                                            // 清总结
                    pendingCounter.value = null;                                                     // 清还价
                    messages.value = [];                                                             // 清聊天
                    pushMessage("ai", localText(data.opening_en, data.opening_zh));                   // 开场白
                    rebuildCharts();                                                                 // 画图
                    UI.toast(t("saved"), "ok");                                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    busy.value = false;
                }        // 收尾
            }

            async function sendOffer() {                                                         // 提交出价
                if (!session.value) {
                    return;
                }                                                    // 无会话
                const price = Number(offerInput.value);                                            // 转数字
                if (!price || price <= 0) {
                    UI.toast(t("offerTooLow"), "warn");
                    return;
                }            // 校验
                busy.value = true;                                                                  // 忙碌
                pushMessage("user", UI.fmt(price, 2));                                              // 记录用户出价
                try {
                    const data = await UI.post("/api/engine/offer", {session_id: session.value.id, price: price});  // 请求
                    session.value = data.session;                                                     // 更新会话
                    offerInput.value = null;                                                          // 清输入
                    if (data.blocked) {                                                               // 突破自己底价，被拦截
                        UI.toast(localText(data.warning_en, data.warning_zh), "error");                  // 提示
                        pushMessage("system", localText(data.warning_en, data.warning_zh));              // 系统消息
                        pendingCounter.value = null;                                                    // 不产生待回应还价
                    } else if (data.accepted) {                                                       // 成交
                        pushMessage("ai", localText(data.reason_en, data.reason_zh), {
                            accepted: true,
                            price: data.price
                        });  // 消息
                        pendingCounter.value = null;                                                    // 清还价
                        await loadSummary();                                                            // 拉总结
                    } else {                                                                          // 拒绝并还价
                        pendingCounter.value = data.session.status === "open" ? data.counter : null;     // 只有仍进行中才可回应
                        pushMessage("ai", localText(data.reason_en, data.reason_zh), {
                            counter: data.counter,
                            accepted: false,
                            analysis: localText(data.analysis_en, data.analysis_zh),
                        });
                        if (data.session.status === "breakdown") {
                            await loadSummary();
                        }               // 谈崩也拉总结
                    }
                    rebuildCharts();                                                                  // 重画轨迹
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    busy.value = false;
                }         // 收尾
            }

            async function acceptCounter() {                                                      // 接受还价
                if (!session.value || !pendingCounter.value) {
                    UI.toast(t("noPending"), "warn");
                    return;
                }  // 校验
                busy.value = true;                                                                  // 忙碌
                try {
                    const data = await UI.post("/api/engine/respond", {session_id: session.value.id, action: "accept"});  // 请求
                    session.value = data.session;                                                     // 更新
                    if (data.blocked) {                                                               // 被底价保护拦截
                        UI.toast(localText(data.warning_en, data.warning_zh), "error");                  // 提示
                        pushMessage("system", localText(data.warning_en, data.warning_zh));              // 系统消息
                    } else if (data.accepted) {                                                       // 成交
                        pushMessage("ai", localText(data.reason_en, data.reason_zh), {
                            accepted: true,
                            price: data.price
                        });  // 消息
                        pendingCounter.value = null;                                                    // 清还价
                        await loadSummary();                                                            // 总结
                    }
                    rebuildCharts();                                                                  // 重画
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    busy.value = false;
                }         // 收尾
            }

            async function rejectCounter() {                                                      // 拒绝还价
                if (!session.value || !pendingCounter.value) {
                    UI.toast(t("noPending"), "warn");
                    return;
                }  // 校验
                busy.value = true;                                                                  // 忙碌
                try {
                    const data = await UI.post("/api/engine/respond", {session_id: session.value.id, action: "reject"});  // 请求
                    session.value = data.session;                                                     // 更新
                    pendingCounter.value = null;                                                      // 清还价
                    pushMessage("system", localText(data.reason_en, data.reason_zh));                  // 系统建议
                    if (data.suggestion) {
                        offerInput.value = data.suggestion;
                    }                        // 预填建议价
                    if (data.session.status === "breakdown") {
                        await loadSummary();
                    }                   // 谈崩
                    rebuildCharts();                                                                   // 重画
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    busy.value = false;
                }          // 收尾
            }

            async function loadSummary() {                                                        // 拉取总结
                if (!session.value) {
                    return;
                }                                                     // 无会话
                try {
                    const data = await UI.get("/api/engine/summary?session_id=" + encodeURIComponent(session.value.id));  // 请求
                    summary.value = data;                                                             // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                        // 错误
            }

            function resetDeal() {                                                                // 重新开始
                session.value = null;                                                               // 清会话
                model.value = null;                                                                 // 清模型
                curves.value = null;                                                                // 清曲线
                theory.value = [];                                                                  // 清解释
                warnings.value = [];                                                                // 清预警
                messages.value = [];                                                                // 清聊天
                summary.value = null;                                                               // 清总结
                pendingCounter.value = null;                                                        // 清还价
                offerInput.value = null;                                                            // 清输入
                buyerChart.value = "";                                                              // 清图
                sellerChart.value = "";                                                             // 清图
                pathChart.value = "";                                                               // 清图
                presetIndex.value = -1;                                                             // 取消预设
            }

            function exportReport() {                                                             // 导出报告
                if (!session.value) {
                    return;
                }                                                     // 无会话
                UI.download("bargain-report.json", JSON.stringify({
                    session: session.value, model: model.value, summary: summary.value, messages: messages.value,
                }, null, 2), "application/json");                                                    // 下载
            }

            // ---------------- 历史
            async function loadHistory() {                                                        // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                                  // 请求
                    history.value = data.history || [];                                                // 保存
                } catch (e) { /* 游客静默 */
                }
            }

            async function deleteRecord(item) {                                                    // 删除历史
                const ok = await UI.confirm(t("delete"), localText(item.verdict_en, item.verdict_zh));  // 确认
                if (!ok) {
                    return;
                }                                                                  // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                            // 删除
                    history.value = history.value.filter(function (h) {
                        return h.id !== item.id;
                    });      // 本地移除
                    UI.toast(t("deleted"), "ok");                                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                          // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                                       // 改密
                if (pwdForm.new_password.length < 6) {
                    UI.toast(t("newPassword"), "warn");
                    return;
                }     // 校验
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                           // 请求
                    UI.setToken(data.token);                                                             // 更新令牌
                    pwdForm.old_password = "";                                                           // 清空
                    pwdForm.new_password = "";                                                           // 清空
                    UI.toast(t("passwordUpdated"), "ok");                                                 // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                           // 错误
            }

            async function submitFeedback() {                                                        // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                                  // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                             // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                              // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                        // 请求
                    users.value = data.users;                                                             // 用户
                    userStats.value = data.stats;                                                          // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                            // 错误
            }

            async function createUser() {                                                              // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};           // 暂存
                const id = await UI.modal({
                    title: t("createUser"),                                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("roleLabel") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                                  // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {         // 确认
                                payload.username = box.querySelector("#cu-name").value;                             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;                             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;                       // 显示名
                                payload.role = box.querySelector("#cu-role").value;                                 // 角色
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                              // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                             // 请求
                    UI.toast(t("userCreated"), "ok");                                                       // 提示
                    await loadUsers();                                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                             // 错误
            }

            async function toggleActive(account) {                                                      // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + account.id, {active: !account.active});            // 请求
                    await loadUsers();                                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                               // 错误
            }

            async function resetUserPassword(account) {                                                  // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                          // 输入
                if (!value) {
                    return;
                }                                                                     // 取消
                try {
                    await UI.post("/api/admin/users/" + account.id + "/reset", {password: value});           // 请求
                    UI.toast(t("saved"), "ok");                                                               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                               // 错误
            }

            async function deleteUser(account) {                                                          // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                            // 确认
                if (!ok) {
                    return;
                }                                                                         // 取消
                try {
                    await UI.del("/api/admin/users/" + account.id);                                            // 请求
                    await loadUsers();                                                                          // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                 // 错误
            }

            async function loadAudit() {                                                                   // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                              // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                    // 错误
            }

            async function exportAudit() {                                                                  // 导出审计
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                                              // 二进制
                    const url = URL.createObjectURL(blob);                                                       // 临时地址
                    const a = document.createElement("a");                                                       // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                                            // 触发
                    URL.revokeObjectURL(url);                                                                     // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                   // 错误
            }

            async function loadStats() {                                                                     // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                                          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                      // 错误
            }

            function actionBars() {                                                                           // 动作分布
                if (!stats.value) {
                    return "";
                }                                                                // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                                          // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                                      // 挂载
                UI.onUnauthorized = handleUnauthorized;                                                          // 401 回调
                UI.setTheme(theme.value);                                                                        // 主题
                document.documentElement.setAttribute("lang", lang.value);                                        // 语言
                try {
                    const m = await UI.get("/api/meta");                                                           // 元信息
                    meta.value = m;                                                                                // 保存
                    document.title = localText(m.name_en, m.name_zh);                                               // 标题
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent", m.accent);
                    }              // 主色
                    if (m.accent2) {
                        document.documentElement.style.setProperty("--accent-2", m.accent2);
                    }           // 辅色
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                    }  // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                                             // 已有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                     // 校验
                        await afterLogin(me.user);                                                                    // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                                                // 清掉
                }
            });

            function hexToSoft(hex) {                                                                           // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                                                    // 匹配
                if (!m) {
                    return "rgba(13,148,136,0.14)";
                }                                                        // 默认青
                const n = parseInt(m[1], 16);                                                                      // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                                        // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                                                 // 返回
            }

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,                                // 基础
                setup, hideReserve, session, model, curves, theory, warnings, messages, offerInput,                 // 议价
                pendingCounter, busy, formError, summary, buyerChart, sellerChart, pathChart, chatBox, presetIndex,  // 议价
                history, users, userStats, audit, stats, pwdForm, feedback,                                          // 历史 / 管理
                isAdmin, pageTitle, navGroups, reserveDisplay, statusLabel,                                          // 计算属性
                toggleLang, toggleTheme, go, initials, lines, conditionName, localText, scrollChat,                  // 工具
                loadPreset, submitAuth, logout, startNegotiation, sendOffer, acceptCounter, rejectCounter,            // 议价操作
                loadSummary, resetDeal, exportReport,                                                                // 议价操作
                loadHistory, deleteRecord,                                                                            // 历史
                updatePassword, submitFeedback,                                                                       // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,                                   // 用户
                loadAudit, exportAudit, loadStats, actionBars, presets: PRESETS,                                      // 审计 / 统计
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">BA</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 25</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('equilibrium') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('counterOffer') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('buyerCurve') }} / {{ t('sellerCurve') }}</span></div></div>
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
      <div class="brand-mark">BA</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 25 · Negotiation</div>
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
      <!-- ================= 议价桌 ================= -->
      <section v-if="page === 'bargain'" class="fade-in">
        <div class="page-head"><h2>{{ t('setupTitle') }}</h2><p>{{ t('setupSub') }}</p></div>

        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:150px">
              <label class="label">{{ t('role') }}</label>
              <div class="seg">
                <button :class="{ on: setup.role === 'buyer' }" @click="setup.role = 'buyer'">{{ t('buyer') }}</button>
                <button :class="{ on: setup.role === 'seller' }" @click="setup.role = 'seller'">{{ t('seller') }}</button>
              </div>
            </div>
            <div class="field" style="margin:0;width:130px">
              <label class="label">{{ t('listPrice') }}</label>
              <input class="input" type="number" min="1" v-model.number="setup.list_price" />
            </div>
            <div class="field" style="margin:0;width:150px">
              <label class="label">{{ t('reserve') }}</label>
              <input class="input" type="number" min="1" v-model.number="setup.reserve" />
              <div class="tiny faint">{{ t('reserveHint') }}</div>
            </div>
            <div class="field" style="margin:0;width:120px">
              <label class="label">{{ t('budget') }}</label>
              <input class="input" type="number" min="0" v-model.number="setup.budget" />
            </div>
            <div class="field" style="margin:0;width:150px">
              <label class="label">{{ t('patience') }} · {{ setup.patience }}</label>
              <input class="range" type="range" min="1" max="12" v-model.number="setup.patience" />
            </div>
            <div class="field" style="margin:0;width:140px">
              <label class="label">{{ t('condition') }}</label>
              <select class="select" v-model="setup.condition">
                <option value="new">{{ conditionName('new') }}</option>
                <option value="like_new">{{ conditionName('like_new') }}</option>
                <option value="good">{{ conditionName('good') }}</option>
                <option value="fair">{{ conditionName('fair') }}</option>
                <option value="poor">{{ conditionName('poor') }}</option>
              </select>
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="startNegotiation" :disabled="busy">{{ busy ? t('starting') : t('start') }}</button>
          </div>
          <div class="row wrap mt-8">
            <span class="tiny faint">{{ t('presets') }}:</span>
            <button class="sample" v-for="(p, i) in presets" :key="i" :class="{ on: presetIndex === i }" @click="loadPreset(i)">
              {{ lang === 'zh' ? p.name_zh : p.name_en }}
            </button>
            <label class="check-inline">
              <input type="checkbox" v-model="hideReserve" /> {{ t('hideReserve') }}
            </label>
          </div>
          <div class="field-error" v-if="formError">{{ formError }}</div>
        </div>

        <div class="bargain-grid">
          <div class="card" style="display:flex;flex-direction:column">
            <div class="card-head">
              <div class="card-title">{{ t('table') }}</div>
              <div class="spacer"></div>
              <span class="chip" :class="session && session.status === 'deal' ? 'ok' : (session && session.status === 'breakdown' ? 'danger' : '')">{{ statusLabel }}</span>
              <button class="btn sm ghost" v-if="session" @click="resetDeal">{{ t('newDeal') }}</button>
            </div>
            <div class="empty" v-if="!session">
              <div class="big">⇄</div>
              <div class="bold">{{ t('noSession') }}</div>
              <div class="small">{{ t('noSessionHint') }}</div>
            </div>
            <template v-else>
              <div class="chat" ref="chatBox">
                <div class="msg" v-for="(m, i) in messages" :key="i" :class="m.role === 'user' ? 'user' : (m.role === 'system' ? 'assistant' : 'assistant')">
                  <div class="avatar">{{ m.role === 'user' ? initials(user.display_name) : (m.role === 'system' ? '!' : 'AI') }}</div>
                  <div class="bubble" :class="{ sys: m.role === 'system' }">
                    <p v-for="(ln, j) in lines(m.text)" :key="j">{{ ln }}</p>
                    <div class="row wrap mt-8" v-if="m.counter">
                      <span class="chip accent">{{ t('counterOffer') }} {{ UI.fmt(m.counter, 2) }}</span>
                      <span class="chip" v-if="m.analysis" style="white-space:normal">{{ m.analysis }}</span>
                    </div>
                    <div class="row wrap mt-8" v-if="m.accepted">
                      <span class="chip ok">{{ t('deal') }} {{ UI.fmt(m.price, 2) }}</span>
                    </div>
                  </div>
                </div>
                <div class="msg assistant" v-if="busy">
                  <div class="avatar">AI</div>
                  <div class="bubble"><span class="typing"><i></i><i></i><i></i></span></div>
                </div>
              </div>
              <div class="composer" v-if="session.status === 'open'">
                <input class="input" type="number" min="1" v-model.number="offerInput" :placeholder="t('offerPlaceholder')" @keydown.enter.prevent="sendOffer" />
                <button class="btn primary" @click="sendOffer" :disabled="busy">{{ busy ? t('sending') : t('sendOffer') }}</button>
              </div>
              <div class="row wrap mt-8" v-if="pendingCounter && session.status === 'open'">
                <span class="chip accent">{{ t('counterOffer') }} {{ UI.fmt(pendingCounter, 2) }}</span>
                <button class="btn sm" @click="acceptCounter">{{ t('acceptCounter') }}</button>
                <button class="btn sm ghost" @click="rejectCounter">{{ t('rejectCounter') }}</button>
              </div>
              <div class="row wrap mt-12">
                <button class="btn ghost" @click="loadSummary">{{ t('summaryBtn') }}</button>
                <button class="btn ghost" @click="exportReport">{{ t('exportReport') }}</button>
              </div>
            </template>
          </div>

          <div class="col" style="gap:16px">
            <div class="card" v-if="model">
              <div class="card-title mb-8">{{ t('model') }}</div>
              <div class="kv">
                <dt>{{ t('equilibrium') }}</dt><dd class="mono">{{ model.equilibrium === null ? '-' : UI.fmt(model.equilibrium, 2) }}</dd>
                <dt>{{ t('zopa') }}</dt><dd class="mono">{{ UI.fmt(model.buyer_max, 2) }} − {{ UI.fmt(model.seller_min, 2) }} = {{ UI.fmt(model.surplus, 2) }}</dd>
                <dt>{{ t('surplus') }}</dt><dd class="mono">{{ UI.fmt(model.surplus, 2) }}</dd>
                <dt>{{ t('discount') }}</dt><dd class="mono">{{ model.delta_human }}</dd>
                <dt>{{ t('share') }}</dt><dd class="mono">{{ UI.pct(model.share_buyer) }}</dd>
                <dt>{{ t('reserve') }}</dt><dd class="mono">{{ reserveDisplay }}</dd>
                <dt>{{ t('aiFloor') }}</dt><dd class="mono">{{ model.ai_reserve === undefined ? t('revealed') : UI.fmt(model.ai_reserve, 2) }}</dd>
              </div>
              <div class="tiny faint mt-8">{{ t('theoryHidden') }}</div>
            </div>
            <div class="card" v-if="model && model.plan && model.plan.length">
              <div class="card-title mb-8">{{ t('plan') }}</div>
              <table class="table compact">
                <thead><tr><th>{{ t('round') }}</th><th>{{ t('target') }}</th></tr></thead>
                <tbody>
                  <tr v-for="p in model.plan" :key="p.round">
                    <td class="mono">{{ p.round }}</td>
                    <td class="mono">{{ UI.fmt(p.price, 2) }}</td>
                  </tr>
                </tbody>
              </table>
              <div class="tiny faint mt-8">{{ lang === 'zh' ? model.plan[0].note_zh : model.plan[0].note_en }}</div>
            </div>
          </div>
        </div>

        <div class="grid cols-2 mt-16" v-if="curves">
          <div class="card">
            <div class="card-title mb-8">{{ t('buyerCurve') }}</div>
            <div v-html="buyerChart"></div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('sellerCurve') }}</div>
            <div v-html="sellerChart"></div>
          </div>
        </div>

        <div class="card mt-16" v-if="curves">
          <div class="card-title mb-8">{{ t('pricePath') }}</div>
          <div v-html="pathChart"></div>
          <div class="divider"></div>
          <div class="card-title mb-8">{{ t('historyTable') }}</div>
          <table class="table compact">
            <thead><tr><th>{{ t('round') }}</th><th>{{ t('side') }}</th><th>{{ t('price') }}</th><th>{{ t('accepted') }}</th></tr></thead>
            <tbody>
              <tr v-for="(h, i) in (session ? session.history : [])" :key="i">
                <td class="mono">{{ h.round }}</td>
                <td>{{ h.side === 'human' ? t('youSaid') : t('aiSaid') }}</td>
                <td class="mono">{{ UI.fmt(h.price, 2) }}</td>
                <td>{{ h.accepted ? '✓' : '—' }}</td>
              </tr>
              <tr v-if="!session || !session.history.length"><td colspan="4" class="center faint" style="padding:20px">{{ t('noSession') }}</td></tr>
            </tbody>
          </table>
        </div>

        <div class="card mt-16" v-if="theory.length">
          <div class="card-title mb-8">{{ t('theory') }}</div>
          <div class="note" v-for="(n, i) in theory" :key="i">{{ lang === 'zh' ? n.zh : n.en }}</div>
          <div class="tag-list mt-8" v-if="warnings.length">
            <span class="chip danger" v-for="(w, i) in warnings" :key="i">{{ lang === 'zh' ? w.zh : w.en }}</span>
          </div>
        </div>

        <div class="card mt-16" v-if="summary">
          <div class="card-head">
            <div class="card-title">{{ t('summaryTitle') }}</div>
            <div class="spacer"></div>
            <span class="chip" :class="summary.status === 'deal' ? 'ok' : 'danger'">{{ summary.status === 'deal' ? t('deal') : t('breakdown') }}</span>
            <button class="btn sm ghost" @click="exportReport">{{ t('exportReport') }}</button>
          </div>
          <div class="row" style="gap:16px;align-items:center">
            <div class="ring" v-html="UI.donut(summary.status === 'deal' ? summary.buyer_utility : 0, { size: 100, stroke: 10, color: 'var(--accent)' })"></div>
            <div style="flex:1;min-width:0">
              <h3 style="margin:0 0 6px">{{ lang === 'zh' ? summary.verdict_zh : summary.verdict_en }}</h3>
              <div class="row wrap">
                <span class="chip">{{ t('dealPrice') }} {{ summary.deal_price === null ? '-' : UI.fmt(summary.deal_price, 2) }}</span>
                <span class="chip">{{ t('rounds') }} {{ summary.rounds }}</span>
                <span class="chip">{{ t('buyerU') }} {{ UI.pct(summary.buyer_utility) }}</span>
                <span class="chip">{{ t('sellerU') }} {{ UI.pct(summary.seller_utility) }}</span>
                <span class="chip">{{ t('buyerShare') }} {{ UI.pct(summary.buyer_share) }}</span>
                <span class="chip">{{ t('sellerShare') }} {{ UI.pct(summary.seller_share) }}</span>
                <span class="chip" v-if="summary.deviation !== undefined">{{ t('deviation') }} {{ UI.fmt(summary.deviation, 2) }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
          <div class="timeline" v-else>
            <div class="tl-item" v-for="h in history" :key="h.id">
              <div class="between">
                <div class="t">{{ UI.fmtDate(h.at) }} · {{ lang === 'zh' ? h.role_zh : h.role_en }} · {{ h.status === 'deal' ? t('deal') : t('breakdown') }} · {{ h.deal_price === null ? '-' : UI.fmt(h.deal_price, 2) }}</div>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
              </div>
              <div class="c">{{ lang === 'zh' ? h.verdict_zh : h.verdict_en }}</div>
              <div class="tiny faint mono">{{ t('listPrice') }} {{ UI.fmt(h.list_price, 2) }} · {{ t('rounds') }} {{ h.rounds }} · {{ t('buyerShare') }} {{ UI.pct(h.buyer_share || 0) }}</div>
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
              <dt>{{ t('roleLabel') }}</dt><dd>{{ user.role === 'admin' ? t('adminRole') : t('userRole') }}</dd>
              <dt>{{ t('time') }}</dt><dd>{{ user.created_at }}</dd>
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
            <thead><tr><th>{{ t('user') }}</th><th>{{ t('roleLabel') }}</th><th>{{ t('active') }}</th><th>{{ t('time') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="account in users" :key="account.id">
                <td><div class="user-cell"><div class="user-avatar">{{ initials(account.display_name) }}</div><div><div class="bold">{{ account.display_name }}</div><div class="tiny faint mono">{{ account.username }}</div></div></div></td>
                <td><span class="chip" :class="account.role === 'admin' ? 'accent' : ''">{{ account.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="account.active ? 'ok' : 'danger'">{{ account.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ account.created_at }}</td>
                <td class="right"><div class="actions">
                  <button class="btn sm ghost" @click="toggleActive(account)">{{ account.active ? t('inactive') : t('active') }}</button>
                  <button class="btn sm ghost" @click="resetUserPassword(account)">{{ t('resetPwd') }}</button>
                  <button class="btn sm danger" @click="deleteUser(account)">{{ t('deleteUser') }}</button>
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
`,
    });                                                                            // 应用配置结束

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
