// app.js —— 智能文档问答系统（RAG）前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
// 1. 登录 / 注册；
// 2. 问答工作台（文档选择、提问、引用卡、来源高亮、置信度仪表）；
// 3. 检索调试（每个 chunk 的 BM25 / LSA / 融合分数）；
// 4. 内置评测（命中率 / 引用覆盖率 / 拒答准确率）；
// 5. 历史、设置；
// 6. 管理员：用户、审计、统计。
//
// 所有请求都走 UI.request：自动附带 Bearer 令牌、解包 {ok,data}、401 自动回到登录页。

(function () {                                                                   // IIFE 隔离作用域，避免污染全局
    "use strict";                                                                  // 严格模式，提前暴露拼写错误

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用 Vue API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navAsk: "Ask the document",
            navDebug: "Retrieval debug",
            navEval: "Evaluation",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            askTitle: "Ask with evidence, not with guesses",
            askSub: "The answer is extracted from the selected document. Every claim carries a chunk id, a section and the original quote.",
            document: "Document",
            selectDoc: "Select a document",
            builtin: "Built-in",
            custom: "Custom",
            chunksCount: "chunks",
            charsCount: "chars",
            sectionsCount: "sections",
            addDoc: "Paste a document",
            docTitle: "Document title",
            docText: "Document text (200–30000 characters)",
            saveDoc: "Add to library",
            docHint: "A pasted document is chunked with the same 320/40 rule and indexed locally.",
            docAdded: "Document indexed",
            refreshDocs: "Refresh",
            askPlaceholder: "Ask something that the document can answer…",
            ask: "Ask",
            asking: "Retrieving…",
            clearChat: "Clear conversation",
            sampleQuestions: "Try one of these",
            answer: "Answer",
            confidence: "Confidence",
            retrieved: "retrieved",
            noAnswer: "No answer yet",
            noAnswerHint: "Pick a document, then ask a question. The assistant will either answer with citations or refuse honestly.",
            refusalNote: "Low evidence: the system refused instead of guessing.",
            citations: "Citations",
            viewSource: "View source",
            sourceTitle: "Source viewer",
            chunk: "Chunk",
            section: "Section",
            matchedSentence: "Matched sentence",
            close: "Close",
            quote: "Original text",
            sourceViewer: "Document source",
            sourceHint: "Click any chunk to open the full text with the passage highlighted.",
            confidenceParts: "Why this confidence",
            partDensity: "Score density",
            partCoverage: "Query coverage",
            partMargin: "Top-1 margin",
            partSupport: "Citation support",
            weights: "Hybrid weights",
            weightBm25: "BM25 (lexical)",
            weightLsa: "LSA (semantic)",
            thresholdNote: "If the fused score or query coverage is too low, the assistant refuses.",
            topChunks: "Top retrieved chunks",
            unknownEntities: "Entities not found in the document",
            answerEn: "English answer",
            answerZh: "Chinese answer",
            searchTerms: "Query terms",
            debugTitle: "Retrieval debug",
            debugSub: "Every chunk is scored twice: BM25 for exact terms, LSA for meaning. The fused score decides the ranking.",
            debugQuery: "Query",
            runDebug: "Run retrieval",
            debugEmpty: "Enter a query to inspect all chunk scores.",
            rank: "Rank",
            chunkCol: "Chunk",
            preview: "Preview",
            explained: "LSA explained variance",
            chunkConfig: "Chunking",
            debugHint: "Scores are normalized per query before fusion, so the top chunk always has a normalized score of 1.00.",
            evalTitle: "Built-in evaluation",
            evalSub: "10 questions: 8 answerable, 2 deliberately outside the document. Metrics are computed live.",
            runEval: "Run evaluation",
            evalEmpty: "Run the evaluation to compute hit rate, citation coverage and refusal accuracy.",
            hitRate: "Retrieval hit rate",
            citationCoverage: "Citation coverage",
            refusalAccuracy: "Refusal accuracy",
            avgConfidence: "Average confidence",
            expected: "Expected section",
            hit: "Hit@3",
            cited: "Cited",
            found: "Answered",
            questionCol: "Question",
            passed: "pass",
            failed: "fail",
            both: "Both languages",
            english: "English",
            chinese: "中文",
            evalNote: "Hit rate and citation coverage use the 8 answerable questions; refusal accuracy uses the 2 unanswerable ones.",
            historyTitle: "Question history",
            historySub: "Questions asked by this account, newest first.",
            noHistory: "No questions yet.",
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
            username: "Username",
            password: "Password",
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
            authTitle: "A document assistant that would rather say 'not found'.",
            authSub: "Hybrid BM25 + LSA retrieval, extractive answers and calibrated confidence — with a citation for every sentence.",
            authPoint1: "BM25 + LSA hybrid retrieval",
            authPoint2: "Chunk id, section and original quote for every answer",
            authPoint3: "Honest refusal when the evidence is weak",
            pleaseWait: "Please wait…",
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",
            haveAccount: "Already have an account?",
            noAccount: "New here?",
            online: "Online",
            signOut: "Sign out",
            guestNote: "Sign in to save your question history",
            welcomeUser: "Signed in as",
            createdAt: "Created",
            saved: "Saved",
            offline: "Offline · local computation",
            port: "Port",
            latest: "Latest answer",
            showRefusal: "Refused",
            showFound: "Answered",
            weightHint: "BM25 favours exact terms; LSA favours paraphrases.",
            docStats: "Index statistics",
            totalChunks: "Total chunks",
            lsaDims: "LSA dimensions",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navAsk: "文档问答",
            navDebug: "检索调试",
            navEval: "效果评测",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            askTitle: "带证据回答，而不是凭感觉猜测",
            askSub: "答案从所选文档中抽取；每条结论都带块编号、章节与原文引用。",
            document: "文档",
            selectDoc: "选择文档",
            builtin: "内置",
            custom: "自定义",
            chunksCount: "块",
            charsCount: "字符",
            sectionsCount: "章节",
            addDoc: "粘贴新文档",
            docTitle: "文档标题",
            docText: "文档正文（200–30000 字符）",
            saveDoc: "加入文档库",
            docHint: "粘贴的文档会用同样的 320/40 规则切块，并在本地建立索引。",
            docAdded: "文档已建立索引",
            refreshDocs: "刷新",
            askPlaceholder: "问一个这篇文档能回答的问题…",
            ask: "提问",
            asking: "检索中…",
            clearChat: "清空对话",
            sampleQuestions: "可以试试这些",
            answer: "回答",
            confidence: "置信度",
            retrieved: "已检索",
            noAnswer: "还没有回答",
            noAnswerHint: "先选一篇文档，然后提问。系统会给出带引用的答案，或诚实地拒答。",
            refusalNote: "证据不足：系统选择拒答，而不是编造。",
            citations: "引用",
            viewSource: "查看来源",
            sourceTitle: "来源查看器",
            chunk: "块",
            section: "章节",
            matchedSentence: "命中句",
            close: "关闭",
            quote: "原文",
            sourceViewer: "文档原文",
            sourceHint: "点击任意块可打开全文并高亮对应段落。",
            confidenceParts: "置信度来源",
            partDensity: "分数密度",
            partCoverage: "查询覆盖率",
            partMargin: "头名间距",
            partSupport: "引用支撑",
            weights: "混合权重",
            weightBm25: "BM25（字面）",
            weightLsa: "LSA（语义）",
            thresholdNote: "当融合分数或查询覆盖率过低时，系统会拒答。",
            topChunks: "检索前几名",
            unknownEntities: "文档中不存在的实体",
            answerEn: "英文答案",
            answerZh: "中文答案",
            searchTerms: "查询词",
            debugTitle: "检索调试",
            debugSub: "每个块被评分两次：BM25 看字面命中，LSA 看语义相近；融合分数决定排序。",
            debugQuery: "查询",
            runDebug: "运行检索",
            debugEmpty: "输入查询，查看每个块的分数。",
            rank: "排名",
            chunkCol: "块",
            preview: "预览",
            explained: "LSA 解释方差",
            chunkConfig: "切块参数",
            debugHint: "分数在融合前按查询归一化，因此头名块的归一化分数总是 1.00。",
            evalTitle: "内置评测",
            evalSub: "10 道题：8 道可回答，2 道故意超出文档范围；指标实时计算。",
            runEval: "运行评测",
            evalEmpty: "运行评测后计算命中率、引用覆盖率与拒答准确率。",
            hitRate: "检索命中率",
            citationCoverage: "引用覆盖率",
            refusalAccuracy: "拒答准确率",
            avgConfidence: "平均置信度",
            expected: "期望章节",
            hit: "命中@3",
            cited: "已引用",
            found: "已回答",
            questionCol: "问题",
            passed: "通过",
            failed: "未通过",
            both: "双语",
            english: "English",
            chinese: "中文",
            evalNote: "命中率与引用覆盖率基于 8 道可回答题；拒答准确率基于 2 道不可回答题。",
            historyTitle: "提问历史",
            historySub: "当前账号提过的问题，最新在前。",
            noHistory: "暂无提问记录。",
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
            username: "用户名",
            password: "密码",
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
            authTitle: "一个宁愿说“文档里没有”的文档助手。",
            authSub: "BM25 + LSA 混合检索、抽取式回答与校准后的置信度，每个结论都有引用。",
            authPoint1: "BM25 + LSA 混合检索",
            authPoint2: "每条回答都附块编号、章节与原文",
            authPoint3: "证据不足时诚实拒答",
            pleaseWait: "请稍候…",
            demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026",
            haveAccount: "已有账号？",
            noAccount: "第一次来？",
            online: "在线",
            signOut: "退出",
            guestNote: "登录后可保存提问历史",
            welcomeUser: "当前登录",
            createdAt: "创建于",
            saved: "已保存",
            offline: "离线 · 本地计算",
            port: "端口",
            latest: "最新回答",
            showRefusal: "已拒答",
            showFound: "已回答",
            weightHint: "BM25 偏向字面词，LSA 偏向换句话说的语义。",
            docStats: "索引统计",
            totalChunks: "总块数",
            lsaDims: "LSA 维度",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建 Vue 应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Document RAG Assistant",
                name_zh: "智能文档问答系统（RAG）",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17859,
                version: "1.0.0",
                accent: "#0891b2",
                accent2: "#8b5cf6"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言，默认英文
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("ask");                                                    // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 文档状态
            const documents = ref([]);                                                  // 文档清单
            const selectedDoc = ref("networking");                                      // 当前文档
            const docDetail = ref(null);                                               // 文档全文与块
            const docBusy = ref(false);                                                 // 文档加载中
            const docForm = reactive({title: "", text: ""});                          // 新文档表单
            const docSaving = ref(false);                                               // 保存中
            const showDocForm = ref(false);                                             // 是否展开粘贴表单

            // ---------------- 问答状态
            const question = ref("");                                                   // 问题输入
            const thread = ref([]);                                                     // 多轮问答
            const asking = ref(false);                                                  // 提问中
            const sources = ref([]);                                                    // 来源查看器内容（可选）
            const weightBm25 = ref(0.6);                                                // BM25 权重
            const weightLsa = ref(0.4);                                                 // LSA 权重

            // ---------------- 调试 / 评测状态
            const debugQuery = ref("How does the TCP three-way handshake work?");       // 调试查询默认值
            const debugData = ref(null);                                                // 调试结果
            const debugBusy = ref(false);                                               // 调试中
            const evalData = ref(null);                                                 // 评测结果
            const evalBusy = ref(false);                                                // 评测中
            const evalActive = ref(0);                                                  // 当前查看的语言结果下标

            // ---------------- 历史 / 管理状态
            const history = ref([]);                                                    // 问答历史
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 缺失时回退英文
            };
            const localText = function (en, zh) {                                       // 二选一文本
                return lang.value === "zh" ? zh : en;                                     // 按语言返回
            };
            const currentDoc = computed(function () {                                   // 当前文档的元数据
                return documents.value.find(function (d) {
                    return d.id === selectedDoc.value;
                }) || null;  // 查找
            });
            const latest = computed(function () {                                       // 最新一轮回答
                return thread.value.length ? thread.value[thread.value.length - 1].result : null;  // 最后一条
            });
            const latestCitations = computed(function () {                              // 最新一轮的当前语言引用
                if (!latest.value) {
                    return [];
                }                                         // 无回答
                return lang.value === "zh" ? latest.value.citations_zh : latest.value.citations_en;  // 按语言
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    ask: "askTitle",
                    debug: "debugTitle",
                    eval: "evalTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "askTitle");                                  // 返回
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [                                                          // 第一组
                    {
                        label: t("navAsk"),                                                   // 分组名
                        items: [                                                              // 项目
                            {id: "ask", icon: "⌕", key: "navAsk"},                            // 问答
                            {id: "debug", icon: "◫", key: "navDebug"},                        // 调试
                            {id: "eval", icon: "◎", key: "navEval"},                          // 评测
                            {id: "history", icon: "◷", key: "navHistory"},                    // 历史
                        ],
                    },
                ];                                                                        // 结束
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({                                                           // 管理组
                        label: t("navAdmin"),                                                 // 名称
                        items: [                                                              // 项目
                            {id: "users", icon: "☷", key: "navUsers"},                       // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                       // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                       // 统计
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const sampleQuestions = computed(function () {                              // 示例问题（双语）
                if (lang.value === "zh") {                                                // 中文
                    return ["TLS 1.3 的完整握手需要几个往返？", "TCP 三次握手包含哪三个报文？", "为什么 HTTP/3 使用 QUIC？"];  // 三条
                }
                return ["How many round trips does a full TLS 1.3 handshake need?", "What are the three messages of the TCP three-way handshake?", "Why does HTTP/3 use QUIC on top of UDP?"];  // 英文三条
            });
            const confidenceColor = computed(function () {                              // 置信度颜色
                if (!latest.value) {
                    return "var(--accent)";
                }                            // 无回答
                const c = latest.value.confidence;                                        // 置信度
                return c >= 0.7 ? "var(--ok)" : (c >= 0.45 ? "var(--warn)" : "var(--danger)");  // 三档
            });
            const weightPercent = computed(function () {                                // 权重百分比展示
                const total = weightBm25.value + weightLsa.value || 1;                     // 总和
                return {
                    bm25: Math.round((weightBm25.value / total) * 100),
                    lsa: Math.round((weightLsa.value / total) * 100)
                };  // 两项
            });

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 记住
                document.documentElement.setAttribute("lang", lang.value);                 // 更新 html lang
                loadDocument();                                                           // 重新加载当前语言原文
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                 // 应用
            }

            function go(target) {                                                       // 页面跳转
                page.value = target;                                                      // 设置页面
                if (target === "history") {
                    loadHistory();
                }                              // 历史刷新
                if (target === "users") {
                    loadUsers();
                }                                  // 用户
                if (target === "audit") {
                    loadAudit();
                }                                  // 审计
                if (target === "stats") {
                    loadStats();
                }                                  // 统计
                if (target === "debug") {
                    runDebug();
                }                                   // 调试默认查询
                window.scrollTo({top: 0, behavior: "smooth"});                          // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                       // 头像首字母
            function citeList(turn) {                                                   // 取某一轮的当前语言引用
                const result = turn.result;                                              // 结果
                return lang.value === "zh" ? result.citations_zh : result.citations_en;    // 按语言
            }

            function answerOf(result) {                                                 // 取当前语言答案
                return lang.value === "zh" ? result.answer_zh : result.answer_en;          // 按语言
            }

            function docTitle(doc) {                                                    // 文档标题
                return localText(doc.title_en, doc.title_zh);                            // 双语
            }

            function esc(text) {
                return UI.escape(text);
            }                              // HTML 转义简写
            function quoteHtml(citation) {                                              // 把引用块转成带高亮的 HTML
                const quote = esc(citation.quote || "");                                  // 先整体转义，防 XSS
                const markText = esc(citation.highlight || "");                           // 命中句也转义
                if (!markText) {
                    return quote;
                }                                          // 没有命中句则原样返回
                return quote.replace(markText, "<mark>" + markText + "</mark>");           // 用真实 mark 标签包裹
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                authBusy.value = true;                                                    // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                 // 登录体
                        ? {username: authForm.username, password: authForm.password}         // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                 // 请求
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {                                                             // 失败
                    UI.toast(e.message, "error");                                           // 提示
                } finally {                                                               // 收尾
                    authBusy.value = false;                                                 // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "ask";                                                       // 回到问答
                await Promise.all([loadDocuments(), loadHistory()]);                      // 并行加载
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }  // 尽力而为
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                thread.value = [];                                                        // 清对话
                page.value = "ask";                                                       // 回首页
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast(t("guestNote"), "warn");                                         // 温和提示
            }

            // ---------------- 文档
            async function loadDocuments() {                                            // 拉取文档清单
                try {
                    const data = await UI.get("/api/engine/documents");                     // 请求
                    documents.value = data.documents || [];                                 // 保存
                    const exists = documents.value.some(function (d) {
                        return d.id === selectedDoc.value;
                    });  // 当前选中是否仍存在
                    if (!exists && documents.value.length) {
                        selectedDoc.value = documents.value[0].id;
                    }      // 回退第一篇
                    await loadDocument();                                                   // 加载原文
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误提示
            }

            async function loadDocument() {                                             // 加载当前文档原文
                if (!selectedDoc.value) {
                    return;
                }                                       // 未选择
                docBusy.value = true;                                                     // 忙碌
                try {
                    docDetail.value = await UI.get("/api/engine/document?doc=" + encodeURIComponent(selectedDoc.value) + "&lang=" + lang.value);  // 请求
                } catch (e) {                                                             // 失败
                    docDetail.value = null;                                                 // 清空
                    UI.toast(e.message, "error");                                           // 提示
                } finally {                                                               // 收尾
                    docBusy.value = false;                                                  // 解除
                }
            }

            function onDocChange() {                                                    // 切换文档
                thread.value = [];                                                        // 清空对话（引用属于旧文档）
                loadDocument();                                                           // 加载新文档
            }

            async function addDocument() {                                              // 新增自定义文档
                const title = docForm.title.trim();                                       // 标题
                const text = docForm.text.trim();                                         // 正文
                if (!title) {
                    UI.toast(t("docTitle"), "warn");
                    return;
                }                   // 校验标题
                if (text.length < 200) {
                    UI.toast(t("docText"), "warn");
                    return;
                }          // 校验正文
                docSaving.value = true;                                                   // 忙碌
                try {
                    const data = await UI.post("/api/engine/document", {title: title, text: text});  // 请求
                    UI.toast(t("docAdded"), "ok");                                          // 提示
                    docForm.title = "";                                                     // 清表单
                    docForm.text = "";                                                      // 清表单
                    showDocForm.value = false;                                              // 收起
                    await loadDocuments();                                                  // 刷新列表
                    selectedDoc.value = data.document.id;                                    // 选中新文档
                    await loadDocument();                                                   // 加载原文
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    docSaving.value = false;
                }                                      // 收尾
            }

            // ---------------- 问答
            async function ask(text) {                                                  // 提问
                const q = (text !== undefined ? text : question.value).trim();             // 取问题
                if (!q) {
                    UI.toast(t("askPlaceholder"), "warn");
                    return;
                }                 // 空问题
                if (asking.value) {
                    return;
                }                                             // 防重复提交
                asking.value = true;                                                      // 忙碌
                try {
                    const data = await UI.post("/api/engine/ask", {                          // 请求
                        question: q,                                                          // 问题
                        doc: selectedDoc.value,                                               // 文档
                        lang: lang.value,                                                     // 语言
                        weight_bm25: weightBm25.value,                                        // BM25 权重
                        weight_lsa: weightLsa.value,                                          // LSA 权重
                    });
                    thread.value.push({question: q, result: data});                        // 加入线程
                    question.value = "";                                                    // 清输入
                    if (!data.found) {
                        UI.toast(t("refusalNote"), "warn");
                    }                 // 拒答提示
                    await nextTick();                                                       // 等 DOM 更新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    asking.value = false;
                }                                         // 收尾
            }

            function clearThread() {                                                    // 清空对话
                thread.value = [];                                                        // 清空
                question.value = "";                                                      // 清输入
            }

            function openSource(citation) {                                             // 打开来源查看器并高亮
                const text = docDetail.value ? docDetail.value.text : citation.quote;      // 全文
                const quote = citation.quote || "";                                       // 引用块
                const idx = text.indexOf(quote);                                          // 定位
                let body = esc(text);                                                     // 默认整篇转义
                if (idx >= 0) {                                                           // 找到了
                    body = esc(text.slice(0, idx)) + "<mark>" + esc(quote) + "</mark>" + esc(text.slice(idx + quote.length));  // 高亮块
                }
                const info = '<div class="row wrap mb-8"><span class="chip accent">' + esc(citation.chunk_id) + "</span>" +
                    '<span class="chip">' + esc(localText(citation.section_en, citation.section_zh)) + "</span>" +
                    '<span class="chip">BM25 ' + UI.fmt(citation.bm25, 2) + "</span>" +
                    '<span class="chip">LSA ' + UI.fmt(citation.lsa, 2) + "</span>" +
                    '<span class="chip">Fused ' + UI.fmt(citation.fused, 2) + "</span></div>" +
                    '<div class="small muted mb-8">' + esc(t("matchedSentence")) + ": " + esc(citation.highlight) + "</div>";  // 元信息
                UI.modal({                                                                // 弹窗
                    title: t("sourceTitle"),                                                // 标题
                    wide: true,                                                             // 宽版
                    html: info + '<div class="source-view">' + body + "</div>",              // 内容
                    actions: [{id: "close", label: t("close"), kind: "primary"}],         // 关闭按钮
                });
            }

            function openChunk(row) {                                                   // 从调试表/来源列表打开某个块
                if (!docDetail.value) {
                    return;
                }                                         // 未加载
                const chunk = docDetail.value.chunks.find(function (c) {
                    return c.id === row.chunk_id;
                });  // 查找块
                if (!chunk) {
                    return;
                }                                                   // 未找到
                openSource({                                                              // 复用来源弹窗
                    chunk_id: chunk.id,                                                     // 块号
                    section_en: chunk.section_en,                                           // 英文章节
                    section_zh: chunk.section_zh,                                           // 中文章节
                    quote: chunk.text,                                                      // 原文
                    highlight: (row.preview || chunk.text).slice(0, 120),                    // 命中句（预览）
                    bm25: row.bm25 || 0,                                                    // 分数
                    lsa: row.lsa || 0,                                                      // 分数
                    fused: row.fused || 0,                                                  // 分数
                });
            }

            function sourceRows() {                                                     // 当前文档的块列表（侧栏）
                return docDetail.value ? docDetail.value.chunks : [];                     // 返回
            }

            // ---------------- 调试
            async function runDebug() {                                                 // 运行检索调试
                if (!debugQuery.value.trim()) {
                    UI.toast(t("debugQuery"), "warn");
                    return;
                }  // 空查询
                debugBusy.value = true;                                                   // 忙碌
                try {
                    debugData.value = await UI.get("/api/engine/debug?q=" + encodeURIComponent(debugQuery.value) + "&doc=" + encodeURIComponent(selectedDoc.value) + "&lang=" + lang.value);  // 请求
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    debugBusy.value = false;
                }                                      // 收尾
            }

            function debugChart() {                                                     // 调试柱状图
                if (!debugData.value) {
                    return "";
                }                                      // 无数据
                const items = debugData.value.rows.slice(0, 12).map(function (r) {
                    return {label: r.chunk_id, value: r.fused};
                });  // 前 12 名
                return UI.barChart(items, {width: 680, height: 210});                   // 画图
            }

            function debugBar(value) {
                return Math.round(Math.max(0, Math.min(1, value)) * 100);
            }  // 分数条宽度

            // ---------------- 评测
            async function runEval() {                                                  // 运行内置评测
                evalBusy.value = true;                                                    // 忙碌
                try {
                    evalData.value = await UI.get("/api/engine/eval?lang=both&doc=" + encodeURIComponent(selectedDoc.value));  // 双语评测
                    evalActive.value = 0;                                                   // 回到第一语言
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    evalBusy.value = false;
                }                                       // 收尾
            }

            function evalResult() {                                                     // 当前查看的评测结果
                if (!evalData.value || !evalData.value.results.length) {
                    return null;
                }     // 无数据
                return evalData.value.results[evalActive.value] || evalData.value.results[0];  // 当前语言
            }

            function evalChart() {                                                      // 评测指标柱状图
                const r = evalResult();                                                   // 当前结果
                if (!r) {
                    return "";
                }                                                    // 无数据
                const m = r.metrics;                                                      // 指标
                return UI.barChart([                                                      // 画图
                    {label: t("hitRate"), value: Math.round(m.hit_rate * 100)},            // 命中率
                    {label: t("citationCoverage"), value: Math.round(m.citation_coverage * 100)},  // 引用覆盖
                    {label: t("refusalAccuracy"), value: Math.round(m.refusal_accuracy * 100)},    // 拒答
                    {label: t("avgConfidence"), value: Math.round(m.avg_confidence * 100)},        // 置信度
                ], {width: 620, height: 190});                                          // 尺寸
            }

            function evalLabel(result) {
                return result.lang === "zh" ? t("chinese") : t("english");
            }  // 语言标签

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                       // 请求
                    history.value = data.history || [];                                     // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteRecord(item) {                                         // 删除一条历史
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
            async function updatePassword() {                                           // 修改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);              // 请求
                    UI.setToken(data.token);                                                // 新令牌
                    pwdForm.old_password = "";                                              // 清表单
                    pwdForm.new_password = "";                                              // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function submitFeedback() {                                           // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                  // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                     // 提示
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
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                               // 弹窗
                    title: t("createUser"),                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                              // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                   // 确认
                            onClick: function (box) {                                            // 读表单
                                payload.username = box.querySelector("#cu-name").value;            // 用户名
                                payload.password = box.querySelector("#cu-pass").value;            // 口令
                                payload.display_name = box.querySelector("#cu-display").value;     // 显示名
                                payload.role = box.querySelector("#cu-role").value;                // 角色
                            },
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
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");        // 输入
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
                }          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function exportAudit() {                                              // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                         // 二进制
                    const url = URL.createObjectURL(blob);                                  // 临时地址
                    const a = document.createElement("a");                                  // 链接
                    a.href = url;                                                           // 地址
                    a.download = "audit.csv";                                               // 文件名
                    a.click();                                                              // 下载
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
            onMounted(async function () {                                               // 挂载完成
                UI.onUnauthorized = handleUnauthorized;                                   // 注册 401 回调
                UI.setTheme(theme.value);                                                 // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                 // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                    // 元信息
                    meta.value = m;                                                         // 保存
                    document.title = localText(m.name_en, m.name_zh);                       // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#0891b2");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#8b5cf6");  // 辅色
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                      // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                              // 校验
                        await afterLogin(me.user);                                            // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                        // 失效清理
                }
                await loadDocuments();                                                    // 公开文档清单（游客也能看）
            });

            // ---------------- 暴露给模板
            return {                                                                    // setup 返回值
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                localText,                                                                // 双语文本选择
                documents, selectedDoc, docDetail, docBusy, docForm, docSaving, showDocForm,  // 文档
                question, thread, asking, sources, weightBm25, weightLsa,                  // 问答
                debugQuery, debugData, debugBusy, evalData, evalBusy, evalActive,          // 调试 / 评测
                history, users, userStats, audit, stats, pwdForm, feedback,                // 历史 / 管理
                currentDoc, latest, latestCitations, pageTitle, navGroups, isAdmin,        // 计算属性
                sampleQuestions, confidenceColor, weightPercent,                          // 计算属性
                toggleLang, toggleTheme, go, initials, citeList, answerOf, docTitle, esc, quoteHtml,  // 工具
                submitAuth, logout, loadDocuments, loadDocument, onDocChange, addDocument, // 文档方法
                ask, clearThread, openSource, openChunk, sourceRows,                      // 问答方法
                runDebug, debugChart, debugBar, runEval, evalResult, evalChart, evalLabel, // 调试 / 评测
                loadHistory, deleteRecord, updatePassword, submitFeedback,                // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,        // 管理
                loadAudit, exportAudit, loadStats, actionBars,                            // 管理
            };                                                                          // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<!-- ===================== 登录 / 注册 ===================== -->
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">RQ</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 29</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('debugSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('askSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('thresholdNote') }}</span></div></div>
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

<!-- ===================== 主壳 ===================== -->
<div class="shell" v-else>
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-mark">RQ</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 29 · RAG</div>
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
      <!-- ===================== 问答工作台 ===================== -->
      <section v-if="page === 'ask'" class="fade-in">
        <div class="page-head"><h2>{{ t('askTitle') }}</h2><p>{{ t('askSub') }}</p></div>
        <div class="rag-grid">
          <div class="col" style="gap:16px">
            <div class="card">
              <!-- 文档选择条 -->
              <div class="doc-bar">
                <div class="doc-meta">
                  <div class="tiny faint">{{ t('document') }}</div>
                  <select class="select" v-model="selectedDoc" @change="onDocChange" :disabled="docBusy">
                    <option v-for="d in documents" :key="d.id" :value="d.id">{{ docTitle(d) }}</option>
                  </select>
                </div>
                <div class="tag-list">
                  <span class="chip" v-if="currentDoc">{{ currentDoc.builtin ? t('builtin') : t('custom') }}</span>
                  <span class="chip" v-if="currentDoc">{{ currentDoc.sections || 1 }} {{ t('sectionsCount') }}</span>
                  <span class="chip" v-if="currentDoc">{{ lang === 'zh' ? currentDoc.chunks_zh : currentDoc.chunks_en }} {{ t('chunksCount') }}</span>
                  <span class="chip" v-if="currentDoc">{{ lang === 'zh' ? currentDoc.chars_zh : currentDoc.chars_en }} {{ t('charsCount') }}</span>
                </div>
                <button class="btn sm" @click="showDocForm = !showDocForm">{{ t('addDoc') }}</button>
              </div>
              <!-- 粘贴文档表单 -->
              <div v-if="showDocForm" class="card" style="background:var(--surface-2);margin-bottom:14px">
                <div class="field"><label class="label">{{ t('docTitle') }}</label><input class="input" v-model="docForm.title" maxlength="60" /></div>
                <div class="field"><label class="label">{{ t('docText') }}</label><textarea class="textarea" v-model="docForm.text" style="min-height:150px"></textarea></div>
                <div class="row"><button class="btn primary" :disabled="docSaving" @click="addDocument">{{ docSaving ? t('pleaseWait') : t('saveDoc') }}</button><span class="small faint">{{ t('docHint') }}</span></div>
              </div>

              <!-- 多轮问答 -->
              <div class="rag-thread" v-if="thread.length">
                <div class="rag-turn" v-for="(turn, ti) in thread" :key="ti">
                  <div class="rag-question">{{ turn.question }}</div>
                  <div class="rag-answer">
                    <div class="answer-head">
                      <span class="chip" :class="turn.result.found ? 'ok' : 'warn'">{{ turn.result.found ? t('showFound') : t('showRefusal') }}</span>
                      <span class="chip accent">{{ t('confidence') }} {{ UI.pct(turn.result.confidence) }}</span>
                      <span class="chip" v-for="(c, ci) in citeList(turn).slice(0, 2)" :key="ci">{{ t('chunk') }} {{ c.chunk_id }}</span>
                      <span class="spacer" style="flex:1"></span>
                      <span class="tiny faint">{{ UI.fmtDate(new Date().toISOString()) }}</span>
                    </div>
                    <p class="answer-text" v-if="turn.result.found">{{ answerOf(turn.result) }}</p>
                    <div class="answer-refusal" v-else>{{ answerOf(turn.result) }}</div>
                    <div class="small faint mt-8" v-if="!turn.result.found">{{ t('refusalNote') }}</div>
                    <div class="small bold mt-12" v-if="citeList(turn).length">{{ t('citations') }}</div>
                    <div class="cite-card" v-for="(c, ci) in citeList(turn)" :key="ci" @click="openSource(c)">
                      <div class="cite-top">
                        <span class="chip accent">{{ c.chunk_id }}</span>
                        <span class="chip">{{ localText(c.section_en, c.section_zh) }}</span>
                        <span class="chip">Fused {{ UI.fmt(c.fused, 2) }}</span>
                        <span class="chip">BM25 {{ UI.fmt(c.bm25, 2) }}</span>
                        <span class="chip">LSA {{ UI.fmt(c.lsa, 2) }}</span>
                        <span class="spacer" style="flex:1"></span>
                        <span class="tiny hl">{{ t('viewSource') }} →</span>
                      </div>
                      <div class="cite-quote">
                        <span v-html="quoteHtml(c)"></span>
                      </div>
                      <div class="tiny faint mt-8">{{ t('matchedSentence') }}: {{ c.highlight }}</div>
                    </div>
                  </div>
                </div>
              </div>
              <!-- 空状态 -->
              <div class="empty" v-else>
                <div class="big">⌕</div>
                <div class="bold">{{ t('noAnswer') }}</div>
                <div class="small">{{ t('noAnswerHint') }}</div>
              </div>

              <!-- 提问框 -->
              <div class="ask-box">
                <textarea v-model="question" :placeholder="t('askPlaceholder')" @keydown.enter.exact.prevent="ask()"></textarea>
                <div class="ask-foot">
                  <button class="btn primary" :disabled="asking || !question.trim()" @click="ask()">{{ asking ? t('asking') : t('ask') }}</button>
                  <button class="btn ghost" @click="clearThread">{{ t('clearChat') }}</button>
                  <span class="spacer" style="flex:1"></span>
                  <span class="tiny faint">{{ t('thresholdNote') }}</span>
                </div>
              </div>
              <div class="tag-list mt-12">
                <button class="btn sm ghost" v-for="(q, i) in sampleQuestions" :key="i" @click="ask(q)">{{ q }}</button>
              </div>
            </div>
          </div>

          <!-- 右侧：置信度与来源 -->
          <div class="col" style="gap:16px">
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('latest') }}</div><div class="spacer"></div><span class="chip accent">{{ t('confidence') }}</span></div>
              <div class="confidence-panel" v-if="latest">
                <div v-html="UI.donut(latest.confidence, { size: 118, stroke: 11, color: confidenceColor })"></div>
                <div class="detail">
                  <div class="small muted">{{ latest.found ? t('showFound') : t('showRefusal') }}</div>
                  <div class="parts-grid">
                    <div><div class="part-name"><span>{{ t('partDensity') }}</span><span>{{ UI.pct(latest.confidence_parts.density) }}</span></div><div class="bar"><i :style="{ width: latest.confidence_parts.density * 100 + '%' }"></i></div></div>
                    <div><div class="part-name"><span>{{ t('partCoverage') }}</span><span>{{ UI.pct(latest.confidence_parts.coverage) }}</span></div><div class="bar"><i :style="{ width: latest.confidence_parts.coverage * 100 + '%' }"></i></div></div>
                    <div><div class="part-name"><span>{{ t('partMargin') }}</span><span>{{ UI.pct(latest.confidence_parts.margin) }}</span></div><div class="bar"><i :style="{ width: Math.min(100, latest.confidence_parts.margin * 100) + '%' }"></i></div></div>
                    <div><div class="part-name"><span>{{ t('partSupport') }}</span><span>{{ UI.pct(latest.confidence_parts.support) }}</span></div><div class="bar"><i :style="{ width: latest.confidence_parts.support * 100 + '%' }"></i></div></div>
                  </div>
                </div>
              </div>
              <div class="empty" v-else style="padding:22px 6px"><div class="small">{{ t('noAnswerHint') }}</div></div>
              <div class="divider"></div>
              <div class="between mb-8"><span class="small muted">{{ t('weights') }}</span><span class="tiny faint">{{ weightPercent.bm25 }}% / {{ weightPercent.lsa }}%</span></div>
              <div class="field" style="margin-bottom:8px">
                <label class="label">{{ t('weightBm25') }}</label>
                <input class="range" type="range" min="0" max="1" step="0.05" v-model.number="weightBm25" />
              </div>
              <div class="field" style="margin-bottom:0">
                <label class="label">{{ t('weightLsa') }}</label>
                <input class="range" type="range" min="0" max="1" step="0.05" v-model.number="weightLsa" />
              </div>
              <div class="tiny faint mt-8">{{ t('weightHint') }}</div>
              <div class="tag-list mt-12" v-if="latest && latest.unknown_entities && latest.unknown_entities.length">
                <span class="chip warn" v-for="(e, i) in latest.unknown_entities" :key="i">{{ e }}</span>
              </div>
            </div>

            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('sourceViewer') }}</div><div class="spacer"></div><span class="chip">{{ sourceRows().length }} {{ t('chunksCount') }}</span></div>
              <div class="small faint mb-8">{{ t('sourceHint') }}</div>
              <div class="source-chunk" style="max-height:360px;overflow:auto" v-if="sourceRows().length">
                <div class="source-row" v-for="c in sourceRows()" :key="c.id" @click="openChunk({ chunk_id: c.id, preview: c.text, bm25: 0, lsa: 0, fused: 0 })">
                  <div class="idx">{{ c.id }}</div>
                  <div style="min-width:0">
                    <div class="tiny faint">{{ localText(c.section_en, c.section_zh) }}</div>
                    <div class="small" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ c.text }}</div>
                  </div>
                </div>
              </div>
              <div class="empty" v-else style="padding:20px"><div class="small">{{ t('noAnswerHint') }}</div></div>
            </div>
          </div>
        </div>
      </section>

      <!-- ===================== 检索调试 ===================== -->
      <section v-if="page === 'debug'" class="fade-in">
        <div class="page-head"><h2>{{ t('debugTitle') }}</h2><p>{{ t('debugSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;flex:1;min-width:240px">
              <label class="label">{{ t('debugQuery') }}</label>
              <input class="input" v-model="debugQuery" @keydown.enter="runDebug" />
            </div>
            <button class="btn primary" :disabled="debugBusy" @click="runDebug">{{ debugBusy ? t('asking') : t('runDebug') }}</button>
          </div>
          <div class="tag-list mt-12" v-if="debugData">
            <span class="chip" v-for="(term, i) in debugData.query_terms" :key="i">{{ term }}</span>
          </div>
        </div>
        <div v-if="debugData">
          <div class="grid cols-2 mb-16">
            <div class="card">
              <div class="card-title mb-8">{{ t('chunkConfig') }}</div>
              <div class="kv">
                <dt>size</dt><dd>{{ debugData.chunk_config.size }}</dd>
                <dt>overlap</dt><dd>{{ debugData.chunk_config.overlap }}</dd>
                <dt>{{ t('totalChunks') }}</dt><dd>{{ debugData.rows.length }}</dd>
                <dt>BM25 / LSA</dt><dd>{{ debugData.weights.bm25 }} / {{ debugData.weights.lsa }}</dd>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('explained') }}</div>
              <div class="tag-list"><span class="chip accent" v-for="(v, i) in debugData.lsa_explained" :key="i">PC{{ i + 1 }} {{ UI.pct(v) }}</span></div>
            </div>
            <div class="card">
              <div class="card-title mb-8">Fused score</div>
              <div v-html="debugChart()"></div>
            </div>
          </div>
          <div class="card flush">
            <div class="between" style="padding:14px 16px"><div class="card-title">{{ t('debugTitle') }}</div><span class="tiny faint">{{ t('debugHint') }}</span></div>
            <table class="table">
              <thead><tr><th>{{ t('rank') }}</th><th>{{ t('chunkCol') }}</th><th>{{ t('section') }}</th><th>BM25</th><th>LSA</th><th>Fused</th><th>{{ t('preview') }}</th></tr></thead>
              <tbody>
                <tr v-for="row in debugData.rows" :key="row.chunk_id">
                  <td class="num">{{ row.rank }}</td>
                  <td><span class="chip accent">{{ row.chunk_id }}</span></td>
                  <td class="small">{{ localText(row.section_en, row.section_zh) }}</td>
                  <td><div class="score-cell"><span class="mono tiny">{{ UI.fmt(row.bm25, 2) }}</span><span class="score-bar"><i :style="{ width: debugBar(row.bm25_norm) + '%' }"></i></span></div></td>
                  <td><div class="score-cell"><span class="mono tiny">{{ UI.fmt(row.lsa, 2) }}</span><span class="score-bar lsa"><i :style="{ width: debugBar(row.lsa_norm) + '%' }"></i></span></div></td>
                  <td><span class="chip accent">{{ UI.fmt(row.fused, 2) }}</span></td>
                  <td class="small muted" style="max-width:320px">{{ row.preview }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="card" v-else><div class="empty"><div class="big">◫</div><div class="small">{{ t('debugEmpty') }}</div></div></div>
      </section>

      <!-- ===================== 评测 ===================== -->
      <section v-if="page === 'eval'" class="fade-in">
        <div class="page-head"><h2>{{ t('evalTitle') }}</h2><p>{{ t('evalSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <button class="btn primary" :disabled="evalBusy" @click="runEval">{{ evalBusy ? t('asking') : t('runEval') }}</button>
            <div class="seg" v-if="evalData">
              <button v-for="(r, i) in evalData.results" :key="r.lang" :class="{ on: evalActive === i }" @click="evalActive = i">{{ evalLabel(r) }}</button>
            </div>
            <span class="spacer" style="flex:1"></span>
            <span class="tiny faint">{{ t('evalNote') }}</span>
          </div>
        </div>
        <div v-if="evalResult()">
          <div class="eval-grid">
            <div class="stat"><div class="k">{{ t('hitRate') }}</div><div class="v">{{ UI.pct(evalResult().metrics.hit_rate, 0) }}</div><div class="d">{{ evalResult().metrics.answerable }} Q</div></div>
            <div class="stat"><div class="k">{{ t('citationCoverage') }}</div><div class="v">{{ UI.pct(evalResult().metrics.citation_coverage, 0) }}</div><div class="d">{{ t('cited') }}</div></div>
            <div class="stat"><div class="k">{{ t('refusalAccuracy') }}</div><div class="v">{{ UI.pct(evalResult().metrics.refusal_accuracy, 0) }}</div><div class="d">{{ evalResult().metrics.unanswerable }} {{ t('failed') }}</div></div>
            <div class="stat"><div class="k">{{ t('avgConfidence') }}</div><div class="v">{{ UI.pct(evalResult().metrics.avg_confidence, 0) }}</div><div class="d">{{ evalResult().metrics.total }} Q</div></div>
          </div>
          <div class="grid cols-2 mb-16">
            <div class="card"><div class="card-title mb-8">{{ t('evalTitle') }}</div><div v-html="evalChart()"></div></div>
            <div class="card">
              <div class="card-title mb-8">{{ t('docStats') }}</div>
              <div class="kv">
                <dt>{{ t('document') }}</dt><dd>{{ evalResult().doc.title }}</dd>
                <dt>{{ t('language') }}</dt><dd>{{ evalLabel(evalResult()) }}</dd>
                <dt>{{ t('totalChunks') }}</dt><dd>{{ docDetail ? docDetail.chunks.length : '-' }}</dd>
                <dt>LSA</dt><dd>{{ docDetail ? docDetail.lsa_explained.length : '-' }} dims</dd>
              </div>
            </div>
          </div>
          <div class="card flush">
            <div class="between" style="padding:14px 16px"><div class="card-title">{{ t('questionCol') }}</div></div>
            <table class="table">
              <thead><tr><th>#</th><th>{{ t('questionCol') }}</th><th>{{ t('expected') }}</th><th>{{ t('hit') }}</th><th>{{ t('cited') }}</th><th>{{ t('found') }}</th><th>{{ t('confidence') }}</th><th>{{ t('answer') }}</th></tr></thead>
              <tbody>
                <tr v-for="row in evalResult().rows" :key="row.id" :class="row.answerable ? (row.hit && row.cited ? 'eval-row-pass' : 'eval-row-fail') : (row.found ? 'eval-row-fail' : 'eval-row-pass')">
                  <td class="mono tiny">{{ row.id }}</td>
                  <td class="small" style="max-width:280px">{{ row.question }}</td>
                  <td><span class="chip">{{ row.expected_section }}</span></td>
                  <td><span class="chip" :class="row.hit ? 'ok' : 'danger'" v-if="row.hit !== null">{{ row.hit ? '✓' : '✗' }}</span><span v-else class="faint">–</span></td>
                  <td><span class="chip" :class="row.cited ? 'ok' : 'danger'" v-if="row.cited !== null">{{ row.cited ? '✓' : '✗' }}</span><span v-else class="faint">–</span></td>
                  <td><span class="chip" :class="row.found ? 'ok' : 'warn'">{{ row.found ? t('showFound') : t('showRefusal') }}</span></td>
                  <td class="num">{{ UI.pct(row.confidence) }}</td>
                  <td class="small muted" style="max-width:340px">{{ row.answer || row.refusal }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="card" v-else><div class="empty"><div class="big">◎</div><div class="small">{{ t('evalEmpty') }}</div></div></div>
      </section>

      <!-- ===================== 历史 ===================== -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px"><div class="card-title">{{ history.length }} {{ t('navHistory') }}</div><button class="btn sm ghost" @click="loadHistory">{{ t('refreshDocs') }}</button></div>
          <table class="table" v-if="history.length">
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('questionCol') }}</th><th>{{ t('answer') }}</th><th>{{ t('confidence') }}</th><th>{{ t('citations') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="h in history" :key="h.id">
                <td class="small faint nowrap">{{ UI.fmtDate(h.created_at) }}</td>
                <td class="small" style="max-width:260px">{{ h.question }}</td>
                <td class="small muted" style="max-width:360px">{{ (lang === 'zh' ? h.answer_zh : h.answer_en) || '—' }}</td>
                <td><span class="chip" :class="h.found ? 'ok' : 'warn'">{{ UI.pct(h.confidence) }}</span></td>
                <td class="tag-list"><span class="chip" v-for="(s, i) in h.sections" :key="i">{{ s }}</span></td>
                <td class="right"><button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button></td>
              </tr>
            </tbody>
          </table>
          <div class="empty" v-else><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
        </div>
      </section>

      <!-- ===================== 设置 ===================== -->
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
          <div class="tag-list"><span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ lang === 'zh' ? m.zh : m.en }}</span></div>
          <div class="divider"></div>
          <div class="small faint">{{ t('about') }}: {{ localText(meta.name_en, meta.name_zh) }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
        </div>
      </section>

      <!-- ===================== 管理：用户 ===================== -->
      <section v-if="page === 'users' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminUsers') }}</h2><p>{{ t('adminUsersSub') }}</p></div>
        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('totalUsers') }}</div><div class="v">{{ userStats.total || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('admins') }}</div><div class="v">{{ userStats.admins || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('activeUsers') }}</div><div class="v">{{ userStats.active || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('todayNew') }}</div><div class="v">{{ userStats.today_new || 0 }}</div></div>
        </div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px"><div class="card-title">{{ t('navUsers') }}</div><button class="btn primary sm" @click="createUser">{{ t('createUser') }}</button></div>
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

      <!-- ===================== 管理：审计 ===================== -->
      <section v-if="page === 'audit' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminAudit') }}</h2><p>{{ t('adminAuditSub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px"><div class="card-title">{{ audit.length }} {{ t('auditEvents') }}</div><button class="btn sm" @click="exportAudit">{{ t('exportCsv') }}</button></div>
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

      <!-- ===================== 管理：统计 ===================== -->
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
