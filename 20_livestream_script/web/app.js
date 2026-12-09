// app.js —— 项目 20《农村电商直播脚本生成器》前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
// 1. 登录 / 注册页（双语、演示账号提示）；
// 2. 脚本工作台：产品表单 → 六段脚本编辑器（可逐句修改、复制、导出）；
// 3. 直播模拟：评论流 + 逐条情感分析 + ε-贪婪推荐回复 + 采纳后更新策略；
// 4. 策略实验室：四条手臂的收益、学习曲线、策略×情绪适配矩阵；
// 5. 历史、设置；管理员额外有用户 / 审计 / 统计。
//
// 为什么把模板写成字符串：双击 EXE 就要能跑，不能依赖 Node 构建链；
// vue.global.prod.js 自带运行时编译器，可以直接编译字符串模板。

(function () {                                                                   // IIFE：隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 界面文案字典（英文默认）
        en: {                                                                        // 英文
            cancel: "Cancel",
            navWork: "Workbench",
            navStudio: "Script studio",
            navLive: "Live simulator",
            navStrategy: "Strategy lab",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            authTitle: "A script that changes with the comments.",
            authSub: "Fill in the product, get six ready-to-speak segments, then rehearse against a simulated comment stream that teaches the bandit which strategy works.",
            authPoint1: "Six-segment script generated from one form",
            authPoint2: "Sentiment analysis on every comment",
            authPoint3: "Epsilon-greedy bandit picks the reply strategy",
            studioTitle: "Script studio",
            studioSub: "Six segments: hook, pain, proof, offer, FAQ, call to action. Each segment gives three speakable lines.",
            product: "Product",
            presets: "Built-in farm products",
            clickPreset: "Click a product to fill the form",
            nameZh: "Product name (Chinese)",
            nameEn: "Product name (English)",
            originZh: "Origin (Chinese)",
            originEn: "Origin (English)",
            price: "Price (CNY)",
            unitZh: "Pack size (Chinese)",
            unitEn: "Pack size (English)",
            pointsZh: "Selling points (Chinese, one per line)",
            pointsEn: "Selling points (English, one per line)",
            audienceZh: "Audience (Chinese)",
            audienceEn: "Audience (English)",
            style: "Style",
            generate: "Generate script",
            generating: "Generating…",
            reset: "Clear form",
            formNote: "Everything runs offline. The same input always produces the same script.",
            noScript: "No script yet",
            noScriptHint: "Pick a built-in product or fill the form, then press Generate.",
            stepA: "Choose a product and a style",
            stepB: "Press Generate script",
            stepC: "Edit lines, copy or export",
            segments: "Segments",
            totalTime: "Speaking time",
            words: "English words",
            styleLabel: "Style",
            batch: "Batch",
            keywords: "Keywords",
            edit: "Edit text",
            doneEdit: "Finish editing",
            copy: "Copy script",
            copied: "Script copied",
            exportMd: "Export Markdown",
            exportTxt: "Export text",
            mainLine: "Main line",
            sec: "s",
            liveTitle: "Live simulator",
            liveSub: "Each comment is scored, then the bandit chooses one of four reply strategies.",
            nextComment: "Next comment",
            autoRun: "Auto-run 20 rounds",
            clearFeed: "Clear feed",
            step: "Step",
            sentiment: "Sentiment",
            emotion: "Emotion",
            confidence: "Confidence",
            recommended: "Recommended reply",
            mode: "Mode",
            explore: "Explore",
            exploit: "Exploit",
            adopt: "Adopt this reply",
            alternatives: "Alternatives",
            noComment: "No comments yet",
            noCommentHint: "Press Next comment to receive a viewer comment and a recommended reply.",
            reward: "Reward",
            armsTitle: "Strategy performance",
            pulls: "Pulls",
            mean: "Mean",
            liveEmptyArms: "No pulls yet — adopt a reply to update the bandit.",
            stratTitle: "Strategy lab",
            stratSub: "Four arms, one epsilon-greedy learner. The reward is the simulated audience reaction.",
            rounds: "Pulls",
            epsilon: "Epsilon",
            bestArm: "Best arm",
            accuracy: "Emotion match rate",
            learning: "Learning curve (reward per pull)",
            meanChart: "Average reward per strategy",
            armTable: "Arm details",
            fitMatrix: "Strategy × emotion fit matrix (environment truth)",
            resetBandit: "Reset learning",
            resetBanditConfirm: "Reset all pulls and rewards for this account?",
            resetDone: "Learning state reset",
            historyTitle: "History",
            historySub: "Generated scripts are stored locally for this account.",
            noHistory: "No scripts yet.",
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
            methodTitle: "AI methods used",
            about: "About this build",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Presenter",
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
            guestNote: "Sign in to keep your scripts",
            createdAt: "Created",
            saved: "Saved",
            welcomeUser: "Signed in as",
            productRequired: "Product name is required",
            priceInvalid: "Price must be a number, e.g. 39.9",
            pointsRequired: "Add at least one selling point",
            emptySegments: "Generate a script first",
            historyExport: "Export",
            sentimentPos: "positive",
            sentimentNeg: "negative",
            sentimentNeu: "neutral",
            matchYes: "analyzer agreed",
            matchNo: "analyzer disagreed",
            autoResult: "Auto-run finished",
            adoptDone: "Reply adopted",
            armNote: "Higher mean = more engaging for the audience",
            switchStrategy: "Try another strategy",
            likeThis: "Adopt",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navWork: "工作区",
            navStudio: "脚本工作台",
            navLive: "直播模拟",
            navStrategy: "策略实验室",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            authTitle: "一份能跟着评论变化的话术。",
            authSub: "填好产品，立刻得到六段可直接开口的话术；再用模拟评论流练手，让老虎机学会哪种策略最有效。",
            authPoint1: "一份表单生成六段脚本",
            authPoint2: "每条评论都做情感分析",
            authPoint3: "ε-贪婪老虎机挑选回复策略",
            studioTitle: "脚本工作台",
            studioSub: "六段结构：开场钩子、痛点、卖点证明、限时优惠、答疑、催单。每段给三条可念的句子。",
            product: "产品",
            presets: "内置农产品",
            clickPreset: "点一个产品即可填充表单",
            nameZh: "产品名（中文）",
            nameEn: "产品名（英文）",
            originZh: "产地（中文）",
            originEn: "产地（英文）",
            price: "价格（元）",
            unitZh: "规格（中文）",
            unitEn: "规格（英文）",
            pointsZh: "卖点（中文，一行一条）",
            pointsEn: "卖点（英文，一行一条）",
            audienceZh: "受众（中文）",
            audienceEn: "受众（英文）",
            style: "直播风格",
            generate: "生成脚本",
            generating: "生成中…",
            reset: "清空表单",
            formNote: "全程离线计算；相同输入永远得到相同脚本。",
            noScript: "还没有脚本",
            noScriptHint: "选一个内置农产品，或自己填表单，然后点“生成脚本”。",
            stepA: "选产品与风格",
            stepB: "点“生成脚本”",
            stepC: "改句子、复制或导出",
            segments: "段落",
            totalTime: "口播时长",
            words: "英文词数",
            styleLabel: "风格",
            batch: "批次",
            keywords: "关键词",
            edit: "编辑文本",
            doneEdit: "完成编辑",
            copy: "复制脚本",
            copied: "脚本已复制",
            exportMd: "导出 Markdown",
            exportTxt: "导出纯文本",
            mainLine: "主推句式",
            sec: "秒",
            liveTitle: "直播模拟",
            liveSub: "每条评论先做情感分析，再由老虎机从四种回复策略里挑一个。",
            nextComment: "下一条评论",
            autoRun: "自动跑 20 轮",
            clearFeed: "清空评论流",
            step: "步骤",
            sentiment: "情感",
            emotion: "情绪",
            confidence: "置信度",
            recommended: "推荐回复",
            mode: "模式",
            explore: "探索",
            exploit: "利用",
            adopt: "采纳这条回复",
            alternatives: "备选回复",
            noComment: "还没有评论",
            noCommentHint: "点“下一条评论”，就能收到一条观众评论和一条推荐回复。",
            reward: "收益",
            armsTitle: "策略表现",
            pulls: "拉取次数",
            mean: "平均收益",
            liveEmptyArms: "还没有拉动过手臂——采纳一条回复就会更新老虎机。",
            stratTitle: "策略实验室",
            stratSub: "四条手臂、一个 ε-贪婪学习器；收益来自模拟观众反应。",
            rounds: "总拉动",
            epsilon: "ε 探索率",
            bestArm: "最优手臂",
            accuracy: "情绪判断一致率",
            learning: "学习曲线（每次拉动的收益）",
            meanChart: "各策略平均收益",
            armTable: "手臂明细",
            fitMatrix: "策略 × 情绪 适配矩阵（环境真值）",
            resetBandit: "重置学习状态",
            resetBanditConfirm: "确定清空当前账号的全部拉取记录与收益？",
            resetDone: "学习状态已重置",
            historyTitle: "历史记录",
            historySub: "生成的脚本保存在当前账号的本地数据库中。",
            noHistory: "暂无脚本。",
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
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "主播",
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
            guestNote: "登录后可保存脚本",
            createdAt: "创建于",
            saved: "已保存",
            welcomeUser: "当前登录",
            productRequired: "产品名不能为空",
            priceInvalid: "价格必须是数字，例如 39.9",
            pointsRequired: "至少填写一条卖点",
            emptySegments: "请先生成脚本",
            historyExport: "导出",
            sentimentPos: "正面",
            sentimentNeg: "负面",
            sentimentNeu: "中性",
            matchYes: "分析一致",
            matchNo: "分析不一致",
            autoResult: "自动演示完成",
            adoptDone: "已采纳",
            armNote: "平均收益越高，说明观众反应越好",
            switchStrategy: "换个策略",
            likeThis: "采纳",
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Livestream Script Studio",
                name_zh: "农村电商直播脚本生成器",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17850,
                version: "1.0.0",
                accent: "#db2777",
                accent2: "#f59e0b"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("studio");                                                 // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证进行中

            // ---------------- 产品表单
            const products = ref([]);                                                   // 内置农产品
            const styles = ref([]);                                                     // 直播风格
            const presetIndex = ref(-1);                                                // 当前选中的预设下标
            const form = reactive({                                                     // 产品表单（六要素）
                name_zh: "", name_en: "",                                                 // 产品名
                origin_zh: "", origin_en: "",                                             // 产地
                price: "", unit_zh: "", unit_en: "",                                      // 价格与规格
                points_zh: "", points_en: "",                                             // 卖点（多行文本）
                audience_zh: "", audience_en: "",                                         // 受众
                style: "warm",                                                            // 风格
            });                                                                         // 表单结束
            const formError = ref("");                                                  // 前端校验错误
            const generating = ref(false);                                              // 生成中

            // ---------------- 脚本
            const script = ref(null);                                                   // 生成的脚本
            const editing = ref(false);                                                 // 是否处于编辑态

            // ---------------- 直播模拟
            const session = ref("demo-" + UI.uid());                                    // 本次会话 id（决定评论流派生）
            const liveStep = ref(0);                                                    // 当前步骤
            const comments = ref([]);                                                    // 评论流
            const current = ref(null);                                                   // 当前评论 + 建议
            const liveArms = ref([]);                                                   // 手臂快照
            const liveTrace = ref([]);                                                   // 曲线快照
            const liveRounds = ref(0);                                                   // 总拉动
            const liveBusy = ref(false);                                                // 请求中
            const autoBusy = ref(false);                                                // 自动演示中

            // ---------------- 策略实验室
            const strat = ref(null);                                                    // /strategies 返回
            const stratBusy = ref(false);                                               // 请求中

            // ---------------- 历史 / 管理
            const history = ref([]);                                                    // 脚本历史
            const historyGuest = ref(false);                                            // 是否游客
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 翻译与工具
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 缺中文时回退英文
            };
            const localText = function (en, zh) {                                       // 双语二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                      // 按语言返回
            };
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    studio: "studioTitle",
                    live: "liveTitle",
                    strategy: "stratTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 页面到翻译键
                return t(map[page.value] || "studioTitle");                                // 返回对应文案
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{                                                          // 第一组：工作区
                    label: t("navWork"),                                                    // 分组名
                    items: [                                                                // 导航项
                        {id: "studio", icon: "✎", key: "navStudio"},                         // 脚本工作台
                        {id: "live", icon: "◉", key: "navLive"},                             // 直播模拟
                        {id: "strategy", icon: "◈", key: "navStrategy"},                     // 策略实验室
                        {id: "history", icon: "◷", key: "navHistory"},                       // 历史
                    ],                                                                      // 结束
                }];                                                                       // 第一组结束
                if (user.value && user.value.role === "admin") {                           // 管理员追加管理组
                    groups.push({
                        label: t("navAdmin"), items: [                             // 管理组
                            {id: "users", icon: "☷", key: "navUsers"},                           // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                           // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                           // 统计
                        ]
                    });                                                                   // 结束
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置单独一组
                return groups;                                                            // 返回
            });
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 是否管理员
            const styleOptions = computed(function () {
                return styles.value;
            });         // 风格列表（模板用）
            const scriptSegments = computed(function () {                                // 脚本段落
                return (script.value && script.value.segments) || [];                      // 无脚本时为空数组
            });
            // 情绪判断一致率：直播模拟里“分析器判断 == 模拟器设定”的比例，是情感分析的可解释指标。
            const matchRate = computed(function () {
                if (!comments.value.length) {
                    return 0;
                }                                  // 无数据
                const ok = comments.value.filter(function (c) {
                    return c.match;
                }).length;  // 一致的条数
                return Math.round((ok / comments.value.length) * 100);                     // 百分比
            });
            const stratArms = computed(function () {
                return (strat.value && strat.value.arms) || [];
            });  // 手臂列表
            const matrixRows = computed(function () {                                    // 适配矩阵行
                if (!strat.value) {
                    return [];
                }                                           // 无数据
                const emotions = strat.value.emotions || [];                               // 情绪列
                return stratArms.value.map(function (arm) {                                // 每条手臂
                    const cells = emotions.map(function (e) {                                // 每个情绪
                        const v = (strat.value.fit[arm.id] || {})[e.id] || 0;                   // 取值
                        return {id: e.id, label: localText(e.en, e.zh), value: v, hot: v >= 0.8};  // 组装单元格
                    });
                    return {id: arm.id, label: localText(arm.en, arm.zh), cells: cells};    // 一行
                });
            });
            const emotionCols = computed(function () {
                return (strat.value && strat.value.emotions) || [];
            });  // 情绪列头

            // ---------------- 通用方法
            function toggleLang() {                                                      // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住选择
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 html lang
            }

            function toggleTheme() {                                                     // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function go(target) {                                                        // 页面跳转
                page.value = target;                                                       // 切换页面
                if (target === "history") {
                    loadHistory();
                }                               // 历史需要刷新
                if (target === "strategy") {
                    loadStrategies();
                }                           // 策略需要刷新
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
            function hexToSoft(hex) {                                                    // 十六进制色 -> 淡底色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配六位色值
                if (!m) {
                    return "rgba(219,39,119,0.14)";
                }                                // 默认玫红淡底
                const n = parseInt(m[1], 16);                                              // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 拆三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回淡色
            }

            function fmtStyle(id) {                                                      // 风格 id -> 显示名
                const found = styles.value.find(function (s) {
                    return s.id === id;
                });      // 查找
                return found ? localText(found.en, found.zh) : (id || "-");                // 返回
            }

            function sentClass(c) {                                                      // 情感 -> CSS 类
                if (!c) {
                    return "neu";
                }                                                  // 空
                if (c.label === "positive") {
                    return "pos";
                }                              // 正面
                if (c.label === "negative") {
                    return "neg";
                }                              // 负面
                return "neu";                                                              // 中性
            }

            function sentWidth(score) {                                                  // 情感分 -> 横条宽度
                return Math.round(((Number(score) + 1) / 2) * 100) + "%";                  // 映射到 0~100%
            }

            function armBarWidth(mean) {
                return Math.round(Math.max(0, Math.min(1, Number(mean) || 0)) * 100) + "%";
            }  // 手臂均值条

            // ---------------- 认证
            async function submitAuth() {                                                // 登录 / 注册
                if (!authForm.username.trim() || authForm.password.length < 6) {           // 前端校验
                    UI.toast(lang.value === "zh" ? "用户名必填，密码至少 6 位" : "Username required, password at least 6 characters", "warn");  // 提示
                    return;                                                                  // 结束
                }
                authBusy.value = true;                                                     // 标记请求中
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口路径
                    const body = authMode.value === "login"                                  // 登录请求体
                        ? {username: authForm.username, password: authForm.password}          // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 发送请求
                    UI.setToken(data.token);                                                 // 保存令牌
                    await afterLogin(data.user);                                             // 初始化数据
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {                                                              // 失败
                    UI.toast(e.message, "error");                                            // 显示错误
                } finally {
                    authBusy.value = false;
                }                                      // 收尾
            }

            async function afterLogin(userData) {                                        // 登录后的初始化
                user.value = userData;                                                     // 保存用户
                page.value = "studio";                                                     // 回到工作台
                await loadPresets();                                                       // 拉预设
                applyPreset(0);                                                            // 默认填第一个产品，界面立刻有内容
                await refreshArms();                                                       // 拉手臂快照
            }

            async function logout() {                                                    // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }  // 通知后端
                UI.setToken("");                                                           // 清令牌
                user.value = null;                                                         // 清用户
                comments.value = [];                                                       // 清评论流
                script.value = null;                                                       // 清脚本
                page.value = "studio";                                                     // 回工作台
            }

            function handleUnauthorized() {                                              // 401 回调
                user.value = null;                                                         // 回到登录页
                UI.toast(t("pleaseWait"), "warn");                                          // 温和提示
            }

            // ---------------- 预设与表单
            async function loadPresets() {                                               // 拉取内置产品与风格
                try {
                    const data = await UI.get("/api/engine/products");                       // 请求
                    products.value = data.products || [];                                    // 产品
                    styles.value = data.styles || [];                                        // 风格
                    if (!form.style && styles.value.length) {
                        form.style = styles.value[0].id;
                    }  // 默认风格
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误提示
            }

            function applyPreset(index) {                                                // 填充预设
                const p = products.value[index];                                           // 取预设
                if (!p) {
                    return;
                }                                                        // 无数据
                presetIndex.value = index;                                                 // 记录选中
                form.name_zh = p.name_zh;                                                  // 中文名
                form.name_en = p.name_en;                                                  // 英文名
                form.origin_zh = p.origin_zh;                                              // 中文产地
                form.origin_en = p.origin_en;                                              // 英文产地
                form.price = p.price;                                                      // 价格
                form.unit_zh = p.unit_zh;                                                  // 中文规格
                form.unit_en = p.unit_en;                                                  // 英文规格
                form.points_zh = (p.selling_points_zh || []).join("\n");                    // 中文卖点（换行分隔）
                form.points_en = (p.selling_points_en || []).join("\n");                    // 英文卖点
                form.audience_zh = p.audience_zh;                                          // 中文受众
                form.audience_en = p.audience_en;                                          // 英文受众
                form.style = p.style || "warm";                                            // 风格
                formError.value = "";                                                      // 清错误
            }

            function resetForm() {                                                       // 清空表单
                presetIndex.value = -1;                                                    // 取消预设选中
                form.name_zh = "";
                form.name_en = "";                                      // 清名称
                form.origin_zh = "";
                form.origin_en = "";                                  // 清产地
                form.price = "";
                form.unit_zh = "";
                form.unit_en = "";                      // 清价格规格
                form.points_zh = "";
                form.points_en = "";                                  // 清卖点
                form.audience_zh = "";
                form.audience_en = "";                              // 清受众
                formError.value = "";                                                      // 清错误
            }

            function buildProductPayload() {                                             // 表单 -> 请求体
                return {                                                                   // 组装产品对象
                    name_zh: form.name_zh.trim(), name_en: form.name_en.trim(),               // 名称
                    origin_zh: form.origin_zh.trim(), origin_en: form.origin_en.trim(),       // 产地
                    price: String(form.price).trim(),                                        // 价格
                    unit_zh: form.unit_zh.trim(), unit_en: form.unit_en.trim(),               // 规格
                    selling_points_zh: form.points_zh.split("\n").map(function (s) {
                        return s.trim();
                    }).filter(Boolean),  // 中文卖点数组
                    selling_points_en: form.points_en.split("\n").map(function (s) {
                        return s.trim();
                    }).filter(Boolean),  // 英文卖点数组
                    audience_zh: form.audience_zh.trim(), audience_en: form.audience_en.trim(),  // 受众
                    style: form.style,                                                       // 风格
                    id: (products.value[presetIndex.value] || {}).id || form.name_en || form.name_zh,  // 产品 id（批次号用）
                };                                                                         // 结束
            }

            function validateForm() {                                                    // 前端校验
                if (!form.name_zh.trim() && !form.name_en.trim()) {
                    return t("productRequired");
                }  // 名称必填
                if (!/^\d{1,6}(\.\d{1,2})?$/.test(String(form.price).trim())) {
                    return t("priceInvalid");
                }  // 价格格式
                if (!form.points_zh.trim() && !form.points_en.trim()) {
                    return t("pointsRequired");
                }  // 卖点必填
                return "";                                                                 // 通过
            }

            async function generate() {                                                  // 生成脚本
                const err = validateForm();                                                // 校验
                formError.value = err;                                                     // 显示错误
                if (err) {
                    UI.toast(err, "warn");
                    return;
                }                                // 阻止请求
                generating.value = true;                                                   // 忙碌
                try {
                    const data = await UI.post("/api/engine/generate", {product: buildProductPayload()});  // 请求
                    script.value = data.script;                                              // 保存脚本
                    editing.value = false;                                                   // 退出编辑态
                    UI.toast(lang.value === "zh" ? data.summary_zh : data.summary_en, "ok");  // 提示摘要
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    generating.value = false;
                }                                      // 收尾
            }

            function toggleEdit() {                                                      // 切换编辑态
                if (!script.value) {
                    UI.toast(t("emptySegments"), "warn");
                    return;
                }        // 无脚本
                editing.value = !editing.value;                                            // 取反
            }

            function scriptText(format) {                                                // 把脚本拼成文本
                const s = script.value;                                                    // 当前脚本
                if (!s) {
                    return "";
                }                                                     // 无脚本
                const zh = lang.value === "zh";                                            // 是否中文
                const lines = [];                                                          // 结果行
                if (format === "md") {                                                     // Markdown
                    lines.push("# " + (zh ? s.product.name_zh : s.product.name_en));          // 标题
                    lines.push("");                                                          // 空行
                    lines.push((zh ? "风格：" : "Style: ") + (zh ? s.style_zh : s.style_en) + " · " + (zh ? "批次 " : "Batch ") + s.batch);  // 元信息
                    lines.push("");                                                          // 空行
                } else {                                                                   // 纯文本
                    lines.push((zh ? s.product.name_zh : s.product.name_en) + " | " + (zh ? s.style_zh : s.style_en));  // 首行
                    lines.push("");                                                          // 空行
                }
                s.segments.forEach(function (seg) {                                        // 遍历段落
                    lines.push((format === "md" ? "## " : "") + (zh ? seg.title_zh : seg.title_en));  // 段落标题
                    seg.lines.forEach(function (ln, i) {                                     // 遍历句子
                        const text = zh ? ln.text_zh : ln.text_en;                             // 取当前语言
                        lines.push(format === "md" && i === seg.main_index ? "**" + text + "**" : text);  // 主推加粗
                    });
                    lines.push("");                                                          // 段后空行
                });
                return lines.join("\n");                                                   // 合并
            }

            async function copyScript() {                                                // 复制脚本
                if (!script.value) {
                    UI.toast(t("emptySegments"), "warn");
                    return;
                }        // 无脚本
                await UI.copy(scriptText("txt"));                                          // 复制纯文本
                UI.toast(t("copied"), "ok");                                               // 提示
            }

            function exportScript(format) {                                              // 导出脚本
                if (!script.value) {
                    UI.toast(t("emptySegments"), "warn");
                    return;
                }        // 无脚本
                const base = (script.value.product.name_en || "script").replace(/[^a-z0-9]+/gi, "-").toLowerCase();  // 文件名基
                if (format === "md") {                                                     // Markdown
                    UI.download(base + ".md", scriptText("md"), "text/markdown");            // 下载
                } else if (format === "json") {                                            // JSON
                    UI.download(base + ".json", JSON.stringify(script.value, null, 2), "application/json");  // 下载
                } else {                                                                   // 纯文本
                    UI.download(base + ".txt", scriptText("txt"), "text/plain");             // 下载
                }
            }

            // ---------------- 直播模拟
            async function refreshArms() {                                               // 拉手臂快照
                try {
                    const data = await UI.get("/api/engine/strategies");                     // 请求
                    liveArms.value = data.arms || [];                                        // 快照
                    liveTrace.value = data.trace || [];                                      // 曲线
                    liveRounds.value = data.rounds || 0;                                     // 轮次
                    strat.value = data;                                                      // 策略页复用同一份数据
                } catch (e) { /* 静默：未登录时也能看空状态 */
                }
            }

            async function nextComment() {                                               // 拉下一条评论
                if (liveBusy.value) {
                    return;
                }                                            // 防抖
                if (!form.name_zh && !form.name_en) {
                    UI.toast(t("productRequired"), "warn");
                    return;
                }  // 需要产品
                liveBusy.value = true;                                                     // 忙碌
                try {
                    const data = await UI.post("/api/engine/live/comment", {                 // 请求
                        product: buildProductPayload(),                                        // 产品（用于写话术槽位）
                        step: liveStep.value,                                                  // 步骤
                        session: session.value,                                                // 会话
                    });
                    current.value = data;                                                    // 当前评论 + 建议
                    comments.value.unshift(data.comment);                                    // 新评论插到最前
                    if (comments.value.length > 24) {
                        comments.value.pop();
                    }                // 最多保留 24 条
                    liveArms.value = data.arms || [];                                        // 手臂快照
                    liveTrace.value = data.trace || [];                                      // 曲线
                    liveRounds.value = data.rounds || 0;                                     // 轮次
                    liveStep.value += 1;                                                     // 步骤加一
                    if (liveArms.value.length && strat.value) {
                        strat.value.arms = liveArms.value;
                    }  // 同步策略页
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    liveBusy.value = false;
                }                                        // 收尾
            }

            async function adopt(strategyId) {                                            // 采纳某策略（拉一次手臂）
                if (!current.value) {
                    UI.toast(t("noCommentHint"), "warn");
                    return;
                }      // 需要先有评论
                const comment = current.value.comment;                                     // 当前评论
                try {
                    const data = await UI.post("/api/engine/live/reply", {                   // 请求
                        strategy: strategyId,                                                  // 策略
                        emotion: comment.emotion,                                              // 情绪
                        step: comment.step,                                                    // 步骤
                        session: session.value,                                                // 会话
                    });
                    liveArms.value = data.arms || [];                                        // 更新手臂
                    liveTrace.value = data.trace || [];                                      // 更新曲线
                    liveRounds.value = data.rounds || 0;                                     // 更新轮次
                    if (strat.value) {
                        strat.value.arms = liveArms.value;
                        strat.value.trace = liveTrace.value;
                        strat.value.rounds = liveRounds.value;
                    }  // 同步
                    UI.toast((lang.value === "zh" ? data.message_zh : data.message_en), "ok");  // 显示收益
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            function clearFeed() {                                                       // 清空评论流
                comments.value = [];                                                       // 清列表
                current.value = null;                                                      // 清当前
                liveStep.value = 0;                                                        // 重置步骤
                session.value = "demo-" + UI.uid();                                        // 换一个会话种子
            }

            async function runAuto() {                                                   // 自动演示 20 轮
                if (autoBusy.value) {
                    return;
                }                                            // 防重入
                const err = validateForm();                                                // 需要合法产品
                if (err) {
                    UI.toast(err, "warn");
                    return;
                }                                // 阻止
                autoBusy.value = true;                                                     // 忙碌
                try {
                    const data = await UI.post("/api/engine/live/auto", {                     // 请求
                        product: buildProductPayload(),                                        // 产品
                        rounds: 20,                                                            // 固定 20 轮
                        session: session.value,                                                // 会话
                    });
                    liveArms.value = data.arms || [];                                        // 手臂
                    liveTrace.value = data.trace || [];                                      // 曲线
                    liveRounds.value = (data.trace || []).length;                            // 轮次
                    if (strat.value) {
                        strat.value.arms = liveArms.value;
                        strat.value.trace = liveTrace.value;
                        strat.value.rounds = liveRounds.value;
                        strat.value.best = data.best;
                    }  // 同步
                    UI.toast((lang.value === "zh" ? data.message_zh : data.message_en), "ok");  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    autoBusy.value = false;
                }                                        // 收尾
            }

            function armChartData() {                                                    // 手臂柱状图数据
                return (liveArms.value.length ? liveArms.value : stratArms.value).map(function (a) {  // 取手臂
                    return {label: styleShort(a), value: Math.round((a.mean || 0) * 100)};  // 均值转百分数
                });
            }

            function styleShort(arm) {                                                   // 手臂短名（图表标签）
                const name = localText(arm.en, arm.zh) || "";                              // 取当前语言名
                return name.length > 8 ? name.slice(0, 8) : name;                          // 截断避免重叠
            }

            function armBars() {                                                         // 渲染手臂柱状图
                return UI.barChart(armChartData(), {width: 620, height: 210});            // 调用公共图表
            }

            function tracePoints() {                                                     // 学习曲线点
                return (liveTrace.value.length ? liveTrace.value : (strat.value && strat.value.trace) || []).map(function (x) {
                    return x.reward;
                });  // 取收益序列
            }

            function traceLabels() {                                                     // 学习曲线标签
                return (liveTrace.value.length ? liveTrace.value : (strat.value && strat.value.trace) || []).map(function (x) {
                    return "#" + x.round;
                });  // 轮次
            }

            function traceChart() {                                                      // 渲染学习曲线
                return UI.lineChart(tracePoints(), {width: 780, height: 230, labels: traceLabels(), decimals: 2});  // 折线图
            }

            function meanChart() {                                                       // 策略页平均值柱状图
                return UI.barChart(stratArms.value.map(function (a) {
                    return {label: styleShort(a), value: Math.round((a.mean || 0) * 100)};
                }), {width: 720, height: 240});  // 柱状图
            }

            // ---------------- 策略实验室
            async function loadStrategies() {                                            // 拉策略数据
                stratBusy.value = true;                                                    // 忙碌
                try {
                    const data = await UI.get("/api/engine/strategies");                     // 请求
                    strat.value = data;                                                      // 保存
                    liveArms.value = data.arms || [];                                        // 同步手臂
                    liveTrace.value = data.trace || [];                                      // 同步曲线
                    liveRounds.value = data.rounds || 0;                                     // 同步轮次
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    stratBusy.value = false;
                }                                       // 收尾
            }

            async function resetBandit() {                                               // 重置学习状态
                const ok = await UI.confirm(t("resetBandit"), t("resetBanditConfirm"));     // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.post("/api/engine/strategies/reset", {});                        // 请求
                    await loadStrategies();                                                  // 刷新
                    UI.toast(t("resetDone"), "ok");                                          // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 历史
            async function loadHistory() {                                               // 拉脚本历史
                try {
                    const data = await UI.get("/api/engine/history");                        // 请求
                    history.value = data.items || [];                                        // 列表
                    historyGuest.value = !!data.guest;                                       // 游客标记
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

            function exportHistoryItem(item) {                                           // 导出历史摘要
                const text = [                                                             // 拼文本
                    localText(item.product_en, item.product_zh),                             // 产品
                    (lang.value === "zh" ? "风格：" : "Style: ") + item.style,                 // 风格
                    (lang.value === "zh" ? "段落：" : "Segments: ") + item.segments,           // 段落数
                    (lang.value === "zh" ? "口播：" : "Speaking: ") + item.seconds + " s",      // 时长
                    lang.value === "zh" ? item.summary_zh : item.summary_en,                  // 摘要
                ].join("\n");                                                              // 合并
                UI.download("script-" + item.id + ".txt", text, "text/plain");              // 下载
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                 // 更新令牌
                    pwdForm.old_password = "";                                               // 清表单
                    pwdForm.new_password = "";                                               // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                            // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理端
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
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                     // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                    // 确认
                            onClick: function (box) {                                            // 读取表单
                                payload.username = box.querySelector("#cu-name").value;            // 用户名
                                payload.password = box.querySelector("#cu-pass").value;            // 密码
                                payload.display_name = box.querySelector("#cu-display").value;     // 显示名
                                payload.role = box.querySelector("#cu-role").value;                // 角色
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

            async function toggleActive(u) {                                             // 启用 / 停用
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

            async function exportAudit() {                                               // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌请求
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;                                                            // 地址
                    a.download = "audit.csv";                                                // 文件名
                    a.click();                                                               // 下载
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

            function actionBars() {                                                      // 动作分布柱状图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转格式
                return UI.barChart(items, {width: 640, height: 230});                    // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                // 挂载后
                UI.onUnauthorized = handleUnauthorized;                                    // 注册 401 回调
                UI.setTheme(theme.value);                                                  // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                 // 语言属性
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 页面标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#db2777");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");  // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验会话
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效则清掉
                } else {
                    await loadPresets();                                                     // 未登录也加载预设，登录页背景需要
                    applyPreset(0);                                                          // 预填第一个产品
                }
            });

            // ---------------- 暴露给模板
            return {                                                                     // setup 返回值
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                products, styles, styleOptions, presetIndex, form, formError, generating,  // 表单
                script, editing, scriptSegments,                                           // 脚本
                session, liveStep, comments, current, liveArms, liveTrace, liveRounds, liveBusy, autoBusy,  // 直播
                strat, stratBusy, stratArms, matrixRows, emotionCols, matchRate,            // 策略
                history, historyGuest, users, userStats, audit, stats, pwdForm, feedback,   // 历史 / 管理
                pageTitle, navGroups, isAdmin,                                             // 计算属性
                toggleLang, toggleTheme, go, initials, localText, fmtStyle,                // 工具
                sentClass, sentWidth, armBarWidth, styleShort,                             // 小工具
                submitAuth, logout, loadPresets, applyPreset, resetForm, generate,          // 认证与表单
                toggleEdit, copyScript, exportScript,                                      // 脚本操作
                refreshArms, nextComment, adopt, clearFeed, runAuto, armBars, traceChart, meanChart,  // 直播操作
                loadStrategies, resetBandit,                                               // 策略
                loadHistory, deleteRecord, exportHistoryItem,                               // 历史
                updatePassword, submitFeedback,                                            // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,         // 管理：用户
                loadAudit, exportAudit, loadStats, actionBars,                             // 管理：审计与统计
            };                                                                          // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">LS</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 20</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('studioSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('liveSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('stratSub') }}</span></div></div>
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
      <div class="brand-mark">LS</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 20 · Livestream</div>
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
      <!-- ================= 脚本工作台 ================= -->
      <section v-if="page === 'studio'" class="fade-in">
        <div class="page-head">
          <h2>{{ t('studioTitle') }}</h2>
          <p>{{ t('studioSub') }}</p>
        </div>
        <div class="studio-grid">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('product') }}</div>
              <div class="spacer"></div>
              <span class="chip">{{ t('presets') }}</span>
            </div>
            <div class="preset-chips">
              <button v-for="(p, i) in products" :key="p.id" :class="{ on: presetIndex === i }" @click="applyPreset(i)">{{ localText(p.name_en, p.name_zh) }}</button>
            </div>
            <div class="hint mb-8">{{ t('clickPreset') }}</div>
            <div class="field">
              <label class="label">{{ t('nameZh') }}</label>
              <input class="input" v-model="form.name_zh" :placeholder="lang === 'zh' ? '赣南脐橙' : 'Gannan Navel Orange'" />
            </div>
            <div class="field">
              <label class="label">{{ t('nameEn') }}</label>
              <input class="input" v-model="form.name_en" placeholder="Gannan Navel Orange" />
            </div>
            <div class="row" style="gap:10px">
              <div class="field" style="flex:1">
                <label class="label">{{ t('originZh') }}</label>
                <input class="input" v-model="form.origin_zh" placeholder="江西赣州" />
              </div>
              <div class="field" style="flex:1">
                <label class="label">{{ t('originEn') }}</label>
                <input class="input" v-model="form.origin_en" placeholder="Ganzhou, Jiangxi" />
              </div>
            </div>
            <div class="row" style="gap:10px">
              <div class="field" style="flex:1">
                <label class="label">{{ t('price') }}</label>
                <input class="input" v-model="form.price" placeholder="39.9" />
              </div>
              <div class="field" style="flex:1">
                <label class="label">{{ t('unitZh') }}</label>
                <input class="input" v-model="form.unit_zh" placeholder="5 斤装" />
              </div>
              <div class="field" style="flex:1">
                <label class="label">{{ t('unitEn') }}</label>
                <input class="input" v-model="form.unit_en" placeholder="5 jin box" />
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('pointsZh') }}</label>
              <textarea class="textarea" v-model="form.points_zh" style="min-height:78px" placeholder="果园当天现摘现发&#10;糖度 13 度以上"></textarea>
            </div>
            <div class="field">
              <label class="label">{{ t('pointsEn') }}</label>
              <textarea class="textarea" v-model="form.points_en" style="min-height:78px" placeholder="picked the same morning&#10;sugar content above 13 Brix"></textarea>
            </div>
            <div class="row" style="gap:10px">
              <div class="field" style="flex:1">
                <label class="label">{{ t('audienceZh') }}</label>
                <input class="input" v-model="form.audience_zh" placeholder="有孩子的家庭" />
              </div>
              <div class="field" style="flex:1">
                <label class="label">{{ t('audienceEn') }}</label>
                <input class="input" v-model="form.audience_en" placeholder="families with kids" />
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('style') }}</label>
              <div class="style-picker">
                <button v-for="s in styleOptions" :key="s.id" :class="{ on: form.style === s.id }" @click="form.style = s.id">
                  {{ localText(s.en, s.zh) }}
                </button>
              </div>
            </div>
            <div class="hint" v-if="form.style">{{ localText((styleOptions.find(function(x){return x.id===form.style}) || {}).note_en, (styleOptions.find(function(x){return x.id===form.style}) || {}).note_zh) }}</div>
            <div class="row mt-12 wrap">
              <button class="btn primary" @click="generate" :disabled="generating">{{ generating ? t('generating') : t('generate') }}</button>
              <button class="btn ghost" @click="resetForm">{{ t('reset') }}</button>
            </div>
            <div class="small danger-text mt-8" v-if="formError">{{ formError }}</div>
            <div class="small faint mt-8">{{ t('formNote') }}</div>
          </div>

          <div class="card">
            <div class="empty" v-if="!script">
              <div class="big">✎</div>
              <div class="bold">{{ t('noScript') }}</div>
              <div class="small">{{ t('noScriptHint') }}</div>
              <div class="col mt-16" style="width:100%;max-width:340px;text-align:left">
                <div class="row small"><span class="chip accent">1</span>{{ t('stepA') }}</div>
                <div class="row small"><span class="chip accent">2</span>{{ t('stepB') }}</div>
                <div class="row small"><span class="chip accent">3</span>{{ t('stepC') }}</div>
              </div>
            </div>
            <div v-else class="fade-in">
              <div class="between mb-8">
                <div>
                  <div class="card-title">{{ localText(script.product.name_en, script.product.name_zh) }}</div>
                  <div class="small faint">{{ t('styleLabel') }}: {{ fmtStyle(script.style) }} · {{ t('batch') }} {{ script.batch }}</div>
                </div>
                <div class="row wrap">
                  <button class="btn sm ghost" @click="toggleEdit">{{ editing ? t('doneEdit') : t('edit') }}</button>
                  <button class="btn sm ghost" @click="copyScript">{{ t('copy') }}</button>
                  <button class="btn sm" @click="exportScript('md')">{{ t('exportMd') }}</button>
                  <button class="btn sm" @click="exportScript('txt')">{{ t('exportTxt') }}</button>
                </div>
              </div>
              <div class="row wrap mb-16">
                <span class="chip accent">{{ t('segments') }} {{ script.segments.length }}</span>
                <span class="chip">{{ t('totalTime') }} {{ script.total_seconds }} {{ t('sec') }}</span>
                <span class="chip">{{ t('words') }} {{ script.total_words }}</span>
                <span class="chip">{{ t('styleLabel') }} {{ localText(script.style_en, script.style_zh) }}</span>
              </div>
              <div class="tag-list mb-16">
                <span class="chip" v-for="(k, i) in (lang === 'zh' ? script.keywords_zh : script.keywords_en)" :key="i">{{ k }}</span>
              </div>
              <div class="seg" v-for="seg in scriptSegments" :key="seg.id">
                <div class="seg-head">
                  <div class="seg-num">{{ seg.order }}</div>
                  <div>
                    <div class="seg-title">{{ localText(seg.title_en, seg.title_zh) }}</div>
                    <div class="seg-purpose">{{ localText(seg.purpose_en, seg.purpose_zh) }}</div>
                  </div>
                  <div class="seg-meta">
                    <span class="chip">{{ seg.seconds }} {{ t('sec') }}</span>
                  </div>
                </div>
                <div class="seg-line" v-for="(ln, i) in seg.lines" :key="ln.id" :class="{ main: i === seg.main_index }">
                  <div v-if="!editing" class="line-text">{{ localText(ln.text_en, ln.text_zh) }}</div>
                  <div v-else>
                    <textarea class="line-edit" v-model="ln.text_zh"></textarea>
                    <textarea class="line-edit mt-8" v-model="ln.text_en"></textarea>
                  </div>
                  <div class="line-foot">
                    <span v-if="i === seg.main_index" class="chip accent">{{ t('mainLine') }}</span>
                    <span>{{ ln.seconds }} {{ t('sec') }}</span>
                    <span>{{ localText(seg.tip_en, seg.tip_zh) }}</span>
                  </div>
                </div>
              </div>
              <div class="small faint mt-8">{{ localText(script.note_en, script.note_zh) }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 直播模拟 ================= -->
      <section v-if="page === 'live'" class="fade-in">
        <div class="page-head">
          <h2>{{ t('liveTitle') }}</h2>
          <p>{{ t('liveSub') }}</p>
        </div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('sentiment') }} · {{ t('step') }} {{ liveStep }}</div>
              <div class="spacer"></div>
              <button class="btn sm primary" @click="nextComment" :disabled="liveBusy">{{ liveBusy ? t('pleaseWait') : t('nextComment') }}</button>
              <button class="btn sm" @click="runAuto" :disabled="autoBusy">{{ autoBusy ? t('pleaseWait') : t('autoRun') }}</button>
              <button class="btn sm ghost" @click="clearFeed">{{ t('clearFeed') }}</button>
            </div>
            <div class="empty" v-if="!comments.length">
              <div class="big">◉</div>
              <div class="bold">{{ t('noComment') }}</div>
              <div class="small">{{ t('noCommentHint') }}</div>
            </div>
            <div class="live-feed" v-else>
              <div class="cmt" v-for="c in comments" :key="c.id + '-' + c.step" :class="sentClass(c.sentiment)">
                <div class="cmt-head">
                  <span class="cmt-who">#{{ c.step }}</span>
                  <span class="chip" :class="c.sentiment.label === 'positive' ? 'ok' : (c.sentiment.label === 'negative' ? 'danger' : 'warn')">{{ localText(c.sentiment.label_en, c.sentiment.label_zh) }}</span>
                  <span class="chip">{{ localText(c.emotion_en, c.emotion_zh) }}</span>
                  <span class="chip" :class="c.match ? 'ok' : 'danger'">{{ c.match ? t('matchYes') : t('matchNo') }}</span>
                  <span class="spacer" style="flex:1"></span>
                  <span class="tiny faint">{{ c.sentiment.score }}</span>
                </div>
                <div class="cmt-text">{{ localText(c.text_en, c.text_zh) }}</div>
                <div class="sent-bar"><i :style="{ width: sentWidth(c.sentiment.score), background: c.sentiment.label === 'negative' ? 'var(--danger)' : (c.sentiment.label === 'positive' ? 'var(--ok)' : 'var(--warn)') }"></i></div>
                <div class="tiny faint mt-8" v-if="c.sentiment.hits.length">{{ c.sentiment.hits.map(function(h){return h.word}).join(' · ') }}</div>
              </div>
            </div>
          </div>

          <div class="col">
            <div class="reply-card" v-if="current">
              <div class="between">
                <div class="card-title">{{ t('recommended') }}</div>
                <span class="chip accent">{{ localText(current.recommendation.strategy_en, current.recommendation.strategy_zh) }}</span>
              </div>
              <div class="row wrap mt-8">
                <span class="chip">{{ t('mode') }}: {{ localText(current.recommendation.mode_en, current.recommendation.mode_zh) }}</span>
                <span class="chip">{{ t('reward') }} ≈ {{ current.recommendation.expected_reward }}</span>
              </div>
              <div class="small muted mt-8">{{ localText(current.recommendation.reason_en, current.recommendation.reason_zh) }}</div>
              <div class="reply-quote">{{ localText(current.recommendation.reply_en, current.recommendation.reply_zh) }}</div>
              <div class="row wrap">
                <button class="btn primary sm" @click="adopt(current.recommendation.strategy)">{{ t('adopt') }}</button>
                <button class="btn sm ghost" @click="nextComment">{{ t('nextComment') }}</button>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('alternatives') }}</div>
              <div class="alt-item" v-for="alt in current.recommendation.alternatives" :key="alt.strategy">
                <div class="between">
                  <span class="bold small">{{ localText(alt.strategy_en, alt.strategy_zh) }} · {{ t('reward') }} ≈ {{ alt.expected }}</span>
                  <button class="btn sm ghost" @click="adopt(alt.strategy)">{{ t('likeThis') }}</button>
                </div>
                <div class="mt-8">{{ localText(alt.reply_en, alt.reply_zh) }}</div>
              </div>
            </div>
            <div class="card" v-else>
              <div class="empty"><div class="big">✦</div><div class="small">{{ t('noCommentHint') }}</div></div>
            </div>
            <div class="card">
              <div class="between mb-8">
                <div class="card-title">{{ t('armsTitle') }}</div>
                <span class="chip">{{ t('rounds') }} {{ liveRounds }}</span>
              </div>
              <div class="small faint mb-8">{{ t('armNote') }}</div>
              <div v-if="!liveArms.length" class="empty"><div class="small">{{ t('liveEmptyArms') }}</div></div>
              <div v-else>
                <div class="arm-row" v-for="a in liveArms" :key="a.id">
                  <div class="arm-name">{{ localText(a.en, a.zh) }}<small>{{ t('pulls') }} {{ a.pulls }}</small></div>
                  <div class="bar"><i :style="{ width: armBarWidth(a.mean) }"></i></div>
                  <div class="arm-val">{{ (a.mean * 100).toFixed(1) }}%</div>
                </div>
                <div class="divider"></div>
                <div v-html="armBars()"></div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 策略实验室 ================= -->
      <section v-if="page === 'strategy'" class="fade-in">
        <div class="page-head">
          <h2>{{ t('stratTitle') }}</h2>
          <p>{{ t('stratSub') }}</p>
        </div>
        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('rounds') }}</div><div class="v">{{ liveRounds }}</div><div class="d">{{ t('pulls') }}</div></div>
          <div class="stat"><div class="k">{{ t('epsilon') }}</div><div class="v">{{ strat ? (strat.epsilon * 100).toFixed(0) + '%' : '-' }}</div><div class="d">ε-greedy</div></div>
          <div class="stat"><div class="k">{{ t('bestArm') }}</div><div class="v" style="font-size:16px">{{ strat ? localText(strat.best_en, strat.best_zh) : '-' }}</div><div class="d">{{ t('armNote') }}</div></div>
          <div class="stat"><div class="k">{{ t('accuracy') }}</div><div class="v">{{ matchRate }}%</div><div class="d">{{ comments.length }} {{ t('sentiment') }}</div></div>
        </div>
        <div class="grid side">
          <div class="card">
            <div class="card-title mb-8">{{ t('meanChart') }}</div>
            <div v-html="meanChart()"></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('learning') }}</div>
            <div v-html="traceChart()"></div>
            <div class="small faint mt-8" v-if="strat">{{ localText(strat.explain_en, strat.explain_zh) }}</div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('armTable') }}</div>
              <div class="arm-row" v-for="a in stratArms" :key="a.id">
                <div class="arm-name">{{ localText(a.en, a.zh) }}<small>{{ t('pulls') }} {{ a.pulls }}</small></div>
                <div class="bar"><i :style="{ width: armBarWidth(a.mean) }"></i></div>
                <div class="arm-val">{{ (a.mean * 100).toFixed(1) }}%</div>
              </div>
              <div class="divider"></div>
              <button class="btn danger block" @click="resetBandit">{{ t('resetBandit') }}</button>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('fitMatrix') }}</div>
              <table class="matrix">
                <thead>
                  <tr>
                    <th></th>
                    <th v-for="e in emotionCols" :key="e.id">{{ localText(e.en, e.zh) }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in matrixRows" :key="row.id">
                    <th>{{ row.label }}</th>
                    <td v-for="cell in row.cells" :key="cell.id" :class="{ hot: cell.hot }">{{ cell.value.toFixed(2) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head">
          <h2>{{ t('historyTitle') }}</h2>
          <p>{{ t('historySub') }}</p>
        </div>
        <div class="card">
          <div class="empty" v-if="!history.length">
            <div class="big">◷</div>
            <div class="small">{{ t('noHistory') }}</div>
          </div>
          <div v-else>
            <div class="seg" v-for="item in history" :key="item.id">
              <div class="between">
                <div>
                  <div class="card-title">{{ localText(item.product_en, item.product_zh) }}</div>
                  <div class="small faint">{{ UI.fmtDate(item.created_at) }} · {{ fmtStyle(item.style) }} · {{ item.segments }} {{ t('segments') }} · {{ item.seconds }} {{ t('sec') }}</div>
                </div>
                <div class="row">
                  <button class="btn sm ghost" @click="exportHistoryItem(item)">{{ t('historyExport') }}</button>
                  <button class="btn sm danger" @click="deleteRecord(item)">{{ t('delete') }}</button>
                </div>
              </div>
              <div class="small muted mt-8">{{ localText(item.summary_en, item.summary_zh) }}</div>
              <div class="tag-list mt-8">
                <span class="chip" v-for="(k, i) in (lang === 'zh' ? item.keywords_zh : item.keywords_en)" :key="i">{{ k }}</span>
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
            <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ localText(m.en, m.zh) }}</span>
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

    app.mount("#app");                                                             // 挂载到 #app
})();                                                                             // IIFE 结束
