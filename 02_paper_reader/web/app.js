// app.js —— “学术论文阅读助手”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，右上角一键切换中文）；
// 2. Vue 应用：登录/注册 → 论文工作台（摘要 / 思维导图 / 术语 / 问答）→ 历史 → 设置 → 管理端；
// 3. 所有请求都走 UI.request，统一附带令牌、统一错误提示、401 自动回登录页；
// 4. 图表全部用 UI 自带的 SVG 工具（离线、零依赖），思维导图由本文件布局函数生成。
//
// 为什么用 in-DOM 模板字符串：项目要求“双击 EXE 就能跑”，没有 Node 构建链，
// 所以把模板写成字符串，交给 vue.global.prod.js 自带的运行时编译器解析。

(function () {                                                                   // IIFE：隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式：提前暴露拼写与作用域错误

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构需要的 Vue API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navWorkbench: "Workbench",
            navReader: "Read a paper",
            navHistory: "History",  // 学生端导航
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            navSettings: "Settings",  // 管理端与设置
            readerTitle: "Read a paper",
            readerSub: "Paste a full paper (or load the built-in sample). Every result below is traceable to a numbered sentence.",  // 页面说明
            paperInput: "Paper text",
            paperTitle: "Title (optional)",
            loadSample: "Load sample paper",  // 输入区
            analyze: "Analyze paper",
            analyzing: "Analyzing…",
            clear: "Clear",
            privacy: "Fully offline: TF-IDF, LSA, TextRank and BM25 run locally.",  // 按钮与提示
            words: "words",
            sentences: "sentences",
            sections: "sections",
            chars: "characters",  // 计数单位
            emptyTitle: "No analysis yet",
            emptyHint: "Load the built-in paper or paste your own text (at least 200 characters).",  // 空状态
            step1: "Paste the paper text",
            step2: "Read the summaries and the mind map",
            step3: "Ask the paper a question",  // 三步引导
            tabSummary: "Summary",
            tabMindmap: "Mind map",
            tabGlossary: "Glossary",
            tabQA: "Ask the paper",  // 结果标签页
            oneLiner: "In one sentence",
            beginner: "Beginner summary",
            expert: "Expert summary",  // 摘要区
            contributions: "Core contributions",
            contribution: "Contribution",  // 贡献
            methodFlow: "Method pipeline",
            limitations: "Limitations",
            futureWork: "Future work",  // 方法与局限
            quotes: "Citable sentences",
            roleMix: "Sentence roles",
            roleHint: "Naive Bayes + cue words + section prior classify every sentence.",  // 金句与角色
            citation: "Citation",
            sentenceNo: "Sentence",
            score: "Score",
            confidence: "Confidence",  // 通用字段
            section: "Section",
            evidence: "Evidence",  // 通用字段
            noContrib: "No contribution-like sentence was detected.",
            noQuotes: "No citable sentence was detected.",  // 空提示
            mindHint: "Click a node to inspect it. The tree is built from real sections, TF-IDF terms and central sentences.",  // 导图提示
            nodeInfo: "Node detail",
            linkedSentence: "Linked sentence",
            noLinked: "This node has no linked sentence.",  // 节点详情
            root: "Paper",
            branch: "Section",
            leaf: "Leaf",  // 层级名
            glossaryTitle: "Term glossary",
            glossarySub: "Terms ranked by TF-IDF weight, with bilingual definitions and first appearance.",  // 术语表
            term: "Term",
            meaning: "Meaning",
            firstSeen: "First seen",
            weight: "Weight",
            appears: "sentences",  // 术语字段
            qaTitle: "Ask the paper",
            qaSub: "Answers are quoted from numbered sentences. If the paper does not cover it, the assistant says so.",  // 问答说明
            askPlaceholder: "e.g. What is the median relative error on the gravitation benchmark?",
            ask: "Ask",
            asking: "Retrieving…",  // 问答输入
            suggestions: "Try these",
            answer: "Answer",
            citations: "Citations",
            noCitations: "No citation: the paper does not mention it.",  // 问答结果
            retrieval: "Retrieval",
            bm25: "BM25 (lexical)",
            lsa: "LSA (semantic)",
            combined: "Combined",  // 检索分解
            keywordsUsed: "Query terms",
            notMentioned: "Not mentioned in the paper",  // 检索细节
            exportMd: "Export Markdown",
            copied: "Copied",
            copy: "Copy",  // 导出
            historyTitle: "History",
            historySub: "Every analysis is stored for this account. Reopen it to keep asking questions.",  // 历史
            noHistory: "No analysis yet.",
            open: "Open",
            delete: "Delete",
            deleted: "Deleted",  // 历史操作
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",  // 设置
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",  // 改密
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",  // 改密结果
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",  // 偏好
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",  // 反馈
            methodTitle: "AI methods used",
            about: "About this build",  // 方法清单
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",  // 管理：用户
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Student",  // 用户字段
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",  // 用户操作
            userCreated: "User created",
            saved: "Saved",  // 提示
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",  // 审计
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",  // 审计字段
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
            createAccount: "Create an account",  // 认证
            authTitle: "A paper that reads itself back to you.",
            authSub: "Paste a paper and get summaries, a navigable concept map, a bilingual glossary and citation-backed answers.",  // 登录页文案
            authPoint1: "Summaries grounded in numbered sentences",
            authPoint2: "Mind map from sections, terms and central sentences",
            authPoint3: "BM25 + LSA answers that admit when the paper is silent",  // 卖点
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 表单
            haveAccount: "Already have an account?",
            noAccount: "New here?",
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",  // 页脚与状态
            welcomeUser: "Signed in as",
            createdAt: "Created",
            guestNote: "Sign in to save history",  // 其它
            sampleNote: "Built-in sample: AI-Newton",
            methodCount: "methods",  // 其它
            lsaVariance: "LSA explained variance",
            avgLen: "Avg sentence length",
            vocab: "Vocabulary",  // 统计条
            loadFailed: "Could not load the sample paper.",  // 错误
            needText: "Please paste at least 200 characters first.",  // 校验
            analyzingNote: "Sentence-level analysis can take a second or two.",  // 提示
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navWorkbench: "工作台",
            navReader: "阅读论文",
            navHistory: "历史记录",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            navSettings: "设置",
            readerTitle: "阅读论文",
            readerSub: "粘贴论文全文（或载入内置示例）。下方每个结论都能回溯到带编号的原文句子。",
            paperInput: "论文正文",
            paperTitle: "标题（可选）",
            loadSample: "载入示例论文",
            analyze: "开始分析",
            analyzing: "分析中…",
            clear: "清空",
            privacy: "全程离线：TF-IDF、LSA、TextRank、BM25 均在本机计算。",
            words: "词",
            sentences: "句",
            sections: "节",
            chars: "字符",
            emptyTitle: "还没有分析结果",
            emptyHint: "载入内置论文，或粘贴你自己的文本（至少 200 字符）。",
            step1: "粘贴论文正文",
            step2: "阅读摘要与思维导图",
            step3: "向论文提问",
            tabSummary: "摘要",
            tabMindmap: "思维导图",
            tabGlossary: "术语表",
            tabQA: "论文问答",
            oneLiner: "一句话总结",
            beginner: "入门版摘要",
            expert: "专家版摘要",
            contributions: "核心贡献",
            contribution: "贡献",
            methodFlow: "方法流程",
            limitations: "局限",
            futureWork: "未来工作",
            quotes: "可引用金句",
            roleMix: "句子角色分布",
            roleHint: "朴素贝叶斯 + 线索词 + 小节先验共同判定每句话的角色。",
            citation: "引用",
            sentenceNo: "句子",
            score: "分数",
            confidence: "置信度",
            section: "小节",
            evidence: "证据",
            noContrib: "没有检测到“贡献型”句子。",
            noQuotes: "没有检测到可引用的金句。",
            mindHint: "点击节点查看详情。树由真实小节、TF-IDF 术语与核心句构成。",
            nodeInfo: "节点详情",
            linkedSentence: "关联句子",
            noLinked: "该节点没有关联句子。",
            root: "论文",
            branch: "小节",
            leaf: "叶子",
            glossaryTitle: "术语表",
            glossarySub: "按 TF-IDF 权重排序的术语，附双语释义与首次出现位置。",
            term: "术语",
            meaning: "释义",
            firstSeen: "首次出现",
            weight: "权重",
            appears: "句",
            qaTitle: "向论文提问",
            qaSub: "答案来自带编号的原文句子；论文没写的内容会明确说明“未提及”。",
            askPlaceholder: "例如：引力求实验中的中位相对误差是多少？",
            ask: "提问",
            asking: "检索中…",
            suggestions: "可以这样问",
            answer: "回答",
            citations: "引用",
            noCitations: "没有引用：论文未提及该问题。",
            retrieval: "检索得分",
            bm25: "BM25（词面）",
            lsa: "LSA（语义）",
            combined: "综合",
            keywordsUsed: "查询词",
            notMentioned: "论文未提及",
            exportMd: "导出 Markdown",
            copied: "已复制",
            copy: "复制",
            historyTitle: "历史记录",
            historySub: "每次分析都会保存在当前账号下，可随时重新打开继续提问。",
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
            userRole: "学生",
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            saved: "已保存",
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
            authTitle: "让论文把它自己讲给你听。",
            authSub: "粘贴论文，得到摘要、可点击的概念地图、双语术语表，以及带句子引用的问答。",
            authPoint1: "摘要严格来自带编号的原文句子",
            authPoint2: "由小节、术语与核心句生成的思维导图",
            authPoint3: "BM25 + LSA 双通道检索，没写的会承认",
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
            createdAt: "创建于",
            guestNote: "登录后可保存历史",
            sampleNote: "内置示例：AI-Newton",
            methodCount: "种方法",
            lsaVariance: "LSA 解释方差",
            avgLen: "平均句长",
            vocab: "词表大小",
            loadFailed: "示例论文加载失败。",
            needText: "请先粘贴至少 200 字符的论文正文。",
            analyzingNote: "句子级分析可能需要一两秒。",
        },
    };                                                                             // 字典结束

    // -------------------------------------------------------------- 推荐问题
    const SUGGESTIONS = {
        en: [                                                                        // 英文推荐问题
            "What is the median relative error on the gravitation benchmark?",
            "How does the system build concepts from trajectories?",
            "Why does the system fail on some configurations?",
            "What ablation results are reported?",
            "What future work do the authors propose?",
        ],
        zh: [                                                                        // 中文推荐问题（会自动桥接成英文关键词）
            "引力求实验的中位相对误差是多少？",
            "系统是怎么从轨迹里构建概念的？",
            "系统为什么会失败？",
            "消融实验说明了什么？",
            "作者提出的未来工作是什么？",
        ],
    };

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建 Vue 应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Paper Reading Assistant",
                name_zh: "学术论文阅读助手",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17832,
                version: "1.0.0",
                accent: "#7c5cff",
                accent2: "#ff7ab6"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言：默认英文
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("reader");                                                 // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 阅读器状态
            const paperText = ref("");                                                  // 论文正文
            const paperTitle = ref("");                                                 // 标题（可选）
            const sampleBusy = ref(false);                                              // 示例加载中
            const analyzing = ref(false);                                               // 分析中
            const report = ref(null);                                                   // 分析结果
            const digest = ref("");                                                     // 文本指纹（问答复用缓存）
            const tab = ref("summary");                                                 // 结果标签页

            // ---------------- 思维导图状态
            const selectedNode = ref(null);                                             // 选中的节点

            // ---------------- 问答状态
            const question = ref("");                                                   // 问题输入
            const askBusy = ref(false);                                                 // 检索中
            const answer = ref(null);                                                   // 回答结果

            // ---------------- 历史 / 管理状态
            const history = ref([]);                                                    // 历史记录
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一文本
                return lang.value === "zh" ? (zh || en) : (en || zh);                     // 按语言返回
            };
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {                                                             // 页面 → 翻译键
                    reader: "readerTitle", history: "historyTitle", settings: "settingsTitle",  // 学生端
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats",          // 管理端
                };                                                                        // 映射结束
                return t(map[page.value] || "readerTitle");                               // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边栏导航
                const groups = [{                                                         // 第一组：学生端
                    label: t("navWorkbench"),                                               // 分组名
                    items: [                                                                // 导航项
                        {id: "reader", icon: "✎", key: "navReader"},                        // 阅读论文
                        {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                    ],
                }];                                                                       // 第一组结束
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({                                                           // 管理组
                        label: t("navAdmin"),                                                 // 分组名
                        items: [                                                              // 三个管理页
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const suggestions = computed(function () {                                  // 推荐问题
                return SUGGESTIONS[lang.value] || SUGGESTIONS.en;                          // 按语言
            });
            const roleChart = computed(function () {                                    // 句子角色柱状图
                if (!report.value) {
                    return "";
                }                                          // 无结果
                const items = report.value.roles.map(function (r) {                        // 转成图表数据
                    return {label: lang.value === "zh" ? r.zh : r.en, value: r.count};      // 标签与数量
                });
                return UI.barChart(items, {width: 620, height: 200});                    // 画柱状图
            });
            const statChips = computed(function () {                                    // 顶部统计条
                if (!report.value) {
                    return [];
                }                                          // 无结果
                const s = report.value.stats || {};                                        // 统计对象
                return [                                                                   // 组装
                    {k: t("words"), v: report.value.word_count},                            // 词数
                    {k: t("sentences"), v: report.value.sentence_count},                    // 句数
                    {k: t("sections"), v: report.value.section_count},                      // 小节数
                    {k: t("vocab"), v: s.vocab},                                            // 词表
                    {k: t("avgLen"), v: s.avg_sentence_words + " " + t("words")},            // 平均句长
                    {
                        k: t("lsaVariance"), v: (report.value.lsa_explained || []).map(function (r) {
                            return Math.round(r * 100) + "%";
                        }).join(" / ")
                    },  // LSA 方差
                ];
            });

            // ---------------- 通用方法
            function toggleLang() {                                                      // 切换中英文
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住偏好
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 html lang
            }

            function toggleTheme() {                                                     // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function go(target) {                                                        // 页面跳转
                page.value = target;                                                       // 设置页面
                if (target === "history") {
                    loadHistory();
                }                               // 历史需要刷新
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
            function mdLite(text) {                                                      // 极简 Markdown 渲染（只支持 **加粗** 与换行）
                const safe = UI.escape(text || "");                                        // 先转义，防 XSS
                return safe                                                               // 返回 HTML
                    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")                                // 加粗
                    .replace(/\n/g, "<br>");                                                 // 换行
            }

            function pct(value) {
                return UI.pct(value, 0);
            }                             // 百分比显示

            // ---------------- 认证
            async function submitAuth() {                                                // 登录 / 注册
                if (!authForm.username.trim() || authForm.password.length < 6) {           // 前端校验
                    UI.toast("username required, password >= 6 chars", "warn");              // 提示
                    return;                                                                  // 中断
                }
                authBusy.value = true;                                                     // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                  // 登录体
                        ? {username: authForm.username, password: authForm.password}          // 两字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                 // 保存令牌
                    user.value = data.user;                                                  // 保存用户
                    page.value = "reader";                                                   // 进入工作台
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                    await loadHistory();                                                     // 预取历史
                } catch (e) {
                    UI.toast(e.message, "error");                                            // 错误提示
                } finally {
                    authBusy.value = false;                                                  // 解除忙碌
                }
            }

            async function logout() {                                                    // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }
                UI.setToken("");                                                           // 清令牌
                user.value = null;                                                         // 清用户
                report.value = null;                                                       // 清结果
                answer.value = null;                                                       // 清问答
                page.value = "reader";                                                     // 回工作台
            }

            function handleUnauthorized() {                                              // 401 回调
                user.value = null;                                                         // 回登录页
                UI.toast("Session expired, please sign in again", "warn");                 // 提示
            }

            // ---------------- 论文分析
            async function loadSample() {                                                // 载入内置示例
                sampleBusy.value = true;                                                   // 忙碌
                try {
                    const data = await UI.get("/api/engine/paper/sample");                   // 请求示例
                    paperText.value = data.text;                                             // 填正文
                    paperTitle.value = "";                                                   // 标题交给后端自动识别
                    UI.toast(t("sampleNote") + " · " + data.word_count + " " + t("words"), "ok");  // 提示
                } catch (e) {
                    UI.toast(t("loadFailed"), "error");                                       // 错误
                } finally {
                    sampleBusy.value = false;                                                 // 解除忙碌
                }
            }

            function clearAll() {                                                        // 清空工作台
                paperText.value = "";                                                       // 清正文
                paperTitle.value = "";                                                      // 清标题
                report.value = null;                                                        // 清结果
                digest.value = "";                                                          // 清指纹
                answer.value = null;                                                        // 清问答
                selectedNode.value = null;                                                  // 清选中节点
            }

            async function analyze() {                                                   // 执行分析
                if (paperText.value.trim().length < 200) {                                  // 前端校验
                    UI.toast(t("needText"), "warn");                                          // 提示
                    return;                                                                   // 中断
                }
                analyzing.value = true;                                                     // 忙碌
                answer.value = null;                                                        // 旧的问答作废
                selectedNode.value = null;                                                  // 旧的节点作废
                try {
                    const data = await UI.post("/api/engine/analyze", {text: paperText.value, title: paperTitle.value});  // 请求
                    report.value = data;                                                      // 保存结果
                    digest.value = data.digest || "";                                         // 保存指纹
                    tab.value = "summary";                                                    // 回到摘要页
                    UI.toast(t("saved") + " · " + data.sentence_count + " " + t("sentences"), "ok");  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                             // 错误
                } finally {
                    analyzing.value = false;                                                  // 解除忙碌
                }
            }

            function exportMarkdown() {                                                  // 导出 Markdown
                if (!report.value) {
                    return;
                }                                              // 无结果
                const r = report.value;                                                     // 简写
                const zh = lang.value === "zh";                                             // 是否中文
                const lines = [];                                                           // 行缓冲
                lines.push("# " + r.title);                                                 // 标题
                lines.push("");                                                             // 空行
                lines.push("> " + (zh ? r.one_liner_zh : r.one_liner_en));                   // 一句话总结
                lines.push("");                                                             // 空行
                lines.push("## " + t("beginner"));                                           // 入门版
                lines.push(zh ? r.beginner_zh : r.beginner_en);                              // 正文
                lines.push("");                                                             // 空行
                lines.push("## " + t("expert"));                                             // 专家版
                lines.push(zh ? r.expert_zh : r.expert_en);                                  // 正文
                lines.push("");                                                             // 空行
                lines.push("## " + t("contributions"));                                      // 贡献
                r.contributions.forEach(function (c) {                                       // 遍历
                    lines.push("- **(S" + c.sentence_id + ")** " + c.quote);                   // 引用 + 编号
                });
                lines.push("");                                                             // 空行
                lines.push("## " + t("methodFlow"));                                         // 方法流程
                r.method_steps.forEach(function (s) {                                        // 遍历
                    lines.push(s.step + ". **" + s.title_en + "** — " + s.detail_en);          // 步骤
                });
                lines.push("");                                                             // 空行
                lines.push("## " + t("glossary"));                                           // 术语表
                lines.push("| " + t("term") + " | " + t("meaning") + " | " + t("weight") + " |");  // 表头
                lines.push("|---|---|---|");                                                 // 分隔
                r.glossary.forEach(function (g) {                                            // 遍历
                    lines.push("| " + g.term + " | " + (zh ? g.zh : g.term) + " | " + g.weight + " |");  // 一行
                });
                lines.push("");                                                             // 空行
                lines.push("## " + t("limitations"));                                        // 局限
                r.limitations.forEach(function (l) {
                    lines.push("- (S" + l.sentence_id + ") " + l.quote);
                });  // 列表
                lines.push("");                                                             // 空行
                lines.push("## " + t("futureWork"));                                         // 未来工作
                r.future_work.forEach(function (f) {
                    lines.push("- (S" + f.sentence_id + ") " + f.quote);
                });  // 列表
                lines.push("");                                                             // 空行
                lines.push("## " + t("quotes"));                                             // 金句
                r.quotes.forEach(function (q) {
                    lines.push("> " + q.quote + "  \n> — S" + q.sentence_id + ", " + q.section);
                });  // 引用块
                UI.download("paper-reading-report.md", lines.join("\n"), "text/markdown");   // 下载
                UI.toast(t("exportMd"), "ok");                                               // 提示
            }

            // ---------------- 思维导图
            function mindLayout() {                                                      // 计算导图布局
                if (!report.value || !report.value.mindmap) {
                    return null;
                }                // 无数据
                const nodes = report.value.mindmap.nodes;                                   // 全部节点
                const root = nodes.find(function (n) {
                    return n.level === 0;
                });             // 根节点
                const branches = nodes.filter(function (n) {
                    return n.level === 1;
                });        // 分支
                const W = 980, H = 580;                                                     // 画布尺寸
                const cx = W / 2, cy = H / 2;                                               // 圆心
                const pos = {};                                                             // id → 坐标
                pos[root.id] = {x: cx, y: cy};                                            // 根在中心
                branches.forEach(function (b, i) {                                           // 分支沿椭圆分布
                    const angle = -Math.PI / 2 + (i * 2 * Math.PI) / Math.max(1, branches.length);  // 均分角度
                    pos[b.id] = {x: cx + Math.cos(angle) * 265, y: cy + Math.sin(angle) * 190, angle: angle};  // 记录坐标与角度
                });
                const leaves = nodes.filter(function (n) {
                    return n.level === 2;
                });          // 叶子
                leaves.forEach(function (lf, i) {                                             // 叶子挂在分支外侧
                    const base = pos[lf.parent] || {x: cx, y: cy, angle: 0};                  // 父坐标
                    const siblings = leaves.filter(function (x) {
                        return x.parent === lf.parent;
                    });  // 同父兄弟
                    const idx = siblings.indexOf(lf);                                           // 在兄弟中的序号
                    const spread = 0.34;                                                        // 张开角
                    const angle = (base.angle || 0) + (idx - (siblings.length - 1) / 2) * spread;  // 叶角度
                    pos[lf.id] = {x: base.x + Math.cos(angle) * 150, y: base.y + Math.sin(angle) * 120};  // 叶坐标
                });
                return {W: W, H: H, pos: pos, nodes: nodes, root: root, branches: branches, leaves: leaves};  // 返回布局
            }

            const mindSvg = computed(function () {                                        // 生成 SVG 字符串
                const layout = mindLayout();                                                // 计算布局
                if (!layout) {
                    return "";
                }                                                 // 空
                const zh = lang.value === "zh";                                             // 是否中文
                const sel = selectedNode.value ? selectedNode.value.id : "";                 // 选中 id
                let svg = '<svg viewBox="0 0 ' + layout.W + " " + layout.H + '" class="mind-svg" role="img">';  // 开始
                layout.nodes.forEach(function (n) {                                          // 画连线
                    if (!n.parent || !layout.pos[n.parent]) {
                        return;
                    }                        // 根没有父
                    const a = layout.pos[n.parent], b = layout.pos[n.id];                      // 两端坐标
                    svg += '<line class="mm-link lvl' + n.level + '" x1="' + a.x.toFixed(1) + '" y1="' + a.y.toFixed(1) + '" x2="' + b.x.toFixed(1) + '" y2="' + b.y.toFixed(1) + '"/>';  // 连线
                });
                layout.nodes.forEach(function (n) {                                          // 画节点
                    const p = layout.pos[n.id];                                                // 坐标
                    if (!p) {
                        return;
                    }                                                        // 无坐标
                    const label = zh ? n.label_zh : n.label_en;                                // 标签
                    const short = label.length > 26 ? label.slice(0, 26) + "…" : label;         // 截断
                    const r = n.level === 0 ? 13 : (n.level === 1 ? 9 : 5);                     // 半径按层级
                    const cls = "mm-node lvl" + n.level + (sel === n.id ? " on" : "");          // 样式类
                    svg += '<g class="' + cls + '" data-id="' + n.id + '">';                    // 分组（可点击）
                    svg += '<circle cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="' + r + '"/>';  // 圆
                    if (n.level < 2) {                                                          // 根与分支显示文字
                        const anchor = n.level === 0 ? "middle" : (p.x > layout.W / 2 ? "start" : "end");  // 左右对齐
                        const dx = n.level === 0 ? 0 : (p.x > layout.W / 2 ? 14 : -14);           // 文字偏移
                        const dy = n.level === 0 ? -20 : 4;                                       // 纵向偏移
                        svg += '<text x="' + (p.x + dx).toFixed(1) + '" y="' + (p.y + dy).toFixed(1) + '" text-anchor="' + anchor + '">' + UI.escape(short) + "</text>";  // 文字
                    }
                    if (n.sentence_id) {                                                        // 有引用时加一个小角标
                        svg += '<text class="mm-cite" x="' + (p.x + 8).toFixed(1) + '" y="' + (p.y - 8).toFixed(1) + '">S' + n.sentence_id + "</text>";  // 角标
                    }
                    svg += "<title>" + UI.escape(label) + "</title>";                            // 悬停提示
                    svg += "</g>";                                                              // 分组结束
                });
                return svg + "</svg>";                                                        // 结束
            });

            function onMindClick(event) {                                                // 导图点击（事件委托）
                const el = event.target.closest ? event.target.closest("[data-id]") : null;  // 找最近的带 data-id 的元素
                if (!el || !report.value) {
                    return;
                }                                       // 没点到节点
                const id = el.getAttribute("data-id");                                      // 节点 id
                const node = report.value.mindmap.nodes.find(function (n) {
                    return n.id === id;
                });  // 查找节点
                selectedNode.value = node || null;                                          // 记录选中
                if (node && node.sentence_id) {                                             // 有引用句子
                    nextTick(function () {                                                    // 等渲染完
                        const target = document.getElementById("sent-" + node.sentence_id);      // 找句子元素
                        if (target) {
                            target.scrollIntoView({block: "nearest"});
                        }             // 滚动到可见
                    });
                }
            }

            function nodeSentence(node) {                                               // 取节点关联句子
                if (!node || !node.sentence_id || !report.value) {
                    return null;
                }           // 无引用
                return report.value.sentences.find(function (s) {
                    return s.id === node.sentence_id;
                });  // 查找
            }

            function levelLabel(level) {                                                // 层级名
                return level === 0 ? t("root") : (level === 1 ? t("branch") : t("leaf"));   // 三种
            }

            // ---------------- 论文问答
            async function ask(text) {                                                  // 提问
                const q = (text !== undefined ? text : question.value).trim();             // 取问题
                if (!q || askBusy.value) {
                    return;
                }                                        // 空或忙碌
                if (!report.value) {                                                       // 还没分析
                    UI.toast(t("emptyHint"), "warn");                                        // 提示
                    return;                                                                  // 中断
                }
                askBusy.value = true;                                                      // 忙碌
                try {
                    const data = await UI.post("/api/engine/ask", {
                        question: q,
                        digest: digest.value,
                        text: paperText.value,
                        lang: lang.value
                    });  // 请求
                    answer.value = data;                                                     // 保存回答
                    if (text !== undefined) {
                        question.value = q;
                    }                          // 点击建议时同步输入框
                } catch (e) {
                    UI.toast(e.message, "error");                                            // 错误
                } finally {
                    askBusy.value = false;                                                   // 解除忙碌
                }
            }

            function copyQuote(c) {                                                     // 复制引用
                UI.copy("[S" + c.id + "] " + c.text);                                      // 带编号复制
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                        // 请求
                    history.value = data.items || [];                                        // 保存
                } catch (e) { /* 静默失败，避免打扰阅读 */
                }
            }

            async function openRecord(item) {                                           // 重新打开一条历史
                paperText.value = item.text || "";                                         // 填正文
                paperTitle.value = item.title || "";                                       // 填标题
                page.value = "reader";                                                     // 切回工作台
                await analyze();                                                           // 立即重新分析
            }

            async function deleteRecord(item) {                                          // 删除历史
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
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
                    return;                                                                  // 中断
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                  // 更新令牌
                    pwdForm.old_password = "";                                                // 清表单
                    pwdForm.new_password = "";                                                // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function submitFeedback() {                                            // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                    // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                 // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                            // 请求
                    users.value = data.users;                                                 // 用户
                    userStats.value = data.stats;                                             // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function createUser() {                                                // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                                // 弹窗
                    title: t("createUser"),                                                   // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                     // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                    // 确认
                            onClick: function (box) {                                             // 读取表单
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;      // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
                            },
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                // 取消
                try {
                    await UI.post("/api/admin/users", payload);                               // 请求
                    UI.toast(t("userCreated"), "ok");                                         // 提示
                    await loadUsers();                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function toggleActive(u) {                                              // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function resetUserPassword(u) {                                         // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");          // 输入
                if (!value) {
                    return;
                }                                                      // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                                // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function deleteUser(u) {                                                 // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));            // 确认
                if (!ok) {
                    return;
                }                                                         // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                  // 请求
                    await loadUsers();                                                         // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function loadAudit() {                                                   // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }             // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                  // 错误
            }

            async function exportAudit() {                                                 // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                            // 二进制
                    const url = URL.createObjectURL(blob);                                     // 临时地址
                    const a = document.createElement("a");                                     // 链接
                    a.href = url;                                                              // 地址
                    a.download = "audit.csv";                                                   // 文件名
                    a.click();                                                                  // 触发下载
                    URL.revokeObjectURL(url);                                                   // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                 // 错误
            }

            async function loadStats() {                                                    // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                        // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                   // 错误
            }

            function actionBars() {                                                         // 动作分布柱状图
                if (!stats.value) {
                    return "";
                }                                              // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                        // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                    // 挂载后执行
                UI.onUnauthorized = handleUnauthorized;                                        // 注册 401 回调
                UI.setTheme(theme.value);                                                      // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                      // 应用语言
                try {
                    const m = await UI.get("/api/meta");                                         // 拉元信息
                    meta.value = m;                                                              // 保存
                    document.title = localText(m.name_en, m.name_zh);                            // 页面标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#7c5cff");  // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#ff7ab6");  // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                           // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                   // 校验会话
                        user.value = me.user;                                                      // 保存用户
                        await loadHistory();                                                       // 预取历史
                    } catch (e) {
                        UI.setToken("");
                    }                                             // 失效则清掉
                }
            });

            function hexToSoft(hex) {                                                        // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                                 // 匹配
                if (!m) {
                    return "rgba(124,92,255,0.14)";
                }                                    // 默认
                const n = parseInt(m[1], 16);                                                  // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                    // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                             // 返回
            }

            // ---------------- 暴露给模板
            return {                                                                         // setup 返回值
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,  // 基础
                paperText, paperTitle, sampleBusy, analyzing, report, digest, tab,              // 阅读器
                selectedNode, question, askBusy, answer, suggestions,                           // 导图 / 问答
                history, users, userStats, audit, stats, pwdForm, feedback,                     // 历史 / 管理
                isAdmin, pageTitle, navGroups, roleChart, statChips,                            // 计算属性
                toggleLang, toggleTheme, go, initials, mdLite, pct,                             // 工具
                submitAuth, logout, loadSample, clearAll, analyze, exportMarkdown,              // 认证与分析
                mindSvg, onMindClick, nodeSentence, levelLabel,                                 // 导图
                ask, copyQuote,                                                                 // 问答
                loadHistory, openRecord, deleteRecord,                                          // 历史
                updatePassword, submitFeedback,                                                 // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,             // 管理：用户
                loadAudit, exportAudit, loadStats, actionBars,                                  // 管理：审计 / 统计
            };                                                                               // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">PR</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 02</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('oneLiner') }} · {{ t('tabSummary') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('tabMindmap') }} · {{ t('tabGlossary') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('qaSub') }}</span></div></div>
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
      <div class="brand-mark">PR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 02 · Paper Reader</div>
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
      <button class="btn sm ghost" @click="toggleLang" :title="t('language')">{{ lang === 'en' ? '中文' : 'EN' }}</button>
      <button class="icon-btn" @click="toggleTheme" :title="t('theme')">{{ theme === 'dark' ? '☀' : '☾' }}</button>
    </header>

    <main class="content">
      <!-- ================= 阅读工作台 ================= -->
      <section v-if="page === 'reader'" class="fade-in">
        <div class="page-head"><h2>{{ t('readerTitle') }}</h2><p>{{ t('readerSub') }}</p></div>

        <div class="card mb-16">
          <div class="card-head">
            <div class="card-title">{{ t('paperInput') }}</div>
            <div class="spacer"></div>
            <button class="btn sm ghost" @click="loadSample" :disabled="sampleBusy">{{ sampleBusy ? t('pleaseWait') : t('loadSample') }}</button>
          </div>
          <div class="field" style="margin-bottom:10px">
            <input class="input" v-model="paperTitle" :placeholder="t('paperTitle')" />
          </div>
          <textarea class="editor paper-editor" v-model="paperText" spellcheck="false" :placeholder="t('emptyHint')"></textarea>
          <div class="editor-foot">
            <span>{{ paperText.length }} {{ t('chars') }} · {{ paperText.trim() ? paperText.trim().split(/\\s+/).length : 0 }} {{ t('words') }}</span>
            <span class="mono" v-if="report">{{ report.sentence_count }} {{ t('sentences') }} · {{ report.section_count }} {{ t('sections') }}</span>
          </div>
          <div class="row wrap mt-8">
            <button class="btn primary" @click="analyze" :disabled="analyzing">{{ analyzing ? t('analyzing') : t('analyze') }}</button>
            <button class="btn ghost" @click="clearAll">{{ t('clear') }}</button>
            <button class="btn ghost" v-if="report" @click="exportMarkdown">{{ t('exportMd') }}</button>
            <span class="faint small">{{ t('privacy') }}</span>
          </div>
        </div>

        <div class="card" v-if="!report">
          <div class="empty">
            <div class="big">⌘</div>
            <div class="bold">{{ t('emptyTitle') }}</div>
            <div class="small">{{ t('emptyHint') }}</div>
            <div class="col mt-16" style="width:100%;max-width:360px;text-align:left">
              <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
              <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
              <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
            </div>
            <button class="btn primary mt-16" @click="loadSample">{{ t('loadSample') }}</button>
          </div>
        </div>

        <div v-else class="fade-in">
          <div class="hero">
            <div class="hero-title" v-html="mdLite(report.one_liner_en && lang === 'zh' ? report.one_liner_zh : report.one_liner_en)"></div>
            <div class="stat-strip">
              <div class="stat-mini" v-for="(s, i) in statChips" :key="i"><div class="k">{{ s.k }}</div><div class="v">{{ s.v }}</div></div>
            </div>
          </div>

          <div class="tabs">
            <button :class="{ on: tab === 'summary' }" @click="tab = 'summary'">{{ t('tabSummary') }}</button>
            <button :class="{ on: tab === 'mindmap' }" @click="tab = 'mindmap'">{{ t('tabMindmap') }}</button>
            <button :class="{ on: tab === 'glossary' }" @click="tab = 'glossary'">{{ t('tabGlossary') }}</button>
            <button :class="{ on: tab === 'qa' }" @click="tab = 'qa'">{{ t('tabQA') }}</button>
          </div>

          <!-- ---------- 摘要 ---------- -->
          <div v-if="tab === 'summary'" class="fade-in">
            <div class="grid cols-2 mb-16">
              <div class="card">
                <div class="card-title mb-8">{{ t('beginner') }}</div>
                <div class="prose" v-html="mdLite(lang === 'zh' ? report.beginner_zh : report.beginner_en)"></div>
              </div>
              <div class="card">
                <div class="card-title mb-8">{{ t('expert') }}</div>
                <div class="prose" v-html="mdLite(lang === 'zh' ? report.expert_zh : report.expert_en)"></div>
              </div>
            </div>

            <div class="card mb-16">
              <div class="between mb-8">
                <div class="card-title">{{ t('contributions') }}</div>
                <span class="chip">{{ report.contributions.length }}</span>
              </div>
              <div class="empty small" v-if="!report.contributions.length">{{ t('noContrib') }}</div>
              <div class="contrib" v-for="c in report.contributions" :key="c.sentence_id">
                <div class="contrib-head">
                  <span class="num">{{ c.index }}</span>
                  <span class="chip accent">{{ lang === 'zh' ? c.tag_zh : c.tag_en }}</span>
                  <span class="chip">S{{ c.sentence_id }}</span>
                  <span class="chip">{{ lang === 'zh' ? c.section_zh : c.section }}</span>
                  <span class="spacer"></span>
                  <span class="tiny faint">{{ t('score') }} {{ c.score }}</span>
                </div>
                <blockquote class="quote">{{ c.quote }}</blockquote>
                <div class="tiny faint">{{ lang === 'zh' ? c.note_zh : c.note_en }}</div>
              </div>
            </div>

            <div class="grid side mb-16">
              <div class="card">
                <div class="card-title mb-8">{{ t('methodFlow') }}</div>
                <div class="steps">
                  <div class="step" v-for="s in report.method_steps" :key="s.sentence_id">
                    <div class="step-no">{{ s.step }}</div>
                    <div>
                      <div class="step-title">{{ lang === 'zh' ? s.title_zh : s.title_en }} <span class="chip tiny-chip">S{{ s.sentence_id }}</span></div>
                      <div class="step-body">{{ lang === 'zh' ? s.detail_zh : s.detail_en }}</div>
                    </div>
                  </div>
                </div>
              </div>
              <div class="card">
                <div class="card-title mb-8">{{ t('roleMix') }}</div>
                <div class="small faint mb-8">{{ t('roleHint') }}</div>
                <div v-html="roleChart"></div>
                <div class="divider"></div>
                <div class="card-title mb-8">{{ t('limitations') }}</div>
                <div class="limit" v-for="l in report.limitations" :key="'l' + l.sentence_id">
                  <div class="between"><span class="chip warn">{{ lang === 'zh' ? l.kind_zh : l.kind_en }}</span><span class="tiny faint">S{{ l.sentence_id }}</span></div>
                  <div class="small mt-8">{{ l.quote }}</div>
                </div>
                <div class="empty small" v-if="!report.limitations.length">—</div>
                <div class="divider"></div>
                <div class="card-title mb-8">{{ t('futureWork') }}</div>
                <div class="small muted" v-for="f in report.future_work" :key="'f' + f.sentence_id">• S{{ f.sentence_id }} — {{ f.quote }}</div>
              </div>
            </div>

            <div class="card">
              <div class="card-title mb-8">{{ t('quotes') }}</div>
              <div class="empty small" v-if="!report.quotes.length">{{ t('noQuotes') }}</div>
              <div class="quote-grid">
                <div class="quote-card" v-for="q in report.quotes" :key="q.sentence_id">
                  <div class="q-text">“{{ q.quote }}”</div>
                  <div class="between mt-8">
                    <span class="chip">S{{ q.sentence_id }} · {{ lang === 'zh' ? '第 ' + q.sentence_id + ' 句' : q.section }}</span>
                    <button class="btn sm ghost" @click="copyQuote({ id: q.sentence_id, text: q.quote })">{{ t('copy') }}</button>
                  </div>
                  <div class="tiny faint mt-8">{{ lang === 'zh' ? q.why_zh : q.why_en }}</div>
                </div>
              </div>
            </div>
          </div>

          <!-- ---------- 思维导图 ---------- -->
          <div v-if="tab === 'mindmap'" class="fade-in">
            <div class="grid side">
              <div class="card">
                <div class="between mb-8">
                  <div class="card-title">{{ t('tabMindmap') }}</div>
                  <span class="tiny faint">{{ report.mindmap.nodes.length }} nodes</span>
                </div>
                <div class="small faint mb-8">{{ t('mindHint') }}</div>
                <div class="mindmap" @click="onMindClick" v-html="mindSvg"></div>
              </div>
              <div class="card">
                <div class="card-title mb-8">{{ t('nodeInfo') }}</div>
                <div class="empty small" v-if="!selectedNode">—</div>
                <div v-else>
                  <div class="chip accent mb-8">{{ levelLabel(selectedNode.level) }}</div>
                  <div class="bold">{{ lang === 'zh' ? selectedNode.label_zh : selectedNode.label_en }}</div>
                  <div class="small muted mt-8">{{ lang === 'zh' ? selectedNode.hint_zh : selectedNode.hint_en }}</div>
                  <div class="divider"></div>
                  <div class="card-title mb-8">{{ t('linkedSentence') }}</div>
                  <div class="small" v-if="nodeSentence(selectedNode)">S{{ nodeSentence(selectedNode).id }} · {{ lang === 'zh' ? nodeSentence(selectedNode).section_zh : nodeSentence(selectedNode).section }}<br>{{ nodeSentence(selectedNode).text }}</div>
                  <div class="small faint" v-else>{{ t('noLinked') }}</div>
                </div>
                <div class="divider"></div>
                <div class="card-title mb-8">{{ t('section') }}</div>
                <div class="sec-row" v-for="s in report.sections" :key="s.name">
                  <span>{{ lang === 'zh' ? s.name_zh : s.name }}</span>
                  <span class="tiny faint">{{ s.sentences }} {{ t('sentences') }} · {{ s.words }} {{ t('words') }}</span>
                </div>
              </div>
            </div>
          </div>

          <!-- ---------- 术语表 ---------- -->
          <div v-if="tab === 'glossary'" class="fade-in">
            <div class="card">
              <div class="card-title mb-8">{{ t('glossaryTitle') }}</div>
              <div class="small faint mb-16">{{ t('glossarySub') }}</div>
              <div class="grid cols-2">
                <div class="term-card" v-for="g in report.glossary" :key="g.term">
                  <div class="between">
                    <div class="term-name">{{ g.term }} <span class="faint">/ {{ g.zh }}</span></div>
                    <span class="chip">S{{ g.sentence_id }}</span>
                  </div>
                  <div class="small muted mt-8">{{ lang === 'zh' ? g.def_zh : g.def_en }}</div>
                  <div class="bar mt-8"><i :style="{ width: Math.max(4, g.weight * 100) + '%' }"></i></div>
                  <div class="between mt-8">
                    <span class="tiny faint">{{ t('appears') }}: {{ g.count }}</span>
                    <span class="tiny faint">{{ t('firstSeen') }}: {{ lang === 'zh' ? g.section_zh : g.section }}</span>
                  </div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('weight') }} · top 24</div>
              <div class="tag-list">
                <span class="chip" v-for="k in report.keywords" :key="k.term">{{ k.term }} <b class="hl">{{ k.weight }}</b></span>
              </div>
            </div>
          </div>

          <!-- ---------- 问答 ---------- -->
          <div v-if="tab === 'qa'" class="fade-in">
            <div class="card mb-16">
              <div class="card-title mb-8">{{ t('qaTitle') }}</div>
              <div class="small faint mb-12">{{ t('qaSub') }}</div>
              <div class="composer">
                <input class="input" v-model="question" :placeholder="t('askPlaceholder')" @keydown.enter="ask()" />
                <button class="btn primary" @click="ask()" :disabled="askBusy || !question.trim()">{{ askBusy ? t('asking') : t('ask') }}</button>
              </div>
              <div class="quick mt-12">
                <button v-for="(s, i) in suggestions" :key="i" @click="ask(s)">{{ s }}</button>
              </div>
            </div>

            <div class="card" v-if="answer">
              <div class="between mb-8">
                <div class="card-title">{{ t('answer') }}</div>
                <span class="chip" :class="answer.found ? 'ok' : 'warn'">{{ answer.found ? t('combined') + ' ' + answer.best_score : t('notMentioned') }}</span>
              </div>
              <div class="prose" v-html="mdLite(lang === 'zh' ? answer.answer_zh : answer.answer_en)"></div>
              <div class="tag-list mt-12">
                <span class="chip" v-for="(w, i) in answer.query_terms" :key="i">{{ w }}</span>
              </div>
              <div class="divider" v-if="answer.citations.length"></div>
              <div class="card-title mb-8" v-if="answer.citations.length">{{ t('citations') }}</div>
              <div class="cite-card" v-for="c in answer.citations" :key="c.id">
                <div class="between">
                  <span class="chip accent">S{{ c.id }}</span>
                  <span class="tiny faint">{{ lang === 'zh' ? c.section_zh : c.section }}</span>
                </div>
                <div class="small mt-8">{{ c.text }}</div>
                <div class="meter-row mt-8">
                  <span class="name">{{ t('bm25') }}</span>
                  <div class="bar"><i :style="{ width: Math.max(2, c.bm25 * 100) + '%' }"></i></div>
                  <span class="val">{{ Math.round(c.bm25 * 100) }}</span>
                </div>
                <div class="meter-row">
                  <span class="name">{{ t('lsa') }}</span>
                  <div class="bar"><i :style="{ width: Math.max(2, c.lsa * 100) + '%' }"></i></div>
                  <span class="val">{{ Math.round(c.lsa * 100) }}</span>
                </div>
                <button class="btn sm ghost mt-8" @click="copyQuote(c)">{{ t('copy') }}</button>
              </div>
              <div class="empty small" v-if="!answer.citations.length">{{ t('noCitations') }}</div>
            </div>
            <div class="card" v-else>
              <div class="empty"><div class="big">?</div><div class="small">{{ t('suggestions') }}</div></div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ history.length }} {{ t('totalRecords') }}</div>
            <button class="btn sm" @click="loadHistory">{{ t('open') }}</button>
          </div>
          <div class="empty" v-if="!history.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
          <table class="table" v-else>
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('paperTitle') }}</th><th>{{ t('sentences') }}</th><th>{{ t('oneLiner') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="h in history" :key="h.id">
                <td class="small faint nowrap">{{ UI.fmtDate(h.created_at) }}</td>
                <td class="small bold">{{ h.title }}</td>
                <td class="small">{{ h.sentences }}</td>
                <td class="small muted">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</td>
                <td class="right"><div class="actions">
                  <button class="btn sm" @click="openRecord(h)">{{ t('open') }}</button>
                  <button class="btn sm danger" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div></td>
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
    });                                                                             // 应用配置结束

    app.mount("#app");                                                              // 挂载到 #app
})();                                                                             // IIFE 结束
