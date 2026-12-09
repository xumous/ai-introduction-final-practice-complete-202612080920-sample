// web/app.js —— “网络舆情监测与分析仪表盘”前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
//   1. 登录 / 注册；2. 主壳（侧边栏 + 顶栏）；
//   3. 仪表盘：筛选、告警条、KPI、趋势、情感/情绪分布、话题散点、帖子流、影响力榜；
//   4. 舆情简报：四段式双语简报 + 复制 / 下载；
//   5. 导入：粘贴 JSON 帖子并立刻重新分析；
//   6. 历史 / 设置 / 管理端。
//
// 所有图表都是 ui.js 里的手写 SVG（折线、柱状、环形、散点），完全离线。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                 // 常用 Vue API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navDashboard: "Dashboard",
            navBrief: "Briefing",
            navImport: "Import posts",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            dashTitle: "Opinion radar",
            dashSub: "Sixty built-in posts about AI entering the university classroom, analysed offline.",
            filters: "Filters",
            keyword: "Keyword",
            keywordPlaceholder: "e.g. cheating, privacy, 课堂",
            sentiment: "Sentiment",
            all: "All",
            positive: "Positive",
            neutral: "Neutral",
            negative: "Negative",
            emotion: "Emotion",
            clusters: "Clusters",
            clusterCount: "Topic count",
            threshold: "Alert threshold",
            author: "Account",
            analyze: "Run analysis",
            analyzing: "Analysing…",
            reset: "Reset filters",
            kpiTotal: "Posts analysed",
            kpiNegRatio: "Negative share",
            kpiEngagement: "Engagement",
            kpiAuthors: "Active accounts",
            kpiAvg: "Avg. sentiment",
            kpiTopics: "Topic clusters",
            alerts: "Alerts",
            trendTitle: "Hourly volume & negativity",
            trendSub: "Volume as a line, negative share as bars.",
            volume: "Posts",
            negShare: "Negative share",
            sentimentTitle: "Sentiment mix",
            sentimentSub: "Dictionary method with negation and intensifiers, plus a domain lexicon.",
            emotionTitle: "Emotion labels",
            emotionSub: "Naive Bayes classifies tone; polarity keeps it consistent.",
            topicsTitle: "Topic clusters",
            topicsSub: "TF-IDF → LSA → K-Means. Bar = share of posts, digits = negative share.",
            scatterTitle: "Semantic map (PCA)",
            scatterSub: "Each dot is one post projected onto the first two principal components.",
            explained: "Explained variance",
            terms: "Top terms",
            postsLabel: "posts",
            negLabel: "negative",
            influencers: "Most influential accounts",
            influencersSub: "Weighted PageRank over the repost graph.",
            influenceScore: "PageRank",
            followers: "followers",
            stream: "Post stream",
            streamSub: "Newest first. Sentiment and emotion are computed per post.",
            showMore: "Show more",
            noPosts: "No post matches these filters.",
            likes: "likes",
            reposts: "reposts",
            original: "original",
            repostOf: "repost of",
            briefTitle: "Briefing for the dean",
            briefSub: "Four sections generated from the current analysis — ready to paste into a report.",
            generateBrief: "Generate briefing",
            generating: "Generating…",
            headline: "Headline",
            copy: "Copy",
            copyOk: "Briefing copied",
            download: "Download .md",
            noBrief: "No briefing yet",
            noBriefHint: "Set the filters on the dashboard, then generate a briefing here.",
            importTitle: "Import posts",
            importSub: "Paste a JSON array. Imported posts are stored for this account and merged into every analysis.",
            importPlaceholder: '[{"author":"Alice","content_en":"AI helps me...","content_zh":"AI 帮我……","likes":12,"reposts":3,"created_at":"2026-12-07 10:00"}]',
            importRun: "Import & analyse",
            importing: "Importing…",
            importClear: "Remove imported posts",
            importOk: "Imported and analysed",
            importErrors: "Some rows were rejected",
            accepted: "accepted",
            rejected: "rejected",
            importedCount: "Imported posts",
            historyTitle: "History",
            historySub: "Analyses and briefings saved for this account.",
            noHistory: "Nothing recorded yet.",
            delete: "Delete",
            deleted: "Deleted",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and the algorithms behind this dashboard.",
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
            userRole: "Student",
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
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
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",
            authTitle: "Read the room, not just the posts.",
            authSub: "Sixty real-shaped posts on AI in the classroom. Sentiment, topics, influence and a briefing your dean can actually read.",
            authPoint1: "Sentiment + emotion on every post",
            authPoint2: "TF-IDF, K-Means and PCA on one screen",
            authPoint3: "PageRank finds the accounts that move opinion",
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
            guestNote: "Sign in to import posts and save history",
            createdAt: "Created",
            saved: "Saved",
            welcomeUser: "Signed in as",
            noData: "No data yet",
            filtersApplied: "Filters applied",
            thresholdNote: "Negative share above this value raises a red alert.",
            briefSaved: "Briefing saved to history",
            briefHint: "The briefing uses the filters currently active on the dashboard.",
            importHint: "Maximum 40 posts per import; content up to 400 characters each.",
            viewPost: "Jump to post",
            allAuthors: "All accounts",
            summaryTitle: "One-line summary",
            guestBanner: "You are browsing as a guest — sign in to import posts and keep history.",
            exportPosts: "Export posts",
            exported: "Exported current view",
            yes: "Yes",
            no: "No",
        },
        zh: {                                                                       // 中文
            cancel: "取消",
            navDashboard: "监测仪表盘", navBrief: "舆情简报", navImport: "导入帖子",
            navHistory: "历史记录", navSettings: "设置", navAdmin: "管理",
            navUsers: "用户管理", navAudit: "审计日志", navStats: "数据统计",
            dashTitle: "舆情雷达", dashSub: "60 条关于“AI 进入大学课堂”的内置帖子，全部离线分析。",
            filters: "筛选条件", keyword: "关键词", keywordPlaceholder: "例如：作弊、隐私、课堂",
            sentiment: "情感", all: "全部", positive: "正面", neutral: "中立", negative: "负面",
            emotion: "情绪", clusters: "话题聚类", clusterCount: "话题数量", threshold: "告警阈值",
            author: "账号", analyze: "重新分析", analyzing: "分析中…", reset: "重置筛选",
            kpiTotal: "分析帖子数", kpiNegRatio: "负面占比", kpiEngagement: "总互动量",
            kpiAuthors: "活跃账号", kpiAvg: "平均情感分", kpiTopics: "话题簇数",
            alerts: "预警提示", trendTitle: "逐小时声量与负面比例", trendSub: "折线是帖子量，柱状是负面占比。",
            volume: "帖子量", negShare: "负面占比",
            sentimentTitle: "情感分布", sentimentSub: "词典法 + 否定词 + 程度副词，并叠加领域词表。",
            emotionTitle: "情绪标签", emotionSub: "朴素贝叶斯判断语气，情感极性负责校准。",
            topicsTitle: "话题聚类", topicsSub: "TF-IDF → LSA → K-Means；条形是份额，数字是负面占比。",
            scatterTitle: "语义地图（PCA）", scatterSub: "每个点是一条帖子，投影到前两个主成分。",
            explained: "解释方差", terms: "主题词", postsLabel: "条", negLabel: "负面",
            influencers: "最具影响力账号", influencersSub: "在转发关系图上跑带权 PageRank。",
            influenceScore: "PageRank", followers: "粉丝",
            stream: "帖子流", streamSub: "按时间倒序；每条帖子独立计算情感与情绪。",
            showMore: "显示更多", noPosts: "没有符合筛选条件的帖子。",
            likes: "点赞", reposts: "转发", original: "原创", repostOf: "转发自",
            briefTitle: "给院长的舆情简报", briefSub: "根据当前分析生成四段式简报，可直接粘贴进汇报材料。",
            generateBrief: "生成简报", generating: "生成中…", headline: "标题",
            copy: "复制", copyOk: "简报已复制", download: "下载 .md", noBrief: "还没有简报",
            noBriefHint: "先在仪表盘设好筛选条件，再回到这里生成简报。",
            importTitle: "导入帖子", importSub: "粘贴 JSON 数组；导入内容会保存在当前账号下，并合并进每一次分析。",
            importPlaceholder: '[{"author":"小明","content_en":"AI helps me...","content_zh":"AI 帮我……","likes":12,"reposts":3,"created_at":"2026-12-07 10:00"}]',
            importRun: "导入并分析", importing: "导入中…", importClear: "清空导入内容",
            importOk: "已导入并完成分析", importErrors: "部分数据被拒绝",
            accepted: "成功", rejected: "失败", importedCount: "已导入帖子",
            historyTitle: "历史记录", historySub: "当前账号的分析与简报记录。",
            noHistory: "暂无记录。", delete: "删除", deleted: "已删除",
            settingsTitle: "设置", settingsSub: "账号、偏好，以及本仪表盘使用的算法。",
            account: "账号", changePassword: "修改密码", oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）", updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已被强制下线。",
            preferences: "偏好设置", language: "语言", theme: "主题", dark: "深色", light: "浅色",
            feedback: "体验反馈", rating: "评分", comment: "建议", submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。", methodTitle: "用到的 AI 方法", about: "关于本应用",
            adminUsers: "用户管理", adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户", displayName: "显示名", role: "角色", adminRole: "管理员",
            userRole: "学生", active: "启用", inactive: "已停用", resetPwd: "重置密码",
            deleteUser: "删除", confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建", totalUsers: "用户总数", admins: "管理员", activeUsers: "启用中",
            todayNew: "今日新增", adminAudit: "审计日志", adminAuditSub: "登录与管理事件，最新在前。",
            exportCsv: "导出 CSV", time: "时间", user: "用户", action: "动作", detail: "详情",
            noAudit: "暂无事件。", adminStats: "数据统计", adminStatsSub: "使用情况、账号与近期活跃度。",
            totalRecords: "业务记录", auditEvents: "审计事件", todayEvents: "今日事件", uptime: "运行时长",
            actionsDist: "动作分布", signIn: "登录", signUp: "注册", welcomeBack: "欢迎回来",
            createAccount: "创建账号", authTitle: "读懂情绪，而不只是读帖子。",
            authSub: "60 条贴近真实的“AI 进课堂”帖子，涵盖情感、话题、影响力，并生成一份能直接汇报的简报。",
            authPoint1: "逐条帖子的情感与情绪", authPoint2: "一屏看完 TF-IDF、K-Means 与 PCA",
            authPoint3: "PageRank 找出真正带动观点的账号",
            username: "用户名", password: "密码", pleaseWait: "请稍候…", demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026", haveAccount: "已有账号？",
            noAccount: "第一次来？", offline: "离线 · 本地计算", online: "在线", port: "端口",
            signOut: "退出", guestNote: "登录后可导入帖子并保存历史", createdAt: "创建于",
            saved: "已保存", welcomeUser: "当前登录", noData: "暂无数据", filtersApplied: "筛选已应用",
            thresholdNote: "负面占比超过该值时触发红色预警。",
            briefSaved: "简报已保存到历史", briefHint: "简报使用的是仪表盘上当前的筛选条件。",
            importHint: "单次最多 40 条，每条正文不超过 400 字。",
            viewPost: "定位帖子", allAuthors: "全部账号", summaryTitle: "一句话结论",
            guestBanner: "当前是游客浏览——登录后可导入帖子并保存历史。",
            exportPosts: "导出帖子", exported: "已导出当前筛选结果",
            yes: "是", no: "否",
        },
    };                                                                             // 字典结束

    // 每个簇的颜色：散点与话题卡共用，保证视觉一致。
    const CLUSTER_COLORS = ["#e11d48", "#0ea5e9", "#22c55e", "#f59e0b", "#8b5cf6"];  // 五色

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "",
                name_zh: "",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17857,
                version: "1.0.0",
                accent: "#e11d48",
                accent2: "#0ea5e9"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                        // 语言
            const theme = ref(UI.getTheme());                                          // 主题
            const user = ref(null);                                                    // 当前用户
            const page = ref("dashboard");                                             // 当前页面
            const authMode = ref("login");                                             // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                               // 认证中

            // ---------------- 分析状态
            const filters = reactive({
                keyword: "",
                sentiment: "all",
                emotion: "all",
                author: "all",
                cluster: "",
                k: 4,
                threshold: 0.35
            });  // 筛选条件
            const data = ref(null);                                                    // 最新分析结果
            const busy = ref(false);                                                   // 分析中
            const visible = ref(15);                                                   // 帖子流显示条数
            const authors = ref([]);                                                   // 账号目录

            // ---------------- 简报状态
            const brief = ref(null);                                                   // 简报结果
            const briefBusy = ref(false);                                              // 生成中

            // ---------------- 导入状态
            const importText = ref("");                                                // 粘贴的 JSON
            const importBusy = ref(false);                                             // 导入中
            const importResult = ref(null);                                            // 导入结果统计

            // ---------------- 历史 / 管理
            const history = ref({items: [], guest: true});                            // 历史
            const users = ref([]);                                                     // 用户
            const userStats = ref({});                                                 // 用户统计
            const audit = ref([]);                                                     // 审计
            const stats = ref(null);                                                   // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});           // 改密
            const feedback = reactive({rating: 5, comment: ""});                      // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                 // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 缺失回退英文
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? (zh || en) : (en || zh);
            };  // 双语二选一
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 管理员
            const pageTitle = computed(function () {                                   // 顶栏标题
                const map = {
                    dashboard: "dashTitle", brief: "briefTitle", import: "importTitle",
                    history: "historyTitle", settings: "settingsTitle", users: "adminUsers",
                    audit: "adminAudit", stats: "adminStats"
                };                // 映射
                return t(map[page.value] || "dashTitle");                                // 返回
            });
            const navGroups = computed(function () {                                   // 侧边导航
                const groups = [{
                    label: t("navDashboard"), items: [
                        {id: "dashboard", icon: "◉", key: "navDashboard"},
                        {id: "brief", icon: "▤", key: "navBrief"},
                        {id: "import", icon: "⇧", key: "navImport"},
                        {id: "history", icon: "◷", key: "navHistory"},
                    ]
                }];
                if (isAdmin.value) {
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});
                return groups;                                                           // 返回
            });
            const kpis = computed(function () {                                        // KPI 卡
                if (!data.value) {
                    return [];
                }                                          // 无数据
                const k = data.value.kpi;                                                // 简写
                return [
                    {key: "kpiTotal", value: k.total, tone: ""},
                    {
                        key: "kpiNegRatio",
                        value: UI.pct(k.neg_ratio),
                        tone: k.neg_ratio >= filters.threshold ? "danger" : "ok"
                    },
                    {key: "kpiEngagement", value: k.engagement.toLocaleString(), tone: ""},
                    {key: "kpiAuthors", value: k.authors, tone: ""},
                    {key: "kpiAvg", value: k.avg_score.toFixed(3), tone: k.avg_score < 0 ? "warn" : "ok"},
                    {key: "kpiTopics", value: (data.value.clusters || []).length, tone: ""},
                ];
            });
            const trendLabels = computed(function () {                                 // 趋势图横轴
                return data.value ? data.value.trend.map(function (r) {
                    return r.label;
                }) : [];  // 小时标签
            });
            const trendValues = computed(function () {                                 // 趋势图纵轴
                return data.value ? data.value.trend.map(function (r) {
                    return r.count;
                }) : [];  // 帖子量
            });
            const negBars = computed(function () {                                     // 负面占比柱状
                if (!data.value) {
                    return [];
                }                                          // 无数据
                return data.value.trend.map(function (r) {                                // 逐小时
                    return {label: r.label.slice(6), value: Number((r.neg_ratio * 100).toFixed(1))};  // 百分比
                });
            });
            const sentimentBars = computed(function () {                               // 情感分布柱状
                if (!data.value) {
                    return [];
                }                                          // 无数据
                const c = data.value.sentiment.counts;                                    // 计数
                return [
                    {label: t("positive"), value: c.positive, color: "var(--ok)"},
                    {label: t("neutral"), value: c.neutral, color: "var(--accent-2)"},
                    {label: t("negative"), value: c.negative, color: "var(--danger)"},
                ];
            });
            const emotionBars = computed(function () {                                 // 情绪分布
                if (!data.value) {
                    return [];
                }                                          // 无数据
                return data.value.emotions.map(function (e) {                             // 转换
                    return {label: lang.value === "zh" ? e.zh : e.en, value: e.count};     // 名称与数量
                });
            });
            const scatterSvg = computed(function () {                                  // 散点图 SVG
                if (!data.value || !data.value.scatter.length) {
                    return "";
                }             // 无数据
                const points = data.value.scatter.map(function (p) {                      // 逐点
                    return {
                        x: p.x,
                        y: p.y,
                        label: p.label,
                        r: 4.4,
                        color: CLUSTER_COLORS[p.cluster % CLUSTER_COLORS.length]
                    };  // 上色
                });
                return UI.scatter(points, {width: 660, height: 300});                    // 画图
            });
            const stream = computed(function () {                                      // 帖子流（分页）
                return data.value ? data.value.posts.slice(0, visible.value) : [];         // 截取
            });
            const importedCount = computed(function () {                               // 导入帖子数量
                if (!data.value) {
                    return 0;
                }                                           // 无数据
                return data.value.posts.filter(function (p) {
                    return p.imported;
                }).length;  // 计数
            });

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 记住
                document.documentElement.setAttribute("lang", lang.value);                 // 同步
                if (user.value) {
                    runAnalysis();
                }                                        // 重新聚类（聚类的语言会变）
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
                window.scrollTo({top: 0, behavior: "smooth"});                          // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                       // 头像首字母
            function hexToSoft(hex) {                                                   // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                           // 匹配
                if (!m) {
                    return "rgba(225,29,72,0.14)";
                }                                // 默认
                const n = parseInt(m[1], 16);                                             // 数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;               // 通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                        // 返回
            }

            function clusterColor(id) {
                return CLUSTER_COLORS[id % CLUSTER_COLORS.length];
            }  // 簇颜色
            function clusterName(post) {                                                // 帖子所属话题名
                if (!data.value) {
                    return "";
                }                                          // 无数据
                const cl = data.value.clusters.find(function (c) {
                    return c.post_ids.indexOf(post.id) >= 0;
                });  // 查找
                return cl ? localText(cl.label_en, cl.label_zh) : "";                      // 返回
            }

            function sentimentChip(label) {                                            // 情感标签的样式类
                return label === "positive" ? "ok" : (label === "negative" ? "danger" : "");  // 三色
            }

            function emotionName(post) {                                              // 情绪显示名
                const map = {
                    support: [t("positive"), "支持"], concern: ["Concern", "担忧"],
                    criticize: ["Criticism", "批评"], expect: ["Expectation", "期待"], neutral: [t("neutral"), "中立"]
                };  // 映射
                const pair = map[post.emotion.label] || map.neutral;                      // 取值
                return lang.value === "zh" ? pair[1] : pair[0];                           // 按语言
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                if (!authForm.username.trim() || authForm.password.length < 6) {          // 校验
                    UI.toast(t("pleaseWait"), "warn");                                     // 提示
                    return;                                                                // 结束
                }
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
                    const result = await UI.post(path, body);                               // 请求
                    UI.setToken(result.token);                                              // 保存令牌
                    await afterLogin(result.user);                                          // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    authBusy.value = false;
                }                                       // 收尾
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "dashboard";                                                 // 回仪表盘
                await Promise.all([runAnalysis(), loadAuthors()]);                        // 并行加载
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                data.value = null;                                                        // 清数据
                brief.value = null;                                                       // 清简报
            }

            function handleUnauthorized() {                                             // 401
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 提示
            }

            // ---------------- 分析
            function requestBody() {                                                    // 组装请求体
                return {
                    keyword: filters.keyword, sentiment: filters.sentiment, emotion: filters.emotion,
                    author: filters.author, cluster: filters.cluster, k: Number(filters.k),
                    threshold: Number(filters.threshold), lang: lang.value,
                };                                                                        // 返回
            }

            async function runAnalysis() {                                              // 调用 /analyze
                busy.value = true;                                                       // 忙碌
                try {
                    data.value = await UI.post("/api/engine/analyze", requestBody());        // 请求
                    visible.value = 15;                                                    // 重置分页
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    busy.value = false;
                }                                          // 收尾
            }

            function resetFilters() {                                                   // 重置筛选
                filters.keyword = "";
                filters.sentiment = "all";
                filters.emotion = "all";
                filters.author = "all";
                filters.cluster = "";
                filters.k = 4;
                filters.threshold = 0.35;  // 恢复默认
                runAnalysis();                                                           // 重新分析
            }

            function exportPosts() {                                                    // 导出当前筛选结果为 CSV
                if (!data.value) {
                    return;
                }                                              // 无数据
                const rows = [["id", "created_at", "author", "sentiment", "score", "emotion", "likes", "reposts", "content_en", "content_zh"]];  // 表头
                data.value.posts.forEach(function (p) {                                    // 逐条
                    const cells = [p.id, p.created_at, p.author.name, p.sentiment.label,     // 基础字段
                        p.sentiment.score, p.emotion.label, p.likes, p.reposts,                // 数值字段
                        p.content_en, p.content_zh];                                          // 正文
                    rows.push(cells.map(function (c) {                                       // 转义 CSV
                        return '"' + String(c === null || c === undefined ? "" : c).replace(/"/g, '""') + '"';  // 双引号包裹并转义
                    }));
                });
                UI.download("opinion-posts.csv", rows.map(function (r) {
                    return r.join(",");
                }).join("\n"), "text/csv");  // 下载
                UI.toast(t("exported"), "ok");                                            // 提示
            }

            function pickCluster(id) {                                                  // 点击话题卡筛选
                filters.cluster = String(filters.cluster) === String(id) ? "" : String(id);  // 再点一次取消
                runAnalysis();                                                           // 重新分析
            }

            function pickAuthor(id) {                                                   // 点击账号筛选
                filters.author = filters.author === id ? "all" : id;                       // 切换
                runAnalysis();                                                           // 重新分析
            }

            async function loadAuthors() {                                              // 账号目录
                try {
                    const res = await UI.get("/api/engine/authors");
                    authors.value = res.authors;
                } catch (e) { /* 静默失败 */
                }
            }

            // ---------------- 简报
            async function generateBrief() {                                            // 调用 /brief
                briefBusy.value = true;                                                   // 忙碌
                try {
                    brief.value = await UI.post("/api/engine/brief", requestBody());         // 请求
                    UI.toast(t("briefSaved"), "ok");                                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    briefBusy.value = false;
                }                                      // 收尾
            }

            function briefMarkdown() {                                                  // 把简报转成 Markdown
                if (!brief.value) {
                    return "";
                }                                          // 无简报
                const b = brief.value;                                                    // 简写
                const lines = ["# " + (lang.value === "zh" ? b.headline_zh : b.headline_en), ""];  // 标题
                b.sections.forEach(function (s) {                                          // 每段
                    lines.push("## " + (lang.value === "zh" ? s.title_zh : s.title_en));      // 小标题
                    lines.push("");                                                          // 空行
                    lines.push(lang.value === "zh" ? s.body_zh : s.body_en);                  // 正文
                    lines.push("");                                                          // 空行
                });
                return lines.join("\n");                                                   // 拼接
            }

            async function copyBrief() {                                                // 复制
                await UI.copy(briefMarkdown());                                            // 复用 UI.copy
                UI.toast(t("copyOk"), "ok");                                              // 提示
            }

            function downloadBrief() {                                                  // 下载
                UI.download("opinion-brief.md", briefMarkdown(), "text/markdown");         // 触发下载
            }

            // ---------------- 导入
            async function runImport() {                                                // 调用 /import
                if (!importText.value.trim()) {
                    UI.toast(t("importHint"), "warn");
                    return;
                }  // 空输入
                importBusy.value = true;                                                  // 忙碌
                try {
                    const res = await UI.post("/api/engine/import", {
                        posts: importText.value,
                        k: Number(filters.k),
                        threshold: Number(filters.threshold),
                        lang: lang.value
                    });  // 请求
                    data.value = res;                                                       // 刷新仪表盘
                    importResult.value = res.imported || null;                               // 导入统计
                    importText.value = "";                                                  // 清空输入
                    UI.toast(t("importOk"), "ok");                                          // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    importBusy.value = false;
                }                                     // 收尾
            }

            async function clearImported() {                                            // 清空导入
                const ok = await UI.confirm(t("importClear"), t("confirmDelete"));         // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.post("/api/engine/import/clear", {});                           // 请求
                    importResult.value = null;                                              // 清统计
                    await runAnalysis();                                                    // 重新分析
                    UI.toast(t("deleted"), "ok");                                           // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 拉历史
                try {
                    history.value = await UI.get("/api/engine/history");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteRecord(item) {                                          // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 删除
                    history.value.items = history.value.items.filter(function (x) {
                        return x.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                           // 改密
                if (pwdForm.new_password.length < 6) {
                    UI.toast(t("newPassword"), "warn");
                    return;
                }  // 校验
                try {
                    const res = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(res.token);                                                  // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                     // 清空
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                           // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                // 用户
                try {
                    const res = await UI.get("/api/admin/users");
                    users.value = res.users;
                    userStats.value = res.stats;
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function createUser() {                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                               // 弹窗
                    title: t("createUser"),                                                  // 标题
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
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function resetUserPassword(u) {                                       // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");        // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});
                    UI.toast(t("saved"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteUser(u) {                                              // 删除
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));          // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadAudit() {                                                // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function exportAudit() {                                              // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                        // 下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadStats() {                                                // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function actionBars() {                                                     // 动作分布
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                               // 挂载
                UI.onUnauthorized = handleUnauthorized;                                    // 注册 401
                UI.setTheme(theme.value);                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                  // 语言
                try {
                    const m = await UI.get("/api/meta");                                      // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                         // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#e11d48");      // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#0ea5e9");   // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));   // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");
                        await afterLogin(me.user);
                    } catch (e) {
                        UI.setToken("");
                    }
                }
            });

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,
                filters, data, busy, visible, authors, brief, briefBusy,
                importText, importBusy, importResult, history, users, userStats, audit, stats,
                pwdForm, feedback, navGroups, pageTitle, isAdmin, kpis,
                trendLabels, trendValues, negBars, sentimentBars, emotionBars, scatterSvg,
                stream, importedCount,
                toggleLang, toggleTheme, go, initials, localText, clusterColor, clusterName,
                sentimentChip, emotionName, submitAuth, afterLogin, logout,
                runAnalysis, resetFilters, exportPosts, pickCluster, pickAuthor, loadAuthors,
                generateBrief, briefMarkdown, copyBrief, downloadBrief,
                runImport, clearImported, loadHistory, deleteRecord,
                updatePassword, submitFeedback,
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,
                loadAudit, exportAudit, loadStats, actionBars,
            };                                                                           // 结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">OR</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 27</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('sentimentSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('topicsSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('influencersSub') }}</span></div></div>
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
      <div class="brand-mark">OR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 27 · Opinion radar</div>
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
      <!-- ================= 仪表盘 ================= -->
      <section v-if="page === 'dashboard'" class="fade-in">
        <div class="page-head"><h2>{{ t('dashTitle') }}</h2><p>{{ t('dashSub') }}</p></div>

        <div class="card mb-16">
          <div class="card-head"><div class="card-title">{{ t('filters') }}</div><div class="spacer"></div>
            <span class="chip">{{ t('importHint') }}</span>
          </div>
          <div class="filter-grid">
            <div class="field">
              <label class="label">{{ t('keyword') }}</label>
              <input class="input" v-model="filters.keyword" :placeholder="t('keywordPlaceholder')" @keyup.enter="runAnalysis" />
            </div>
            <div class="field">
              <label class="label">{{ t('sentiment') }}</label>
              <select class="select" v-model="filters.sentiment" @change="runAnalysis">
                <option value="all">{{ t('all') }}</option>
                <option value="positive">{{ t('positive') }}</option>
                <option value="neutral">{{ t('neutral') }}</option>
                <option value="negative">{{ t('negative') }}</option>
              </select>
            </div>
            <div class="field">
              <label class="label">{{ t('emotion') }}</label>
              <select class="select" v-model="filters.emotion" @change="runAnalysis">
                <option value="all">{{ t('all') }}</option>
                <option value="support">{{ lang === 'zh' ? '支持' : 'Support' }}</option>
                <option value="concern">{{ lang === 'zh' ? '担忧' : 'Concern' }}</option>
                <option value="criticize">{{ lang === 'zh' ? '批评' : 'Criticism' }}</option>
                <option value="expect">{{ lang === 'zh' ? '期待' : 'Expectation' }}</option>
                <option value="neutral">{{ t('neutral') }}</option>
              </select>
            </div>
            <div class="field">
              <label class="label">{{ t('author') }}</label>
              <select class="select" v-model="filters.author" @change="runAnalysis">
                <option value="all">{{ t('allAuthors') }}</option>
                <option v-for="a in authors" :key="a.id" :value="a.id">{{ a.name }}</option>
              </select>
            </div>
            <div class="field">
              <label class="label">{{ t('clusterCount') }} · {{ filters.k }}</label>
              <input class="range" type="range" min="3" max="5" step="1" v-model.number="filters.k" @change="runAnalysis" />
            </div>
            <div class="field">
              <label class="label">{{ t('threshold') }} · {{ UI.pct(filters.threshold) }}</label>
              <input class="range" type="range" min="0.05" max="0.9" step="0.05" v-model.number="filters.threshold" @change="runAnalysis" />
            </div>
          </div>
          <div class="row wrap mt-8">
            <button class="btn primary" @click="runAnalysis" :disabled="busy">{{ busy ? t('analyzing') : t('analyze') }}</button>
            <button class="btn ghost" @click="resetFilters">{{ t('reset') }}</button>
            <button class="btn" @click="exportPosts" :disabled="!data">{{ t('exportPosts') }}</button>
            <button class="btn" @click="go('brief')">{{ t('navBrief') }} →</button>
            <span class="small faint" v-if="filters.cluster !== ''">{{ t('clusters') }} #{{ filters.cluster }}</span>
          </div>
        </div>

        <div class="alert-stack mb-16" v-if="data">
          <div class="alert" v-for="(a, i) in data.alerts" :key="i" :class="a.level">
            <span class="alert-dot"></span>
            <div><b>{{ t('alerts') }}</b> · {{ lang === 'zh' ? a.zh : a.en }}</div>
          </div>
        </div>

        <div class="kpi-grid mb-16" v-if="data">
          <div class="stat" v-for="k in kpis" :key="k.key">
            <div class="k">{{ t(k.key) }}</div>
            <div class="v" :class="k.tone">{{ k.value }}</div>
          </div>
        </div>

        <div class="grid side" v-if="data">
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('trendTitle') }}</div><div class="spacer"></div>
              <span class="chip">{{ data.trend.length }} h</span>
            </div>
            <div class="small faint mb-8">{{ t('trendSub') }}</div>
            <div v-html="UI.lineChart(trendValues, { labels: trendLabels, width: 880, height: 220 })"></div>
            <div class="divider"></div>
            <div class="small faint mb-8">{{ t('negShare') }}</div>
            <div v-html="UI.barChart(negBars, { width: 880, height: 170 })"></div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('sentimentTitle') }}</div>
              <div class="small faint mb-8">{{ t('sentimentSub') }}</div>
              <div class="donut-row">
                <div v-html="UI.donut(data.sentiment.ratio.negative, { size: 110, stroke: 11, color: 'var(--danger)' })"></div>
                <div class="kv grow">
                  <dt>{{ t('positive') }}</dt><dd>{{ data.sentiment.counts.positive }}</dd>
                  <dt>{{ t('neutral') }}</dt><dd>{{ data.sentiment.counts.neutral }}</dd>
                  <dt>{{ t('negative') }}</dt><dd>{{ data.sentiment.counts.negative }}</dd>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('emotionTitle') }}</div>
              <div class="small faint mb-8">{{ t('emotionSub') }}</div>
              <div v-html="UI.barChart(emotionBars, { width: 420, height: 180 })"></div>
            </div>
          </div>
        </div>

        <div class="grid side mt-16" v-if="data">
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('scatterTitle') }}</div><div class="spacer"></div>
              <span class="chip">{{ t('explained') }} {{ (data.pca_explained[0] * 100).toFixed(1) }}% + {{ (data.pca_explained[1] * 100).toFixed(1) }}%</span>
            </div>
            <div class="small faint mb-8">{{ t('scatterSub') }}</div>
            <div v-html="scatterSvg"></div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('topicsTitle') }}</div>
            <div class="small faint mb-8">{{ t('topicsSub') }}</div>
            <div class="topic" v-for="c in data.clusters" :key="c.id" @click="pickCluster(c.id)" :class="{ on: String(filters.cluster) === String(c.id) }">
              <div class="between">
                <div class="row"><span class="topic-dot" :style="{ background: clusterColor(c.id) }"></span>
                  <b>{{ localText(c.label_en, c.label_zh) }}</b></div>
                <span class="chip">{{ c.size }} {{ t('postsLabel') }}</span>
              </div>
              <div class="bar mt-8"><i :style="{ width: (c.size / data.kpi.total * 100) + '%', background: clusterColor(c.id) }"></i></div>
              <div class="between mt-8">
                <span class="tiny faint">{{ t('terms') }}: {{ c.terms.slice(0, 5).join(' · ') }}</span>
                <span class="tiny" :class="c.neg_ratio > 0.3 ? 'danger-text' : 'faint'">{{ UI.pct(c.neg_ratio) }} {{ t('negLabel') }}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="grid side mt-16" v-if="data">
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('stream') }}</div><div class="spacer"></div>
              <span class="chip">{{ data.kpi.total }} / {{ data.kpi.total_all }}</span>
            </div>
            <div class="small faint mb-8">{{ t('streamSub') }}</div>
            <div class="empty" v-if="!stream.length"><div class="big">◉</div><div>{{ t('noPosts') }}</div></div>
            <div class="post" v-for="p in stream" :key="p.id">
              <div class="post-head">
                <span class="user-avatar sm">{{ initials(p.author.name) }}</span>
                <div class="grow">
                  <div class="bold small">{{ p.author.name }} <span class="tiny faint">{{ lang === 'zh' ? p.author.role_zh : p.author.role_en }}</span></div>
                  <div class="tiny faint">{{ p.created_at }} · <span v-if="p.imported">imported</span><span v-else>#{{ p.id }}</span></div>
                </div>
                <span class="chip" :class="sentimentChip(p.sentiment.label)">{{ p.sentiment.label }}</span>
                <span class="chip">{{ emotionName(p) }}</span>
              </div>
              <div class="post-body">{{ lang === 'zh' ? p.content_zh : p.content_en }}</div>
              <div class="post-foot">
                <span>♥ {{ p.likes }}</span><span>⇄ {{ p.reposts }}</span>
                <span v-if="p.repost_of">↺ {{ t('repostOf') }} #{{ p.repost_of }}</span>
                <span class="faint">{{ clusterName(p) }}</span>
                <span class="spacer" style="flex:1"></span>
                <span class="tiny faint">{{ UI.fmt(p.sentiment.score, 2) }}</span>
              </div>
            </div>
            <button class="btn block mt-12" v-if="data.posts.length > visible" @click="visible += 15">{{ t('showMore') }}</button>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('influencers') }}</div>
              <div class="small faint mb-8">{{ t('influencersSub') }}</div>
              <div class="influencer" v-for="a in data.influencers.slice(0, 8)" :key="a.id" @click="pickAuthor(a.id)" :class="{ on: filters.author === a.id }">
                <div class="row between">
                  <div class="row">
                    <span class="user-avatar sm">{{ initials(a.name) }}</span>
                    <div>
                      <div class="small bold">{{ a.name }} <span v-if="a.verified" class="hl">✓</span></div>
                      <div class="tiny faint">{{ lang === 'zh' ? a.role_zh : a.role_en }}</div>
                    </div>
                  </div>
                  <div class="right">
                    <div class="small bold">{{ a.score.toFixed(4) }}</div>
                    <div class="tiny faint">{{ t('influenceScore') }}</div>
                  </div>
                </div>
                <div class="bar mt-8"><i :style="{ width: Math.min(100, a.score * 400) + '%' }"></i></div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('summaryTitle') }}</div>
              <p class="small muted">{{ lang === 'zh' ? data.summary_zh : data.summary_en }}</p>
              <div class="divider"></div>
              <button class="btn block" @click="go('brief')">{{ t('generateBrief') }}</button>
            </div>
          </div>
        </div>

        <div class="card" v-if="!data">
          <div class="empty"><div class="big">◉</div><div class="bold">{{ t('noData') }}</div>
            <button class="btn primary mt-12" @click="runAnalysis">{{ t('analyze') }}</button></div>
        </div>
      </section>

      <!-- ================= 简报 ================= -->
      <section v-if="page === 'brief'" class="fade-in">
        <div class="page-head"><h2>{{ t('briefTitle') }}</h2><p>{{ t('briefSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <span class="chip">{{ t('threshold') }} {{ UI.pct(filters.threshold) }}</span>
            <span class="chip" v-if="filters.keyword">{{ t('keyword') }}: {{ filters.keyword }}</span>
            <span class="chip">{{ t('clusterCount') }} {{ filters.k }}</span>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="generateBrief" :disabled="briefBusy">{{ briefBusy ? t('generating') : t('generateBrief') }}</button>
          </div>
          <div class="small faint mt-8">{{ t('briefHint') }}</div>
        </div>

        <div class="card" v-if="brief">
          <div class="between mb-8">
            <div>
              <div class="tiny faint">{{ t('headline') }}</div>
              <h3 class="mt-8">{{ lang === 'zh' ? brief.headline_zh : brief.headline_en }}</h3>
            </div>
            <div class="row">
              <button class="btn sm" @click="copyBrief">{{ t('copy') }}</button>
              <button class="btn sm ghost" @click="downloadBrief">{{ t('download') }}</button>
            </div>
          </div>
          <div class="tiny faint">{{ brief.generated_at }} · {{ t('threshold') }} {{ UI.pct(brief.threshold) }}</div>
          <div class="divider"></div>
          <div class="brief-section" v-for="s in brief.sections" :key="s.key">
            <div class="brief-title">{{ lang === 'zh' ? s.title_zh : s.title_en }}</div>
            <p class="small muted">{{ lang === 'zh' ? s.body_zh : s.body_en }}</p>
          </div>
        </div>
        <div class="card" v-else>
          <div class="empty"><div class="big">▤</div><div class="bold">{{ t('noBrief') }}</div><div class="small">{{ t('noBriefHint') }}</div>
            <button class="btn primary mt-12" @click="generateBrief" :disabled="briefBusy">{{ t('generateBrief') }}</button></div>
        </div>
      </section>

      <!-- ================= 导入 ================= -->
      <section v-if="page === 'import'" class="fade-in">
        <div class="page-head"><h2>{{ t('importTitle') }}</h2><p>{{ t('importSub') }}</p></div>
        <div class="card">
          <div class="card-head"><div class="card-title">JSON</div><div class="spacer"></div>
            <span class="chip">{{ t('importedCount') }}: {{ importedCount }}</span>
          </div>
          <textarea class="textarea mono" style="min-height:220px" v-model="importText" :placeholder="t('importPlaceholder')"></textarea>
          <div class="row wrap mt-12">
            <button class="btn primary" @click="runImport" :disabled="importBusy">{{ importBusy ? t('importing') : t('importRun') }}</button>
            <button class="btn ghost" @click="clearImported">{{ t('importClear') }}</button>
            <span class="small faint">{{ t('importHint') }}</span>
          </div>
          <div class="mt-16" v-if="importResult">
            <div class="row wrap">
              <span class="chip ok">{{ t('accepted') }}: {{ importResult.accepted }}</span>
              <span class="chip" :class="importResult.errors.length ? 'danger' : ''">{{ t('rejected') }}: {{ importResult.errors.length }}</span>
            </div>
            <div class="small faint mt-8" v-for="(e, i) in importResult.errors" :key="i">#{{ e.index }} — {{ e.error }}</div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.items.length"><div class="big">◷</div><div class="bold">{{ t('noHistory') }}</div>
            <button class="btn primary mt-12" @click="go('dashboard')">{{ t('navDashboard') }}</button></div>
          <div class="timeline" v-else>
            <div class="tl-item" v-for="h in history.items" :key="h.kind + '-' + h.id">
              <div class="between">
                <div class="t">{{ UI.fmtDate(h.at) }} · <span class="chip">{{ h.kind }}</span></div>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
              </div>
              <div class="c">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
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
          <div class="stat"><div class="k">{{ t('totalRecords') }}</div><div class="v">{{ stats.records.total }}</div></div>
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
    });                                                                            // 配置结束

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
