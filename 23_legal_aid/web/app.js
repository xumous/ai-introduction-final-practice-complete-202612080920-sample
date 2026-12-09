// app.js —— “法律援助与咨询助手”前端单页应用（Vue 3 全局构建，零打包）。
//
// 结构：
// 1. 双语字典 T（英文默认，右上角一键切换中文）；
// 2. 内置示例案情（可选，离线演示用）；
// 3. Vue 应用：登录 / 咨询工作台 / 法条库 / 历史 / 设置 / 管理端（用户、审计、统计）；
// 4. 所有请求走 UI.request，统一附带 Bearer 令牌并解包 {ok,data}。

(function () {                                                                   // IIFE 隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式，尽早暴露拼写错误

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构 Vue 3 常用 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认语言）
            cancel: "Cancel",
            navWorkspace: "Consultation",                                              // 侧边栏分组名
            navConsult: "Case analysis",                                               // 案情分析
            navLibrary: "Statute library",                                             // 法条库
            navHistory: "History",                                                     // 历史
            navAdmin: "Administration",                                                // 管理分组
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",           // 管理子项
            navSettings: "Settings",                                                   // 设置
            consultTitle: "Describe your case",                                        // 页面标题
            consultSub: "Facts in your own words. The assistant classifies the dispute, cites statutes, and turns them into steps you can actually take.",  // 页面说明
            caseInput: "Case facts",                                                   // 表单标题
            caseText: "What happened?",                                                // 输入标签
            casePlaceholder: "e.g. My employer has not paid my salary for two months and never gave me a written contract...",  // 占位
            caseType: "Cause of action",                                               // 案由标签
            autoDetect: "Auto-detect (Naive Bayes)",                                    // 自动识别
            labor: "Labour dispute",
            rental: "Rental contract",
            consumer: "Consumer rights",  // 三个案由
            claimant: "You (claimant)",                                                // 申请人
            respondent: "Counterparty",                                                // 对方
            date: "Date",                                                              // 日期
            analyze: "Analyse case",
            analyzing: "Analysing…",
            reset: "Reset",          // 按钮
            samples: "Built-in cases",                                                 // 示例标题
            privacy: "Runs fully offline. Statutes and rules are built into this app.", // 隐私说明
            disclaimer: "This is not formal legal advice. Consult a licensed lawyer before filing.",  // 免责声明
            noReport: "No analysis yet",                                               // 空状态
            noReportHint: "Pick a built-in case on the left or describe your own situation, then press Analyse.",  // 空状态提示
            step1: "Describe the facts",
            step2: "Read the statutes and steps",
            step3: "Download a ready document",  // 三步提示
            resultTitle: "Case assessment",                                            // 结果标题
            confidence: "Confidence",                                                  // 置信度
            cause: "Cause of action",                                                  // 案由
            predicted: "Naive Bayes prediction",                                       // 贝叶斯预测
            override: "manual override",                                               // 手动覆盖提示
            distribution: "Case-type posterior",                                       // 概率分布
            evidenceFound: "Detected facts",                                           // 命中事实
            noFacts: "No specific breach detected — add dates, amounts and what the other side promised.",  // 无事实提示
            statutes: "Relevant statutes",                                             // 法条
            statuteCount: "statutes in library",                                       // 法条总数
            relevance: "relevance",
            fromRule: "rule match",                            // 相关度与规则命中
            timeline: "Action timeline",                                               // 时间线
            evidence: "Evidence checklist",                                            // 证据清单
            evidenceHint: "Tick what you already have. Missing items are your to-do list.",  // 清单说明
            extraEvidence: "added because of a detected fact",                         // 额外取证说明
            risks: "Risk warnings",                                                    // 风险
            templates: "Document templates",                                           // 模板
            preview: "Preview",
            download: "Download .txt",                             // 模板操作
            exportReport: "Export report (JSON)",
            copyChecklist: "Copy checklist",     // 导出
            collected: "collected",                                                    // 统计
            high: "high",
            medium: "medium",
            low: "low",                                // 风险等级
            libraryTitle: "Statute library",                                           // 法条库页面
            librarySub: "28 built-in provisions from the Labor Contract Law, the Civil Code (contracts) and the Consumer Rights Protection Law. Administrators can add provisions.",  // 说明
            searchPlaceholder: "Search by keyword, e.g. deposit, overtime, refund",     // 搜索占位
            search: "Search",
            clearFilter: "Clear",
            allCases: "All causes",            // 搜索按钮
            custom: "custom",
            builtin: "built-in",
            deleteStatute: "Delete",            // 标记
            addStatute: "Add provision",
            lawName: "Law name",
            articleNo: "Article",    // 新增表单
            titleEn: "Title (EN)",
            titleZh: "Title (ZH)",
            summaryEn: "Summary (EN)",
            summaryZh: "Summary (ZH)",  // 字段
            saved: "Saved",
            deleted: "Deleted",                                        // 提示
            historyTitle: "Case history",                                              // 历史
            historySub: "Every analysis is stored locally for your account.",           // 说明
            noHistory: "No cases yet.",                                                // 空
            openLibrary: "Browse the statute library",                                 // 空态按钮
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
            about: "About this build",                 // 关于
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",  // 用户管理
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "User",  // 用户字段
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",  // 用户操作
            userCreated: "User created",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",  // 审计
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",  // 审计表头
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
            authTitle: "Turn a statute into a step you can take today.",               // 登录页标题
            authSub: "Describe what happened in plain language. The assistant finds the cause of action, quotes the exact articles, and builds a deadline-aware action plan.",  // 登录页说明
            authPoint1: "Naive Bayes classifies the dispute",
            authPoint2: "BM25 retrieves the exact provisions",
            authPoint3: "Rule engine turns facts into steps and evidence",  // 卖点
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",   // 登录字段
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 演示账号
            haveAccount: "Already have an account?",
            noAccount: "New here?",           // 切换
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",  // 状态
            welcomeUser: "Signed in as",
            guestNote: "Sign in to save your case history",  // 顶栏
            facts: "facts",
            statutesShort: "statutes",                                 // 短标签
            amount: "Amount at stake",                                                 // 金额
            sample1: "Unpaid wages",
            sample2: "Deposit withheld",
            sample3: "Counterfeit headphones",  // 示例名
            summary: "Summary",                                                        // 摘要
            keywords: "Key terms",                                                     // 关键词
            docNotice: "Demand letter",
            docComplaint: "Complaint",
            docApplication: "Arbitration / court application",  // 文书名
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navWorkspace: "咨询",                                                       // 分组
            navConsult: "案情分析",                                                     // 案情分析
            navLibrary: "法条库",                                                       // 法条库
            navHistory: "历史记录",                                                     // 历史
            navAdmin: "管理",                                                           // 管理分组
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",             // 管理子项
            navSettings: "设置",                                                        // 设置
            consultTitle: "描述你的案情",                                                // 标题
            consultSub: "用日常语言说清事实，助手会判断案由、引用具体条文，并把它变成可执行的维权步骤。",  // 说明
            caseInput: "案情信息",                                                      // 表单
            caseText: "发生了什么？",                                                    // 输入标签
            casePlaceholder: "例如：公司两个月没发工资，一直没签书面劳动合同……",            // 占位
            caseType: "案由",                                                           // 案由
            autoDetect: "自动识别（朴素贝叶斯）",                                          // 自动
            labor: "劳动纠纷",
            rental: "租房合同",
            consumer: "消费维权",                    // 三个案由
            claimant: "你（申请人）",                                                    // 申请人
            respondent: "对方（被申请人）",                                               // 对方
            date: "日期",                                                               // 日期
            analyze: "开始分析",
            analyzing: "分析中…",
            reset: "重置",                     // 按钮
            samples: "内置案例",                                                        // 示例
            privacy: "全程离线计算；法条与规则内置于本程序。",                                // 隐私
            disclaimer: "本结果不构成正式法律意见，正式立案前请咨询执业律师。",                 // 免责
            noReport: "还没有分析结果",                                                  // 空
            noReportHint: "点击左侧内置案例，或描述你自己的情况，然后点“开始分析”。",          // 空提示
            step1: "描述事实",
            step2: "阅读法条与步骤",
            step3: "下载现成文书",              // 三步
            resultTitle: "案情评估",                                                    // 结果标题
            confidence: "置信度",                                                       // 置信度
            cause: "案由",                                                             // 案由
            predicted: "贝叶斯预测",                                                    // 预测
            override: "已手动指定案由",                                                  // 覆盖提示
            distribution: "案由后验概率",                                                // 分布
            evidenceFound: "识别到的事实",                                               // 事实
            noFacts: "未识别到具体违约事实——请补充时间、金额和对方的承诺内容。",              // 无事实
            statutes: "相关法条",                                                       // 法条
            statuteCount: "条法条在库",                                                  // 数量
            relevance: "相关度",
            fromRule: "规则命中",                                    // 相关度
            timeline: "维权步骤时间线",                                                   // 时间线
            evidence: "证据清单",                                                       // 证据
            evidenceHint: "勾选你已经掌握的材料，未勾选的就是待办清单。",                       // 说明
            extraEvidence: "因识别到的事实而追加",                                        // 追加说明
            risks: "风险提示",                                                          // 风险
            templates: "文书模板",                                                      // 模板
            preview: "预览",
            download: "下载 .txt",                                     // 模板操作
            exportReport: "导出报告（JSON）",
            copyChecklist: "复制清单",                   // 导出
            collected: "已收集",                                                        // 统计
            high: "高",
            medium: "中",
            low: "低",                                        // 风险等级
            libraryTitle: "法条库",                                                     // 法条库
            librarySub: "内置 28 条劳动合同法、民法典合同编与消费者权益保护法条文；管理员可追加条文。",  // 说明
            searchPlaceholder: "按关键词检索，如 押金、加班、退款",                         // 搜索
            search: "检索",
            clearFilter: "清除",
            allCases: "全部案由",                     // 按钮
            custom: "自定义",
            builtin: "内置",
            deleteStatute: "删除",                     // 标记
            addStatute: "新增法条",
            lawName: "法律名称",
            articleNo: "条文号",               // 新增
            titleEn: "标题（英文）",
            titleZh: "标题（中文）",
            summaryEn: "要点（英文）",
            summaryZh: "要点（中文）",  // 字段
            saved: "已保存",
            deleted: "已删除",                                          // 提示
            historyTitle: "历史记录",                                                    // 历史
            historySub: "每次分析都会保存在当前账号下（本地数据库）。",                        // 说明
            noHistory: "暂无记录。",                                                     // 空
            openLibrary: "去法条库看看",                                                  // 空态按钮
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",                    // 设置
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
            about: "关于本应用",                            // 关于
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",  // 用户管理
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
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
            detail: "详情",
            noAudit: "暂无事件。",  // 表头
            adminStats: "数据统计",
            adminStatsSub: "使用情况、账号与近期活跃度。",             // 统计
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
            authTitle: "把一条法条，变成今天就能做的一步。",                                  // 标题
            authSub: "用平时说话的方式描述发生了什么。助手会判断案由、引用具体条文，并排出一条带时限的行动计划。",  // 说明
            authPoint1: "朴素贝叶斯判断案由",
            authPoint2: "BM25 检索具体条文",
            authPoint3: "规则引擎生成步骤与证据清单",  // 卖点
            username: "用户名",
            password: "密码",
            pleaseWait: "请稍候…",                   // 字段
            demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 演示
            haveAccount: "已有账号？",
            noAccount: "第一次来？",                            // 切换
            offline: "离线 · 本地计算",
            online: "在线",
            port: "端口",
            signOut: "退出",       // 状态
            welcomeUser: "当前登录",
            guestNote: "登录后可保存案情历史",                      // 顶栏
            facts: "条事实",
            statutesShort: "条法条",                                     // 短标签
            amount: "争议金额",                                                          // 金额
            sample1: "欠薪未签合同",
            sample2: "押金不退",
            sample3: "耳机是假货",             // 示例名
            summary: "摘要",                                                            // 摘要
            keywords: "关键词",                                                          // 关键词
            docNotice: "催告函",
            docComplaint: "投诉书",
            docApplication: "仲裁/起诉申请书",   // 文书名
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 内置示例
    const SAMPLES = [                                                              // 三条覆盖三个案由的示例
        {
            name_en: "Unpaid wages", name_zh: "欠薪未签合同",                             // 名称
            case_type: "labor",                                                        // 所属案由
            amount: 18000,                                                             // 期望金额（用于填充文书）
            claimant: "Li Wei", respondent: "Hangzhou XX Technology Co., Ltd.",         // 当事人
            text_en: "I joined the company in March and have not signed a written labour contract. The company has not paid my salary for two months, about 18000 yuan, and requires overtime every Saturday without overtime pay. They also did not pay social insurance. Last week they told me to leave.",  // 英文案情
            text_zh: "我三月入职，公司一直没有签书面劳动合同。现在两个月工资没发，大约 18000 元，还要求每周六加班但不给加班费，社保也没有缴。上周公司口头让我走人。",  // 中文案情
        },
        {
            name_en: "Deposit withheld", name_zh: "押金不退",                           // 名称
            case_type: "rental",                                                       // 案由
            amount: 6000,                                                              // 金额
            claimant: "Wang Fang", respondent: "Landlord Mr. Chen",                    // 当事人
            text_en: "I rented a flat for one year with a 6000 yuan deposit (one month rent as deposit plus one month advance). When the lease ended I moved out and the room was fine, but the landlord refuses to return the deposit. He also raised the rent by 500 yuan three months before the end and the bathroom leaked for two weeks without repair.",  // 英文
            text_zh: "我租了一年房子，押金 6000 元（押一付一）。合同到期我搬走时房间状况正常，房东却不肯退押金。合同到期前三个月他还要求每月涨租 500 元，卫生间漏水两周也没修。",  // 中文
        },
        {
            name_en: "Counterfeit headphones", name_zh: "耳机是假货",                    // 名称
            case_type: "consumer",                                                     // 案由
            amount: 899,                                                               // 金额
            claimant: "Zhang Min", respondent: "XX Digital Store",                     // 当事人
            text_en: "I bought headphones online for 899 yuan. The listing said genuine and the livestream promised original parts, but the item I received is clearly counterfeit and the sound is broken. The merchant refuses to refund and says opened items cannot be returned.",  // 英文
            text_zh: "我在网上花 899 元买了耳机，商品页面写的是正品，直播间也承诺原装配件，但收到的明显是假货，音质也坏了。商家拒绝退款，说拆封了不能退。",  // 中文
        },
    ];                                                                             // 示例结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用实例
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Legal Aid Assistant",
                name_zh: "法律援助与咨询助手",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17853,
                version: "1.0.0",
                accent: "#92400e",
                accent2: "#0ea5e9"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言偏好（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题偏好
            const user = ref(null);                                                     // 当前用户
            const page = ref("consult");                                                // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 案情表单与结果
            const form = reactive({text: "", case_type: "auto", claimant: "", respondent: "", date: ""});  // 表单（auto 表示交给贝叶斯）
            const report = ref(null);                                                   // 分析报告
            const busy = ref(false);                                                    // 分析中
            const sampleIndex = ref(-1);                                                // 当前选中的示例
            const checked = reactive({});                                               // 证据勾选状态 {id: true}
            const formError = ref("");                                                  // 表单校验错误

            // ---------------- 法条库
            const library = ref([]);                                                    // 法条列表
            const libraryMeta = ref({total: 0, builtin: 0, categories: []});           // 法条库统计
            const libQuery = ref("");                                                   // 检索词
            const libCase = ref("");                                                    // 案由过滤
            const libBusy = ref(false);                                                 // 检索中
            const newStatute = reactive({
                law_en: "",
                law_zh: "",
                article: "",
                title_en: "",
                title_zh: "",
                summary_en: "",
                summary_zh: "",
                tags: "labor",
                keywords: ""
            });  // 新增法条表单

            // ---------------- 历史 / 设置 / 管理
            const history = ref([]);                                                    // 历史记录
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 中文缺失时回落英文
            };
            const localText = function (en, zh) {                                       // 二选一文本
                return lang.value === "zh" ? zh : en;                                     // 按语言返回
            };
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔值
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    consult: "consultTitle",
                    library: "libraryTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 页面映射
                return t(map[page.value] || "consultTitle");                               // 取翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [                                                           // 第一组：业务
                    {
                        label: t("navWorkspace"),                                              // 分组名
                        items: [                                                               // 项目
                            {id: "consult", icon: "§", key: "navConsult"},                     // 案情分析
                            {id: "library", icon: "▤", key: "navLibrary"},                     // 法条库
                            {id: "history", icon: "◷", key: "navHistory"},                     // 历史
                        ],
                    },
                ];
                if (isAdmin.value) {                                                       // 管理员追加
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                           // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                           // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                           // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置单独一组
                return groups;                                                             // 返回
            });
            const distChart = computed(function () {                                     // 案由概率柱状图
                if (!report.value) {
                    return "";
                }                                          // 无报告
                const items = report.value.distribution.map(function (d) {                 // 转成图表数据
                    return {
                        label: localText(d.label_en, d.label_zh),
                        value: Math.round(d.value * 100),
                        color: d.value === Math.max.apply(null, report.value.distribution.map(function (x) {
                            return x.value;
                        })) ? "var(--accent)" : ""
                    };
                });
                return UI.barChart(items, {width: 460, height: 176});                     // 画 SVG
            });
            const evidenceDone = computed(function () {                                  // 已收集证据数量
                if (!report.value) {
                    return 0;
                }                                           // 无报告
                return report.value.evidence.filter(function (e) {
                    return checked[e.id];
                }).length;  // 统计勾选
            });
            const evidenceTotal = computed(function () {                                 // 证据总数
                return report.value ? report.value.evidence.length : 0;                     // 取长度
            });
            const templateNames = computed(function () {                                 // 模板名称映射
                if (!report.value) {
                    return {};
                }                                          // 无报告
                const map = {};                                                            // 结果
                report.value.templates.forEach(function (doc) {                            // 遍历模板
                    map[doc.id] = localText(doc.name_en, doc.name_zh);                        // 记录名称
                });
                return map;                                                                // 返回
            });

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

            function go(target) {                                                        // 切页
                page.value = target;                                                       // 设置页面
                if (target === "history") {
                    loadHistory();
                }                               // 历史刷新
                if (target === "library") {
                    loadLibrary();
                }                               // 法条库刷新
                if (target === "users") {
                    loadUsers();
                }                                   // 用户刷新
                if (target === "audit") {
                    loadAudit();
                }                                   // 审计刷新
                if (target === "stats") {
                    loadStats();
                }                                   // 统计刷新
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母
            function categoryName(id) {                                                  // 案由显示名
                const map = {labor: "labor", rental: "rental", consumer: "consumer"};     // id 与字典键一致
                return t(map[id] || "consultTitle");                                        // 取翻译
            }

            function lines(text) {                                                       // 按行拆分（预览文书用）
                return String(text || "").split("\n");                                     // 返回数组
            }

            // ---------------- 认证
            async function submitAuth() {                                                // 登录 / 注册
                if (!authForm.username.trim() || !authForm.password) {                     // 前端校验
                    UI.toast(t("username") + " / " + t("password"), "warn");                 // 提示
                    return;                                                                  // 结束
                }
                authBusy.value = true;                                                     // 标记忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                  // 登录体
                        ? {username: authForm.username, password: authForm.password}         // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                 // 保存令牌
                    await afterLogin(data.user);                                             // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {                                                              // 失败
                    UI.toast(e.message, "error");                                            // 错误提示
                } finally {                                                                // 收尾
                    authBusy.value = false;                                                  // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                        // 登录后初始化
                user.value = userData;                                                     // 保存用户
                page.value = "consult";                                                    // 回到主页面
                await Promise.all([loadLibrary(), loadHistory()]);                          // 并行加载基础数据
            }

            async function logout() {                                                    // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }
                UI.setToken("");                                                           // 清令牌
                user.value = null;                                                         // 清用户
                report.value = null;                                                       // 清结果
                page.value = "consult";                                                    // 回主页面
            }

            function handleUnauthorized() {                                              // 401 回调
                user.value = null;                                                         // 回到登录页
                UI.toast(t("pleaseWait"), "warn");                                          // 温和提示
            }

            // ---------------- 案情分析
            function loadSample(index) {                                                 // 载入内置案例
                const sample = SAMPLES[index];                                             // 取示例
                sampleIndex.value = index;                                                 // 记录选中
                form.text = localText(sample.text_en, sample.text_zh);                      // 填充案情（按当前语言）
                form.case_type = sample.case_type;                                          // 填充案由
                form.claimant = sample.claimant;                                            // 申请人
                form.respondent = sample.respondent;                                        // 对方
                report.value = null;                                                        // 清旧结果
                Object.keys(checked).forEach(function (k) {
                    delete checked[k];
                });          // 清空勾选
                formError.value = "";                                                       // 清错误
            }

            function resetForm() {                                                        // 重置表单
                form.text = "";                                                            // 清案情
                form.case_type = "auto";                                                   // 恢复自动识别
                form.claimant = "";                                                        // 清申请人
                form.respondent = "";                                                      // 清对方
                form.date = "";                                                            // 清日期
                report.value = null;                                                       // 清结果
                sampleIndex.value = -1;                                                    // 取消示例选中
                formError.value = "";                                                      // 清错误
                Object.keys(checked).forEach(function (k) {
                    delete checked[k];
                });          // 清勾选
            }

            async function analyze() {                                                   // 执行分析
                if (!form.text.trim()) {                                                   // 空文本
                    formError.value = t("noReportHint");                                     // 就地提示
                    return;                                                                  // 结束
                }
                if (form.text.trim().length < 8) {                                         // 太短
                    formError.value = t("noFacts");                                          // 就地提示
                    return;                                                                  // 结束
                }
                formError.value = "";                                                      // 清错误
                busy.value = true;                                                         // 标记忙碌
                try {
                    const data = await UI.post("/api/engine/analyze", {                       // 请求分析
                        text: form.text,                                                       // 案情
                        case_type: form.case_type,                                             // 案由（auto 或具体）
                        claimant: form.claimant,                                               // 申请人
                        respondent: form.respondent,                                           // 对方
                        date: form.date,                                                       // 日期
                    });
                    report.value = data;                                                     // 保存报告
                    Object.keys(checked).forEach(function (k) {
                        delete checked[k];
                    });         // 清空旧勾选
                    UI.toast(t("saved"), "ok");                                              // 成功提示
                } catch (e) {                                                              // 失败
                    UI.toast(e.message, "error");                                            // 提示
                } finally {                                                                // 收尾
                    busy.value = false;                                                      // 解除忙碌
                }
            }

            function toggleEvidence(item) {                                              // 勾选证据
                checked[item.id] = !checked[item.id];                                       // 取反
            }

            function copyChecklist() {                                                   // 复制证据清单
                if (!report.value) {
                    return;
                }                                             // 无报告
                const rows = report.value.evidence.map(function (e) {                       // 逐条
                    return (checked[e.id] ? "[x] " : "[ ] ") + localText(e.en, e.zh);         // 勾选状态 + 名称
                });
                UI.copy(rows.join("\n"));                                                  // 复制到剪贴板
            }

            function downloadReport() {                                                  // 导出报告
                if (!report.value) {
                    return;
                }                                             // 无报告
                UI.download("legal-aid-report.json", JSON.stringify(report.value, null, 2), "application/json");  // 下载 JSON
            }

            function openTemplate(doc) {                                                 // 预览文书
                const body = localText(doc.body_en, doc.body_zh);                          // 取对应语言正文
                UI.modal({
                    title: localText(doc.name_en, doc.name_zh),                              // 标题
                    wide: true,                                                              // 宽版弹窗
                    html: '<pre style="white-space:pre-wrap;font-family:ui-monospace,Consolas,monospace;font-size:12.5px;line-height:1.7;max-height:58vh;overflow:auto">' + UI.escape(body) + "</pre>",  // 正文（转义）
                    actions: [
                        {
                            id: "copy", label: "Copy", kind: "ghost", onClick: function () {
                                UI.copy(body);
                            }
                        },  // 复制
                        {id: "close", label: "Close", kind: "primary"},                      // 关闭
                    ],
                });
            }

            function downloadTemplate(doc) {                                             // 下载文书
                const body = localText(doc.body_en, doc.body_zh);                          // 对应语言正文
                UI.download("legal-" + doc.id + ".txt", body, "text/plain");               // 触发下载
            }

            async function refreshTemplates() {                                          // 用当前案情重新生成文书
                if (!report.value) {
                    return;
                }                                             // 无报告
                try {
                    const data = await UI.get("/api/engine/templates?case_type=" + encodeURIComponent(report.value.category) +
                        "&amount=" + encodeURIComponent(report.value.amount) +
                        "&claimant=" + encodeURIComponent(form.claimant) +
                        "&respondent=" + encodeURIComponent(form.respondent) +
                        "&date=" + encodeURIComponent(form.date) +
                        "&text=" + encodeURIComponent(form.text.slice(0, 1200)));              // 请求
                    report.value.templates = data.templates;                                  // 更新模板
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 法条库
            async function loadLibrary() {                                               // 加载法条
                libBusy.value = true;                                                      // 标记忙碌
                try {
                    let url = "/api/engine/statutes";                                        // 基础地址
                    const params = [];                                                       // 查询参数
                    if (libQuery.value.trim()) {
                        params.push("q=" + encodeURIComponent(libQuery.value.trim()));
                    }  // 关键词
                    if (libCase.value) {
                        params.push("case=" + libCase.value);
                    }              // 案由
                    if (params.length) {
                        url += "?" + params.join("&");
                    }                     // 拼接
                    const data = await UI.get(url);                                          // 请求
                    library.value = data.statutes;                                           // 列表
                    libraryMeta.value = {total: data.total, builtin: data.builtin, categories: data.categories};  // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    libBusy.value = false;
                }                                         // 解除忙碌
            }

            function clearFilter() {                                                     // 清空检索条件
                libQuery.value = "";                                                       // 清关键词
                libCase.value = "";                                                        // 清案由
                loadLibrary();                                                             // 重新加载
            }

            async function addStatute() {                                                // 管理员新增法条
                if (!newStatute.article.trim() || !(newStatute.law_zh.trim() || newStatute.law_en.trim())) {  // 校验
                    UI.toast(t("lawName") + " / " + t("articleNo"), "warn");                  // 提示
                    return;                                                                  // 结束
                }
                try {
                    await UI.post("/api/engine/statutes", {                                   // 请求
                        law_en: newStatute.law_en, law_zh: newStatute.law_zh,                   // 法律名称
                        article: newStatute.article,                                            // 条文号
                        title_en: newStatute.title_en, title_zh: newStatute.title_zh,           // 标题
                        summary_en: newStatute.summary_en, summary_zh: newStatute.summary_zh,   // 要点
                        tags: [newStatute.tags],                                                // 案由
                        keywords: newStatute.keywords,                                          // 关键词
                    });
                    UI.toast(t("saved"), "ok");                                              // 提示
                    newStatute.law_en = "";
                    newStatute.law_zh = "";
                    newStatute.article = "";   // 清表单
                    newStatute.title_en = "";
                    newStatute.title_zh = "";                       // 清标题
                    newStatute.summary_en = "";
                    newStatute.summary_zh = "";                   // 清要点
                    newStatute.keywords = "";                                                 // 清关键词
                    await loadLibrary();                                                     // 刷新列表
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteStatute(item) {                                         // 删除自定义法条
                const ok = await UI.confirm(t("deleteStatute"), localText(item.title_en, item.title_zh));  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/engine/statutes/" + encodeURIComponent(item.id));      // 请求
                    UI.toast(t("deleted"), "ok");                                            // 提示
                    await loadLibrary();                                                     // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 历史
            async function loadHistory() {                                               // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                        // 请求
                    history.value = data.history || [];                                       // 保存
                } catch (e) { /* 游客或未登录时静默失败 */
                }
            }

            function openHistory(item) {                                                 // 用历史记录回填表单
                form.text = item.text || "";                                               // 案情
                form.case_type = item.category || "auto";                                  // 案由
                page.value = "consult";                                                    // 回主页面
                UI.toast(t("step1"), "ok");                                                // 提示
            }

            async function deleteRecord(item) {                                          // 删除历史
                const ok = await UI.confirm(t("navHistory"), localText(item.summary_en, item.summary_zh));  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 删除
                    history.value = history.value.filter(function (h) {
                        return h.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 修改密码
                if (pwdForm.new_password.length < 6) {                                     // 前端校验
                    UI.toast(t("newPassword"), "warn");                                      // 提示
                    return;                                                                  // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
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
                const id = await UI.modal({
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {  // 确认
                                payload.username = box.querySelector("#cu-name").value;              // 用户名
                                payload.password = box.querySelector("#cu-pass").value;              // 密码
                                payload.display_name = box.querySelector("#cu-display").value;        // 显示名
                                payload.role = box.querySelector("#cu-role").value;                  // 角色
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

            async function toggleActive(account) {                                       // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + account.id, {active: !account.active});  // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function resetUserPassword(account) {                                  // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");        // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + account.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteUser(account) {                                         // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));          // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/admin/users/" + account.id);                          // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadAudit() {                                                 // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }           // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function exportAudit() {                                               // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                        // 触发下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadStats() {                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                     // 请求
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
            onMounted(async function () {                                                // 挂载后执行
                UI.onUnauthorized = handleUnauthorized;                                    // 注册 401 回调
                UI.setTheme(theme.value);                                                  // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                 // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                     // 拉元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent", m.accent);
                    }      // 主色
                    if (m.accent2) {
                        document.documentElement.style.setProperty("--accent-2", m.accent2);
                    }   // 辅色
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                    }  // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                       // 已有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验会话
                        await afterLogin(me.user);                                            // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                        // 失效则清掉
                }
            });

            function hexToSoft(hex) {                                                    // 十六进制转淡色背景
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(146,64,14,0.14)";
                }                                 // 默认琥珀色
                const n = parseInt(m[1], 16);                                              // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回
            }

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                form, report, busy, sampleIndex, samples: SAMPLES, checked, formError,     // 表单 / 结果
                library, libraryMeta, libQuery, libCase, libBusy, newStatute,              // 法条库
                history, users, userStats, audit, stats, pwdForm, feedback,                // 历史 / 管理
                isAdmin, pageTitle, navGroups, distChart, evidenceDone, evidenceTotal, templateNames,  // 计算属性
                toggleLang, toggleTheme, go, initials, categoryName, localText, lines,      // 工具
                submitAuth, logout, loadSample, resetForm, analyze, toggleEvidence,         // 主流程
                copyChecklist, downloadReport, openTemplate, downloadTemplate, refreshTemplates,  // 结果操作
                loadLibrary, clearFilter, addStatute, deleteStatute,                        // 法条库操作
                loadHistory, openHistory, deleteRecord,                                     // 历史
                updatePassword, submitFeedback,                                             // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,          // 用户管理
                loadAudit, exportAudit, loadStats, actionBars,                              // 审计 / 统计
            };                                                                           // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">§</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 23</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('consultSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('librarySub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('step3') }}</span></div></div>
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
      <div class="brand-mark">§</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 23 · Legal aid</div>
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
      <!-- ================= 案情分析 ================= -->
      <section v-if="page === 'consult'" class="fade-in">
        <div class="page-head">
          <h2>{{ t('consultTitle') }}</h2>
          <p>{{ t('consultSub') }}</p>
        </div>
        <div class="banner warn-tint">
          <span class="dot warn"></span>{{ t('disclaimer') }}
        </div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('caseInput') }}</div>
              <div class="spacer"></div>
              <span class="tiny faint">{{ meta.port }} · {{ t('offline') }}</span>
            </div>
            <div class="field">
              <label class="label">{{ t('samples') }}</label>
              <div class="samples">
                <button class="sample" v-for="(s, i) in samples" :key="i" :class="{ on: sampleIndex === i }" @click="loadSample(i)">
                  {{ lang === 'zh' ? s.name_zh : s.name_en }}
                </button>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('caseText') }}</label>
              <textarea class="textarea tall" v-model="form.text" :placeholder="t('casePlaceholder')"></textarea>
              <div class="editor-foot"><span>{{ form.text.length }} chars</span><span class="mono" v-if="form.case_type !== 'auto'">{{ categoryName(form.case_type) }}</span></div>
            </div>
            <div class="grid cols-2 tight">
              <div class="field">
                <label class="label">{{ t('caseType') }}</label>
                <select class="select" v-model="form.case_type">
                  <option value="auto">{{ t('autoDetect') }}</option>
                  <option value="labor">{{ t('labor') }}</option>
                  <option value="rental">{{ t('rental') }}</option>
                  <option value="consumer">{{ t('consumer') }}</option>
                </select>
              </div>
              <div class="field">
                <label class="label">{{ t('date') }}</label>
                <input class="input" v-model="form.date" placeholder="2026-12-08" />
              </div>
              <div class="field">
                <label class="label">{{ t('claimant') }}</label>
                <input class="input" v-model="form.claimant" />
              </div>
              <div class="field">
                <label class="label">{{ t('respondent') }}</label>
                <input class="input" v-model="form.respondent" />
              </div>
            </div>
            <div class="field-error" v-if="formError">{{ formError }}</div>
            <div class="row wrap">
              <button class="btn primary" @click="analyze" :disabled="busy">{{ busy ? t('analyzing') : t('analyze') }}</button>
              <button class="btn ghost" @click="resetForm">{{ t('reset') }}</button>
              <span class="faint small">{{ t('privacy') }}</span>
            </div>
          </div>

          <div class="card">
            <div class="empty" v-if="!report">
              <div class="big">§</div>
              <div class="bold">{{ t('noReport') }}</div>
              <div class="small">{{ t('noReportHint') }}</div>
              <div class="col mt-16" style="width:100%;max-width:360px;text-align:left">
                <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
                <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
                <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
              </div>
            </div>
            <div v-else class="fade-in">
              <div class="result-head">
                <div class="ring" v-html="UI.donut(report.confidence, { size: 104, stroke: 10, color: 'var(--accent)' })"></div>
                <div class="summary">
                  <h3>{{ lang === 'zh' ? report.summary_zh : report.summary_en }}</h3>
                  <div class="score-meta">
                    <span class="chip accent">{{ t('cause') }}: {{ lang === 'zh' ? report.category_zh : report.category_en }}</span>
                    <span class="chip" v-if="report.amount > 0">{{ t('amount') }} ¥{{ UI.fmt(report.amount, 2) }}</span>
                    <span class="chip" v-if="report.manual_override">{{ t('override') }}</span>
                    <span class="chip">{{ report.statute_total }} {{ t('statuteCount') }}</span>
                  </div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('distribution') }}</div>
              <div v-html="distChart"></div>
              <div class="tiny faint">{{ t('predicted') }}: {{ categoryName(report.predicted) }} · {{ t('confidence') }} {{ UI.pct(report.confidence) }}</div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('evidenceFound') }}</div>
              <div class="tag-list" v-if="report.facts.length">
                <span class="chip accent" v-for="f in report.facts" :key="f.id">{{ lang === 'zh' ? f.zh : f.en }}</span>
              </div>
              <div class="small faint" v-else>{{ t('noFacts') }}</div>
              <div class="tag-list mt-8" v-if="report.keywords.length">
                <span class="chip tiny" v-for="(k, i) in report.keywords" :key="i">{{ k }}</span>
              </div>
              <div class="row mt-16">
                <button class="btn sm ghost" @click="downloadReport">{{ t('exportReport') }}</button>
                <button class="btn sm ghost" @click="refreshTemplates">{{ t('templates') }} ↻</button>
              </div>
            </div>
          </div>
        </div>

        <template v-if="report">
          <div class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('statutes') }}</div>
              <div class="spacer"></div>
              <span class="tiny faint">{{ report.statutes.length }} / {{ report.statute_total }}</span>
            </div>
            <div class="statute-list">
              <div class="statute" v-for="s in report.statutes" :key="s.id">
                <div class="between">
                  <div class="law">
                    <span class="chip accent">{{ lang === 'zh' ? s.law_zh : s.law_en }}</span>
                    <b>{{ s.article }}</b>
                  </div>
                  <div class="row" style="gap:6px">
                    <span class="chip" v-if="s.from_rule">{{ t('fromRule') }}</span>
                    <span class="chip" :class="s.relevance > 0.6 ? 'ok' : ''">{{ t('relevance') }} {{ UI.pct(s.relevance) }}</span>
                  </div>
                </div>
                <div class="stitle">{{ lang === 'zh' ? s.title_zh : s.title_en }}</div>
                <div class="stext">{{ lang === 'zh' ? s.summary_zh : s.summary_en }}</div>
                <div class="bar thin"><i :style="{ width: Math.min(100, s.relevance * 100) + '%' }"></i></div>
              </div>
            </div>
          </div>

          <div class="grid cols-2 mt-16">
            <div class="card">
              <div class="card-title mb-8">{{ t('timeline') }}</div>
              <div class="timeline">
                <div class="tl-item stage" v-for="stage in report.timeline" :key="stage.stage">
                  <div class="between">
                    <div class="t"><span class="stage-no">{{ stage.stage }}</span>{{ lang === 'zh' ? stage.title_zh : stage.title_en }}</div>
                    <span class="chip">{{ lang === 'zh' ? stage.window_zh : stage.window_en }}</span>
                  </div>
                  <ul class="actions">
                    <li v-for="(a, i) in (lang === 'zh' ? stage.actions_zh : stage.actions_en)" :key="i">{{ a }}</li>
                  </ul>
                  <div class="deadline">⏱ {{ lang === 'zh' ? stage.deadline_zh : stage.deadline_en }}</div>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('risks') }}</div>
              <div class="risk" v-for="(r, i) in report.risks" :key="i" :class="r.level">
                <span class="chip" :class="r.level === 'high' ? 'danger' : (r.level === 'medium' ? 'warn' : '')">{{ t(r.level) }}</span>
                <div>
                  <div class="small">{{ lang === 'zh' ? r.zh : r.en }}</div>
                  <div class="tiny faint" v-if="r.trigger">{{ r.trigger }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('templates') }}</div>
              <div class="doc" v-for="doc in report.templates" :key="doc.id">
                <div class="doc-name">{{ templateNames[doc.id] }}</div>
                <div class="row" style="gap:6px">
                  <button class="btn sm ghost" @click="openTemplate(doc)">{{ t('preview') }}</button>
                  <button class="btn sm" @click="downloadTemplate(doc)">{{ t('download') }}</button>
                </div>
              </div>
            </div>
          </div>

          <div class="card mt-16">
            <div class="card-head">
              <div class="card-title">{{ t('evidence') }}</div>
              <div class="spacer"></div>
              <span class="chip" :class="evidenceDone === evidenceTotal ? 'ok' : ''">{{ evidenceDone }} / {{ evidenceTotal }} {{ t('collected') }}</span>
              <button class="btn sm ghost" @click="copyChecklist">{{ t('copyChecklist') }}</button>
            </div>
            <div class="small faint mb-8">{{ t('evidenceHint') }}</div>
            <div class="checklist">
              <label class="check-item" v-for="e in report.evidence" :key="e.id" :class="{ done: checked[e.id] }">
                <input type="checkbox" :checked="checked[e.id]" @change="toggleEvidence(e)" />
                <span class="check-text">{{ lang === 'zh' ? e.zh : e.en }}</span>
                <span class="chip tiny" v-if="!e.required">{{ t('extraEvidence') }}</span>
              </label>
            </div>
            <div class="bar mt-12"><i :style="{ width: (evidenceTotal ? (evidenceDone / evidenceTotal * 100) : 0) + '%' }"></i></div>
          </div>
        </template>
      </section>

      <!-- ================= 法条库 ================= -->
      <section v-if="page === 'library'" class="fade-in">
        <div class="page-head"><h2>{{ t('libraryTitle') }}</h2><p>{{ t('librarySub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;flex:1;min-width:220px">
              <label class="label">{{ t('search') }}</label>
              <input class="input" v-model="libQuery" :placeholder="t('searchPlaceholder')" @keydown.enter="loadLibrary" />
            </div>
            <div class="field" style="margin:0;min-width:170px">
              <label class="label">{{ t('caseType') }}</label>
              <select class="select" v-model="libCase" @change="loadLibrary">
                <option value="">{{ t('allCases') }}</option>
                <option value="labor">{{ t('labor') }}</option>
                <option value="rental">{{ t('rental') }}</option>
                <option value="consumer">{{ t('consumer') }}</option>
              </select>
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="loadLibrary" :disabled="libBusy">{{ t('search') }}</button>
            <button class="btn ghost" @click="clearFilter">{{ t('clearFilter') }}</button>
          </div>
          <div class="tiny faint mt-8">{{ libraryMeta.total }} {{ t('statuteCount') }} · {{ libraryMeta.builtin }} {{ t('builtin') }}</div>
        </div>
        <div class="grid cols-2">
          <div class="card statute-card" v-for="s in library" :key="s.id">
            <div class="between">
              <div class="law">
                <span class="chip accent">{{ lang === 'zh' ? s.law_zh : s.law_en }}</span>
                <b>{{ s.article }}</b>
              </div>
              <div class="row" style="gap:6px">
                <span class="chip" :class="s.custom ? 'warn' : ''">{{ s.custom ? t('custom') : t('builtin') }}</span>
                <button class="btn sm danger" v-if="s.custom && isAdmin" @click="deleteStatute(s)">{{ t('deleteStatute') }}</button>
              </div>
            </div>
            <div class="stitle">{{ lang === 'zh' ? s.title_zh : s.title_en }}</div>
            <div class="stext">{{ lang === 'zh' ? s.summary_zh : s.summary_en }}</div>
            <div class="tag-list mt-8">
              <span class="chip tiny" v-for="tag in s.tags" :key="tag">{{ t(tag) }}</span>
            </div>
          </div>
          <div class="empty" v-if="!library.length" style="grid-column:1/-1">
            <div class="big">▤</div><div class="small">{{ t('noHistory') }}</div>
          </div>
        </div>

        <div class="card mt-16" v-if="isAdmin">
          <div class="card-title mb-8">{{ t('addStatute') }}</div>
          <div class="grid cols-2 tight">
            <div class="field"><label class="label">{{ t('lawName') }} (ZH)</label><input class="input" v-model="newStatute.law_zh" /></div>
            <div class="field"><label class="label">{{ t('lawName') }} (EN)</label><input class="input" v-model="newStatute.law_en" /></div>
            <div class="field"><label class="label">{{ t('articleNo') }}</label><input class="input" v-model="newStatute.article" placeholder="Art. 99" /></div>
            <div class="field"><label class="label">{{ t('caseType') }}</label>
              <select class="select" v-model="newStatute.tags">
                <option value="labor">{{ t('labor') }}</option>
                <option value="rental">{{ t('rental') }}</option>
                <option value="consumer">{{ t('consumer') }}</option>
              </select>
            </div>
            <div class="field"><label class="label">{{ t('titleZh') }}</label><input class="input" v-model="newStatute.title_zh" /></div>
            <div class="field"><label class="label">{{ t('titleEn') }}</label><input class="input" v-model="newStatute.title_en" /></div>
            <div class="field"><label class="label">{{ t('summaryZh') }}</label><textarea class="textarea" v-model="newStatute.summary_zh"></textarea></div>
            <div class="field"><label class="label">{{ t('summaryEn') }}</label><textarea class="textarea" v-model="newStatute.summary_en"></textarea></div>
          </div>
          <button class="btn primary mt-8" @click="addStatute">{{ t('addStatute') }}</button>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.length">
            <div class="big">◷</div><div class="small">{{ t('noHistory') }}</div>
            <button class="btn primary mt-12" @click="go('consult')">{{ t('openLibrary') }}</button>
          </div>
          <div class="timeline" v-else>
            <div class="tl-item" v-for="h in history" :key="h.id">
              <div class="between">
                <div class="t">{{ UI.fmtDate(h.at) }} · {{ lang === 'zh' ? h.category_zh : h.category_en || h.category }} · {{ UI.pct(h.confidence) }}</div>
                <div class="row" style="gap:6px">
                  <button class="btn sm ghost" @click="openHistory(h)">{{ t('step1') }}</button>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('deleteStatute') }}</button>
                </div>
              </div>
              <div class="c">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
              <div class="tiny faint mono">{{ (h.facts || []).join(' · ') }}</div>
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
              <dt>{{ t('date') }}</dt><dd>{{ user.created_at }}</dd>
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
          <div class="small faint mt-8">{{ t('disclaimer') }}</div>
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
            <thead><tr><th>{{ t('user') }}</th><th>{{ t('role') }}</th><th>{{ t('active') }}</th><th>{{ t('date') }}</th><th></th></tr></thead>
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
